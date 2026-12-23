# PCLess Sound Manager

Aplikasi Windows dan Linux untuk menambah, mengubah nama, mengganti, dan menghapus
suara board PCLess di microSD.

Protokol LAN PCLess yang diketahui hanya bisa memutar dan menghentikan track, tidak
bisa mengirim file, jadi suara ditulis langsung ke kartu.

## Cara pakai

1. Matikan board, pindahkan microSD ke komputer, buka aplikasi. Isi kartu langsung tampil.
2. Ubah isinya:
   - **+ Tambah suara**: nomor diambil dari nama file bila masih kosong, atau nomor kosong
     berikutnya. Volume disamakan dan hening di awal/akhir dipotong.
   - **Ubah nama** (klik dua kali atau F2): ubah kalimat atau nomor. Bila nomor sudah
     dipakai, aplikasi menawarkan tukar nomor.
   - **Ganti suara**: nomor dan nama tetap, isinya baru.
   - **Hapus** (Delete): ditandai dulu; klik kanan untuk membatalkan.
3. **SIMPAN KE KARTU** (Ctrl+S). Sebelum ini kartu belum berubah sama sekali. Isi lama
   di-backup ke komputer, dan dikembalikan bila penulisan gagal.
4. Eject kartu, pasang di board, buka tab **Tes di board**, lalu **Tes semua**.

**Pulihkan backup** memuat isi lama; tekan simpan untuk menuliskannya.

## Nama file

Aplikasi mengikuti pola di kartu, misalnya `0001_Selamat datang.wav` atau `0001.wav`.
Nomor selalu di depan karena board memutar menurut nomor. Bila kartu hanya memakai nomor,
nama disimpan di komputer ini dan tidak ditulis ke kartu. Suara baru mengikuti format
(WAV/MP3, sample rate, mono/stereo) yang terbanyak di kartu. File yang tidak diubah tetap
sama persis.

Semua file ditulis ulang berurutan, karena sebagian modul suara memilih track menurut
urutan penulisan. Untuk modul seperti itu, pakai nomor 1, 2, 3, ... tanpa ada yang terlewat.

Data dan backup: `%LOCALAPPDATA%\pcless-sound-manager` (Windows),
`~/.local/share/pcless-sound-manager` (Linux).

## Instal

- **Windows**: jalankan `pcless-sound-manager-windows-x64.exe`. ffmpeg sudah di dalamnya.
- **Ubuntu/Lubuntu**: `sudo apt install ./pcless-sound-manager_0.2.0_all.deb`
- **Dari kode**: `python -m pip install imageio-ffmpeg` (Windows) atau
  `sudo apt install python3-tk ffmpeg alsa-utils` (Linux), lalu `python -m pcless_sound`.

ffmpeg berlisensi GPL/LGPL. Perhatikan syaratnya bila `.exe` dibagikan ke pihak luar.

## Pengembangan

```
python -m unittest discover -s tests -t .
python tools/mock_board.py --port 5000 --tracks 1,2,3     # simulator board
powershell -ExecutionPolicy Bypass -File packaging\windows\build_exe.ps1
sh packaging/linux/build_deb.sh
```

```
pcless_sound/card.py       mencari kartu, membaca pola nama, menulis dengan backup
pcless_sound/session.py    perubahan yang belum disimpan
pcless_sound/catalog.py    pengaturan dan nama yang disimpan di komputer
pcless_sound/audio.py      konversi dan pemutaran lewat ffmpeg
pcless_sound/gui.py        jendela utama; board_tab.py: tab Tes di board
pcless_sound/board.py      perintah suara PCLess; connection.py: klien TCP
```

Rancangan: [docs/superpowers/specs](docs/superpowers/specs).

## Belum ada

Rekam dari mikrofon dan teks ke suara.
