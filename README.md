# PCLess Sound Manager

Aplikasi Windows dan Linux untuk mengisi suara board PCLess lewat microSD.
Protokol LAN PCLess yang diketahui hanya bisa memutar dan menghentikan track, tidak
bisa mengirim file, jadi suara ditulis langsung ke kartu.

## Cara pakai

1. Matikan board, pindahkan microSD ke komputer, buka aplikasi.
2. Pilih kartu. Pola nama file (misalnya `0001.mp3`) dibaca dari isi kartu.
3. **Tambah suara**. Volume disamakan, hening di awal/akhir dipotong, dan file diubah
   ke format kartu. Klik dua kali untuk mengubah nomor atau nama.
4. **SALIN KE KARTU**. Isi lama di-backup ke komputer dulu. Track lain di kartu tetap ada
   kecuali kotak "Hapus track kartu..." dicentang.
5. Eject kartu, pasang di board, CONNECT, lalu **Tes semua**.

**Ambil isi kartu ke daftar** memasukkan suara lama ke daftar tanpa mengubah filenya.

Semua track ditulis ulang berurutan, karena sebagian modul suara memilih track menurut
urutan penulisan file, bukan nama. Untuk modul seperti itu, pakai nomor 1, 2, 3, ...
tanpa ada yang terlewat.

Data dan backup: `%LOCALAPPDATA%\pcless-sound-manager` (Windows),
`~/.local/share/pcless-sound-manager` (Linux).

## Instal

- **Windows**: jalankan `pcless-sound-manager-windows-x64.exe`. ffmpeg sudah di dalamnya.
- **Ubuntu/Lubuntu**: `sudo apt install ./pcless-sound-manager_0.1.0_all.deb`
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

`pcless_sound/connection.py` disalin dari pcless-tester-platform.

## Belum ada

Rekam dari mikrofon dan teks ke suara.
