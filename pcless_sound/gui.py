"""Main window (Tkinter). Slow work runs in one worker thread."""

import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from . import __version__, audio, card
from .board_tab import BoardTab
from .catalog import Catalog, data_dir
from .session import NumberTaken, Session, SessionError

TITLE = "PCLess Sound Manager " + __version__
AUDIO_TYPES = [("File suara", "*.mp3 *.wav *.ogg *.m4a *.aac *.flac *.wma *.opus"),
               ("Semua file", "*.*")]
SEPARATORS = {"garis bawah  _": "_", "spasi": " ", "strip  -": "-", "titik  .": "."}


class App:
    def __init__(self, root, catalog):
        self.root, self.catalog = root, catalog
        self.workdir = tempfile.mkdtemp(prefix="pcless-sound-work-")
        self.player = audio.Player()
        self.session = None
        self.pattern_known = False
        self.cards = []                 # (path, text)
        self.current = -1               # index of the open card in self.cards
        self.jobs = queue.Queue()       # callables to run on the Tk thread
        self.busy = False
        root.title(TITLE)
        root.minsize(860, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.refresh()
        self._poll()
        if not audio.find_ffmpeg():
            self.say("ffmpeg tidak ditemukan, jadi suara belum bisa ditambahkan. Lihat README.")

    # -- layout ------------------------------------------------------------
    def _build(self):
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            font.nametofont(name).configure(size=11)
        style = ttk.Style()
        if style.theme_use() == "default":      # plain X11 look on Linux
            style.theme_use("clam")
        line = font.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Treeview", rowheight=line + 10)
        style.configure("Big.TButton", padding=(14, 8),
                        font=(font.nametofont("TkDefaultFont").actual("family"), 11, "bold"))
        style.configure("TButton", padding=(8, 5))

        bottom = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        bottom.pack(side="bottom", fill="x")
        self.status = ttk.Label(bottom, text="")
        self.status.pack(side="left")
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=8)
        self._build_sounds()
        self.board = BoardTab(self.tabs, self.catalog, self.log)
        self.tabs.add(self.board, text="Tes di board")
        self._build_settings()
        self._build_log()

    def _build_sounds(self):
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Suara di kartu")
        self.buttons = []       # disabled while busy

        def button(parent, text, command, **options):
            b = ttk.Button(parent, text=text, command=command, **options)
            self.buttons.append(b)
            return b

        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="Kartu:").pack(side="left")
        button(row, "Pilih folder...", self.pick_folder).pack(side="right")
        button(row, "Muat ulang", self.reload).pack(side="right", padx=6)
        self.card_box = ttk.Combobox(row, state="readonly")
        self.card_box.pack(side="left", fill="x", expand=True, padx=6)
        self.card_box.bind("<<ComboboxSelected>>", lambda e: self.card_chosen())

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=10)
        for text, command in (("+ Tambah suara", self.add), ("Ubah nama", self.edit),
                              ("Ganti suara", self.replace), ("Hapus", self.delete),
                              ("Dengarkan", self.listen)):
            button(row, text, command).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="Stop", command=self.player.stop).pack(side="left")

        save = ttk.Frame(tab)
        save.pack(side="bottom", fill="x", pady=(10, 0))
        self.change_label = ttk.Label(save, text="")
        self.change_label.pack(side="left")
        self.save_button = ttk.Button(save, text="SIMPAN KE KARTU", command=self.save,
                                      style="Big.TButton")
        self.save_button.pack(side="right")
        self.undo_button = ttk.Button(save, text="Batalkan semua", command=self.ask_undo_all)
        self.undo_button.pack(side="right", padx=6)
        button(save, "Pulihkan backup...", self.pick_backup).pack(side="right")

        box = ttk.Frame(tab)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("no", "name", "file", "len", "status"),
                                 show="headings")
        for col, text, width, stretch in (
                ("no", "No", 60, False), ("name", "Nama", 240, True),
                ("file", "File di kartu", 260, True), ("len", "Durasi", 80, False),
                ("status", "Status", 120, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch)
        for status, color in (("Baru", "#1b7a34"), ("Diubah", "#9a5b00"),
                              ("Akan dihapus", "#b3261e")):
            self.tree.tag_configure(status, foreground=color)
        scroll = ttk.Scrollbar(box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.hint = ttk.Label(self.tree, anchor="center", justify="center", background="white",
                              foreground="#555555")

        self.menu = tk.Menu(self.root, tearoff=False)
        for text, command in (("Dengarkan", self.listen), ("Ubah nama...  (F2)", self.edit),
                              ("Ganti suara...", self.replace), ("Hapus  (Delete)", self.delete),
                              ("Batalkan perubahan ini", self.undo)):
            self.menu.add_command(label=text, command=command)
        self.tree.bind("<Double-1>",
                       lambda e: self.edit() if self.tree.identify_row(e.y) else None)
        self.tree.bind("<Button-3>", self._popup)
        self.tree.bind("<F2>", lambda e: self.edit())
        self.tree.bind("<Return>", lambda e: self.edit())
        self.tree.bind("<Delete>", lambda e: self.delete())
        self.root.bind("<Control-s>", lambda e: self.save())

    def _build_settings(self):
        tab = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(tab, text="Pengaturan")
        ttk.Label(tab, justify="left", wraplength=760, text=(
            "Pengaturan ini dibaca otomatis dari kartu. Ubah hanya bila kartu masih kosong atau "
            "pola yang terbaca salah. File lama yang tidak diubah tetap memakai nama aslinya."
        )).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))
        self.style_folder, self.style_width = tk.StringVar(), tk.StringVar(value="4")
        self.style_names = tk.BooleanVar()
        self.fmt_rate = tk.StringVar()

        def field(row, text, widget):
            ttk.Label(tab, text=text).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 12))
            widget.grid(row=row, column=1, sticky="w")
            return widget
        field(1, "Folder track (kosong = di luar folder):", ttk.Combobox(
            tab, textvariable=self.style_folder, values=["", "MP3", "01"], width=16))
        field(2, "Jumlah digit nomor (4 = 0001):", ttk.Combobox(
            tab, textvariable=self.style_width, values=["1", "2", "3", "4", "5"],
            state="readonly", width=6))
        field(3, "Nama file:", ttk.Checkbutton(
            tab, text="Tulis nama setelah nomor (0001_Selamat datang)", variable=self.style_names))
        self.separator_box = field(4, "Pemisah nomor dan nama:", ttk.Combobox(
            tab, values=list(SEPARATORS), state="readonly", width=16))
        self.ext_box = field(5, "Jenis file untuk suara baru:", ttk.Combobox(
            tab, values=["MP3", "WAV"], state="readonly", width=6))
        field(6, "Sample rate (Hz):", ttk.Combobox(
            tab, textvariable=self.fmt_rate, values=[str(r) for r in audio.RATES],
            state="readonly", width=8))
        self.channel_box = field(7, "Kanal:", ttk.Combobox(
            tab, values=["Mono", "Stereo"], state="readonly", width=8))
        b = ttk.Button(tab, text="Terapkan", command=self.apply_settings)
        b.grid(row=8, column=1, sticky="w", pady=14)
        self.buttons.append(b)
        ttk.Label(tab, text="Backup di komputer ini: %s" % self.catalog.backups).grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def _build_log(self):
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Catatan")
        self.log_box = tk.Text(tab, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True)

    def _popup(self, event):
        row = self.tree.identify_row(event.y)
        if row and not self.busy:
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    # -- messages ----------------------------------------------------------
    def log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", time.strftime("%H:%M:%S  ") + text + "\n")
        self.log_box.configure(state="disabled")
        self.log_box.see("end")

    def log_text(self):
        return self.log_box.get("1.0", "end")

    def say(self, text):
        """Show in the status line and keep in the log."""
        self.status.configure(text=text)
        self.log(text)

    def progress(self, text):
        self.jobs.put(lambda: self.say(text))

    # -- state -------------------------------------------------------------
    def refresh(self):
        s = self.session
        self.items = {str(id(i)): i for i in s.items} if s else {}
        selected = [r for r in self.tree.selection() if r in self.items]
        self.tree.delete(*self.tree.get_children())
        for row, i in self.items.items():
            self.tree.insert("", "end", iid=row, tags=(i.status,), values=(
                "-" if i.number is None else i.number, i.name, s.target_name(i),
                "%.1f dtk" % i.info.seconds if i.info else "tidak terbaca", i.status))
        self.tree.selection_set(selected)
        count = len(s.changes) if s else 0
        self.change_label.configure(
            text="%d perubahan belum disimpan" % count if count else "Tidak ada perubahan",
            foreground="#b3261e" if count else "#555555")
        state = "normal" if count and not self.busy else "disabled"
        self.save_button.configure(state=state)
        self.undo_button.configure(state=state)
        self.root.title(("* " if count else "") + TITLE)
        if self.items:
            self.hint.place_forget()
        else:
            self.hint.configure(text=(
                "Kartu ini belum berisi suara.\nTekan \"+ Tambah suara\"." if s else
                "Masukkan microSD ke komputer, lalu tekan \"Muat ulang\"."))
            self.hint.place(relx=0.5, rely=0.5, anchor="center")

    def work(self, function, done=lambda result: None):
        """Run function() in a thread, then done(result) on the Tk thread."""
        if self.busy:
            return
        self._set_busy(True)

        def run():
            try:
                result, error = function(), None
            except Exception as exc:     # shown to the user below
                result, error = None, exc

            def finish():
                self._set_busy(False)
                self.refresh()
                if error is not None:
                    self.say("Gagal: %s" % error)
                    messagebox.showerror("Gagal", str(error), parent=self.root)
                else:
                    done(result)
            self.jobs.put(finish)
        threading.Thread(target=run, daemon=True).start()

    def _set_busy(self, busy):
        self.busy = busy
        for b in self.buttons + ([self.save_button, self.undo_button] if busy else []):
            b.configure(state="disabled" if busy else "normal")
        self.card_box.configure(state="disabled" if busy else "readonly")
        self.root.configure(cursor="watch" if busy else "")

    def ready(self):
        if self.busy:
            return False
        if self.session is None:
            messagebox.showinfo("Pilih kartu", "Masukkan microSD lalu tekan Muat ulang, atau "
                                "tekan Pilih folder.", parent=self.root)
            return False
        return True

    def selected(self, usable=False):
        """Selected items; with usable=True without those marked for deletion."""
        items = [self.items[r] for r in self.tree.selection()]
        if usable:
            items = [i for i in items if not i.deleted]
        if not items:
            messagebox.showinfo("Pilih suara", "Klik suara di daftar dulu.", parent=self.root)
        return items

    def may_discard(self):
        """Ask before unsaved changes are lost."""
        return not (self.session and self.session.changed) or messagebox.askyesno(
            "Belum disimpan", "Ada perubahan yang belum disimpan ke kartu. Buang perubahan itu?",
            default="no", icon="warning", parent=self.root)

    # -- card --------------------------------------------------------------
    def reload(self):
        """Look for cards again and read the open one (or the first one) again."""
        if self.busy or not self.may_discard():
            return
        open_path = self.cards[self.current][0] if self.current >= 0 else None
        self.cards = card.list_cards()
        paths = [p for p, _ in self.cards]
        if open_path and open_path not in paths and os.path.isdir(open_path):
            self.cards.append((open_path, open_path))
            paths.append(open_path)
        if not self.cards:
            self.session, self.current = None, -1
            self._show_cards()
            self.refresh()
            self.say("microSD belum terdeteksi. Masukkan kartu lalu tekan Muat ulang.")
            return
        self._open(paths.index(open_path) if open_path in paths else 0)

    def pick_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Pilih folder kartu", mustexist=True)
        if path and self.may_discard():
            self.use_folder(path)

    def use_folder(self, path):
        path = os.path.normpath(path)
        self.cards = [c for c in self.cards if c[0] != path] + [(path, path)]
        self._open(len(self.cards) - 1)

    def card_chosen(self):
        index = self.card_box.current()
        if index != self.current:
            if self.may_discard():
                self._open(index)
            else:
                self._show_cards()

    def _show_cards(self):
        self.card_box.configure(values=[c[1] for c in self.cards])
        self.card_box.set(self.cards[self.current][1] if self.current >= 0 else "")
        self.card_box.selection_clear()

    def _open(self, index):
        self.current = index
        self._show_cards()
        self.session = None
        path = self.cards[index][0]

        def read():
            style, known, warnings = card.detect(path)
            session = Session(path, style, self.catalog, self.workdir)
            session.load(self.progress)
            return session, known, warnings

        def done(result):
            self.session, self.pattern_known, warnings = result
            self._loaded()
            for w in warnings:
                self.log("Perhatian: " + w)
            if warnings:
                messagebox.showwarning("Periksa kartu", "\n\n".join(warnings), parent=self.root)
        self.work(read, done)

    def _loaded(self):
        self.refresh()
        self._show_settings()
        self.board.show(self.session.items)
        self.say("%d suara terbaca." % len(self.session.items))

    # -- editing -----------------------------------------------------------
    def add(self):
        if self.ready():
            paths = filedialog.askopenfilenames(parent=self.root, filetypes=AUDIO_TYPES,
                                                title="Pilih satu atau beberapa suara")
            if paths:
                self.add_paths(sorted(paths))

    def add_paths(self, paths):
        def run():
            failed = []
            for p in paths:
                name = os.path.basename(p)
                self.progress("Menyiapkan %s" % name)
                try:
                    self.session.add(p)
                except (audio.AudioError, OSError) as exc:
                    failed.append("%s: %s" % (name, exc))
            return failed

        def done(failed):
            self.say("%d suara ditambahkan. Tekan SIMPAN KE KARTU bila sudah selesai."
                     % (len(paths) - len(failed)))
            if failed:
                self.log("Gagal: " + "; ".join(failed))
                messagebox.showwarning("Sebagian gagal", "\n".join(failed[:10]), parent=self.root)
        self.work(run, done)

    def edit(self):
        if not self.ready():
            return
        items = self.selected(usable=True)
        if not items:
            return
        item = items[0]
        win = tk.Toplevel(self.root)
        win.title("Ubah nama")
        win.transient(self.root)
        win.resizable(False, False)
        frame = ttk.Frame(win, padding=14)
        frame.pack()
        number = tk.StringVar(value="" if item.number is None else str(item.number))
        name = tk.StringVar(value=item.name)
        ttk.Label(frame, text="Nama / kalimat:").grid(row=0, column=0, sticky="w", pady=5)
        entry = ttk.Entry(frame, textvariable=name, width=42)
        entry.grid(row=0, column=1, padx=(10, 0))
        ttk.Label(frame, text="Nomor track:").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(frame, textvariable=number, width=8).grid(row=1, column=1, sticky="w",
                                                            padx=(10, 0))
        if not self.session.style.names and item.number is not None:
            ttk.Label(frame, foreground="#555555", wraplength=430, justify="left", text=(
                "Kartu ini memakai nomor saja sebagai nama file, jadi nama disimpan di komputer "
                "ini.")).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def ok(_event=None):
            if self.apply_edit(item, number.get(), name.get(), win):
                win.destroy()
        row = ttk.Frame(frame)
        row.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(row, text="Batal", command=win.destroy).pack(side="left", padx=6)
        ttk.Button(row, text="OK", command=ok).pack(side="left")
        win.bind("<Return>", ok)
        win.bind("<Escape>", lambda e: win.destroy())
        win.geometry("+%d+%d" % (self.root.winfo_rootx() + 140, self.root.winfo_rooty() + 140))
        win.wait_visibility()
        win.grab_set()
        entry.focus_set()
        entry.select_range(0, "end")

    def apply_edit(self, item, number, name, parent=None):
        """Return True if the change was made."""
        parent = parent or self.root
        number = number.strip()
        if number and not number.isdigit():
            messagebox.showerror("Nomor salah", "Nomor harus berupa angka.", parent=parent)
            return False
        number = int(number) if number else None
        try:
            try:
                self.session.edit(item, number, name)
            except NumberTaken as taken:
                if not messagebox.askyesno(
                        "Nomor sudah dipakai", "Nomor %d dipakai \"%s\". Tukar nomornya?" % (
                            number, taken.other.name or self.session.target_name(taken.other)),
                        parent=parent):
                    return False
                self.session.edit(item, number, name, swap=True)
        except SessionError as exc:
            messagebox.showerror("Tidak bisa diubah", str(exc), parent=parent)
            return False
        self.refresh()
        return True

    def replace(self):
        if not self.ready():
            return
        items = self.selected(usable=True)
        if not items:
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=AUDIO_TYPES,
                                          title="Pilih suara pengganti")
        if path:
            self.say("Menyiapkan %s" % os.path.basename(path))
            self.work(lambda: self.session.replace(items[0], path),
                      lambda r: self.say("Suara diganti. Tekan SIMPAN KE KARTU bila sudah selesai."))

    def delete(self):
        if self.ready():
            for i in self.selected():
                self.session.delete(i)
            self.refresh()

    def undo(self):
        if self.ready():
            for i in self.selected():
                moved = self.session.undo(i)
                if moved:
                    self.say("Nomor \"%s\" menjadi %d." % (moved.name, moved.number))
            self.refresh()

    def ask_undo_all(self):
        if messagebox.askyesno("Batalkan semua", "Buang semua perubahan yang belum disimpan?",
                               parent=self.root):
            self.undo_all()

    def undo_all(self):
        self.session.undo_all()
        self.refresh()
        self.say("Perubahan dibatalkan.")

    def listen(self):
        if self.ready():
            items = self.selected()
            if items:
                self.work(lambda: self.player.play(items[0].path))

    # -- saving ------------------------------------------------------------
    def save(self):
        if self.busy or not self.session or not self.session.changed:
            return
        s = self.session
        if not self.pattern_known and s.card_changed:
            self.tabs.select(2)
            messagebox.showinfo("Pilih pola nama", (
                "Pola nama file di kartu ini belum diketahui. Periksa Pengaturan, tekan Terapkan, "
                "lalu simpan lagi."), parent=self.root)
            return
        count = {k: sum(1 for i in s.items if i.status == k)
                 for k in ("Baru", "Diubah", "Akan dihapus")}
        text = "Baru: %d\nDiubah: %d\nDihapus: %d\n\n" % (
            count["Baru"], count["Diubah"], count["Akan dihapus"])
        if s.card_changed:
            text += "Isi lama di-backup dulu. Jangan cabut kartu sampai selesai."
            if s.has_gaps:
                text += ("\n\nCatatan: nomor track tidak berurutan dari 1. Pada modul yang memutar "
                         "menurut urutan file, nomor yang terdengar bisa bergeser.")
        else:
            text += "Hanya nama di komputer ini yang berubah. Isi kartu tetap."
        if messagebox.askokcancel("Simpan ke kartu?", text, parent=self.root):
            self.work(lambda: (s.card_changed, s.save(self.progress)), self._saved)

    def _saved(self, result):
        wrote, backup = result
        self._loaded()
        if backup:
            self.log("Backup isi lama: %s" % backup)
        if wrote:
            self.say("Tersimpan dan sudah diperiksa. Eject kartu sebelum dicabut.")
            messagebox.showinfo("Tersimpan", "Kartu sudah diperbarui. Eject kartu sebelum dicabut, "
                                "lalu pasang ke board.", parent=self.root)
        else:
            self.say("Nama tersimpan di komputer ini.")

    def pick_backup(self):
        if self.ready():
            path = filedialog.askdirectory(
                parent=self.root, initialdir=self.catalog.backups, mustexist=True,
                title="Pilih folder backup (nama = tanggal-jam)")
            if path and self.may_discard():
                self.restore_from(path)

    def restore_from(self, path):
        self.work(lambda: self.session.restore(os.path.normpath(path)), lambda r: self.say(
            "Backup dimuat. Periksa daftar, lalu tekan SIMPAN KE KARTU."))

    # -- settings ----------------------------------------------------------
    def _show_settings(self):
        style, fmt = self.session.style, self.session.fmt
        self.style_folder.set(style.folder)
        self.style_width.set(str(style.width))
        self.style_names.set(style.names)
        self.separator_box.set(next((k for k, v in SEPARATORS.items() if v == style.separator),
                                    "'%s'" % style.separator))
        self.ext_box.set(fmt.ext[1:].upper())
        self.fmt_rate.set(str(fmt.rate))
        self.channel_box.current(fmt.channels - 1)

    def apply_settings(self):
        if not self.ready():
            return
        s = self.session
        folder = self.style_folder.get().strip()
        if folder != card.clean(folder):
            messagebox.showerror("Folder salah", "Isi satu nama folder saja.", parent=self.root)
            return
        fmt = audio.Format("." + self.ext_box.get().lower(), int(self.fmt_rate.get()),
                           self.channel_box.current() + 1)
        style = card.Style(folder, int(self.style_width.get()),
                           SEPARATORS.get(self.separator_box.get(), s.style.separator),
                           self.style_names.get())
        other_folder = folder.lower() != s.style.folder.lower()
        if other_folder and not self.may_discard():
            return

        def done(_result):
            self.pattern_known = True
            if other_folder:
                self._loaded()
            self.refresh()
            self.tabs.select(0)
            self.say("Pengaturan diterapkan.")

        def run():
            s.style = style
            if other_folder:
                s.load(self.progress)
            s.set_format(fmt)
        self.work(run, done)

    # -- timer -------------------------------------------------------------
    def _poll(self):
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                break
            job()
        self.board.poll()
        self.timer = self.root.after(50, self._poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Tunggu", "Proses masih berjalan. Tunggu sampai selesai.",
                                parent=self.root)
            return
        if not self.may_discard():
            return
        self.root.after_cancel(self.timer)
        self.board.close()
        self.player.close()
        shutil.rmtree(self.workdir, ignore_errors=True)
        self.root.destroy()


def main():
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # sharp text on scaled screens
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    app = App(root, Catalog(data_dir()))
    app.reload()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
