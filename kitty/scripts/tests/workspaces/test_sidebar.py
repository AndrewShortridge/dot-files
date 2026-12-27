"""The Sidebar use case: rows of its own OS window, clicks, keys and focus turned into switches and focus releases."""

from __future__ import annotations

import unittest
from dataclasses import dataclass, replace

from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import OSWindowSnapshot, WorkspaceRow
from kitty_workspaces.fakes import FakeWorkspaces, snapshot
from kitty_workspaces.repo_status import RepoStatus
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_view import LineStyle, MarkStyle, SidebarView
from kitty_workspaces.terminal_input import DOWN, ENTER, ESCAPE, LEFT_BUTTON, UP, Focus, InputEvent, Key, Mouse
from kitty_workspaces_agents import AgentState

SIDEBAR_ID = 9
RELEASE = ("release_sidebar_focus",)
WIDTH, HEIGHT = 24, 10
SELECTED_STYLES = (LineStyle.SELECTED_ROW, LineStyle.ACTIVE_SELECTED_ROW)


class Unreachable(Exception):
    """kitty could not be asked: the transient error of these tests."""


def own_os_window(
    active: str | None = "alpha", workspaces: tuple[str, ...] = ("alpha", "beta", "gamma"), *, focused: bool = False
) -> OSWindowSnapshot:
    """The Sidebar's OS window, with one tab per Workspace."""
    return snapshot(*workspaces, active=active, sidebar=SIDEBAR_ID, sidebar_focused=focused)


@dataclass
class FlakyWorkspaces(FakeWorkspaces):
    """Raises Unreachable from every request while `unreachable` is set."""

    unreachable: bool = False

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        self._reach()
        return super().os_window(window_id)

    def switch_to(self, name: str) -> None:
        self._reach()
        super().switch_to(name)

    def release_sidebar_focus(self) -> None:
        self._reach()
        super().release_sidebar_focus()

    def _reach(self) -> None:
        if self.unreachable:
            raise Unreachable("kitty timed out")


def kitty(os_window: OSWindowSnapshot | None = None) -> FlakyWorkspaces:
    return FlakyWorkspaces({SIDEBAR_ID: os_window or own_os_window()})


def switch(name: str) -> tuple[str, ...]:
    return ("switch_to", name)


def every_recipe() -> frozenset[str]:
    """The recipes of these tests: every Workspace has one, so none is Ad-hoc (test_ad_hoc_marker covers those)."""
    return frozenset(("alpha", "beta", "gamma"))


def started(workspaces: FakeWorkspaces, *events: InputEvent) -> Sidebar:
    """A started Sidebar, on screen, after `events`."""
    sidebar = Sidebar(workspaces, SIDEBAR_ID, transient_errors=(Unreachable,), recipe_names=every_recipe)
    sidebar.start()
    sidebar.view(WIDTH, HEIGHT)
    for event in events:
        sidebar.handle(event)
    return sidebar


def view(sidebar: Sidebar) -> SidebarView:
    return sidebar.view(WIDTH, HEIGHT)


def names(sidebar: Sidebar) -> list[str]:
    return [row.name for row in view(sidebar).line_rows if row is not None]


def selected(sidebar: Sidebar) -> str | None:
    """The Workspace the keyboard selection shows on; None when none shows."""
    shown = view(sidebar)
    return next(
        (
            row.name
            for row, line in zip(shown.line_rows, shown.lines, strict=True)
            if row is not None and line.style in SELECTED_STYLES
        ),
        None,
    )


def errors(sidebar: Sidebar) -> list[str]:
    return [line.text.rstrip() for line in view(sidebar).lines if line.style is LineStyle.ERROR]


def left_click(y: int) -> Mouse:
    return Mouse(LEFT_BUTTON, x=4, y=y, pressed=True)


FOCUS_IN, FOCUS_OUT = Focus(focused=True), Focus(focused=False)


