"""Runs the kitty action a float's program picks against the Target window, from inside kitty's process.

The float kitten opens its program with open_in_kitty. The program writes
protocol.run_request(action) to its terminal; the float host hands that user
var here, which closes the overlay. Once kitty has removed it, the action runs
as a key map would (`Boss.combine`) against the window the float opened over:
the overlay is gone by then, so actions that work on a tab's active window
(neighboring_window, move_window) act on the Target window too, and a Picker
an action opens can float in the same tab. No remote-control round trip and no
detached process.

Every failure shows in kitty's error window: a vanished Target window, an
action kitty ran nothing for, and anything raised while running it. kitty
reports an action that fails to parse or raises itself. The Pickers' launcher
(pickers.launcher) runs a picked row through the same RunAfterClose.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Final, Protocol

from kitty_float.host import (
    FloatBoss,
    Kind,
    KittyInternals,
    KittyInternalsMissing,
    KittyWindow,
    claim,
    load_internals,
    open_float,
    pressed_again,
)
from kitty_float.protocol import RUN_VAR

RELIED_ON_BY: Final = "the float's run path (scripts/kitty_float/runner.py)"
"""How a KittyInternalsMissing raised here names what needs the internal."""


class ActionBoss(FloatBoss, Protocol):
    """The part of kitty's Boss a float whose program picks actions uses."""

    def combine(self, action_definition: str, window_for_dispatch: KittyWindow | None = None) -> bool:
        """Run a kitty action (with its arguments) as a key map would, against `window_for_dispatch`.

        kitty reports a bad action in its error window itself; the result says whether one ran.
        """
        ...


def open_in_kitty(boss: ActionBoss, target_window_id: int, argv: Sequence[str], error_title: str) -> None:
    """The float kitten's entry: open_running with the running kitty's internals."""
    open_running(boss, target_window_id, argv, load_internals(), error_title)


def open_running(
    boss: ActionBoss,
    target_window_id: int,
    argv: Sequence[str],
    internals: KittyInternals,
    error_title: str,
    *,
    replaced: str | None = None,
) -> None:
    """Float `argv` over window `target_window_id`, running the action it asks for once it has closed.

    Only its first run request counts. Failures show in kitty's error window under `error_title`.
    `argv` is the float's kind: the same `argv` over an open one closes it; another float gives way to it.
    `replaced` names the kind of the float this one took the place of: an action it runs that opens a float of that
    kind over the Target window opens nothing (pressed_again), so that float's key pressed in it closes it.
    Raises KittyInternalsMissing when kitty lacks something the float or running an action relies on.
    """
    require_combine(boss, RELIED_ON_BY)
    kind = Kind(" ".join(argv), _Reopening(boss, argv, internals, error_title).reopen)
    claimed = claim(boss, target_window_id, kind, error_title)
    if claimed is None:  # the tab floated something, which closes instead, or this float's key was pressed again
        return
    after = RunAfterClose(boss, target_window_id, error_title, internals.later)
    on_user_var = _RunRequests(boss, after, replaced).on_user_var
    overlay = open_float(boss, claimed, argv, internals, error_title, on_user_var=on_user_var)
    overlay.actions_on_close.append(after.on_close)


@dataclass(frozen=True, slots=True)
class _Reopening:
    """What open_running was given besides the windows: how its float opens again in another's place (Kind.reopen)."""

    boss: ActionBoss
    argv: Sequence[str]
    internals: KittyInternals
    error_title: str

    def reopen(self, target_window_id: int, replaced: str) -> None:
        open_running(self.boss, target_window_id, self.argv, self.internals, self.error_title, replaced=replaced)


def require_combine(boss: object, relied_on_by: str) -> None:
    """Raise KittyInternalsMissing, naming `relied_on_by`, unless `boss` has `Boss.combine` to run actions with."""
    if not callable(getattr(boss, "combine", None)):
        raise KittyInternalsMissing("Boss.combine", relied_on_by)


@dataclass(slots=True)
class RunAfterClose:
    """What one float's program asked for: heard while the float is open, done once kitty has closed it.

    Only the first request (`run` or `fail`) counts; it closes the overlay. What it asked for runs on a later tick
    of kitty's main loop against the Target window, and every failure shows in kitty's error window.
    """

    boss: FloatBoss
    target_window_id: int
    error_title: str
    later: Callable[[Callable[[], None]], None]
    """Run on a later tick of kitty's main loop, once kitty is done closing the overlay."""
    _pending: Callable[[], None] | None = field(default=None, init=False)
    """What to do once the overlay has closed; None until the program asks."""

    def run(self, overlay: KittyWindow, what: str, act: Callable[[KittyWindow], None]) -> None:
        """Close `overlay`, then `act` on the Target window; `what` names it should the Target window be gone."""
        self._ask(overlay, partial(self._run, what, act))

    def fail(self, overlay: KittyWindow, message: str) -> None:
        """Close `overlay`, then show `message`."""
        self._ask(overlay, partial(self.show, message))

    def on_close(self, _overlay: KittyWindow) -> None:
        """kitty is closing the overlay: do what was asked for once kitty is done."""
        if self._pending is not None:
            self.later(self._pending)

    def soon(self, act: Callable[[], None]) -> None:
        """Do `act` on a later tick of kitty's main loop, the overlay left open; what it raises shows in kitty's error
        window."""
        self.later(partial(self._guarded, act))

    def show(self, message: str) -> None:
        """Show `message` in kitty's error window."""
        self.boss.show_error(self.error_title, message)

    def _ask(self, overlay: KittyWindow, pending: Callable[[], None]) -> None:
        if self._pending is None:
            self._pending = pending
            self.boss.mark_window_for_close(overlay)

    def _run(self, what: str, act: Callable[[KittyWindow], None]) -> None:
        target = self.boss.window_id_map.get(self.target_window_id)
        if target is None:
            self.show(f"The Target window (id {self.target_window_id}) closed before {what} could run.")
            return
        self._guarded(partial(act, target))

    def _guarded(self, act: Callable[[], None]) -> None:
        """Do `act`, its traceback shown should it raise."""
        try:
            act()
        except Exception:  # kitty's timer would only log it
            self.show(traceback.format_exc())


@dataclass(frozen=True, slots=True)
class _RunRequests:
    """Hears the program's run request: closes the overlay, then runs the action against the Target window."""

    boss: ActionBoss
    after: RunAfterClose
    replaced: str | None
    """The kind of the float this one took the place of (open_running's `replaced`)."""

    def on_user_var(self, overlay: KittyWindow, key: str, value: str | None) -> None:
        if key == RUN_VAR and value:
            self.after.run(overlay, f"`{value}`", partial(self._combine, value))

    def _combine(self, action: str, target: KittyWindow) -> None:
        """Run `action` against the Target window as a key map would; one that opens a float of the kind `replaced`
        names there opens nothing (pressed_again). kitty runs a no-UI kitten inside `combine`, so the mark is up
        exactly while it opens."""
        with pressed_again(target, self.replaced):
            ran = self.boss.combine(action, window_for_dispatch=target)
        if not ran:
            self.after.show(
                f"kitty ran nothing for `{action}`: no such action, or it does nothing in the Target window."
            )
