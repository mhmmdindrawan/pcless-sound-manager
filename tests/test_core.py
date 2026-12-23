import math
import os
import shutil
import struct
import tempfile
import unittest
import wave
from unittest import mock

from pcless_sound import audio, board, card
from pcless_sound.library import Library, LibraryError


def tone(path, level=0.1, seconds=1.0, silence=0.0, rate=22050):
    pad = [0] * int(silence * rate)
    body = [int(32767 * level * math.sin(2 * math.pi * 440 * i / rate))
            for i in range(int(seconds * rate))]
    data = pad + body + pad
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<%dh" % len(data), *data))
    return path


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.card = self.path("card")
        os.mkdir(self.card)

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def put(self, name, text):
        p = self.path(name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
        return p

    def read(self, name):
        with open(self.path(name)) as f:
            return f.read()


class CardTest(Temp):
    def test_detect(self):
        self.assertEqual(card.detect(self.card), (None, []))
        self.put("card/0001.mp3", "a")
        self.put("card/0002_halo.mp3", "b")
        self.put("card/._0001.mp3", "junk")
        self.assertEqual(card.detect(self.card), (card.Scheme("", 4), []))
        for i in range(1, 5):
            self.put("card/MP3/%05d.mp3" % i, "x")
        scheme, warnings = card.detect(self.card)
        self.assertEqual(scheme, card.Scheme("MP3", 5))
        self.assertEqual(len(warnings), 1)

    def test_unnumbered_is_reported(self):
        self.put("card/selamat.mp3", "a")
        scheme, warnings = card.detect(self.card)
        self.assertIsNone(scheme)
        self.assertIn("selamat.mp3", warnings[0])

    def test_unpadded_names(self):
        self.put("card/1.mp3", "a")
        self.put("card/10.mp3", "a")
        self.assertEqual(card.detect(self.card)[0], card.Scheme("", 1))

    def test_copy_keeps_others_and_order(self):
        self.put("card/0001.mp3", "old1")
        self.put("card/0003_x.wav", "old3")
        self.put("card/config.txt", "cfg")
        new = {1: self.put("a.mp3", "new1"), 2: self.put("b.mp3", "new2")}
        plan = card.Plan(self.card, card.Scheme("", 4), new)
        self.assertEqual((plan.added, plan.replaced, plan.kept, plan.deleted), ([2], [1], [3], []))
        self.assertFalse(plan.gaps)
        order = []
        backup = plan.apply(self.path("bk"), order.append)
        self.assertEqual([x for x in order if x.startswith("Menulis")],
                         ["Menulis 0001.mp3", "Menulis 0002.mp3", "Menulis 0003_x.wav"])
        self.assertEqual(sorted(os.listdir(self.card)),
                         ["0001.mp3", "0002.mp3", "0003_x.wav", "config.txt"])
        self.assertEqual([self.read("card/" + n) for n in ("0001.mp3", "0002.mp3", "0003_x.wav")],
                         ["new1", "new2", "old3"])
        self.assertEqual(sorted(os.listdir(backup)), ["0001.mp3", "0003_x.wav"])

    def test_delete_others_and_gap(self):
        self.put("card/0009.mp3", "old")
        plan = card.Plan(self.card, card.Scheme("", 4), {2: self.put("a.mp3", "n")}, True)
        self.assertEqual(plan.deleted, [9])
        self.assertTrue(plan.gaps)
        plan.apply(self.path("bk"))
        self.assertEqual(os.listdir(self.card), ["0002.mp3"])

    def test_new_folder_on_empty_card(self):
        plan = card.Plan(self.card, card.Scheme("MP3", 4), {1: self.put("a.mp3", "n")})
        self.assertIsNone(plan.apply(self.path("bk")))
        self.assertEqual(self.read("card/MP3/0001.mp3"), "n")

    def test_failure_restores_card(self):
        self.put("card/0001.mp3", "old1")
        self.put("card/0002.mp3", "old2")
        plan = card.Plan(self.card, card.Scheme("", 4), {1: self.put("a.mp3", "new"),
                                                        3: self.put("c.mp3", "bad")})
        real = card._copy

        def flaky(src, dst):
            if dst.endswith("0003.mp3"):
                raise OSError("kartu rusak")
            real(src, dst)
        with mock.patch.object(card, "_copy", flaky):
            with self.assertRaisesRegex(card.CardError, "sudah dikembalikan"):
                plan.apply(self.path("bk"))
        self.assertEqual(sorted(os.listdir(self.card)), ["0001.mp3", "0002.mp3"])
        self.assertEqual(self.read("card/0001.mp3"), "old1")

    def test_no_space_changes_nothing(self):
        self.put("card/0001.mp3", "old1")
        plan = card.Plan(self.card, card.Scheme("", 4), {1: self.put("a.mp3", "new")})
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=0)):
            with self.assertRaises(card.CardError):
                plan.apply(self.path("bk"))
        self.assertEqual(self.read("card/0001.mp3"), "old1")

    def test_linux_mounts(self):
        m = self.put("mounts", "/dev/sda1 / ext4 rw 0 0\n"
                               "/dev/sdb1 /media/user/MY\\040CARD vfat rw 0 0\n")
        self.assertEqual([p for p, _ in card._linux_cards(m)], ["/media/user/MY CARD"])


