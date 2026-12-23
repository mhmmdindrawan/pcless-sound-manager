# Ubah Isi Kartu Langsung: Rencana Kerja

**Goal:** daftar di aplikasi adalah isi microSD; tambah/ubah/ganti/hapus dikumpulkan lalu disimpan sekaligus.

**Architecture:** `card.py` membaca pola nama dan menulis folder secara aman. `session.py`
menyimpan perubahan yang belum ditulis, tanpa Tk dan tanpa I/O kartu selain muat/simpan.
`gui.py` hanya menampilkan `Session`.

**Spec:** `docs/superpowers/specs/2026-12-23-edit-kartu-langsung-design.md`

**Global constraints:** Python 3.6+, Tkinter, ffmpeg, tanpa pustaka lain, pesan Bahasa Indonesia.

## Review focus

1. Kartu terkunci (write-protect): isi tetap, pesan jelas, bukan "gagal dikembalikan".
2. Dua file bernomor sama di kartu: keduanya tetap ada bila tidak disentuh.
3. File rusak di kartu: tetap tampil dan tidak menghalangi file lain.
4. Isi kartu berubah di luar aplikasi sebelum disimpan: simpan ditolak.
5. Membatalkan tukar nomor: tidak buntu karena kedua nomor saling terpakai.

## Task 1: format audio mengikuti kartu (`audio.py`)

- `Format(ext, rate, channels)`, `Info(mean, peak, seconds, rate, channels)`
- `measure(path, trim=False) -> Info`, `convert(source, target, fmt) -> Info`
- Tes: hasil 8000 Hz mono WAV dan 22050 Hz stereo MP3 terbaca kembali dengan nilai itu.

## Task 2: pola nama dan penulisan aman (`card.py`)

- `Style(folder, width, separator, names)`; `parse_name(filename) -> (number, separator, name)`
- `detect(root) -> (Style, known, warnings)`; `audio_files(folder) -> [name]`
- `write(folder, snapshot, jobs, backup_root, progress) -> backup folder`, `jobs = [(nama, sumber)]`
- Tes: pola `0001_Kalimat.wav`, nomor saja, tanpa nol; gagal di tengah; kartu terkunci; isi berubah.

## Task 3: nama untuk kartu yang hanya memakai nomor (`catalog.py`, ganti `library.py`)

- `Catalog(root)`: `settings`, `backups`, `label(number, digest)`, `set_label(...)`, `info(digest, path)`, `save()`

## Task 4: perubahan yang dikumpulkan (`session.py`)

- `Session(root, style, catalog, workdir)`: `load`, `add`, `edit(item, number, name, swap=False)`,
  `replace`, `delete`, `undo`, `undo_all`, `restore(folder)`, `target_name(item)`, `changed`, `save`
- `NumberTaken.other` dipakai GUI untuk menawarkan tukar nomor.

## Task 5: tampilan (`gui.py`, `board_tab.py`)

- Tab: Suara di kartu, Tes di board, Pengaturan, Catatan.
- Tes: jendela asli + folder sebagai kartu + simulator board, dari muat sampai tes PLAY.

## Task 6: README, versi 0.2.0, `.exe`, `.deb`, tes Windows + Linux + Python 3.6
