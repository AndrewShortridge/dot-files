"""Live: kitty 0.51.1's program status rules, the ground the Agent state rests on (ADR-0006), pinned on private kitties.

Each test prints OSC 7501 reports into a window from its shell (/bin/sh, which
prints no prompt marks of its own) and asserts what kitty then holds (`ls`) and
what a watcher is told (program_status_probe.py, loaded as a test-only watcher).
Every assertion's message names the kitty rule it pins, so a kitty upgrade that
changes a rule fails here first and says which.

Where a rule allows it, the records sit in a window that is not active: kitty's
OS window gaining compositor focus "sees" its active window, which would drop
`done` and `error` behind the test's back.

A rule of the form "X tells the watcher nothing" is tested as X and then a
barrier report in the same window: every call kitty makes for X comes before
the barrier's, so once the barrier is told the calls up to it are complete.

SidebarDatagramTest follows a report on to the Sidebar's row message, which
the Workspace watcher's row step pushes on the kitty's nudge channel; a
stand-in Sidebar (a dock carrying the Sidebar's user var) makes the row step
push, and the test takes the datagrams in its place.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Final

from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import poll, wait_until
from kitty_remote.tree import windows
from kitty_workspaces.adapter import SIDEBAR_DOCK_ARGS
from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.nudge import RowReceiver
from kitty_workspaces.row_codec import decode_rows
from kitty_workspaces_agents import AgentState
from live_support import (
    ALPHA,
    COMPOSITOR_FOCUS,
    GAMMA,
    PROBE,
    ProbedKittyTestCase,
    held,
    private_kitty,
    program_status,
    report,
    skip_unless_live_workspaces,
    states,
)
from program_status_probe import ProgramStatusRecord
from test_live_sidebar_push import parent_pid, window_pid

RULE_LISTED: Final = (
    "kitty rule: a report printed into a window is listed as that window's program status record, "
    "with its state, kind, app and message"
)
RULE_SUB_RECORD: Final = "kitty rule: a report with a sub-record id is kept beside the root record of the same window"
RULE_APP_INHERITED: Final = "kitty rule: a sub-record that names no app is listed with its root record's app"
RULE_SEEN_BY_FOCUS: Final = (
    "kitty rule (Seen): done and error are dropped when the window gains focus; blocked survives"
)
RULE_TEXT_IS_NO_KEY: Final = (
    "kitty rule: text sent to the program (remote control send-key, send-text) is no key press; every record survives"
)
RULE_SEEN_BY_KEY: Final = (
    "kitty rule (Seen): done and error are dropped by a key event in the active window; blocked survives"
)
RULE_COMMAND_END_MARK: Final = "kitty rule: the command-end mark (OSC 133;D) alone drops no record"
RULE_COMMAND_END: Final = (
    "kitty rule: at a command end, which kitty takes from the next prompt mark (OSC 133;A), "
    "idle, working and blocked are dropped; done and error survive"
)
RULE_WATCHER_EVERY_CHANGE: Final = (
    "kitty rule: the watcher is called once on every change, kitty's own clears included, "
    "with the window's whole list of records"
)
RULE_IDENTICAL_REPORT: Final = "kitty rule: an identical report repeated calls the watcher zero times"
RULE_CLOSE: Final = (
    "kitty rule: closing the window calls on_close, tells no program status change and leaves no record behind"
)
RULE_SUPPORT_QUERY: Final = "kitty rule: kitty answers the OSC 7501 support query with its states and kinds"
RULE_ROW_MARK: Final = (
    "kitty rule: a report tells the watcher and then marks the tab bar dirty, so the Sidebar's row message carries "
    "the mark of the report's Workspace, a Workspace the user is not in included"
)
RULE_ROW_MARK_CLEARED: Final = (
    "kitty rule: a clear tells the watcher and then marks the tab bar dirty, so the Sidebar's row message is back to "
    "what it was before the report"
)
STAND_IN_SIDEBAR: Final = (*SIDEBAR_DOCK_ARGS, "cat")
"""A dock where the Sidebar goes, as the Sidebar is launched, but running `cat`."""

SUPPORT_REPLY: Final = b"\x1b]7501;?:states=idle,working,done,blocked,error:kinds=permission,question,auth\x1b\\"
COMMAND_END_MARK: Final = r"\033]133;D;0\033\\"
PROMPT_MARK: Final = r"\033]133;A\033\\"
APP: Final = "omp"
MSG: Final = "Allow Bash: git status"
TITLE: Final = "omp: kitty"


@skip_unless_live_workspaces
class KittyProgramStatusRulesTest(ProbedKittyTestCase):
    """A private kitty with one shell window (`first`) and the probe as a watcher."""

    first: int

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(extra_watchers=(PROBE,)))
        ids = self.kitty.window_ids()
        self.assertEqual(len(ids), 1, "a private kitty starts with one window")
        self.first = next(iter(ids))
        self.addCleanup(self.assertLogClean, self.kitty)

    def print_into(self, window_id: int, *escapes: str) -> None:
        """Print `escapes` (printf's escapes) into window `window_id` from its shell, all in one write."""
        self.kitty.send_text(f"printf '{''.join(escapes)}'\r", window_id)

    def changes(self, window_id: int, since: int, count: int, rule: str) -> list[list[ProgramStatusRecord]]:
        """The records the watcher was told in each change of window `window_id` from call `since`: exactly `count`.

        Fails naming `rule` if fewer or more come, then naming RULE_WATCHER_EVERY_CHANGE unless the last told
        equals `ls`. The calls are read again after `ls`, so a call landing in between fails the count, not `ls`.
        """
        if not wait_until(lambda: len(self.told(window_id, since)) >= count):
            self.fail(
                f"{rule}\nthe watcher was told fewer than {count} change(s) of window {window_id}: {self.calls()[since:]}"
            )
        listed = self.listed(window_id)
        found = self.told(window_id, since)
        self.assertEqual(
            len(found),
            count,
            f"{rule}\nthe watcher was told {len(found)} change(s) of window {window_id}, {count} expected: {found}",
        )
        self.assert_told_as_listed(window_id, found[-1], listed)
        return found

    def assert_told_as_listed(
        self, window_id: int, told: list[ProgramStatusRecord], listed: list[ProgramStatusRecord]
    ) -> None:
        """Assert the records last told for window `window_id` are those kitty lists (RULE_WATCHER_EVERY_CHANGE)."""
        self.assertEqual(
            told,
            listed,
            f"{RULE_WATCHER_EVERY_CHANGE}\nthe watcher's data is not the list kitty holds for window {window_id}",
        )

    def barrier_in(self, window_id: int) -> None:
        """Report `working` in window `window_id` and wait until the watcher is told it.

        kitty calls the watcher as it applies each change, so once a change of `window_id` is told, every call kitty
        made before it, for any window, is recorded.
        """
        since = self.mark()
        self.print_into(window_id, report("working"))
        self.changes(window_id, since, 1, RULE_LISTED)

    def assert_told_through(
        self, window_id: int, since: int, barrier: str, expected: list[list[tuple[str, str]]], rule: str
    ) -> None:
        """Assert the changes of window `window_id` from call `since` through the first that lists sub-record `barrier`.

        `expected` holds each change's `held` pairs. Any other change before the barrier's fails naming `rule`; the
        barrier's change must then equal `ls` (RULE_WATCHER_EVERY_CHANGE).
        """

        def through_barrier() -> list[list[ProgramStatusRecord]] | None:
            found = self.told(window_id, since)
            at = next((i for i, records in enumerate(found) if any(r["id"] == barrier for r in records)), None)
            return None if at is None else found[: at + 1]

        found = poll(through_barrier)
        if found is None:
            self.fail(f"{rule}\nthe barrier {barrier!r} was never told for window {window_id}: {self.calls()[since:]}")
        self.assertEqual(
            [held(records) for records in found],
            expected,
            f"{rule}\nthe changes told for window {window_id} up to the barrier; every call: {self.calls()[since:]}",
        )
        self.assert_told_as_listed(window_id, found[-1], self.listed(window_id))

    def second_window(self) -> int:
        """Open a second window beside `first`; it becomes the active one, so `first` no longer is."""
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--location=vsplit")
        opened = self.kitty.opened_since(before)
        if opened is None:
            self.fail("the second window never opened")
        self.assertTrue(
            wait_until(lambda: self.is_active(opened) and not self.is_active(self.first)),
            "the second window never became the active window",
        )
        return opened

    def is_active(self, window_id: int) -> bool:
        window = self.kitty.window(window_id)
        return window is not None and window["is_active"]

    def press_key(self, window_id: int) -> int:
        """Press ctrl+u in window `window_id` as a key event (the probe kitten); the index of the probe's `key` mark.

        kitty runs the kitten inside the remote-control command and sends back its error, so a kitten that cannot
        press (the window not active, kitty's inject_key gone) fails here naming RULE_SEEN_BY_KEY. When the command
        returns, the mark and the calls the key caused are already recorded.
        """
        since = self.mark()
        try:
            self.kitty.action("kitten", str(PROBE), "press", str(window_id))
        except RemoteControlError as error:
            self.fail(f"{RULE_SEEN_BY_KEY}\nthe probe kitten could not press a key in window {window_id}: {error}")
        return [call["event"] for call in self.calls()].index("key", since)

    def test_a_report_is_listed_with_its_state_kind_app_and_message(self) -> None:
        since = self.mark()
        self.print_into(self.first, report("blocked", kind="permission", app=APP, msg=MSG, title=TITLE))
        self.changes(self.first, since, 1, RULE_LISTED)
        expected: ProgramStatusRecord = {
            "id": "",
            "state": "blocked",
            "kind": "permission",
            "progress": None,
            "app": APP,
            "title": TITLE,
            "msg": MSG,
        }
        self.assertEqual(self.listed(self.first), [expected], RULE_LISTED)

    def test_a_sub_record_is_kept_beside_the_root_record(self) -> None:
        since = self.mark()
        self.print_into(self.first, report("working", app=APP), report("blocked", sub_id="tool", kind="question"))
        self.changes(self.first, since, 2, RULE_SUB_RECORD)
        records = self.listed(self.first)
        self.assertEqual(held(records), [("", "working"), ("tool", "blocked")], RULE_SUB_RECORD)
        self.assertEqual([record["app"] for record in records], [APP, APP], RULE_APP_INHERITED)

    def test_done_and_error_are_dropped_when_the_window_gains_focus(self) -> None:
        self.second_window()
        since = self.mark()
        self.print_into(
            self.first,
            report("blocked", kind="permission", app=APP),
            report("done", sub_id="turn"),
            report("error", sub_id="tool"),
        )
        self.assertEqual(
            states(self.changes(self.first, since, 3, RULE_LISTED)[-1]), ["blocked", "done", "error"], RULE_LISTED
        )
        since = self.mark()
        self.kitty.focus_window(self.first)
        self.assertEqual(
            states(self.changes(self.first, since, 1, RULE_SEEN_BY_FOCUS)[0]), ["blocked"], RULE_SEEN_BY_FOCUS
        )

    def test_done_and_error_are_dropped_by_a_key_pressed_in_the_window(self) -> None:
        start = since = self.mark()
        self.print_into(
            self.first,
            report("blocked", kind="permission", app=APP),
            report("done", sub_id="turn"),
            report("error", sub_id="tool"),
        )
        self.changes(self.first, since, 3, RULE_LISTED)

        since = self.mark()
        self.kitty.press("x", self.first)
        self.assertTrue(
            wait_until(lambda: self.kitty.screen_text(self.first).rstrip().endswith("x")),
            "the shell never echoed the key sent with send-key",
        )
        # ctrl+u (the tty's line kill) drops the x before the shell reads the barrier's printf.
        self.kitty.send_text("\x15", self.first)
        self.print_into(self.first, report("working", sub_id="barrier"))
        self.assert_told_through(
            self.first,
            since,
            "barrier",
            [[("", "blocked"), ("barrier", "working"), ("tool", "error"), ("turn", "done")]],
            f"{RULE_TEXT_IS_NO_KEY}\n{COMPOSITOR_FOCUS}",
        )

        since = self.mark()
        at = self.press_key(self.first)
        self.assertEqual(
            self.calls_of("program_status", self.first, since, at),
            [],
            f"{RULE_SEEN_BY_KEY}\na change came before the key\n{COMPOSITOR_FOCUS}\n{self.calls()[start:]}",
        )
        self.assertEqual(
            states(self.changes(self.first, at, 1, RULE_SEEN_BY_KEY)[0]), ["blocked", "working"], RULE_SEEN_BY_KEY
        )

    def test_idle_working_and_blocked_are_dropped_at_a_command_end(self) -> None:
        self.second_window()
        since = self.mark()
        self.print_into(
            self.first,
            report("working", sub_id="a"),
            report("idle", sub_id="b"),
            report("blocked", sub_id="c", kind="auth"),
            report("done", sub_id="d"),
            report("error", sub_id="e"),
        )
        self.changes(self.first, since, 5, RULE_LISTED)

        since = self.mark()
        self.print_into(self.first, COMMAND_END_MARK, report("working", sub_id="barrier"))
        self.assert_told_through(
            self.first,
            since,
            "barrier",
            [
                [
                    ("a", "working"),
                    ("b", "idle"),
                    ("barrier", "working"),
                    ("c", "blocked"),
                    ("d", "done"),
                    ("e", "error"),
                ]
            ],
            RULE_COMMAND_END_MARK,
        )

        since = self.mark()
        self.print_into(self.first, PROMPT_MARK)
        self.assertEqual(
            states(self.changes(self.first, since, 1, RULE_COMMAND_END)[0]), ["done", "error"], RULE_COMMAND_END
        )

    def test_the_watcher_is_told_every_change_with_the_whole_list(self) -> None:
        """A report, two sub-records in one write, a focus clear, a key clear and a command-end clear, in turn."""
        second = self.second_window()
        start = self.mark()
        self.print_into(self.first, report("working", app=APP))
        self.changes(self.first, start, 1, RULE_WATCHER_EVERY_CHANGE)

        since = self.mark()
        self.print_into(self.first, report("done", sub_id="turn"), report("error", sub_id="tool"))
        self.changes(self.first, since, 2, RULE_WATCHER_EVERY_CHANGE)

        since = self.mark()
        self.kitty.focus_window(self.first)
        self.changes(self.first, since, 1, RULE_WATCHER_EVERY_CHANGE)

        since = self.mark()
        self.print_into(self.first, report("done", sub_id="turn"))
        self.changes(self.first, since, 1, RULE_WATCHER_EVERY_CHANGE)

        self.changes(self.first, self.press_key(self.first), 1, RULE_WATCHER_EVERY_CHANGE)

        since = self.mark()
        self.print_into(self.first, PROMPT_MARK)
        self.changes(self.first, since, 1, RULE_WATCHER_EVERY_CHANGE)

        # The barrier in the second window ends the walk: every call for `first` before it is recorded.
        self.barrier_in(second)
        told = [held(records) for records in self.told(self.first, start)]
        expected = [
            [("", "working")],
            [("", "working"), ("turn", "done")],
            [("", "working"), ("tool", "error"), ("turn", "done")],
            [("", "working")],
            [("", "working"), ("turn", "done")],
            [("", "working")],
            [],
        ]
        self.assertEqual(
            told,
            expected,
            f"{RULE_WATCHER_EVERY_CHANGE}\nif a clear came early: {COMPOSITOR_FOCUS}\n{self.calls()[start:]}",
        )

    def test_an_identical_report_calls_the_watcher_zero_times(self) -> None:
        repeated = report("blocked", kind="permission", app=APP, msg=MSG, title=TITLE)
        since = self.mark()
        self.print_into(self.first, repeated)
        self.changes(self.first, since, 1, RULE_LISTED)

        since = self.mark()
        self.print_into(self.first, repeated, report("working", sub_id="barrier"))
        self.assert_told_through(
            self.first, since, "barrier", [[("", "blocked"), ("barrier", "working")]], RULE_IDENTICAL_REPORT
        )

    def test_closing_the_window_calls_on_close_and_leaves_no_record(self) -> None:
        second = self.second_window()
        since = self.mark()
        self.print_into(self.first, report("blocked", kind="permission", app=APP, msg=MSG))
        self.changes(self.first, since, 1, RULE_LISTED)

        since = self.mark()
        self.kitty.close_window(self.first)
        closed = wait_until(lambda: bool(self.calls_of("close", self.first, since)))
        self.assertTrue(closed, f"{RULE_CLOSE}\nthe watcher's on_close was never called: {self.calls()[since:]}")
        self.barrier_in(second)

        self.assertEqual(self.calls_of("program_status", self.first, since), [], RULE_CLOSE)
        self.assertIsNone(self.kitty.window(self.first), RULE_CLOSE)
        listed = {window["id"]: held(program_status(window)) for window in windows(self.kitty.ls())}
        self.assertEqual(listed, {second: [("", "working")]}, RULE_CLOSE)

    def test_kitty_answers_the_support_query_with_its_states_and_kinds(self) -> None:
        out = self.kitty.config_dir / "support-reply"
        payload = {"args": [sys.executable, str(PROBE), str(out)], "type": "window"}
        self.kitty.client.call(self.kitty.address, "launch", payload)
        self.assertTrue(
            wait_until(out.exists, 5.0), f"{RULE_SUPPORT_QUERY}\nthe query window never wrote kitty's reply"
        )
        self.assertEqual(out.read_bytes(), SUPPORT_REPLY, RULE_SUPPORT_QUERY)


class StandInSidebarTestCase(ProbedKittyTestCase):
    """A private kitty with the Workspaces alpha (not shown) and gamma (shown), a stand-in Sidebar and the probe.

    The test binds the Sidebar's end of the nudge channel itself, so it reads each row message the row step pushes.
    """

    alpha_window: int
    gamma_window: int
    receiver: RowReceiver
    message: bytes | None = None
    """The row message pushed last; None before the first."""

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(extra_watchers=(PROBE,)))
        self.addCleanup(self.assertLogClean, self.kitty)
        self.kitty.add_recipe(ALPHA, 1)
        self.kitty.add_recipe(GAMMA, 1)
        self.kitty.workspaces.switch_to(ALPHA)
        self.alpha_window = self.window_of(ALPHA)
        self.kitty.workspaces.switch_to(GAMMA)
        self.gamma_window = self.window_of(GAMMA)
        self.receiver = RowReceiver(os.getuid(), parent_pid(window_pid(self.kitty, self.alpha_window)))
        self.addCleanup(self.receiver.close)
        self.kitty.action("launch", *STAND_IN_SIDEBAR)

    def window_of(self, workspace: str) -> int:
        """The window of `workspace`'s one tab, once kitty opened it."""

        def found() -> int | None:
            return next((w["id"] for w in windows(self.kitty.ls()) if w["session_name"] == workspace), None)

        window_id = poll(found)
        if window_id is None:
            self.fail(f"{workspace} never opened a window")
        return window_id

    def latest(self) -> bytes | None:
        """The row message pushed last."""
        self.message = self.receiver.drain() or self.message
        return self.message

    def marks(self, message: bytes | None) -> dict[str, AgentMark | None]:
        """Each Workspace's mark in `message`, by name; {} before the first message."""
        return {} if message is None else {row.name: row.agent for row in decode_rows(message)}

    def assert_marked(self, expected: Mapping[str, AgentMark | None], rule: str) -> bytes:
        """Wait until the row message pushed last carries each Workspace of `expected` with its mark; that message."""

        def carries(message: bytes | None) -> bool:
            marks = self.marks(message)
            return all(name in marks and marks[name] == mark for name, mark in expected.items())

        def marked_message() -> bytes | None:
            message = self.latest()
            return message if carries(message) else None

        found = poll(marked_message)
        if found is None:
            self.fail(f"{rule}\nthe marks in the row message pushed last: {self.marks(self.message)}")
        return found


@skip_unless_live_workspaces
class SidebarDatagramTest(StandInSidebarTestCase):
    """A stand-in Sidebar reading the row messages the row step pushes for a report in alpha and its clear."""

    def test_a_printed_report_changes_the_sidebars_row_message_and_a_clear_changes_it_back(self) -> None:
        before = self.assert_marked({ALPHA: None}, "the row step never pushed the stand-in Sidebar alpha's row")
        self.kitty.send_text(f"printf '{report('blocked', kind='permission', app=APP, msg=MSG)}'\r", self.alpha_window)
        self.assert_marked({ALPHA: AgentMark(AgentState.BLOCKED, 1)}, RULE_ROW_MARK)
        self.kitty.send_text(f"printf '{report('clear')}'\r", self.alpha_window)
        after = self.assert_marked({ALPHA: None}, RULE_ROW_MARK_CLEARED)
        self.assertEqual(after, before, RULE_ROW_MARK_CLEARED)
