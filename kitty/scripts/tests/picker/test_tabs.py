"""The Tab picker's Picker source over fake kitty tabs: its rows, their order, running one, the vanished tab."""

from __future__ import annotations

import unittest

from float_fakes import ActionRunningBoss
from kitty_float.host import KittyInternalsMissing
from kitty_workspaces.fakes import FakeWorkspaces
from picker_fakes import (
    FakeKittyWindow,
    FakeTabManager,
    RemoteTabsBoss,
    TabsBoss,
    WindowsBoss,
    float_windows,
    kitty_tab,
)
from pickers.protocol import Field
from pickers.source import Opening, RunFailed
from pickers.tabs import TabPicker, source

TARGET = 1
"""The Target window: alpha's editor, in tab EDITOR."""
EDITOR, NOTES, SPARE, LOGS, SCRATCH, FRESH = 10, 11, 12, 13, 14, 15
"""The tabs' ids."""
SIDEBAR = 9


def kitty() -> list[FakeTabManager]:
    """Two OS windows. The first shows alpha: its editor tab holds the Target window and a build window; its notes
    tab is in beta; its spare tab, in alpha, was never focused. The second shows beta's logs tab; its scratch tab, in
    no Workspace, hosts the Sidebar dock, focused last of all; its fresh tab, in beta, was never focused."""
    editor = kitty_tab(
        FakeKittyWindow(TARGET, "alpha", 50.0),
        FakeKittyWindow(2, "alpha", 40.0),
        title="nvim",
        name="editor",
        active=TARGET,
        tab_id=EDITOR,
    )
    notes = kitty_tab(FakeKittyWindow(3, "beta", 60.0), title="notes", active=3, tab_id=NOTES)
    spare = kitty_tab(FakeKittyWindow(8, "alpha"), title="spare", active=8, tab_id=SPARE)
    logs = kitty_tab(FakeKittyWindow(4, "beta", 30.0), title="logs", active=4, tab_id=LOGS)
    scratch = kitty_tab(
        FakeKittyWindow(5, "", 10.0),
        FakeKittyWindow(6, "", 35.0),
        title="scratch",
        active=5,
        docks=(FakeKittyWindow(SIDEBAR, "", 99.0),),
        tab_id=SCRATCH,
    )
    fresh = kitty_tab(FakeKittyWindow(7, "beta"), title="fresh", active=7, tab_id=FRESH)
    return [FakeTabManager([editor, notes, spare], editor), FakeTabManager([logs, scratch, fresh], logs)]


def picker(target: int = TARGET) -> tuple[TabPicker, TabsBoss]:
    """The Tab picker over `kitty()` opened over window `target`; the boss and the Workspaces port share a log."""
    boss = TabsBoss(float_windows(*range(1, 10)), tab_managers=kitty())
    workspaces = FakeWorkspaces({}, calls=boss.log)
    return TabPicker(boss, workspaces, boss.all_tab_managers, target), boss


def tab_ids(tab_picker: TabPicker) -> list[str]:
    return [row.footer[0].text for row in tab_picker.rows()]


class RowsTest(unittest.TestCase):
    def test_tabs_from_both_workspaces_and_os_windows_each_with_its_workspace_under_the_name_given(self) -> None:
        rows = picker()[0].rows()
        self.assertEqual(
            [(row.title, row.cells) for row in rows],
            [
                ("notes", (Field("beta", search=True),)),
                ("scratch", ()),
                ("logs", (Field("beta", search=True),)),
                ("spare", (Field("alpha", search=True),)),
                ("fresh", (Field("beta", search=True),)),
                ("editor", (Field("alpha", search=True),)),
            ],
        )

    def test_the_footer_names_the_tab_and_counts_its_windows_but_the_docks(self) -> None:
        rows = picker()[0].rows()
        self.assertEqual(rows[0].footer, (Field(f"tab {NOTES}"), Field("1 window")))
        self.assertEqual(rows[1].footer, (Field(f"tab {SCRATCH}"), Field("2 windows")))


