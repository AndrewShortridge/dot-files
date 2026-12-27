"""Test-only probe for test_live_program_status.py, test_live_config_reload.py and test_live_*_turns.py (omp, Claude
Code); three roles in one file.

It also holds kitty's program status record (`ProgramStatusRecord`, built by `program_status_record`), the one
shape every test that tells the watcher or reads `ls` uses.

  watcher program_status_probe.py              (kitty.conf) records the watcher calls
  kitten program_status_probe.py press WINDOW  presses ctrl+u in WINDOW as a key event
  python program_status_probe.py OUT           asks kitty its program status support

As a global watcher it appends one JSON line (`RecordedCall`) per call of
`on_program_status_change`, `on_cmd_startstop`, `on_close` and
`on_focus_change` to a file in kitty's config dir, so the test sees what a
watcher is told, in order, and when. kitty calls `on_load` once each time it
runs this file as a watcher, so its `load` lines count those runs.

As a no-UI kitten it presses a key through kitty's own key entry point
(`fast_data_types.inject_key`, the function kitty's GLFW key callback calls),
so kitty takes it as a key event: remote control's send-key and send-text only
write to the program. It first appends a `key` line, so the test can tell the
calls the key caused from the ones before it. kitty runs a no-UI kitten
inside the remote-control command that starts it, so the `key` line and the
key's effects are recorded before that command returns. A kitten that cannot
press (the window not active, or `inject_key`, which is undocumented and
missing from fast_data_types.pyi, gone after a kitty upgrade) writes no `key`
line, and kitty sends its error back to the remote-control caller; nothing
reaches kitty's log.

Run as a program in a kitty window, it puts its terminal in raw mode, writes
the OSC 7501 support query and writes kitty's reply, as bytes, to OUT.
"""

from __future__ import annotations

import importlib
import json
import os
import select
import sys
import time
import tty
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol, TypedDict, cast

_CALLS_FILE: Final = "program-status-calls.jsonl"
_SUPPORT_QUERY: Final = b"\x1b]7501;?\x1b\\"
_ST: Final = b"\x1b\\"
_REPLY_TIMEOUT_S: Final = 3.0
_KEY: Final = "u"
"""ctrl+u: unmapped in a default kitty.conf, and only kills the line at the shell's prompt."""

if TYPE_CHECKING:

    class WatchedWindow(Protocol):
        @property
        def id(self) -> int: ...
        @property
        def os_window_id(self) -> int: ...

    class ProbeBoss(Protocol):
        @property
        def window_id_map(self) -> Mapping[int, WatchedWindow]: ...
        @property
        def active_window(self) -> WatchedWindow | None: ...

    class KeyInjection(Protocol):
        """The part of kitty.fast_data_types that presses a key as kitty's key callback does."""

        GLFW_MOD_CONTROL: int
        GLFW_PRESS: int
        GLFW_RELEASE: int

        def inject_key(self, key: int, *, mods: int, action: int, os_window_id: int) -> None: ...


class ProgramStatusRecord(TypedDict):
    """One program status record as kitty lists it (`ls`) and tells a watcher: kitty's `Record.as_dict`."""

    id: str
    """'' for the root record, else the report's sub-record id."""
    state: str
    kind: str | None
    progress: int | None
    app: str
    title: str
    msg: str


def program_status_record(
    state: str,
    *,
    sub_id: str = "",
    kind: str | None = None,
    progress: int | None = None,
    app: str = "",
    title: str = "",
    msg: str = "",
) -> ProgramStatusRecord:
    """A program status record as kitty 0.51.1 lists it and tells the watcher (`Record.as_dict`)."""
    return {"id": sub_id, "state": state, "kind": kind, "progress": progress, "app": app, "title": title, "msg": msg}


