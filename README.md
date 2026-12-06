# INHARA CAMP

Aplikasi administrasi penyewaan alat camping dengan role Admin.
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
Admin dapat mengelola akun Admin dan melihat audit trail di menu
**Pengguna & audit**. Password akun disimpan dalam bentuk hash PBKDF2; Admin
dapat mengganti password melalui sidebar.
Audit trail mencatat pembuatan dan pembatalan transaksi, barang masuk,
pembayaran, pengembalian, serta perubahan akun dan password.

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

Simpan `Logo Inhara.png` di folder yang sama dengan `app.py`. Logo digunakan
pada navigasi dan banner dashboard.

Buat file `.streamlit/secrets.toml` (lokal) atau atur **Secrets** pada pengaturan
aplikasi Streamlit Cloud. Contoh struktur tersedia di
`.streamlit/secrets.toml.example`. Bagian `[auth]` hanya digunakan untuk membuat
akun Admin pertama jika database belum memiliki pengguna. Setel untuk setiap
database baru (lokal dan cloud), gunakan password awal minimal 12 karakter,
lalu hapus
bagian `[auth]` dari Secrets setelah Admin pertama berhasil dibuat pada
database tersebut. Password selanjutnya dikelola di aplikasi dan hanya hash
yang disimpan di database. Jangan commit file `secrets.toml`.
Template hanya berisi konfigurasi login awal untuk SQLite lokal. Untuk
Streamlit Cloud, tambahkan bagian `[database]` dengan URI Supabase yang valid.

```toml
[auth]
username = "admin"
password = "GANTI_DENGAN_PASSWORD_KUAT"

[database]
url = "postgresql://postgres:KATA_SANDI@HOST:5432/postgres?sslmode=require"
```

Untuk penggunaan lokal, bagian `[database]` boleh dihilangkan agar aplikasi
menggunakan SQLite. Untuk Streamlit Cloud, buat proyek Supabase dan salin URI
PostgreSQL dari **Connect** pada dashboard Supabase ke `database.url` di
pengaturan **Secrets** Streamlit Cloud. Pilih koneksi **Session pooler** bila
Direct connection tidak dapat dijangkau dari jaringan Streamlit Cloud. Jangan
menaruh URI atau kata sandi database di kode atau repository.

```powershell
Copy-Item .streamlit\secrets.toml.example .streamlit\secrets.toml
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Buka `http://127.0.0.1:8501`. Server hanya menerima koneksi dari komputer ini.
Data disimpan dalam `inhara_camp.db` di folder aplikasi. Login menggunakan satu
akun Admin awal dari Streamlit Secrets; akun Admin tambahan dapat dibuat melalui
menu **Pengguna & audit**. Pada Streamlit Cloud, aplikasi memakai PostgreSQL
Supabase saat `database.url` tersedia; SQLite lokal
di lingkungan cloud tidak dijamin bertahan setelah aplikasi dimulai ulang.
Backup harian otomatis hanya berlaku untuk SQLite lokal. Aktifkan backup
database Supabase sebelum memakai data operasional.

## Pemeriksaan sebelum demo

Untuk pemeriksaan bersih, buat virtual environment baru, install
`requirements.txt`, siapkan Secrets yang sesuai, lalu jalankan
`python -m unittest -q` dan aplikasi. Alur demo: login Admin, catat barang
masuk dan penyewaan, catat pembayaran serta pengembalian, lalu periksa laporan
dan audit trail. Uji deployment Streamlit Cloud hanya
setelah menyiapkan PostgreSQL Supabase persisten dan backup database;
kredensial database tidak disimpan di repository.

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
