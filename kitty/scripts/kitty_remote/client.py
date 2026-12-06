"""kitty remote-control client.

Speaks kitty's wire protocol (kitty 0.51.1: kitty/remote_control.py,
tools/cmd/at/socket_io.go) over the unix socket directly, so a call costs a
socket round trip instead of a `kitten @` process.

  request : ESC P @kitty-cmd <json command> ESC \\
  response: ESC P @kitty-cmd {"ok": bool, "data"?: any, "error"?: str, "tb"?: str} ESC \\

Both peers start a frame at the first byte they send, and the JSON body is
ASCII with ESC escaped, so the first ESC \\ ends the frame. kitty keeps the
connection open after replying, and writes nothing back for `no_response`
commands; the client closes in both cases. The command carries
`kitty_window_id` only when the caller passes one: kitty resolves it in its own
window map (e.g. for `state:overlay_parent`), so it must name a window of the
kitty addressed, such as a kitten's own window; the caller's $KITTY_WINDOW_ID
from another kitty would name an unrelated window.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final, cast

from kitty_remote.tree import OSWindow, parse_tree

PREFIX: Final = b"\x1bP@kitty-cmd"
SUFFIX: Final = b"\x1b\\"
# What `kitten @` sends; kitty rejects only clients newer than itself.
PROTOCOL_VERSION: Final = (0, 26, 0)
_MAX_FRAME: Final = 16 * 1024 * 1024


class RemoteControlError(Exception):
    """kitty answered a command with ok=false."""

    def __init__(self, error: str, traceback: str | None) -> None:
        super().__init__(error)
        self.traceback = traceback


# Nobody listens on the address: no socket file, or a stale one.
NOBODY_LISTENING: Final = (ConnectionRefusedError, FileNotFoundError)


def socket_path(address: str) -> str:
    """`unix:/path` -> '/path'; `unix:@name` -> '\\0name' (Linux abstract namespace)."""
    scheme, _, path = address.partition(":")
    if scheme != "unix" or not path:
        raise ValueError(f"not a unix: remote-control address: {address!r}")
    return "\0" + path[1:] if path.startswith("@") else path


def frame(body: bytes) -> bytes:
    return PREFIX + body + SUFFIX


def read_frame(sock: socket.socket) -> bytes:
    """The body of the frame the peer sends on `sock`."""
    buffer = bytearray()
    end = -1
    while end == -1:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError(f"peer closed the connection after {len(buffer)} bytes without a complete frame")
        # Search only what is new, plus the bytes a split terminator may start in.
        start = max(len(PREFIX), len(buffer) - len(SUFFIX) + 1)
        buffer += chunk
        if len(buffer) > _MAX_FRAME:
            raise ConnectionError("kitty remote-control frame too large")
        end = buffer.find(SUFFIX, start)
    if not buffer.startswith(PREFIX):
        raise ConnectionError(f"malformed kitty remote-control frame: {bytes(buffer[:80])!r}")
    return bytes(buffer[len(PREFIX) : end])


def encode(
    command: str,
    payload: Mapping[str, object] | None = None,
    *,
    no_response: bool = False,
    kitty_window_id: int | None = None,
) -> bytes:
    message: dict[str, object] = {"cmd": command, "version": PROTOCOL_VERSION}
    if kitty_window_id is not None:
        message["kitty_window_id"] = kitty_window_id
    if no_response:
        message["no_response"] = True
    if payload is not None:
        message["payload"] = payload
    # ensure_ascii escapes ESC, so the body can never contain the ESC \ terminator.
    return frame(json.dumps(message, ensure_ascii=True, separators=(",", ":")).encode("ascii"))


def decode(body: bytes) -> object:
    """The `data` of a response body; raises RemoteControlError when kitty reports a failure."""
    response: dict[str, object] = json.loads(body)
    if response.get("ok") is not True:
        traceback = response.get("tb")
        raise RemoteControlError(str(response.get("error", "")), traceback if isinstance(traceback, str) else None)
    return response.get("data")


def action_string(name: str, *args: str) -> str:
    """A mappable action as kitty.conf's `map` writes it; kitty splits it shell-style again.

    Each of `args` must therefore already be quoted for kitty's action parser.
    """
    return " ".join((name, *args))


@dataclass(frozen=True, slots=True)
class KittyRemoteControl:
    timeout: float = 2.0

    @contextmanager
    def _connect(self, address: str) -> Generator[socket.socket, None, None]:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout)
            sock.connect(socket_path(address))
            yield sock

    def call(
        self,
        address: str,
        command: str,
        payload: Mapping[str, object] | None = None,
        *,
        no_response: bool = False,
        kitty_window_id: int | None = None,
    ) -> object:
        """Send one command; return the response `data` (None when absent or with `no_response`).

        `kitty_window_id` names the window the command comes from, in the kitty addressed.
        """
        with self._connect(address) as sock:
            sock.sendall(encode(command, payload, no_response=no_response, kitty_window_id=kitty_window_id))
            if no_response:
                return None
            return decode(read_frame(sock))

    def is_listening(self, address: str) -> bool:
        try:
            with self._connect(address):
                return True
        except NOBODY_LISTENING:
            return False

    def ls(self, address: str) -> list[OSWindow]:
        """The window tree."""
        return parse_tree(cast("str", self.call(address, "ls", {"output_format": "json"})))

    def action(self, address: str, name: str, *args: str) -> None:
        """Run a mappable action as kitty.conf would (`map ... name args`), on kitty's active window."""
        self.call(address, "action", {"action": action_string(name, *args)})

    def close_window(self, address: str, match: str, *, no_response: bool = False) -> None:
        """Close the windows `match` selects (kitty's match syntax, e.g. `id:7` or `all`), without confirmation."""
        self.call(address, "close-window", {"match": match}, no_response=no_response)
