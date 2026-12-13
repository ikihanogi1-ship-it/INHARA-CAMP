# INHARA CAMP

Pengelolaan penyewaan alat camping perlu mencocokkan stok per unit dengan
jadwal sewa, pembayaran, dan pengembalian. Tanpa pencatatan terpadu, ketersediaan
alat, keterlambatan, dan riwayat tindakan lebih sulit dipantau. INHARA CAMP
menggabungkan proses tersebut dalam aplikasi dengan role Petugas, Kepala, dan
Owner.

> **URL aplikasi live:** [Buka INHARA CAMP](https://inhara-camp-mwqfknwrokuumfz5p35red.streamlit.app/).
> Screenshot halaman role Petugas, Kepala, dan Owner tersedia di
> `docs/screenshot/`. Uji manual/live untuk unduhan CSV dan alur transaksi/audit
> masih perlu dilengkapi sebelum pengumpulan; cakupan otomatis tercatat di
> `docs/03_hasil_pengujian.md`. `http://127.0.0.1` hanya alamat lokal.

## Anggota kelompok

| Anggota | NIM | Peran utama pada proyek |
|---|---|---|
| Iki Hanogi | 4.52.24.3.13 | Koordinasi, integrasi perbaikan UTS, analisis kebutuhan bisnis dan rancangan akses/KPI |
| Muhammad Aufa Hanif | 4.52.24.3.17 | Skema database, keamanan akun, otorisasi backend, audit transaksi dan seed simulasi |
| Nadia Khairunnisa | 4.52.24.3.18 | Antarmuka Streamlit, Dasbor Owner, visualisasi, laporan dan ekspor CSV |
| Rangga Putra Winawan | 4.52.24.3.23 | Pengujian pytest/black-box, dokumentasi pengguna, bukti uji dan persiapan deployment |

## Tiga peran dan akun demo

| Peran | Ringkasan akses | Username demo | Sandi simulasi |
|---|---|---|---|
| Petugas | Menjalankan penyewaan, pembayaran, pengembalian, dan melihat data operasional; tidak dapat mengubah master atau membatalkan transaksi. | `petugas` | `inharapetugas1` |
| Kepala | Memiliki akses Petugas serta mengelola master data, membatalkan transaksi dengan alasan, dan mengelola akun. | `kepala` | `inharakepala1` |
| Owner | Membaca Dasbor Owner dan mengunduh rekap periode; tidak dapat mengubah data bisnis. | `owner` | `inharaowner1` |

Kredensial tersebut khusus untuk aplikasi dan data simulasi publik. Jangan
gunakan pada aplikasi atau sistem produksi. Akun Petugas/Owner dibuat otomatis
pada setiap startup jika `[demo_accounts]` dikonfigurasi dan username belum
terdaftar, termasuk pada database yang sudah berisi transaksi. Akun yang sudah
ada tidak diubah atau di-reset. Jika akun yang dikonfigurasi berstatus nonaktif
atau memiliki peran berbeda, aplikasi mencatat peringatan dan tetap dapat
dibuka; Kepala dapat mengelolanya melalui **Pengguna & audit**. Untuk
memulihkan akses Kepala, tambahkan
`kepala_username` dan `kepala_password` opsional dengan username baru ke
`[demo_accounts]`; akun tersebut akan dibuat tanpa mengubah akun lama.

Fitur meliputi data kategori dan alat, identitas penyewa, ketersediaan stok per
periode, perhitungan biaya sewa, pengembalian, denda keterlambatan, serta ekspor
riwayat transaksi ke CSV. Menu **Transaksi** menyediakan tab **Penyewaan**,
**Pengembalian**, dan **Pembayaran**. Pengembalian alat dapat dicatat per unit;
transaksi selesai setelah semua unit dikembalikan. Menu **Laporan** menyajikan
riwayat dan rincian melalui tab **Daftar transaksi** dan **Rincian & nota**.
Transaksi penyewaan yang belum dimulai dapat dibatalkan dari **Laporan**.
Transaksi batal beserta nota, rincian, dan catatan pembayarannya tetap tersimpan
di riwayat; unit yang dipesan kembali tersedia.
Nota transaksi dan nota untuk setiap pembayaran, uang jaminan, atau
pengembaliannya dapat diunduh sebagai PDF atau JPG dengan logo INHARA.
Identitas penyewa juga dapat dikelola
melalui menu tersendiri, selain dicatat saat membuat penyewaan.
Petugas dapat mencatat barang masuk, penyewaan, pembayaran, dan pengembalian,
serta melihat inventaris, ringkasan operasional, dan laporan. Petugas tidak
dapat mengubah data barang atau membatalkan transaksi. Kepala memiliki seluruh
akses Petugas, dapat mengelola inventaris dan data penyewa, membatalkan transaksi,
serta mengelola akun Petugas dan Owner dan audit trail melalui **Pengguna &
audit**. Owner hanya dapat membuka **Dasbor Owner** yang bersifat baca-saja.
Setiap pengguna dapat mengganti password akunnya sendiri melalui sidebar.
Password akun disimpan dalam bentuk hash PBKDF2.
Audit trail mencatat pembuatan dan pembatalan transaksi, perubahan kategori,
alat dan identitas penyewa, barang masuk, pembayaran, pengembalian, serta
perubahan akun dan password.

Status perlengkapan pada menu **Data alat** ditampilkan untuk setiap unit dengan
kode unik: **Tersedia**, **Akan datang**, **Sedang disewa**, **Terlambat**,
**Dikembalikan hari ini**, atau **Tidak aktif**. Riwayat transaksi menunjukkan
kode unit yang dialokasikan ke penyewa. Ringkasan menampilkan aktivitas dan
ketersediaan alat yang penting; ketersediaan alat hari ini dan riwayat transaksi
dapat dicari berdasarkan nama atau kategori dan kode/nama/telepon penyewa.
Ringkasan dan laporan dapat difilter berdasarkan rentang tanggal sewa; ekspor
CSV pada laporan mengikuti periode yang dipilih.
Menu **Inventaris** menyatukan tab **Data alat**, **Kategori**, dan **Barang
masuk**. Stok awal ditetapkan saat alat dibuat, sedangkan penambahan stok
berikutnya dicatat lewat **Barang masuk** dengan tanggal, nota/catatan, jumlah
per alat, dan pembaruan stok otomatis. Daftar alat juga dapat dicari berdasarkan
kode, nama, atau kategori.
Identitas penyewa baru dicatat saat membuat penyewaan melalui menu
**Transaksi**. Menu **Identitas penyewa** digunakan untuk melihat, mengubah,
dan menghapus data yang sudah tercatat. Saat membuat penyewaan, pembayaran
dapat dipilih **Lunas** atau **DP**; DP minimal 50% dari total biaya sewa.
Jika memilih DP, sisa tagihan dibayar sekaligus sebagai pelunasan dengan
metode Tunai atau QRIS. Pelunasan dapat dicatat dari tab **Pembayaran** pada menu
**Transaksi**. Riwayat transaksi menampilkan metode, nominal dibayar, sisa
tagihan, dan status DP atau lunas. Transaksi tanpa catatan pembayaran
ditandai **Belum dicatat**; data pembayaran lama tidak ditebak atau diubah
otomatis. Uang jaminan dicatat terpisah dari tagihan;
nominal pengembaliannya otomatis mengikuti saldo jaminan yang tersisa setelah
semua unit dikembalikan. Backup database otomatis dibuat saat aplikasi dibuka
pertama kali setiap hari dan disimpan pada folder `backups` (maksimal 30 file).
Tanggal pada tampilan dan ekspor laporan menggunakan format `DD-MM-YYYY`.
Untuk memulihkan backup, hentikan aplikasi terlebih dahulu lalu salin file
backup yang dipilih menjadi `inhara_camp.db`.

## Menjalankan aplikasi

Target Python sesuai modul adalah **Python 3.12**. Dependensi Streamlit
ditetapkan pada rentang **`>=1.50,<2.0`**; seluruh dependensi aplikasi dan
pengujian dicatat di `requirements.txt`. Periksa versi terpasang dengan
`python --version` dan `python -m streamlit --version`.
Tes otomatis yang sudah tercatat dijalankan dengan Python 3.13.14; pengujian
ulang pada Python 3.12 tetap perlu dilakukan sebelum menyatakan kompatibilitas
versi target modul.

### Struktur folder

```text
INHARA-CAMP/
├── app.py                         # Aplikasi Streamlit dan logika bisnis
├── seed_simulation.py             # Pengisi transaksi simulasi multi-periode
├── test_app.py                    # Tes otomatis pytest
├── requirements.txt               # Dependensi aplikasi dan pengujian
├── Logo Inhara.png                # Logo aplikasi
├── .streamlit/
│   └── secrets.toml.example       # Contoh Secrets untuk akun demo
└── docs/
    ├── 01_erd_dan_kamus_data.md
    ├── 02_rancangan_akses_dan_dasbor.md
    ├── 03_hasil_pengujian.md
    ├── 04_panduan_pengguna.md
    ├── erd_inhara_camp.png
    └── screenshot/
        ├── Dasbor Role kepala.png
        ├── Dasbor Role petugas.png
        ├── Dasbor Role owner.png
        └── Tim Pengembang NIM.png
```

Database lokal `inhara_camp.db`, Secrets lokal, virtual environment, dan backup
tidak disimpan di Git.

Simpan `Logo Inhara.png` di folder yang sama dengan `app.py`. Logo digunakan
pada navigasi dan banner dashboard.

Buat file `.streamlit/secrets.toml` (lokal) atau atur **Secrets** pada pengaturan
aplikasi Streamlit Cloud. Contoh khusus demo tersedia di
`.streamlit/secrets.toml.example`; isinya adalah kredensial publik simulasi,
bukan untuk produksi. Bagian `[auth]` hanya digunakan untuk membuat akun Kepala
pertama jika database belum memiliki Kepala aktif; mengubahnya tidak mereset
akun Kepala yang sudah ada. Akun demo yang dikonfigurasi dibuat hanya jika
username belum digunakan. Gunakan username baru untuk memulihkan akses jika
sandi akun lama tidak diketahui. Password disimpan di database hanya sebagai
hash. Jangan commit file `secrets.toml`. Untuk Streamlit Cloud, salin `[auth]`
dan `[demo_accounts]` ke **Secrets**. Bagian `[database]` bersifat opsional:
tanpanya aplikasi memakai SQLite; jika digunakan, isikan URI PostgreSQL yang
valid. Semua data live tetap harus berupa simulasi.

```toml
[auth]
username = "kepala"
password = "inharakepala1"

[demo_accounts]
petugas_username = "petugas"
petugas_password = "inharapetugas1"
owner_username = "owner"
owner_password = "inharaowner1"

# Optional additional Kepala account; use a new username if needed.
# kepala_username = "kepala_baru"
# kepala_password = "ganti-dengan-sandi-kuat-minimal-12-karakter"
```

Kredensial pada contoh adalah akun demo publik yang hanya boleh dipakai untuk
data simulasi. SQLite dapat digunakan secara lokal maupun pada Streamlit Cloud.
Penyimpanan SQLite di hosting gratis dapat bersifat sementara; aplikasi harus
mengisi ulang data simulasi saat database kosong. PostgreSQL/Supabase hanya
opsi jika memerlukan penyimpanan persisten. Jangan menaruh URI database
produksi di kode atau repository.

```powershell
Copy-Item .streamlit\secrets.toml.example .streamlit\secrets.toml
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python --version
python -m streamlit --version
python -m pytest -q
python seed_simulation.py
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Buka `http://127.0.0.1:8501`. Server hanya menerima koneksi dari komputer ini.
Pada clone baru, database belum ada karena file database lokal diabaikan Git.
Jalankan `python seed_simulation.py` untuk membuat skema dan data simulasi
multi-periode sebelum menjalankan aplikasi. Jika `inhara_camp.db` sudah ada,
buat backup terlebih dahulu; jangan menghapus database yang berisi transaksi
yang ingin dipertahankan.
Seeder hanya mengisi database yang belum memiliki transaksi dan tidak
menghapus atau menimpa transaksi yang ada. Saat aplikasi pertama kali
dijalankan pada database baru, katalog dan transaksi simulasi lintas periode
dibuat otomatis. Data disimpan dalam `inhara_camp.db` di folder aplikasi.
Login menggunakan satu
akun Kepala awal dari Streamlit Secrets; Kepala dapat membuat akun Petugas dan
Owner melalui menu **Pengguna & audit**. Akun dari `[demo_accounts]` akan
dipastikan tersedia setiap startup bila username belum terpakai; sandi akun
yang sudah ada tidak diubah. Pada Streamlit Cloud, aplikasi memakai PostgreSQL
Supabase saat `database.url` tersedia; jika tidak, aplikasi memakai SQLite.
File SQLite pada hosting gratis dapat hilang setelah sleep atau redeploy, jadi
pastikan database kosong otomatis diisi lagi dengan data simulasi saat startup.
Database lama dimigrasikan dengan mengubah role Admin menjadi Kepala tanpa
menonaktifkan akun Petugas yang sudah ada. Backup harian otomatis hanya berlaku
untuk SQLite lokal. Jika memakai Supabase untuk data persisten, atur backup
database di Supabase.

## Pemeriksaan sebelum demo

Untuk pemeriksaan bersih, buat virtual environment baru, install
`requirements.txt`, siapkan Secrets yang sesuai, lalu jalankan
`python -m pytest -q` dan aplikasi. Alur demo: login Kepala, catat barang
masuk dan penyewaan, catat pembayaran serta pengembalian, lalu periksa laporan
dan audit trail. Owner membaca Dasbor Keputusan Bisnis, membandingkan periode,
melihat peringkat/prioritas, dan mengunduh CSV. SQLite cukup untuk demo sesuai
modul selama data simulasi otomatis tersedia saat database kosong. PostgreSQL
dan backup persisten adalah opsi, bukan syarat deployment UAS.

Dokumen ERD, rancangan hak akses/dasbor, skenario pengujian, dan panduan
pengguna berada di `docs/`. Lengkapi hasil aktual dan bukti uji manual pada
`docs/03_hasil_pengujian.md`, kemudian simpan tangkapan layar di
`docs/screenshot/`.

## Sumber dan Alat Bantu

- Soal Project UAS Pemrograman Bisnis dan Perancangan Sistem Administrasi,
  Semester Gasal 2026/2027.
- [Dokumentasi Streamlit](https://docs.streamlit.io/), [dokumentasi Python](https://docs.python.org/3/),
  [dokumentasi SQLite](https://www.sqlite.org/docs.html), [dokumentasi Supabase](https://supabase.com/docs),
  dan [dokumentasi pytest](https://docs.pytest.org/) digunakan sebagai rujukan
  teknis.
- GitHub Copilot digunakan sebagai alat bantu untuk peninjauan dan implementasi
  kode serta dokumentasi; hasilnya tetap perlu diperiksa dan dipahami oleh
  anggota kelompok.

Saat pertama kali dijalankan, aplikasi menambahkan katalog contoh berisi
kategori dan perlengkapan camping (tenda, tidur, memasak, penerangan, carrier,
furnitur, makan-minum, navigasi/keselamatan dasar, serta perlengkapan hujan).
Stok contoh alat disiapkan sekitar 15–20 unit per jenis. Stok dan tarif awal
hanya contoh/perkiraan, bukan rekomendasi harga pasar; sesuaikan dengan barang
dan harga sewa aktual melalui menu **Inventaris**.
Katalog contoh hanya diisikan sekali dan tidak mengubah alat yang sudah ada.
Data perlengkapan menggunakan **Nama alat** dan **Kategori**. Pada pengelolaan
kategori, gunakan **Nama kategori** dan **Keterangan**.

Setiap unit stok memiliki kode unik, misalnya `ALT001-001`, `ALT001-002`.
Status inventaris ditampilkan per kode unit, dan kode unit yang dialokasikan
akan muncul pada rincian transaksi penyewaan.
