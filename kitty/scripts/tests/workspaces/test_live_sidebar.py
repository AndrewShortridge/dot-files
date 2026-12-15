"""Live Sidebar tests: the real Sidebar app (scripts/sidebar.py) in the dock of a private kitty.

Live refresh, the keyboard, moving between OS windows and auto-start, observed
from outside as a user sees them: the Sidebar's screen text (`get-text`),
kitty's window tree and kitty's log. Each test runs its own private kitty
(live_support: it shows an OS window for a moment and may take keyboard
focus). Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import re
import time
import unittest
from collections.abc import Callable
from typing import Final

import drawer_live
from kitty_remote.live_testing import QUIET_S, KittyInstance, poll, settled, type_text, wait_until
from kitty_remote.tree import dock_window_ids
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.kitten_command import NEXT, SIDEBAR_FOCUS, SIDEBAR_TOGGLE
from kitty_workspaces.sidebar_view import render
from live_support import (
    ALPHA,
    BETA,
    GAMMA,
    LiveWorkspaceTestCase,
    WorkspaceKitty,
    active_tab,
    private_kitty,
    skip_unless_live_workspaces,
)

REFRESH_BOUND_S: Final = 0.5
"""How soon a change must show in the Sidebar, the action included.

Rows are pushed once per burst of tab-bar changes, 30 ms after its last change or 100 ms after its first
(sidebar_push): measured 35-63 ms, median 48 ms (2026-12-06, 27 steps). The nudged Sidebar that read kitty
itself after the same quiet time took 48-87 ms. test_live_sidebar_push holds pushes to 0.15 s.
"""
_NEVER_S: Final = 3.0
_TEXT_POLL_S: Final = 0.005
_SGR: Final = re.compile(r"\x1b\[([\d;]*)m")
_REVERSE_VIDEO: Final = "7"


def rows(active: str | None, *workspaces: tuple[str, int]) -> tuple[WorkspaceRow, ...]:
    """The Workspace rows the Sidebar should show: (name, tab count) in Workspace order, `active` marked."""
    return tuple(
        WorkspaceRow(name, index, name == active, tab_count)
        for index, (name, tab_count) in enumerate(workspaces, start=1)
    )


def screen(kitty: KittyInstance, window_id: int) -> list[str]:
    """The window's screen lines, trailing empty lines left out."""
    lines = kitty.screen_text(window_id).split("\n")
    while lines and not lines[-1]:
        lines.pop()
    return lines


def selected_lines(kitty: KittyInstance, window_id: int) -> list[str]:
    """The window's screen lines in reverse video, as the Sidebar draws its keyboard selection; styling left out."""
    return [
        _SGR.sub("", line)
        for line in kitty.screen_text(window_id, ansi=True).split("\n")
        if any(_REVERSE_VIDEO in params.split(";") for params in _SGR.findall(line))
    ]


class LiveSidebarTestCase(LiveWorkspaceTestCase):
    sidebar: int

    def show_sidebar(self, expected: tuple[WorkspaceRow, ...] = ()) -> None:
        """Toggle the Sidebar on and check its first frame shows `expected`."""
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.sidebar = self.sidebar_docked_in(self.os_window()["id"])
        self.assertShows(self.rendered(expected))

    def rendered(self, expected: tuple[WorkspaceRow, ...]) -> list[str]:
        """The Sidebar's screen showing `expected`, at the dock's current size."""
        columns, lines = self.kitty.size(self.sidebar)
        return [line.text for line in render(expected, columns, lines, None).lines]

    def assertShows(self, expected: list[str], since: float | None = None) -> float:
        """Seconds from `since` (default: now) until the Sidebar's screen is `expected`; fails if it never is."""
        started = time.monotonic() if since is None else since
        shown_after = poll(
            lambda: time.monotonic() - started if screen(self.kitty, self.sidebar) == expected else None,
            _NEVER_S,
            _TEXT_POLL_S,
        )
        if shown_after is None:
            self.fail(f"the Sidebar shows {screen(self.kitty, self.sidebar)}, not {expected}")
        return shown_after

    def assertRefreshed(self, step: Callable[[], None], expected: tuple[WorkspaceRow, ...]) -> None:
        """`step` shows `expected` in the Sidebar within REFRESH_BOUND_S, counted from before `step` runs."""
        wanted = self.rendered(expected)
        started = time.monotonic()
        step()
        latency = self.assertShows(wanted, since=started)
        self.assertLessEqual(latency, REFRESH_BOUND_S, f"the Sidebar took {latency * 1000:.0f} ms")

    def sidebar_focusable(self) -> bool:
        return next(group["dock"]["focusable"] for group in self.active_tab()["groups"] if "dock" in group)

    def assertSidebarFocused(self) -> None:
        self.assertEqual(self.kitty.active_window(), self.sidebar)
        self.assertTrue(self.sidebar_focusable())

    def assertFocusReturnedTo(self, window_id: int | None) -> None:
        returned = wait_until(lambda: self.kitty.active_window() == window_id)
        self.assertTrue(returned, f"focus is on window {self.kitty.active_window()}, not {window_id}")
        self.assertFalse(self.sidebar_focusable())


