"""Real window + mock board + a folder acting as the card."""
import gc
import os
import sys
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from pcless_sound import audio, board, gui
from pcless_sound.catalog import Catalog
from tests.util import Temp, tone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import mock_board  # noqa: E402

try:
    tk.Tk().destroy()
    DISPLAY = True
except tk.TclError:
    DISPLAY = False


@unittest.skipUnless(DISPLAY and audio.find_ffmpeg(), "needs a display and ffmpeg")
class GuiTest(Temp):
    def setUp(self):
        super().setUp()
        self.box = mock.Mock()
        for name in ("askyesno", "askokcancel"):
            getattr(self.box, name).return_value = True
        for target in ("pcless_sound.gui.messagebox", "pcless_sound.board_tab.messagebox"):
            p = mock.patch(target, self.box)
            p.start()
            self.addCleanup(p.stop)
        self.root = tk.Tk()
        self.app = gui.App(self.root, Catalog(self.path("data")))
        self.addCleanup(self.shut)

    def shut(self):
        try:
            self.app.close()
        except tk.TclError:
            pass     # already closed by the test
        self.app = self.root = None
        gc.collect()     # Tk objects must be freed on this thread, not in a later worker

    def wait(self, condition, timeout=30):
        end = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), end, "timeout; log:\n" + self.app.log_text())
            self.root.update()
            time.sleep(0.01)

    def idle(self):
        self.wait(lambda: not self.app.busy)

    def fill(self, *names):
        for i, n in enumerate(names):
            tone(self.path("card", n), 0.05, 0.2, freq=300 + 50 * i)

    def open_card(self):
        self.app.use_folder(self.card)
        self.idle()

    def rows(self):
        t = self.app.tree
        return [tuple(str(v) for v in t.item(i, "values")) for i in t.get_children()]

    def select(self, *indexes):
        ids = self.app.tree.get_children()
        self.app.tree.selection_set([ids[i] for i in indexes])
        self.root.update()

    def test_add_rename_delete_save_and_test_on_board(self):
        self.fill("0001_Selamat datang.wav", "0002_Terima kasih.wav", "0003_Ditolak.wav")
        self.open_card()
        app = self.app
        self.assertEqual([r[:3] for r in self.rows()], [
            ("1", "Selamat datang", "0001_Selamat datang.wav"),
            ("2", "Terima kasih", "0002_Terima kasih.wav"),
            ("3", "Ditolak", "0003_Ditolak.wav")])
        self.assertEqual(str(app.save_button["state"]), "disabled")

        self.select(0)
        app.apply_edit(app.selected()[0], "1", "Halo")
        self.select(2)
        app.delete()
        app.add_paths([tone(self.path("Silakan.wav"))])
        self.idle()
        self.assertEqual([r[4] for r in self.rows()], ["Diubah", "", "Akan dihapus", "Baru"])
        self.assertIn("3 perubahan", app.change_label["text"])
        self.assertEqual(self.files()[0], "0001_Selamat datang.wav")
        self.assertEqual(str(app.save_button["state"]), "normal")

        app.save()
        self.idle()
        self.box.showerror.assert_not_called()
        self.assertEqual(self.files(), ["0001_Halo.wav", "0002_Terima kasih.wav",
                                        "0003_Silakan.wav"])
        self.assertEqual(str(app.save_button["state"]), "disabled")

        srv = mock_board.server(0, [1, 2], delay=0.2)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        tab = app.board
        tab.host.set("127.0.0.1")
        tab.port.set(str(srv.server_address[1]))
        tab.toggle_connection()
        self.wait(lambda: tab.connected)
        tab.play_all()
        self.wait(lambda: tab.test is None)
        self.assertEqual([tab.tree.set(i, "result") for i in tab.tree.get_children()],
                         [board.OK, board.OK, board.MISSING])

    def test_number_taken_offers_swap(self):
        self.fill("0001_a.wav", "0002_b.wav")
        self.open_card()
        self.assertTrue(self.app.apply_edit(self.app.session.items[0], "2", "a"))
        self.box.askyesno.assert_called_once()
        self.assertEqual([r[2] for r in self.rows()], ["0001_b.wav", "0002_a.wav"])

    def test_declined_swap_and_bad_number_change_nothing(self):
        self.fill("0001_a.wav", "0002_b.wav")
        self.open_card()
        self.box.askyesno.return_value = False
        item = self.app.session.items[0]
        self.assertFalse(self.app.apply_edit(item, "2", "a"))
        self.assertFalse(self.app.apply_edit(item, "dua", "a"))
        self.box.showerror.assert_called_once()
        self.assertFalse(self.app.session.changed)

    def test_undo_one_and_all(self):
        self.fill("0001_a.wav", "0002_b.wav")
        self.open_card()
        self.select(0, 1)
        self.app.delete()
        self.select(0)
        self.app.undo()
        self.assertEqual([r[4] for r in self.rows()], ["", "Akan dihapus"])
        self.app.undo_all()
        self.assertEqual([r[4] for r in self.rows()], ["", ""])

    def test_closing_with_changes_asks(self):
        self.fill("0001_a.wav")
        self.open_card()
        self.select(0)
        self.app.delete()
        self.box.askyesno.return_value = False
        self.app.close()
        self.assertTrue(self.root.winfo_exists())
        self.box.askyesno.return_value = True

    def test_empty_card_needs_a_pattern_before_saving(self):
        self.open_card()
        self.app.add_paths([tone(self.path("Halo.wav"))])
        self.idle()
        self.app.save()
        self.idle()
        self.assertEqual(self.files(), [])
        self.assertEqual(self.app.tabs.index("current"), 2)
        self.app.style_names.set(True)
        self.app.apply_settings()
        self.idle()
        self.assertEqual(self.rows()[0][2], "0001_Halo.mp3")
        self.app.save()
        self.idle()
        self.assertEqual(self.files(), ["0001_Halo.mp3"])

    def test_restore_backup(self):
        self.fill("0001_a.wav", "0002_b.wav")
        self.open_card()
        self.select(1)
        self.app.delete()
        self.app.save()
        self.idle()
        self.assertEqual(self.files(), ["0001_a.wav"])
        backups = self.app.catalog.backups
        self.app.restore_from(os.path.join(backups, os.listdir(backups)[0]))
        self.idle()
        self.app.save()
        self.idle()
        self.assertEqual(self.files(), ["0001_a.wav", "0002_b.wav"])

    def test_actions_without_card_explain(self):
        self.app.add()
        self.app.delete()
        self.assertEqual(self.box.showinfo.call_count, 2)


if __name__ == "__main__":
    unittest.main()
