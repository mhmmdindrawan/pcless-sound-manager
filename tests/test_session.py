import os
import time
import unittest
from unittest import mock

from pcless_sound import audio, card
from pcless_sound.catalog import Catalog
from pcless_sound.session import NumberTaken, Session, SessionError
from tests.util import Temp, tone


@unittest.skipUnless(audio.find_ffmpeg(), "needs ffmpeg")
class SessionTest(Temp):
    def fill(self, *names):
        for i, n in enumerate(names):
            tone(self.path("card", n), 0.05, 0.2, rate=16000, freq=300 + 50 * i)

    def open(self):
        style, _, _ = card.detect(self.card)
        s = Session(self.card, style, Catalog(self.path("data")), self.path("work"))
        s.load()
        return s

    def sentences(self):
        self.fill("0001_Selamat datang.wav", "0002_Terima kasih.wav", "0003_Kartu ditolak.wav")
        return self.open()

    def item(self, s, number):
        return next(i for i in s.items if i.number == number and not i.deleted)

    def test_shows_card(self):
        s = self.sentences()
        self.assertEqual([(i.number, i.name, s.target_name(i), i.status) for i in s.items],
                         [(1, "Selamat datang", "0001_Selamat datang.wav", ""),
                          (2, "Terima kasih", "0002_Terima kasih.wav", ""),
                          (3, "Kartu ditolak", "0003_Kartu ditolak.wav", "")])
        self.assertAlmostEqual(s.items[0].info.seconds, 0.2, delta=0.05)
        self.assertFalse(s.changed)
        self.assertEqual(s.fmt, audio.Format(".wav", 16000, 1))

    def test_rename_delete_add_then_save(self):
        s = self.sentences()
        untouched = self.read("card/0002_Terima kasih.wav")
        s.edit(self.item(s, 1), 1, "Halo: apa kabar?")
        s.delete(self.item(s, 3))
        new = s.add(tone(self.path("Silakan masuk.wav"), 0.3))
        self.assertEqual((new.number, new.name, new.status), (3, "Silakan masuk", "Baru"))
        self.assertEqual(self.files()[0], "0001_Selamat datang.wav")     # nothing written yet
        s.save()
        self.assertEqual(self.files(), ["0001_Halo apa kabar.wav", "0002_Terima kasih.wav",
                                        "0003_Silakan masuk.wav"])
        self.assertEqual(self.read("card/0002_Terima kasih.wav"), untouched)
        self.assertFalse(s.changed)
        info = audio.measure(self.path("card", "0003_Silakan masuk.wav"))
        self.assertEqual((info.rate, info.channels), (16000, 1))

    def test_number_only_card_keeps_names_on_pc(self):
        self.fill("001.wav", "002.wav")
        s = self.open()
        before = {n: os.stat(self.path("card", n)).st_mtime_ns for n in self.files()}
        s.edit(self.item(s, 1), 1, "Selamat datang")
        self.assertEqual(s.target_name(self.item(s, 1)), "001.wav")
        self.assertTrue(s.changed)
        self.assertFalse(s.card_changed)
        self.assertIsNone(s.save())
        self.assertEqual({n: os.stat(self.path("card", n)).st_mtime_ns for n in self.files()}, before)
        self.assertEqual(self.item(self.open(), 1).name, "Selamat datang")

    def test_swap_numbers_and_undo(self):
        s = self.sentences()
        a, b = self.item(s, 1), self.item(s, 2)
        with self.assertRaises(NumberTaken) as e:
            s.edit(a, 2, a.name)
        self.assertIs(e.exception.other, b)
        s.edit(a, 2, a.name, swap=True)
        self.assertEqual((s.target_name(a), s.target_name(b)),
                         ("0002_Selamat datang.wav", "0001_Terima kasih.wav"))
        s.undo(a)
        self.assertEqual((a.number, b.number, s.changed), (1, 2, False))

    def test_undo_delete_when_number_was_reused(self):
        s = self.sentences()
        old = self.item(s, 2)
        s.delete(old)
        new = s.add(tone(self.path("x.wav")))
        self.assertEqual(new.number, 2)
        self.assertIs(s.undo(old), new)
        self.assertEqual((old.number, old.deleted, new.number), (2, False, 4))

    def test_replace_keeps_name(self):
        s = self.sentences()
        before = self.read("card/0002_Terima kasih.wav")
        s.replace(self.item(s, 2), tone(self.path("baru.wav"), 0.3, 0.5))
        self.assertEqual(self.item(s, 2).status, "Diubah")
        s.save()
        self.assertEqual(len(self.files()), 3)
        self.assertNotEqual(self.read("card/0002_Terima kasih.wav"), before)

    def test_undo_all(self):
        s = self.sentences()
        s.edit(self.item(s, 1), 9, "x")
        s.delete(self.item(s, 2))
        s.add(tone(self.path("x.wav")))
        s.undo_all()
        self.assertEqual([(i.number, i.status) for i in s.items], [(1, ""), (2, ""), (3, "")])

    def test_restore_backup(self):
        s = self.sentences()
        original = {n: self.read("card/" + n) for n in self.files()}
        s.edit(self.item(s, 1), 1, "Lain")
        s.delete(self.item(s, 2))
        backup = s.save()
        s.restore(backup)
        self.assertTrue(s.changed)
        self.assertEqual(len(self.files()), 2)
        s.save()
        self.assertEqual({n: self.read("card/" + n) for n in self.files()}, original)

    def test_restore_rejects_folder_without_audio(self):
        s = self.sentences()
        os.mkdir(self.path("kosong"))
        with self.assertRaises(SessionError):
            s.restore(self.path("kosong"))
        self.assertFalse(s.changed)

    def test_unnumbered_file(self):
        self.fill("0001_a.wav", "0002_b.wav", "selamat.wav")
        s = self.open()
        item = s.items[-1]
        self.assertEqual((item.number, item.name), (None, "selamat"))
        s.edit(item, 3, "selamat")
        self.assertEqual(s.target_name(item), "0003_selamat.wav")

    def test_duplicates_and_broken_files_survive(self):
        self.fill("0001_a.wav", "0001_b.wav")
        self.put("card/0002_rusak.wav", "bukan audio")
        s = self.open()
        self.assertEqual(len(s.items), 3)
        self.assertIsNone(self.item(s, 2).info)
        s.add(tone(self.path("c.wav")))
        s.save()
        self.assertEqual(self.files(), ["0001_a.wav", "0001_b.wav", "0002_rusak.wav", "0003_c.wav"])
        self.assertEqual(self.read("card/0002_rusak.wav"), b"bukan audio")

    def test_number_from_file_name(self):
        s = self.sentences()
        a = s.add(tone(self.path("0007_Tujuh.wav")))
        b = s.add(tone(self.path("0001_Satu.wav")))
        self.assertEqual((a.number, a.name, b.number, b.name), (7, "Tujuh", 4, "Satu"))

    def test_bad_number_and_same_filename(self):
        s = self.sentences()
        for n in (0, 65536):
            with self.assertRaises(SessionError):
                s.edit(self.item(s, 1), n, "x")
        self.fill("x.wav", "y.wav")
        s = self.open()
        x, y = [i for i in s.items if i.number is None]
        with self.assertRaises(SessionError):
            s.edit(x, None, "Y")

    def test_set_format_also_changes_sounds_not_saved_yet(self):
        s = self.sentences()
        new = s.add(tone(self.path("x.wav")))
        s.set_format(audio.Format(".mp3", 44100, 2))
        self.assertEqual(s.target_name(new), "0004_x.mp3")
        self.assertEqual((new.info.rate, new.info.channels), (44100, 2))
        self.assertEqual(s.target_name(self.item(s, 1)), "0001_Selamat datang.wav")

    def test_can_save_again_after_a_failed_save(self):
        s = self.sentences()
        s.edit(self.item(s, 1), 1, "Halo")
        real = card._copy

        def flaky(src, dst):
            if dst.endswith("Kartu ditolak.wav") and dst.startswith(self.card) and not failed:
                failed.append(dst)
                raise OSError("kontak kartu")
            real(src, dst)
        failed = []
        time.sleep(0.05)
        with mock.patch.object(card, "_copy", flaky):
            with self.assertRaisesRegex(card.CardError, "sudah dikembalikan"):
                s.save()
        self.assertTrue(s.changed)
        s.save()
        self.assertEqual(self.files()[0], "0001_Halo.wav")

    def test_name_case_change(self):
        s = self.sentences()
        s.edit(self.item(s, 1), 1, "SELAMAT DATANG")
        s.save()
        self.assertIn("0001_SELAMAT DATANG.wav", self.files())


if __name__ == "__main__":
    unittest.main()
