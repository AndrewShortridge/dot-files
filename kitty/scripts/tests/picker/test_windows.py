"""The Window picker's Picker source over fake kitty windows: its rows, their order, running one, the vanished window."""

from __future__ import annotations

import unittest

from float_fakes import ActionRunningBoss
from kitty_float.host import KittyInternalsMissing
from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces.fakes import FakeWorkspaces
from kitty_workspaces.kitty_snapshot import os_window_snapshot
from picker_fakes import (
    HOME,
    FakeChild,
    FakeKittyWindow,
    FakeTabManager,
    RemoteWindowsBoss,
    WindowsBoss,
    float_windows,
    kitty_tab,
)
from pickers.protocol import Field
from pickers.source import Opening, RunFailed
from pickers.windows import WindowPicker, os_window_workspaces, source

TARGET = 1
"""The Target window: alpha's editor, focused just now."""
SIDEBAR = 9


def kitty() -> list[FakeTabManager]:
    """Two OS windows. The first shows alpha: its editor tab holds the Target window and a build window, beside the
    Sidebar dock; its notes tab is in beta. The second shows beta's logs tab, and has a scratch tab in no Workspace."""
    target = FakeKittyWindow(TARGET, "alpha", 50.0, "nvim", FakeChild(f"{HOME}/proj"))
    build = FakeKittyWindow(2, "alpha", 40.0, "cargo", FakeChild(f"{HOME}/proj/crates"))
    sidebar = FakeKittyWindow(SIDEBAR, "", 99.0, "sidebar")
    editor = kitty_tab(target, build, title="nvim", name="editor", active=TARGET, docks=(sidebar,))
    notes = kitty_tab(FakeKittyWindow(3, "beta", 60.0, "", FakeChild(HOME)), title="notes", active=3)
    logs = kitty_tab(FakeKittyWindow(4, "beta", 30.0, "tail", FakeChild("/var/log")), title="logs", active=4)
    scratch = kitty_tab(
        FakeKittyWindow(5, "", 0.0, "zsh", FakeChild(None)),
        FakeKittyWindow(6, "", 0.0, "htop", FakeChild("/tmp")),
        title="scratch",
        active=5,
    )
    return [FakeTabManager([editor, notes], editor), FakeTabManager([logs, scratch], logs)]


def picker(target: int = TARGET) -> tuple[WindowPicker, WindowsBoss, FakeWorkspaces]:
    """The Window picker over `kitty()` opened over window `target`; the boss and the Workspaces port share a log."""
    boss = WindowsBoss(float_windows(1, 2, 3, 4, 5, 6), tab_managers=kitty())
    workspaces = FakeWorkspaces({}, calls=boss.log)
    return WindowPicker(boss, workspaces, boss.all_tab_managers, target, HOME), boss, workspaces


def window_ids(window_picker: WindowPicker) -> list[str]:
    return [row.footer[0].text for row in window_picker.rows()]


class RowsTest(unittest.TestCase):
    def test_windows_from_both_workspaces_and_os_windows_each_with_its_workspace(self) -> None:
        rows = picker()[0].rows()
        self.assertEqual(
            [(row.title, row.cells) for row in rows],
            [
                ("notes › (window) · ~", (Field("beta", search=True),)),
                ("editor › cargo · ~/proj/crates", (Field("alpha", search=True),)),
                ("logs › tail · /var/log", (Field("beta", search=True),)),
                ("scratch › zsh · ?", ()),
                ("scratch › htop · /tmp", ()),
                ("editor › nvim · ~/proj", (Field("alpha", search=True),)),
            ],
        )

    def test_the_footer_names_the_window_and_its_full_directory(self) -> None:
        rows = picker()[0].rows()
        self.assertEqual(rows[1].footer, (Field("window 2"), Field(f"{HOME}/proj/crates")))
        self.assertEqual(rows[3].footer, (Field("window 5"), Field("?")))

    def test_docks_such_as_the_sidebar_are_left_out(self) -> None:
        self.assertNotIn(f"window {SIDEBAR}", window_ids(picker()[0]))

    def test_a_home_lookalike_prefix_is_not_shortened(self) -> None:
        lookalike = kitty_tab(FakeKittyWindow(7, child=FakeChild(f"{HOME}2/x")), title="t", active=7)
        window_picker = WindowPicker(WindowsBoss({}), FakeWorkspaces({}), [FakeTabManager([lookalike])], 1, HOME)
        self.assertEqual(window_picker.rows()[0].title, f"t › (window) · {HOME}2/x")


class OrderTest(unittest.TestCase):
    def test_most_recently_focused_first_never_focused_in_kittys_order_the_target_window_last(self) -> None:
        self.assertEqual(
            window_ids(picker()[0]), ["window 3", "window 2", "window 4", "window 5", "window 6", "window 1"]
        )

    def test_the_frecency_is_the_place_from_the_bottom_so_equal_matches_keep_the_order(self) -> None:
        self.assertEqual([row.frecency for row in picker()[0].rows()], [6, 5, 4, 3, 2, 1])

    def test_opened_over_another_window_that_one_goes_last(self) -> None:
        self.assertEqual(window_ids(picker(target=3)[0])[0], "window 1")
        self.assertEqual(window_ids(picker(target=3)[0])[-1], "window 3")

    def test_no_run_is_recorded(self) -> None:
        window_picker = picker()[0]
        self.assertEqual([window_picker.usage_key(row) for row in range(6)], [None] * 6)


