"""Real window + mock board + a folder acting as the card."""
import os
import sys
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from pcless_sound import audio, board, gui
from pcless_sound.library import Library
from tests.test_core import Temp, tone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import mock_board  # noqa: E402

try:
    tk.Tk().destroy()
    DISPLAY = True
except tk.TclError:
    DISPLAY = False


@unittest.skipUnless(DISPLAY and audio.find_ffmpeg(), "needs a display and ffmpeg")
class GuiTest(Temp):
    def wait(self, condition, timeout=30):
        end = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), end, "timeout; log:\n" + self.app.log_box.get("1.0", "end"))
            self.root.update()
            time.sleep(0.01)

    def test_whole_flow(self):
        self.put("card/0001.mp3", "lama")
        self.put("card/0007.mp3", "tetap")
        srv = mock_board.server(0, [1], delay=0.2)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.root = tk.Tk()
        with mock.patch.object(gui, "messagebox") as box:
            box.askokcancel.return_value = True
            app = self.app = gui.App(self.root, Library(self.path("lib")))
            app.add_paths([tone(self.path("a.wav")), tone(self.path("b.wav"))])
            self.wait(lambda: not app.busy)
            self.assertEqual(len(app.tree.get_children()), 2)
            app.use_folder(self.card)
            self.assertEqual(app.scheme_box.get(), "0001")
            app.copy()
            self.wait(lambda: "Selesai" in app.log_box.get("1.0", "end"))
            box.showerror.assert_not_called()
            self.assertEqual(sorted(os.listdir(self.card)), ["0001.mp3", "0002.mp3", "0007.mp3"])
            self.assertEqual(self.read("card/0007.mp3"), "tetap")

            app.host.set("127.0.0.1")
            app.port.set(str(srv.server_address[1]))
            app.toggle_connection()
            self.wait(lambda: app.connect_button["text"] == "CLOSE")
            app.play_all()
            self.wait(lambda: app.test is None)
            self.assertEqual([app.tree.set(i, "test") for i in app.tree.get_children()],
                             [board.OK, board.MISSING])
            app.close()


if __name__ == "__main__":
    unittest.main()