class BoardTest(unittest.TestCase):
    def test_wire(self):
        self.assertEqual(board.play(0, 1), b"\xa6MT00001\xa9")
        self.assertEqual(board.play(1, 123), b"\xa6MTR00123\xa9")
        self.assertEqual(board.stop(0), b"\xa6MS\xa9")
        self.assertEqual(board.stop(1), b"\xa6MST\xa9")

    def test_split_frames(self):
        f = board.Frames()
        self.assertEqual(f.feed(b"\xa6MT"), [])
        self.assertEqual(f.feed(b"OK\xa9\xa6PLAYEND\xa9\xa6I"), [b"MTOK", b"PLAYEND"])

    def result(self, frames, now=0):
        t = board.PlayTest(1, 2.0, 0)
        for x in frames:
            t.frame(x)
        t.tick(now)
        return t.result

    def test_results(self):
        self.assertEqual(self.result([b"MTOK", b"PLAYEND"]), board.OK)
        self.assertEqual(self.result([b"MTR", b"NTR"]), board.MISSING)
        self.assertEqual(self.result([b"IN1ON"], 2), board.NO_ANSWER)
        self.assertEqual(self.result([b"ERR"]), board.FAILED)
        self.assertIsNone(self.result([b"MTOK"], 6))
        self.assertEqual(self.result([b"MTOK"], 8), board.NO_END)


@unittest.skipUnless(audio.find_ffmpeg(), "needs ffmpeg")
class AudioTest(Temp):
    def test_levels_trim_and_formats(self):
        quiet = tone(self.path("q.wav"), 0.03, silence=0.7)
        loud = tone(self.path("l.wav"), 0.9)
        for fmt, (ext, _) in audio.FORMATS.items():
            means = []
            for src in (quiet, loud):
                out = self.path("out." + ext)
                seconds = audio.convert(src, out, fmt)
                self.assertAlmostEqual(seconds, 1.0, delta=0.15)
                means.append(audio.measure(out)[0])
            for m in means:
                self.assertAlmostEqual(m, audio.TARGET_MEAN_DB, delta=1.0)

    def test_mp3_has_no_tag(self):
        out = self.path("o.mp3")
        audio.convert(tone(self.path("a.wav")), out, "MP3 128 kbps")
        with open(out, "rb") as f:
            self.assertEqual(f.read(1), b"\xff")

    def test_rejects_silence_and_garbage(self):
        for src in (tone(self.path("s.wav"), 0), self.put("x.mp3", "bukan audio")):
            with self.assertRaises(audio.AudioError):
                audio.convert(src, self.path("o.mp3"), "MP3 128 kbps")
        self.assertFalse(os.path.exists(self.path("o.mp3")))

    def test_library(self):
        lib = Library(self.path("lib"))
        a = lib.add(tone(self.path("0005_Selamat datang.wav")))
        b = lib.add(tone(self.path("terima kasih.wav")))
        self.assertEqual((a["number"], a["name"]), (5, "Selamat datang"))
        self.assertEqual((b["number"], b["name"]), (1, "terima kasih"))
        with self.assertRaises(LibraryError):
            lib.edit(b["id"], 5, "x")
        lib.settings["format"] = "WAV 16-bit"
        self.assertTrue(lib.output_file(a).endswith(".wav"))
        lib.save()
        again = Library(self.path("lib"))
        self.assertEqual([t["number"] for t in again.tracks], [1, 5])
        again.remove(a["id"])
        self.assertEqual(len(os.listdir(again.sources)), 1)
        self.assertEqual(len(os.listdir(again.rendered)), 1)

    def test_raw_is_untouched(self):
        src = tone(self.path("0002.wav"))
        lib = Library(self.path("lib"))
        t = lib.add(src, raw=True)
        with open(src, "rb") as x, open(lib.output_file(t), "rb") as y:
            self.assertEqual(x.read(), y.read())


if __name__ == "__main__":
    unittest.main()