class ReadTest(unittest.TestCase):
    def test_shows_the_workspaces_of_its_own_os_window(self) -> None:
        sidebar = started(kitty(own_os_window(active="beta")))
        self.assertEqual(names(sidebar), ["alpha", "beta", "gamma"])
        self.assertEqual(
            [line.style for line in view(sidebar).lines[1:]], [LineStyle.ROW, LineStyle.ACTIVE_ROW, LineStyle.ROW]
        )

    def test_shows_nothing_once_its_os_window_is_gone(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces)
        workspaces.os_windows.clear()
        sidebar.refresh()
        self.assertEqual(names(sidebar), [])

    def test_keeps_the_selection_on_the_last_row_when_workspaces_close(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, Key(DOWN), Key(DOWN))
        workspaces.os_windows[SIDEBAR_ID] = own_os_window(workspaces=("alpha",))
        sidebar.refresh()
        self.assertEqual(selected(sidebar), "alpha")
        workspaces.os_windows[SIDEBAR_ID] = own_os_window(workspaces=())
        sidebar.refresh()
        self.assertIsNone(selected(sidebar))


class StartTest(unittest.TestCase):
    def test_a_sidebar_focused_before_it_started_selects_the_active_workspace(self) -> None:
        workspaces = kitty(own_os_window(active="beta", focused=True))
        sidebar = started(workspaces)
        self.assertEqual(selected(sidebar), "beta")
        sidebar.handle(Key(ESCAPE))
        self.assertEqual(workspaces.calls, [RELEASE])

    def test_an_unfocused_sidebar_shows_no_selection(self) -> None:
        self.assertIsNone(selected(started(kitty())))


class ClickTest(unittest.TestCase):
    def test_a_left_click_on_a_row_switches_to_its_workspace_and_keeps_focus_away(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, left_click(y=2))
        self.assertEqual(workspaces.calls, [switch("beta")])
        self.assertIsNone(selected(sidebar))

    def test_a_click_while_focused_hands_focus_back_then_switches(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, left_click(y=3), FOCUS_OUT)
        self.assertEqual(workspaces.calls, [RELEASE, switch("gamma")])
        self.assertIsNone(selected(sidebar))

    def test_a_click_on_the_active_workspace_does_not_switch(self) -> None:
        workspaces = kitty()
        started(workspaces, left_click(y=1))
        self.assertEqual(workspaces.calls, [])

    def test_clicks_map_to_the_rows_on_screen(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces)
        workspaces.os_windows[SIDEBAR_ID] = own_os_window(active="gamma", workspaces=("gamma", "alpha", "beta"))
        sidebar.refresh()  # not drawn yet: the screen still shows alpha, beta, gamma
        sidebar.handle(left_click(y=1))
        self.assertEqual(workspaces.calls, [switch("alpha")])

    def test_header_empty_lines_other_buttons_releases_wheel_and_motion_do_nothing(self) -> None:
        workspaces = kitty()
        started(
            workspaces,
            left_click(y=0),
            left_click(y=4),
            Mouse(2, x=4, y=2, pressed=True),
            Mouse(LEFT_BUTTON, x=4, y=2, pressed=False),
            Mouse(65, x=4, y=2, pressed=True),
            Mouse(LEFT_BUTTON | 32, x=4, y=2, pressed=True),
        )
        self.assertEqual(workspaces.calls, [])


class FocusTest(unittest.TestCase):
    def test_gaining_focus_selects_the_active_workspace(self) -> None:
        sidebar = started(kitty(own_os_window(active="beta")), FOCUS_IN)
        self.assertEqual(selected(sidebar), "beta")

    def test_without_an_active_workspace_the_first_is_selected(self) -> None:
        sidebar = started(kitty(own_os_window(active=None)), FOCUS_IN)
        self.assertEqual(selected(sidebar), "alpha")

    def test_focus_leaving_any_other_way_hands_it_back_and_hides_the_selection(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, Key("j"), FOCUS_OUT)
        self.assertEqual(workspaces.calls, [RELEASE])
        self.assertIsNone(selected(sidebar))

    def test_focus_is_handed_back_once(self) -> None:
        for name in ("q", ESCAPE, ENTER, "2"):
            with self.subTest(name):
                workspaces = kitty()
                started(workspaces, FOCUS_IN, Key(name), FOCUS_OUT, FOCUS_OUT)
                self.assertEqual(workspaces.calls.count(RELEASE), 1)

    def test_focus_leaving_a_sidebar_that_never_had_it_does_nothing(self) -> None:
        workspaces = kitty()
        started(workspaces, FOCUS_OUT)
        self.assertEqual(workspaces.calls, [])


