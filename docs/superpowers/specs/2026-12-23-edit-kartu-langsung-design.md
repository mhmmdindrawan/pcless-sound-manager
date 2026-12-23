# Rancangan: ubah isi microSD PCLess secara langsung

Tanggal: 2026-12-23. Status: **disetujui** (pilihan A).

## Tujuan

Satu aplikasi Windows/Linux yang mudah dipakai untuk menambah, mengubah nama, mengganti,
dan menghapus file suara di microSD board PCLess. Perkiraan pemakai (belum dikonfirmasi):
petugas non-teknis yang mengganti suara di lokasi.

Masalah di versi 0.1: Hapus hanya mengubah daftar di aplikasi, dan nama yang diubah tidak
sampai ke nama file di kartu.

## Yang diketahui dan yang belum

- Suara disimpan di microSD (kata pengguna). Protokol LAN yang diketahui tidak punya upload.
- Board memutar track berdasarkan nomor: `MT00001`.
- Pengguna belum pernah membuka kartunya. Menurutnya file biasanya `.wav` atau `.mp3`, dan
  namanya berasal dari daftar nomor + kalimat yang diucapkan.
- **Belum diketahui:** pola nama yang persis, dan apakah modul memilih track menurut nama
  file atau urutan penulisan. Karena itu aplikasi mengikuti kartu, tidak menebak.

## Pilihan cara kerja

| | Kelebihan | Kekurangan |
|---|---|---|
| **A. Kumpulkan perubahan, lalu simpan (disarankan)** | Bisa dibatalkan, satu backup per simpan | Satu klik tambahan |
| B. Kartu langsung berubah tiap klik | Lebih singkat | Salah klik langsung berdampak |

## Tampilan

```
 [ Suara di kartu ] [ Tes di board ] [ Pengaturan ] [ Catatan ]
 Kartu: [E:\ microSD v]                          [Muat ulang]
 [+ Tambah] [Ubah nama] [Ganti suara] [Hapus] [Dengar]
  No  Nama             File di kartu              Durasi  Status
  1   Selamat datang   0001_Selamat datang.wav    1,8 dtk Diubah
  2   Terima kasih     0002_Terima kasih.wav      1,2 dtk
  3   Kartu ditolak    0003_Kartu ditolak.wav     1,5 dtk Akan dihapus
 2 perubahan belum disimpan  [Pulihkan backup] [Batalkan] [SIMPAN KE KARTU]
```

Kolom "File di kartu" menampilkan nama file yang akan dihasilkan setelah disimpan.
Pintasan: F2 ubah nama, Delete hapus, Ctrl+S simpan; menu klik kanan berisi hal yang sama.

## Perilaku

1. **Muat.** Memilih kartu menampilkan semua file suara di folder track. File tanpa nomor
   juga tampil, bisa didengar, dihapus, atau diberi nomor.
2. **Tambah.** Nomor diambil dari nama file bila ada dan masih kosong; bila tidak, nomor
   kosong berikutnya. Volume disamakan dan hening di awal/akhir dipotong.
3. **Ubah nama/nomor.** Bila nomor sudah dipakai, tawarkan tukar nomor.
4. **Ganti suara.** Nomor dan nama tetap, isinya diganti.
5. **Hapus.** Baris ditandai "Akan dihapus" dan bisa dibatalkan sampai disimpan.
6. **Simpan.** Tampilkan ringkasan, minta persetujuan, backup, tulis berurutan menurut
   nomor, periksa hasilnya. Bila gagal, isi lama dikembalikan.
7. **Pulihkan backup.** Isi backup dimuat sebagai perubahan yang masih harus disimpan.
8. Menutup aplikasi atau pindah kartu saat ada perubahan harus meminta konfirmasi.

## Aturan nama file

- Nomor selalu di depan. File yang tidak diubah mempertahankan nama aslinya persis.
- Jumlah digit dan pemisah (`_`, spasi, `-`) mengikuti mayoritas file di kartu.
- Bila kartu memakai nomor + kalimat, nama ikut ditulis di nama file. Bila kartu hanya
  memakai nomor, nama disimpan di PC (dikenali dari isi file) dan nama file tetap nomor.
- Kartu kosong: pengguna memilih pola di Pengaturan sebelum menyimpan; nilai awalnya nomor
  saja, karena paling aman bagi modul yang ketat.
- Karakter yang dilarang FAT (`<>:"/\|?*`) dibuang.

## Format suara

File baru mengikuti jenis (`.wav`/`.mp3`), sample rate, dan mono/stereo terbanyak di kartu,
karena sebagian modul hanya menerima format tertentu. Kartu kosong: MP3 44,1 kHz mono.
File lama tidak pernah dikonversi ulang.

## Bukan bagian pekerjaan ini

Rekam mikrofon, teks ke suara, dan mengirim file lewat LAN.

## Gagal bila

- isi kartu hilang tanpa backup;
- file yang tidak disentuh pengguna berubah nama atau isi;
- pengguna mengira sudah tersimpan padahal belum.

## Batasan teknis

Python 3.6+, Tkinter, ffmpeg, tanpa pustaka lain; pesan dalam Bahasa Indonesia. Daftar track
terpisah di versi 0.1 digantikan oleh isi kartu.

## Pengujian

Tes otomatis untuk tiap perilaku dan aturan nama di atas, termasuk gagal menulis di tengah
jalan, di Windows dan Linux. Setelah itu uji dengan kartu dan board asli: ubah satu nama,
tambah satu suara, hapus satu suara, lalu putar semua nomor dari tab Tes di board.
