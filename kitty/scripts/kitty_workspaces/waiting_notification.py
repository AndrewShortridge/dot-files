"""Waiting notification: one desktop notification when an Agent starts waiting while its OS window is not focused,
withdrawn when it stops waiting.

The watcher hands this each change of Agent state a program status change
made (kitty_workspaces_agents.AgentTable.reported). When the window's Agent
state became `blocked`, `error` or `done` (the Agent became a Waiting agent,
or moved from one of the three to another) and the window's OS window is not
the focused one, it raises one notification through kitty's notification
manager, in kitty's process. kitty sends it to the desktop's notification
server over its own D-Bus connection, so no process is started. It says the
state, the `kind` of a block, the Agent's message, and the Workspace and tab.
In the focused OS window nothing is raised: the marks cover it, whichever
tab or Workspace of it the Agent is in. While no kitty OS window has focus
(kitty in the background), none counts as focused.

This module tests OS-window focus itself: kitty's own `only_when=unfocused`
asks whether the window is focused, which is true of every background tab.
A window in an OS-window dock counts toward no Workspace, as for the marks.
The notification has Normal urgency and an application name of its own
(APP_NAME), so a `filter_notification` rule dropping an agent's own
notifications never matches it.

There is one per window. `changed` answers with kitty's id of the window's
notification up after the change, which the watcher keeps in the Agent
table; the table hands it back with the window's next change of state. A
window that enters another waiting state while its OS window is not
focused has the old one withdrawn and the new one raised in its place, as
kitty's own `notify_on_cmd_finish` replaces its last notification: an
`identifier` would replace it in one call, but it shares kitty's OSC 99
identifiers with the programs of the Agent's window, which could list or
close it. In the focused OS window the one up stays while the Agent waits.
A window that leaves the waiting states (a blocked Agent answered, a
finished or failed one Seen) has it withdrawn, and so does one that closes
(`withdraw`, from the watcher's `on_close`). Each is withdrawn once, and
none is asked for a window with none up. kitty's withdrawal expects no
answer from the desktop, so a desktop that ignores it leaves the
notification shown and nothing fails.

Activating it (a click on it) goes to its Agent through the go-to port
(agent_state.AgentGoTo), as the Agent picker goes to a row: kitty comes
forward, the Agent's OS window is raised, its Workspace switched to when it
is not the one shown, and its window focused. The port is made per click
from the desktop's activation token, which lets kitty raise its OS window
on Wayland; whoever starts this module gives the way to make it, so this
module knows nothing of how a window is gone to. kitty's own `focus` action
stays off (`actions` empty): it would focus the window a second way, with
no Workspace switch. Where the Agent is, its tab and Workspace, is read at
the click, since a window can move between the raise and the click. A
notification holds its window weakly, and a click on one whose window has
closed does nothing and shows nothing. Focusing the window is what makes
kitty count it Seen, which clears a `done` or `error` record by kitty's own
rule; a `blocked` one stays.

It reads kitty 0.51.1 internals: `Boss.notification_manager`, with its
`create_notification_cmd()`, `notify_with_command(cmd, channel_id)` and the
desktop id (an int, or None for none raised) it answers, and
`close_notification(desktop_notification_id)`; the
command's `title`, `body`, `application_name`, `urgency`, `actions` and
`on_activation`, and at a click its `activation_token`;
`kitty.notifications.Urgency.Normal`;
`kitty.fast_data_types.current_focused_os_window_id()`; and of the window
`id` and `os_window_id`, then what kitty_objects.window_tab reads of its tab.
It reads the window only for a change into a waiting state, and its tab
only when it raises a notification or one is clicked. When a kitty upgrade
moved any of it, the reason goes to kitty's stderr once and no notification
is raised or withdrawn from then on (ADR-0002). The Agent table, and so the
marks, never depend on this.
"""

from __future__ import annotations

import enum
import functools
import importlib
import sys
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from kitty_workspaces_agents import AgentRecord, StateChange

from kitty_workspaces.agent_state import WAITING_STATES, AgentGoTo, window_entry
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import window_tab
from kitty_workspaces.kitty_read import WindowTab

