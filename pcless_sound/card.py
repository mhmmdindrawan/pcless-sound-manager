"""Find the microSD card, recognise its file naming, and write tracks to it.

Only numbered audio files in the one track folder are ever changed. They are
backed up first. All of them are rewritten in number order, because some sound
modules pick a track by the order files were written, not by file name.
"""

import collections
import hashlib
import os
import re
import shutil
import sys
import time

AUDIO_EXT = (".mp3", ".wav", ".wma", ".ad4", ".ogg")
_NUMBERED = re.compile(r"^(\d{1,5})(?:[ _.-].*)?$")

Scheme = collections.namedtuple("Scheme", "folder width")   # folder "" = card root
PRESETS = [Scheme("", 5), Scheme("", 4), Scheme("", 3), Scheme("MP3", 4), Scheme("01", 3)]


class CardError(Exception):
    pass


def scheme_label(s):
    return (s.folder + "/" if s.folder else "") + "1".rjust(s.width, "0")


def track_number(filename):
    stem, ext = os.path.splitext(filename)
    m = _NUMBERED.match(stem)
    return int(m.group(1)) if m and ext.lower() in AUDIO_EXT else None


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
def _folder_path(root, folder):
    """Match the folder name without regard to case, as FAT does."""
    if not folder:
        return root
    for name in os.listdir(root):
        if name.lower() == folder.lower() and os.path.isdir(os.path.join(root, name)):
            return os.path.join(root, name)
    return os.path.join(root, folder)


def numbered_files(folder):
    """[(number, filename)] in number order."""
    if not os.path.isdir(folder):
        return []
    return sorted((track_number(n), n) for n in os.listdir(folder)
                  if track_number(n) is not None and os.path.isfile(os.path.join(folder, n)))


def detect(root):
    """Return (Scheme or None, warnings) from the files already on the card."""
    found, unnumbered = {}, []
    folders = [""] + sorted(n for n in os.listdir(root)
                            if os.path.isdir(os.path.join(root, n)) and not n.startswith("."))
    for folder in folders:
        path = os.path.join(root, folder)
        try:
            names = os.listdir(path)
        except OSError:      # e.g. "System Volume Information"
            continue
        files = numbered_files(path)
        if files:
            found[folder] = files
        unnumbered += [n for n in names if os.path.splitext(n)[1].lower() in AUDIO_EXT
                       and not n.startswith(".") and track_number(n) is None]
    warnings = []
    if unnumbered:
        warnings.append("Ada %d file suara tanpa nomor (misalnya %s). Modul mungkin memakai "
                        "pola nama lain." % (len(unnumbered), unnumbered[0]))
    if not found:
        return None, warnings
    if len(found) > 1:
        warnings.append("File bernomor ada di beberapa folder: %s. Periksa pola nama."
                        % ", ".join(f or "(luar folder)" for f in found))
    folder = max(found, key=lambda f: len(found[f]))
    width = min(len(re.match(r"\d+", n).group()) for _, n in found[folder])
    return Scheme(folder, width), warnings


# -- writing ---------------------------------------------------------------
class Plan:
    """What a copy will do. `entries` = [(number, target name, source path)]."""

    def __init__(self, root, scheme, tracks, delete_others=False):
        """tracks: {number: path of the file to write}"""
        self.root = root
        self.folder = _folder_path(root, scheme.folder)
        self.existing = numbered_files(self.folder)
        on_card = {n for n, _ in self.existing}
        self.added = sorted(set(tracks) - on_card)
        self.replaced = sorted(set(tracks) & on_card)
        others = sorted(on_card - set(tracks))
        self.kept = [] if delete_others else others
        self.deleted = others if delete_others else []
        self.entries = [(n, str(n).rjust(scheme.width, "0") + os.path.splitext(p)[1].lower(), p)
                        for n, p in tracks.items()]
        self.entries += [(n, name, os.path.join(self.folder, name))
                         for n, name in self.existing if n in self.kept]
        self.entries.sort()

    @property
    def gaps(self):
        """Missing numbers matter only if the module plays by file order."""
        numbers = {n for n, _, _ in self.entries}
        return bool(numbers) and numbers != set(range(1, len(numbers) + 1))

    def check_space(self):
        # 64 KiB per file covers cluster rounding
        need = sum(os.path.getsize(p) + 65536 for _, _, p in self.entries)
        old = sum(os.path.getsize(os.path.join(self.folder, n)) for _, n in self.existing)
        if shutil.disk_usage(self.root).free + old < need:
            raise CardError("Ruang di kartu tidak cukup.")

    def apply(self, backup_root, progress=lambda text: None):
        """Back up, rewrite, verify. Return the backup folder (None if card was empty)."""
        if not os.path.isdir(self.root):
            raise CardError("Kartu tidak terbaca lagi.")
        if numbered_files(self.folder) != self.existing:
            raise CardError("Isi kartu berubah. Ulangi proses salin.")
        self.check_space()
        backup = None
        if self.existing:
            backup = _new_dir(backup_root)
            for _, name in self.existing:
                progress("Backup %s" % name)
                _copy(os.path.join(self.folder, name), os.path.join(backup, name))
        # kept files are deleted and written again, so read them from the backup
        jobs = [(name, os.path.join(backup, name) if os.path.dirname(p) == self.folder else p)
                for _, name, p in self.entries]
        written = []
        try:
            os.makedirs(self.folder, exist_ok=True)
            for _, name in self.existing:
                os.remove(os.path.join(self.folder, name))
            for name, source in jobs:
                progress("Menulis %s" % name)
                written.append(name)
                _copy(source, os.path.join(self.folder, name))
        except (OSError, CardError) as exc:
            raise CardError(self._restore(backup, written, exc))
        if hasattr(os, "sync"):
            os.sync()
        return backup

    def _restore(self, backup, written, exc):
        try:
            for name in written:
                path = os.path.join(self.folder, name)
                if os.path.exists(path):
                    os.remove(path)
            for _, name in self.existing:
                target = os.path.join(self.folder, name)
                _copy(os.path.join(backup, name), target)
        except (OSError, CardError):
            return ("Gagal menulis (%s) dan isi lama tidak bisa dikembalikan otomatis. "
                    "Salinannya ada di %s" % (exc, backup))
        return "Gagal menulis (%s). Isi lama kartu sudah dikembalikan." % exc


def _new_dir(parent):
    base = os.path.join(parent, time.strftime("%Y%m%d-%H%M%S"))
    path, i = base, 1
    while os.path.exists(path):
        path, i = "%s-%d" % (base, i), i + 1
    os.makedirs(path)
    return path


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.digest()


def _copy(source, target):
    with open(source, "rb") as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
        dst.flush()
        os.fsync(dst.fileno())
    if _digest(source) != _digest(target):
        raise CardError("%s tidak sama setelah disalin" % os.path.basename(target))
