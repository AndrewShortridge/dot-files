"""Live-test support for the Workspace live tests: private kitty instances set up for Workspaces.

Each instance is a private kitty (kitty_remote.live_testing) whose kitty.conf
carries this repo's `tab_bar_filter` and Workspace watcher, with the test's
Workspace recipes in its recipes dir, so `goto_session` resolves into it.
Its runtime and state dirs are private too, so each instance is a Main kitty
of its own, keeping its Workspace snapshots apart from the user's.
"""

from __future__ import annotations

import ast
import base64
import re
import shlex
import time
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeAlias, cast

from kitty_remote.live_testing import (
    QUIET_S,
    REPO,
    KittyInstance,
    LiveKittyTestCase,
    poll,
    real_conf_line,
    real_conf_lines,
    settled,
    skip_unless_live,
    wait_until,
)
from kitty_remote.tree import OSWindow, Tab, Window, dock_window_ids, focused_os_window
from kitty_workspaces.adapter import RECIPE_SUFFIX, RECIPES_DIR, KittyWorkspaces
from kitty_workspaces.kitten_command import kitten_action
from kitty_workspaces.kitty_snapshot import sidebar_window_ids
from kitty_workspaces.waiting_notification import APP_NAME
from notification_probe import HeldNotification, ProbeMode, held_notifications
from program_status_probe import ProgramStatusRecord, RecordedCall, program_status_records, recorded_calls

skip_unless_live_workspaces: Final = skip_unless_live("WORKSPACES_LIVE")

WATCHER: Final = REPO / "scripts" / "kitty_workspaces_watcher.py"
AUTOSTART_WATCHER: Final = REPO / "scripts" / "kitty_sidebar_autostart.py"
PROBE: Final = Path(__file__).resolve().parent / "program_status_probe.py"
"""The test-only program status probe, loaded as a watcher (`extra_watchers`) to record what a watcher is told."""
COMPOSITOR_FOCUS: Final = (
    "if the calls below show this window's focus going false then true, kitty's OS window lost and regained "
    "compositor focus, which sees the active window: the desktop, not the rule"
)

SILENT_WAITING_NOTIFICATIONS: Final = f'filter_notification app:"^{APP_NAME}$"'
"""kitty.conf line dropping the watcher's waiting notifications: a live test reporting a waiting state from a private
kitty whose OS window is not focused would otherwise put a real notification on the desktop."""
CONF_NOTIFICATION_FILTERS: Final = real_conf_lines("filter_notification")
"""kitty.conf's `filter_notification` lines, so a private kitty given them (`extra_conf`) filters as the user's does."""
FILTER_ALL: Final = "filter_notification all"
"""kitty.conf line dropping every notification that reaches it, so none reaches the desktop. After
CONF_NOTIFICATION_FILTERS it drops just what they let through, which the user's kitty would show, and kitty's log names
each (`notifications_dropped`)."""
NOTIFICATION_PROBE: Final = Path(__file__).resolve().parent / "notification_probe.py"
"""The test-only no-UI kitten listing, clicking and withdrawing an app's notifications (`held_notifications_of`)."""
OTHER_APP: Final = "kitty-config live test"
"""The application name a live test puts on a notification it sends as another program, which no kitty.conf rule
names."""
DESKTOP_S: Final = 5.0
"""How long the desktop's notification server may take to say it shows a notification."""
_FILTERED: Final = re.compile(
    r"Notification (?P<title>.+) filtered out by filter_notification rule: (?P<rule>.+)$", re.M
)
"""What kitty 0.51.1 logs for each notification a `filter_notification` rule drops: the title's repr, then the rule."""
_INVALID_RULE: Final = "Ignoring invalid filter_notification rule"
"""What kitty logs for a rule it cannot evaluate (kitty 0.51.1 does for a `type:` term no type matches): that rule
drops nothing."""

ALPHA: Final = "alpha"
BETA: Final = "beta proj"
GAMMA: Final = "gamma"


