# MARGONO · Tahap 3

**Monitoring & Analisis Riset Jejak Online Network Observer**

*Lacak jejak digital, pahami kecenderungan sosial.*

Tahap 3 menambahkan enumerasi akun publik pada Radar Akun untuk subjek dengan consent aktif. Empat fitur dashboard lainnya masih memakai data sintetis. Baca [PRD](prd.md) dan [rencana pekerjaan](task.md) untuk cakupan berikutnya.

## Jalankan mode demo

Siapkan Node.js ≥18, npm, Python 3.12, uv, dan PostgreSQL 16. Dari root repositori, contoh berikut menyiapkan PostgreSQL sekali pakai yang hanya menerima koneksi dari loopback. Password di contoh khusus untuk tes lokal.

```sh
docker --host=unix:///var/run/docker.sock run --rm -d --name margono-stage3-pg -e POSTGRES_PASSWORD=margono_test -e POSTGRES_DB=margono_stage3 -p 127.0.0.1:55432:5432 postgres:16-alpine
docker --host=unix:///var/run/docker.sock exec margono-stage3-pg pg_isready -U postgres -d margono_stage3
cd backend
UV_CACHE_DIR=/tmp/margono-uv-cache uv sync --locked
export DATABASE_URL=postgresql+asyncpg://postgres:margono_test@127.0.0.1:55432/margono_stage3
.venv/bin/alembic upgrade head
MARGONO_MODE=demo MARGONO_PUBLIC_URL=http://127.0.0.1:4173 .venv/bin/uvicorn margono.api:from_env --factory --host 127.0.0.1 --port 8765
```

Di terminal kedua, dari root repositori:

```sh
cd frontend
npm --cache /tmp/margono-npm-cache ci
npm run dev -- --host 127.0.0.1 --port 4173 --strictPort
```

Buka workspace di port 4173, pilih **Subjek & consent**, lalu **Masuk mode demo**. Masukkan nama rekaan dan alamat seperti `rekaan@example.invalid`. Simpan subjek, minta persetujuan, lalu buka tautan demo untuk menjalankan konfirmasi. Setelah consent aktif, pilih **Buka Radar Akun** pada daftar subjek, lalu **Cari kandidat akun**. Gunakan tautan penarikan di halaman hasil consent atau aksi pada daftar subjek. Setiap sesi demo membuat operator sintetis terpisah. Mode ini menyetel `is_demo=true` untuk subjek dan tidak mengirim email.

## Mode produksi

Publikasikan `frontend/dist/` dan teruskan `/api/` ke FastAPI pada origin HTTPS yang sama. Atur konfigurasi di lingkungan proses backend:

| Variabel | Isi |
| --- | --- |
| `DATABASE_URL` | Koneksi `postgresql+asyncpg` ke database yang sudah dimigrasikan |
| `MARGONO_PUBLIC_URL` | Origin HTTPS publik yang sama dengan frontend, tanpa path |
| `MARGONO_MODE` | `production`, nilai default |
| `SMTP_HOST`, `SMTP_PORT` | Host SMTP dengan TLS implisit, port default 465 |
| `SMTP_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Pengirim dan kredensial SMTP yang diatur melalui lingkungan proses |

Login pertama melalui email terverifikasi otomatis membuat akun `USER`. Role `ADMIN` ditetapkan oleh pengelola database. `USER` hanya melihat subjek miliknya. `ADMIN` dapat melihat subjek produksi. Login operator, pemberian consent, dan penarikan memakai tiga tujuan tautan terpisah dengan masa berlaku 15 menit. Sesi operator berlaku 8 jam. Subjek mengonfirmasi consent lewat inbox mereka tanpa sesi operator. Simpan tautan penarikan di halaman hasil agar subjek bisa meminta tautan penarikan tanpa bantuan operator.

## Radar Akun

- Kandidat dibatasi pada handle yang diajukan, nama digabung, dan nama dipisah titik, dengan maksimal tiga variasi per platform. Skor kemiripan membantu review manual. Temuan baru berstatus `PENDING`, dengan URL, waktu observasi, asal kandidat, dan alasan deteksi.
- Engine menguji URL HTTPS dari [registry](backend/margono/platforms.py). Pemeriksaan mencakup robots.txt, timeout, konkurensi, jarak antar-request per domain di PostgreSQL, dan `Retry-After`. Redirect dibatasi pada origin dan identitas profil yang sama. HTTP 200 memerlukan metadata profil dan URL yang cocok sebelum menghasilkan `FOUND`. Login wall, pembatasan akses, dan metadata ambigu menghasilkan `INDETERMINATE`.
- Cache menyimpan klasifikasi stabil selama 24 jam. Saat consent ditarik, scan berhenti menjadwalkan request dan membuang hasil yang belum tersimpan. Database mempertahankan temuan yang telah tercatat, sementara API Radar menyembunyikannya selama consent tidak aktif. Scan ulang mempertahankan status review.
- Pemberitahuan consent v2 menyediakan pilihan Gravatar yang terpisah dan kosong secara default. Hanya hash SHA-256 email yang digunakan pada permintaan Gravatar. Consent v1 tetap berlaku untuk pencarian akun umum. Subjek dapat mengubah pilihan Gravatar dengan menarik consent lalu memberikannya kembali.
- Mode demo memproses fixture lokal. Hasil produksi bergantung pada akses publik dan metadata masing-masing platform. Transport produksi mengikat koneksi TLS ke alamat DNS publik yang sudah diperiksa. Deployment memerlukan resolusi DNS dan egress TLS yang diizinkan ke platform terkait.
- Scan berjalan di proses API hingga 160 detik. Jika proses terhenti, Radar menandai scan terputus setelah tiga menit dan operator dapat memulai ulang.

Migrasi [Tahap 3](backend/alembic/versions/0003_public_radar.py) menambahkan status scan, provenance kandidat, pilihan Gravatar, dan koordinasi laju per domain.

## Validasi

Dari `backend/`, ekspor `DATABASE_URL` untuk database tes sekali pakai, lalu jalankan:

```sh
.venv/bin/alembic current
.venv/bin/alembic downgrade 0002_subject_consent
.venv/bin/alembic upgrade head
.venv/bin/pytest --tb=short --cov=margono.matcher --cov=margono.probes --cov=margono.probe_budget --cov=margono.radar --cov-report=term-missing --cov-fail-under=70
```

Downgrade Tahap 3 menghapus metadata dan status scan Tahap 3, riwayat cooldown domain, dan pilihan Gravatar. Gunakan database tes sekali pakai. Tes integrasi dilewati jika `DATABASE_URL` kosong. Tes email memakai adapter tes, dan probe diuji dengan fixture respons lokal.

Untuk menguji build frontend, mulai backend dalam mode demo seperti di atas. Jalankan dari `frontend/`:

```sh
npm run build
npm run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

Dari root repositori, dengan Python Playwright dan Chromium sistem tersedia:

```sh
python3 frontend/tests/smoke_wireframe.py
```

Smoke test memeriksa dashboard desktop dan ponsel, validasi form, consent, Radar Akun, scan ulang, penarikan, logout, dan tidak adanya request eksternal. Gunakan `MARGONO_CHROMIUM` untuk Chromium lain dan `MARGONO_URL` untuk origin smoke test lain. Samakan origin frontend dengan `MARGONO_PUBLIC_URL` pada backend. Proxy Vite meneruskan `/api/` ke port 8765 secara default. Gunakan `MARGONO_API_TARGET` jika backend lokal memakai port lain.