class SidebarLiveRefreshTest(LiveSidebarTestCase):
    def test_workspace_and_tab_changes_show_in_the_sidebar_within_the_bound(self) -> None:
        self.show_sidebar()

        steps: dict[str, tuple[Callable[[], None], tuple[WorkspaceRow, ...]]] = {
            "open alpha": (lambda: self.open(ALPHA), rows(ALPHA, (ALPHA, 2))),
            "open beta": (lambda: self.open(BETA), rows(BETA, (ALPHA, 2), (BETA, 2))),
            "open gamma": (lambda: self.open(GAMMA), rows(GAMMA, (ALPHA, 2), (BETA, 2), (GAMMA, 1))),
            "switch to alpha": (lambda: self.open(ALPHA), rows(ALPHA, (ALPHA, 2), (BETA, 2), (GAMMA, 1))),
            "goto_session -1": (
                lambda: self.kitty.action("goto_session", "-1"),
                rows(GAMMA, (ALPHA, 2), (BETA, 2), (GAMMA, 1)),
            ),
            "kitten next": (lambda: self.kitty.kitten(NEXT), rows(ALPHA, (ALPHA, 2), (BETA, 2), (GAMMA, 1))),
            "open a tab": (
                lambda: self.kitty.action("new_tab_with_cwd"),
                rows(ALPHA, (ALPHA, 3), (BETA, 2), (GAMMA, 1)),
            ),
            "close a tab": (lambda: self.kitty.action("close_tab"), rows(ALPHA, (ALPHA, 2), (BETA, 2), (GAMMA, 1))),
            # kitty focuses the tab of no Workspace (SessionFacts 12): no row is active.
            "close alpha": (lambda: self.kitty.action("close_session", "."), rows(None, (BETA, 2), (GAMMA, 1))),
        }
        for name, (step, expected) in steps.items():
            with self.subTest(step=name):
                self.assertRefreshed(step, expected)

    def test_with_the_sidebar_toggled_off_events_log_no_errors_and_toggling_on_restores_refresh(self) -> None:
        self.show_sidebar()
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.assertSidebarGone()
        log = self.kitty.quiet_log()

        self.open(ALPHA, BETA, ALPHA)
        self.kitty.action("goto_session", "-1")
        self.kitty.action("new_tab_with_cwd")
        self.kitty.action("close_tab")

        self.assertEqual(self.kitty.quiet_log(), log)
        self.show_sidebar(rows(BETA, (ALPHA, 2), (BETA, 2)))
        self.assertRefreshed(lambda: self.open(GAMMA), rows(GAMMA, (ALPHA, 2), (BETA, 2), (GAMMA, 1)))


