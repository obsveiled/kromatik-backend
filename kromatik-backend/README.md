# KROMATIK Backend (FastAPI + yt-dlp)

Backend downloader ringan yang sudah langsung cocok dengan format request tombol **Atur Endpoint API** di **KROMATIK**.

## Isi Paket
- `server.py` — Endpoint `POST /` (menerima `{ url, videoQuality, downloadMode }`) dan `GET /stream/{token}` dengan pembersihan file sementara otomatis serta proteksi dasar SSRF.
- `requirements.txt` — Dependensi Python (`fastapi`, `uvicorn`, `yt-dlp`, `pydantic`).
- `Dockerfile` & `docker-compose.yml` — Konfigurasi container siap deploy (sudah termasuk `ffmpeg`).

## Cara Menjalankan dengan Docker
1. Ubah `PUBLIC_BASE_URL` di `docker-compose.yml` menjadi URL HTTPS server milikmu.
2. Untuk produksi, batasi `CORS_ORIGINS` ke domain web KROMATIK milikmu.
3. Jalankan:
   ```bash
   docker compose up -d --build
   ```
4. Cek status di `https://api-dl.domainkamu.com/health`.

## Menghubungkan ke KROMATIK
1. Buka **KROMATIK** → bagian **01 · Downloader Link Apa Pun**.
2. Klik **Atur Endpoint API**.
3. Tempel URL HTTPS servermu (misalnya `https://api-dl.domainkamu.com/`), lalu klik **Simpan**.

## Catatan Penggunaan
Gunakan backend ini hanya untuk mengunduh konten publik non-DRM yang kamu miliki atau memiliki izin untuk menyimpannya.
