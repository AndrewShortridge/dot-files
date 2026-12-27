"""Live: a reload of kitty's config keeps the Agent table, so the Sidebar's marks survive it, pinned on a private kitty.

kitty reloads its config with its `load_config_file` action: ctrl+shift+f5, remote control's `load-config`, and on
its own each time kitty.conf is saved (`auto_reload_config`, on by default in kitty 0.51.1). The test reloads through
`load-config` with one harmless override, so it alone decides when the reload runs (saving kitty.conf would start
a second, automatic one), and reads kitty's effective config, which kitty writes again on each reload, to know the
reload ran.

kitty 0.51.1 runs each watcher file once in its process's life (`launch.load_watch_modules` keeps each run, by the
file's path), and every window keeps the watchers it was created with, so a reload runs neither the Workspace
watcher nor the probe again: the probe's one `load` pins that rule. The Agent table lives in a module of its own
(kitty_workspaces_agents), so it would outlive a second run of the watcher file too.

The row step pushes the Sidebar's row message only when the rows changed, and a reload that kept the Agent table
changes none, so after the reload the test sets the Sidebar's listening user var on its stand-in Sidebar: the row
step then pushes the rows again, read from the Agent table as the reload left it. The test binds the Sidebar's end
of the nudge channel itself and reads each pushed row message (test_live_program_status.StandInSidebarTestCase).
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import poll
from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.nudge import LISTENING_VAR
from kitty_workspaces_agents import AgentState
from live_support import ALPHA, GAMMA, held, report, skip_unless_live_workspaces
from test_live_program_status import APP, MSG, StandInSidebarTestCase

RULE_RELOAD_RAN: Final = "the config reload ran: kitty's effective config carries its override"
RULE_RELOAD_RUNS_NO_WATCHER: Final = (
    "kitty rule: a config reload runs no watcher file again; kitty ran the probe's file once, at start-up"
)
RULE_TABLE_SURVIVES: Final = (
    "a config reload keeps the Agent table: the Sidebar's row message pushed after it still carries the blocked "
    "Agent's mark, with no new report"
)
RULE_REPORT_AFTER: Final = (
    "after a config reload, a report from another window adds that Workspace's mark once and leaves the other mark be"
)
RULE_RELOAD_ONE_CALL: Final = (
    "kitty rule: after a config reload, a program status change still calls the watcher once, not once per load of "
    "the watcher file"
)
RULE_CLEAR_AFTER: Final = "after a config reload, a clear of the blocked record removes its Workspace's mark"
RELOAD_OVERRIDE: Final = "scrollback_lines=2001"
"""The option the reload sets: harmless, and absent from kitty.conf, so the effective config shows the reload ran."""
RELOADED: Final = "scrollback_lines 2001"
"""RELOAD_OVERRIDE as kitty writes it in its effective config."""
BLOCKED: Final = AgentMark(AgentState.BLOCKED, 1)


@skip_unless_live_workspaces
class ConfigReloadTest(StandInSidebarTestCase):
    """A stand-in Sidebar reading the row messages the row step pushes around a reload of kitty's config."""

    def print_report(self, window_id: int, state: str, *, sub_id: str = "") -> None:
        """Print omp's report of `state` from window `window_id`'s shell."""
        text = report(state, sub_id=sub_id, kind="permission" if state == "blocked" else "", app=APP, msg=MSG)
        self.kitty.send_text(f"printf '{text}'\r", window_id)

    def loads(self) -> int:
        """How many times kitty ran the probe's file as a watcher."""
        return len(self.calls_of("load", 0, 0))

    def effective_config(self) -> str:
        """kitty's effective config as it wrote it last, into its cache dir; '' before it wrote any."""
        written = sorted((self.kitty.config_dir / "cache" / "effective-config").glob("*"))
        return "".join(path.read_text() for path in written)

    def reload_config(self) -> None:
        """Reload kitty's config, as the `load_config_file` action does, setting RELOAD_OVERRIDE on top of it."""
        self.assertNotIn(RELOADED, self.effective_config(), RULE_RELOAD_RAN)
        payload = {"paths": [], "override": [RELOAD_OVERRIDE], "ignore_overrides": False}
        self.kitty.client.call(self.kitty.address, "load-config", payload)  # answers once the reload is done
        self.assertIn(RELOADED, self.effective_config(), RULE_RELOAD_RAN)

    def push_again(self) -> bytes:
        """The row message the row step pushes once a Sidebar says it listens: built after every earlier push."""
        _ = self.receiver.drain()
        sidebars = self.kitty.workspaces.sidebar_window_ids()
        self.assertEqual(len(sidebars), 1, "the stand-in Sidebar is the one Sidebar")
        payload = {"match": f"id:{sidebars[0]}", "var": [f"{LISTENING_VAR}=1"]}
        self.kitty.client.call(self.kitty.address, "set-user-vars", payload)
        pushed = poll(self.receiver.drain)
        if pushed is None:
            self.fail("the row step never pushed the rows again to a Sidebar that says it listens")
        self.message = pushed
        return pushed

    def test_after_a_config_reload_the_mark_stays_a_clear_removes_it_and_a_new_report_counts_once(self) -> None:
        self.assert_marked({ALPHA: None, GAMMA: None}, "the row step never pushed the stand-in Sidebar the rows")
        self.print_report(self.alpha_window, "blocked")
        self.assert_marked({ALPHA: BLOCKED, GAMMA: None}, "a blocked report never marked its Workspace's row")
        self.assertEqual(self.loads(), 1, "kitty ran the probe's file once, at start-up")

        self.reload_config()
        self.assertEqual(self.marks(self.push_again())[ALPHA], BLOCKED, RULE_TABLE_SURVIVES)
        self.assertEqual(self.loads(), 1, RULE_RELOAD_RUNS_NO_WATCHER)

        since = self.mark()
        self.print_report(self.gamma_window, "blocked")
        self.assert_marked({ALPHA: BLOCKED, GAMMA: BLOCKED}, RULE_REPORT_AFTER)
        # A barrier: every call kitty makes for the report comes before the barrier report's.
        self.print_report(self.gamma_window, "working", sub_id="barrier")
        barrier = [("", "blocked"), ("barrier", "working")]
        told = poll(
            lambda: found if barrier in (found := [held(r) for r in self.told(self.gamma_window, since)]) else None
        )
        self.assertEqual(told, [[("", "blocked")], barrier], RULE_RELOAD_ONE_CALL)
        self.assertEqual(self.loads(), 1, RULE_RELOAD_RUNS_NO_WATCHER)

        self.print_report(self.alpha_window, "clear")
        self.assert_marked({ALPHA: None, GAMMA: BLOCKED}, RULE_CLEAR_AFTER)
