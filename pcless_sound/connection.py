"""Background TCP client that reports events through a thread-safe queue.

The GUI thread calls connect()/close()/send() and drains `events` from a
periodic timer, so no Tk call ever happens off the main thread.
"""

import errno
import queue
import socket
import threading
from typing import Optional

CONNECT_TIMEOUT = 10.0

# The original showed Winsock codes; map the portable errors onto them so the
# log reads the same on every OS.
WSAETIMEDOUT = 10060
WSAECONNREFUSED = 10061
WSAEADDRNOTAVAIL = 10049

ERROR_TEXT = {
    WSAETIMEDOUT: "IP address not found!",
    WSAECONNREFUSED: "Cannot access port!",
    WSAEADDRNOTAVAIL: "Invalid IP address!",
}


def winsock_code(exc: BaseException) -> int:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return WSAETIMEDOUT
    if isinstance(exc, socket.gaierror):
        return WSAEADDRNOTAVAIL
    if isinstance(exc, ConnectionRefusedError):
        return WSAECONNREFUSED
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None) or 0
    mapping = {
        errno.ETIMEDOUT: WSAETIMEDOUT,
        errno.EHOSTUNREACH: WSAETIMEDOUT,
        errno.ENETUNREACH: WSAETIMEDOUT,
        errno.ECONNREFUSED: WSAECONNREFUSED,
        errno.EADDRNOTAVAIL: WSAEADDRNOTAVAIL,
        errno.EINVAL: WSAEADDRNOTAVAIL,
    }
    return mapping.get(code, code)


class Connection:
    """One TCP connection at a time.

    Events put on `events`:
      ("connected",)            socket is up
      ("data", bytes)           bytes received
      ("disconnected",)         closed by us or by the peer
      ("error", code)           connect/read failure (Winsock-style code)
    """

    def __init__(self) -> None:
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self._sock: Optional[socket.socket] = None
        self._lock = threading.Lock()
        self._generation = 0

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def connect(self, host: str, port: int) -> None:
        with self._lock:
            self._generation += 1
            gen = self._generation
        threading.Thread(target=self._run, args=(host, port, gen), daemon=True).start()

    def close(self) -> None:
        """Close or abort a pending connect.  Reports 'disconnected' if it was up."""
        with self._lock:
            self._generation += 1
            sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
            self.events.put(("disconnected",))

    def send(self, data: bytes) -> bool:
        with self._lock:
            sock = self._sock
        if sock is None:
            return False
        try:
            sock.sendall(data)
            return True
        except OSError as exc:
            self._fail(sock, exc)
            return False

    # -- worker -----------------------------------------------------------
    def _current(self, gen: int) -> bool:
        with self._lock:
            return gen == self._generation

    def _fail(self, sock: socket.socket, exc: BaseException) -> None:
        with self._lock:
            if self._sock is not sock:
                return
            self._sock = None
        try:
            sock.close()
        except OSError:
            pass
        self.events.put(("error", winsock_code(exc)))

    def _run(self, host: str, port: int, gen: int) -> None:
        try:
            sock = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT)
        except (OSError, ValueError) as exc:
            if self._current(gen):
                self.events.put(("error", winsock_code(exc)))
            return
        sock.settimeout(None)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with self._lock:
            if gen != self._generation:
                sock.close()
                return
            self._sock = sock
        self.events.put(("connected",))

        while True:
            try:
                data = sock.recv(4096)
            except OSError as exc:
                self._fail(sock, exc)
                return
            if not data:
                with self._lock:
                    mine = self._sock is sock
                    if mine:
                        self._sock = None
                if mine:
                    sock.close()
                    self.events.put(("disconnected",))
                return
            self.events.put(("data", data))
