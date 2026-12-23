import os
import unittest
from unittest import mock

from pcless_sound import card
from pcless_sound.card import Style
from tests.util import Temp


class NameTest(unittest.TestCase):
    def test_parse(self):
        for name, expected in {
                "0001.mp3": (1, "", ""), "0001_Selamat datang.wav": (1, "_", "Selamat datang"),
                "12 - Terima kasih.WAV": (12, " - ", "Terima kasih"),
                "003Kartu.mp3": (3, "", "Kartu"), "selamat.mp3": (None, "", "selamat"),
                "2pac.mp3": (None, "", "2pac"), "99999.mp3": (None, "", "99999")}.items():
            self.assertEqual(card.parse_name(name), expected, name)

    def test_clean(self):
        self.assertEqual(card.clean('  Tarif: 5.000/jam?  '), "Tarif 5.000jam")
        self.assertEqual(card.clean("..."), "")

    def test_long_sentences_are_kept(self):
        # the real card has names of up to 121 characters
        text = "Selamat datang silakan tekan tombol hijau untuk tiket parkir anda atau gunakan " \
               "kartu identitas anda untuk masuk"
        self.assertEqual(card.clean(text), text)
        self.assertEqual(len(card.clean("a" * 300)), card.MAX_NAME)


class DetectTest(Temp):
    def test_number_and_sentence(self):
        for n in ("0001_Selamat datang.wav", "0002_Terima kasih.wav", "0003.wav", "._0001.wav"):
            self.put("card/" + n, "x")
        self.assertEqual(card.detect(self.card), (Style("", 4, "_", True), True, []))

    def test_numbers_only_in_folder(self):
        for i in range(1, 4):
            self.put("card/MP3/%05d.mp3" % i, "x")
        self.assertEqual(card.detect(self.card), (Style("MP3", 5, "_", False), True, []))

    def test_unpadded(self):
        for n in ("1.mp3", "2.mp3", "10.mp3"):
            self.put("card/" + n, "x")
        self.assertEqual(card.detect(self.card)[0].width, 1)

    def test_empty_card_is_unknown(self):
        self.assertEqual(card.detect(self.card), (Style("", 4, "_", False), False, []))

    def test_unnumbered_files_are_reported(self):
        self.put("card/suara/selamat.mp3", "x")
        style, known, warnings = card.detect(self.card)
        self.assertEqual((style.folder, known, len(warnings)), ("suara", False, 1))

    def test_several_folders_warn(self):
        self.put("card/01/001.mp3", "x")
        self.put("card/01/002.mp3", "x")
        self.put("card/02/001.mp3", "x")
        style, _, warnings = card.detect(self.card)
        self.assertEqual((style.folder, len(warnings)), ("01", 1))

    def test_linux_mounts(self):
        m = self.put("mounts", "/dev/sda1 / ext4 rw 0 0\n"
                               "/dev/sdb1 /media/user/MY\\040CARD vfat rw 0 0\n")
        self.assertEqual([p for p, _ in card._linux_cards(m)], ["/media/user/MY CARD"])


class WriteTest(Temp):
    def setUp(self):
        super().setUp()
        self.put("card/0001.mp3", "old1")
        self.put("card/0002.mp3", "old2")
        self.put("card/config.txt", "cfg")
        self.new = self.put("new.mp3", "new")
        self.snap = card.snapshot(self.card)

    def write(self, jobs, progress=lambda t: None):
        return card.write(self.card, self.snap, jobs, self.path("bk"), progress)

    def test_rewrites_in_given_order_with_backup(self):
        order = []
        backup = self.write([("0001.mp3", self.new), ("0003.mp3", self.path("card", "0002.mp3"))],
                            order.append)
        self.assertEqual([x for x in order if x.startswith("Menulis")],
                         ["Menulis 0001.mp3", "Menulis 0003.mp3"])
        self.assertEqual(self.files(), ["0001.mp3", "0003.mp3", "config.txt"])
        self.assertEqual((self.read("card/0001.mp3"), self.read("card/0003.mp3")),
                         (b"new", b"old2"))
        self.assertEqual(sorted(os.listdir(backup)), ["0001.mp3", "0002.mp3"])

    def test_creates_folder_on_empty_card(self):
        folder = self.path("card", "MP3")
        self.assertIsNone(card.write(folder, card.snapshot(folder), [("0001.mp3", self.new)],
                                     self.path("bk")))
        self.assertEqual(self.read("card/MP3/0001.mp3"), b"new")

    def test_failure_in_the_middle_restores(self):
        real = card._copy

        def flaky(src, dst):
            if dst.endswith("0003.mp3"):
                raise OSError("kartu rusak")
            real(src, dst)
        with mock.patch.object(card, "_copy", flaky):
            with self.assertRaisesRegex(card.CardError, "sudah dikembalikan"):
                self.write([("0001.mp3", self.new), ("0003.mp3", self.new)])
        self.assertEqual(self.files(), ["0001.mp3", "0002.mp3", "config.txt"])
        self.assertEqual(self.read("card/0001.mp3"), b"old1")

    def test_write_protected_card_is_untouched(self):
        real = card._copy

        def locked(src, dst):
            if dst.startswith(self.card):
                raise PermissionError("write-protected")
            real(src, dst)
        with mock.patch.object(card, "_copy", locked), \
                mock.patch.object(card, "_remove", side_effect=PermissionError("write-protected")):
            with self.assertRaisesRegex(card.CardError, "tidak berubah"):
                self.write([("0001.mp3", self.new)])
        self.assertEqual(self.read("card/0001.mp3"), b"old1")

    def test_changed_outside_is_refused(self):
        self.put("card/0009.mp3", "x")
        with self.assertRaisesRegex(card.CardError, "berubah"):
            self.write([("0001.mp3", self.new)])
        self.assertEqual(self.files(), ["0001.mp3", "0002.mp3", "0009.mp3", "config.txt"])

    def test_no_space_changes_nothing(self):
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=0)):
            with self.assertRaisesRegex(card.CardError, "Ruang"):
                self.write([("0001.mp3", self.new)])
        self.assertEqual(self.read("card/0001.mp3"), b"old1")

    def test_backup_failure_changes_nothing(self):
        with mock.patch.object(card, "_copy", side_effect=OSError("disk penuh")):
            with self.assertRaisesRegex(card.CardError, "belum diubah"):
                self.write([("0001.mp3", self.new)])
        self.assertEqual(self.read("card/0001.mp3"), b"old1")
        self.assertEqual(self.files("bk"), [])


if __name__ == "__main__":
    unittest.main()