@dataclass(frozen=True, slots=True)
class WorkspaceKitty(KittyInstance):
    """A private kitty with this repo's Workspace watcher: the Workspaces port and recipes on top of remote control."""

    @property
    def workspaces(self) -> KittyWorkspaces:
        """The Workspaces port on this instance, as the Workspace code uses it."""
        return KittyWorkspaces(self)

    def kitten(self, *subcommand: str) -> None:
        """Run the Workspace kitten as a key binding would (kitten_command)."""
        self.action(*kitten_action(*subcommand))

    @property
    def recipes_dir(self) -> Path:
        """Where this kitty keeps its Workspace recipes."""
        return self.config_dir / RECIPES_DIR

    def add_recipe(self, name: str, tab_count: int) -> None:
        """A Workspace recipe `name` in the recipes dir: `tab_count` tabs of one shell each."""
        tabs = (f"new_tab {name} {n}\ncd {self.config_dir}\nlaunch\n" for n in range(1, tab_count + 1))
        self.recipes_dir.mkdir(exist_ok=True)
        (self.recipes_dir / f"{name}{RECIPE_SUFFIX}").write_text("".join(tabs))


def private_kitty(
    *,
    autostart_sidebar: bool = False,
    extra_watchers: Sequence[Path] = (),
    extra_conf: Sequence[str] = (),
    waiting_notifications: bool = False,
) -> AbstractContextManager[WorkspaceKitty]:
    """A running private kitty with one plain tab and the Workspace watcher; ended and removed on exit, whatever happens.

    `autostart_sidebar` adds the Sidebar auto-start watcher to its kitty.conf, as the user's has;
    `extra_watchers` come after this repo's watchers, and `extra_conf` lines end its kitty.conf. Unless
    `waiting_notifications`, kitty drops the watcher's waiting notifications (SILENT_WAITING_NOTIFICATIONS).
    """
    watchers = ((WATCHER, AUTOSTART_WATCHER) if autostart_sidebar else (WATCHER,)) + tuple(extra_watchers)
    silenced = () if waiting_notifications else (SILENT_WAITING_NOTIFICATIONS,)
    conf = (real_conf_line("tab_bar_filter"), *(f"watcher {watcher}" for watcher in watchers), *silenced, *extra_conf)
    return WorkspaceKitty.private(conf, prefix="ws-live-")


def program_status(window: Window) -> list[ProgramStatusRecord]:
    """The window's program status records as kitty's `Record.as_dict`; `ls` always sends them."""
    return cast("list[ProgramStatusRecord]", cast("Mapping[str, object]", window)["program_status"])


def held(records: list[ProgramStatusRecord]) -> list[tuple[str, str]]:
    """(sub-record id, state) of each record, sorted: no rule pins the order kitty lists them in."""
    return sorted((record["id"], record["state"]) for record in records)


def states(records: list[ProgramStatusRecord]) -> list[str]:
    """The state of each record, sorted: no rule pins the order kitty lists them in."""
    return sorted(record["state"] for record in records)


Reported: TypeAlias = tuple[str, str | None, str]


def reported(records: list[ProgramStatusRecord]) -> list[Reported]:
    """(state, kind, message) of each record."""
    return [(record["state"], record["kind"], record["msg"]) for record in records]


IDLE: Final = ("idle", None, "")
WORKING: Final = ("working", None, "")
DONE: Final = ("done", None, "")

PROMPT_OK: Final = "reply with the single word ok"
"""The cheapest prompt for a turn that ends by itself."""


def report(state: str, *, sub_id: str = "", kind: str = "", app: str = "", msg: str = "", title: str = "") -> str:
    """An OSC 7501 report in printf's escapes; kitty takes `msg` and `title` base64-encoded."""
    fields = {
        "id": sub_id,
        "state": state,
        "kind": kind,
        "app": app,
        "msg": base64_text(msg),
        "title": base64_text(title),
    }
    body = ":".join(f"{key}={value}" for key, value in fields.items() if value)
    return rf"\033]7501;{body}\033\\"


