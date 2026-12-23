"""The track list, kept in the user's data folder.

Originals are kept unchanged, so another output format can be made later
without losing quality.
"""

import json
import os
import re
import shutil
import sys
import uuid

from . import audio

MAX_TRACK = 65535


def data_dir():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "pcless-sound-manager")


class LibraryError(Exception):
    pass


class Library:
    def __init__(self, root):
        self.root = root
        self.sources = os.path.join(root, "originals")
        self.rendered = os.path.join(root, "rendered")
        self.backups = os.path.join(root, "backups")
        self.path = os.path.join(root, "library.json")
        self.tracks = []      # dicts: id, number, name, source, raw, seconds
        self.settings = {"format": audio.DEFAULT_FORMAT, "host": "192.168.1.100",
                         "port": 5000, "protocol": 0}
        for d in (self.sources, self.rendered, self.backups):
            os.makedirs(d, exist_ok=True)
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.tracks = data["tracks"]
            self.settings.update(data.get("settings", {}))

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"tracks": self.tracks, "settings": self.settings}, f,
                      ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def by_number(self, number):
        return next((t for t in self.tracks if t["number"] == number), None)

    def by_id(self, ident):
        return next((t for t in self.tracks if t["id"] == ident), None)

    def next_free(self):
        used = {t["number"] for t in self.tracks}
        n = 1
        while n in used:
            n += 1
        return n

    def _check_number(self, number, ident=None):
        if not 1 <= number <= MAX_TRACK:
            raise LibraryError("Nomor track harus 1 sampai %d." % MAX_TRACK)
        other = self.by_number(number)
        if other and other["id"] != ident:
            raise LibraryError("Nomor %d sudah dipakai oleh \"%s\"." % (number, other["name"]))

    def add(self, path, number=None, name=None, raw=False):
        """raw=True keeps the file byte for byte (used for files from a card)."""
        stem, ext = os.path.splitext(os.path.basename(path))
        m = re.match(r"(\d{1,5})(?:[ _.-]+(.*))?$", stem)
        if number is None:
            number = int(m.group(1)) if m else 0
            if not 1 <= number <= MAX_TRACK or self.by_number(number):
                number = self.next_free()
        self._check_number(number)
        if name is None:
            name = (m.group(2) or "Track %d" % number) if m else stem
        track = {"id": uuid.uuid4().hex, "number": number, "name": name, "raw": raw}
        track["source"] = track["id"] + ext.lower()
        dest = os.path.join(self.sources, track["source"])
        shutil.copyfile(path, dest)
        try:
            if raw:
                track["seconds"] = audio.measure(dest)[2]
            else:
                self._render(track)
        except Exception:
            os.remove(dest)
            raise
        self.tracks.append(track)
        self._sort()
        self.save()
        return track

    def edit(self, ident, number, name):
        self._check_number(number, ident)
        track = self.by_id(ident)
        track["number"] = number
        track["name"] = name.strip() or "Track %d" % number
        self._sort()
        self.save()

    def remove(self, ident):
        track = self.by_id(ident)
        self.tracks.remove(track)
        self.save()
        files = [os.path.join(self.sources, track["source"])]
        files += [os.path.join(self.rendered, f) for f in os.listdir(self.rendered)
                  if f.startswith(ident)]
        for f in files:
            if os.path.exists(f):
                os.remove(f)

    def output_file(self, track):
        """The file to put on the card, made now if it does not exist yet."""
        if track["raw"]:
            return os.path.join(self.sources, track["source"])
        path = self._rendered_path(track)
        if not os.path.exists(path):
            self._render(track)
        return path

    def _rendered_path(self, track):
        return os.path.join(self.rendered,
                            track["id"] + "." + audio.FORMATS[self.settings["format"]][0])

    def _render(self, track):
        track["seconds"] = audio.convert(os.path.join(self.sources, track["source"]),
                                         self._rendered_path(track), self.settings["format"])

    def _sort(self):
        self.tracks.sort(key=lambda t: t["number"])
