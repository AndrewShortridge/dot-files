"""Live: kitty drops Claude Code's own notifications by kitty.conf's `filter_notification` rule, still shows another
program's notification sent the same way, and lets the watcher's waiting notification through (Agent state; last run
against Claude Code 2.1.354).

LiveClaudeNotificationsTest (WORKSPACES_LIVE=1): a private kitty with this repo's watcher raising its waiting
notifications, kitty.conf's `filter_notification` lines, then SILENT_WAITING_NOTIFICATIONS. Its first window's shell
prints each notification with printf, so no Claude runs and no model is called. A Claude-shaped notification is the
OSC 99 Claude sends (`claude_osc99`): no application name, no type, no urgency, a title chunk held for the body chunk
that follows, then an untitled chunk carrying a focus action, which kitty drops unlogged. Claude titles it Claude Code,
or adds the session's title once the session has one (CLAUDE_TITLES); its body is this test's message here, so one the
rule let through would say it is a test. Claude asks kitty for no focus condition (no `o=`), so kitty filters it
whatever the focus. Another program's are the same bytes that are not Claude's (NOT_CLAUDES): another title, Claude's
title with an application name, and titles holding Claude Code that Claude never sends. Each is a real notification on
the desktop, its message marked as a test, and withdrawn (notification_probe) whatever happens, as is any Claude-shaped
one the rule failed to drop. The watcher's own comes from an Agent report in an OS window without focus; kitty.conf's
lines let it through to SILENT_WAITING_NOTIFICATIONS, which keeps it off the desktop.

ClaudeTurnNotificationsTest (CLAUDE_LIVE=1, apart from WORKSPACES_LIVE): each test runs one real Claude Code turn, a
model call on the user's Claude login, in a window of an OS window without focus, and asserts which notifications
kitty.conf's `filter_notification` lines let through: ours alone, Claude's own dropped. The private kitty raises our
waiting notifications and then filters every notification kitty.conf's lines let through (FILTER_ALL), and silences
the bell, so nothing reaches the desktop; kitty's log names the rule that dropped each. Claude runs as in
test_live_claude_turns.py (`launch_claude`: its auto-updater off, none of the calling agent's session variables), in
the same trusted folder, with Bash its only tool, so a turn costs little and its permission prompt is for a command
that is declined and never runs. Every assertion's message names the Claude behaviour it pins (CLAUDE_*).
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Final

from kitty_remote.live_testing import QUIET_S, LiveKittyTestCase, poll, settled, skip_unless_live, wait_until
from live_support import (
    CONF_NOTIFICATION_FILTERS,
    FILTER_ALL,
    OTHER_APP,
    PROMPT_OK,
    SILENT_WAITING_NOTIFICATIONS,
    Reported,
    assert_rules_valid,
    base64_text,
    conf_titles,
    dropped_by_conf,
    focus_another_os_window,
    held_notifications_of,
    notifications_dropped,
    print_escapes,
    print_report,
    private_kitty,
    program_status,
    reported,
    shown_notifications_of,
    skip_unless_live_workspaces,
    states,
    submit,
)
from test_live_claude_turns import (
    STEP_TIMEOUT_S,
    TRUST,
    TRUSTED_DIR,
    TURN_TIMEOUT_S,
    accept_trust_dialog,
    bash_prompt,
    launch_claude,
    wait_until_shown,
)

NO_APP: Final = ""
"""The application name of a notification that names none, as Claude's do."""
MESSAGE: Final = "TEST notification from a kitty-config live test (issue 24): ignore"
SESSION_TITLE: Final = "TEST session of a kitty-config live test"
CLAUDE_TITLES: Final = ("Claude Code", f"Claude Code · {SESSION_TITLE}")
"""Each title Claude puts on a notification of its own: before its session has a title, and once it has one."""
NOT_CLAUDES: Final = (
    (NO_APP, MESSAGE),
    (OTHER_APP, "Claude Code"),
    (NO_APP, "Claude Codex"),
    (NO_APP, "My Claude Code"),
)
"""(application name, title) of notifications sent the way Claude sends its own that are not Claude's: another title,
Claude's title from a program naming itself, and titles holding Claude Code that Claude never sends."""

_CLAUDE_SENDS_ITS_OWN: Final = (
    "Claude sends a notification of its own (OSC 99, no application name, no focus condition, titled Claude Code or "
    "'Claude Code · <session title>'), which kitty would show whatever the focus, and kitty.conf's "
    "filter_notification rules drop it, so the one notification that gets through is ours"
)
CLAUDE_PERMISSION_NOTIFICATION: Final = (
    f"Claude Code behaviour: a few seconds into a tool permission prompt, {_CLAUDE_SENDS_ITS_OWN}"
)
CLAUDE_IDLE_NOTIFICATION: Final = (
    f"Claude Code behaviour: about 60 s after a finished turn left alone, {_CLAUDE_SENDS_ITS_OWN}"
)
CLAUDE_PERMISSION_HOLDS_BLOCKED: Final = (
    "Claude Code behaviour: a Bash command Claude must ask for holds blocked, kind permission"
)
CLAUDE_PERMISSION_DECLINED: Final = (
    "Claude Code behaviour: Escape at a Bash permission prompt declines it: Claude reports idle and never runs the "
    "command"
)

