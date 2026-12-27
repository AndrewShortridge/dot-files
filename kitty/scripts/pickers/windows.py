"""The Window picker's Picker source: every window of this kitty, across all Workspaces, in last-focused order.

It reads kitty's windows in kitty's process: every tab of every OS window,
docks (the Sidebar among them) left out. A row is `tab › window title · cwd`,
with the window's Workspace on the right: its tab's, decided as the Sidebar
decides it (tab_workspace). The most recently focused window comes first,
except the Target window, which comes last: the top row is the window you were
in before it, so Enter goes back there. No usage is stored, since window ids
do not survive a restart; a row's frecency is its place in this order, so
equally good matches keep it.

Running a row focuses the window, then, when its Workspace is not the one
shown, switches to it through the Workspaces port's switch (read-only reuse),
which kitty's session history (`goto_session -1`) follows. Focusing first
matters: kitty's switch focuses the Workspace's most recently focused window,
which is then the picked one, where switching first would leave another
window of that Workspace focused just before it. A window closed while the
Picker was open fails the run with `window <id> is gone`, before anything is
focused or switched.

The Tab picker (pickers.tabs) reads kitty's tabs through the same mirrors,
orders and shows them the same way (focus_order, workspace_cells), and goes
to a tab's window the same way (live_window, go_to). The Agent picker
(pickers.agents) reads kitty's windows through them too, draws its rows as
this one does (window_title, window_footer, workspace_cells), and goes to an
Agent through the go-to port, whose one implementation (WindowGoTo) goes to
its window this way. So does a click on a waiting notification
(notification_go_to): from the window kitty counts active at the click, and
raising the Agent's OS window with the desktop's activation token, as
kitty's own notification `focus` action does.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol, TypeVar, runtime_checkable

from kitty_float.host import KittyWindow
from kitty_workspaces.agent_state import AgentEntry, AgentGoTo
from kitty_workspaces.ports import Workspaces

from pickers.protocol import Field, Row
from pickers.row_text import home_relative
from pickers.source import Opening, PickerBoss, RunFailed, missing_internals
from pickers.workspaces import REMOTE_CONTROL, RemoteControlled, workspaces_port

TITLE: Final = "Window picker"
PLACEHOLDER: Final = "Go to a window…"
UNTITLED: Final = "(window)"
"""A window's title in its row while it has none."""
NO_CWD: Final = "?"
"""A window's cwd in its row when kitty cannot read it."""


class KittyChild(Protocol):
    """Mirrors kitty.child.Child: the program a window runs."""

    @property
    def current_cwd(self) -> str | None:
        """The program's working directory; None when it cannot be read."""
        ...


class ListedWindow(Protocol):
    """Mirrors the part of kitty.window.Window the listing reads."""

    @property
    def id(self) -> int: ...
    @property
    def title(self) -> str: ...
    @property
    def created_in_session_name(self) -> str:
        """The session (Workspace) the window was created in; '' for none. `ls` reports it as `session_name`."""
        ...

    @property
    def last_focused_at(self) -> float:
        """When the window last got focus, on kitty's monotonic clock."""
        ...

    @property
    def child(self) -> KittyChild: ...


class WindowList(Protocol):
    """Mirrors kitty.window_list.WindowList: a tab's windows, docks included."""

    def __iter__(self) -> Iterator[ListedWindow]: ...
    def dock_for_window_id(self, window_id: int) -> object | None:
        """The dock group holding window `window_id`; None when it is not a dock."""
        ...

    def iter_tab_windows(self) -> Iterator[ListedWindow]:
        """The tab's windows, docks included but the OS window's, which belong to no one tab."""
        ...


class ListedTab(Protocol):
    """Mirrors the part of kitty.tabs.Tab the listing reads."""

    @property
    def id(self) -> int: ...

    @property
    def name(self) -> str:
        """The title the user gave the tab; '' for none."""
        ...

    @property
    def title(self) -> str: ...
    @property
    def windows(self) -> WindowList: ...
    @property
    def active_window(self) -> ListedWindow | None: ...


