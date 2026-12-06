"""kitty global watcher (kitty.conf `watcher`): nudges this kitty's Sidebar whenever its Workspace list may be stale.

kitty has no tab or session events: switching Workspace, opening or closing a
tab and renaming one all surface as `on_tab_bar_dirty` and `on_focus_change`.
Without a Sidebar a nudge costs one refused datagram.

kitty runs this file with runpy in its own process, so it adds its own
directory to sys.path, once (the Sidebar autostart watcher may have already),
to import kitty_workspaces.
"""

from __future__ import annotations

import os
import sys
import traceback

sys.path.extend({os.path.dirname(os.path.abspath(__file__))}.difference(sys.path))

from kitty_workspaces.nudge import send_nudge

# This module runs inside the kitty process whose Sidebar it nudges.
_UID = os.getuid()
_KITTY_PID = os.getpid()


def on_tab_bar_dirty(_boss: object, _window: object, _data: object) -> None:
    _nudge()


def on_focus_change(_boss: object, _window: object, _data: object) -> None:
    _nudge()


def _nudge() -> None:
    # kitty does not catch on_tab_bar_dirty's exceptions: they would break whatever kitty code marked the tab bar dirty.
    try:
        send_nudge(_UID, _KITTY_PID)
    except Exception:
        traceback.print_exc()
