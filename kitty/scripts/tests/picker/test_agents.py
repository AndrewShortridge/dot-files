"""The Agent picker's Picker source over a fake Agent table, fake kitty windows and a fake clock: its rows and their
durations, their footers, their order, running one through the go-to port, the vanished window, the empty table; the
coding agents at rest, from fake foreground command lines and from a real process's; and the go-to port a click on a
waiting notification goes through."""

from __future__ import annotations

import io
import os
import signal
import tempfile
import time
import unittest
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from kitty_float.host import KittyInternalsMissing, KittyWindow
from kitty_workspaces.agent_state import window_entry
from kitty_workspaces.fakes import FakeClock, FakeWorkspaces
from kitty_workspaces.resumable_programs import NO_RESUMABLE_PROGRAMS, AgentRule, ResumableRules, load_rules
from kitty_workspaces_agents import AgentRecord, AgentState
from picker_fakes import (
    HOME,
    SWITCH_TO_BETA,
    BareBoss,
    FakeChild,
    FakeKittyWindow,
    FakeTabManager,
    RemoteWindowsBoss,
    Unreadable,
    WindowsBoss,
    float_windows,
    kitty_tab,
)
from pickers.agents import NO_RULES, AgentPicker, AtRest, duration, foreground, listing, picker
from pickers.protocol import Field, Row
from pickers.source import Opening, RunFailed
from pickers.windows import WindowGoTo, notification_go_to

TARGET = 1
"""The Target window: alpha's editor, holding no record."""
SIDEBAR = 9
"""A dock of the first OS window, not of a tab: the Sidebar's kind of dock."""
PANEL = 7
"""A dock of beta's logs tab."""
CLOSED = 42
"""A window the table still holds a record for, which kitty no longer has."""
NOW = 100_000.0
"""When the Picker opens, on the Agent table's clock."""
RULES: Final = ResumableRules(
    agents=(AgentRule(frozenset({"omp", "claude"}), "--continue", ("--print",)),),
    script_runtimes=frozenset({"bun", "python3"}),
    editors=frozenset({"nvim"}),
)
"""The Resumable programs: omp and claude are coding agents, nvim an editor."""


def record(state: AgentState, kind: str | None = None, *, msg: str = "", app: str = "omp") -> AgentRecord:
    return AgentRecord(state, kind, msg, "", app)


def table() -> dict[int, AgentRecord]:
    """The Agent table: a record for every window of `kitty()` but the Target window, and one for a closed window."""
    return {
        2: record(AgentState.WORKING),
        3: record(AgentState.BLOCKED, "permission"),
        4: record(AgentState.DONE),
        5: record(AgentState.ERROR),
        6: record(AgentState.IDLE),
        PANEL: record(AgentState.BLOCKED, "question"),
        SIDEBAR: record(AgentState.WORKING),
        CLOSED: record(AgentState.BLOCKED),
    }


def times() -> dict[int, float]:
    """When each window of `table()` entered its state."""
    return {
        2: NOW - 120,
        3: NOW - 240,
        4: NOW - 600,
        5: NOW - 59.9,
        6: NOW - 3900,
        PANEL: NOW - 5,
        SIDEBAR: NOW - 7200,
        CLOSED: NOW,
    }