class TabManager(Protocol):
    """Mirrors kitty.tabs.TabManager: one OS window's tabs."""

    def __iter__(self) -> Iterator[ListedTab]: ...
    @property
    def active_tab(self) -> ListedTab | None: ...
    @property
    def os_window_id(self) -> int: ...
    @property
    def wm_class(self) -> str:
        """The OS window's class (Wayland app id); `kitty` unless it was opened with another."""
        ...


@runtime_checkable
class Listing(Protocol):
    """kitty's Boss lists its OS windows' tab managers."""

    @property
    def all_tab_managers(self) -> Iterable[TabManager]: ...


@runtime_checkable
class Focusing(Protocol):
    """kitty's Boss finds a window by id and focuses it, raising its tab and, if asked, its OS window."""

    @property
    def window_id_map(self) -> Mapping[int, KittyWindow]: ...
    def set_active_window(
        self, window: KittyWindow, switch_os_window_if_needed: bool = False, *, activation_token: str = ""
    ) -> object:
        """Focus `window`; `activation_token`, the desktop's for a notification clicked, lets kitty raise its OS window
        on Wayland ('' for none: kitty asks the compositor for one of its own)."""
        ...


@runtime_checkable
class Going(Listing, Focusing, Protocol):
    """kitty's Boss lists its OS windows' tab managers, and finds and focuses a window."""


LISTING: Final = (Listing, "Boss.all_tab_managers")
FOCUSING: Final = (Focusing, "Boss.window_id_map/set_active_window")


@dataclass(frozen=True, slots=True)
class Listed:
    """One window as the Window picker lists it."""

    window_id: int
    tab_title: str
    title: str
    cwd: str | None
    workspace: str | None
    """The Workspace of the window's tab; None when it is in none."""
    shown_workspace: str | None
    """The active Workspace of the window's OS window: its active tab's."""
    last_focused_at: float


def is_dock(windows: WindowList, window_id: int) -> bool:
    """Whether window `window_id` of `windows` is a dock (the Sidebar among them)."""
    return windows.dock_for_window_id(window_id) is not None


def own_windows(tab: ListedTab) -> Iterator[ListedWindow]:
    """The tab's windows in kitty's order, its docks (the Sidebar among them) left out."""
    windows = tab.windows
    return (window for window in windows if not is_dock(windows, window.id))


def tab_title(tab: ListedTab) -> str:
    """The tab's title as kitty shows it: the one the user gave it, else its active window's."""
    return tab.name or tab.title


def tab_workspace(tab: ListedTab) -> str | None:
    """The tab's Workspace: its active window's session, else the first session among its windows; docks excluded.

    The Sidebar's rule (kitty_workspaces.kitty_snapshot), read off kitty's objects instead of `ls`.
    """
    active = tab.active_window
    candidates = sorted(own_windows(tab), key=lambda window: window is not active)
    return next((window.created_in_session_name for window in candidates if window.created_in_session_name), None)


class _Focused(Protocol):
    @property
    def last_focused_at(self) -> float: ...


_F = TypeVar("_F", bound=_Focused)


def focus_order(listed: Iterable[_F], is_target: Callable[[_F], bool]) -> tuple[_F, ...]:
    """`listed` most recently focused first (ties in their order), the Target's last."""
    return tuple(sorted(listed, key=lambda item: (is_target(item), -item.last_focused_at)))


def listing(tab_managers: Iterable[TabManager], target_window_id: int) -> tuple[Listed, ...]:
    """Every window but the docks of every OS window, most recently focused first (ties in kitty's order), the
    Target window last."""
    return focus_order(
        (listed for manager in tab_managers for listed in _os_window_listing(manager)),
        lambda listed: listed.window_id == target_window_id,
    )


def os_window_workspaces(manager: TabManager) -> tuple[tuple[str | None, ...], str | None]:
    """Each of the OS window's tabs' Workspace (tab_workspace's rule), in order, and the Workspace it shows: its
    active tab's."""
    active_tab = manager.active_tab
    workspaces: list[str | None] = []
    shown: str | None = None
    for tab in manager:
        workspace = tab_workspace(tab)
        workspaces.append(workspace)
        if tab is active_tab:
            shown = workspace
    return tuple(workspaces), shown