def base64_text(text: str) -> str:
    """`text` base64-encoded, as kitty takes a report's or a notification's text fields."""
    return base64.b64encode(text.encode()).decode()


def print_escapes(kitty: KittyInstance, window_id: int, escapes: str) -> None:
    """Print `escapes`, in printf's escapes, from window `window_id`'s shell, as a program in it would write them."""
    kitty.send_text(f"printf '{escapes}'\r", window_id)


def print_report(kitty: KittyInstance, window_id: int, state: str, *, kind: str = "", msg: str = "") -> None:
    """Print omp's report of `state` from window `window_id`'s shell, and wait until kitty holds it, which it tells the
    Workspace watcher's Agent table in the same change."""
    print_escapes(kitty, window_id, report(state, kind=kind, app="omp", msg=msg))

    def held_it() -> bool:
        window = kitty.window(window_id)
        return window is not None and any(record["state"] == state for record in program_status(window))

    if not wait_until(held_it):
        message = f"kitty never held window {window_id}'s {state} report; kitty's log:\n{kitty.log.read_text()}"
        raise AssertionError(message)


def held_notifications_of(kitty: KittyInstance, app: str, *, then: ProbeMode = "") -> list[HeldNotification]:
    """The notifications of application `app` kitty holds in progress; `then` withdraws them, or clicks and withdraws
    them (notification_probe). Fails the test, with kitty's log, if the probe never answers."""
    out = kitty.config_dir / f"notifications-{time.monotonic_ns()}.json"
    arguments = (shlex.quote(str(NOTIFICATION_PROBE)), shlex.quote(str(out)), shlex.quote(app))
    kitty.action("kitten", *arguments, *((then,) if then else ()))
    if not wait_until(out.exists):
        raise AssertionError(f"the notification probe never answered:\n{kitty.log.read_text()}")
    listed = held_notifications(out)
    out.unlink()
    return listed


def shown_notifications_of(kitty: KittyInstance, app: str, count: int = 1) -> list[HeldNotification]:
    """The notifications of application `app` kitty holds in progress, once the desktop says it shows `count` of them,
    within the time it may take. Fails the test, with what kitty holds, if the desktop never does."""

    def shown() -> list[HeldNotification] | None:
        found = held_notifications_of(kitty, app)
        return found if sum(held["created_by_desktop"] for held in found) >= count else None

    found = poll(shown, DESKTOP_S)
    if found is None:
        held_now = held_notifications_of(kitty, app)
        raise AssertionError(f"the desktop never showed {count} notification(s) of {app!r}: {held_now}")
    return found


def notifications_dropped(kitty: KittyInstance) -> list[tuple[str, str]]:
    """(title, the `filter_notification` line that dropped it) of each notification kitty's log says a rule dropped,
    oldest first, whichever rule it was (kitty.conf's or a test's own)."""
    found = _FILTERED.finditer(kitty.log.read_text())
    return [(str(ast.literal_eval(match["title"])), f"filter_notification {match['rule']}") for match in found]


def conf_titles(dropped: Sequence[tuple[str, str]]) -> list[str]:
    """The title of each of `dropped` (`notifications_dropped`) one of this repo's kitty.conf `filter_notification`
    rules dropped, in order; a drop by any other rule (a test's own) is left out."""
    return [title for title, line in dropped if line in CONF_NOTIFICATION_FILTERS]


def dropped_by_conf(kitty: KittyInstance) -> list[str]:
    """The title of each notification kitty's log says one of this repo's kitty.conf `filter_notification` rules
    dropped, oldest first."""
    return conf_titles(notifications_dropped(kitty))


def assert_rules_valid(kitty: KittyInstance) -> None:
    """Fail the test, with kitty's log, if kitty logged a `filter_notification` rule it cannot evaluate."""
    log = kitty.quiet_log()
    if _INVALID_RULE in log:
        raise AssertionError(f"kitty logged a filter_notification rule invalid, which drops nothing:\n{log}")