class SidebarKeyboardTest(LiveSidebarTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.open(ALPHA, BETA, ALPHA)
        self.show_sidebar(rows(ALPHA, (ALPHA, 2), (BETA, 2)))

    def focus_sidebar(self) -> None:
        self.kitty.kitten(SIDEBAR_FOCUS)
        self.assertSidebarFocused()

    def window_of(self, workspace: str) -> int:
        """The window of `workspace` in the active tab."""
        return next(window["id"] for window in self.active_tab()["windows"] if window["session_name"] == workspace)

    def test_j_and_enter_switch_to_the_selected_workspace_and_hand_focus_back(self) -> None:
        self.focus_sidebar()

        self.kitty.press("j")
        self.kitty.press("enter")

        self.assertTrue(wait_until(lambda: self.active_sessions() == {BETA}), "no switch to beta")
        self.assertFocusReturnedTo(self.window_of(BETA))
        self.assertShows(self.rendered(rows(BETA, (ALPHA, 2), (BETA, 2))))

    def test_escape_hands_focus_back_to_the_window_focused_before(self) -> None:
        previous = self.kitty.active_window()
        self.focus_sidebar()

        self.kitty.press("escape")

        self.assertFocusReturnedTo(previous)
        self.assertEqual(self.active_sessions(), {ALPHA})

    def test_focus_leaving_the_sidebar_without_its_keys_leaves_it_unfocusable(self) -> None:
        shell = self.kitty.active_window()
        assert shell is not None, "no window has focus"
        steps: dict[str, Callable[[], None]] = {
            "focus another window": lambda: self.kitty.focus_window(shell),
            "next_tab": lambda: self.kitty.action("next_tab"),
            "switch to beta": lambda: self.open(BETA),
        }
        for name, step in steps.items():
            with self.subTest(step=name):
                self.focus_sidebar()

                step()

                self.assertTrue(wait_until(lambda: not self.sidebar_focusable()), "the Sidebar stayed focusable")
                self.assertNotEqual(self.kitty.active_window(), self.sidebar)

    def test_sidebar_focus_on_a_hidden_sidebar_starts_the_selection_on_the_active_workspace(self) -> None:
        self.open(GAMMA, BETA)
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.assertSidebarGone()

        self.kitty.kitten(SIDEBAR_FOCUS)

        self.sidebar = self.sidebar_docked_in(self.os_window()["id"])
        self.assertSidebarFocused()
        shown = self.rendered(rows(BETA, (ALPHA, 2), (BETA, 2), (GAMMA, 1)))
        self.assertShows(shown)
        highlighted = wait_until(lambda: selected_lines(self.kitty, self.sidebar) == [shown[2]])
        self.assertTrue(highlighted, f"selected lines: {selected_lines(self.kitty, self.sidebar)}, not beta's")
        self.kitty.press("j")
        self.kitty.press("enter")
        self.assertTrue(wait_until(lambda: self.active_sessions() == {GAMMA}), "j did not move on from beta")
        self.assertFocusReturnedTo(self.window_of(GAMMA))

    def test_text_typed_while_the_sidebar_is_unfocused_goes_to_the_shell(self) -> None:
        shell = self.kitty.active_window()
        assert shell is not None, "no window has focus"
        sidebar_screen = screen(self.kitty, self.sidebar)

        type_text(self.kitty.address, "echo ws-live-typed")

        typed = wait_until(lambda: "echo ws-live-typed" in self.kitty.screen_text(shell))
        self.assertTrue(typed, "the shell never got the text")
        self.assertEqual(screen(self.kitty, self.sidebar), sidebar_screen)
        self.assertEqual(self.kitty.active_window(), shell)


class SidebarMoveTest(LiveSidebarTestCase):
    """One Sidebar per kitty: asked for in another OS window, it moves there."""

    second: int

    def setUp(self) -> None:
        super().setUp()
        self.show_sidebar()
        self.second = self.open_os_window()

    def test_sidebar_toggle_moves_the_sidebar_and_it_refreshes_there(self) -> None:
        self.kitty.kitten(SIDEBAR_TOGGLE)

        self.sidebar = self.sidebar_docked_in(self.second)
        self.assertShows(self.rendered(()))
        self.assertRefreshed(lambda: self.open(ALPHA), rows(ALPHA, (ALPHA, 2)))

    def test_sidebar_focus_moves_the_sidebar_and_focuses_it_until_escape(self) -> None:
        shell = self.kitty.active_window()

        self.kitty.kitten(SIDEBAR_FOCUS)

        self.sidebar = self.sidebar_docked_in(self.second)
        self.assertSidebarFocused()
        self.assertShows(self.rendered(()))
        self.kitty.press("escape")
        self.assertFocusReturnedTo(shell)


@skip_unless_live_workspaces
class SidebarAutostartTest(unittest.TestCase):
    def test_kitty_starts_with_one_sidebar_and_a_drawer_with_the_same_config_has_none(self) -> None:
        kitty = self.enterContext(private_kitty(autostart_sidebar=True))

        started_with_one = wait_until(lambda: bool(kitty.workspaces.sidebar_window_ids()))
        self.assertTrue(started_with_one, "kitty started without a Sidebar")
        sidebars = settled(kitty.workspaces.sidebar_window_ids, QUIET_S)
        (first_os_window,) = kitty.ls()
        self.assertEqual(len(sidebars), 1)
        self.assertEqual(dock_window_ids(active_tab(first_os_window)), set(sidebars))

        # The Drawer answering remote control proves it loaded the private kitty.conf (allow_remote_control).
        with drawer_live.private_drawer(kitty, WorkspaceKitty, f"ws-live-drawer-{os.getpid()}") as drawer:
            self.assertEqual(settled(drawer.workspaces.sidebar_window_ids, QUIET_S), ())
            log = drawer.quiet_log()
            drawer.action("new_tab")
            drawer.action("close_tab")
            self.assertEqual(drawer.quiet_log(), log)


if __name__ == "__main__":
    unittest.main()
