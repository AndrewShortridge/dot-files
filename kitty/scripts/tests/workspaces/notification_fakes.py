"""Test fakes for the waiting notification: kitty's notification manager, its focused OS window, windows in tabs, and
the go-to port a click goes through."""

from __future__ import annotations

import enum
import itertools
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace

from kitty_workspaces.agent_state import AgentEntry
from kitty_workspaces.snapshot_fakes import FakeGroup, FakeKittyTab, FakeKittyWindow, kitty_tab
from kitty_workspaces.waiting_notification import APP_NAME, WaitingNotifications


class FakeUrgency(enum.Enum):
    """kitty 0.51.1's `kitty.notifications.Urgency`."""

    Low = 0
    Normal = 1
    Critical = 2


@dataclass
class FakeNotificationCommand:
    """kitty 0.51.1's NotificationCommand: its defaults for the fields a notification sets, and the channel it went to."""

    title: str = ""
    body: str = ""
    application_name: str = ""
    urgency: object = None
    actions: frozenset[object] = frozenset({"focus"})
    channel_id: int = 0
    on_activation: Callable[[object, int], None] | None = field(default=None, compare=False, repr=False)
    activation_token: str = field(default="", compare=False)


@dataclass
class FakeCommandWithoutActivation:
    """A notification command of a kitty that renamed `on_activation`."""

    title: str = ""
    body: str = ""
    application_name: str = ""
    urgency: object = None
    actions: frozenset[object] = frozenset({"focus"})
    activation_callback: Callable[[object, int], None] | None = None
    activation_token: str = ""


@dataclass
class FakeOldNotificationCommand:
    """A notification command of a kitty that renamed `application_name`."""

    title: str = ""
    body: str = ""
    app_name: str = ""
    urgency: object = None
    actions: frozenset[object] = frozenset({"focus"})


def notification(window_id: int, title: str, body: str) -> FakeNotificationCommand:
    """The notification of window `window_id` as the waiting notification sends it."""
    return FakeNotificationCommand(title, body, APP_NAME, FakeUrgency.Normal, frozenset(), window_id)


@dataclass
class FakeNotificationManager:
    """kitty's notification manager (`Boss.notification_manager`): it keeps each command sent and each desktop id
    withdrawn, in order, and what the desktop still shows."""

    sent: list[FakeNotificationCommand] = field(default_factory=list[FakeNotificationCommand])
    withdrawn: list[int] = field(default_factory=list[int])
    """Each desktop id `close_notification` was called with, in order."""
    command: Callable[[], object] = FakeNotificationCommand
    """What `create_notification_cmd` makes."""
    filtered: bool = False
    """A `filter_notification` rule drops each notification: kitty sends none and answers None."""
    ignores_withdrawal: bool = False
    """The desktop ignores kitty's withdrawals, which ask for no answer: what it shows stays."""
    answers_as_text: bool = False
    """A kitty that answers a notification's desktop id as text."""

    def create_notification_cmd(self) -> object:
        return self.command()

    def notify_with_command(self, cmd: object, channel_id: int) -> int | str | None:
        """Send `cmd` to channel `channel_id` (a window id); its desktop id, counting from 1."""
        if not isinstance(cmd, FakeNotificationCommand):
            raise TypeError(f"kitty sends notification commands, not {type(cmd).__name__}")
        if self.filtered:
            return None
        cmd.channel_id = channel_id
        self.sent.append(cmd)
        return str(len(self.sent)) if self.answers_as_text else len(self.sent)

    def close_notification(self, desktop_notification_id: int) -> None:
        """Withdraw the notification `desktop_notification_id`, as kitty asks the desktop: no answer comes back."""
        self.withdrawn.append(desktop_notification_id)

    def shown(self) -> list[FakeNotificationCommand]:
        """The notifications the desktop shows: each sent, less those withdrawn unless the desktop ignores that."""
        gone = set[int]() if self.ignores_withdrawal else set(self.withdrawn)
        return [command for desktop_id, command in enumerate(self.sent, 1) if desktop_id not in gone]

    def notification_activation_token_received(self, desktop_notification_id: int, token: str) -> None:
        """The desktop's activation token for the notification `desktop_notification_id`, sent just before a click."""
        self.sent[desktop_notification_id - 1].activation_token = token

    def notification_activated(self, desktop_notification_id: int, button: int) -> None:
        """A click on the notification `desktop_notification_id` (`button` 0: its body): kitty calls its
        `on_activation`."""
        command = self.sent[desktop_notification_id - 1]
        if command.on_activation is not None:
            command.on_activation(command, button)


