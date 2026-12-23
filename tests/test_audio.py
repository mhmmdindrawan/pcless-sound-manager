import os
import unittest

from pcless_sound import audio
from pcless_sound.audio import Format
from tests.util import Temp, tone


@unittest.skipUnless(audio.find_ffmpeg(), "needs ffmpeg")
class AudioTest(Temp):
    def test_same_loudness_and_trimmed(self):
        for src in (tone(self.path("q.wav"), 0.03, silence=0.7), tone(self.path("l.wav"), 0.9)):
            info = audio.convert(src, self.path("out.mp3"), audio.DEFAULT_FORMAT)
            self.assertAlmostEqual(info.seconds, 1.0, delta=0.15)
            self.assertAlmostEqual(info.mean, audio.TARGET_MEAN_DB, delta=1.0)

    def test_follows_requested_format(self):
        src = tone(self.path("a.wav"))
        for fmt in (Format(".wav", 8000, 1), Format(".mp3", 22050, 2), Format(".mp3", 8000, 1),
                    Format(".wav", 44100, 2)):
            out = self.path("o" + fmt.ext)
            info = audio.convert(src, out, fmt)
            self.assertEqual((info.rate, info.channels), (fmt.rate, fmt.channels))

    def test_mp3_has_no_tag(self):
        out = self.path("o.mp3")
        audio.convert(tone(self.path("a.wav")), out, audio.DEFAULT_FORMAT)
        self.assertEqual(self.read("o.mp3")[:1], b"\xff")

    def test_rejects_silence_and_garbage(self):
        for src in (tone(self.path("s.wav"), 0), self.put("x.mp3", "bukan audio")):
            with self.assertRaises(audio.AudioError):
                audio.convert(src, self.path("o.mp3"), audio.DEFAULT_FORMAT)
        self.assertFalse(os.path.exists(self.path("o.mp3")))


if __name__ == "__main__":
    unittest.main()
