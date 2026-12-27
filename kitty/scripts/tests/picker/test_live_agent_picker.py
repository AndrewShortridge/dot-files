"""Live Agent picker tests: the kitten, the launcher, the Workspace watcher's Agent table, kitty's own windows and
focus, the Workspaces port's switch and the installed kitty-picker in a private kitty set up for Workspaces
(scripts/tests/workspaces/live_support.py).

An Agent is made by printing an OSC 7501 report from a window's shell: the
private kitty's `/bin/sh` marks no prompt, so a `blocked` or `working` report
stays until the test ends. The picker opens as `ctrl+space shift+a` runs it
(the kitten through `action`, which presses no key in the Target window), over
the active window of the Workspace switched to last. A coding agent at rest is
a stand-in script named `omp`, run through its `python3` shebang the way a
real agent CLI runs through `bun` or `node`, which writes omp's own prompt
marks at rest (OSC 133 C then D) and sleeps. The picker closes on
focus loss, so kitty's OS window gets compositor focus first. Needs the binary
installed (`cargo install --path crates/kitty_picker --root ~/.local`) and
runs only with PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import re
from typing import Final

from kitty_remote.live_testing import (
    KittyInstance,
    LiveKittyTestCase,
    foreground,
    poll,
    screen_text_lines,
    shell_runs,
    shows,
    skip_unless_live,
    type_text,
    wait_until,
)
from live_support import ALPHA, BETA, WATCHER, print_report, program_status
from picker_live import (
    MARKER,
    MS,
    RUNTIME_DIR,
    WARM_UP,
    WINDOW_ROW,
    OpenWorkspacesCase,
    TracedKitty,
    first_line,
    key_press_to_first_frame_us,
    open_picker,
    open_picker_asked,
    window_rows,
)
from pickers.launcher import BINARY, TRACE_LOG

EMPTY: Final = "No matches"
"""What the Picker shows with no row."""
AGENT_AT_REST: Final = (
    "#!/usr/bin/env python3\n"
    "import sys, time\n"
    "sys.stdout.write('\\033]133;C\\007\\033]133;D;0\\007')\n"
    "sys.stdout.flush()\n"
    "time.sleep(600)\n"
)
"""A stand-in coding agent at rest: omp's own prompt marks, then nothing."""


def start_agent_at_rest(kitty: KittyInstance, window_id: int) -> None:
    """Write the stand-in coding agent at rest to `bin/omp` in `kitty`'s config dir, run it in window `window_id`'s
    shell, and wait until its foreground process runs it through its `python3` shebang."""
    agent = kitty.config_dir / "bin" / "omp"
    agent.parent.mkdir(exist_ok=True)
    agent.write_text(AGENT_AT_REST)
    agent.chmod(0o755)
    command, runs = str(agent), ["python3", str(agent)]
    if not shell_runs(kitty, window_id, command, runs):
        raise AssertionError(f"{command!r} never ran {runs}: {foreground(kitty, window_id)}")


