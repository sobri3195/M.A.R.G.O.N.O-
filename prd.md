# MARGONO

**Monitoring & Analisis Riset Jejak Online Network Observer**

*Lacak jejak digital, pahami kecenderungan sosial.*

MARGONO membantu subjek yang memberikan persetujuan memahami jejak publiknya. Pencocokan akun dan agregasi menggunakan aturan deterministik yang dapat diperiksa ulang. Workflow ini berjalan tanpa layanan AI atau LLM.

## Alur produk

1. Operator memasukkan nama, email, dan handle opsional. Sebelum pemindaian, subjek membaca tujuan, jenis data publik yang diproses, dan cara menarik persetujuan. Persetujuan afirmatif menyimpan versi pemberitahuan dan waktu pemberian. Memasukkan alamat email saja tidak membuktikan persetujuan.
2. Engine kelak membentuk kandidat handle yang dapat dijelaskan, menguji URL secara paralel dengan httpx, dan memeriksa Gravatar melalui hash email SHA-256. Hanya halaman publik yang bisa diakses tanpa login yang diproses. Hormati robots.txt, batasi laju dan konkurensi per domain, serta simpan hasil probe minimal selama 24 jam. Domain, origin redirect, dan jenis permintaan harus diizinkan registry sebelum request. Blokir redirect menuju jaringan internal atau origin yang belum disetujui. Respons 200 saja tidak membuktikan profil ada. Login wall, rate limit, soft 404, dan respons ambigu memerlukan klasifikasi tersendiri.
3. Catat kandidat sebagai `PENDING` beserta URL sumber, waktu dan alasan deteksi. Operator memverifikasi identitas secara manual sebelum mengubah status menjadi `CONFIRMED` atau `REJECTED`. Hanya catatan terkonfirmasi boleh menjadi dasar agregasi dan laporan.
4. Jalankan aturan kamus berbobot dari satu versi yang dipilih. Hitung dominasi platform, aktivitas berdasarkan waktu posting publik, topik, densitas emoji/hashtag, dan indikator gaya bahasa yang teramati. Rujuk bukti yang mendasari setiap field hasil, termasuk URL sumber, waktu observasi dan versi metode. Hindari inferensi identitas atau atribut sensitif dari indikator tersebut.
5. Tampilkan dashboard dan ekspor XLSX serta Passport PDF satu halaman. Sertakan konteks sampel, zona waktu, provenance per field dan disclaimer metodologi. Jika bukti tidak mencukupi, tampilkan status data kurang dengan jelas.

Peran `USER` mengelola subjek dalam cakupannya. `ADMIN` mengelola versi aturan dan hak akses. Auth produksi menggunakan OTP via magic link email. Mode demo `is_demo=1` memakai data sintetis, menampilkan `[DEMO]`, serta tidak melakukan probe atau email sungguhan. Penarikan persetujuan harus menghentikan pemindaian, agregasi, dan ekspor baru. Penegakan otorisasi, penghapusan data dan kebijakan retensi dijadwalkan bersama tahap yang menjalankan workflow.

## Lima fitur unggulan

| Fitur | Isi wireframe dan kriteria produk |
| --- | --- |
| Radar Akun | Tabel platform, handle, skor kemiripan terhadap nama dan status verifikasi. Skor membantu mengurutkan kandidat dan bukan kepastian identitas. |
| Jejak Konsisten | Bukti per pasangan akun dengan sinyal bio, hash avatar, username, dan tautan silang publik. Tampilkan sinyal yang tersedia atau kurang lengkap dengan asal bukti. |
| Jam Hidup Digital | Heatmap 7 hari × 24 jam dengan zona waktu, jumlah posting dan contoh jam aktif. Gunakan timestamp posting publik dari akun terkonfirmasi. |
| Interest Cloud | Word cloud dan grafik bobot topik dari bio/posting terkonfirmasi. Tampilkan versi kamus dan rujukan bukti pada hasil produksi. |
| Passport Ringkas | Pratinjau satu halaman berisi foto publik jika tersedia, akun terverifikasi, statistik aktivitas, minat, dan metodologi. Ekspor PDF/XLSX baru diaktifkan pada Tahap 6. |

## Target teknis

- React 18, Vite 5, TypeScript strict, Zod, TanStack Query, Zustand, Tailwind 3.4. Wireframe Tahap 1 memakai state komponen karena belum ada API dan state lintas halaman.
- FastAPI 0.115, Pydantic v2, SQLAlchemy 2.0 async, Alembic, PostgreSQL. Tahap 1 memakai SQLAlchemy dan Alembic untuk migrasi serta Pydantic untuk kontrak registry.
- Respons validasi API 422 menggunakan `application/problem+json` dengan model RFC 7807.
- Probe matcher dan engine keyword wajib punya tes unit red→green, golden fixture dan coverage minimal 70% ketika kedua engine tersedia.
- UI menggunakan Inter dan JetBrains Mono dengan warna dasar `#080D14` dan `#111827`, serta aksen `#4ADE80` dan `#22D3EE`. Logo MARGONO tampil di navigasi dan splash menampilkan singkatan lengkap.

## Desain data Tahap 1

| Kelompok | Tabel dan hubungan |
| --- | --- |
| Identitas dan persetujuan | `users` memiliki `subjects`. `consent_events` menyimpan versi, tujuan, pemberian dan penarikan persetujuan. `scan_runs` mereferensikan consent milik subjek yang sama. Status consent terkini, persetujuan yang dapat dibuktikan, dan akses per pengguna diperiksa di transaksi layanan Tahap 2–3. |
| Kandidat dan bukti | `osint_records` menyimpan kandidat unik per subjek, platform, dan identifier kanonis. Status final mengharuskan reviewer dan waktu review. `record_evidence` menyimpan jenis, URL, waktu observasi dan payload JSONB dari sumber publik. `probe_cache` menyimpan metadata probe dan menetapkan kedaluwarsa tepat 24 jam, tanpa nama/email subjek atau cuplikan konten. |
| Kamus versi DB | `keyword_rule_sets` memberi nomor versi. `keyword_rules` mengikat istilah normal, topik dan bobot positif ke versi tersebut. Versi terbit diperlakukan sebagai immutable oleh layanan Tahap 5. |
| Laporan dan provenance | `reports` mencatat subjek, zona waktu, versi kamus dan metode. `report_fields` menyimpan nilai per field. `report_field_sources` merujuk bukti dari subjek yang sama dan mencatat kontribusinya. Layanan Tahap 5 membuat snapshot hanya dari bukti terkonfirmasi dan menangani invalidasi hasil setelah penarikan persetujuan. |

Registry awal memuat 25 pola profil publik ASCII serta aturan hash Gravatar. Pola mendeskripsikan URL kandidat, sehingga format yang valid belum menetapkan bahwa akun ada. Batas laju adalah default konservatif untuk engine mendatang dan dapat diturunkan mengikuti aturan platform. Bluesky hanya membentuk kandidat untuk namespace `bsky.social` pada Tahap 1. Handle Unicode, domain Bluesky kustom, dan profil yang memerlukan ID internal menunggu cakupan tambahan.
