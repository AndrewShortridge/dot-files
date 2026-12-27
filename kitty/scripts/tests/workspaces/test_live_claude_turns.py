"""Live: what Claude Code reports through a turn, pinned on private kitties (Agent state; last run against 2.1.354).

Each test starts a real Claude Code TUI in a window of a private kitty whose shell is /bin/sh (which prints no
prompt marks of its own), with program_status_probe.py as a watcher, and asserts what kitty then holds (`ls`) and
what a watcher is told, `on_cmd_startstop` included. Every assertion's message names the Claude behaviour it pins
(CLAUDE_*), so a Claude upgrade that changes one fails here first and says which; the kitty rules beneath them are
pinned by test_live_program_status.py.

Two tests pin what Claude reports at its folder trust dialog, at rest and when it quits, with no prompt submitted;
the other two submit a prompt, so each makes a real model call on the user's Claude login: a turn that ends by
itself, and one that stops at a Bash permission prompt (issue 03,
.scratch/archive/agent-state/issues/03-claude-code-reports-through-a-turn.md).

Opt-in with CLAUDE_LIVE=1, apart from WORKSPACES_LIVE: each test runs the user's Claude Code, which writes its own
bookkeeping under ~/.claude and ~/.claude.json, and the turn tests make model calls. Claude runs with its
auto-updater off (DISABLE_AUTOUPDATER=1) and none of the calling agent's own session variables (CLAUDECODE makes
Claude refuse to start); the private kitty filters every notification and silences the bell, so Claude raises
nothing on the desktop. Claude is the window's own program (`env` execs it), in a window that is not active, so
kitty's OS window gaining compositor focus never sees it. Claude exits on the hang-up when its kitty ends, so a test
that fails leaves no Claude running.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import KittyInstance, binary, poll, settled, skip_unless_live, wait_until
from live_support import (
    COMPOSITOR_FOCUS,
    DONE,
    FILTER_ALL,
    IDLE,
    PROBE,
    PROMPT_OK,
    WORKING,
    ProbedKittyTestCase,
    Reported,
    private_kitty,
    reported,
    states,
    submit,
)
from program_status_probe import ProgramStatusRecord, RecordedCall

CLAUDE_TRUST_DIALOG: Final = (
    "Claude Code behaviour: started in a folder it does not trust yet, Claude reports blocked (kind permission, "
    "message 'trust this folder') at its folder trust dialog, before any turn"
)
CLAUDE_DECLINED: Final = (
    "Claude Code behaviour: declined at its trust dialog, Claude clears its record (state=clear), then exits, so "
    "kitty closes the window (on_close, cause program_exit)"
)
CLAUDE_TRUSTED: Final = (
    "Claude Code behaviour: trusted at its trust dialog, Claude clears its record (state=clear), then reports idle"
)
CLAUDE_AT_START: Final = "Claude Code behaviour: started in a trusted folder with no prompt, Claude reports idle once"
CLAUDE_IDLE_SEEN: Final = (
    "Claude Code behaviour: Claude's idle survives the window gaining focus (kitty clears only done and error "
    "there), and Claude reports nothing on focus-in"
)
CLAUDE_QUITS: Final = (
    "Claude Code behaviour: quit at rest with ctrl+c twice, Claude clears its record (state=clear), then exits, so "
    "kitty closes the window (on_close, cause program_exit)"
)
CLAUDE_TURN_ENDS: Final = (
    "Claude Code behaviour: a turn that ends by itself reports working, then done, and nothing else"
)
CLAUDE_HOLDS_DONE: Final = (
    "Claude Code behaviour: at rest after a turn Claude holds done and never follows it with idle, so done stays "
    "until the window is seen"
)
CLAUDE_AT_REST: Final = (
    "Claude Code behaviour: once its done is seen (kitty drops it when the window gains focus), Claude at rest "
    "holds no record and reports nothing more"
)
CLAUDE_PERMISSION: Final = (
    "Claude Code behaviour: a turn that stops at a Bash permission prompt reports working, blocked (kind "
    "permission, message 'approve Bash: <command>'), working once approved (Enter takes '1. Yes'), then done"
)
CLAUDE_EXITS: Final = (
    "Claude Code behaviour: quit with ctrl+c twice while it holds no record, Claude exits and kitty tells no program "
    "status change, then closes the window (on_close, cause program_exit)"
)
CLAUDE_NO_MARK: Final = (
    "Claude Code behaviour: Claude writes no prompt mark (OSC 133) at all: not at its trust dialog, through a turn, "
    "while blocked, on a repaint, at rest or when it quits, so no on_cmd_startstop comes and kitty drops no record "
    "mid-turn"
)
RULE_ROOT_ONLY: Final = (
    "Claude Code behaviour: Claude reports one root record (no sub-record id), with app claude-code and no progress"
)

STEP_TIMEOUT_S: Final = 60.0
"""How long a step of Claude's TUI may take: its first report after launch, a text to show on its screen, kitty to
settle, its window to close."""
TURN_TIMEOUT_S: Final = 120.0
"""How long Claude may take to hold the next state (`wait_until_held`): a model turn, or its start-up to idle; also
bounds typing a prompt and the wait at rest."""
REST_S: Final = 10.0
"""How long Claude must report nothing after done for done to count as what it holds at rest."""
SETTLE_S: Final = 2.0
"""How long kitty must tell nothing more before a step counts as complete; Claude reports within a second."""
TRUSTED_DIR: Final = Path(tempfile.gettempdir()) / "kitty-claude-turns"
"""The folder Claude runs in once trusted: the same path every run, so Claude's trust list gains one entry only.

