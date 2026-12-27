"""The live counts the Which-key popup's numbered rows follow (leader_chord.live_counts), read off fakes of kitty's
objects (kitty_workspaces.snapshot_fakes): what each count takes and leaves out, and the copy of the Workspaces' rule
for a tab's Workspace held to the Workspaces' own rules, so a change to either fails here."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from typing import Final

from kitty_float.host import KittyInternalsMissing
from kitty_remote.tree import parse_tree
from kitty_workspaces import kitty_objects
from kitty_workspaces.domain import workspace_rows
from kitty_workspaces.kitty_snapshot import os_window_snapshot
from kitty_workspaces.snapshot_fakes import (
    FakeGroup,
    FakeKittyBoss,
    FakeKittyTab,
    FakeKittyWindow,
    FakeTabManager,
    dock_sidebar,
    kitty_tab,
)
from leader_chord.level import NumberedCounts
from leader_chord.live_counts import kitty_counts, tab_workspace
from leader_chord_fakes import TabBarTabManager

TARGET: Final = 1
"""The Target window the counts are read for: the window of the first tab of each first OS window built here."""


@dataclass
class WindowedKittyBoss(FakeKittyBoss):
    """kitty's Boss with its windows by id as well."""

    window_id_map: dict[int, object] = field(default_factory=dict[int, object])


def kitty_of(*os_windows: FakeTabManager) -> WindowedKittyBoss:
    """kitty holding `os_windows`, their OS window ids counted from 1, acting on the first: each window of their tabs
    is in the Boss's windows by id and knows its OS window's id."""
    boss = WindowedKittyBoss(dict(enumerate(os_windows, start=1)), active_tab_manager=os_windows[0])
    for os_window_id, tab_manager in boss.os_window_map.items():
        for tab in tab_manager.tabs:
            for group in tab.windows.groups:
                for window in group.windows:
                    window.os_window_id = os_window_id
                    boss.window_id_map[window.id] = window
    return boss


def os_window(*tabs: FakeKittyTab, hidden: frozenset[int] = frozenset()) -> WindowedKittyBoss:
    """kitty with one OS window holding `tabs`, acting on its first."""
    return kitty_of(TabBarTabManager(list(tabs), tabs[0], hidden=hidden))


def tab_of_groups(tab_id: int, *sessions: str, active: int) -> FakeKittyTab:
    """A tab whose groups each hold one window created in the session (Workspace) of `sessions`, '' for none; its
    active group the one at index `active`."""
    tab = kitty_tab(tab_id, "", *range(tab_id * 10, tab_id * 10 + len(sessions)), active=active)
    for group, session in zip(tab.windows.groups, sessions, strict=True):
        group.windows[0].created_in_session_name = session
    return tab


def with_drawer(tab: FakeKittyTab, window_id: int, session: str) -> FakeKittyTab:
    """`tab`, a Drawer docked to it whose window was created in `session`."""
    tab.windows.tab_docks.append(FakeGroup(window_id, [FakeKittyWindow(window_id, session)]))
    return tab


def every_rule() -> WindowedKittyBoss:
    """An OS window holding every case the rule for a tab's Workspace decides: a tab of no Workspace, one of a
    Workspace, a tab whose active group has no session but another group has, one whose active group's session wins
    over an earlier group's, a tab of no Workspace with a Drawer created in one, and a second tab of a Workspace; the
    Sidebar and a dock of another session docked to the OS window."""
    kitty = os_window(
        kitty_tab(1, "", 1),
        kitty_tab(2, "alpha", 2),
        tab_of_groups(3, "", "beta", active=0),
        tab_of_groups(4, "gamma", "alpha", active=1),
        with_drawer(kitty_tab(5, "", 5), 50, "delta"),
        kitty_tab(6, "beta", 6),
    )
    tab_manager = kitty.os_window_map[1]
    dock_sidebar(tab_manager, 90)
    tab_manager.os_window_docks.append(FakeGroup(91, [FakeKittyWindow(91, "epsilon")]))
    return kitty


