"""`{custom}` for tab_title_template / active_tab_title_template in kitty.conf.

kitty's template only exposes `title`, which is the tab's manual name if one
was set (set_tab_title, `new_tab <name>` in a session file) and otherwise the
active window's title (whatever the foreground program sets). The tab bar
wants the cwd basename in the second case, so resolve the manual name here
and fall back to the directory.

kitty's own `active_wd` is the cwd of the local foreground process. Under ssh
that is the ssh client, whose cwd never moves, so there the directory the
remote shell last reported (OSC 7, sent by the shell integration that
`kitten ssh` installs) is used instead.
"""

from typing import Any

from kitty.fast_data_types import get_boss
from kitty.utils import path_from_osc7_url


def draw_title(data: dict[str, Any]) -> str:
    accessor = data["tab"]
    tab = get_boss().tab_for_id(accessor.tab_id)
    if tab is None:
        return _basename(accessor.active_wd)
    return tab.name or _basename(_remote_wd(tab.active_window) or accessor.active_wd)


def _remote_wd(window: Any) -> str:
    """Reported cwd of a window running ssh, else ''.

    The report outlives the ssh session (a local shell only re-reports once
    its cwd changes), so it is trusted only while ssh is in the foreground.
    """
    if window is None:
        return ""
    reported = window.screen.last_reported_cwd
    if not reported or not window.child_is_remote:
        return ""
    return path_from_osc7_url(reported)


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]
