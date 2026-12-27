"""Live: what omp reports through a turn, pinned on private kitties (Agent state; last run against omp 19.8.9).

Each test runs a real omp turn in a window of a private kitty whose shell is /bin/sh (which prints no prompt marks
of its own), with program_status_probe.py as a watcher, and asserts what kitty then holds (`ls`) and what a watcher
is told, `on_cmd_startstop` included. Every assertion's message names the omp behaviour it pins (OMP_*), so an omp
upgrade that changes one fails here first and says which; the kitty rules beneath them are pinned by
test_live_program_status.py.

Opt-in with OMP_LIVE=1, apart from WORKSPACES_LIVE: each test makes a real model call on the user's omp login.
omp runs in a throwaway directory, saves no session, takes a per-run overlay that turns the ask tool on and its
self-update off, and gets none of the calling agent's own omp session variables; the private kitty runs kitty.conf's
`filter_notification` lines, which drop omp's own notifications (OMP_NOTIFICATIONS), then filters every other
notification, so nothing reaches the desktop. omp is the window's own program (`env` execs it), in a window
that is not active, so kitty's OS window gaining compositor focus never sees it.
"""

from __future__ import annotations

import os
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import binary, poll, settled, skip_unless_live, wait_until
from kitty_remote.tree import windows
from live_support import (
    COMPOSITOR_FOCUS,
    CONF_NOTIFICATION_FILTERS,
    DONE,
    FILTER_ALL,
    IDLE,
    PROBE,
    PROMPT_OK,
    WORKING,
    ProbedKittyTestCase,
    dropped_by_conf,
    private_kitty,
    program_status,
    reported,
    states,
    submit,
)
from program_status_probe import ProgramStatusRecord, RecordedCall, program_status_records

OMP_AT_START: Final = "omp behaviour: started with no prompt, omp reports idle once, before any turn"
OMP_TURN_ENDS: Final = "omp behaviour: a turn that ends by itself reports working, then done, and nothing else"
OMP_AT_REST: Final = (
    "omp behaviour: once its done is seen (kitty drops it when the window gains focus), omp at rest holds no record "
    "and reports nothing more"
)
OMP_ASK: Final = (
    "omp behaviour: a turn that stops at the ask tool reports working, blocked (kind question, the ask's question "
    "or title as message), working once answered, then done"
)
OMP_PERMISSION: Final = (
    "omp behaviour: a turn that stops at a tool permission prompt reports working, blocked (kind permission, "
    "message 'Allow tool: <tool> Command: <command>'), working once approved, then done"
)
OMP_NO_MARK_MID_TURN: Final = (
    "omp behaviour: in a kitty that answers its OSC 7501 support query, omp writes no prompt mark (OSC 133) while "
    "working or blocked, not even when it repaints, so no on_cmd_startstop comes and kitty drops no record mid-turn"
)
OMP_MARKS_AT_REST: Final = (
    "omp behaviour: at rest (done, error or idle) omp writes a user message's prompt marks (OSC 133 A B C D;0) as the "
    "message goes into history, and again for each such message on a repaint; kitty tells each as one "
    "on_cmd_startstop start and one end, and done survives them"
)
OMP_KILLED: Final = (
    "omp behaviour: killed as the window's own program, omp leaves kitty to close the window (on_close, cause "
    "program_exit), which tells no program status change and leaves no record"
)
RULE_ROOT_ONLY: Final = "omp behaviour: omp reports one root record (no sub-record id), with app omp and no progress"
OMP_NOTIFICATIONS: Final = (
    "omp behaviour: omp sends a notification of its own (OSC 99, application name omp, titled omp with no session) "
    "for a finished turn and for its ask tool waiting, and kitty.conf's filter_notification rules drop each"
)

