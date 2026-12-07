"""What the Picker tests share besides the float host's fakes (float_fakes): the time, and kitty's windows, tabs
and Boss as the Window and Tab pickers read them."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final

from float_fakes import ActionRunningBoss, FakeBordersModule, FakeTab, FakeWindow
from kitty_float.host import KittyWindow

NOW: Final = 1_000_000_000.0
"""The time the tests' clocks stand at, in seconds since the epoch."""
HOME: Final = "/home/user"
"""The home directory the Window picker shows as `~`."""
DOCK_EDGE: Final = "left"
"""What a fake WindowList says of a dock: kitty returns its dock group."""


@dataclass
class FakeChild:
    """kitty's Child: the program a window runs."""

    current_cwd: str | None = HOME


@dataclass
class FakeKittyWindow:
    """kitty's Window as the Window picker lists it."""

    id: int
    created_in_session_name: str = ""
    last_focused_at: float = 0.0
    """0 for a window never focused, as kitty starts it."""
    title: str = ""
    child: FakeChild = field(default_factory=FakeChild)


@dataclass
class FakeWindowList:
    """A tab's windows, docks included, as kitty's WindowList iterates them."""

    windows: list[FakeKittyWindow]
    docks: frozenset[int] = frozenset()

    def __iter__(self) -> Iterator[FakeKittyWindow]:
        return iter(self.windows)

    def dock_for_window_id(self, window_id: int) -> str | None:
        return DOCK_EDGE if window_id in self.docks else None


@dataclass
class FakeKittyTab:
    windows: FakeWindowList
    title: str = ""
    name: str = ""
    active_window: FakeKittyWindow | None = None
    id: int = 0


@dataclass
class FakeTabManager:
    """One OS window's tabs."""

    tabs: list[FakeKittyTab]
    active_tab: FakeKittyTab | None = None

    def __iter__(self) -> Iterator[FakeKittyTab]:
        return iter(self.tabs)


def kitty_tab(
    *windows: FakeKittyWindow,
    title: str = "",
    name: str = "",
    active: int | None = None,
    docks: tuple[FakeKittyWindow, ...] = (),
    tab_id: int = 0,
) -> FakeKittyTab:
    """Tab `tab_id` of `windows`, the one with id `active` its active window, hosting the dock windows `docks` (listed
    after them, as kitty does)."""
    window_list = FakeWindowList([*windows, *docks], frozenset(dock.id for dock in docks))
    active_window = next((window for window in windows if window.id == active), None)
    return FakeKittyTab(window_list, title, name, active_window, tab_id)


def float_windows(*window_ids: int) -> dict[int, FakeWindow]:
    """kitty's window_id_map holding windows `window_ids`, as the float host's fakes."""
    tab = FakeTab(FakeBordersModule())
    return {window_id: FakeWindow(window_id, tab) for window_id in window_ids}


@dataclass
class WindowsBoss(ActionRunningBoss):
    """kitty's Boss as the Window picker uses it: its OS windows' tab managers, and focusing a window, which `log`
    records as ("focus", window id, whether its OS window is raised)."""

    tab_managers: list[FakeTabManager] = field(default_factory=list[FakeTabManager])
    log: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])

    @property
    def all_tab_managers(self) -> Iterator[FakeTabManager]:
        return iter(self.tab_managers)

    def set_active_window(self, window: KittyWindow, switch_os_window_if_needed: bool = False) -> None:
        self.log.append(("focus", window.id, switch_os_window_if_needed))


@dataclass
class RemoteWindowsBoss(WindowsBoss):
    """A WindowsBoss that also runs remote-control commands in its process, which `log` records as ("remote", *args)."""

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        self.log.append(("remote", *args))
        return None


@dataclass
class TabsBoss(WindowsBoss):
    """A WindowsBoss that also finds a tab by id, as the Tab picker does: None once no OS window holds it."""

    def tab_for_id(self, tab_id: int) -> FakeKittyTab | None:
        return next((tab for manager in self.tab_managers for tab in manager if tab.id == tab_id), None)


@dataclass
class RemoteTabsBoss(TabsBoss, RemoteWindowsBoss):
    """A TabsBoss that also runs remote-control commands in its process, which `log` records as ("remote", *args)."""
