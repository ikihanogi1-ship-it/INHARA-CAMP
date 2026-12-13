# Hasil pengujian

## Skenario black-box

Jalankan skenario melalui aplikasi dengan database simulasi. Status tidak
ditandai lulus hanya berdasarkan screenshot; lengkapi tiap skenario dan bukti
manual (misalnya hasil unduh CSV) sebelum pengumpulan.

| No. | Kondisi awal | Langkah / input | Hasil yang diharapkan | Hasil aktual | Status / bukti |
|---:|---|---|---|---|---|
| 1 | Akun demo aktif tersedia | Login dengan username dan sandi Petugas yang benar | Beranda operasional tampil | Login Petugas dikonfirmasi berhasil oleh pengguna dan berhasil pada clone bersih; Ringkasan tampil. Screenshot live tersedia. | Login lulus; penolakan akses server diuji terpisah |
| 2 | Halaman login | Masukkan sandi salah | Login ditolak, data tidak berubah | Login dengan akun uji dan sandi salah ditolak UI clone dengan pesan kesalahan; sesi tidak terbentuk. | Lulus pada clone lokal; belum diulang di URL live |
| 3 | Sudah login | Ganti sandi sendiri dengan sandi saat ini benar dan konfirmasi cocok | Sandi baru dapat dipakai, sandi lama ditolak | Form ganti sandi pada clone menampilkan konfirmasi berhasil. Tes pytest memeriksa hash sandi baru, sandi lama tidak cocok, dan audit tercatat. | Parsial; UI berhasil di clone, uji login ulang manual belum dilakukan |
| 4 | Login sebagai Petugas | Buka inventaris, transaksi, dan laporan | Akses operasional tersedia | Ketiga halaman berhasil dibuka dari menu Petugas pada clone bersih. | Lulus pada clone lokal; belum diulang di URL live |
| 5 | Login sebagai Petugas | Coba mengubah master atau membatalkan transaksi | Ditolak backend; data tetap sama | Tes pytest menolak pembatalan oleh Petugas dan perubahan transaksi/stok oleh role tak berizin tanpa perubahan data. Uji UI manual belum dilakukan. | Otomatis lulus; uji black-box UI masih pending |
| 6 | Login sebagai Kepala | Buat akun demo dan ubah master | Aksi berhasil dan tercatat | Kepala berhasil membuka Pengguna & audit dan membuat akun uji pada clone; akun dan aksi pembuatan tercatat. Perubahan master belum diuji. | Parsial; login dan kelola akun berhasil, ubah master masih pending |
| 7 | Login sebagai Owner | Coba membuat/mengubah/membatalkan transaksi | Tidak tersedia; data tetap sama | Menu Owner hanya menampilkan Dasbor Owner; pytest juga menolak aksi operasional Owner tanpa perubahan data. Uji UI manual belum dilakukan. | Otomatis/menu lulus; uji black-box UI masih pending |
| 8 | Login sebagai Owner | Buka dasbor dan unduh CSV | Hanya ringkasan/ekspor baca-saja tampil | Dasbor Owner tampil di clone dengan KPI, grafik, peringkat, prioritas, dan tombol CSV. Tes pytest memeriksa konsistensi rekap/CSV; unduhan file melalui UI belum terkonfirmasi. | Parsial; dasbor lulus, unduhan CSV UI dan pengisian ulang live belum dikonfirmasi |
| 9 | Stok alat tersedia | Catat transaksi dengan tanggal dan jumlah valid | Transaksi tercatat dan unit teralokasi | Pytest `test_saving_rental_snapshots_current_rate_and_rejects_overbooking` lulus; UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 10 | Transaksi sewa belum dimulai | Kepala membatalkan dengan alasan | Status batal, pembuat/pembatal/waktu/alasan tersimpan | Pytest `test_cancelling_future_transaction_preserves_history_and_releases_units` dan `test_cancelling_transaction_requires_reason_and_precedes_rental_date` lulus; UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 11 | Ada transaksi batal | Lihat laporan dan ketersediaan unit | Riwayat tidak terhapus; unit tersedia lagi | Pytest `test_cancelling_future_transaction_preserves_history_and_releases_units` lulus; UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 12 | Data lintas bulan tersedia | Pilih bulan penuh lalu bulan sampai tanggal setara | Periode dan pembanding setara; KPI kondisi saat ini tetap | Pytest `test_owner_comparison_period_matches_full_or_partial_month` lulus; filter UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 13 | Pilih periode tanpa transaksi | Tampilkan dasbor | Pesan periode kosong; angka nol; tidak ada error | Pytest `test_owner_empty_period_is_zero_and_csv_contains_only_headers` lulus; filter UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 14 | Pembanding tidak memiliki transaksi | Bandingkan dengan periode berisi transaksi | Tidak membagi nol atau menampilkan persentase palsu | Pytest `test_owner_comparison_never_invents_percentage_when_baseline_is_zero` lulus; filter UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |
| 15 | Periode berisi transaksi | Cocokkan kartu, grafik, ranking, dan CSV | Sumber/total konsisten; transaksi batal dikecualikan | Pytest `test_owner_summary_and_csv_use_the_same_active_transactions` lulus; unduhan dan hitung ulang UI manual belum dijalankan. | Otomatis lulus; black-box UI pending |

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

Pada 13 Desember 2026, **51 tes lulus** (`51 passed`) pada Python 3.13.14,
baik di environment kerja maupun clone bersih. Tes mencakup hash/ganti sandi,
otorisasi server, pembatalan dan jejak aktor, periode pembanding, pembanding
nol, seed simulasi idempoten, kesesuaian rekap CSV, serta render Dasbor Owner
melalui Streamlit AppTest. Clone bersih berhasil memasang `requirements.txt`,
menjalankan pytest, dan mengisi seed simulasi multi-periode. Tes otomatis ini
tidak menggantikan skenario black-box UI atau demo live end-to-end.

## Instalasi bersih dan live

Clone bersih dari cabang `main` berhasil diuji pada Python 3.13.14: instalasi
dependensi, 51 tes, seed multi-periode, startup Streamlit, dan health endpoint
berhasil. Python 3.12.10 sudah terpasang dan ketiga berkas Python lolos
pemeriksaan sintaks, tetapi instalasi dependensi pada clone Python 3.12 timeout
saat mengunduh wheel dari PyPI; pytest dan seed pada versi target belum dijalankan.
URL [INHARA CAMP di Streamlit Community
Cloud](https://inhara-camp-mwqfknwrokuumfz5p35red.streamlit.app/) dan login
semua role dikonfirmasi pengguna; sidebar menunjukkan SQLite lokal, yang sesuai
untuk hosting gratis menurut modul, tetapi persistensi tidak dijamin. Unduhan
CSV melalui UI, skenario transaksi/pembatalan live, akses incognito, dan demo
end-to-end dari URL live masih perlu diverifikasi.