def kitty() -> list[FakeTabManager]:
    """Two OS windows. The first shows alpha: its editor tab holds the Target window and a build window, and hosts
    the OS window's dock; its notes tab is in beta. The second shows beta's logs tab, which has a dock of its own,
    and has a scratch tab in no Workspace."""
    target = FakeKittyWindow(TARGET, "alpha", 50.0, "nvim", FakeChild(f"{HOME}/proj"))
    build = FakeKittyWindow(2, "alpha", 40.0, "cargo", FakeChild(f"{HOME}/proj/crates"))
    sidebar = FakeKittyWindow(SIDEBAR, "", 99.0, "sidebar")
    editor = kitty_tab(target, build, title="nvim", name="editor", active=TARGET, os_window_docks=(sidebar,), tab_id=10)
    notes = kitty_tab(FakeKittyWindow(3, "beta", 60.0, "", FakeChild(HOME)), title="notes", active=3, tab_id=11)
    panel = FakeKittyWindow(PANEL, "", 0.0, "panel")
    logs = kitty_tab(
        FakeKittyWindow(4, "beta", 30.0, "tail", FakeChild("/var/log")),
        title="logs",
        active=4,
        docks=(panel,),
        tab_id=20,
    )
    scratch = kitty_tab(
        FakeKittyWindow(5, "", 0.0, "zsh", FakeChild(None)),
        FakeKittyWindow(6, "", 0.0, "htop", FakeChild("/tmp")),
        title="scratch",
        active=5,
        tab_id=21,
    )
    return [FakeTabManager([editor, notes], editor), FakeTabManager([logs, scratch], logs)]


def at_rest(running: Mapping[int, Sequence[str]] | None = None, rules: ResumableRules = RULES) -> AtRest:
    """Coding agents at rest by `rules`, each window's foreground process running its command line in `running` by
    window id (none by default); a window missing from it cannot be read."""
    commands: Mapping[int, Sequence[str]] = {} if running is None else running
    return AtRest(rules, lambda window: commands.get(window.id))


def agent_picker(
    held: Mapping[int, AgentRecord] | None = None,
    target: int = TARGET,
    entered: Mapping[int, float] | None = None,
    running: Mapping[int, Sequence[str]] | None = None,
    rules: ResumableRules = RULES,
) -> tuple[AgentPicker, WindowsBoss, FakeWorkspaces]:
    """The Agent picker over `held` (default `table()`) in their states since `entered` (default `times()`), and the
    coding agents at rest by `rules` among the windows `running` command lines (none by default), opened at NOW in
    `kitty()`, going to an Agent from window `target`; the boss and the Workspaces port share a log."""
    boss = WindowsBoss(float_windows(1, 2, 3, 4, 5, 6, PANEL, SIDEBAR), tab_managers=kitty())
    workspaces = FakeWorkspaces({}, calls=boss.log)
    go_to = WindowGoTo(boss, workspaces, target)
    held = table() if held is None else held
    listed = listing(boss.all_tab_managers, held, times() if entered is None else entered, at_rest(running, rules))
    return AgentPicker(go_to, listed, HOME, NOW), boss, workspaces


def window_of(row: Row) -> str:
    """The row's window id as its footer shows it, second last, before the directory."""
    return row.footer[-2].text


def window_ids(source: AgentPicker) -> list[str]:
    return [window_of(row) for row in source.rows()]


def cells(*texts: str) -> tuple[Field, ...]:
    return tuple(Field(text, search=True) for text in texts)


