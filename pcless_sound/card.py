"""Find the microSD card, recognise its file naming, and write a folder safely.

Only the audio files of the one track folder are ever changed, and they are
backed up first. All of them are rewritten in number order, because some sound
modules pick a track by the order files were written, not by file name.
"""

import collections
import hashlib
import os
import re
import shutil
import stat
import time

AUDIO_EXT = (".mp3", ".wav", ".wma", ".ad4", ".ogg")
MAX_TRACK = 65535
MAX_NAME = 200     # FAT allows 255 for the whole file name

# folder "" = card root; names = the sentence is part of the file name
Style = collections.namedtuple("Style", "folder width separator names")
DEFAULT_STYLE = Style("", 4, "_", False)

_NUMBER = re.compile(r"^(\d{1,5})(?:([ _.-]+)(.*))?$")        # 0001.mp3, 0001_Halo.mp3
_NUMBER_JOINED = re.compile(r"^(\d{3,5})()([^\W\d_].*)$")    # 0001Halo.mp3


class CardError(Exception):
    restored = False     # True: writing failed, the old files are back


# -- file names ------------------------------------------------------------
def parse_name(filename):
    """Return (number or None, separator, name)."""
    stem = os.path.splitext(filename)[0]
    m = _NUMBER.match(stem) or _NUMBER_JOINED.match(stem)
    if not m or int(m.group(1)) > MAX_TRACK:
        return None, "", stem
    return int(m.group(1)), m.group(2) or "", m.group(3) or ""