class OrderTest(unittest.TestCase):
    def test_most_recently_focused_window_first_docks_left_out_ties_in_kittys_order_the_target_tab_last(self) -> None:
        self.assertEqual(
            tab_ids(picker()[0]),
            [f"tab {tab_id}" for tab_id in (NOTES, SCRATCH, LOGS, SPARE, FRESH, EDITOR)],
        )

    def test_the_frecency_is_the_place_from_the_bottom_so_equal_matches_keep_the_order(self) -> None:
        self.assertEqual([row.frecency for row in picker()[0].rows()], [6, 5, 4, 3, 2, 1])

    def test_opened_over_another_tabs_window_that_tab_goes_last_and_the_editor_comes_back(self) -> None:
        ids = tab_ids(picker(target=3)[0])
        self.assertEqual((ids[0], ids[-1]), (f"tab {EDITOR}", f"tab {NOTES}"))

    def test_no_run_is_recorded(self) -> None:
        tab_picker = picker()[0]
        self.assertEqual([tab_picker.usage_key(row) for row in range(6)], [None] * 6)


class RunTest(unittest.TestCase):
    def run_tab(self, tab_id: int, opened: tuple[TabPicker, TabsBoss] | None = None) -> list[tuple[object, ...]]:
        """Run the row of tab `tab_id` in `opened` (else a fresh `picker()`); what was asked of kitty, in order."""
        tab_picker, boss = opened or picker()
        tab_picker.run(boss, boss.window_id_map[TARGET], tab_ids(tab_picker).index(f"tab {tab_id}"))
        return boss.log

    def test_a_tab_of_the_shown_workspace_has_its_active_window_focused_alone(self) -> None:
        self.assertEqual(self.run_tab(SPARE), [("focus", 8, True)])

    def test_a_tab_of_another_workspace_is_focused_then_its_workspace_switched_to(self) -> None:
        self.assertEqual(self.run_tab(NOTES), [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])

    def test_a_tab_whose_os_window_shows_another_workspace_than_the_target_windows_switches(self) -> None:
        self.assertEqual(self.run_tab(LOGS), [("focus", 4, True), ("switch_to", "beta"), ("focus", 4, True)])

    def test_a_tab_of_no_workspace_focuses_its_active_window_not_its_latest(self) -> None:
        self.assertEqual(self.run_tab(SCRATCH), [("focus", 5, True)])

    def test_a_tab_whose_active_window_is_the_sidebar_focuses_its_latest_other_window(self) -> None:
        tab_picker, boss = picker()
        scratch = boss.tab_for_id(SCRATCH)
        assert scratch is not None
        scratch.active_window = next(window for window in scratch.windows if window.id == SIDEBAR)
        self.assertEqual(self.run_tab(SCRATCH, (tab_picker, boss)), [("focus", 6, True)])

    def test_a_tab_closed_since_the_open_is_gone_and_nothing_is_focused_or_switched(self) -> None:
        tab_picker, boss = picker()
        del boss.tab_managers[0].tabs[1]
        with self.assertRaisesRegex(RunFailed, rf"^tab {NOTES} is gone$"):
            tab_picker.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])

    def test_a_tab_whose_window_kitty_is_destroying_is_gone_too(self) -> None:
        tab_picker, boss = picker()
        boss.window_id_map[3].destroyed = True
        with self.assertRaisesRegex(RunFailed, rf"^tab {NOTES} is gone$"):
            tab_picker.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_list_its_tabs_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.all_tab_managers`"):
            source(Opening(ActionRunningBoss({}), TARGET, {}))

    def test_a_boss_that_cannot_find_a_tab_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.tab_for_id`"):
            source(Opening(WindowsBoss({}), TARGET, {}))

    def test_a_boss_that_cannot_run_remote_control_commands_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.call_remote_control`"):
            source(Opening(TabsBoss({}), TARGET, {}))

    def test_the_workspace_switch_is_the_workspaces_ports_goto_session(self) -> None:
        boss = RemoteTabsBoss(float_windows(*range(1, 10)), tab_managers=kitty())
        tab_picker = source(Opening(boss, TARGET, {}))
        tab_picker.run(boss, boss.window_id_map[TARGET], 0)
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