class RowsTest(unittest.TestCase):
    def test_every_window_holding_a_record_is_a_row_with_its_state_its_duration_and_workspace_in_the_waiting_order(
        self,
    ) -> None:
        rows = agent_picker()[0].rows()
        self.assertEqual(
            [(row.title, row.cells) for row in rows],
            [
                ("notes › (window) · ~", cells("blocked 4m", "beta")),
                ("logs › panel · ~", cells("blocked 5s", "beta")),
                ("logs › tail · /var/log", cells("done 10m", "beta")),
                ("scratch › zsh · ?", cells("error 59s")),
                ("editor › sidebar · ~", cells("working 2h0m")),
                ("editor › cargo · ~/proj/crates", cells("working 2m", "alpha")),
                ("scratch › htop · /tmp", cells("idle")),
            ],
        )

    def test_an_idle_agent_shows_its_state_word_alone_though_it_has_a_time(self) -> None:
        rows = agent_picker({6: record(AgentState.IDLE)}, entered={6: NOW - 3900})[0].rows()
        self.assertEqual([(row.title, row.cells) for row in rows], [("scratch › htop · /tmp", cells("idle"))])

    def test_a_window_with_no_time_shows_its_state_word_alone_after_those_with_one(self) -> None:
        entered = {window_id: time for window_id, time in times().items() if window_id != 3}
        rows = agent_picker(entered=entered)[0].rows()
        self.assertEqual((window_of(rows[0]), rows[0].cells), (f"window {PANEL}", cells("blocked 5s", "beta")))
        self.assertEqual((window_of(rows[1]), rows[1].cells), ("window 3", cells("blocked", "beta")))

    def test_a_window_holding_no_record_and_a_record_of_a_closed_window_are_not_rows(self) -> None:
        listed = window_ids(agent_picker()[0])
        self.assertNotIn(f"window {TARGET}", listed)
        self.assertNotIn(f"window {CLOSED}", listed)

    def test_the_footer_ends_with_the_window_and_its_full_directory_as_the_window_picker(self) -> None:
        rows = agent_picker()[0].rows()
        self.assertEqual(rows[5].footer, (Field("omp"), Field("window 2"), Field(f"{HOME}/proj/crates")))
        self.assertEqual(rows[3].footer, (Field("omp"), Field("window 5"), Field("?")))

    def test_with_no_agent_there_is_no_row(self) -> None:
        self.assertEqual(agent_picker({})[0].rows(), ())

    def test_no_window_is_read_when_nothing_is_held_and_the_rules_name_no_coding_agent(self) -> None:
        self.assertEqual(listing(Unreadable(), {}, {}, at_rest(rules=NO_RESUMABLE_PROGRAMS)), ())

    def test_no_run_is_recorded(self) -> None:
        source = agent_picker()[0]
        self.assertEqual([source.usage_key(row) for row in range(7)], [None] * 7)