@skip_unless_live("PICKER_LIVE")
class LiveAgentPickerTest(OpenWorkspacesCase):
    """A private kitty with a plain tab, then alpha and `beta proj` opened from their recipes, `beta proj` last."""

    recipes = (ALPHA, BETA)

    def test_agents_are_listed_most_urgent_first_with_durations_typing_a_state_filters_and_enter_goes_there(
        self,
    ) -> None:
        target = self.window_of(BETA)
        self.assertEqual(self.kitty.active_window(), target)
        alpha = self.window_of(ALPHA)
        print_report(self.kitty, target, "working")
        print_report(self.kitty, alpha, "blocked", kind="permission", msg="Allow tool: Bash")
        picker = open_picker(self, self.kitty, "agents")

        rows = window_rows(self.kitty, picker, 2)
        self.assertIn(f"{MARKER} {ALPHA} 1{WINDOW_ROW}", rows[0], "the blocked Agent is on top and selected")
        self.assertRegex(rows[0], r"\bblocked \d+s\b", "the state cell reads the state and how long it has been in it")
        self.assertNotIn("permission", rows[0], "the kind stays out of the row")
        # The message is cut to the box's width; the app, the window id and the full directory after it stay whole.
        footer = re.compile(rf"│  permission · Allow[^│]*  omp  window {alpha}  /[^ …]+ │")
        self.assertTrue(
            poll(lambda: any(footer.search(line) for line in screen_text_lines(self.kitty, picker) or []) or None),
            f"the footer says what the Agent wants: {screen_text_lines(self.kitty, picker)}",
        )
        self.assertGreaterEqual(rows[0].count(ALPHA), 2, f"its Workspace shows beside it: {rows[0]}")
        self.assertIn(f"{BETA} 1{WINDOW_ROW}", rows[1])
        self.assertRegex(rows[1], r"\bworking \d+s\b")

        type_text(self.kitty.address, "blocked")
        self.assertIn(ALPHA, window_rows(self.kitty, picker, 1)[0], "typing a state leaves its Agents")

        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertActive(ALPHA)
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == alpha), self.kitty.active_window())

        self.kitty.action("goto_session", "-1")
        self.assertActive(BETA)
        self.assertLogClean(self.kitty)

    def test_an_agent_whose_window_closed_while_the_picker_is_open_is_gone_in_kittys_error_window(self) -> None:
        alpha = self.window_of(ALPHA)
        print_report(self.kitty, alpha, "blocked", kind="permission")
        picker = open_picker(self, self.kitty, "agents")
        window_rows(self.kitty, picker, 1)
        self.kitty.close_window(alpha)
        self.assertTrue(wait_until(lambda: alpha not in self.kitty.window_ids()), "alpha's window stayed open")
        self.assertEnterShowsError(picker, f"window {alpha} is gone")

    def test_a_coding_agent_at_rest_is_listed_idle_last_with_no_duration_and_draws_no_mark(self) -> None:
        target = self.window_of(BETA)
        alpha = self.window_of(ALPHA)
        start_agent_at_rest(self.kitty, alpha)
        print_report(self.kitty, target, "blocked", kind="permission")
        picker = open_picker(self, self.kitty, "agents")

        rows = window_rows(self.kitty, picker, 2)
        self.assertIn(f"{BETA} 1{WINDOW_ROW}", rows[0], "the Agent holding a record comes first")
        self.assertRegex(rows[0], r"\bblocked \d+s\b")
        self.assertIn(f"{ALPHA} 1{WINDOW_ROW}", rows[1], "the coding agent at rest comes last")
        self.assertRegex(rows[1], r"\bidle\b", "a coding agent at rest reads idle")
        self.assertNotRegex(rows[1], r"\bidle \d", "with no duration")
        self.assertGreaterEqual(rows[1].count(ALPHA), 2, f"its Workspace shows beside it: {rows[1]}")

        type_text(self.kitty.address, "idle")
        self.assertIn(ALPHA, window_rows(self.kitty, picker, 1)[0], "typing idle leaves the coding agent at rest")
        # Fields the footer does not fill are spread across it; the directory stays whole.
        footer = re.compile(rf"│  omp +window {alpha}  /[^ …]+ +│")
        self.assertTrue(
            poll(lambda: any(footer.search(line) for line in screen_text_lines(self.kitty, picker) or []) or None),
            f"the footer names the coding agent: {screen_text_lines(self.kitty, picker)}",
        )
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")

        window = self.kitty.window(alpha)
        assert window is not None, f"window {alpha} is gone"
        self.assertEqual(program_status(window), [], "the lookup writes nothing kitty's tab bar or the Sidebar reads")
        self.assertLogClean(self.kitty)

    def test_a_coding_agent_exited_back_to_its_shell_and_another_program_are_not_listed(self) -> None:
        target = self.window_of(BETA)
        alpha = self.window_of(ALPHA)
        start_agent_at_rest(self.kitty, alpha)
        self.kitty.press("ctrl+c", alpha)
        self.assertTrue(
            wait_until(lambda: foreground(self.kitty, alpha) == [["/bin/sh"]]), foreground(self.kitty, alpha)
        )
        self.assertTrue(shell_runs(self.kitty, target, "sleep 600", ["sleep", "600"]), foreground(self.kitty, target))
        picker = open_picker(self, self.kitty, "agents")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, EMPTY)), self.kitty.screen_text(picker))
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertLogClean(self.kitty)

    def test_with_no_agent_the_picker_opens_on_its_empty_state(self) -> None:
        picker = open_picker(self, self.kitty, "agents")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, EMPTY)), self.kitty.screen_text(picker))
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertLogClean(self.kitty)


@skip_unless_live("PICKER_LIVE")
class LiveAgentPickerTraceTest(LiveKittyTestCase):
    """The key-press budget, met by the Agent picker as by the Command palette (test_live_picker.LiveTraceTest): the
    first open after a traced kitty with the Workspace watcher starts, over a window holding a `blocked` record.

    The 16 ms from the key press to the first frame is bounded from above by the kitten action's remote-control
    request, sent before the action runs as a key press would be."""

    def setUp(self) -> None:
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")
        conf = (f"watcher {WARM_UP}", f"watcher {WATCHER}")
        self.kitty = self.enterContext(TracedKitty.private(conf, prefix="agent-picker-trace-live-"))
        self.kitty.focus_os_window()

    def test_the_first_open_after_a_start_is_within_the_key_press_budget(self) -> None:
        (target,) = self.kitty.window_ids()
        print_report(self.kitty, target, "blocked", kind="permission")
        picker, asked = open_picker_asked(self, self.kitty, "agents")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, "blocked")), self.kitty.screen_text(picker))
        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {target}), self.kitty.window_ids())
        self.assertFirstOpenWithinBudget(asked, 1, "Agent picker")

    def test_the_first_open_with_a_coding_agent_at_rest_to_look_up_is_within_the_key_press_budget(self) -> None:
        (target,) = self.kitty.window_ids()
        self.kitty.action("launch")
        resting = self.kitty.opened_since({target})
        assert resting is not None, "no window opened"
        start_agent_at_rest(self.kitty, resting)
        print_report(self.kitty, target, "blocked", kind="permission")
        picker, asked = open_picker_asked(self, self.kitty, "agents")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, "idle")), self.kitty.screen_text(picker))
        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {target, resting}), self.kitty.window_ids())
        self.assertFirstOpenWithinBudget(asked, 2, "Agent picker, a coding agent at rest")

    def assertFirstOpenWithinBudget(self, asked: int, rows: int, label: str) -> None:
        """The first trace line is the Agent picker's run with `rows` rows, its first frame drawn within the key-press
        budget after the kitten action was sent at `asked`, the time printed after `label`; the log stays clean."""
        line = poll(lambda: first_line(self.kitty.config_dir / RUNTIME_DIR / TRACE_LOG))
        assert line is not None, "no trace line"
        to_first_frame = key_press_to_first_frame_us(line, asked)
        print(f"\n{label}: the kitten action sent to the first frame: {to_first_frame} µs")
        self.assertEqual((line["title"], line["end"], line["rows"]), ("Agent picker", "run", rows))
        self.assertLessEqual(to_first_frame, 16 * MS, "the key press to the first frame")
        self.assertLogClean(self.kitty)
