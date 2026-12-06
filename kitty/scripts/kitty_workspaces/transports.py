"""Transports: how the Workspaces adapter reaches kitty, from outside its process (socket) or inside it (Boss).

Both speak kitty's remote-control commands, so the tree read and the action
strings sent are the same either way.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from kitty_remote.client import KittyRemoteControl, action_string
from kitty_remote.tree import OSWindow, parse_tree


class Transport(Protocol):
    """One kitty process in its own terms: the `ls` tree, mappable actions and window closing."""

    def ls(self) -> list[OSWindow]: ...

    def action(self, name: str, *args: str) -> None:
        """Run a mappable action as a key binding would, on kitty's active window; see client.action_string."""
        ...

    def close_window(self, window_id: int) -> None:
        """Close the window, without confirmation (no mappable action closes a window by id)."""
        ...


@dataclass(frozen=True, slots=True)
class SocketTransport:
    """Remote control over kitty's socket, for processes outside kitty."""

    address: str
    """kitty's remote-control address, e.g. $KITTY_LISTEN_ON."""
    client: KittyRemoteControl

    def ls(self) -> list[OSWindow]:
        return self.client.ls(self.address)

    def action(self, name: str, *args: str) -> None:
        self.client.action(self.address, name, *args)

    def close_window(self, window_id: int) -> None:
        self.client.close_window(self.address, f"id:{window_id}")


class RemoteControlBoss(Protocol):
    """The part of kitty's Boss BossTransport uses."""

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        """Run `kitten @ <args>` in-process; returns the command's response data."""
        ...


@dataclass(frozen=True, slots=True)
class BossTransport:
    """kitty's own remote-control commands run in its process, for kittens and watchers."""

    boss: RemoteControlBoss

    def ls(self) -> list[OSWindow]:
        return parse_tree(cast("str", self.boss.call_remote_control(None, ("ls",))))

    def action(self, name: str, *args: str) -> None:
        # One argument, so `kitten @ action`'s own option parser never sees the action's `--` options.
        self.boss.call_remote_control(None, ("action", action_string(name, *args)))

    def close_window(self, window_id: int) -> None:
        self.boss.call_remote_control(None, ("close-window", f"--match=id:{window_id}"))
