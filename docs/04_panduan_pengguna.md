# Panduan pengguna

Semua akun demo harus memakai data simulasi. Jangan gunakan akun atau sandi
produksi pada demo publik.

## Petugas

1. Login menggunakan akun Petugas.
2. Buka **Inventaris** untuk melihat alat dan mencatat barang masuk.
3. Buka **Transaksi** untuk mencatat penyewaan, pembayaran, atau pengembalian.
4. Buka **Laporan** untuk mencari riwayat transaksi dan mengunduh CSV/nota.
5. Petugas tidak dapat mengubah master, membatalkan transaksi, atau mengelola
   akun.

## Kepala

1. Login menggunakan akun Kepala.
2. Gunakan fitur operasional seperti Petugas.
3. Kelola kategori, alat, dan identitas penyewa pada **Inventaris** atau menu
   terkait.
4. Batalkan transaksi yang belum dimulai dengan mengisi alasan.
5. Gunakan **Pengguna & audit** untuk membuat/menonaktifkan akun dan meninjau
   jejak aksi.

## Owner

1. Login menggunakan akun Owner.
2. Pilih bulan dan jenis periode pada **Dasbor Owner**.
3. Baca KPI periode, KPI kondisi saat ini, pembanding, grafik, peringkat alat,
   dan prioritas transaksi terlambat.
4. Unduh rekap CSV periode terpilih untuk pemeriksaan ulang.
5. Owner hanya mendapat akses baca data bisnis dan tetap dapat mengganti sandi
   sendiri.

## Bukti visual

Screenshot halaman role live yang sudah tersedia:

- [Ringkasan Kepala](<screenshot/Dasbor Role kepala.png>)
- [Ringkasan Petugas](<screenshot/Dasbor Role petugas.png>)
- [Dasbor Owner](<screenshot/Dasbor Role owner.png>)
- [Tim Pengembang dan NIM](<screenshot/Tim Pengembang NIM.png>)

Screenshot menggunakan data simulasi. Bukti halaman role tidak menggantikan
pengujian otorisasi backend. Tambahkan screenshot pembatalan/audit Kepala dan
hasil unduh CSV setelah skenario tersebut diverifikasi.
