"""Drawer CLI and composition root: `drawer.py [toggle] [--group NAME]`.

Both triggers call it so they behave the same: the which-key leader
(ctrl+space>d, a background launch with --cwd=current) and the COSMIC custom
shortcut Super+grave. Neither shows stderr, so every failure reported here is
also appended to the group's log.

Exit status: 0 when the Drawer was shown or hidden (or another toggle was
mid-flight), 1 when it failed, 2 on a usage error, 127 when kitten or tmux
cannot be found.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_drawer.domain import GLOBAL_GROUP, DrawerGroup
from kitty_drawer.flock_lock import FlockToggleLock
from kitty_drawer.kitty_window import KittyDrawerWindow, log_path
from kitty_drawer.ports import DrawerStartError
from kitty_drawer.tmux_backend import SERVER, TmuxBackend
from kitty_drawer.toggle import DrawerToggle, Outcome

_PROG: Final = "drawer.py"


class ExecutableNotFoundError(Exception):
    def __init__(self, name: str) -> None:
        super().__init__(f"{name} not found on PATH or in ~/.local/bin")
        self.name = name


def _find_executable(name: str) -> str:
    """`name` on PATH, else in ~/.local/bin (COSMIC's Spawn PATH lacks it)."""
    found = shutil.which(name) or shutil.which(name, path=Path.home() / ".local" / "bin")
    if found is None:
        raise ExecutableNotFoundError(name)
    return found


def _cache_home() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")


def _runtime_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())


def _drawer_group(value: str) -> DrawerGroup:
    try:
        return DrawerGroup(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def parse_group(argv: Sequence[str] | None = None) -> DrawerGroup:
    parser = argparse.ArgumentParser(prog=_PROG, description="Toggle the Drawer (quick-access terminal).")
    parser.add_argument("command", nargs="?", choices=("toggle",), default="toggle")
    parser.add_argument(
        "--group",
        type=_drawer_group,
        default=GLOBAL_GROUP,
        help=f"Drawer group (default: {GLOBAL_GROUP.name})",
    )
    group: DrawerGroup = parser.parse_args(argv).group
    return group


@dataclass(frozen=True, slots=True)
class Drawer:
    """The toggle wired to its adapters."""

    toggle: DrawerToggle
    backend: TmuxBackend
    window: KittyDrawerWindow
    lock: FlockToggleLock


def compose(*, tmux_server: str = SERVER) -> Drawer:
    """Wire the Drawer; raises ExecutableNotFoundError when kitten or tmux is missing."""
    uid = os.getuid()
    backend = TmuxBackend(_find_executable("tmux"), tmux_server)
    window = KittyDrawerWindow(_find_executable("kitten"), uid, _cache_home())
    lock = FlockToggleLock(_runtime_dir(), uid)
    return Drawer(DrawerToggle(backend, window, lock), backend, window, lock)


def _report(group: DrawerGroup, message: str) -> None:
    print(f"{_PROG}: {message}", file=sys.stderr)
    log = log_path(_cache_home(), group)
    with suppress(OSError):  # an unwritable log leaves the stderr copy only
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a") as log_file:
            log_file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {_PROG}: {message}\n")


def main(argv: Sequence[str] | None = None) -> int:
    group = parse_group(argv)
    try:
        outcome = compose().toggle.toggle(group, os.getcwd())
    except ExecutableNotFoundError as error:
        _report(group, str(error))
        return 127
    except (DrawerStartError, OSError) as error:
        _report(group, str(error))
        return 1
    if outcome in (Outcome.SHOWN, Outcome.HIDDEN, Outcome.BUSY):
        return 0
    _report(group, f"Drawer group {group.name}: {outcome.value}")
    return 1