TURN_TIMEOUT_S: Final = 120.0
"""How long a model turn, or omp's start-up, may take to reach the next state."""
SETTLE_S: Final = 1.0
"""How long kitty must tell nothing more before a step counts as complete; omp repaints within milliseconds."""
MODEL: Final = "anthropic/claude-sonnet-5"
"""A small, fast model on the user's login, so a turn costs little; change it here when it is retired."""
OVERLAY: Final = "ask:\n  enabled: true\nupdate:\n  auto: false\n"
"""omp's per-run config overlay: the ask tool is off in the user's config, and omp must not update itself mid-test."""
LEAKED_PREFIXES: Final = ("PI_", "OMP")
LEAKED_NAMES: Final = ("CI", "NO_COLOR", "CLAUDECODE")
"""The calling agent's own omp session leaks these into the private kitty; a nested omp would write into it."""
CONF: Final = ("enabled_layouts tall,vertical", *CONF_NOTIFICATION_FILTERS, FILTER_ALL)
"""tall puts omp in a half-width column beside the first window; vertical widens it, which makes omp repaint."""
SHELLS_BESIDE: Final = 2
"""Shell windows sharing omp's column: omp's window is short, so its start-up screen pushes a prompt into history.

omp writes a user message's prompt marks only once the message has gone into the terminal's history, never for the
rows it still draws on the screen.
"""

PROMPT_ASK: Final = "Use the ask tool once to ask me: yes or no? Then reply with my answer only."
PROMPT_PERMISSION: Final = "Run the shell command `true` with the bash tool, then reply with the single word ok."
PERMISSION_MSG: Final = "Allow tool: bash Command: true"


def omp_env_unset() -> list[str]:
    """`env` options unsetting each variable of the calling agent's omp session."""
    leaked = sorted(name for name in os.environ if name.startswith(LEAKED_PREFIXES) or name in LEAKED_NAMES)
    return [option for name in leaked for option in ("-u", name)]