APP_NAME: Final = "kitty agent state"
"""The application name each notification carries, its own: no rule for an agent's own notifications matches it."""
MESSAGE_LIMIT: Final = 200
"""The most characters of an Agent's message a notification shows: kitty bounds none on this path."""
_CONSEQUENCE: Final = "no Agent notifications until this module is updated"


@dataclass(frozen=True, slots=True)
class WaitingNotice:
    """The text of a notification."""

    title: str
    body: str


def waiting_notice(record: AgentRecord, place: WindowTab) -> WaitingNotice:
    """The notification of an Agent holding `record`, in the tab `place`: its state and kind, then its message and
    Workspace and tab."""
    state = record.state.name.lower()
    title = f"Agent {state}: {record.kind}" if record.kind else f"Agent {state}"
    message = record.msg if len(record.msg) <= MESSAGE_LIMIT else f"{record.msg[: MESSAGE_LIMIT - 1]}…"
    where = place.title if place.workspace is None else f"{place.workspace} › {place.title}"
    return WaitingNotice(title, "\n".join(line for line in (message, where) if line))


@runtime_checkable
class KittyNotificationManager(Protocol):
    """kitty's notification manager (`Boss.notification_manager`): makes a notification command, sends it and
    withdraws it."""

    def create_notification_cmd(self) -> object: ...
    def notify_with_command(self, cmd: object, channel_id: int) -> int | None: ...
    def close_notification(self, desktop_notification_id: int) -> None: ...


@runtime_checkable
class KittyNotificationCommand(Protocol):
    """A kitty notification command, the fields this sets: kitty's defaults hold for the rest."""

    title: str
    body: str
    application_name: str
    urgency: object
    actions: frozenset[object]
    on_activation: Callable[[object, int], None] | None
    """Called with the command and the button clicked (0 for the body) when the notification is activated."""
    activation_token: str
    """The desktop's activation token, set before `on_activation` is called; '' when the desktop sent none."""


@dataclass(frozen=True, slots=True)
class _Kitty:
    """What this reads of kitty at load."""

    manager: KittyNotificationManager
    normal: enum.Enum
    """`kitty.notifications.Urgency.Normal`."""
    focused_os_window: Callable[..., object]
    """`kitty.fast_data_types.current_focused_os_window_id`: the focused OS window's id, 0 for none."""
    go_to: Callable[[str], AgentGoTo]
    """The go-to port for a click, given the desktop's activation token ('' for none)."""


class WaitingNotifications:
    """The waiting notification of one kitty: off until started, and for good once kitty's internals moved."""

    def __init__(self) -> None:
        self._kitty: _Kitty | None = None

    def start(
        self,
        boss: object,
        go_to: Callable[[str], AgentGoTo],
        kitty_module: Callable[[str], object] = importlib.import_module,
    ) -> None:
        """Read kitty's notification manager off the kitty `boss`, and the rest this needs of kitty (`kitty_module`
        imports kitty's modules); when any moved, say why on kitty's stderr and stay off. A click on a notification
        goes to its Agent through `go_to(activation_token)`, the go-to port made with the desktop's activation token."""
        try:
            self._kitty = _read_kitty(boss, kitty_module, go_to)
        except (AttributeError, TypeError, ImportError) as error:
            _say_moved(str(error))

    def changed(self, window: object, change: StateChange) -> int | None:
        """Raise, replace, keep or withdraw the notification of the kitty Window `window`, whose Agent state moved by
        `change` (handing back the notification up, if any); kitty's id of the one up after it, None for none."""
        kitty = self._kitty
        if kitty is None:
            return None
        record = change.record
        try:
            if record is None or record.state not in WAITING_STATES:
                _withdraw(kitty, change.notification)
                return None
            command = _notice(kitty, window, record)
            if command is None:  # its OS window is focused: the one up stays while the Agent waits
                return change.notification
            command.on_activation = functools.partial(self._activated, weakref.ref(window), record)
            _withdraw(kitty, change.notification)
            return _desktop_id(kitty.manager.notify_with_command(command, _window_id(window)))
        except (KittyInternalsChanged, AttributeError, TypeError, ValueError) as error:
            self._stop(error)
            return None

    def withdraw(self, notification: int | None) -> None:
        """Withdraw kitty's notification `notification`, of a window that closed; nothing for None, or while off."""
        kitty = self._kitty
        if kitty is None:
            return
        try:
            _withdraw(kitty, notification)
        except (AttributeError, TypeError, ValueError) as error:
            self._stop(error)

    def _activated(self, window_ref: weakref.ref[object], record: AgentRecord, command: object, _button: int) -> None:
        """kitty's `on_activation` for the notification of `record` raised for the kitty Window `window_ref` refers
        to: go to its Agent, where it is now, through the go-to port made with the desktop's activation token on
        `command`. Nothing when the window is gone, or the port finds it closed."""
        kitty = self._kitty
        window = window_ref()
        if kitty is None or window is None:
            return
        try:
            token: object = getattr(command, "activation_token", None)
            if not isinstance(token, str):
                raise TypeError(f"NotificationCommand.activation_token is {token!r}, not a str")
            place = window_tab(window, _CONSEQUENCE)
            agent = window_entry(_window_id(window), record, place.tab_id, place.workspace)
        except (KittyInternalsChanged, AttributeError, TypeError, ValueError) as error:
            self._stop(error)
            return
        # False: the window closed since, which a click answers with nothing. The port's own failures reach kitty,
        # which logs them ("Notification on_activation handler failed").
        _ = kitty.go_to(token).go_to(agent)

    def _stop(self, error: Exception) -> None:
        """Stay off after kitty's internals moved under `error`, saying why on kitty's stderr once."""
        self._kitty = None
        if not isinstance(error, KittyInternalsChanged):  # kitty_objects already said why on kitty's stderr
            _say_moved(str(error))


