# Hasil pengujian

## Skenario black-box

Jalankan skenario melalui aplikasi dengan database simulasi. Status tidak
ditandai lulus hanya berdasarkan screenshot; lengkapi tiap skenario dan bukti
manual (misalnya hasil unduh CSV) sebelum pengumpulan.

| No. | Kondisi awal | Langkah / input | Hasil yang diharapkan | Hasil aktual | Status / bukti |
|---:|---|---|---|---|---|
| 1 | Akun demo aktif tersedia | Login dengan username dan sandi Petugas yang benar | Beranda operasional tampil | Pengguna mengonfirmasi login Petugas berhasil; halaman Ringkasan tersedia pada screenshot live. | Login lulus; penolakan akses server diuji terpisah |
| 2 | Halaman login | Masukkan sandi salah | Login ditolak, data tidak berubah | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 3 | Sudah login | Ganti sandi sendiri dengan sandi saat ini benar dan konfirmasi cocok | Sandi baru dapat dipakai, sandi lama ditolak | Belum diuji manual | Belum diuji; lampirkan audit |
| 4 | Login sebagai Petugas | Buka inventaris, transaksi, dan laporan | Akses operasional tersedia | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 5 | Login sebagai Petugas | Coba mengubah master atau membatalkan transaksi | Ditolak backend; data tetap sama | Belum diuji manual | Belum diuji; catat data sebelum/sesudah |
| 6 | Login sebagai Kepala | Buat akun demo dan ubah master | Aksi berhasil dan tercatat | Login Kepala dikonfirmasi berhasil; screenshot live memperlihatkan Ringkasan dan menu Pengguna & audit. Aksi dan audit belum diverifikasi. | Login lulus; uji aksi dan audit masih pending |
| 7 | Login sebagai Owner | Coba membuat/mengubah/membatalkan transaksi | Tidak tersedia; data tetap sama | Belum diuji manual | Belum diuji; catat data sebelum/sesudah |
| 8 | Login sebagai Owner | Buka dasbor dan unduh CSV | Hanya ringkasan/ekspor baca-saja tampil | Login Owner dikonfirmasi berhasil dan dasbor terlihat pada screenshot live. Sidebar menyatakan data tersimpan di SQLite lokal; unduhan CSV belum dikonfirmasi. | Login/dasbor lulus; CSV dan pengisian ulang saat database kosong belum dikonfirmasi |
| 9 | Stok alat tersedia | Catat transaksi dengan tanggal dan jumlah valid | Transaksi tercatat dan unit teralokasi | Belum diuji manual | Belum diuji; lampirkan kode transaksi |
| 10 | Transaksi sewa belum dimulai | Kepala membatalkan dengan alasan | Status batal, pembuat/pembatal/waktu/alasan tersimpan | Belum diuji manual | Belum diuji; lampirkan riwayat |
| 11 | Ada transaksi batal | Lihat laporan dan ketersediaan unit | Riwayat tidak terhapus; unit tersedia lagi | Belum diuji manual | Belum diuji; lampirkan riwayat |
| 12 | Data lintas bulan tersedia | Pilih bulan penuh lalu bulan sampai tanggal setara | Periode dan pembanding setara; KPI kondisi saat ini tetap | Belum diuji manual | Belum diuji; lampirkan kedua tampilan |
| 13 | Pilih periode tanpa transaksi | Tampilkan dasbor | Pesan periode kosong; angka nol; tidak ada error | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 14 | Pembanding tidak memiliki transaksi | Bandingkan dengan periode berisi transaksi | Tidak membagi nol atau menampilkan persentase palsu | Belum diuji manual | Belum diuji; lampirkan screenshot |
| 15 | Periode berisi transaksi | Cocokkan kartu, grafik, ranking, dan CSV | Sumber/total konsisten; transaksi batal dikecualikan | Belum diuji manual | Belum diuji; simpan CSV dan hitung ulang |

## Bukti screenshot live

- [Kepala — Ringkasan](<screenshot/Dasbor Role kepala.png>)
- [Petugas — Ringkasan](<screenshot/Dasbor Role petugas.png>)
- [Owner — Dasbor Owner](<screenshot/Dasbor Role owner.png>)

Screenshot membuktikan halaman role tersebut tampil, tetapi tidak membuktikan
sendiri bahwa setiap operasi ditolak di backend untuk role yang tidak berwenang.

## Uji otomatis

Tes otomatis berada di `test_app.py` dan dijalankan dengan:

```powershell
python -m pytest -q
```

Hasil terakhir pada environment lokal: **51 passed**. Tes mencakup hash sandi,
otorisasi server, pembatalan dan migrasi jejak aktor, periode pembanding,
penanganan pembanding nol, seed simulasi idempoten, kesesuaian rekap CSV, serta
render Dasbor Owner melalui Streamlit AppTest. Tes ini belum menggantikan
skenario manual pada tabel di atas.

## Instalasi bersih dan live

Instalasi bersih pada folder baru belum diverifikasi. URL [INHARA CAMP di
Streamlit Community Cloud](https://inhara-camp-mwqfknwrokuumfz5p35red.streamlit.app/)
menampilkan halaman role pada screenshot di atas. Sidebar menunjukkan SQLite
lokal, yang sesuai untuk hosting gratis menurut modul; persistensi tidak
dijamin. Pastikan data simulasi terisi otomatis saat database kosong.
Unduhan CSV, penolakan operasi lintas role, skenario transaksi, dan uji melalui
browser incognito masih perlu diverifikasi sebelum pengumpulan.
