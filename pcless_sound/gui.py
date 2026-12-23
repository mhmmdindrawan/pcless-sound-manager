"""Main window (Tkinter). Slow work runs in one worker thread."""

import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, audio, board, card
from .connection import ERROR_TEXT, Connection
from .library import Library, LibraryError, data_dir

AUDIO_TYPES = [("File suara", "*.mp3 *.wav *.ogg *.m4a *.aac *.flac *.wma *.opus"),
               ("Semua file", "*.*")]


class App:
    def __init__(self, root, library):
        self.root, self.lib = root, library
        self.player = audio.Player()
        self.conn = Connection()
        self.frames = board.Frames()
        self.jobs = queue.Queue()       # callables to run on the Tk thread
        self.busy = False
        self.test = None                # running board.PlayTest
        self.test_queue = []
        self.results = {}               # track id -> text
        self.schemes = list(card.PRESETS)
        self.cards = []
        root.title("PCLess Sound Manager " + __version__)
        root.minsize(820, 600)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.refresh()
        self.find_cards()
        if not audio.find_ffmpeg():
            self.log("ffmpeg tidak ditemukan: suara belum bisa ditambahkan. Lihat README.")
        self._poll()

    # -- layout ------------------------------------------------------------
    def _build(self):
        s, pad = self.lib.settings, {"padx": 8, "pady": 4}
        self.buttons = []

        def button(parent, text, command):
            b = ttk.Button(parent, text=text, command=command)
            b.pack(side="left", padx=2)
            self.buttons.append(b)
            return b

        f = ttk.LabelFrame(self.root, text="1. Daftar track", padding=6)
        f.pack(fill="both", expand=True, **pad)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 4))
        button(bar, "Tambah suara...", self.add_files)
        button(bar, "Ubah nomor/nama...", self.edit)
        button(bar, "Hapus", self.remove)
        button(bar, "Dengarkan di PC", self.preview)
        ttk.Button(bar, text="Stop", command=self.player.stop).pack(side="left", padx=2)
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("no", "name", "len", "test"), show="headings",
                                 height=10)
        for col, text, width, stretch in (("no", "No", 60, False), ("name", "Nama", 340, True),
                                          ("len", "Durasi", 80, False),
                                          ("test", "Hasil tes board", 170, False)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, stretch=stretch)
        scroll = ttk.Scrollbar(box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit() if self.tree.identify_row(e.y) else None)

        f = ttk.LabelFrame(self.root, text="2. Salin ke microSD", padding=6)
        f.pack(fill="x", **pad)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Kartu:").pack(side="left")
        self.card_box = ttk.Combobox(row, state="readonly", width=48)
        self.card_box.pack(side="left", padx=4, fill="x", expand=True)
        self.card_box.bind("<<ComboboxSelected>>", lambda e: self.card_selected())
        button(row, "Cari lagi", self.find_cards)
        button(row, "Pilih folder...", self.pick_folder)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Pola nama track 1:").pack(side="left")
        self.scheme_box = ttk.Combobox(row, state="readonly", width=14)
        self.scheme_box.pack(side="left", padx=4)
        self._show_schemes(0)
        ttk.Label(row, text="Format:").pack(side="left", padx=(12, 0))
        self.format_box = ttk.Combobox(row, state="readonly", width=14,
                                       values=list(audio.FORMATS))
        self.format_box.set(s["format"])
        self.format_box.pack(side="left", padx=4)
        self.format_box.bind("<<ComboboxSelected>>", lambda e: self.format_changed())
        self.delete_others = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Hapus track kartu yang tidak ada di daftar",
                        variable=self.delete_others).pack(side="left", padx=12)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=2)
        button(row, "Ambil isi kartu ke daftar", self.import_card)
        button(row, "SALIN KE KARTU", self.copy)

        f = ttk.LabelFrame(self.root, text="3. Tes di board (setelah kartu dipasang)", padding=6)
        f.pack(fill="x", **pad)
        ttk.Label(f, text="IP:").pack(side="left")
        self.host = tk.StringVar(value=s["host"])
        ttk.Entry(f, textvariable=self.host, width=16).pack(side="left", padx=4)
        ttk.Label(f, text="Port:").pack(side="left")
        self.port = tk.StringVar(value=str(s["port"]))
        ttk.Entry(f, textvariable=self.port, width=6).pack(side="left", padx=4)
        self.protocol = ttk.Combobox(f, state="readonly", width=10, values=["DEFAULT", "COMPASS"])
        self.protocol.current(s["protocol"])
        self.protocol.pack(side="left", padx=4)
        self.connect_button = ttk.Button(f, text="CONNECT", command=self.toggle_connection)
        self.connect_button.pack(side="left", padx=4)
        self.board_buttons = []
        for text, cmd in (("PLAY terpilih", self.play_selected), ("Tes semua", self.play_all),
                          ("STOP", self.stop_board)):
            b = ttk.Button(f, text=text, command=cmd, state="disabled")
            b.pack(side="left", padx=2)
            self.board_buttons.append(b)

        f = ttk.LabelFrame(self.root, text="Catatan", padding=6)
        f.pack(fill="x", **pad)
        self.log_box = tk.Text(f, height=7, state="disabled", wrap="word")
        self.log_box.pack(fill="x")

    # -- helpers -----------------------------------------------------------
    def log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", time.strftime("%H:%M:%S  ") + text + "\n")
        self.log_box.configure(state="disabled")
        self.log_box.see("end")

    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for t in self.lib.tracks:
            self.tree.insert("", "end", iid=t["id"], values=(
                t["number"], t["name"], "%.1f dtk" % t["seconds"], self.results.get(t["id"], "")))
        self.tree.selection_set([i for i in selected if self.lib.by_id(i)])

    def selected(self):
        tracks = [self.lib.by_id(i) for i in self.tree.selection()]
        if not tracks:
            messagebox.showinfo("Pilih track", "Pilih track di daftar dulu.", parent=self.root)
        return tracks

    def work(self, function, done):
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
                    self.log("GAGAL: %s" % error)
                    messagebox.showerror("Gagal", str(error), parent=self.root)
                else:
                    done(result)
            self.jobs.put(finish)
        threading.Thread(target=run, daemon=True).start()

    def progress(self, text):
        self.jobs.put(lambda: self.log(text))

    def _set_busy(self, busy):
        self.busy = busy
        for b in self.buttons:
            b.configure(state="disabled" if busy else "normal")
        self.format_box.configure(state="disabled" if busy else "readonly")
        self.root.configure(cursor="watch" if busy else "")

    # -- library -----------------------------------------------------------
    def add_files(self):
        paths = filedialog.askopenfilenames(parent=self.root, filetypes=AUDIO_TYPES)
        if paths:
            self.add_paths(sorted(paths))

    def add_paths(self, paths, raw=False):
        def run():
            failed = []
            for p in paths:
                try:
                    t = self.lib.add(p, raw=raw)
                    self.progress("Ditambahkan: %d = %s" % (t["number"], t["name"]))
                except (audio.AudioError, LibraryError, OSError) as exc:
                    failed.append("%s: %s" % (os.path.basename(p), exc))
            return failed

        def done(failed):
            for text in failed:
                self.log("GAGAL " + text)
            if failed:
                messagebox.showwarning("Sebagian gagal", "\n".join(failed[:10]), parent=self.root)
        self.work(run, done)

    def edit(self):
        if self.busy:
            return
        tracks = self.selected()
        if not tracks:
            return
        track = tracks[0]
        win = tk.Toplevel(self.root)
        win.title("Ubah track")
        win.transient(self.root)
        win.resizable(False, False)
        number, name = tk.StringVar(value=str(track["number"])), tk.StringVar(value=track["name"])
        for r, (text, var) in enumerate((("Nomor:", number), ("Nama:", name))):
            ttk.Label(win, text=text).grid(row=r, column=0, padx=8, pady=6, sticky="w")
            ttk.Entry(win, textvariable=var, width=40).grid(row=r, column=1, padx=8, pady=6)

        def save(_event=None):
            try:
                self.lib.edit(track["id"], int(number.get()), name.get())
            except ValueError:
                messagebox.showerror("Salah", "Nomor harus angka.", parent=win)
            except LibraryError as exc:
                messagebox.showerror("Salah", str(exc), parent=win)
            else:
                self.results.pop(track["id"], None)
                win.destroy()
                self.refresh()
        ttk.Button(win, text="Simpan", command=save).grid(row=2, column=1, padx=8, pady=8,
                                                          sticky="e")
        win.bind("<Return>", save)
        win.wait_visibility()
        win.grab_set()

    def remove(self):
        tracks = self.selected()
        if tracks and messagebox.askyesno(
                "Hapus", "Hapus %d track dari daftar? Isi kartu tidak berubah." % len(tracks),
                parent=self.root):
            for t in tracks:
                self.lib.remove(t["id"])
            self.refresh()

    def preview(self):
        tracks = self.selected()
        if tracks:
            self.work(lambda: self.player.play(self.lib.output_file(tracks[0])), lambda r: None)

    def format_changed(self):
        self.lib.settings["format"] = self.format_box.get()
        self.lib.save()

    # -- card --------------------------------------------------------------
    def _show_schemes(self, index):
        self.scheme_box.configure(values=[card.scheme_label(s) for s in self.schemes])
        self.scheme_box.current(index)

    def find_cards(self):
        self.cards = card.list_cards()
        self._show_cards(0)
        if not self.cards:
            self.log("microSD belum terdeteksi. Masukkan kartu lalu tekan Cari lagi.")

    def pick_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Pilih folder kartu", mustexist=True)
        if path:
            self.use_folder(path)

    def use_folder(self, path):
        path = os.path.normpath(path)
        self.cards.append((path, path))
        self._show_cards(len(self.cards) - 1)

    def _show_cards(self, index):
        self.card_box.configure(values=[c[1] for c in self.cards])
        self.card_box.set("")
        if self.cards:
            self.card_box.current(index)
            self.card_selected()

    def card_path(self):
        i = self.card_box.current()
        if i < 0 or not os.path.isdir(self.cards[i][0]):
            messagebox.showinfo("Kartu", "Kartu belum dipilih atau sudah dilepas.",
                                parent=self.root)
            return None
        return self.cards[i][0]

    def card_selected(self):
        root = self.cards[self.card_box.current()][0]
        try:
            scheme, warnings = card.detect(root)
        except OSError as exc:
            self.log("Kartu tidak bisa dibaca: %s" % exc)
            return
        for w in warnings:
            self.log("PERHATIAN: " + w)
        if scheme is None:
            self.log("Tidak ada track bernomor di kartu, jadi pola nama harus dipilih sendiri.")
            return
        if scheme not in self.schemes:
            self.schemes.append(scheme)
        self._show_schemes(self.schemes.index(scheme))
        self.log("Pola nama di kartu: track 1 = %s" % card.scheme_label(scheme))

    def scheme(self):
        return self.schemes[self.scheme_box.current()]

    def import_card(self):
        root = self.card_path()
        if not root:
            return
        folder = os.path.join(root, self.scheme().folder)
        files = [(n, f) for n, f in card.numbered_files(folder)
                 if n >= 1 and not self.lib.by_number(n)]
        if not files:
            self.log("Tidak ada track baru di kartu.")
            return
        self.add_paths([os.path.join(folder, f) for _, f in files], raw=True)

    def copy(self):
        root = self.card_path()
        if not root:
            return
        if not self.lib.tracks:
            messagebox.showinfo("Kosong", "Tambahkan suara dulu.", parent=self.root)
            return
        scheme, delete = self.scheme(), self.delete_others.get()

        def prepare():
            files = {t["number"]: self.lib.output_file(t) for t in self.lib.tracks}
            self.lib.save()
            plan = card.Plan(root, scheme, files, delete)
            plan.check_space()
            return plan
        self.work(prepare, self.confirm_copy)

    def confirm_copy(self, plan):
        def numbers(items):
            text = ", ".join(map(str, items[:15])) + (" ..." if len(items) > 15 else "")
            return "%d  (%s)" % (len(items), text) if items else "0"
        text = ("Tujuan: %s\n\nBaru: %s\nDiganti: %s\nTetap: %s\nDihapus: %s\n\n"
                "Isi lama di-backup ke komputer dulu." % (
                    plan.folder, numbers(plan.added), numbers(plan.replaced),
                    numbers(plan.kept), numbers(plan.deleted)))
        if plan.gaps:
            text += ("\n\nNomor track tidak berurutan dari 1. Bila modul memutar menurut urutan "
                     "file, nomor yang diputar bisa bergeser.")
        if messagebox.askokcancel("Salin ke kartu?", text, parent=self.root):
            self.work(lambda: plan.apply(self.lib.backups, self.progress), self.copied)

    def copied(self, backup):
        self.results.clear()
        self.refresh()
        self.log("Selesai, semua file sudah diperiksa. Keluarkan kartu dengan Eject.")
        if backup:
            self.log("Backup isi lama: %s" % backup)

    # -- board -------------------------------------------------------------
    def toggle_connection(self):
        if self.connect_button["text"] != "CONNECT":
            self.conn.close()
            self._connection_changed(False)
            return
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Salah", "Port harus 1 sampai 65535.", parent=self.root)
            return
        host = self.host.get().strip()
        self.lib.settings.update(host=host, port=port, protocol=self.protocol.current())
        self.lib.save()
        self.connect_button.configure(text="BATAL")
        self.log("Menghubungi %s:%d ..." % (host, port))
        self.conn.connect(host, port)

    def _connection_changed(self, up):
        self.connect_button.configure(text="CLOSE" if up else "CONNECT")
        for b in self.board_buttons:
            b.configure(state="normal" if up else "disabled")
        self.frames = board.Frames()
        self.test, self.test_queue = None, []

    def play_selected(self):
        self._start_tests(self.selected())

    def play_all(self):
        self._start_tests(list(self.lib.tracks))

    def _start_tests(self, tracks):
        if tracks:
            self.test_queue = tracks
            self._next_test()

    def _next_test(self):
        self.test = None
        if not self.test_queue:
            return
        track = self.test_queue.pop(0)
        self.test = board.PlayTest(track["number"], track["seconds"], time.monotonic())
        self.test_track = track["id"]
        self._result("Diputar...")
        self.conn.send(board.play(self.protocol.current(), track["number"]))

    def _result(self, text):
        self.results[self.test_track] = text
        if self.tree.exists(self.test_track):
            self.tree.set(self.test_track, "test", text)

    def stop_board(self):
        if self.test:
            self._result("Dihentikan")
        self.test, self.test_queue = None, []
        self.conn.send(board.stop(self.protocol.current()))

    # -- timer -------------------------------------------------------------
    def _poll(self):
        while True:
            try:
                self.jobs.get_nowait()()
            except queue.Empty:
                break
        while True:
            try:
                event = self.conn.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "data":
                for body in self.frames.feed(event[1]):
                    if self.test:
                        self.test.frame(body)
            elif event[0] == "connected":
                self._connection_changed(True)
                self.log("Terhubung ke board.")
            else:
                self._connection_changed(False)
                self.log("Koneksi gagal: %s" % ERROR_TEXT.get(event[1], event[1])
                         if event[0] == "error" else "Koneksi ditutup.")
        if self.test:
            self.test.tick(time.monotonic())
            if self.test.result:
                self._result(self.test.result)
                self.log("Track %d: %s" % (self.test.number, self.test.result))
                if self.test.result == board.NO_ANSWER:
                    self.test_queue = []     # no point in trying the rest
                self._next_test()
        self.timer = self.root.after(50, self._poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Tunggu", "Proses masih berjalan.", parent=self.root)
            return
        self.root.after_cancel(self.timer)
        self.conn.close()
        self.player.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root, Library(data_dir()))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
