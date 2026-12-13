# Rancangan akses dan Dasbor Keputusan Bisnis

## Matriks hak akses

| Tindakan | Petugas | Kepala | Owner | Alasan bisnis |
|---|---:|---:|---:|---|
| Lihat inventaris dan riwayat operasional | Ya | Ya | Tidak | Petugas/Kepala bekerja pada proses harian; Owner membaca ringkasan bisnis. |
| Catat penyewaan, pembayaran, pengembalian, barang masuk | Ya | Ya | Tidak | Pencatatan dilakukan peran operasional. |
| Ubah master alat, kategori, dan penyewa | Tidak | Ya | Tidak | Perubahan master dipusatkan pada pengawas. |
| Batalkan transaksi dengan alasan | Tidak | Ya | Tidak | Mencegah perubahan tanpa jejak dan pemisahan tugas. |
| Kelola akun Petugas/Owner | Tidak | Ya | Tidak | Pengelolaan akun dibatasi kepada Kepala. |
| Baca Dasbor Owner dan unduh rekap CSV | Tidak | Tidak | Ya | Owner memperoleh ringkasan baca-saja untuk keputusan. |
| Ganti sandi sendiri | Ya | Ya | Ya | Setiap pemilik akun mengelola kredensialnya sendiri. |

Otorisasi bisnis diperiksa oleh fungsi backend, selain pembatasan menu. Owner
tidak memperoleh izin operasional dengan menyembunyikan atau menampilkan tombol.

## Empat pertanyaan uji dasbor

1. **Siapa pembacanya dan keputusan apa?** Owner memantau penyewaan dan kondisi
   alat; ia memutuskan tindak lanjut penyewaan terlambat dan kesiapan alat.
2. **Apa rumus KPI dan sumbernya?** KPI periode adalah jumlah transaksi bukan
   batal (`COUNT(DISTINCT transaction_id)`) dan nilai sewa bukan batal
   (`SUM(rental_details.subtotal)`) berdasarkan tanggal sewa. Daftar transaksi
   dipilih dari `rental_transactions`; status `Dibatalkan` dikecualikan.
   Ranking alat juga diagregasi dari rincian nonbatal periode yang sama.
3. **Periode dan pembanding apa?** Pilih bulan penuh dibanding bulan penuh
   sebelumnya, atau tanggal awal bulan sampai tanggal setara dibanding bulan
   sebelumnya sampai tanggal yang sama. Tanggal akhir pembanding disesuaikan
   dengan jumlah hari bulan tersebut. KPI kondisi saat ini (terlambat dan unit
   tersedia) tidak mengikuti filter periode.
4. **Tindak lanjut dan cara memeriksa hasil?** Hubungi penyewa yang terlambat;
   cek fisik dan ketersediaan alat yang paling sering disewa. Verifikasi pada
   Laporan operasional setelah pembaruan.

## KPI, visual, dan ekspor

| KPI | Jenis | Sumber/rumus |
|---|---|---|
| Penyewaan tidak batal | Periode | Jumlah transaksi yang tanggal sewanya di periode, status bukan `Dibatalkan` (termasuk yang selesai). |
| Nilai sewa tidak batal | Periode | Jumlah `rental_details.subtotal` untuk transaksi bukan batal periode. |
| Terlambat | Kondisi saat ini | Transaksi bukan batal/selesai dengan `due_date` sebelum hari ini. |
| Unit tersedia | Kondisi saat ini | Jumlah unit tersedia hari ini dibanding stok total. |

Grafik batang membandingkan nilai sewa periode terpilih dengan pembanding
setara; sumbu dimulai dari nol dan satuannya Rupiah. Tabel peringkat dan daftar
prioritas memakai transaksi periode/keadaan saat ini sesuai judulnya. CSV Owner berisi baris rincian alat per transaksi bukan batal periode terpilih;
jumlah seluruh `Subtotal nonbatal (Rp)` sama dengan KPI nilai sewa. Jika periode kosong atau
pembanding bernilai nol, aplikasi menampilkan keterangan dan tidak membuat
persentase perubahan.