class RecordedCall(TypedDict):
    event: str
    """`program_status`, `cmd_startstop`, `close`, `focus`, `load` (kitty ran this file as a watcher; window 0), or
    `key` (the kitten's mark, written just before it presses)."""
    window: int
    data: dict[str, object]
    """The watcher's data as kitty passed it; for `program_status`, `{"program_status": [records]}`."""
    at: float
    """When kitty made the call: `time.monotonic()` in kitty's process, comparable only with other calls' `at`."""


def _calls_path(config_dir: Path) -> Path:
    return config_dir / _CALLS_FILE


def recorded_calls(config_dir: Path) -> list[RecordedCall]:
    """Every call recorded in the kitty whose config dir is `config_dir`, oldest first; [] before the first."""
    path = _calls_path(config_dir)
    if not path.exists():
        return []
    text = path.read_text()
    complete = text[: text.rfind("\n") + 1]  # a line still being written is left for the next read
    return [cast("RecordedCall", json.loads(line)) for line in complete.splitlines()]


def program_status_records(call: RecordedCall) -> list[ProgramStatusRecord]:
    """The records a `program_status` call carried: the window's whole list, as kitty passed it."""
    return cast("list[ProgramStatusRecord]", call["data"]["program_status"])


def on_load(_boss: object, _data: Mapping[str, object]) -> None:
    """kitty calls this right after each run of this file as a watcher; 0 is no window's id, kitty's start at 1."""
    _record("load", 0, {})


def on_program_status_change(_boss: object, window: WatchedWindow, data: Mapping[str, object]) -> None:
    _record("program_status", window.id, data)


def on_cmd_startstop(_boss: object, window: WatchedWindow, data: Mapping[str, object]) -> None:
    _record("cmd_startstop", window.id, data)


def on_close(_boss: object, window: WatchedWindow, data: Mapping[str, object]) -> None:
    _record("close", window.id, data)


def on_focus_change(_boss: object, window: WatchedWindow, data: Mapping[str, object]) -> None:
    _record("focus", window.id, data)


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def handle_result(args: list[str], answer: None, target_window_id: int, boss: ProbeBoss) -> None:
    """`press WINDOW`: press ctrl+u in WINDOW, which must be kitty's active window, as a key event."""
    if args[1:2] != ["press"]:
        raise ValueError(f"unknown program status probe command: {args[1:]}")
    window = boss.window_id_map[int(args[2])]
    if window is not boss.active_window:
        raise RuntimeError(f"window {window.id} is not kitty's active window, where a key press goes")
    keys = cast("KeyInjection", importlib.import_module("kitty.fast_data_types"))
    inject_key, mods = keys.inject_key, keys.GLFW_MOD_CONTROL  # fail before the mark if kitty dropped them
    _record("key", window.id, {})
    for action in (keys.GLFW_PRESS, keys.GLFW_RELEASE):
        inject_key(ord(_KEY), mods=mods, action=action, os_window_id=window.os_window_id)


handle_result.__dict__["no_ui"] = True


def _record(event: str, window_id: int, data: Mapping[str, object]) -> None:
    call: RecordedCall = {"event": event, "window": window_id, "data": dict(data), "at": time.monotonic()}
    line = json.dumps(call) + "\n"
    with _calls_path(Path(os.environ["KITTY_CONFIG_DIRECTORY"])).open("a") as calls:
        calls.write(line)


def _ask_support(out: Path) -> None:
    """Write the support query to the terminal and kitty's reply (up to its ST, or what came in time) to `out`."""
    tty.setraw(sys.stdin.fileno())
    os.write(sys.stdout.fileno(), _SUPPORT_QUERY)
    reply = b""
    deadline = time.monotonic() + _REPLY_TIMEOUT_S
    while not reply.endswith(_ST) and (left := deadline - time.monotonic()) > 0:
        if select.select([sys.stdin.fileno()], [], [], left)[0]:
            reply += os.read(sys.stdin.fileno(), 512)
    partial = out.with_name(f"{out.name}.new")
    partial.write_bytes(reply)
    partial.replace(out)


if __name__ == "__main__":
    _ask_support(Path(sys.argv[1]))
