"""The prefix every adapter puts on what it creates (socket, lock, log directory, tmux server).

One prefix keeps all of the Drawer's traces recognisable and apart from the
user's own sockets, files and tmux server.
"""

from __future__ import annotations

from typing import Final

from kitty_drawer.domain import DrawerGroup

NAMESPACE: Final = "kitty-drawer"


def user_group_name(uid: int, group: DrawerGroup) -> str:
    """The name of something of `group` that is shared host-wide (an abstract socket, a lock in /tmp): uid included."""
    return f"{NAMESPACE}-{uid}-{group.name}"
