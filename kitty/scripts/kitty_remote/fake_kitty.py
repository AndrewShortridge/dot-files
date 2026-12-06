"""Test double: an in-process fake kitty that records one remote-control request on an abstract socket.

Lives in the shared package so every suite that talks to kitty (the client's,
the Drawer's, the Workspaces') uses the one fake; scripts/tests has no package
name of its own to import it by.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from collections.abc import Callable
from itertools import count

from kitty_remote.client import frame, read_frame, socket_path

_names = count()


def unused_address() -> str:
    """A fresh abstract-namespace address nothing listens on."""
    return f"unix:@kitty-remote-test-{os.getpid()}-{next(_names)}"


def reply_with(response: object) -> Callable[[socket.socket], None]:
    return lambda connection: connection.sendall(frame(json.dumps(response).encode()))


class FakeKittyServer:
    """Records the body of the first request on `address`, then runs `reply` on its connection."""

    def __init__(self, address: str, reply: Callable[[socket.socket], object]) -> None:
        self.address = address
        self.request = b""
        self._reply = reply
        self._stop = threading.Event()
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(socket_path(address))
        self._server.listen()
        self._server.settimeout(0.05)  # so the serving thread notices close()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        """Serve connections until one carries a request; connections that only probe are dropped."""
        while True:
            try:
                connection, _ = self._server.accept()
            except TimeoutError:
                if self._stop.is_set():
                    return
                continue
            with connection:
                connection.settimeout(2)
                try:
                    self.request = read_frame(connection)
                except ConnectionError:
                    continue
                self._reply(connection)
                return

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self._server.close()
