"""What this computer remembers: settings, backups, and names of sounds.

Names are needed for cards whose files are only numbers (0001.mp3). A name
belongs to a track number plus the file's content, so it is never shown for a
different sound that happens to have the same number.
"""

import json
import os
import sys

from . import audio


def data_dir():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "pcless-sound-manager")


class Catalog:
    def __init__(self, root):
        self.backups = os.path.join(root, "backups")
        os.makedirs(self.backups, exist_ok=True)
        self._path = os.path.join(root, "catalog.json")
        self.settings = {"host": "192.168.1.100", "port": 5000, "protocol": 0}
        self._labels, self._info = {}, {}
        if os.path.exists(self._path):
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            self.settings.update(data["settings"])
            self._labels, self._info = data["labels"], data["info"]

    def save(self):
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"settings": self.settings, "labels": self._labels, "info": self._info},
                      f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._path)

    def label(self, number, digest):
        return self._labels.get("%s:%s" % (number, digest), "")

    def set_label(self, number, digest, name):
        self._labels["%s:%s" % (number, digest)] = name

    def info(self, digest, path):
        """audio.Info, or None if the file cannot be read as audio."""
        if digest not in self._info:
            try:
                self._info[digest] = list(audio.measure(path))
            except audio.AudioError:
                return None
        return audio.Info(*self._info[digest])
