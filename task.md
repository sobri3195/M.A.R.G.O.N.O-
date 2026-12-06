# Rencana pengembangan MARGONO

| Tahap | Status | Hasil |
| --- | --- | --- |
| 1. Skema, registry, wireframe | Selesai | Migrasi PostgreSQL awal melalui Alembic, 25 pola URL profil dan pola Gravatar, wireframe dashboard lima fitur dengan data sintetis. |
| 2. Input dan consent | Selesai | Form nama, email, dan handle, login magic link/demo, konfirmasi dan penarikan oleh subjek, akses ADMIN/USER, dan respons validasi 422 RFC 7807. |
| 3. Enumerasi | Belum dikerjakan | httpx paralel, robots.txt, pembatasan domain, cache 24 jam, klasifikasi respons dan matcher. Tes unit red→green. |
| 4. Verifikasi | Belum dikerjakan | Antrean manual, konfirmasi dan penolakan, audit review, uji pembatasan akses. |
| 5. Agregasi | Belum dikerjakan | Rules berbobot dan berversi, statistik, provenance per field, golden fixture red→green. |
| 6. Dashboard dan ekspor | Belum dikerjakan | Hubungkan lima fitur ke data terverifikasi, PDF satu halaman dan XLSX serta validasi akses ekspor. |

Kriteria Tahap 1: migrasi bisa naik dan turun di PostgreSQL 16, pengujian membuktikan constraint persetujuan, review, TTL, versi kamus dan provenance, pola registry menolak input di luar cakupan, dan wireframe menampilkan kelima fitur di desktop dan ponsel tanpa memanggil platform sosial.

Lihat [README.md](README.md) untuk perintah pengembangan dan validasi. Target coverage ≥70% untuk probe matcher dan keyword engine berlaku saat keduanya diimplementasikan. Tes registry hanya mencakup pembentukan URL kandidat.

Validasi Tahap 2 mencakup akses antar-pengguna, token kedaluwarsa dan pemakaian ulang, transaksi consent PostgreSQL, adapter email tes, dan smoke test demo di Chromium.