def _read_kitty(boss: object, kitty_module: Callable[[str], object], go_to: Callable[[str], AgentGoTo]) -> _Kitty:
    manager: object = getattr(boss, "notification_manager", None)
    if not isinstance(manager, KittyNotificationManager):
        raise TypeError(
            f"Boss.notification_manager is a {type(manager).__name__} without kitty's create_notification_cmd, "
            "notify_with_command and close_notification"
        )
    urgency: object = getattr(kitty_module("kitty.notifications"), "Urgency", None)
    normal: object = getattr(urgency, "Normal", None)
    if not isinstance(normal, enum.Enum):
        raise TypeError(f"kitty.notifications.Urgency.Normal is {normal!r}, not an enum member")
    focused: object = getattr(kitty_module("kitty.fast_data_types"), "current_focused_os_window_id", None)
    if not callable(focused):
        raise TypeError(f"kitty.fast_data_types.current_focused_os_window_id is {focused!r}, not a function")
    return _Kitty(manager, normal, focused, go_to)


def _notice(kitty: _Kitty, window: object, record: AgentRecord) -> KittyNotificationCommand | None:
    """The notification command of `record` for `window`, its text set and kitty's `focus` action off; None when its OS
    window is the focused one."""
    focused = _int(kitty.focused_os_window(), "current_focused_os_window_id()")
    if _int(getattr(window, "os_window_id", None), "Window.os_window_id") == focused:
        return None
    notice = waiting_notice(record, window_tab(window, _CONSEQUENCE))
    command: object = kitty.manager.create_notification_cmd()
    if not isinstance(command, KittyNotificationCommand):
        raise TypeError(f"a notification command ({type(command).__name__}) lacks a field this sets")
    command.title = notice.title
    command.body = notice.body
    command.application_name = APP_NAME
    command.urgency = kitty.normal
    command.actions = frozenset()
    return command


def _withdraw(kitty: _Kitty, notification: int | None) -> None:
    """Withdraw kitty's notification `notification`; nothing for None (none up)."""
    if notification is not None:
        kitty.manager.close_notification(notification)


def _desktop_id(value: object) -> int | None:
    """kitty's desktop id `value` of a notification sent: None when kitty raised none (a filter dropped it)."""
    return None if value is None else _int(value, "NotificationManager.notify_with_command()'s desktop id")


def _window_id(window: object) -> int:
    return _int(getattr(window, "id", None), "Window.id")


def _int(value: object, what: str) -> int:
    if not isinstance(value, int):
        raise TypeError(f"{what} is a {type(value).__name__}, not an int")
    return value


def _say_moved(reason: str) -> None:
    print(
        f"kitty_workspaces.waiting_notification: kitty's notification internals changed ({reason}); {_CONSEQUENCE}",
        file=sys.stderr,
    )
