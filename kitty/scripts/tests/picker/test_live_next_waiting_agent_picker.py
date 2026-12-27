"""Live: the key-press budget of the Agent picker opened by Next waiting agent when nothing else waits, in a traced
private kitty with the Workspace watcher and the start-up warm-up, through the Picker kitten and the installed
kitty-picker.

The Command runs as `ctrl+space a` runs it (the kitten through `action`, which presses no key in the Target window),
from the only window, which holds the only Waiting agent: a `blocked` report printed from its shell (the private
kitty's `/bin/sh` marks no prompt, so it stays). The trace line's start is the kitten's handler, before the Command's
walk, so the budget covers the walk too. Needs the binary installed (`cargo install --path crates/kitty_picker --root
~/.local`) and runs only with PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os

from kitty_remote.live_testing import LiveKittyTestCase, poll, shows, skip_unless_live, wait_until
from live_support import WATCHER, print_report
from picker_live import (
    MS,
    RUNTIME_DIR,
    WARM_UP,
    TracedKitty,
    first_line,
    key_press_to_first_frame_us,
    open_kitten_asked,
)
from pickers.agents import TITLE
from pickers.launcher import BINARY, TRACE_LOG
from pickers.next_waiting_agent import NEXT_WAITING_AGENT


@skip_unless_live("PICKER_LIVE")
class LiveNextWaitingAgentPickerTraceTest(LiveKittyTestCase):
    """The first open after a traced kitty starts, from a window that is the only Waiting agent: within 16 ms from the
    key press to the first frame, bounded from above by the kitten action's remote-control request, sent before the
    action runs as a key press would be."""

    def setUp(self) -> None:
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")
        conf = (f"watcher {WARM_UP}", f"watcher {WATCHER}")
        self.kitty = self.enterContext(TracedKitty.private(conf, prefix="next-waiting-agent-trace-live-"))
        self.kitty.focus_os_window()

    def test_the_agent_picker_it_opens_is_within_the_key_press_budget(self) -> None:
        (target,) = self.kitty.window_ids()
        print_report(self.kitty, target, "blocked", kind="permission")
        picker, asked = open_kitten_asked(self, self.kitty, NEXT_WAITING_AGENT, TITLE)
        self.assertIsNotNone(poll(lambda: shows(self.kitty, picker, "blocked")), self.kitty.screen_text(picker))
        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {target}), self.kitty.window_ids())

        line = poll(lambda: first_line(self.kitty.config_dir / RUNTIME_DIR / TRACE_LOG))
        assert line is not None, "no trace line"
        to_first_frame = key_press_to_first_frame_us(line, asked)
        print(f"\nNext waiting agent's Agent picker: the kitten action sent to the first frame: {to_first_frame} µs")
        self.assertEqual((line["title"], line["end"], line["rows"]), (TITLE, "run", 1))
        self.assertLessEqual(to_first_frame, 16 * MS, "the key press to the first frame")
        self.assertLogClean(self.kitty)
