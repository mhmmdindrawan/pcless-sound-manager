import unittest

from pcless_sound import board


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


if __name__ == "__main__":
    unittest.main()
