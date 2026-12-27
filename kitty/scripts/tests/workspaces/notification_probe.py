"""Test-only no-UI kitten for the notification live tests (live_support.held_notifications_of): lists, clicks and
withdraws an app's notifications.

  kitten notification_probe.py OUT APP [close|activate]

It writes to OUT, as JSON, each notification kitty's notification manager
holds in progress whose application name is APP (`HeldNotification`), then,
given `close`, withdraws each through the manager (`close_notification`), as
kitty's own close does. Given `activate`, it first activates each as a click
on its body does (`notification_activated(desktop_id, 0)`, the call kitty's
D-Bus handler makes, with no activation token from the desktop), then
withdraws it by the id listed: activation drops it from the manager's
notifications in progress, while the desktop still shows it. kitty splits
a mappable action's arguments shell-style, so APP comes quoted. kitty runs
a no-UI kitten inside the remote-control command that starts it, so OUT is
written before that command returns. It
reads kitty 0.51.1 internals (`Boss.notification_manager`,
`NotificationManager.in_progress_notification_commands`, the command's
fields); a kitty that moved them fails the kitten, and kitty sends the error
back to the remote-control caller.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypeAlias, TypedDict

if TYPE_CHECKING:
    import enum
    from typing import Protocol

    class HeldCommand(Protocol):
        application_name: str
        title: str
        body: str
        urgency: enum.Enum | None
        channel_id: int
        created_by_desktop: bool

    class NotificationManager(Protocol):
        @property
        def in_progress_notification_commands(self) -> Mapping[int, HeldCommand]: ...
        def close_notification(self, desktop_notification_id: int) -> None: ...
        def notification_activated(self, desktop_notification_id: int, button: int) -> None: ...

    class ProbeBoss(Protocol):
        @property
        def notification_manager(self) -> NotificationManager: ...


class HeldNotification(TypedDict):
    """A notification kitty holds in progress, as the probe lists it."""

    desktop_id: int
    """kitty's id for it, by which it is withdrawn."""
    created_by_desktop: bool
    """Whether the desktop's notification server has said it shows it."""
    title: str
    body: str
    urgency: str | None
    """The name of its urgency (`Normal`)."""
    channel_id: int
    """The window it was raised for."""


ProbeMode: TypeAlias = Literal["", "close", "activate"]
"""What the probe does after listing: nothing, withdraw each, or click and withdraw each."""


def held_notifications(out: Path) -> list[HeldNotification]:
    """What the probe wrote to `out`."""
    listed: list[HeldNotification] = json.loads(out.read_text())
    return listed


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def handle_result(args: list[str], answer: None, target_window_id: int, boss: ProbeBoss) -> None:
    out, app, mode = Path(args[1]), args[2], args[3] if len(args) > 3 else ""
    manager = boss.notification_manager
    held = {
        desktop_id: command
        for desktop_id, command in manager.in_progress_notification_commands.items()
        if command.application_name == app
    }
    listed: list[HeldNotification] = [
        {
            "desktop_id": desktop_id,
            "created_by_desktop": command.created_by_desktop,
            "title": command.title,
            "body": command.body,
            "urgency": None if command.urgency is None else command.urgency.name,
            "channel_id": command.channel_id,
        }
        for desktop_id, command in held.items()
    ]
    for desktop_id in held:
        if mode == "activate":
            manager.notification_activated(desktop_id, 0)
        if mode in {"activate", "close"}:
            manager.close_notification(desktop_id)
    partial = out.with_name(f"{out.name}.new")
    partial.write_text(json.dumps(listed))
    partial.replace(out)


handle_result.__dict__["no_ui"] = True
