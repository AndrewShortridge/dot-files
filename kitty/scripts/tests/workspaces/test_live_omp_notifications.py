"""Live: kitty drops omp's own notifications by kitty.conf's `filter_notification` rule, and still shows another
program's notification sent the same way (Agent state; omp-shaped as omp 19.8.6 sends them).

A private kitty with this repo's watcher and kitty.conf's `filter_notification` lines; its first window's shell
prints each notification with printf, so no omp runs and no model is called. An omp-shaped notification is the
OSC 99 omp sends (`osc99`): application name omp, its type (OMP_SHAPES), a focus action, normal urgency on the ask
alone, a title chunk held for the body chunk that follows. omp titles it omp or with the session's name; its body is
this test's message here, so one the rule let through would say it is a test. omp asks kitty for no focus condition
(no `o=`), so kitty filters it whatever the focus, and the OS window's focus plays no part. Another program's is the
same bytes with another application name: one real notification on the desktop, its message marked as a test, and
withdrawn (notification_probe) whatever happens, as is any omp-shaped one the rule failed to drop.
"""

from __future__ import annotations

from typing import Final

from kitty_remote.live_testing import QUIET_S, LiveKittyTestCase, settled, wait_until
from live_support import (
    CONF_NOTIFICATION_FILTERS,
    OTHER_APP,
    assert_rules_valid,
    base64_text,
    dropped_by_conf,
    held_notifications_of,
    print_escapes,
    private_kitty,
    shown_notifications_of,
    skip_unless_live_workspaces,
)

OMP_APP: Final = "omp"
"""The application name omp puts on each notification of its own."""
MESSAGE: Final = "TEST notification from a kitty-config live test (issue 23): ignore"
SESSION_TITLE: Final = "TEST session of a kitty-config live test"
"""A session's name, which omp titles a finished turn or an error with once the session has one."""
OMP_SHAPES: Final = (("completion", OMP_APP, ""), ("ask", OMP_APP, "1"), ("error", SESSION_TITLE, ""))
"""(type, title, urgency) of each notification omp sends: a finished turn, its ask tool waiting, an error."""


def osc99(app: str, kind: str, title: str, *, ident: str, urgency: str = "") -> str:
    """A notification of type `kind` from application `app` in printf's escapes, as omp sends one: a title chunk
    (`d=0`) carrying the metadata, then a body chunk of MESSAGE with the same identifier."""
    meta = [
        f"i={ident}",
        f"f={base64_text(app)}",
        "a=focus",
        *((f"u={urgency}",) if urgency else ()),
        f"t={base64_text(kind)}",
    ]
    title_chunk = rf"\033]99;{':'.join(meta)}:d=0;{title}\033\\"
    return rf"{title_chunk}\033]99;i={ident}:p=body;{MESSAGE}\033\\"


@skip_unless_live_workspaces
class LiveOmpNotificationsTest(LiveKittyTestCase):
    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(extra_conf=CONF_NOTIFICATION_FILTERS))
        self.addCleanup(self.assertLogClean, self.kitty)
        self.addCleanup(assert_rules_valid, self.kitty)
        # Run first: nothing stays on the desktop, an omp-shaped one the rule let through included.
        self.addCleanup(held_notifications_of, self.kitty, OTHER_APP, then="close")
        self.addCleanup(held_notifications_of, self.kitty, OMP_APP, then="close")
        (self.window,) = self.kitty.window_ids()

    def test_omps_own_notifications_are_dropped(self) -> None:
        for number, (kind, title, urgency) in enumerate(OMP_SHAPES, 1):
            notification = osc99(OMP_APP, kind, title, ident=f"omp-7e57da7a-{number}", urgency=urgency)
            print_escapes(self.kitty, self.window, notification)
        titles = [title for _, title, _ in OMP_SHAPES]

        dropped = wait_until(lambda: len(dropped_by_conf(self.kitty)) >= len(titles))
        self.assertTrue(dropped, f"kitty.conf's rules dropped not every omp notification:\n{self.kitty.quiet_log()}")
        self.assertEqual(dropped_by_conf(self.kitty), titles)
        self.assertEqual(settled(lambda: held_notifications_of(self.kitty, OMP_APP), QUIET_S), [])

    def test_another_programs_notification_sent_the_same_way_still_appears(self) -> None:
        print_escapes(self.kitty, self.window, osc99(OTHER_APP, "completion", MESSAGE, ident="other-7e57da7a-1"))

        found = shown_notifications_of(self.kitty, OTHER_APP)
        self.assertEqual([(held["title"], held["body"]) for held in found], [(MESSAGE, MESSAGE)])
        self.assertEqual(dropped_by_conf(self.kitty), [])