class AtRestTest(unittest.TestCase):
    """Coding agents at rest: windows holding no record whose foreground process runs a coding agent."""

    def test_a_window_running_omp_or_claude_with_no_record_reads_idle_after_every_row_with_a_record(self) -> None:
        held = {window_id: said for window_id, said in table().items() if window_id not in {3, 4}}
        entered = {window_id: time for window_id, time in times().items() if window_id != 6}  # idle, with no time
        running = {3: ("omp",), 4: ("/home/u/.local/bin/claude",), TARGET: ("nvim", "kitty.conf")}
        rows = agent_picker(held, entered=entered, running=running)[0].rows()
        self.assertEqual(
            [(window_of(row), row.cells) for row in rows],
            [
                (f"window {PANEL}", cells("blocked 5s", "beta")),
                ("window 5", cells("error 59s")),
                (f"window {SIDEBAR}", cells("working 2h0m")),
                ("window 2", cells("working 2m", "alpha")),
                ("window 6", cells("idle")),
                ("window 3", cells("idle", "beta")),
                ("window 4", cells("idle", "beta")),
            ],
        )
        self.assertEqual(rows[-2].title, "notes › (window) · ~")
        self.assertEqual(rows[-2].footer, (Field("omp"), Field("window 3"), Field(HOME)))
        self.assertEqual(rows[-1].footer, (Field("claude"), Field("window 4"), Field("/var/log")))

    def test_a_coding_agent_holding_an_idle_record_and_one_holding_none_look_the_same(self) -> None:
        holding = agent_picker({3: record(AgentState.IDLE, app="claude")}, entered={3: NOW - 3900})[0].rows()
        resting = agent_picker({}, running={3: ("claude",)})[0].rows()
        self.assertEqual(resting, holding)
        self.assertEqual(resting[0].cells, cells("idle", "beta"))

    def test_a_coding_agent_started_through_a_script_runtime_is_recognised_as_the_matcher_recognises_it(self) -> None:
        running = {
            2: ("bun", "/home/u/.bun/bin/omp", "--model", "x"),
            3: ("python3", "/home/u/bin/claude", "--print", "hi"),
            4: ("bun", "omp"),
            6: ("python3", "/home/u/bin/build.py"),
        }
        rows = agent_picker({}, running=running)[0].rows()
        self.assertEqual(
            [(row.footer[0].text, window_of(row)) for row in rows], [("omp", "window 2"), ("claude", "window 3")]
        )

    def test_a_window_whose_coding_agent_exited_back_to_its_shell_is_not_listed(self) -> None:
        for shell in (("-zsh",), ("/bin/sh",), ("bash", "--login")):
            with self.subTest(shell[0]):
                self.assertEqual(agent_picker({}, running={3: shell})[0].rows(), ())

    def test_a_program_that_is_not_a_coding_agent_or_cannot_be_read_and_holds_no_record_is_not_listed(self) -> None:
        running = {TARGET: ("nvim", "kitty.conf"), 2: ("sleep", "600"), 4: ("less", "omp"), 5: ()}  # 3, 6: unread
        self.assertEqual(agent_picker({}, running=running)[0].rows(), ())

    def test_a_window_holding_a_record_is_listed_once_by_its_record_whatever_it_runs(self) -> None:
        rows = agent_picker({3: record(AgentState.BLOCKED)}, entered={3: NOW - 240}, running={3: ("omp",)})[0].rows()
        self.assertEqual([(window_of(row), row.cells) for row in rows], [("window 3", cells("blocked 4m", "beta"))])

    def test_coding_agents_at_rest_keep_kittys_order_of_windows_docks_included(self) -> None:
        running = {6: ("claude",), 4: ("omp",), SIDEBAR: ("omp",), 2: ("omp",), PANEL: ("claude",)}
        source = agent_picker({}, running=running)[0]
        self.assertEqual(
            window_ids(source), ["window 2", f"window {SIDEBAR}", "window 4", f"window {PANEL}", "window 6"]
        )
        self.assertEqual([row.cells for row in source.rows()][:2], [cells("idle", "alpha"), cells("idle")])

    def test_with_the_rules_file_missing_or_unreadable_there_is_no_row_at_rest_and_no_error(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "garbled.json").write_text("{not json", encoding="utf-8")
        for name in ("missing.json", "garbled.json"):
            with self.subTest(name):
                said = io.StringIO()
                rules = load_rules(folder / name, said, consequence=NO_RULES)
                source = agent_picker({3: record(AgentState.BLOCKED)}, running={2: ("omp",)}, rules=rules)[0]
                self.assertEqual(window_ids(source), ["window 3"])
                self.assertIn("the Agent picker lists no coding agent at rest", said.getvalue())

    def test_running_a_coding_agent_at_rest_goes_to_its_window_and_workspace(self) -> None:
        source, boss, _ = agent_picker({}, running={3: ("omp",)})
        source.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])