@dataclass
class FakeGoTo:
    """The go-to port as made for one click, with the desktop's `activation_token`: each Agent gone to is recorded in
    `went` with that token, and a window in `closed` is answered False (closed)."""

    activation_token: str
    went: list[tuple[str, AgentEntry]]
    closed: set[int]

    def go_to(self, agent: AgentEntry) -> bool:
        self.went.append((self.activation_token, agent))
        return agent.window_id not in self.closed


@dataclass
class FakeBoss:
    notification_manager: object


class FakeKitty:
    """kitty with tabs of windows in OS windows, its notification manager, and which OS window is focused (0: none)."""

    def __init__(self) -> None:
        self.manager = FakeNotificationManager()
        self.boss = FakeBoss(self.manager)
        self.focused_os_window: object = 0
        self.windows: dict[int, FakeKittyWindow] = {}
        self.went: list[tuple[str, AgentEntry]] = []
        """Each Agent a click went to through the go-to port, with the port's activation token."""
        self.closed: set[int] = set()
        """The windows the go-to port finds closed."""
        self._tab_ids = itertools.count(1)
        self.modules: dict[str, object] = {
            "kitty.notifications": SimpleNamespace(Urgency=FakeUrgency),
            "kitty.fast_data_types": SimpleNamespace(current_focused_os_window_id=lambda: self.focused_os_window),
        }

    def tab(
        self, os_window_id: int, workspace: str, *window_ids: int, name: str = "", title: str = "zsh"
    ) -> FakeKittyTab:
        """A tab of OS window `os_window_id` holding `window_ids`, each its own group, created in Workspace `workspace`
        ('' for none); its first window is the active one. `name` is the title the user gave it, `title` its active
        window's."""
        tab = kitty_tab(next(self._tab_ids), workspace, *window_ids, title=name)
        tab.title = title
        for window in tab.windows.iter_tab_windows():
            window.os_window_id = os_window_id
            self.windows[window.id] = window
        return tab

    def os_window_dock(self, host: FakeKittyTab, os_window_id: int, window_id: int) -> FakeKittyWindow:
        """A window docked to OS window `os_window_id`: kitty parks it in the window list of `host`, its active tab."""
        window = FakeKittyWindow(window_id, os_window_id=os_window_id, tab=host)
        self.windows[window_id] = window
        return window

    def move(self, window_id: int, beside: int) -> None:
        """Move window `window_id` into the tab of window `beside`, in its OS window, as kitty's `detach_window` does."""
        window = self.windows[window_id]
        target = self.windows[beside]
        self._leave_tab(window)
        if not isinstance(target.tab, FakeKittyTab):
            raise TypeError(f"window {beside} is in no tab")
        target.tab.windows.groups.append(FakeGroup(window_id, [window]))
        window.tab = target.tab
        window.os_window_id = target.os_window_id

    def close(self, window_id: int) -> None:
        """Close window `window_id`: kitty lets go of it, so nothing holds it any more."""
        self._leave_tab(self.windows.pop(window_id))

    @staticmethod
    def _leave_tab(window: FakeKittyWindow) -> None:
        tab = window.tab
        if isinstance(tab, FakeKittyTab):
            window_list = tab.windows
            window_list.groups = [
                group for group in window_list.groups if all(member is not window for member in group.windows)
            ]
            if all(group is not window_list.active_main_group for group in window_list.groups):
                window_list.active_main_group = window_list.groups[0] if window_list.groups else None

    def module(self, name: str) -> object:
        """kitty's module `name`, as `importlib.import_module` gives it."""
        module = self.modules.get(name)
        if module is None:
            raise ImportError(f"No module named {name!r}")
        return module

    def notifications(self) -> WaitingNotifications:
        """The waiting notification, started on this kitty."""
        notifications = WaitingNotifications()
        notifications.start(self.boss, self.go_to, self.module)
        return notifications

    def go_to(self, activation_token: str) -> FakeGoTo:
        """The go-to port for a click with the desktop's `activation_token`."""
        return FakeGoTo(activation_token, self.went, self.closed)
