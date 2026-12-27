"""Waiting notification: an Agent that starts waiting while its OS window is not focused raises one notification, a
click on it goes to the Agent through the go-to port, and it is withdrawn when the Agent stops waiting.

Driven as the watcher drives it: each report goes to an Agent table, each change of Agent state it answers goes to the
waiting notification, and the id of the notification it answers is held in the table; a closed window's goes from the
table to the withdrawal. All over a fake kitty (its notification manager and its focused OS window) and a fake go-to
port. A click is driven as the desktop drives kitty's notification manager: the activation token, then the activation.
"""

from __future__ import annotations

import gc
import io
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr
from types import SimpleNamespace
from typing import Final

from kitty_workspaces.agent_state import AgentEntry, window_entry
from kitty_workspaces.snapshot_fakes import FakeKittyWindow
from kitty_workspaces.waiting_notification import MESSAGE_LIMIT
from kitty_workspaces_agents import AgentState, AgentTable
from notification_fakes import (
    FakeCommandWithoutActivation,
    FakeKitty,
    FakeNotificationCommand,
    FakeOldNotificationCommand,
    notification,
)
from program_status_probe import ProgramStatusRecord
from program_status_probe import program_status_record as record

ALPHA_EDITOR: Final = "alpha › editor"
"""Where window 1 is: Workspace alpha, the tab the user named `editor`."""
EDITOR_TAB: Final = 1
BETA_TAB: Final = 2
GAMMA_TAB: Final = 4
"""The ids of the tabs `editor`, `beta proj`'s and `notes`."""


class Kitty:
    """A fake kitty of two OS windows, its Agent table and its waiting notification.

    OS window 1: Workspace alpha's tab `editor` (windows 1 and 2, active), a tab of `beta proj` (window 3, its active
    window titled `nvim`), a plain tab (window 4, `htop`), and an OS-window dock (window 9) parked in `editor`.
    OS window 2: Workspace gamma's tab `notes` (window 5).
    """

    def __init__(self, *, focused_os_window: int = 0, moved: Callable[[Kitty], None] | None = None) -> None:
        """`moved`, when given, changes the fake kitty as an upgrade would, before the notification starts."""
        self.kitty = FakeKitty()
        self.kitty.focused_os_window = focused_os_window
        editor = self.kitty.tab(1, "alpha", 1, 2, name="editor")
        self.kitty.tab(1, "beta proj", 3, title="nvim")
        self.kitty.tab(1, "", 4, title="htop")
        self.kitty.os_window_dock(editor, 1, 9)
        self.kitty.tab(2, "gamma", 5, name="notes")
        self.table = AgentTable()
        if moved is not None:
            moved(self)
        self.notifications = self.kitty.notifications()

    def report(self, window_id: int, *records: ProgramStatusRecord) -> None:
        """kitty tells the watcher window `window_id` now holds `records`, as on_program_status_change hands it on."""
        change = self.table.reported(window_id, list(records), 0.0)
        if change is None:
            return
        if (notification := self.notifications.changed(self.kitty.windows[window_id], change)) is not None:
            self.table.notified(window_id, notification)

    def close(self, window_id: int) -> None:
        """Close window `window_id`, as kitty tells on_close: the table hands back its notification to withdraw."""
        self.kitty.close(window_id)
        self.notifications.withdraw(self.table.closed(window_id))

    @property
    def sent(self) -> list[FakeNotificationCommand]:
        return self.kitty.manager.sent

    @property
    def withdrawn(self) -> list[int]:
        """Each desktop id withdrawn, in order."""
        return self.kitty.manager.withdrawn

    def shown(self) -> list[str]:
        """The titles of the notifications the desktop shows."""
        return [command.title for command in self.kitty.manager.shown()]

    def click(self, desktop_id: int, activation_token: str | None = "desktop-token") -> None:
        """The desktop's notification server tells kitty notification `desktop_id` was clicked, its activation token
        first (none when `activation_token` is None)."""
        if activation_token is not None:
            self.kitty.manager.notification_activation_token_received(desktop_id, activation_token)
        self.kitty.manager.notification_activated(desktop_id, 0)

    def agent(self, window_id: int, tab_id: int, workspace: str | None) -> AgentEntry:
        """The Agent of window `window_id` as the Agent table holds it now, in tab `tab_id` of `workspace`."""
        return window_entry(window_id, self.table.held[window_id], tab_id, workspace)