def submit(kitty: KittyInstance, window_id: int, text: str, timeout_s: float) -> None:
    """Type `text` into the prompt of window `window_id`'s coding agent, wait (up to `timeout_s`) until its screen
    shows it, then send Enter; neither is a key event to kitty. Fails the test, with the screen, if it never shows."""
    kitty.send_text(text, window_id)
    if not wait_until(lambda: text[:20] in kitty.screen_text(window_id), timeout_s):
        raise AssertionError(f"window {window_id} never showed the typed prompt:\n{kitty.screen_text(window_id)}")
    kitty.send_text("\r", window_id)


def focus_another_os_window(kitty: KittyInstance) -> int:
    """Open another OS window and give it the compositor's focus, as a click on it would, so no other OS window of
    the kitty has focus; its id. Fails the test, with what kitty lists, if kitty never opens it; raises RuntimeError
    if the compositor never focuses it alone (`KittyInstance.focus_os_window`)."""
    before = {os_window["id"] for os_window in kitty.ls()}
    kitty.action("new_os_window")
    opened = poll(
        lambda: next(
            (
                (os_window["id"], window["id"])
                for os_window in kitty.ls()
                if os_window["id"] not in before
                for window in active_tab(os_window)["windows"]
                if window["is_active"]
            ),
            None,
        )
    )
    if opened is None:
        raise AssertionError(f"kitty never opened another OS window with an active window: {kitty.ls()}")
    target, window_id = opened
    kitty.focus_os_window(window_id=window_id)
    return target


class ProbedKittyTestCase(LiveKittyTestCase):
    """A private kitty with the probe as a watcher (`extra_watchers=(PROBE,)`): what it records, and what kitty lists."""

    kitty: WorkspaceKitty

    def calls(self) -> list[RecordedCall]:
        """Every call the probe recorded, oldest first."""
        return recorded_calls(self.kitty.config_dir)

    def mark(self) -> int:
        """Where the next recorded call goes: pass it as `since`."""
        return len(self.calls())

    def calls_of(self, event: str, window_id: int, since: int, until: int | None = None) -> list[RecordedCall]:
        """The `event` calls for window `window_id` from call `since` up to (not including) call `until`."""
        return [call for call in self.calls()[since:until] if call["event"] == event and call["window"] == window_id]

    def told(self, window_id: int, since: int) -> list[list[ProgramStatusRecord]]:
        """The records of each program status change the watcher was told for window `window_id` from call `since`."""
        return [program_status_records(call) for call in self.calls_of("program_status", window_id, since)]

    def listed(self, window_id: int) -> list[ProgramStatusRecord]:
        """Window `window_id`'s program status records, as kitty lists them (`ls`); fails if the window is closed."""
        window = self.kitty.window(window_id)
        if window is None:
            self.fail(f"window {window_id} is closed")
        return program_status(window)

    def relayout(self, layout: str, window_id: int) -> None:
        """Switch the tab to `layout` and wait until window `window_id` changed width, which makes its program
        repaint."""
        before = self.kitty.size(window_id)[0]
        self.kitty.action("goto_layout", layout)
        resized = wait_until(lambda: self.kitty.size(window_id)[0] != before)
        self.assertTrue(resized, f"window {window_id} kept its width of {before} columns in the {layout} layout")


def active_tab(os_window: OSWindow) -> Tab:
    return next(tab for tab in os_window["tabs"] if tab["is_active"])


def tab_sessions(tab: Tab) -> set[str]:
    """The `session_name`s of the tab's windows, docks left out."""
    docks = dock_window_ids(tab)
    return {window["session_name"] for window in tab["windows"] if window["id"] not in docks}