The first run on a machine finds it untrusted and accepts the trust dialog for it (CLAUDE_TRUSTED).
"""
LEAKED_PREFIXES: Final = ("PI_", "OMP", "CLAUDE")
LEAKED_NAMES: Final = ("CI", "NO_COLOR")
"""The calling agent's own session leaks these into the private kitty; CLAUDECODE makes a nested Claude refuse."""
CONF: Final = ("enabled_layouts tall,vertical", FILTER_ALL)
"""tall puts Claude in a column beside the first window, vertical widens it, which makes Claude repaint; Claude's
notifications stay off the desktop."""

DOWN: Final = "\x1b[B"
ENTER: Final = "\r"
CTRL_C: Final = "\x03"

TRUST: Final = ("blocked", "permission", "trust this folder")


def claude_argv() -> list[str]:
    """Claude Code under `env`, which execs it with its auto-updater off and the calling agent's variables unset."""
    leaked = sorted(name for name in os.environ if name.startswith(LEAKED_PREFIXES) or name in LEAKED_NAMES)
    unset = [option for name in leaked for option in ("-u", name)]
    return ["env", *unset, "DISABLE_AUTOUPDATER=1", binary("claude"), "--permission-mode", "manual", "--tools", "Bash"]


def bash_prompt(command: str) -> str:
    """A prompt asking Claude to run `command` with its Bash tool, which Claude in manual mode asks permission for."""
    return f"Run the shell command `{command}` with the Bash tool, then reply with the single word ok."


def launch_claude(kitty: KittyInstance, cwd: Path) -> int:
    """Start Claude in `cwd` as the program of a new window beside the active one, launched to keep the focus there;
    its id. Fails the test if the window never opens."""
    before = kitty.window_ids()
    payload = {"args": claude_argv(), "cwd": str(cwd), "type": "window", "location": "vsplit", "keep_focus": True}
    kitty.client.call(kitty.address, "launch", payload)
    opened = kitty.opened_since(before)
    if opened is None:
        raise AssertionError("Claude's window never opened")
    return opened


def wait_until_shown(kitty: KittyInstance, window_id: int, text: str) -> None:
    """Wait until Claude's screen in window `window_id` shows `text`; fails the test, with the screen, if it does not
    within STEP_TIMEOUT_S."""
    if not wait_until(lambda: text in kitty.screen_text(window_id), STEP_TIMEOUT_S):
        raise AssertionError(f"Claude never showed {text!r}:\n{kitty.screen_text(window_id)}")


def accept_trust_dialog(kitty: KittyInstance, window_id: int) -> None:
    """Accept Claude's folder trust dialog in window `window_id`: move its cursor to Yes, then press Enter."""
    wait_until_shown(kitty, window_id, "Yes, I trust this folder")
    kitty.send_text(DOWN, window_id)
    wait_until_shown(kitty, window_id, "❯ Yes, I trust this folder")
    kitty.send_text(ENTER, window_id)