def clean(name):
    """Drop what FAT does not allow in a file name."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    return re.sub(r"\s+", " ", name)[:MAX_NAME].strip(" .")


# -- drives ----------------------------------------------------------------
def list_cards():
    """[(path, description)] of removable drives."""
    return _windows_cards() if os.name == "nt" else _linux_cards()


def _windows_cards():
    import ctypes
    k = ctypes.windll.kernel32
    k.SetErrorMode(1)    # no "insert a disk" box for empty readers
    mask, out = k.GetLogicalDrives(), []
    for i in range(26):
        root = chr(65 + i) + ":\\"
        if not mask >> i & 1 or k.GetDriveTypeW(root) != 2:
            continue
        label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        if k.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261):
            out.append((root, _describe(root, label.value, fs.value)))
    return out


def _linux_cards(mounts="/proc/mounts"):
    out = []
    if not os.path.exists(mounts):
        return out
    with open(mounts, encoding="utf-8", errors="surrogateescape") as f:
        for line in f:
            _dev, path, fs = line.split()[:3]
            path = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), path)
            if path.startswith(("/media/", "/run/media/", "/mnt/")) and \
                    fs in ("vfat", "exfat", "fuseblk", "msdos"):
                out.append((path, _describe(path, os.path.basename(path), fs)))
    return out


def _describe(path, label, fs):
    try:
        size = "%.1f GB" % (shutil.disk_usage(path).total / 1e9)
    except OSError:
        size = "?"
    return "%s  %s  (%s, %s)" % (path, label, fs, size)


# -- reading ---------------------------------------------------------------
def folder_path(root, folder):
    """Match the folder name without regard to case, as FAT does."""
    if folder:
        for name in os.listdir(root):
            if name.lower() == folder.lower() and os.path.isdir(os.path.join(root, name)):
                return os.path.join(root, name)
    return os.path.join(root, folder) if folder else root


def audio_files(folder):
    """Audio file names in the order the file system lists them."""
    if not os.path.isdir(folder):
        return []
    return [n for n in os.listdir(folder)
            if os.path.splitext(n)[1].lower() in AUDIO_EXT and not n.startswith(".")
            and os.path.isfile(os.path.join(folder, n))]


def snapshot(folder):
    out = collections.OrderedDict()
    for name in audio_files(folder):
        st = os.stat(os.path.join(folder, name))
        out[name] = (st.st_size, st.st_mtime)
    return out


def _most_common(values, default):
    values = list(values)
    return collections.Counter(values).most_common(1)[0][0] if values else default


def detect(root):
    """Return (Style, known, warnings) from the files already on the card."""
    found = collections.OrderedDict()
    for folder in [""] + sorted(n for n in os.listdir(root) if not n.startswith(".")
                                and os.path.isdir(os.path.join(root, n))):
        try:
            names = audio_files(os.path.join(root, folder))
        except OSError:      # e.g. "System Volume Information"
            continue
        if names:
            found[folder] = names
    if not found:
        return DEFAULT_STYLE, False, []
    numbered = {f: [n for n in names if parse_name(n)[0] is not None]
                for f, names in found.items()}
    folder = max(found, key=lambda f: (len(numbered[f]), len(found[f])))
    warnings = []
    if sum(1 for f in numbered if numbered[f]) > 1:
        warnings.append("File bernomor ada di beberapa folder: %s. Yang dibuka: %s." % (
            ", ".join(f or "(luar folder)" for f in numbered if numbered[f]),
            folder or "(luar folder)"))
    names = numbered[folder]
    if not names:
        warnings.append("File suara di kartu tidak bernomor (misalnya %s), jadi pola nama "
                        "belum diketahui." % found[folder][0])
        return DEFAULT_STYLE._replace(folder=folder), False, warnings
    digits = [re.match(r"\d+", n).group() for n in names]
    lengths = [len(d) for d in digits]
    padded = any(d.startswith("0") and len(d) > 1 for d in digits)
    width = _most_common(lengths, 4) if padded or len(set(lengths)) == 1 else 1
    labelled = [parse_name(n) for n in names if parse_name(n)[2]]
    separator = _most_common((p[1] for p in labelled), "_")
    return Style(folder, width, separator, len(labelled) * 2 > len(names)), True, warnings


# -- writing ---------------------------------------------------------------
def write(folder, expected, jobs, backup_root, progress=lambda text: None):
    """Replace the folder's audio files by `jobs` = [(name, source path)], in that order.

    `expected` is the snapshot the jobs were made from. Sources may be files in
    the folder itself. Returns the backup folder, or None if there was nothing
    to back up. On any failure the old files are put back.
    """
    root = folder if os.path.isdir(folder) else os.path.dirname(folder)
    if not os.path.isdir(root):
        raise CardError("Kartu tidak terbaca lagi. Pasang kartu lalu coba lagi.")
    if snapshot(folder) != expected:
        raise CardError("Isi kartu berubah di luar aplikasi. Tekan Muat ulang dulu.")
    # 64 KiB per file covers cluster rounding
    need = sum(os.path.getsize(p) + 65536 for _, p in jobs)
    if shutil.disk_usage(root).free + sum(size for size, _ in expected.values()) < need:
        raise CardError("Ruang di kartu tidak cukup.")

    backup = _back_up(folder, expected, backup_root, progress) if expected else None
    removed, written = [], []
    try:
        os.makedirs(folder, exist_ok=True)
        for name in expected:
            _remove(os.path.join(folder, name))
            removed.append(name)
        for name, source in jobs:
            progress("Menulis %s" % name)
            if os.path.dirname(source) == folder:      # deleted above
                source = os.path.join(backup, os.path.basename(source))
            written.append(name)
            _copy(source, os.path.join(folder, name))
    except (OSError, CardError) as exc:
        raise _restore(folder, backup, removed, written, exc)
    if hasattr(os, "sync"):
        os.sync()
    return backup


def _back_up(folder, names, backup_root, progress):
    backup = None
    try:
        backup = _new_dir(backup_root)
        for name in names:
            progress("Backup %s" % name)
            _copy(os.path.join(folder, name), os.path.join(backup, name))
    except (OSError, CardError) as exc:
        if backup:
            shutil.rmtree(backup, ignore_errors=True)
        raise CardError("Backup gagal (%s). Kartu belum diubah." % exc)
    return backup


def _restore(folder, backup, removed, written, exc):
    """Put the old files back. Return the CardError to raise."""
    if not removed and not written:
        return CardError("Kartu tidak bisa ditulis (%s). Isi kartu tidak berubah." % exc)
    try:
        for name in written:
            if os.path.exists(os.path.join(folder, name)):
                _remove(os.path.join(folder, name))
        for name in removed:
            _copy(os.path.join(backup, name), os.path.join(folder, name))
    except (OSError, CardError):
        if not backup:
            return CardError("Gagal menulis ke kartu (%s)." % exc)
        return CardError("Gagal menulis (%s) dan isi lama tidak bisa dikembalikan otomatis. "
                         "Salinannya ada di %s" % (exc, backup))
    error = CardError("Gagal menulis (%s). Isi lama kartu sudah dikembalikan." % exc)
    error.restored = True
    return error


def _remove(path):
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)    # Windows refuses read-only files
    os.remove(path)


def _new_dir(parent):
    base = os.path.join(parent, time.strftime("%Y%m%d-%H%M%S"))
    path, i = base, 1
    while os.path.exists(path):
        path, i = "%s-%d" % (base, i), i + 1
    os.makedirs(path)
    return path


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _copy(source, target):
    with open(source, "rb") as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
        dst.flush()
        os.fsync(dst.fileno())
    if digest(source) != digest(target):
        raise CardError("%s tidak sama setelah disalin" % os.path.basename(target))