class ForegroundTest(unittest.TestCase):
    """The lookup's read of kitty's windows: the process in the foreground of a window's terminal."""

    def test_a_window_whose_terminal_runs_a_coding_agent_in_its_foreground_is_listed_at_rest(self) -> None:
        pid, fd = os.forkpty()
        if pid == 0:  # the child: a session of its own on the terminal, as kitty starts a window's program
            try:
                os.execvp("sleep", ["omp", "30"])
            finally:
                os._exit(127)
        self.addCleanup(os.close, fd)
        self.addCleanup(os.waitpid, pid, 0)
        self.addCleanup(os.kill, pid, signal.SIGKILL)
        window = FakeKittyWindow(3, "beta", child=ForegroundChild(child_fd=fd, pid=pid))
        deadline = time.monotonic() + 5
        while foreground(window) != ("omp", "30") and time.monotonic() < deadline:  # until the child has run exec
            time.sleep(0.01)
        resting = listing([FakeTabManager([kitty_tab(window, active=3)])], {}, {}, AtRest(RULES, foreground))
        self.assertEqual([(entry.agent.window_id, entry.agent.record.app) for entry in resting], [(3, "omp")])

    def test_a_window_whose_child_has_no_terminal_or_process_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Child\.child_fd/Child\.pid`"):
            foreground(FakeKittyWindow(3, "beta"))


@dataclass
class ForegroundChild(FakeChild):
    """kitty's Child with its terminal `child_fd` and its first process `pid`."""

    child_fd: int = -1
    pid: int = 0


class FooterTest(unittest.TestCase):
    """The footer of the notes tab's window 3, in `HOME`, holding `said`."""

    def row(self, said: AgentRecord) -> Row:
        return agent_picker({3: said}, entered={3: NOW - 240})[0].rows()[0]

    def footer(self, said: AgentRecord) -> tuple[Field, ...]:
        return self.row(said).footer

    def test_a_blocked_agents_footer_says_its_kind_then_its_message_then_its_app_window_and_full_directory(
        self,
    ) -> None:
        said = record(AgentState.BLOCKED, "permission", msg="Allow tool: Bash Command: rm -rf build")
        self.assertEqual(
            self.footer(said),
            (
                Field("permission · Allow tool: Bash Command: rm -rf build"),
                Field("omp"),
                Field("window 3"),
                Field(HOME),
            ),
        )

    def test_an_agent_in_any_other_state_shows_its_message_with_no_kind(self) -> None:
        for state in (AgentState.ERROR, AgentState.DONE, AgentState.WORKING, AgentState.IDLE):
            with self.subTest(state.name):
                said = record(state, "permission", msg="turn finished")
                self.assertEqual(
                    self.footer(said), (Field("turn finished"), Field("omp"), Field("window 3"), Field(HOME))
                )

    def test_a_part_the_agent_did_not_report_is_left_out_with_no_empty_field(self) -> None:
        where = (Field("window 3"), Field(HOME))
        cases = {
            "nothing": (record(AgentState.BLOCKED, app=""), where),
            "the kind alone": (record(AgentState.BLOCKED, "question", app=""), (Field("question"), *where)),
            "the message alone": (record(AgentState.DONE, msg="tests pass", app=""), (Field("tests pass"), *where)),
            "the app alone": (record(AgentState.WORKING), (Field("omp"), *where)),
            "no kind": (record(AgentState.BLOCKED, msg="Continue?"), (Field("Continue?"), Field("omp"), *where)),
            "a message of blanks": (
                record(AgentState.BLOCKED, "auth", msg="   "),
                (Field("auth"), Field("omp"), *where),
            ),
        }
        for name, (said, expected) in cases.items():
            with self.subTest(name):
                footer = self.footer(said)
                self.assertEqual(footer, expected)
                self.assertTrue(all(field.text.strip() for field in footer), footer)

    def test_a_long_message_is_given_whole_for_the_picker_to_cut_before_the_directory(self) -> None:
        message = "x" * 2048
        footer = self.footer(record(AgentState.BLOCKED, "question", msg=message))
        self.assertEqual(footer[0], Field(f"question · {message}"))
        self.assertEqual(footer[-1], Field(HOME))

    def test_no_footer_field_is_searched(self) -> None:
        footer = self.footer(record(AgentState.BLOCKED, "permission", msg="Allow tool: Bash"))
        self.assertFalse(any(field.search for field in footer), footer)

    def test_the_kind_never_enters_the_row_whose_state_cell_reads_the_state_word(self) -> None:
        row = self.row(record(AgentState.BLOCKED, "permission", msg="Allow?"))
        self.assertEqual(row.cells, cells("blocked 4m", "beta"))
        self.assertNotIn("permission", row.title)


class OrderTest(unittest.TestCase):
    def test_a_blocked_agent_comes_before_older_done_and_error_ones_which_go_by_age(self) -> None:
        held = {5: record(AgentState.ERROR), 4: record(AgentState.DONE), 3: record(AgentState.BLOCKED)}
        entered = {3: NOW - 120, 4: NOW - 600, 5: NOW - 300}
        rows = agent_picker(held, entered=entered)[0].rows()
        self.assertEqual(
            [(window_of(row), row.cells[0].text) for row in rows],
            [("window 3", "blocked 2m"), ("window 4", "done 10m"), ("window 5", "error 5m")],
        )

    def test_the_waiting_order_whatever_the_order_of_windows(self) -> None:
        held = {
            6: record(AgentState.BLOCKED),
            5: record(AgentState.ERROR),
            4: record(AgentState.DONE),
            3: record(AgentState.WORKING),
            2: record(AgentState.IDLE),
        }
        entered = {2: NOW - 9000, 3: NOW - 8000, 4: NOW - 30, 5: NOW - 60, 6: NOW - 1}
        self.assertEqual(window_ids(agent_picker(held, entered=entered)[0]), [f"window {n}" for n in (6, 5, 4, 3, 2)])

    def test_agents_in_the_same_state_go_by_age_with_no_time_last(self) -> None:
        held = {window_id: record(AgentState.DONE) for window_id in (6, 2, 4, SIDEBAR, 3)}
        entered = {window_id: time for window_id, time in times().items() if window_id != 6}
        self.assertEqual(
            window_ids(agent_picker(held, entered=entered)[0]),
            [f"window {SIDEBAR}", "window 4", "window 3", "window 2", "window 6"],
        )

    def test_agents_with_equal_times_keep_kittys_order_of_windows(self) -> None:
        held = {window_id: record(AgentState.DONE) for window_id in (6, 2, 4, SIDEBAR, 3)}
        for name, entered in {"no time": {}, "the same time": dict.fromkeys(held, NOW - 60)}.items():
            with self.subTest(name):
                self.assertEqual(
                    window_ids(agent_picker(held, entered=entered)[0]),
                    ["window 2", f"window {SIDEBAR}", "window 3", "window 4", "window 6"],
                )

    def test_the_frecency_is_the_place_from_the_bottom_so_equal_matches_keep_the_order(self) -> None:
        self.assertEqual([row.frecency for row in agent_picker()[0].rows()], [7, 6, 5, 4, 3, 2, 1])


class DurationTest(unittest.TestCase):
    def test_seconds_under_a_minute_minutes_under_an_hour_then_hours_and_minutes(self) -> None:
        cases = {
            0.0: "0s",
            0.9: "0s",
            59.9: "59s",
            60.0: "1m",
            119.0: "1m",
            3599.9: "59m",
            3600.0: "1h0m",
            3725.0: "1h2m",
            86399.0: "23h59m",
            93600.0: "26h0m",
        }
        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(duration(seconds), expected)


class RunTest(unittest.TestCase):
    def run_window(self, window_id: int, target: int = TARGET) -> list[tuple[object, ...]]:
        """Run the row of window `window_id` in the picker going from window `target`; what was asked of kitty."""
        source, boss, _ = agent_picker(target=target)
        row = window_ids(source).index(f"window {window_id}")
        source.run(boss, boss.window_id_map[target], row)
        return boss.log

    def test_an_agent_of_the_shown_workspace_is_focused_alone(self) -> None:
        self.assertEqual(self.run_window(2), [("focus", 2, True)])

    def test_an_agent_of_another_workspace_is_focused_then_its_workspace_switched_to(self) -> None:
        self.assertEqual(self.run_window(3), [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])

    def test_an_agent_whose_os_window_shows_another_workspace_than_the_target_windows_switches(self) -> None:
        self.assertEqual(self.run_window(4), [("focus", 4, True), ("switch_to", "beta"), ("focus", 4, True)])

    def test_from_a_window_of_beta_an_agent_of_beta_shown_in_its_os_window_is_focused_alone(self) -> None:
        self.assertEqual(self.run_window(PANEL, target=4), [("focus", PANEL, True)])

    def test_an_agent_of_no_workspace_or_in_the_os_windows_dock_is_focused_alone(self) -> None:
        self.assertEqual(self.run_window(6), [("focus", 6, True)])
        self.assertEqual(self.run_window(SIDEBAR), [("focus", SIDEBAR, True)])

    def test_an_agent_whose_window_closed_since_the_open_is_gone_and_nothing_is_focused_or_switched(self) -> None:
        source, boss, _ = agent_picker()
        del boss.window_id_map[3]
        with self.assertRaisesRegex(RunFailed, r"^window 3 is gone$"):
            source.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])

    def test_an_agent_whose_window_kitty_is_destroying_is_gone_too(self) -> None:
        source, boss, _ = agent_picker()
        boss.window_id_map[3].destroyed = True
        with self.assertRaisesRegex(RunFailed, r"^window 3 is gone$"):
            source.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.log, [])


class GoToPortTest(unittest.TestCase):
    """The go-to port's one implementation, the Window picker's way of going to a window, given an Agent entry."""

    def test_going_to_an_agent_says_whether_its_window_was_there(self) -> None:
        boss = WindowsBoss(float_windows(1, 3), tab_managers=kitty())
        go_to = WindowGoTo(boss, FakeWorkspaces({}, calls=boss.log), TARGET)
        self.assertFalse(go_to.go_to(window_entry(2, record(AgentState.DONE), 10, "alpha")))
        self.assertEqual(boss.log, [])
        self.assertTrue(go_to.go_to(window_entry(3, record(AgentState.DONE), 11, "beta")))
        self.assertEqual(boss.log, [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])

    def test_the_desktops_activation_token_reaches_each_focus(self) -> None:
        boss = WindowsBoss(float_windows(1, 3), tab_managers=kitty())
        go_to = WindowGoTo(boss, FakeWorkspaces({}, calls=boss.log), TARGET, "desktop-token")
        self.assertTrue(go_to.go_to(window_entry(3, record(AgentState.DONE), 11, "beta")))
        self.assertEqual(boss.log, [("focus", 3, True), ("switch_to", "beta"), ("focus", 3, True)])
        self.assertEqual(boss.activation_tokens, ["desktop-token", "desktop-token"])

    def test_the_agent_picker_carries_no_activation_token(self) -> None:
        source, boss, _ = agent_picker()
        source.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(boss.activation_tokens, ["", ""])


class NotificationGoToTest(unittest.TestCase):
    """The go-to port a click on a waiting notification goes through: from the window kitty counts active at the click,
    carrying the desktop's activation token."""

    def boss(self) -> RemoteWindowsBoss:
        return RemoteWindowsBoss(float_windows(1, 2, 3, 4, PANEL), tab_managers=kitty())

    def test_from_an_active_window_of_another_workspace_the_agents_workspace_is_switched_to(self) -> None:
        boss = self.boss()
        boss.active_window_id = TARGET  # alpha
        going = notification_go_to(boss)
        self.assertTrue(going("desktop-token").go_to(window_entry(4, record(AgentState.DONE), 20, "beta")))
        self.assertEqual(boss.log, [("focus", 4, True), SWITCH_TO_BETA, ("focus", 4, True)])
        self.assertEqual(boss.activation_tokens, ["desktop-token", "desktop-token"])

    def test_from_an_active_window_of_the_workspace_its_os_window_shows_the_agent_is_focused_alone(self) -> None:
        boss = self.boss()
        boss.active_window_id = 4  # beta's logs, shown in the second OS window
        self.assertTrue(notification_go_to(boss)("").go_to(window_entry(PANEL, record(AgentState.BLOCKED), 20, "beta")))
        self.assertEqual(boss.log, [("focus", PANEL, True)])
        self.assertEqual(boss.activation_tokens, [""])

    def test_the_active_window_is_read_at_the_click_not_when_the_port_is_made(self) -> None:
        boss = self.boss()
        going = notification_go_to(boss)
        boss.active_window_id = 4
        self.assertTrue(going("").go_to(window_entry(PANEL, record(AgentState.BLOCKED), 20, "beta")))
        self.assertEqual(boss.log, [("focus", PANEL, True)])

    def test_with_no_active_window_the_agents_workspace_is_switched_to(self) -> None:
        boss = self.boss()
        self.assertTrue(notification_go_to(boss)("").go_to(window_entry(PANEL, record(AgentState.BLOCKED), 20, "beta")))
        self.assertEqual(boss.log, [("focus", PANEL, True), SWITCH_TO_BETA, ("focus", PANEL, True)])

    def test_a_closed_window_is_answered_false_with_nothing_focused_or_switched(self) -> None:
        boss = self.boss()
        boss.active_window_id = TARGET
        self.assertFalse(notification_go_to(boss)("").go_to(window_entry(CLOSED, record(AgentState.DONE), 11, "beta")))
        self.assertEqual(boss.log, [])

    def test_a_boss_that_cannot_name_its_active_window_or_run_remote_control_commands_is_named(self) -> None:
        relied_on = "which the waiting notification's go-to"
        cases = (
            (_RemoteFocusingBoss(float_windows(1)), r"^kitty has no `Boss\.active_window`, " + relied_on),
            (_FocusingBoss(float_windows(1)), r"^kitty has no `Boss\.call_remote_control, Boss\.active_window`, "),
        )
        for boss, message in cases:
            with self.subTest(type(boss).__name__), self.assertRaisesRegex(KittyInternalsMissing, message):
                notification_go_to(boss)


@dataclass
class ListingBoss(BareBoss):
    """kitty's Boss listing its tab managers, but neither finding nor focusing a window."""

    tab_managers: list[FakeTabManager] = field(default_factory=list[FakeTabManager])

    @property
    def all_tab_managers(self) -> Iterator[FakeTabManager]:
        return iter(self.tab_managers)


@dataclass
class _FocusingBoss(ListingBoss):
    """kitty's Boss listing its tab managers and finding and focusing a window, but naming no active window and
    running no remote-control command."""

    def set_active_window(
        self, window: KittyWindow, switch_os_window_if_needed: bool = False, *, activation_token: str = ""
    ) -> None:
        raise AssertionError(f"window {window.id} was focused")


@dataclass
class _RemoteFocusingBoss(_FocusingBoss):
    """A _FocusingBoss that also runs remote-control commands, but names no active window."""

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        raise AssertionError(f"remote control ran {args}")


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_list_its_tabs_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.all_tab_managers`"):
            picker(Opening(BareBoss(), TARGET, {}), table(), times(), FakeClock(NOW), at_rest())

    def test_a_boss_that_cannot_focus_a_window_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.window_id_map/set_active_window`"):
            picker(Opening(ListingBoss({}), TARGET, {}), table(), times(), FakeClock(NOW), at_rest())

    def test_a_boss_that_cannot_run_remote_control_commands_is_named(self) -> None:
        with self.assertRaisesRegex(KittyInternalsMissing, r"^kitty has no `Boss\.call_remote_control`"):
            picker(Opening(WindowsBoss({}), TARGET, {}), table(), times(), FakeClock(NOW), at_rest())

    def test_the_durations_are_as_at_the_open_and_do_not_tick_while_it_is_open(self) -> None:
        clock = FakeClock(NOW)
        boss = RemoteWindowsBoss(float_windows(1, 2, 3, 4, 5, 6), tab_managers=kitty())
        source = picker(Opening(boss, TARGET, {}), table(), times(), clock, at_rest())
        clock.now = NOW + 3600
        self.assertEqual([row.cells[0].text for row in source.rows()][:3], ["blocked 4m", "blocked 5s", "done 10m"])

    def test_the_workspace_switch_is_the_workspaces_ports_goto_session(self) -> None:
        boss = RemoteWindowsBoss(float_windows(1, 2, 3, 4, 5, 6), tab_managers=kitty())
        source = picker(Opening(boss, TARGET, {}), table(), times(), FakeClock(NOW), at_rest())
        source.run(boss, boss.window_id_map[TARGET], 0)
        self.assertEqual(
            boss.log,
            [
                ("focus", 3, True),
                SWITCH_TO_BETA,
                ("focus", 3, True),
            ],
        )


if __name__ == "__main__":
    unittest.main()