@skip_unless_live("OMP_LIVE")
@unittest.skipUnless(shutil.which("omp") is not None, "needs omp on PATH, logged in")
class OmpTurnsTest(ProbedKittyTestCase):
    """A private kitty with the probe as a watcher: the active shell window `first`, and SHELLS_BESIDE shells beside it."""

    first: int
    cwd: Path

    def setUp(self) -> None:
        # Entered before the kitty, so it is removed after the kitty, and omp in it, have ended.
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="omp-turn-")))
        (self.cwd / "omp-overlay.yml").write_text(OVERLAY)
        self.kitty = self.enterContext(private_kitty(extra_watchers=(PROBE,), extra_conf=CONF))
        (self.first,) = self.kitty.window_ids()
        self.addCleanup(self.assertLogClean, self.kitty)
        for _ in range(SHELLS_BESIDE):
            self.launch([])

    def startstops(self, window_id: int, since: int, until: int | None = None) -> list[bool]:
        """`is_start` of each on_cmd_startstop call for window `window_id` from call `since` up to call `until`."""
        return [call["data"]["is_start"] is True for call in self.calls_of("cmd_startstop", window_id, since, until)]

    def assert_no_mark_mid_turn(self, window_id: int, since: int) -> None:
        """Assert no on_cmd_startstop came for window `window_id` from call `since` up to the change that told done.

        omp may write its marks once at rest, after done (OMP_MARKS_AT_REST): those are not mid-turn.
        """
        told_done = next(
            call
            for call in self.calls_of("program_status", window_id, since)
            if states(program_status_records(call)) == ["done"]
        )
        # The first call from `since` equal to it is that call: an earlier equal one would have been told_done.
        done = self.calls().index(told_done, since)
        self.assertEqual(
            self.startstops(window_id, since, done), [], f"{OMP_NO_MARK_MID_TURN}\n{self.calls()[since : done + 1]}"
        )

    def settled_calls(self, since: int) -> list[RecordedCall]:
        """Every call from `since`, once kitty has told nothing more for SETTLE_S."""
        return settled(lambda: self.calls()[since:], SETTLE_S, TURN_TIMEOUT_S)

    def launch(self, argv: list[str]) -> int:
        """Start `argv` (the shell if empty) in a new window beside `first`, which stays the active window; its id."""
        before = self.kitty.window_ids()
        payload = {"args": argv, "cwd": str(self.cwd), "type": "window", "location": "vsplit", "keep_focus": True}
        self.kitty.client.call(self.kitty.address, "launch", payload)
        opened = self.kitty.opened_since(before)
        if opened is None:
            self.fail(f"the window for {argv} never opened")
        self.assertEqual(self.kitty.active_window(), self.first, "a new window took focus, which sees its records")
        return opened

    def launch_omp(self, *flags: str, prompt: str | None = None) -> int:
        """Start omp as the program of a new window beside `first`, which stays the active window; its window id."""
        return self.launch(
            [
                "env",
                *omp_env_unset(),
                binary("omp"),
                "--no-session",
                "--no-extensions",
                "--no-skills",
                "--no-rules",
                "--no-lsp",
                "--thinking=off",
                f"--model={MODEL}",
                f"--config={self.cwd / 'omp-overlay.yml'}",
                *flags,
                *(() if prompt is None else (prompt,)),
            ]
        )

    def wait_until_held(
        self, window_id: int, state: str, since: int, behaviour: str
    ) -> list[list[ProgramStatusRecord]]:
        """The changes told for window `window_id` from call `since`, once the last one holds `state` alone.

        Fails naming `behaviour`, with omp's screen, if it does not within TURN_TIMEOUT_S.
        """

        def reached() -> list[list[ProgramStatusRecord]] | None:
            found = self.told(window_id, since)
            return found if found and states(found[-1]) == [state] else None

        found = poll(reached, TURN_TIMEOUT_S, 0.1)
        if found is None:
            self.fail(
                f"{behaviour}\nwindow {window_id} never held {state} alone within {TURN_TIMEOUT_S} s; every call: "
                f"{self.calls()[since:]}\nomp's screen:\n{self.kitty.screen_text(window_id)}"
            )
        for records in found:
            for record in records:
                self.assertEqual((record["id"], record["app"], record["progress"]), ("", "omp", None), RULE_ROOT_ONLY)
        return found

    def answer(self, window_id: int) -> None:
        """Enter in omp's dialog: it takes the choice under the cursor, the first one (Approve, Yes)."""
        self.kitty.send_text("\r", window_id)

    def assert_own_notifications_dropped(self, count: int) -> None:
        """Assert kitty.conf's rules dropped `count` notifications of omp's own so far (OMP_NOTIFICATIONS)."""
        dropped = wait_until(lambda: len(dropped_by_conf(self.kitty)) >= count, TURN_TIMEOUT_S)
        self.assertTrue(dropped, f"{OMP_NOTIFICATIONS}\nkitty's log:\n{self.kitty.quiet_log()}")
        self.assertEqual(settled(lambda: dropped_by_conf(self.kitty), SETTLE_S), ["omp"] * count, OMP_NOTIFICATIONS)

    def test_a_turn_that_ends_by_itself_leaves_done_until_the_window_is_seen(self) -> None:
        since = self.mark()
        omp = self.launch_omp()
        self.assertEqual(
            [reported(records) for records in self.wait_until_held(omp, "idle", since, OMP_AT_START)],
            [[IDLE]],
            OMP_AT_START,
        )

        since = self.mark()
        submit(self.kitty, omp, PROMPT_OK, TURN_TIMEOUT_S)
        self.wait_until_held(omp, "done", since, OMP_TURN_ENDS)
        self.settled_calls(since)
        self.assertEqual(
            [reported(records) for records in self.told(omp, since)],
            [[WORKING], [DONE]],
            f"{OMP_TURN_ENDS}\nif done went early: {COMPOSITOR_FOCUS}\n{self.calls()[since:]}",
        )
        self.assert_no_mark_mid_turn(omp, since)
        self.assertEqual(reported(self.listed(omp)), [DONE], OMP_TURN_ENDS)
        self.assert_own_notifications_dropped(1)

        since = self.mark()
        self.kitty.focus_window(omp)
        self.settled_calls(since)
        self.assertEqual(self.told(omp, since), [[]], f"{OMP_AT_REST}\n{self.calls()[since:]}")
        self.assertEqual(reported(self.listed(omp)), [], OMP_AT_REST)

    def test_a_turn_whose_prompt_scrolls_into_history_keeps_its_record(self) -> None:
        since = self.mark()
        omp = self.launch_omp()
        self.wait_until_held(omp, "idle", since, OMP_AT_START)
        count = self.kitty.size(omp)[1] + 20

        since = self.mark()
        submit(self.kitty, omp, f"reply with the numbers 1 to {count}, one per line, nothing else", TURN_TIMEOUT_S)
        self.wait_until_held(omp, "done", since, OMP_TURN_ENDS)
        self.settled_calls(since)
        screen = self.kitty.screen_text(omp)
        self.assertNotIn("1", [line.strip() for line in screen.splitlines()], f"the reply never scrolled:\n{screen}")
        self.assertEqual(
            [reported(records) for records in self.told(omp, since)],
            [[WORKING], [DONE]],
            f"{OMP_NO_MARK_MID_TURN}\n{self.calls()[since:]}",
        )
        self.assert_no_mark_mid_turn(omp, since)

    def test_a_turn_that_stops_at_the_ask_tool(self) -> None:
        since = self.mark()
        omp = self.launch_omp("--no-tools", "--tools=ask", prompt=PROMPT_ASK)
        self.wait_until_held(omp, "blocked", since, OMP_ASK)
        self.answer(omp)
        self.wait_until_held(omp, "done", since, OMP_ASK)
        self.settled_calls(since)

        told = [reported(records) for records in self.told(omp, since)]
        self.assertEqual(
            [[(state, kind) for state, kind, _ in records] for records in told],
            [[("working", None)], [("blocked", "question")], [("working", None)], [("done", None)]],
            f"{OMP_ASK}\n{self.calls()[since:]}",
        )
        self.assertNotEqual(told[1][0][2], "", OMP_ASK)
        self.assert_no_mark_mid_turn(omp, since)
        self.assert_own_notifications_dropped(2)

    def test_a_turn_that_stops_at_a_permission_prompt_stays_blocked_through_a_repaint(self) -> None:
        since = self.mark()
        omp = self.launch_omp("--no-tools", "--tools=bash", "--approval-mode=always-ask", prompt=PROMPT_PERMISSION)
        blocked = ("blocked", "permission", PERMISSION_MSG)
        self.assertEqual(
            [reported(records) for records in self.wait_until_held(omp, "blocked", since, OMP_PERMISSION)],
            [[WORKING], [blocked]],
            OMP_PERMISSION,
        )

        repaint = self.mark()
        self.relayout("vertical", omp)
        self.settled_calls(repaint)
        self.assertEqual(self.startstops(omp, repaint), [], f"{OMP_NO_MARK_MID_TURN}\n{self.calls()[repaint:]}")
        self.assertEqual(self.told(omp, repaint), [], f"{OMP_NO_MARK_MID_TURN}\n{self.calls()[repaint:]}")
        self.assertEqual(reported(self.listed(omp)), [blocked], OMP_NO_MARK_MID_TURN)

        self.answer(omp)
        self.wait_until_held(omp, "done", since, OMP_PERMISSION)
        self.settled_calls(since)
        self.assertEqual(
            [reported(records) for records in self.told(omp, since)],
            [[WORKING], [blocked], [WORKING], [DONE]],
            f"{OMP_PERMISSION}\n{self.calls()[since:]}",
        )
        self.assert_no_mark_mid_turn(omp, since)

        repaint = self.mark()
        self.relayout("tall", omp)
        self.settled_calls(repaint)
        self.assertEqual(self.startstops(omp, repaint), [True, False], f"{OMP_MARKS_AT_REST}\n{self.calls()[repaint:]}")
        self.assertEqual(self.told(omp, repaint), [], OMP_MARKS_AT_REST)
        self.assertEqual(reported(self.listed(omp)), [DONE], OMP_MARKS_AT_REST)

    def test_omp_killed_as_the_windows_own_program_leaves_no_record(self) -> None:
        since = self.mark()
        omp = self.launch_omp("--no-tools", "--tools=bash", "--approval-mode=always-ask", prompt=PROMPT_PERMISSION)
        self.wait_until_held(omp, "blocked", since, OMP_PERMISSION)
        window = self.kitty.window(omp)
        if window is None:
            self.fail("omp's window closed before omp was killed")
        pid = window["pid"]
        self.assertEqual(Path(f"/proc/{pid}/comm").read_text().strip(), "omp", "omp is not the window's own program")

        since = self.mark()
        os.kill(pid, signal.SIGKILL)
        closed = wait_until(lambda: bool(self.calls_of("close", omp, since)))
        self.assertTrue(closed, f"{OMP_KILLED}\nthe watcher's on_close was never called: {self.calls()[since:]}")
        self.settled_calls(since)
        (close,) = self.calls_of("close", omp, since)
        self.assertEqual(close["data"]["cause"], "program_exit", OMP_KILLED)
        self.assertEqual(self.told(omp, since), [], f"{OMP_KILLED}\n{self.calls()[since:]}")
        self.assertIsNone(self.kitty.window(omp), OMP_KILLED)
        records = [program_status(each) for each in windows(self.kitty.ls())]
        self.assertEqual(records, [[]] * (1 + SHELLS_BESIDE), OMP_KILLED)