class WaitingNotificationTest(unittest.TestCase):
    def test_each_waiting_state_entered_in_an_unfocused_os_window_raises_one_notification_saying_where(self) -> None:
        cases = {
            "blocked": (
                record("blocked", kind="permission", app="omp", msg="Allow Bash: make test"),
                notification(1, "Agent blocked: permission", f"Allow Bash: make test\n{ALPHA_EDITOR}"),
            ),
            "error": (
                record("error", app="omp", msg="Turn failed: rate limited"),
                notification(1, "Agent error", f"Turn failed: rate limited\n{ALPHA_EDITOR}"),
            ),
            "done": (record("done", app="claude"), notification(1, "Agent done", ALPHA_EDITOR)),
        }
        for state, (reported, expected) in cases.items():
            with self.subTest(state):
                kitty = Kitty(focused_os_window=2)
                kitty.report(1, reported)
                self.assertEqual(kitty.sent, [expected])

    def test_no_notification_while_the_agents_os_window_is_focused_whatever_tab_or_workspace_it_is_in(self) -> None:
        kitty = Kitty(focused_os_window=1)
        kitty.report(1, record("blocked", kind="permission"))  # the active tab
        kitty.report(3, record("done"))  # a background tab of another Workspace
        kitty.report(4, record("error"))  # a background plain tab
        self.assertEqual(kitty.sent, [])

    def test_an_agent_in_one_os_window_notifies_while_another_os_window_of_the_kitty_is_focused(self) -> None:
        kitty = Kitty(focused_os_window=1)
        kitty.report(5, record("blocked", kind="question", msg="Which branch?"))
        self.assertEqual(kitty.sent, [notification(5, "Agent blocked: question", "Which branch?\ngamma › notes")])

    def test_with_no_kitty_os_window_focused_every_agent_notifies(self) -> None:
        kitty = Kitty(focused_os_window=0)
        kitty.report(1, record("done"))
        kitty.report(5, record("done"))
        self.assertEqual([sent.channel_id for sent in kitty.sent], [1, 5])

    def test_one_notification_per_change_of_state(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked", kind="permission", msg="Allow Bash?"))
        kitty.report(1, record("blocked", kind="permission", msg="Allow Bash?"))  # identical
        kitty.report(1, record("blocked", kind="permission", msg="Allow Edit?"))  # another message
        kitty.report(1, record("blocked", kind="question", msg="Allow Edit?"))  # another kind
        kitty.report(1, record("blocked", kind="question", msg="Allow Edit?", progress=40))  # progress
        kitty.report(1, record("blocked", kind="question", msg="Allow Edit?"), record("working", sub_id="a"))
        self.assertEqual([sent.title for sent in kitty.sent], ["Agent blocked: permission"])

    def test_each_new_entry_into_a_waiting_state_notifies_again(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked", msg="Allow?"))
        kitty.report(1, record("working"))
        kitty.report(1, record("blocked", msg="Allow again?"))
        kitty.report(1, record("blocked", msg="Allow again?"), record("done", sub_id="a", msg="Sub-task done"))
        kitty.report(1, record("done", sub_id="a", msg="Sub-task done"))  # the block answered, the done stays
        expected = [
            ("Agent blocked", f"Allow?\n{ALPHA_EDITOR}"),
            ("Agent blocked", f"Allow again?\n{ALPHA_EDITOR}"),
            ("Agent done", f"Sub-task done\n{ALPHA_EDITOR}"),
        ]
        self.assertEqual([(sent.title, sent.body) for sent in kitty.sent], expected)

    def test_working_and_idle_never_notify(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("working"))
        kitty.report(2, record("idle"))
        kitty.report(3, record("blocked"))
        kitty.report(3, record("working"))
        kitty.report(3, record("idle"))
        kitty.report(3)  # cleared
        kitty.report(4, record("done"))
        kitty.report(4)  # Seen
        self.assertEqual([sent.channel_id for sent in kitty.sent], [3, 4])

    def test_an_agent_in_no_workspace_is_placed_by_its_tab_alone(self) -> None:
        kitty = Kitty()
        kitty.report(4, record("done"))  # a plain tab, titled by its active window
        kitty.report(9, record("done"))  # an OS-window dock counts toward no Workspace, not its host tab's
        self.assertEqual([sent.body for sent in kitty.sent], ["htop", "editor"])

    def test_a_tab_without_a_name_is_titled_by_its_active_window(self) -> None:
        kitty = Kitty()
        kitty.report(3, record("done"))
        self.assertEqual([sent.body for sent in kitty.sent], ["beta proj › nvim"])

    def test_a_long_message_is_cut_to_the_limit(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked", msg="x" * 1000))
        (first_line, _where) = kitty.sent[0].body.split("\n")
        self.assertEqual(first_line, "x" * (MESSAGE_LIMIT - 1) + "…")


class LifetimeTest(unittest.TestCase):
    """A notification stays up while its Agent waits: one per window, replaced on another waiting state, withdrawn once
    when the Agent stops waiting or its window closes."""

    def test_a_blocked_agent_answered_has_its_notification_withdrawn(self) -> None:
        answers = {
            "working again": [record("working")],
            "idle": [record("idle")],
            "cleared at the next prompt or the program's exit": [],
        }
        for name, records in answers.items():
            with self.subTest(name):
                kitty = Kitty()
                kitty.report(1, record("blocked", kind="permission"))
                kitty.report(1, *records)
                self.assertEqual(kitty.withdrawn, [1])
                self.assertEqual(kitty.shown(), [])

    def test_a_done_or_error_agent_seen_has_its_notification_withdrawn(self) -> None:
        for state in ("done", "error"):
            with self.subTest(state):
                kitty = Kitty()
                kitty.report(1, record(state))
                kitty.report(1)  # Seen: kitty clears the record
                self.assertEqual(kitty.withdrawn, [1])
                self.assertEqual(kitty.shown(), [])

    def test_closing_the_agents_window_withdraws_its_notification_alone(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked", kind="permission"))
        kitty.report(5, record("done"))
        kitty.close(1)
        self.assertEqual(kitty.withdrawn, [1])
        self.assertEqual(kitty.shown(), ["Agent done"])
        kitty.close(5)
        self.assertEqual(kitty.withdrawn, [1, 2])
        self.assertEqual(kitty.shown(), [])

    def test_another_waiting_state_entered_while_unfocused_replaces_the_notification(self) -> None:
        cases = {
            "done to blocked": (record("done"), record("blocked", kind="permission"), "Agent blocked: permission"),
            "blocked to error": (record("blocked"), record("error"), "Agent error"),
            "error to done": (record("error"), record("done"), "Agent done"),
            "done to a blocked sub-record": (
                record("done"),
                record("blocked", sub_id="a", kind="question"),
                "Agent blocked: question",
            ),
        }
        for name, (first, then, title) in cases.items():
            with self.subTest(name):
                kitty = Kitty(focused_os_window=2)
                kitty.report(1, first)
                kitty.report(1, then)
                self.assertEqual(kitty.shown(), [title])
                self.assertEqual(kitty.withdrawn, [1], "the old one was not withdrawn before the new one")
                kitty.click(2)
                self.assertEqual([agent.window_id for _, agent in kitty.kitty.went], [1])

    def test_another_waiting_state_entered_in_the_focused_os_window_keeps_the_one_up_until_the_agent_stops_waiting(
        self,
    ) -> None:
        kitty = Kitty(focused_os_window=2)
        kitty.report(1, record("done"))
        kitty.kitty.focused_os_window = 1  # the user comes back to the Agent's OS window, another tab of it
        kitty.report(1, record("blocked", kind="permission"))
        self.assertEqual((kitty.withdrawn, kitty.shown()), ([], ["Agent done"]))
        kitty.report(1, record("working"))
        self.assertEqual((kitty.withdrawn, kitty.shown()), ([1], []))

    def test_each_notification_is_withdrawn_once(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked"))
        kitty.report(1, record("working"))
        kitty.report(1, record("idle"))
        kitty.report(1)
        kitty.close(1)
        kitty.report(5, record("done"))
        kitty.report(5, record("blocked"))
        kitty.report(5)
        kitty.close(5)
        kitty.report(3, record("error"))
        kitty.close(3)
        self.assertEqual(kitty.withdrawn, [1, 2, 3, 4])

    def test_a_change_within_a_waiting_state_withdraws_nothing(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked", kind="permission", msg="Allow Bash?"))
        kitty.report(1, record("blocked", kind="question", msg="Which branch?"))
        kitty.report(1, record("blocked", kind="question", msg="Which branch?", progress=40))
        kitty.report(1, record("blocked", kind="question"), record("done", sub_id="a"))
        self.assertEqual((kitty.withdrawn, kitty.shown()), ([], ["Agent blocked: permission"]))

    def test_an_agent_with_no_notification_up_causes_no_withdrawal(self) -> None:
        def in_the_focused_os_window(kitty: Kitty) -> None:
            kitty.kitty.focused_os_window = 1

        def dropped_by_a_filter(kitty: Kitty) -> None:
            kitty.kitty.manager.filtered = True

        for setup in (in_the_focused_os_window, dropped_by_a_filter):
            with self.subTest(setup.__name__):
                kitty = Kitty()
                setup(kitty)
                kitty.report(1, record("blocked"))
                kitty.report(1, record("working"))
                kitty.report(1, record("done"))
                kitty.report(1)
                kitty.report(2, record("error"))
                kitty.close(2)
                self.assertEqual((kitty.sent, kitty.withdrawn), ([], []))
        kitty = Kitty()
        kitty.report(1, record("working"))
        kitty.report(1, record("idle"))
        kitty.report(1)
        kitty.close(1)
        kitty.close(2)
        self.assertEqual(kitty.withdrawn, [], "an Agent that never waited")

    def test_a_desktop_that_ignores_the_withdrawal_keeps_showing_it_and_nothing_fails(self) -> None:
        kitty = Kitty()
        kitty.kitty.manager.ignores_withdrawal = True
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            kitty.report(1, record("blocked", kind="permission"))
            kitty.report(1, record("working"))
            kitty.report(1, record("done"))
            kitty.close(1)
            kitty.report(5, record("error"))
        self.assertEqual(kitty.withdrawn, [1, 2])
        self.assertEqual(kitty.shown(), ["Agent blocked: permission", "Agent done", "Agent error"])
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(
            {window_id: agent.state for window_id, agent in kitty.table.held.items()}, {5: AgentState.ERROR}
        )


class ActivationTest(unittest.TestCase):
    """A click on a notification goes to its Agent through the go-to port, carrying the desktop's activation token."""

    def test_a_click_goes_to_the_agent_in_its_workspace_and_os_window_through_the_go_to_port(self) -> None:
        kitty = Kitty(focused_os_window=1)
        kitty.report(5, record("done", msg="Turn ended"))
        kitty.click(1)
        self.assertEqual(kitty.kitty.went, [("desktop-token", kitty.agent(5, GAMMA_TAB, "gamma"))])

    def test_kittys_own_focus_action_stays_off_so_the_go_to_port_is_the_one_way_there(self) -> None:
        kitty = Kitty(focused_os_window=1)
        kitty.report(5, record("blocked", kind="question"))
        self.assertEqual([sent.actions for sent in kitty.sent], [frozenset()])

    def test_each_notification_goes_to_its_own_agent(self) -> None:
        kitty = Kitty()
        kitty.report(5, record("done"))
        kitty.report(3, record("blocked", kind="permission"))
        kitty.click(1, "first")
        kitty.click(2, "second")
        expected = [("first", kitty.agent(5, GAMMA_TAB, "gamma")), ("second", kitty.agent(3, BETA_TAB, "beta proj"))]
        self.assertEqual(kitty.kitty.went, expected)

    def test_a_click_goes_where_the_agent_is_now_not_where_it_was_when_raised(self) -> None:
        kitty = Kitty(focused_os_window=1)
        kitty.report(5, record("error"))
        kitty.kitty.move(5, beside=3)  # detach_window into `beta proj`'s tab of OS window 1
        kitty.click(1)
        self.assertEqual(kitty.kitty.went, [("desktop-token", kitty.agent(5, BETA_TAB, "beta proj"))])

    def test_an_agent_in_no_workspace_is_gone_to_without_one(self) -> None:
        kitty = Kitty()
        kitty.report(9, record("done"))  # the OS-window dock
        kitty.click(1)
        self.assertEqual(kitty.kitty.went, [("desktop-token", kitty.agent(9, EDITOR_TAB, None))])

    def test_without_a_token_from_the_desktop_the_port_is_made_with_none(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("blocked"))
        kitty.click(1, activation_token=None)
        self.assertEqual([token for token, _ in kitty.kitty.went], [""])

    def test_a_click_on_a_notification_whose_window_closed_does_nothing_and_says_nothing(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("done"))
        kitty.report(5, record("done"))
        kitty.kitty.closed.add(1)  # closed, but still held somewhere: the port finds it gone
        kitty.kitty.close(5)  # closed and let go of
        gc.collect()
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            kitty.click(1)
            kitty.click(2)
            kitty.report(2, record("blocked"))
        self.assertEqual([agent.window_id for _, agent in kitty.kitty.went], [1])
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual([sent.channel_id for sent in kitty.sent], [1, 5, 2], "notifications stopped")

    def test_a_click_after_kitty_moved_the_tab_internals_is_said_once_and_goes_nowhere(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("done"))
        kitty.report(5, record("done"))
        in_moved_editor_tab(kitty, SimpleNamespace(groups=[], active_main_group=None))
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            kitty.click(1)
            kitty.click(2)
            kitty.report(2, record("blocked"))
        self.assertEqual(kitty.kitty.went, [])
        said = stderr.getvalue()
        self.assertEqual(said.count("internals changed"), 1, said)
        self.assertIn("no Agent notifications until this module is updated", said)
        self.assertEqual([sent.channel_id for sent in kitty.sent], [1, 5])


def no_notification_manager(kitty: Kitty) -> None:
    kitty.kitty.boss.notification_manager = None


def manager_without_close_notification(kitty: Kitty) -> None:
    manager = kitty.kitty.manager
    kitty.kitty.boss.notification_manager = SimpleNamespace(
        create_notification_cmd=manager.create_notification_cmd, notify_with_command=manager.notify_with_command
    )


def no_notifications_module(kitty: Kitty) -> None:
    del kitty.kitty.modules["kitty.notifications"]


def no_normal_urgency(kitty: Kitty) -> None:
    kitty.kitty.modules["kitty.notifications"] = SimpleNamespace(Urgency=SimpleNamespace())


def no_focused_os_window_read(kitty: Kitty) -> None:
    kitty.kitty.modules["kitty.fast_data_types"] = SimpleNamespace()


def focused_os_window_as_text(kitty: Kitty) -> None:
    kitty.kitty.focused_os_window = "2"


def command_without_application_name(kitty: Kitty) -> None:
    kitty.kitty.manager.command = FakeOldNotificationCommand


def command_without_on_activation(kitty: Kitty) -> None:
    kitty.kitty.manager.command = FakeCommandWithoutActivation


def window_list_without_its_windows(kitty: Kitty) -> None:
    in_moved_editor_tab(kitty, SimpleNamespace(groups=[], active_main_group=None))


def window_list_without_groups(kitty: Kitty) -> None:
    in_moved_editor_tab(kitty, WindowsWithoutGroups(kitty.kitty.windows[1]))


def in_moved_editor_tab(kitty: Kitty, windows: object) -> None:
    """Window 1's tab `editor` as a kitty that moved its window list has it: `windows` is that list."""
    kitty.kitty.windows[1].tab = SimpleNamespace(name="editor", title="zsh", id=EDITOR_TAB, windows=windows)


class WindowsWithoutGroups:
    """A tab's window list of a kitty that renamed `groups`: it still lists its windows."""

    def __init__(self, window: FakeKittyWindow) -> None:
        self._window = window

    def iter_tab_windows(self) -> list[FakeKittyWindow]:
        return [self._window]


class MovedKittyInternalsTest(unittest.TestCase):
    """A kitty upgrade moved what the notification reads: said once on kitty's stderr, no notification raised or
    withdrawn, table intact."""

    MOVES: Final = (
        no_notification_manager,
        manager_without_close_notification,
        no_notifications_module,
        no_normal_urgency,
        no_focused_os_window_read,
        focused_os_window_as_text,
        command_without_application_name,
        command_without_on_activation,
        window_list_without_its_windows,
        window_list_without_groups,
    )

    def test_moved_internals_are_said_once_and_raise_no_notification_while_the_table_keeps_following(self) -> None:
        for moved in self.MOVES:
            with self.subTest(moved.__name__):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    kitty = Kitty(moved=moved)
                    kitty.report(1, record("blocked"))
                    kitty.report(5, record("error"))
                    kitty.report(1, record("working"))
                    kitty.close(5)
                self.assertEqual((kitty.sent, kitty.withdrawn), ([], []))
                said = stderr.getvalue()
                self.assertEqual(said.count("internals changed"), 1, said)
                self.assertIn("no Agent notifications until this module is updated", said)
                held = {window_id: agent.state for window_id, agent in kitty.table.held.items()}
                self.assertEqual(held, {1: AgentState.WORKING})

    def test_a_desktop_id_kitty_answers_as_text_is_said_once_and_nothing_is_withdrawn(self) -> None:
        kitty = Kitty()
        kitty.kitty.manager.answers_as_text = True
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            kitty.report(1, record("blocked"))
            kitty.report(1, record("working"))
            kitty.report(5, record("done"))
            kitty.close(1)
        self.assertEqual(([sent.channel_id for sent in kitty.sent], kitty.withdrawn), ([1], []))
        said = stderr.getvalue()
        self.assertEqual(said.count("internals changed"), 1, said)
        self.assertIn("not an int", said)
        self.assertEqual(set(kitty.table.held), {5})

    def test_internals_moving_after_a_notification_was_raised_leave_it_up_and_are_said_once(self) -> None:
        kitty = Kitty()
        kitty.report(1, record("done"))
        window_list_without_its_windows(kitty)
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            kitty.report(1, record("blocked"))  # its notice reads the moved tab
            kitty.report(1, record("working"))
            kitty.close(1)
        self.assertEqual((kitty.withdrawn, kitty.shown()), ([], ["Agent done"]))
        self.assertEqual(stderr.getvalue().count("internals changed"), 1, stderr.getvalue())
        self.assertEqual(dict(kitty.table.held), {})


if __name__ == "__main__":
    unittest.main()
