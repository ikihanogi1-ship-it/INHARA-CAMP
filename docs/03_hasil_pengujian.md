# Hasil pengujian

## Skenario black-box

Jalankan skenario melalui aplikasi lokal setelah mengisi database simulasi.
Kolom aktual/status di bawah sengaja belum ditandai lulus sebelum demonstrasi
manual; lengkapi bukti (misalnya tangkapan layar atau hasil unduh CSV) sebelum
pengumpulan.

| No. | Kondisi awal | Langkah / input | Hasil yang diharapkan | Hasil aktual | Status / bukti |
|---:|---|---|---|---|---|
| 1 | Akun demo aktif tersedia | Login dengan username dan sandi Petugas yang benar | Beranda operasional tampil | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 2 | Halaman login | Masukkan sandi salah | Login ditolak, data tidak berubah | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 3 | Sudah login | Ganti sandi sendiri dengan sandi saat ini benar dan konfirmasi cocok | Sandi baru dapat dipakai, sandi lama ditolak | Belum diuji manual | Belum diuji; lampirkan audit |
| 4 | Login sebagai Petugas | Buka inventaris, transaksi, dan laporan | Akses operasional tersedia | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 5 | Login sebagai Petugas | Coba mengubah master atau membatalkan transaksi | Ditolak backend; data tetap sama | Belum diuji manual | Belum diuji; catat data sebelum/sesudah |
| 6 | Login sebagai Kepala | Buat akun demo dan ubah master | Aksi berhasil dan tercatat | Belum diuji manual | Belum diuji; lampirkan audit |
| 7 | Login sebagai Owner | Coba membuat/mengubah/membatalkan transaksi | Tidak tersedia; data tetap sama | Belum diuji manual | Belum diuji; catat data sebelum/sesudah |
| 8 | Login sebagai Owner | Buka dasbor dan unduh CSV | Hanya ringkasan/ekspor baca-saja tampil | Dasbor Owner tampil pada preview lokal: 2 transaksi, Rp200.000, 1 terlambat, 354/355 unit tersedia; tombol ekspor periode dan tabel terlihat. Unduhan file belum terkonfirmasi. | Parsial; kontrol terlihat, simpan bukti unduhan sebelum pengumpulan |
| 9 | Stok alat tersedia | Catat transaksi dengan tanggal dan jumlah valid | Transaksi tercatat dan unit teralokasi | Belum diuji manual | Belum diuji; lampirkan kode transaksi |
| 10 | Transaksi sewa belum dimulai | Kepala membatalkan dengan alasan | Status batal, pembuat/pembatal/waktu/alasan tersimpan | Belum diuji manual | Belum diuji; lampirkan riwayat |
| 11 | Ada transaksi batal | Lihat laporan dan ketersediaan unit | Riwayat tidak terhapus; unit tersedia lagi | Belum diuji manual | Belum diuji; lampirkan riwayat |
| 12 | Data lintas bulan tersedia | Pilih bulan penuh lalu bulan sampai tanggal setara | Periode dan pembanding setara; KPI kondisi saat ini tetap | Belum diuji manual | Belum diuji; lampirkan kedua tampilan |
| 13 | Pilih periode tanpa transaksi | Tampilkan dasbor | Pesan periode kosong; angka nol; tidak ada error | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 14 | Pembanding tidak memiliki transaksi | Bandingkan dengan periode berisi transaksi | Tidak membagi nol atau menampilkan persentase palsu | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 15 | Periode berisi transaksi | Cocokkan kartu, grafik, ranking, dan CSV | Sumber/total konsisten; transaksi batal dikecualikan | Belum diuji manual | Belum diuji; simpan CSV dan hitung ulang |

## Uji otomatis

Tes otomatis berada di `test_app.py` dan dijalankan dengan:

```powershell
python -m pytest -q
```

Hasil terakhir pada environment lokal: **49 passed**. Tes mencakup hash sandi,
otorisasi server, pembatalan dan migrasi jejak aktor, periode pembanding,
penanganan pembanding nol, seed simulasi idempoten, kesesuaian rekap CSV, serta
render Dasbor Owner melalui Streamlit AppTest. Tes ini belum menggantikan
skenario manual pada tabel di atas.

## Instalasi bersih dan live

Instalasi bersih pada folder baru belum diverifikasi. URL [INHARA CAMP di
Streamlit Community Cloud](https://inhara-camp-mwqfknwrokuumfz5p35red.streamlit.app/)
berhasil membuka halaman login. Login tiap role, operasi dengan database
Supabase, unduhan CSV, serta uji melalui browser incognito belum diverifikasi;
lengkapi hasil dan screenshot aktual sebelum pengumpulan.
