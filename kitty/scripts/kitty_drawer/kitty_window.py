"""kitty Drawer window: the DrawerWindow adapter.

A Drawer is a `kitten quick-access-terminal` panel, a kitty process of its own
per Drawer group (`--instance-group`). It is open while that kitty listens on
the group's remote-control address, and it is closed through that address.

The address is an abstract-namespace socket passed with `--listen-on`, which
overrides kitty.conf's `listen_on unix:/tmp/kitty`, so the Drawer's kitty never
creates a /tmp/kitty-* socket and session tools never list it. The abstract
namespace is host-wide, hence the uid in the address.

The kitten's own errors (including ones raised before --detach forks) are
appended to the group's log, since neither trigger shows stderr. Appearance
lives in quick-access-terminal.conf.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from kitty_remote.client import NOBODY_LISTENING, KittyRemoteControl

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.naming import NAMESPACE, user_group_name
from kitty_drawer.ports import DrawerStartError

# What a close meets when the Drawer exited on its own after the open check.
_GONE = (*NOBODY_LISTENING, BrokenPipeError, ConnectionResetError)


def drawer_address(uid: int, group: DrawerGroup) -> str:
    """Remote-control address of the group's Drawer kitty."""
    return f"unix:@{user_group_name(uid, group)}"


def log_path(cache_home: Path, group: DrawerGroup) -> Path:
    """The group's log: the kitten's output and every failure drawer.py reports."""
    return cache_home / NAMESPACE / f"{group.name}.log"


@dataclass(frozen=True, slots=True)
class KittyDrawerWindow:
    kitten: str
    uid: int
    cache_home: Path
    rc: KittyRemoteControl = KittyRemoteControl()

    def is_open(self, group: DrawerGroup) -> bool:
        return self.rc.is_listening(drawer_address(self.uid, group))

    def open(self, group: DrawerGroup, argv: Sequence[str]) -> None:
        """Start the Drawer detached; raises DrawerStartError if the kitten fails (details in the log)."""
        log = log_path(self.cache_home, group)
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as log_file:
            kitten = subprocess.run(
                [
                    self.kitten,
                    "quick-access-terminal",
                    "--detach",
                    "--detached-log",
                    str(log),
                    "--instance-group",
                    group.name,
                    "--listen-on",
                    drawer_address(self.uid, group),
                    *argv,
                ],
                stderr=log_file,
                check=False,
            )
        if kitten.returncode != 0:
            raise DrawerStartError(log)

    def close(self, group: DrawerGroup) -> None:
        with suppress(*_GONE):
            self.rc.close_window(drawer_address(self.uid, group), "all", no_response=True)
