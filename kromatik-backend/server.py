import ipaddress
import os
import shutil
import socket
import tempfile
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import yt_dlp

app = FastAPI(title="KROMATIK Media Backend", version="1.0.0")

# Configure allowed origins via CORS_ORIGINS env var (comma-separated), defaults to "*"
raw_origins = os.getenv("CORS_ORIGINS", "*")
allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins if allowed_origins else ["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

TEMP_ROOT = Path(tempfile.gettempdir()) / "kromatik_downloads"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)
FILE_REGISTRY: dict[str, Path] = {}

MAX_DURATION_SEC = int(os.getenv("MAX_DURATION_SEC", "3600"))
MAX_FILESIZE_BYTES = int(os.getenv("MAX_FILESIZE_MB", "250")) * 1024 * 1024


class DownloadRequest(BaseModel):
    url: str
    videoQuality: Literal["720", "1080"] = "1080"
    downloadMode: Literal["auto", "audio"] = "auto"


def validate_public_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL harus diawali http:// atau https://")

    hostname = parsed.hostname
    if hostname.lower() in ("localhost", "127.0.0.1", "::1"):
        raise HTTPException(status_code=400, detail="Host lokal tidak diizinkan")

    # Basic SSRF protection: reject private, loopback, or link-local targets
    try:
        infos = socket.getaddrinfo(hostname, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise HTTPException(status_code=400, detail="Alamat IP tujuan tidak diizinkan")
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail=f"Domain tidak dapat di-resolve: {exc}") from exc

    return parsed.geturl()


def cleanup_token(token: str) -> None:
    path = FILE_REGISTRY.pop(token, None)
    if path and path.parent.exists() and path.parent != TEMP_ROOT:
        shutil.rmtree(path.parent, ignore_errors=True)


@app.get("/health")
def health():
    return {"status": "ok", "service": "kromatik-backend"}


@app.post("/")
def prepare_download(payload: DownloadRequest, request: Request):
    target_url = validate_public_url(payload.url)
    token = uuid.uuid4().hex
    job_dir = TEMP_ROOT / token
    job_dir.mkdir(parents=True, exist_ok=True)

    output_tmpl = str(job_dir / "%(title).80s.%(ext)s")

    ydl_opts: dict = {
        "outtmpl": output_tmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILESIZE_BYTES,
        "restrictfilenames": True,
        "merge_output_format": "mp4",
    }

    if payload.downloadMode == "audio":
        ydl_opts["format"] = "bestaudio/best"
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]
    else:
        max_h = 720 if payload.videoQuality == "720" else 1080
        ydl_opts["format"] = f"bestvideo[height<={max_h}]+bestaudio/best[height<={max_h}]/best"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=False)
            duration = info.get("duration") if isinstance(info, dict) else None
            if duration and duration > MAX_DURATION_SEC:
                raise HTTPException(
                    status_code=400,
                    detail=f"Durasi melebihi batas {MAX_DURATION_SEC // 60} menit",
                )
            ydl.download([target_url])
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=f"Gagal memproses media: {exc}") from exc

    files = [p for p in job_dir.iterdir() if p.is_file()]
    if not files:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail="File hasil unduhan tidak ditemukan")

    result_file = files[0]
    FILE_REGISTRY[token] = result_file

    base_url = os.getenv("PUBLIC_BASE_URL", str(request.base_url)).rstrip("/")
    return {
        "status": "tunnel",
        "url": f"{base_url}/stream/{token}",
        "filename": result_file.name,
    }


@app.get("/stream/{token}")
def stream_file(token: str, background_tasks: BackgroundTasks):
    path = FILE_REGISTRY.get(token)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="File sudah kedaluwarsa atau tidak ditemukan")

    background_tasks.add_task(cleanup_token, token)
    return FileResponse(
        path=path,
        filename=path.name,
        media_type="application/octet-stream",
    )
