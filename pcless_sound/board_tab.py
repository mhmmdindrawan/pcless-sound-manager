"""The "Tes di board" tab: play the saved tracks over the LAN."""

import queue
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import board
from .card import MAX_TRACK
from .connection import ERROR_TEXT, Connection

UNKNOWN_LENGTH = 60     # seconds to wait for files whose duration is unknown


class BoardTab(ttk.Frame):
    def __init__(self, parent, catalog, log):
        super().__init__(parent, padding=10)
        self.catalog, self.log = catalog, log
        self.conn = Connection()
        self.frames = board.Frames()
        self.connected = False
        self.test, self.waiting = None, []      # running board.PlayTest, tracks after it
        self.tracks = {}                        # row id -> (number, seconds)
        self._build()

    def _build(self):
        s = self.catalog.settings
        ttk.Label(self, text="Pasang kartu di board, nyalakan board, lalu hubungkan.").pack(
            anchor="w", pady=(0, 8))
        row = ttk.Frame(self)
        row.pack(fill="x")
        self.host, self.port = tk.StringVar(value=s["host"]), tk.StringVar(value=str(s["port"]))
        for text, var, width in (("IP board:", self.host, 16), ("Port:", self.port, 6)):
            ttk.Label(row, text=text).pack(side="left")
            ttk.Entry(row, textvariable=var, width=width).pack(side="left", padx=(4, 10))
        self.protocol = ttk.Combobox(row, state="readonly", width=10, values=["DEFAULT", "COMPASS"])
        self.protocol.current(s["protocol"])
        self.protocol.pack(side="left", padx=(0, 10))
        self.connect_button = ttk.Button(row, text="Hubungkan", command=self.toggle_connection)
        self.connect_button.pack(side="left")
        self.state_label = ttk.Label(row, text="Belum terhubung")
        self.state_label.pack(side="left", padx=10)

        row = ttk.Frame(self)
        row.pack(fill="x", pady=8)
        self.buttons = []

        def button(text, command):
            b = ttk.Button(row, text=text, command=command, state="disabled")
            b.pack(side="left", padx=(0, 6))
            self.buttons.append(b)
        button("Putar terpilih", self.play_selected)
        button("Tes semua", self.play_all)
        button("Stop", self.stop)
        ttk.Label(row, text="Nomor lain:").pack(side="left", padx=(16, 4))
        self.number = tk.StringVar(value="1")
        ttk.Entry(row, textvariable=self.number, width=7).pack(side="left", padx=(0, 6))
        button("Putar nomor", self.play_number)

        self.tree = ttk.Treeview(self, columns=("no", "name", "result"), show="headings")
        for col, text, width, stretch in (("no", "No", 60, False), ("name", "Nama", 340, True),
                                          ("result", "Hasil", 220, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch)
        self.tree.tag_configure("good", foreground="#1b7a34")
        self.tree.tag_configure("bad", foreground="#b3261e")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>",
                       lambda e: self.play_selected() if self.tree.identify_row(e.y) else None)

    def show(self, items):
        """List the tracks that are on the card now."""
        self.test, self.waiting, self.tracks = None, [], {}
        self.tree.delete(*self.tree.get_children())
        for i in items:
            if i.number is not None:
                row = self.tree.insert("", "end", values=(i.number, i.name, ""))
                self.tracks[row] = (i.number, i.info.seconds if i.info else UNKNOWN_LENGTH)

    # -- connection --------------------------------------------------------
    def toggle_connection(self):
        if self.connect_button["text"] != "Hubungkan":
            self.conn.close()
            self._set_connected(False, "Belum terhubung")
            return
        port = _number(self.port.get(), 1, 65535)
        if port is None:
            messagebox.showerror("Port salah", "Port harus angka 1 sampai 65535.", parent=self)
            return
        host = self.host.get().strip()
        self.catalog.settings.update(host=host, port=port, protocol=self.protocol.current())
        self.catalog.save()
        self.connect_button.configure(text="Batal")
        self.state_label.configure(text="Menghubungi %s ..." % host)
        self.conn.connect(host, port)

    def _set_connected(self, up, text):
        self.connected = up
        self.connect_button.configure(text="Putuskan" if up else "Hubungkan")
        self.state_label.configure(text=text)
        for b in self.buttons:
            b.configure(state="normal" if up else "disabled")
        self.frames = board.Frames()
        if self.test:
            self._result("Terputus")
        self.test, self.waiting = None, []

    # -- playing -----------------------------------------------------------
    def play_selected(self):
        self._start(list(self.tree.selection()))

    def play_all(self):
        self._start(list(self.tree.get_children()))

    def play_number(self):
        number = _number(self.number.get(), 1, MAX_TRACK)
        if number is None:
            messagebox.showerror("Nomor salah", "Nomor harus 1 sampai %d." % MAX_TRACK, parent=self)
            return
        row = next((r for r, t in self.tracks.items() if t[0] == number), None)
        if row is None:
            row = self.tree.insert("", "end", values=(number, "(tidak ada di daftar)", ""))
            self.tracks[row] = (number, UNKNOWN_LENGTH)
        self._start([row])

    def _start(self, rows):
        if self.connected and rows:
            if self.test:
                self._result("Dihentikan")
            self.waiting = rows
            self._next()

    def _next(self):
        self.test = None
        if not self.waiting:
            return
        self.row = self.waiting.pop(0)
        number, seconds = self.tracks[self.row]
        self.test = board.PlayTest(number, seconds, time.monotonic())
        self._result("Diputar...")
        self.tree.see(self.row)
        self.conn.send(board.play(self.protocol.current(), number))

    def _result(self, text):
        tag = {board.OK: "good", "Diputar...": "", "Dihentikan": ""}.get(text, "bad")
        self.tree.set(self.row, "result", text)
        self.tree.item(self.row, tags=(tag,))

    def stop(self):
        if self.test:
            self._result("Dihentikan")
        self.test, self.waiting = None, []
        self.conn.send(board.stop(self.protocol.current()))

    def poll(self):
        """Called regularly by the main window."""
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
                self._set_connected(True, "Terhubung")
            elif event[0] == "error":
                reason = {10060: "Board tidak ditemukan. Periksa IP dan kabel LAN.",
                          10061: "Board menolak port ini.",
                          10049: "Alamat IP salah."}.get(event[1], ERROR_TEXT.get(event[1]))
                self._set_connected(False, reason or "Koneksi gagal (%s)" % event[1])
            else:
                self._set_connected(False, "Koneksi ditutup")
        if self.test:
            self.test.tick(time.monotonic())
            if self.test.result:
                self._result(self.test.result)
                self.log("Track %d: %s" % (self.test.number, self.test.result))
                if self.test.result == board.NO_ANSWER:
                    self.waiting = []        # no point in trying the rest
                self._next()

    def close(self):
        self.conn.close()


def _number(text, low, high):
    try:
        n = int(text)
    except ValueError:
        return None
    return n if low <= n <= high else None