def _os_window_listing(manager: TabManager) -> Iterator[Listed]:
    workspaces, shown = os_window_workspaces(manager)
    for tab, workspace in zip(manager, workspaces, strict=True):
        title = tab_title(tab)
        for window in own_windows(tab):
            yield Listed(
                window.id,
                title,
                window.title,
                window.child.current_cwd,
                workspace,
                shown,
                window.last_focused_at,
            )


class Placed(Protocol):
    """Where a listed row's window is: its Workspace, and the Workspace its OS window shows."""

    @property
    def workspace(self) -> str | None: ...
    @property
    def shown_workspace(self) -> str | None: ...


def workspace_cells(workspace: str | None) -> tuple[Field, ...]:
    """A row's right-hand cells: its Workspace, searched too; none when it is in none."""
    return () if workspace is None else (Field(workspace, search=True),)


def window_title(tab: str, title: str, cwd: str | None, home: str) -> str:
    """A window's row title, `tab › window title · cwd`: `home` shown as `~`, UNTITLED and NO_CWD for none."""
    shown_cwd = NO_CWD if cwd is None else home_relative(cwd, home)
    return f"{tab} › {title or UNTITLED} · {shown_cwd}"


def window_footer(window_id: int, cwd: str | None) -> tuple[Field, ...]:
    """A window's row footer: its id and its full directory (NO_CWD for none)."""
    return (Field(f"window {window_id}"), Field(cwd or NO_CWD))


def window_gone(window_id: int) -> RunFailed:
    """The run's failure when window `window_id` closed while the Picker was open: `window <id> is gone`."""
    return RunFailed(f"window {window_id} is gone")


def live_window(kitty: Focusing, window_id: int) -> KittyWindow | None:
    """Window `window_id`; None once it has closed or while kitty is destroying it."""
    window = kitty.window_id_map.get(window_id)
    return None if window is None or window.destroyed else window


def go_to(
    kitty: Focusing,
    workspaces: Workspaces,
    window: KittyWindow,
    placed: Placed,
    here: str | None,
    *,
    activation_token: str = "",
) -> None:
    """Focus `window`, placed as `placed`, raising its tab and OS window, then, unless its Workspace is none or the
    one shown both at the Target window's Workspace `here` and in its OS window, switch to that Workspace and focus
    `window` again; focusing first makes it that Workspace's most recently focused window, which the switch
    focuses. Each focus carries `activation_token`, the desktop's for a notification clicked ('' for none)."""
    kitty.set_active_window(window, switch_os_window_if_needed=True, activation_token=activation_token)
    switch_to = placed.workspace
    if switch_to is None or switch_to == here == placed.shown_workspace:
        return
    workspaces.switch_to(switch_to)
    # Again, for a window whose own session is not its tab's Workspace: the switch focused another window.
    kitty.set_active_window(window, switch_os_window_if_needed=True, activation_token=activation_token)


@dataclass(frozen=True, slots=True)
class _Placement:
    workspace: str | None
    shown_workspace: str | None


class WindowGoTo:
    """The go-to port (kitty_workspaces.agent_state.AgentGoTo) as the Window picker goes to a window (go_to), from
    the Target window `target_window_id`: finding and focusing the window goes through `kitty`, switching Workspace
    through `workspaces`. Each focus carries `activation_token`, the desktop's for a notification clicked ('' for
    none).

    Where the window is shown and the Target window's Workspace are read off kitty when going, once the Picker has
    closed, so making the port adds nothing to an open.
    """

    def __init__(self, kitty: Going, workspaces: Workspaces, target_window_id: int, activation_token: str = "") -> None:
        self._kitty = kitty
        self._workspaces = workspaces
        self._target_window_id = target_window_id
        self._activation_token = activation_token

    def go_to(self, agent: AgentEntry) -> bool:
        """Focus `agent`'s window, raising its tab and OS window, then switch to its Workspace unless that is none or
        the one shown both at the Target window and in its OS window (go_to); False, with nothing focused or
        switched, when the window has closed or kitty is destroying it."""
        window = live_window(self._kitty, agent.window_id)
        if window is None:
            return False
        shown, here = self._shown_and_here(agent.window_id)
        placed = _Placement(agent.workspace, shown)
        go_to(self._kitty, self._workspaces, window, placed, here, activation_token=self._activation_token)
        return True

    def _shown_and_here(self, window_id: int) -> tuple[str | None, str | None]:
        """The Workspace shown by the OS window holding window `window_id`, docks included, and the Target window's
        Workspace, as the Window picker lists them; None for one not found."""
        shown: str | None = None
        here: str | None = None
        for manager in self._kitty.all_tab_managers:
            for tab in manager:
                if any(window.id == window_id for window in tab.windows):
                    shown = os_window_workspaces(manager)[1]
                if any(window.id == self._target_window_id for window in own_windows(tab)):
                    here = tab_workspace(tab)
        return shown, here


