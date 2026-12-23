"""The card's sounds plus the changes that are not saved yet (no Tk).

The card is only touched by save().
"""

import collections
import os
import re
import uuid

from . import audio, card


class SessionError(Exception):
    pass


class NumberTaken(SessionError):
    def __init__(self, other):
        super().__init__("Nomor %d sudah dipakai." % other.number)
        self.other = other


class Item:
    """One sound. `base` is the file name it came with, None for converted files."""

    def __init__(self, path, number, name, on_card=False, base=None):
        self.path = self.old_path = path
        self.number = self.old_number = number
        self.name = self.old_name = name
        self.on_card, self.base = on_card, base
        self.deleted = False
        self.source = None      # the user's file, if it was converted
        self.digest = self.info = self.old_digest = self.old_info = None

    @property
    def renamed(self):
        return (self.number, self.name) != (self.old_number, self.old_name)

    @property
    def status(self):
        if self.deleted:
            return "Akan dihapus"
        if not self.on_card:
            return "Baru"
        return "Diubah" if self.renamed or self.path != self.old_path else ""

    def reset(self):
        self.path, self.number, self.name = self.old_path, self.old_number, self.old_name
        self.digest, self.info = self.old_digest, self.old_info
        self.deleted, self.source = False, None


class Session:
    def __init__(self, root, style, catalog, workdir):
        self.root, self.style, self.catalog, self.workdir = root, style, catalog, workdir
        self.items = []
        self.fmt = audio.DEFAULT_FORMAT
        self.folder, self._snapshot = root, {}
        os.makedirs(workdir, exist_ok=True)

    # -- reading -----------------------------------------------------------
    def load(self, progress=lambda text: None):
        """Read the card. Unsaved changes are dropped."""
        self.folder = card.folder_path(self.root, self.style.folder)
        self._snapshot = card.snapshot(self.folder)
        self.items = []
        for name in self._snapshot:
            progress("Membaca %s" % name)
            self.items.append(self._from_file(os.path.join(self.folder, name), on_card=True))
        self._sort()
        self.fmt = self._common_format()
        self.catalog.save()

    def _from_file(self, path, on_card):
        filename = os.path.basename(path)
        number, _, name = card.parse_name(filename)
        digest = card.digest(path)
        if number is not None and not name:
            name = self.catalog.label(number, digest)
        item = Item(path, number, name, on_card, filename)
        item.digest = item.old_digest = digest
        item.info = item.old_info = self.catalog.info(digest, path)
        return item

    def _common_format(self):
        known = [(os.path.splitext(i.path)[1].lower(), i.info.rate, i.info.channels)
                 for i in self.items if i.info]
        known = [k for k in known if k[0] in (".mp3", ".wav") and k[1] in audio.RATES]
        if not known:
            return audio.DEFAULT_FORMAT
        ext = collections.Counter(k[0] for k in known).most_common(1)[0][0]
        return audio.Format(*collections.Counter(k for k in known if k[0] == ext)
                            .most_common(1)[0][0])

    # -- state -------------------------------------------------------------
    @property
    def active(self):
        return [i for i in self.items if not i.deleted]

    @property
    def changes(self):
        return [i for i in self.items if i.status]

    @property
    def changed(self):
        return bool(self.changes)

    @property
    def card_changed(self):
        """False if only names kept on this computer differ."""
        return any(i.deleted or not i.on_card or i.path != i.old_path
                   or self.target_name(i) != i.base for i in self.items)

    @property
    def has_gaps(self):
        numbers = {i.number for i in self.active if i.number is not None}
        return numbers != set(range(1, len(numbers) + 1))

    def target_name(self, item):
        """The file name `item` will have on the card."""
        ext = os.path.splitext(item.path)[1]
        if item.base and not item.renamed:
            return os.path.splitext(item.base)[0] + ext
        name = card.clean(item.name)
        if item.number is None:
            return name + ext
        separator, labelled, digits = self.style.separator, self.style.names, None
        if item.base:
            old_number, old_separator, old_label = card.parse_name(item.base)
            if old_number is not None and old_label:
                separator, labelled = old_separator, True
            if old_number == item.number:
                digits = re.match(r"\d+", item.base).group()
        if not separator and not name[:1].isalpha():
            separator = "_"      # "0001" + "5 ribu" would read as another number
        digits = digits or str(item.number).zfill(self.style.width)
        return digits + (separator + name if labelled and name else "") + ext

    def next_free(self):
        used = {i.number for i in self.active}
        n = 1
        while n in used:
            n += 1
        return n

    def _holder(self, number, item):
        return next((i for i in self.active if i.number == number and i is not item), None)

    # -- changes -----------------------------------------------------------
    def add(self, path):
        number, _, name = card.parse_name(os.path.basename(path))
        if not number or self._holder(number, None):
            number = self.next_free()
        item = Item(path, number, name)
        self._convert(item, path)
        self.items.append(item)
        self._sort()
        return item

    def replace(self, item, path):
        self._convert(item, path)

    def set_format(self, fmt):
        """Use `fmt` for new sounds, also for those that are not saved yet."""
        if fmt != self.fmt:
            self.fmt = fmt
            for i in self.items:
                if i.source:
                    self._convert(i, i.source)

    def _convert(self, item, path):
        target = os.path.join(self.workdir, uuid.uuid4().hex + self.fmt.ext)
        item.info = audio.convert(path, target, self.fmt)
        item.path, item.digest, item.source = target, card.digest(target), path

    def edit(self, item, number, name, swap=False):
        name = name.strip()
        if number is None:
            if item.old_number is not None or not item.on_card:
                raise SessionError("Nomor harus diisi.")
            if not card.clean(name):
                raise SessionError("Nama harus diisi.")
        elif number != item.number and not 1 <= number <= card.MAX_TRACK:
            raise SessionError("Nomor harus 1 sampai %d." % card.MAX_TRACK)
        other = None
        if number is not None and number != item.number:
            other = self._holder(number, item)
            if other and not swap:
                raise NumberTaken(other)
        before = [(i, i.number, i.name) for i in (item, other) if i]
        old_number = item.number
        item.number, item.name = number, name
        if other:
            other.number = old_number if old_number is not None else self.next_free()
        try:
            self._check_filenames()
        except SessionError:
            for i, n, text in before:
                i.number, i.name = n, text
            raise
        self._sort()

    def delete(self, item):
        if item.on_card:
            item.deleted = True
        else:
            self.items.remove(item)

    def undo(self, item):
        """Drop the changes of one sound. Return another sound that had to change number."""
        if not item.on_card:
            self.items.remove(item)
            return None
        vacated = item.number if not item.deleted and item.number != item.old_number else None
        item.reset()
        other = None
        if item.number is not None:
            other = self._holder(item.number, item)
            if other and other.on_card and other.number == other.old_number:
                other = None     # both had this number on the card already
        if other:
            other.number = vacated if vacated is not None else self.next_free()
        self._sort()
        return other

    def undo_all(self):
        self.items = [i for i in self.items if i.on_card]
        for i in self.items:
            i.reset()
        self._sort()

    def restore(self, folder):
        """Stage the files of a backup folder in place of everything on the card."""
        names = card.audio_files(folder)
        if not names:
            raise SessionError("Tidak ada file suara di folder itu.")
        new = [self._from_file(os.path.join(folder, n), on_card=False) for n in names]
        self.undo_all()
        for i in self.items:
            i.deleted = True
        self.items += new
        self._sort()

    def _sort(self):
        self.items.sort(key=lambda i: (i.number is None, i.number or 0))

    # -- saving ------------------------------------------------------------
    def _check_filenames(self):
        seen = {}
        for i in self.active:
            name = self.target_name(i)
            if name.lower() in seen:
                raise SessionError("Dua suara akan memakai nama file yang sama: %s" % name)
            seen[name.lower()] = i

    def save(self, progress=lambda text: None):
        """Write the changes. Return the backup folder, if one was made."""
        self._check_filenames()
        backup = None
        if self.card_changed:
            jobs = [(self.target_name(i), i.path) for i in self.active]
            try:
                backup = card.write(self.folder, self._snapshot, jobs, self.catalog.backups,
                                    progress)
            except card.CardError as exc:
                if exc.restored:     # same files, new time stamps
                    self._snapshot = card.snapshot(self.folder)
                raise
        for i in self.active:
            if i.number is not None:
                self.catalog.set_label(i.number, i.digest, i.name)
        self.catalog.save()
        self.load()
        return backup