def sidebar_placements(tree: Sequence[OSWindow]) -> list[tuple[int, int]]:
    """(OS window id, Sidebar window id) for every Sidebar, by the OS window it is docked in."""
    sidebars = set(sidebar_window_ids(tree))
    return [
        (os_window["id"], window_id)
        for os_window in tree
        for tab in os_window["tabs"]
        for window_id in dock_window_ids(tab) & sidebars
    ]


@skip_unless_live_workspaces
class LiveWorkspaceTestCase(LiveKittyTestCase):
    """A private kitty holding one plain tab, with the recipes alpha (2 tabs), `beta proj` (2 tabs) and gamma (1 tab)."""

    kitty: WorkspaceKitty

    def setUp(self) -> None:
        self.kitty = self.enterContext(private_kitty(extra_conf=self.more_conf()))
        self.kitty.add_recipe(ALPHA, 2)
        self.kitty.add_recipe(BETA, 2)
        self.kitty.add_recipe(GAMMA, 1)

    def more_conf(self) -> tuple[str, ...]:
        """More kitty.conf lines for the private kitty."""
        return ()

    def open(self, *names: str) -> None:
        for name in names:
            self.kitty.workspaces.switch_to(name)

    def os_window(self) -> OSWindow:
        """The OS window kitty acts on."""
        os_window = focused_os_window(self.kitty.ls())
        assert os_window is not None, "kitty has no OS window"
        return os_window

    def open_os_window(self) -> int:
        """Open a second OS window and wait until kitty acts on it; its id."""
        first = self.os_window()["id"]
        self.kitty.action("new_os_window")
        self.assertTrue(wait_until(lambda: self.os_window()["id"] != first), "kitty never acted on the new OS window")
        return self.os_window()["id"]

    def active_tab(self) -> Tab:
        return active_tab(self.os_window())

    def active_sessions(self) -> set[str]:
        return tab_sessions(self.active_tab())

    def active_workspace(self) -> str | None:
        """The active Workspace as the Workspace code reads it."""
        snapshot = self.kitty.workspaces.os_window(None)
        assert snapshot is not None, "kitty has no OS window"
        return snapshot.active_workspace

    def tabs_of(self, session: str) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"] if tab_sessions(tab) == {session}]

    def tab_ids(self) -> list[int]:
        return [tab["id"] for tab in self.os_window()["tabs"]]

    def close_active_workspace(self) -> None:
        """`close_session .`, then wait for kitty to close the windows on its next loop tick."""
        (closing,) = self.active_sessions()
        self.kitty.action("close_session", ".")
        self.assertTrue(wait_until(lambda: not self.tabs_of(closing)), f"{closing} stayed open")

    def sidebar_docked_in(self, os_window_id: int) -> int:
        """The id of the one Sidebar, once it is docked in OS window `os_window_id` and stays there alone."""

        def placements() -> list[tuple[int, int]]:
            return sidebar_placements(self.kitty.ls())

        arrived = wait_until(lambda: [os_window for os_window, _ in placements()] == [os_window_id])
        self.assertTrue(arrived, f"Sidebars (OS window, window): {placements()}, none alone in {os_window_id}")
        ((os_window, sidebar),) = settled(placements, QUIET_S)
        self.assertEqual(os_window, os_window_id, "the Sidebar did not stay")
        return sidebar

    def assertSidebarGone(self) -> None:
        self.assertTrue(wait_until(lambda: not self.kitty.workspaces.sidebar_window_ids()), "the Sidebar stayed")

    def seen(self, window_id: int) -> bool:
        """Whether kitty drops window `window_id`'s records, counting it Seen."""
        return wait_until(lambda: (found := self.kitty.window(window_id)) is not None and not program_status(found))

    def record_states(self, window_id: int) -> list[str]:
        """The states of window `window_id`'s records, once they settle; fails if the window closed."""
        window = settled(lambda: self.kitty.window(window_id), QUIET_S)
        if window is None:
            self.fail(f"window {window_id} closed")
        return states(program_status(window))
