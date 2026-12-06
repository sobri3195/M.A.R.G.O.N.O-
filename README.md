# MARGONO · Tahap 1

**Monitoring & Analisis Riset Jejak Online Network Observer**

*Lacak jejak digital, pahami kecenderungan sosial.*

Tahap ini menyediakan desain skema, registry URL kandidat 25 platform + Gravatar, dan wireframe interaktif lima fitur menggunakan data sintetis. Baca [PRD](prd.md) dan [rencana pekerjaan](task.md) untuk cakupan tahapan selanjutnya.

## Wireframe

Dengan Node.js ≥18 dan npm, jalankan dari root repositori:

```sh
cd frontend
npm ci
npm run dev
```

Filter status dan urutkan kandidat di Radar Akun, pilih sel pada jam aktivitas, pilih kata di Interest Cloud, dan buka pratinjau Passport Ringkas. Badge `[DEMO]` menandai seluruh data sintetis. Aplikasi berjalan lokal tanpa request ke platform sosial.

## Skema dan registry

Skema awal ada di [migrasi Alembic](backend/alembic/versions/0001_stage_one.py). Kontrak URL dan limit awal per origin ada di [registry](backend/margono/platforms.py). Entri registry hanya membentuk kandidat URL. Engine, alur consent, dan ekspor datang pada tahap berikutnya.

Siapkan Python 3.12, uv, dan PostgreSQL 16. Contoh berikut memakai PostgreSQL sekali pakai dengan password khusus tes dan binding loopback. Jalankan perintah dari root repositori.

```sh
docker --host=unix:///var/run/docker.sock run --rm -d --name margono-stage1-pg -e POSTGRES_PASSWORD=margono_test -e POSTGRES_DB=margono_stage1 -p 127.0.0.1:55432:5432 postgres:16-alpine
docker --host=unix:///var/run/docker.sock exec margono-stage1-pg pg_isready -U postgres -d margono_stage1
cd backend
UV_CACHE_DIR=/tmp/margono-uv-cache uv sync --locked
export DATABASE_URL=postgresql+asyncpg://postgres:margono_test@127.0.0.1:55432/margono_stage1
.venv/bin/alembic upgrade head
.venv/bin/alembic current
.venv/bin/pytest --cov=margono --cov-report=term-missing --cov-fail-under=70
```

Tes akan melewati uji integrasi skema apabila `DATABASE_URL` kosong. Uji downgrade menggunakan database sekali pakai karena menghapus tabel dan data Tahap 1.

## Validasi wireframe

Dari `frontend/`, bangun aplikasi dan jalankan pratinjau lokal:

```sh
npm --cache /tmp/margono-npm-cache ci
npm run build
npm run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

Dari root repositori, dengan Python Playwright dan Chromium sistem tersedia:

```sh
python3 frontend/tests/smoke_wireframe.py
```

Tes memeriksa lima fitur, interaksi demo, layout desktop dan ponsel, serta memastikan tidak ada request jaringan eksternal. Gunakan `MARGONO_CHROMIUM` untuk lokasi Chromium lain dan `MARGONO_URL` untuk origin lokal lain.