class RunTest(unittest.TestCase):
    def run_window(self, window_id: int, target: int = TARGET) -> list[tuple[object, ...]]:
        """Run the row of window `window_id`; what was asked of kitty, in order."""
        window_picker, boss, _ = picker(target)
        row = window_ids(window_picker).index(f"window {window_id}")
        window_picker.run(boss, boss.window_id_map[target], row)
        return boss.log

    def test_a_window_of_the_shown_workspace_is_focused_alone(self) -> None:
        self.assertEqual(self.run_window(2), [("focus", 2, True)])

    def test_a_window_of_another_workspace_is_focused_then_its_workspace_switched_to(self) -> None:
        self.assertEqual(self.run_window(3), [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])

    def test_a_window_whose_os_window_shows_another_workspace_than_the_target_windows_switches(self) -> None:
        self.assertEqual(self.run_window(4), [("focus", 4, True), ("switch_to", "beta"), ("focus", 4, True)])

    def test_a_window_of_no_workspace_is_focused_alone(self) -> None:
        self.assertEqual(self.run_window(6), [("focus", 6, True)])

    def test_a_window_closed_since_the_open_is_gone_and_nothing_is_focused_or_switched(self) -> None:
        window_picker, boss, _ = picker()
        del boss.window_id_map[3]
        with self.assertRaisesRegex(RunFailed, r"^window 3 is gone$"):
            window_picker.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])

    def test_a_window_kitty_is_destroying_is_gone_too(self) -> None:
        window_picker, boss, _ = picker()
        boss.window_id_map[3].destroyed = True
        with self.assertRaisesRegex(RunFailed, r"^window 3 is gone$"):
            window_picker.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])


TabCase = tuple[tuple[tuple[int, str], ...], int | None, tuple[tuple[int, str], ...]]
"""A tab: its windows (id, session), its active window's id, its docks (id, session)."""


def tab_case(*windows: tuple[int, str], active: int | None = None, docks: tuple[tuple[int, str], ...] = ()) -> TabCase:
    """A tab of `windows` (id, session), the one with id `active` its active window, hosting `docks`."""
    return windows, active, docks


def ls_os_window(tabs: tuple[TabCase, ...], active_tab: int) -> OSWindow:
    """The OS window of `tabs`, the one at `active_tab` active, as kitty's `ls` reports it."""
    return os_window(
        1,
        *(
            tab(
                number,
                *(window(i, session, active=i == active) for i, session in windows),
                active=number == active_tab,
                docks=tuple(window(i, session) for i, session in docks),
            )
            for number, (windows, active, docks) in enumerate(tabs)
        ),
        focused=True,
    )


def tab_manager(tabs: tuple[TabCase, ...], active_tab: int) -> FakeTabManager:
    """The OS window of `tabs`, the one at `active_tab` active, as kitty's objects hold it."""
    kitty_tabs = [
        kitty_tab(
            *(FakeKittyWindow(i, session) for i, session in windows),
            active=active,
            docks=tuple(FakeKittyWindow(i, session) for i, session in docks),
        )
        for windows, active, docks in tabs
    ]
    return FakeTabManager(kitty_tabs, kitty_tabs[active_tab])


class OSWindowWorkspacesTest(unittest.TestCase):
    """The Sidebar's rule (kitty_snapshot over `ls`) and os_window_workspaces over kitty's objects agree."""

    def test_agrees_with_the_sidebars_rule(self) -> None:
        cases: dict[str, tuple[tuple[TabCase, ...], int]] = {
            "the active window's session": ((tab_case((1, "a"), (2, "b"), active=2),), 0),
            "an active window of no session takes the first session": (
                (tab_case((1, ""), (2, "b"), (3, "c"), active=1),),
                0,
            ),
            "no active window": ((tab_case((1, "a")),), 0),
            "no session at all": ((tab_case((1, ""), (2, ""), active=1),), 0),
            "a dock's session never counts": ((tab_case((1, ""), active=1, docks=((9, "d"),)),), 0),
            "a dock before nothing else": ((tab_case(docks=((9, "d"),)),), 0),
            "the active tab is not the first": (
                (tab_case((1, "a"), active=1), tab_case((2, "b"), active=2), tab_case((3, "c"), active=3)),
                1,
            ),
            "the active tab is in no Workspace": ((tab_case((1, "a"), active=1), tab_case((2, ""), active=2)), 1),
            "a tab in no Workspace before the active one": (
                (tab_case((1, ""), active=1), tab_case((2, "b"), active=2, docks=((9, "d"),))),
                1,
            ),
        }
        for description, (tabs, active_tab) in cases.items():
            with self.subTest(description):
                snapshot = os_window_snapshot([ls_os_window(tabs, active_tab)], window_id=None)
                assert snapshot is not None
                expected = (tuple(listed_tab.workspace for listed_tab in snapshot.tabs), snapshot.active_workspace)
                self.assertEqual(os_window_workspaces(tab_manager(tabs, active_tab)), expected)


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_list_its_tabs_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.all_tab_managers`"):
            source(Opening(ActionRunningBoss({}), TARGET, {}))

    def test_a_boss_that_cannot_run_remote_control_commands_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.call_remote_control`"):
            source(Opening(WindowsBoss({}), TARGET, {}))

    def test_the_workspace_switch_is_the_workspaces_ports_goto_session(self) -> None:
        boss = RemoteWindowsBoss(float_windows(1, 2, 3, 4, 5, 6), tab_managers=kitty())
        window_picker = source(Opening(boss, TARGET, {}))
        window_picker.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(
            boss.log,
            [
                ("focus", 3, True),
                ("remote", "action", "goto_session workspaces/beta.kitty-session"),
                ("focus", 3, True),
            ],
        )


if __name__ == "__main__":
    unittest.main()