@skip_unless_live("CLAUDE_LIVE")
@unittest.skipUnless(shutil.which("claude") is not None, "needs claude on PATH")
class ClaudeTurnsTest(ProbedKittyTestCase):
    """A private kitty with the probe as a watcher: the active shell window `first`."""

    first: int

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(extra_watchers=(PROBE,), extra_conf=CONF))
        (self.first,) = self.kitty.window_ids()
        self.addCleanup(self.assertLogClean, self.kitty)

    def settled_calls(self, since: int) -> list[RecordedCall]:
        """Every call from `since`, once kitty has told nothing more for SETTLE_S."""
        return settled(lambda: self.calls()[since:], SETTLE_S, STEP_TIMEOUT_S)

    def launch_beside_first(self, cwd: Path) -> int:
        """Start Claude in `cwd` as the program of a new window beside `first`, which stays the active window; its id."""
        opened = launch_claude(self.kitty, cwd)
        self.assertEqual(self.kitty.active_window(), self.first, "Claude's window took focus, which sees its records")
        return opened

    def wait_until_held(
        self, window_id: int, state: str, since: int, behaviour: str
    ) -> list[list[ProgramStatusRecord]]:
        """The changes told for window `window_id` from call `since`, once the last one holds `state` alone.

        Fails naming `behaviour`, with Claude's screen, if it does not within TURN_TIMEOUT_S.
        """

        def reached() -> list[list[ProgramStatusRecord]] | None:
            found = self.told(window_id, since)
            return found if found and states(found[-1]) == [state] else None

        found = poll(reached, TURN_TIMEOUT_S, 0.1)
        if found is None:
            self.fail(
                f"{behaviour}\nwindow {window_id} never held {state} alone within {TURN_TIMEOUT_S} s; every call: "
                f"{self.calls()[since:]}\nClaude's screen:\n{self.kitty.screen_text(window_id)}"
            )
        for records in found:
            for record in records:
                self.assertEqual(
                    (record["id"], record["app"], record["progress"]), ("", "claude-code", None), RULE_ROOT_ONLY
                )
        return found

    def wait_until_closed(self, window_id: int, since: int, behaviour: str) -> None:
        """Wait until kitty tells on_close for window `window_id` from call `since`, and assert its cause."""
        closed = wait_until(lambda: bool(self.calls_of("close", window_id, since)), STEP_TIMEOUT_S)
        self.assertTrue(closed, f"{behaviour}\nthe watcher's on_close was never called: {self.calls()[since:]}")
        self.settled_calls(since)
        (close,) = self.calls_of("close", window_id, since)
        self.assertEqual(close["data"]["cause"], "program_exit", behaviour)
        self.assertIsNone(self.kitty.window(window_id), behaviour)

    def assert_no_mark(self, window_id: int, since: int) -> None:
        """Assert no on_cmd_startstop came for window `window_id` from call `since`."""
        self.assertEqual(
            self.calls_of("cmd_startstop", window_id, since), [], f"{CLAUDE_NO_MARK}\n{self.calls()[since:]}"
        )

    def assert_repaint_tells_nothing(self, window_id: int, layout: str, kept: Reported, behaviour: str) -> None:
        """Repaint Claude by switching to `layout`: kitty tells nothing for it and still lists `kept` (`behaviour`)."""
        repaint = self.mark()
        self.relayout(layout, window_id)
        self.settled_calls(repaint)
        self.assert_no_mark(window_id, repaint)
        self.assertEqual(self.told(window_id, repaint), [], f"{CLAUDE_NO_MARK}\n{self.calls()[repaint:]}")
        self.assertEqual(reported(self.listed(window_id)), [kept], behaviour)

    def start_trusted(self) -> tuple[int, list[list[Reported]]]:
        """Claude in TRUSTED_DIR, held at idle, accepting its trust dialog if it shows; its window, and what was told."""
        TRUSTED_DIR.mkdir(exist_ok=True)
        since = self.mark()
        claude = self.launch_beside_first(TRUSTED_DIR)
        poll(lambda: self.told(claude, since) or None, STEP_TIMEOUT_S, 0.1)
        if [reported(records) for records in self.told(claude, since)] == [[TRUST]]:
            accept_trust_dialog(self.kitty, claude)
        self.wait_until_held(claude, "idle", since, CLAUDE_AT_START)
        self.settled_calls(since)
        self.assert_no_mark(claude, since)
        return claude, [reported(records) for records in self.told(claude, since)]

    def quit_claude(self, window_id: int, told: list[list[Reported]], behaviour: str) -> None:
        """Quit Claude with ctrl+c twice, wait until kitty closes its window, and assert kitty told `told` for it on
        the way and no prompt mark. A window that does not close as Claude exits, or other changes told, fail naming
        `behaviour`; Claude's quit hint never shown, or a prompt mark (CLAUDE_NO_MARK), fail with their own message."""
        since = self.mark()
        self.kitty.send_text(CTRL_C, window_id)
        wait_until_shown(self.kitty, window_id, "again to exit")
        self.kitty.send_text(CTRL_C, window_id)
        self.wait_until_closed(window_id, since, behaviour)
        self.assertEqual(
            [reported(records) for records in self.told(window_id, since)],
            told,
            f"{behaviour}\n{self.calls()[since:]}",
        )
        self.assert_no_mark(window_id, since)

    def test_in_an_untrusted_folder_claude_waits_blocked_at_the_trust_dialog_until_declined(self) -> None:
        untrusted = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="claude-untrusted-")))
        since = self.mark()
        claude = self.launch_beside_first(untrusted)
        self.assertEqual(
            [reported(records) for records in self.wait_until_held(claude, "blocked", since, CLAUDE_TRUST_DIALOG)],
            [[TRUST]],
            f"{CLAUDE_TRUST_DIALOG}\nif blocked went early: {COMPOSITOR_FOCUS}",
        )
        self.settled_calls(since)
        self.assertEqual(reported(self.listed(claude)), [TRUST], CLAUDE_TRUST_DIALOG)

        decline = self.mark()
        wait_until_shown(self.kitty, claude, "❯ No, exit")
        self.kitty.send_text(ENTER, claude)
        self.wait_until_closed(claude, decline, CLAUDE_DECLINED)
        self.assertEqual(self.told(claude, decline), [[]], f"{CLAUDE_DECLINED}\n{self.calls()[decline:]}")
        self.assert_no_mark(claude, since)

    def test_in_a_trusted_folder_claude_holds_idle_at_rest_and_clears_it_when_it_quits(self) -> None:
        claude, told = self.start_trusted()
        expected = [[TRUST], [], [IDLE]] if told[:1] == [[TRUST]] else [[IDLE]]
        behaviour = CLAUDE_TRUSTED if told[:1] == [[TRUST]] else CLAUDE_AT_START
        self.assertEqual(told, expected, behaviour)
        self.assertEqual(reported(self.listed(claude)), [IDLE], behaviour)

        seen = self.mark()
        self.kitty.focus_window(claude)
        self.settled_calls(seen)
        self.assertEqual(self.told(claude, seen), [], f"{CLAUDE_IDLE_SEEN}\n{self.calls()[seen:]}")
        self.assertEqual(reported(self.listed(claude)), [IDLE], CLAUDE_IDLE_SEEN)
        self.assert_no_mark(claude, seen)
        self.quit_claude(claude, [[]], CLAUDE_QUITS)

    def test_a_turn_that_ends_by_itself_leaves_done_until_the_window_is_seen(self) -> None:
        claude, _ = self.start_trusted()

        since = self.mark()
        submit(self.kitty, claude, PROMPT_OK, TURN_TIMEOUT_S)
        self.wait_until_held(claude, "done", since, CLAUDE_TURN_ENDS)
        self.settled_calls(since)
        self.assertEqual(
            [reported(records) for records in self.told(claude, since)],
            [[WORKING], [DONE]],
            f"{CLAUDE_TURN_ENDS}\nif done went early: {COMPOSITOR_FOCUS}\n{self.calls()[since:]}",
        )
        held = settled(lambda: self.told(claude, since), REST_S, TURN_TIMEOUT_S)
        self.assertEqual(len(held), 2, f"{CLAUDE_HOLDS_DONE}\n{self.calls()[since:]}")
        self.assertEqual(reported(self.listed(claude)), [DONE], CLAUDE_HOLDS_DONE)
        self.assert_no_mark(claude, since)

        seen = self.mark()
        self.kitty.focus_window(claude)
        self.settled_calls(seen)
        self.assertEqual(self.told(claude, seen), [[]], f"{CLAUDE_AT_REST}\n{self.calls()[seen:]}")
        self.assertEqual(reported(self.listed(claude)), [], CLAUDE_AT_REST)
        self.quit_claude(claude, [], CLAUDE_EXITS)

    def test_a_turn_that_stops_at_a_bash_permission_prompt_stays_blocked_through_a_repaint(self) -> None:
        touched = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="claude-permission-"))) / "touched"
        command = f"touch {touched}"
        blocked = ("blocked", "permission", f"approve Bash: {command}")
        claude, _ = self.start_trusted()

        since = self.mark()
        submit(self.kitty, claude, bash_prompt(command), TURN_TIMEOUT_S)
        self.assertEqual(
            [reported(records) for records in self.wait_until_held(claude, "blocked", since, CLAUDE_PERMISSION)],
            [[WORKING], [blocked]],
            f"{CLAUDE_PERMISSION}\n{self.calls()[since:]}",
        )
        wait_until_shown(self.kitty, claude, "Do you want to proceed?")
        self.assert_repaint_tells_nothing(claude, "vertical", blocked, CLAUDE_NO_MARK)

        wait_until_shown(self.kitty, claude, "❯ 1. Yes")
        self.kitty.send_text(ENTER, claude)
        self.wait_until_held(claude, "done", since, CLAUDE_PERMISSION)
        self.settled_calls(since)
        self.assertEqual(
            [reported(records) for records in self.told(claude, since)],
            [[WORKING], [blocked], [WORKING], [DONE]],
            f"{CLAUDE_PERMISSION}\n{self.calls()[since:]}",
        )
        self.assertTrue(touched.exists(), f"{CLAUDE_PERMISSION}\nthe approved command never ran")
        self.assert_no_mark(claude, since)

        self.assert_repaint_tells_nothing(claude, "tall", DONE, CLAUDE_HOLDS_DONE)
        self.quit_claude(claude, [[]], CLAUDE_QUITS)