@runtime_checkable
class NamingActive(Protocol):
    """kitty's Boss names the window it counts active."""

    @property
    def active_window(self) -> KittyWindow | None:
        """The active window of the focused OS window, else of the last focused one; None for none."""
        ...


@runtime_checkable
class Activating(Going, RemoteControlled, NamingActive, Protocol):
    """kitty's Boss as a click on a waiting notification goes to its Agent: it lists, finds and focuses windows, runs
    remote-control commands, and names the window it counts active."""


ACTIVE_WINDOW: Final = (NamingActive, "Boss.active_window")
NOTIFICATION_GO_TO: Final = "the waiting notification's go-to (scripts/pickers/windows.py)"
"""How a KittyInternalsMissing raised by notification_go_to names what needs the internal."""


def notification_go_to(boss: object) -> Callable[[str], AgentGoTo]:
    """The go-to port for a click on a waiting notification, given the desktop's activation token: a WindowGoTo from
    the window kitty counts active at the click (Boss.active_window), raising the Agent's OS window with that token.

    The active window stands where a Picker has its Target window: where the user was in kitty, so the Workspace is
    switched to unless it is the one shown both there and in the Agent's OS window, and `goto_session -1` comes back.
    Nothing of kitty is read until a click.

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window, run
    remote-control commands or name its active window.
    """
    if not isinstance(boss, Activating):
        raise missing_internals(boss, (LISTING, FOCUSING, REMOTE_CONTROL, ACTIVE_WINDOW), NOTIFICATION_GO_TO)
    workspaces = workspaces_port(boss)

    def going(activation_token: str) -> AgentGoTo:
        active = boss.active_window
        return WindowGoTo(boss, workspaces, 0 if active is None else active.id, activation_token)

    return going


class WindowPicker:
    """The Window picker's rows and how they run: the windows of `tab_managers` in last-focused order, the Target
    window last; finding and focusing a window goes through `kitty`, switching Workspace through `workspaces`."""

    def __init__(
        self,
        kitty: Focusing,
        workspaces: Workspaces,
        tab_managers: Iterable[TabManager],
        target_window_id: int,
        home: str,
    ) -> None:
        self._kitty = kitty
        self._workspaces = workspaces
        self._listed = listing(tab_managers, target_window_id)
        self._home = home
        self._here = next((listed.workspace for listed in self._listed if listed.window_id == target_window_id), None)
        """The Target window's Workspace."""

    def rows(self) -> tuple[Row, ...]:
        count = len(self._listed)
        return tuple(
            Row(
                window_title(listed.tab_title, listed.title, listed.cwd, self._home),
                cells=workspace_cells(listed.workspace),
                footer=window_footer(listed.window_id, listed.cwd),
                frecency=count - place,
            )
            for place, listed in enumerate(self._listed)
        )

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Focus the row's window, switching to its Workspace when that is not the one shown; raises RunFailed when
        the window has closed."""
        listed = self._listed[row]
        window = live_window(self._kitty, listed.window_id)
        if window is None:
            raise window_gone(listed.window_id)
        go_to(self._kitty, self._workspaces, window, listed, self._here)

    def usage_key(self, row: int) -> None:
        """No run is recorded: window ids do not survive a restart."""


def source(opening: Opening) -> WindowPicker:
    """The Window picker over the running kitty's windows, for the opening's Target window.

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window or run
    remote-control commands.
    """
    boss = opening.boss
    if not isinstance(boss, Listing):
        raise missing_internals(boss, (LISTING,))
    if not isinstance(boss, Focusing):
        raise missing_internals(boss, (FOCUSING,))
    workspaces = workspaces_port(boss)
    return WindowPicker(boss, workspaces, boss.all_tab_managers, opening.target_window_id, str(Path.home()))
