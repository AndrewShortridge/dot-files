"""The Session picker's load mode over a fake kitty OS window of three tabs, a fake main loop and temporary Session
files: loading a Session adds its tabs one per tick, their windows started without forking kitty, then focuses the tab
the Session focuses and closes the other tabs but the Picker's; a failed load leaves the tabs as they were, and every
other row runs as under `s`."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final

from float_fakes import ActionRunningBoss, Ticks
from kitty_float.host import KittyInternalsMissing
from picker_fakes import (
    FakeKittyWindow,
    FakeLoadingTabs,
    LoadingBoss,
    SessionsBoss,
    fake_loader,
    float_windows,
    kitty_tab,
    places_under,
)
from pickers.session_load import source
from pickers.sessions import SessionPicker
from pickers.source import Opening, RunFailed

OS_WINDOW: Final = 1
TARGET: Final = 21
"""The Target window: a shell in tab 2 of OS window 1's tabs 1, 2 and 3."""
PICKER_TAB: Final = 2
BEFORE: Final = [(1, "left"), (PICKER_TAB, "zsh"), (3, "right")]
"""OS window 1's tabs before a load, by id and title."""
FAILED: Final = "Load session failed"


class LoadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sessions = self.home / "sessions"
        self.sessions.mkdir()
        self.root = self.home / "projects"
        (self.root / "tool").mkdir(parents=True)
        self.places = places_under(self.home, (self.root,))
        self.open_os_window()

    def open_os_window(self) -> None:
        """A fresh kitty of OS window 1's three tabs, the Target window in the second, and a fresh main loop."""
        self.boss = LoadingBoss(float_windows(TARGET))
        self.tabs = FakeLoadingTabs(
            [
                kitty_tab(FakeKittyWindow(11, title="left"), title="left", active=11, tab_id=1),
                kitty_tab(FakeKittyWindow(TARGET, title="zsh"), title="zsh", active=TARGET, tab_id=PICKER_TAB),
                kitty_tab(FakeKittyWindow(31, title="right"), title="right", active=31, tab_id=3),
            ],
            os_window_id=OS_WINDOW,
            log=self.boss.log,
        )
        self.boss.tab_managers.append(self.tabs)
        self.target = self.boss.window_id_map[TARGET]
        self.target.os_window_id = OS_WINDOW
        self.target.tab_id = PICKER_TAB
        self.ticks = Ticks()

    def run_row(self, title: str) -> None:
        """Run the load-mode Session picker's row `title`, made now; later ticks are left to the test."""
        loader = fake_loader(self.boss, self.tabs, self.ticks.later)
        picker = SessionPicker(self.boss, TARGET, self.places, {}, loader.load)
        row = next(index for index, row in enumerate(picker.rows()) if row.title == title)
        picker.run(ActionRunningBoss(float_windows(TARGET)), self.target, row)

    def session(self, name: str, text: str) -> None:
        (self.sessions / f"{name}.conf").write_text(text, encoding="utf-8")

    def titles(self) -> list[tuple[int, str]]:
        return [(tab.id, tab.title) for tab in self.tabs]

    def test_a_session_loads_a_tab_a_tick_beside_the_pickers_tab_then_the_other_tabs_close(self) -> None:
        self.session("work", "new_tab edit\nnew_tab run\nnew_tab logs\n")
        self.run_row("work")
        self.assertEqual(self.titles(), [*BEFORE, (100, "edit")])
        self.ticks.tick()
        self.assertEqual(self.titles(), [*BEFORE, (100, "edit"), (101, "run")], "no tab closes before the last")
        self.ticks.tick()
        self.assertEqual(self.titles(), [(PICKER_TAB, "zsh"), (100, "edit"), (101, "run"), (102, "logs")])
        self.assertEqual(
            self.boss.log,
            [
                ("load", ("edit",), ""),
                ("load", ("run",), ""),
                ("load", ("logs",), ""),
                ("focus-tab", 100),
                ("close-tab", 1),
                ("close-tab", 3),
            ],
            "each tab's windows start without forking kitty, and the Session's first tab ends focused",
        )
        self.assertEqual((self.ticks.pending, self.boss.errors), ([], []))

    def test_the_loaded_tabs_join_the_workspace_of_the_pickers_tab(self) -> None:
        self.tabs.tabs[1] = kitty_tab(FakeKittyWindow(TARGET, "proj"), active=TARGET, tab_id=PICKER_TAB)
        self.session("work", "new_tab edit\nnew_tab run\n")
        self.run_row("work")
        self.ticks.drain()
        loads = [entry for entry in self.boss.log if entry[0] == "load"]
        self.assertEqual(loads, [("load", ("edit",), "proj"), ("load", ("run",), "proj")])

    def test_the_tab_the_session_focuses_ends_focused(self) -> None:
        tabs = "new_tab edit\nnew_tab run\nnew_tab logs\n"
        cases = {
            "focus_tab by index": (f"{tabs}focus_tab 1\n", 101),
            "focus_tab past the last tab": (f"{tabs}focus_tab 9\n", 102),
            "focus_tab by match": (f"{tabs}focus_tab title:logs\n", 102),
            "focus_tab matching the Picker's tab": (f"{tabs}focus_tab title:zsh\n", PICKER_TAB),
            "focus_tab matching no tab": ("new_tab edit\nnew_tab run\nfocus\nfocus_tab title:none\n", 101),
            "focus in a tab": ("new_tab edit\nnew_tab run\nfocus\nnew_tab logs\n", 101),
        }
        for case, (text, focused) in cases.items():
            with self.subTest(case):
                self.open_os_window()
                self.session("work", text)
                self.run_row("work")
                self.ticks.drain()
                self.assertIn(("focus-tab", focused), self.boss.log)
                self.assertEqual(self.tabs.active_tab and self.tabs.active_tab.id, focused)

    def test_the_first_os_window_with_a_window_loads_past_kittys_empty_one(self) -> None:
        self.session("work", "new_os_window\nnew_tab edit\nnew_os_window\nnew_tab other\n")
        self.run_row("work")
        self.ticks.drain()
        self.assertEqual(self.titles(), [(PICKER_TAB, "zsh"), (100, "edit")])

    def test_a_session_that_cannot_load_fails_with_its_cause_and_leaves_the_tabs(self) -> None:
        cases = {
            "an unknown command": ("new_tab edit\nbogus\n", "^cannot load .*/work.conf: Unknown command in session"),
            "no window": ("# only a comment\n", "^.*/work.conf opens no window$"),
            "an unreadable file": (b"\xff", "^cannot read .*/work.conf: "),
        }
        for case, (text, message) in cases.items():
            with self.subTest(case):
                path = self.sessions / "work.conf"
                if isinstance(text, bytes):
                    path.write_bytes(text)
                else:
                    path.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(RunFailed, message):
                    self.run_row("work")
                self.assertEqual((self.titles(), self.boss.log, self.ticks.pending), (BEFORE, [], []))

    def test_a_first_tab_kitty_fails_to_add_fails_the_run_and_leaves_the_tabs(self) -> None:
        self.tabs.failing = "edit"
        self.session("work", "new_tab edit\nnew_tab run\n")
        with self.assertRaisesRegex(RunFailed, "^cannot load .*/work.conf: fork failed$"):
            self.run_row("work")
        self.assertEqual((self.titles(), self.ticks.pending), (BEFORE, []))
        self.assertEqual(self.boss.log, [("load", ("edit",), "")])

    def test_a_later_tab_kitty_fails_to_add_closes_the_tabs_added_and_shows_why(self) -> None:
        self.tabs.failing = "logs"
        self.session("work", "new_tab edit\nnew_tab run\nnew_tab logs\n")
        self.run_row("work")
        self.ticks.drain()
        self.assertEqual(self.titles(), BEFORE)
        self.assertEqual(self.boss.log[-2:], [("close-tab", 100), ("close-tab", 101)])
        ((title, message),) = self.boss.errors
        self.assertEqual(title, FAILED)
        self.assertRegex(message, "^cannot load .*/work.conf: fork failed$")

    def test_an_os_window_closed_between_ticks_stops_the_load_and_says_so(self) -> None:
        self.session("work", "new_tab edit\nnew_tab run\n")
        self.run_row("work")
        self.boss.tab_managers.remove(self.tabs)
        self.ticks.drain()
        self.assertEqual(self.boss.log, [("load", ("edit",), "")])
        ((title, message),) = self.boss.errors
        self.assertEqual(title, FAILED)
        self.assertRegex(message, f"^OS window {OS_WINDOW} closed while .*/work.conf was loading$")

    def test_an_os_window_closed_while_the_picker_was_open_is_gone(self) -> None:
        self.session("work", "new_tab edit\n")
        self.target.os_window_id = 2
        with self.assertRaisesRegex(RunFailed, "^OS window 2 is gone$"):
            self.run_row("work")
        self.assertEqual(self.boss.log, [])

    def test_a_folder_row_opens_an_os_window_as_under_s(self) -> None:
        self.run_row("tool")
        launch = ("launch", "--type=os-window", "--os-window-class=kitty-project-tool")
        self.assertEqual(self.boss.log, [("remote", *launch, f"--cwd={self.root / 'tool'}")])


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_load_tabs_is_a_missing_kitty_internal(self) -> None:
        message = "^kitty has no `Boss.os_window_map/close_tab_no_confirm/match_tabs/show_error`"
        with self.assertRaisesRegex(KittyInternalsMissing, message):
            source(Opening(SessionsBoss({}), TARGET, {}))


if __name__ == "__main__":
    unittest.main()