PERMISSION_NOTIFICATION_S: Final = 30.0
"""How long into a permission prompt Claude may take to notify (2.1.354: about 6 s)."""
IDLE_NOTIFICATION_S: Final = 90.0
"""How long after a finished turn Claude may take to notify (2.1.354: about 60 s)."""
SETTLE_S: Final = 5.0
"""How long kitty must drop nothing more before the notifications of a step count as complete."""
ESCAPE: Final = "\x1b"
CONF: Final = ("enabled_layouts tall", *CONF_NOTIFICATION_FILTERS, FILTER_ALL)
"""tall puts Claude in a column beside the first window; nothing reaches the desktop."""


def claude_osc99(title: str, *, ident: int, app: str = NO_APP) -> str:
    """A notification titled `title` in printf's escapes, as Claude sends one: a title chunk (`d=0`), a body chunk of
    MESSAGE with the same identifier, then an untitled chunk carrying a focus action. An `app` goes on the title chunk
    as its application name (`f=`), which Claude never sends."""
    named = f"f={base64_text(app)}:" if app else ""
    title_chunk = rf"\033]99;i={ident}:{named}d=0:p=title;{title}\033\\"
    body_chunk = rf"\033]99;i={ident}:p=body;{MESSAGE}\033\\"
    return rf"{title_chunk}{body_chunk}\033]99;i={ident}:d=1:a=focus;\033\\"


def claude_shaped(title: str) -> bool:
    """Whether `title` is one Claude puts on a notification of its own: Claude Code, then the session's title if any."""
    titled = "Claude Code · "
    return title == "Claude Code" or (title.startswith(titled) and title != titled)


@skip_unless_live_workspaces
class LiveClaudeNotificationsTest(LiveKittyTestCase):
    def setUp(self) -> None:
        conf = (*CONF_NOTIFICATION_FILTERS, SILENT_WAITING_NOTIFICATIONS)
        self.kitty = self.enterContext(private_kitty(waiting_notifications=True, extra_conf=conf))
        self.addCleanup(self.assertLogClean, self.kitty)
        self.addCleanup(assert_rules_valid, self.kitty)
        # Run first: nothing stays on the desktop, a Claude-shaped one the rule let through included.
        self.addCleanup(held_notifications_of, self.kitty, OTHER_APP, then="close")
        self.addCleanup(held_notifications_of, self.kitty, NO_APP, then="close")
        (self.window,) = self.kitty.window_ids()

    def test_claudes_own_notifications_are_dropped(self) -> None:
        for ident, title in enumerate(CLAUDE_TITLES, 4074):
            print_escapes(self.kitty, self.window, claude_osc99(title, ident=ident))

        dropped = wait_until(lambda: len(dropped_by_conf(self.kitty)) >= len(CLAUDE_TITLES))
        self.assertTrue(dropped, f"kitty.conf's rules dropped not every Claude notification:\n{self.kitty.quiet_log()}")
        self.assertEqual(dropped_by_conf(self.kitty), list(CLAUDE_TITLES))
        self.assertEqual(settled(lambda: held_notifications_of(self.kitty, NO_APP), QUIET_S), [])

    def test_another_programs_notification_sent_the_same_way_still_appears(self) -> None:
        for ident, (app, title) in enumerate(NOT_CLAUDES, 9683):
            print_escapes(self.kitty, self.window, claude_osc99(title, ident=ident, app=app))

        for app in (NO_APP, OTHER_APP):
            titles = sorted(title for of_app, title in NOT_CLAUDES if of_app == app)
            found = shown_notifications_of(self.kitty, app, len(titles))
            shown = sorted((held["title"], held["body"]) for held in found)
            self.assertEqual(shown, [(title, MESSAGE) for title in titles], f"application name {app!r}")
        self.assertEqual(dropped_by_conf(self.kitty), [])

    def test_our_waiting_notification_is_let_through(self) -> None:
        _ = focus_another_os_window(self.kitty)
        print_report(self.kitty, self.window, "blocked", kind="permission", msg=MESSAGE)

        found = poll(lambda: notifications_dropped(self.kitty) or None)
        self.assertIsNotNone(found, f"the watcher raised no waiting notification:\n{self.kitty.quiet_log()}")
        ours = ("Agent blocked: permission", SILENT_WAITING_NOTIFICATIONS)
        self.assertEqual(settled(lambda: notifications_dropped(self.kitty), QUIET_S), [ours])