class KittyCountsTest(unittest.TestCase):
    def test_the_tabs_are_the_ones_the_tab_bar_shows_not_every_tab_of_the_os_window(self) -> None:
        tabs = (kitty_tab(1, "", 1), kitty_tab(2, "", 2), kitty_tab(3, "", 3), kitty_tab(4, "alpha", 4))

        counts = kitty_counts(os_window(*tabs, hidden=frozenset({4})), TARGET)

        self.assertEqual(counts, NumberedCounts(3, 1), "three tabs show; the hidden tab's Workspace is still open")

    def test_the_workspaces_are_the_distinct_workspaces_of_the_tabs_docks_deciding_none(self) -> None:
        self.assertEqual(
            kitty_counts(every_rule(), TARGET).workspaces, 2, "alpha and beta; not gamma, delta or epsilon"
        )

    def test_the_target_windows_os_window_counts_whichever_os_window_kitty_acts_on(self) -> None:
        acting = TabBarTabManager([kitty_tab(1, "", 1), kitty_tab(2, "", 2)], None)
        kitty = kitty_of(acting, TabBarTabManager([kitty_tab(3, "beta", 3)], None))  # kitty acts on the first

        self.assertEqual(kitty_counts(kitty, 3), NumberedCounts(1, 1), "the second OS window's tab, of beta")

    def test_with_the_target_window_or_its_os_window_gone_both_counts_are_unknown(self) -> None:
        os_window_gone = os_window(kitty_tab(1, "", 1))
        del os_window_gone.os_window_map[1]
        gone = {"the Target window": (os_window(kitty_tab(1, "", 1)), 99), "its OS window": (os_window_gone, TARGET)}
        for label, (kitty, target) in gone.items():
            with self.subTest(gone=label):
                self.assertEqual(kitty_counts(kitty, target), NumberedCounts(None, None))

    def test_a_kitty_lacking_what_the_counts_read_is_named(self) -> None:
        cases: dict[str, object] = {
            "Boss.os_window_map": object(),
            "Window.os_window_id": WindowedKittyBoss({}, window_id_map={TARGET: object()}),
            "TabManager.tabs_to_be_shown_in_tab_bar": kitty_of(FakeTabManager([kitty_tab(1, "", 1)], None)),
        }
        for name, boss in cases.items():
            with self.subTest(name=name), self.assertRaises(KittyInternalsMissing) as raised:
                _ = kitty_counts(boss, TARGET)

            self.assertIn(f"`{name}`", str(raised.exception))


class WorkspaceRuleParityTest(unittest.TestCase):
    """The copy in leader_chord.live_counts against the Workspaces' own rules: over kitty's objects (kitty_objects,
    the Sidebar's) and over `ls` (kitty_snapshot and domain, by which `g N` numbers the Workspaces)."""

    def test_each_tab_has_the_workspace_the_sidebars_rule_reads_off_kittys_objects(self) -> None:
        tabs = every_rule().os_window_map[1].tabs

        mine = [tab_workspace(tab) for tab in tabs]
        theirs = [kitty_objects.focused_workspace(tab.windows.groups[0].windows[0]) for tab in tabs]

        self.assertEqual(mine, theirs)
        self.assertEqual(mine, [None, "alpha", "beta", "alpha", None, "beta"], "every case decides as documented")

    def test_each_tab_has_the_workspace_and_the_os_window_the_workspace_count_g_n_numbers_by_over_ls(self) -> None:
        kitty = every_rule()
        snapshot = os_window_snapshot(parse_tree(json.dumps(kitty.ls_tree())), window_id=1)
        assert snapshot is not None

        self.assertEqual(
            [tab_workspace(tab) for tab in kitty.os_window_map[1].tabs], [tab.workspace for tab in snapshot.tabs]
        )
        self.assertEqual(kitty_counts(kitty, TARGET).workspaces, len(workspace_rows(snapshot)))

    def test_on_a_tab_of_a_workspace_the_tabs_counted_are_the_workspaces_and_those_of_no_workspace(self) -> None:
        # kitty's `tab_bar_filter session:~ or session:^$` on a tab of alpha, switched to last: alpha's tabs and the
        # tabs of no Workspace show: tabs 1, 2 and 4.
        kitty = os_window(
            kitty_tab(1, "alpha", 1),
            kitty_tab(2, "", 2),
            kitty_tab(3, "beta", 3),
            kitty_tab(4, "alpha", 4),
            hidden=frozenset({3}),
        )
        snapshot = os_window_snapshot(parse_tree(json.dumps(kitty.ls_tree())), window_id=1)
        assert snapshot is not None

        self.assertEqual(kitty_counts(kitty, TARGET), NumberedCounts(3, len(workspace_rows(snapshot))))


if __name__ == "__main__":
    unittest.main()