class KeyTest(unittest.TestCase):
    def test_j_k_and_arrows_move_the_selection_and_stop_at_both_ends(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN)
        selections: list[str | None] = []
        for name in ("j", DOWN, "j", "k", UP, UP, "k"):
            sidebar.handle(Key(name))
            selections.append(selected(sidebar))
        self.assertEqual(selections, ["beta", "gamma", "gamma", "beta", "alpha", "alpha", "alpha"])
        self.assertEqual(workspaces.calls, [])

    def test_enter_hands_focus_back_then_switches_to_the_selected_workspace(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, Key("j"), Key(ENTER))
        self.assertEqual(workspaces.calls, [RELEASE, switch("beta")])
        self.assertIsNone(selected(sidebar))

    def test_enter_on_the_active_workspace_only_hands_focus_back(self) -> None:
        workspaces = kitty()
        started(workspaces, FOCUS_IN, Key(ENTER))
        self.assertEqual(workspaces.calls, [RELEASE])

    def test_a_number_hands_focus_back_then_switches_to_that_workspace(self) -> None:
        workspaces = kitty()
        started(workspaces, FOCUS_IN, Key("3"))
        self.assertEqual(workspaces.calls, [RELEASE, switch("gamma")])

    def test_a_number_without_a_workspace_does_nothing(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, Key("4"), Key("0"))
        self.assertEqual(workspaces.calls, [])
        self.assertEqual(selected(sidebar), "alpha")

    def test_q_and_escape_only_hand_focus_back(self) -> None:
        for name in ("q", ESCAPE):
            with self.subTest(name):
                workspaces = kitty()
                sidebar = started(workspaces, FOCUS_IN, Key(name))
                self.assertEqual(workspaces.calls, [RELEASE])
                self.assertIsNone(selected(sidebar))

    def test_other_keys_do_nothing(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN, Key("x"), Key(" "), Key("Q"))
        self.assertEqual(workspaces.calls, [])
        self.assertEqual(selected(sidebar), "alpha")


class UnreachableKittyTest(unittest.TestCase):
    def test_a_failed_read_keeps_the_rows_and_shows_the_error_until_a_read_succeeds(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces)
        workspaces.unreachable = True
        workspaces.os_windows[SIDEBAR_ID] = own_os_window(workspaces=("alpha",))
        sidebar.refresh()
        self.assertEqual(names(sidebar), ["alpha", "beta", "gamma"])
        self.assertEqual(errors(sidebar), ["kitty timed out"])
        workspaces.unreachable = False
        sidebar.refresh()
        self.assertEqual(names(sidebar), ["alpha"])
        self.assertEqual(errors(sidebar), [])

    def test_a_failed_switch_or_release_shows_the_error(self) -> None:
        for events in ((left_click(y=2),), (FOCUS_IN, Key(ESCAPE))):
            with self.subTest(events):
                workspaces = kitty()
                sidebar = started(workspaces)
                workspaces.unreachable = True
                for event in events:
                    sidebar.handle(event)
                self.assertEqual(errors(sidebar), ["kitty timed out"])

    def test_a_failed_release_still_hands_focus_back_once(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces, FOCUS_IN)
        workspaces.unreachable = True
        sidebar.handle(Key("q"))
        workspaces.unreachable = False
        sidebar.handle(FOCUS_OUT)
        self.assertEqual(workspaces.calls, [])
        self.assertIsNone(selected(sidebar))

    def test_other_errors_are_not_caught(self) -> None:
        workspaces = kitty()
        workspaces.unreachable = True
        sidebar = Sidebar(workspaces, SIDEBAR_ID, transient_errors=(KeyError,), recipe_names=every_recipe)
        with self.assertRaises(Unreachable):
            sidebar.start()