@skip_unless_live("CLAUDE_LIVE")
@unittest.skipUnless(shutil.which("claude") is not None, "needs claude on PATH, logged in")
class ClaudeTurnNotificationsTest(LiveKittyTestCase):
    """A private kitty raising our waiting notifications: Claude in OS window 1, beside its shell, at rest, while
    OS window 2 has the compositor's focus."""

    claude: int

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(waiting_notifications=True, extra_conf=CONF))
        self.addCleanup(self.assertLogClean, self.kitty)
        self.addCleanup(assert_rules_valid, self.kitty)
        self.claude = self.start_claude()
        _ = focus_another_os_window(self.kitty)

    def start_claude(self) -> int:
        """Claude in TRUSTED_DIR as the program of a new window beside the first, accepting its trust dialog if it
        shows, once it is ready for a prompt; its window."""
        TRUSTED_DIR.mkdir(exist_ok=True)
        claude = launch_claude(self.kitty, TRUSTED_DIR)
        if poll(lambda: self.reported(claude) or None, STEP_TIMEOUT_S, 0.1) == [TRUST]:
            accept_trust_dialog(self.kitty, claude)
        wait_until_shown(self.kitty, claude, "manual mode")
        return claude

    def reported(self, window_id: int) -> list[Reported]:
        """(state, kind, message) of each record kitty holds for window `window_id`; none once it is closed."""
        window = self.kitty.window(window_id)
        return [] if window is None else reported(program_status(window))

    def wait_until_held(self, state: str, behaviour: str) -> None:
        """Wait until kitty holds `state` alone for Claude's window; fails naming `behaviour`, with Claude's screen."""
        window = self.claude

        def held() -> bool:
            found = self.kitty.window(window)
            return found is not None and states(program_status(found)) == [state]

        if not wait_until(held, TURN_TIMEOUT_S):
            self.fail(
                f"{behaviour}\nClaude never held {state} alone: {self.reported(window)}\n"
                f"Claude's screen:\n{self.kitty.screen_text(window)}"
            )

    def dropped_once_claude_notified(self, since: int, timeout_s: float, behaviour: str) -> list[tuple[str, str]]:
        """(title, rule) of each notification dropped from `since`, once kitty.conf's rules have dropped one within
        `timeout_s` and kitty has dropped nothing more for SETTLE_S; fails naming `behaviour` if none came."""

        if not wait_until(lambda: bool(conf_titles(notifications_dropped(self.kitty)[since:])), timeout_s):
            self.fail(
                f"{behaviour}\nkitty.conf's rules dropped nothing within {timeout_s} s:\n{self.kitty.log.read_text()}"
            )
        return settled(lambda: notifications_dropped(self.kitty)[since:], SETTLE_S, SETTLE_S + timeout_s)

    def assert_ours_alone_let_through(self, dropped: list[tuple[str, str]], ours: str, behaviour: str) -> None:
        """Assert kitty.conf's lines let through one notification, ours titled `ours`, and dropped one of Claude's."""
        claudes = conf_titles(dropped)
        let_through = [(title, line) for title, line in dropped if line == FILTER_ALL]
        self.assertEqual(let_through, [(ours, FILTER_ALL)], f"{behaviour}\n{dropped}")
        self.assertEqual(len(claudes), 1, f"{behaviour}\n{dropped}")
        self.assertTrue(claude_shaped(claudes[0]), f"{behaviour}\n{dropped}")

    def test_a_permission_prompt_raises_one_notification_ours(self) -> None:
        touched = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="claude-permission-"))) / "touched"
        since = len(notifications_dropped(self.kitty))
        submit(self.kitty, self.claude, bash_prompt(f"touch {touched}"), TURN_TIMEOUT_S)
        self.wait_until_held("blocked", CLAUDE_PERMISSION_HOLDS_BLOCKED)
        kinds = [kind for _, kind, _ in self.reported(self.claude)]
        self.assertEqual(kinds, ["permission"], CLAUDE_PERMISSION_HOLDS_BLOCKED)

        dropped = self.dropped_once_claude_notified(since, PERMISSION_NOTIFICATION_S, CLAUDE_PERMISSION_NOTIFICATION)
        self.assert_ours_alone_let_through(dropped, "Agent blocked: permission", CLAUDE_PERMISSION_NOTIFICATION)

        self.kitty.send_text(ESCAPE, self.claude)
        self.wait_until_held("idle", CLAUDE_PERMISSION_DECLINED)
        self.assertFalse(touched.exists(), f"{CLAUDE_PERMISSION_DECLINED}\nClaude ran the command it was declined")

    def test_a_finished_turn_left_alone_raises_one_notification_ours(self) -> None:
        since = len(notifications_dropped(self.kitty))
        submit(self.kitty, self.claude, PROMPT_OK, TURN_TIMEOUT_S)
        self.wait_until_held("done", CLAUDE_IDLE_NOTIFICATION)

        dropped = self.dropped_once_claude_notified(since, IDLE_NOTIFICATION_S, CLAUDE_IDLE_NOTIFICATION)
        self.assert_ours_alone_let_through(dropped, "Agent done", CLAUDE_IDLE_NOTIFICATION)
