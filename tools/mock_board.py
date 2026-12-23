"""Stand-in PCLess board for sound tests, no hardware needed.

    python tools/mock_board.py --port 5000 --tracks 1,2,3
"""

import argparse
import os
import socketserver
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pcless_sound.board import END, START, Frames  # noqa: E402


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        frames, timer = Frames(), None
        while True:
            try:
                data = self.request.recv(4096)
            except OSError:
                return
            if not data:
                return
            for body in frames.feed(data):
                compass = body[:3] in (b"MTR", b"MST")
                if timer:
                    timer.cancel()
                if body.startswith(b"MT"):
                    known = int(body[-5:]) in self.server.tracks
                    event = ((b"PLE" if known else b"NTR") if compass
                             else (b"PLAYEND" if known else b"NOTRACK"))
                    self.reply(b"MTR" if compass else b"MTOK")
                    timer = threading.Timer(self.server.delay, self.reply, [event])
                    timer.daemon = True
                    timer.start()
                elif body.startswith(b"MS"):
                    self.reply(b"MST" if compass else b"MSOK")
                else:
                    self.reply(b"ERR")

    def reply(self, body):
        try:
            self.request.sendall(START + body + END)
        except OSError:
            pass


def server(port, tracks, delay=1.0, host="127.0.0.1"):
    s = socketserver.ThreadingTCPServer((host, port), Handler)
    s.daemon_threads = True
    s.tracks, s.delay = set(tracks), delay
    return s


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--tracks", default="1,2,3")
    a = ap.parse_args()
    print("mock board on 127.0.0.1:%d" % a.port)
    server(a.port, map(int, a.tracks.split(","))).serve_forever()
