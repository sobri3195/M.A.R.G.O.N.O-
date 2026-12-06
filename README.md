# MARGONO · Tahap 2

**Monitoring & Analisis Riset Jejak Online Network Observer**

*Lacak jejak digital, pahami kecenderungan sosial.*

Tahap 2 menambahkan form subjek, sesi operator, dan alur pemberian serta penarikan consent. Lima fitur dashboard Tahap 1 tetap memakai data sintetis. Baca [PRD](prd.md) dan [rencana pekerjaan](task.md) untuk cakupan berikutnya.

## Jalankan mode demo

Siapkan Node.js ≥18, npm, Python 3.12, uv, dan PostgreSQL 16. Dari root repositori, contoh berikut menyiapkan PostgreSQL sekali pakai yang hanya menerima koneksi dari loopback. Password di contoh khusus untuk tes lokal.

```sh
docker --host=unix:///var/run/docker.sock run --rm -d --name margono-stage2-pg -e POSTGRES_PASSWORD=margono_test -e POSTGRES_DB=margono_stage2 -p 127.0.0.1:55432:5432 postgres:16-alpine
docker --host=unix:///var/run/docker.sock exec margono-stage2-pg pg_isready -U postgres -d margono_stage2
cd backend
UV_CACHE_DIR=/tmp/margono-uv-cache uv sync --locked
export DATABASE_URL=postgresql+asyncpg://postgres:margono_test@127.0.0.1:55432/margono_stage2
.venv/bin/alembic upgrade head
MARGONO_MODE=demo MARGONO_PUBLIC_URL=http://127.0.0.1:4173 .venv/bin/uvicorn margono.api:from_env --factory --host 127.0.0.1 --port 8765
```

Di terminal kedua, dari root repositori:

```sh
cd frontend
npm --cache /tmp/margono-npm-cache ci
npm run dev -- --host 127.0.0.1 --port 4173 --strictPort
```

Buka workspace di port 4173, pilih **Subjek & consent**, lalu **Masuk mode demo**. Masukkan nama rekaan dan alamat seperti `rekaan@example.invalid`. Simpan subjek, minta persetujuan, lalu buka tautan demo untuk menjalankan konfirmasi. Gunakan tautan penarikan di halaman hasil atau aksi pada daftar subjek. Setiap sesi demo membuat operator sintetis terpisah. Mode ini menyetel `is_demo=true` untuk subjek dan tidak mengirim email.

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

Migrasi [Tahap 1](backend/alembic/versions/0001_stage_one.py) berisi skema inti. Migrasi [Tahap 2](backend/alembic/versions/0002_subject_consent.py) menambahkan penyimpanan digest token, jejak pemakaian tautan, dan sesi. [Registry](backend/margono/platforms.py) masih hanya membentuk kandidat URL.

## Validasi

Dari `backend/`, ekspor `DATABASE_URL` untuk database tes sekali pakai, lalu jalankan:

```sh
.venv/bin/alembic current
.venv/bin/alembic downgrade 0001_stage_one
.venv/bin/alembic upgrade head
.venv/bin/pytest --tb=short --cov=margono --cov-report=term-missing --cov-fail-under=70
```

Downgrade Tahap 2 menghapus sesi dan catatan token. Tes integrasi dilewati jika `DATABASE_URL` kosong. Pengujian produksi memakai adapter email tes dan tidak mengirim email sungguhan.

Untuk menguji build frontend, mulai backend dalam mode demo seperti di atas. Jalankan dari `frontend/`:

```sh
npm run build
npm run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

Dari root repositori, dengan Python Playwright dan Chromium sistem tersedia:

```sh
python3 frontend/tests/smoke_wireframe.py
```

Smoke test memeriksa dashboard desktop dan ponsel, validasi form, consent, penarikan, logout, dan tidak adanya request eksternal. Gunakan `MARGONO_CHROMIUM` untuk Chromium lain dan `MARGONO_URL` untuk origin smoke test lain. Samakan origin frontend dengan `MARGONO_PUBLIC_URL` pada backend. Proxy Vite meneruskan `/api/` ke port 8765 secara default. Gunakan `MARGONO_API_TARGET` jika backend lokal memakai port lain.
