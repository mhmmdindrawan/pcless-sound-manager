import math
import os
import shutil
import struct
import tempfile
import unittest
import wave


def tone(path, level=0.1, seconds=1.0, silence=0.0, rate=22050, freq=440):
    pad = [0] * int(silence * rate)
    body = [int(32767 * level * math.sin(2 * math.pi * freq * i / rate))
            for i in range(int(seconds * rate))]
    data = pad + body + pad
    os.makedirs(os.path.dirname(path), exist_ok=True)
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
        with open(p, "wb") as f:
            f.write(text.encode())
        return p

    def read(self, name):
        with open(self.path(name), "rb") as f:
            return f.read()

    def files(self, folder="card"):
        return sorted(os.listdir(self.path(folder)))
