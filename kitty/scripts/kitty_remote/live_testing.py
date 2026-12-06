"""Test support for the live suites (Workspaces, Drawer): waiting on real kitty instances and typing into them.

Lives in the shared package next to fake_kitty for the same reason: scripts/tests
has no package name of its own to import it by.
"""

from __future__ import annotations

import os
import time
import unittest
from collections.abc import Callable
from typing import Final, TypeVar

from kitty_remote.client import KittyRemoteControl

RC: Final = KittyRemoteControl()
POLL_INTERVAL_S: Final = 0.02
_T = TypeVar("_T")
_Case = TypeVar("_Case", bound=type[unittest.TestCase])


def skip_unless_live(env_var: str) -> Callable[[_Case], _Case]:
    """Skip the test case unless `env_var` is `1` in a Wayland session: live tests put real windows on screen."""
    enabled = os.environ.get(env_var) == "1" and bool(os.environ.get("WAYLAND_DISPLAY"))
    return unittest.skipUnless(enabled, f"needs {env_var}=1 and a Wayland session")


def poll(probe: Callable[[], _T | None], timeout_s: float = 3.0, interval_s: float = POLL_INTERVAL_S) -> _T | None:
    """The first non-None `probe()`, or None once `timeout_s` passes."""
    deadline = time.monotonic() + timeout_s
    while True:
        result = probe()
        if result is not None or time.monotonic() >= deadline:
            return result
        time.sleep(interval_s)


def wait_until(condition: Callable[[], bool], timeout_s: float = 3.0) -> bool:
    """Whether `condition()` came true within `timeout_s`."""
    return poll(lambda: True if condition() else None, timeout_s) is not None


def settled(probe: Callable[[], _T], quiet_s: float = 0.3, timeout_s: float = 3.0) -> _T:
    """`probe()` once it has kept its value for `quiet_s` (or `timeout_s` passed), e.g. a window the compositor resizes."""
    deadline = time.monotonic() + timeout_s
    value, since = probe(), time.monotonic()
    while time.monotonic() - since < quiet_s and time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL_S)
        if (current := probe()) != value:
            value, since = current, time.monotonic()
    return value


def type_text(address: str, text: str) -> None:
    """Type `text` into the active window of the kitty on `address`, as if from its keyboard."""
    RC.call(address, "send-text", {"data": f"text:{text}"})