REPO_ROWS = tuple(
    WorkspaceRow(name, index, name == "alpha", 1, repo=RepoStatus(f"{name}-branch"))
    for index, name in enumerate(("alpha", "beta", "gamma"), start=1)
)
"""The rows of own_os_window as kitty pushes them, each Workspace in a repository: two lines each."""


class RepoStatusRowsTest(unittest.TestCase):
    def test_pushed_rows_take_two_lines_and_a_read_of_kitty_one(self) -> None:
        sidebar = started(kitty())
        sidebar.pushed(REPO_ROWS)
        self.assertEqual(names(sidebar), ["alpha", "alpha", "beta", "beta", "gamma", "gamma"])
        sidebar.refresh()
        self.assertEqual(names(sidebar), ["alpha", "beta", "gamma"])
        self.assertNotIn(LineStyle.REPO_STATUS, [line.style for line in view(sidebar).lines])

    def test_a_click_on_either_line_of_a_workspace_switches_to_it(self) -> None:
        for y, name in ((3, "beta"), (4, "beta"), (6, "gamma")):
            with self.subTest(y=y):
                workspaces = kitty()
                sidebar = started(workspaces)
                sidebar.pushed(REPO_ROWS)
                view(sidebar)
                sidebar.handle(left_click(y=y))
                self.assertEqual(workspaces.calls, [switch(name)])

    def test_keys_move_and_switch_by_workspace(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces)
        sidebar.pushed(REPO_ROWS)
        sidebar.handle(FOCUS_IN)
        moves = ((Key("j"), "beta"), (Key("j"), "gamma"), (Key("j"), "gamma"), (Key("k"), "beta"))
        for key, expected in moves:
            sidebar.handle(key)
            self.assertEqual(selected(sidebar), expected)
        sidebar.handle(Key("3"))
        self.assertEqual(workspaces.calls, [RELEASE, switch("gamma")])


MARKED_ROWS = (
    REPO_ROWS[0],
    replace(REPO_ROWS[1], agent=AgentMark(AgentState.BLOCKED, 2)),
    replace(REPO_ROWS[2], agent=AgentMark(AgentState.DONE, 1)),
)
"""REPO_ROWS with an agent mark on beta, two Agents blocked, and on gamma, one done."""


class MarkedRowsTest(unittest.TestCase):
    NARROW = 8
    """Too narrow for beta's name beside its mark, wide enough for one cell of gamma's."""

    def test_a_click_on_the_mark_of_a_row_in_a_narrow_sidebar_switches_to_its_workspace(self) -> None:
        for y, name in ((3, "beta"), (5, "gamma")):
            with self.subTest(name=name):
                workspaces = kitty()
                sidebar = started(workspaces)
                sidebar.pushed(MARKED_ROWS)
                line = sidebar.view(self.NARROW, HEIGHT).lines[y]
                (mark,) = [located for located in line.marks if located.style is not MarkStyle.AD_HOC]
                sidebar.handle(Mouse(LEFT_BUTTON, x=mark.start, y=y, pressed=True))
                self.assertEqual(workspaces.calls, [switch(name)])

    def test_a_click_on_the_repo_status_line_under_a_marked_row_switches_to_its_workspace(self) -> None:
        workspaces = kitty()
        sidebar = started(workspaces)
        sidebar.pushed(MARKED_ROWS)
        sidebar.view(self.NARROW, HEIGHT)
        sidebar.handle(left_click(y=4))
        self.assertEqual(workspaces.calls, [switch("beta")])


if __name__ == "__main__":
    unittest.main()
