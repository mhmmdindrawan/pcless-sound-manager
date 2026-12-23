"""Sound commands of the PCLess LAN protocol (no I/O).

The full protocol is documented in pcless-tester-platform/docs/PROTOCOL.md.
"""

START, END = b"\xa6", b"\xa9"
DEFAULT, COMPASS = 0, 1
ANSWER_TIMEOUT = 1.5

OK, MISSING, NO_ANSWER, FAILED, NO_END = (
    "OK", "Tidak ada di kartu", "Board tidak menjawab", "Ditolak board", "Tidak ada PLAYEND")


def play(protocol, number):
    return START + (b"MTR" if protocol == COMPASS else b"MT") + b"%05d" % number + END


def stop(protocol):
    return START + (b"MST" if protocol == COMPASS else b"MS") + END


class PlayTest:
    """Follows one track from PLAY to its result."""

    def __init__(self, number, seconds, now):
        self.number = number
        self.answered = False
        self.result = None
        self._answer_by = now + ANSWER_TIMEOUT
        self._end_by = now + seconds + 5

    def frame(self, body):
        if self.result:
            return
        if body in (b"PLAYEND", b"PLE"):
            self.result = OK
        elif body in (b"NOTRACK", b"NTR"):
            self.result = MISSING
        elif not self.answered and body in (b"MTOK", b"MTR"):
            self.answered = True
        elif not self.answered and body.startswith(b"ERR"):
            self.result = FAILED

    def tick(self, now):
        if self.result:
            return
        if not self.answered and now > self._answer_by:
            self.result = NO_ANSWER
        elif now > self._end_by:
            self.result = NO_END


class Frames:
    """Cuts received bytes into frame bodies."""

    def __init__(self):
        self._buf = b""

    def feed(self, data):
        *parts, self._buf = (self._buf + data).split(END)
        return [p[p.rfind(START) + 1:] for p in parts]
