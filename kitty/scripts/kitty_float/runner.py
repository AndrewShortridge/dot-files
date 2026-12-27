"""Runs the kitty action a float asks for against the Target window, from inside kitty's process, once the float has
closed.

RunAfterClose hears what was asked of one float, closes the overlay, and runs it once kitty has removed it, as a key
map would against the window the float opened over: the overlay is gone by then, so actions that work on a tab's
active window (neighboring_window, move_window) act on the Target window too, and a Picker an action opens can float
in the same tab. No remote-control round trip and no detached process.

combine_against runs a kitty action as a key map would (Boss.combine) against the Target window, under the
pressed-again mark: the Leader chord's leaves.

Every failure shows in kitty's error window: a vanished Target window, an action kitty ran nothing for, and anything
raised while running it. kitty reports an action that fails to parse or raises itself. The Pickers' launcher
(pickers.launcher) runs a picked row, and the Leader chord's launcher a leaf or a kitty shortcut pressed with the
Which-key popup showing (leader_chord.popup), through RunAfterClose; a kitty shortcut kitty runs nothing for shows
nothing, as at kitty's root.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Protocol

from kitty_float.host import FloatBoss, KittyInternalsMissing, KittyWindow, pressed_again


class ActionBoss(FloatBoss, Protocol):
    """The part of kitty's Boss a launcher that runs actions against a Target window uses."""

    def combine(self, action_definition: str, window_for_dispatch: KittyWindow | None = None) -> bool:
        """Run a kitty action (with its arguments) as a key map would, against `window_for_dispatch`.

        kitty reports a bad action in its error window itself; the result says whether one ran.
        """
        ...


def require_combine(boss: object, relied_on_by: str) -> None:
    """Raise KittyInternalsMissing, naming `relied_on_by`, unless `boss` has `Boss.combine` to run actions with."""
    if not callable(getattr(boss, "combine", None)):
        raise KittyInternalsMissing("Boss.combine", relied_on_by)


def combine_against(
    boss: ActionBoss, action: str, target: KittyWindow, show: Callable[[str], None], *, replaced: str | None
) -> bool:
    """Run `action` against the Target window `target` as a key map would; `show` the failure when kitty ran nothing
    for it, and answer whether kitty ran something. kitty shows an action that fails to parse or raises in its error
    window itself, and answers that it ran something for it.

    One that opens a float of the kind `replaced` names over `target` opens nothing (pressed_again). kitty runs a
    no-UI kitten inside `combine`, so the mark is up exactly while it opens."""
    with pressed_again(target, replaced):
        ran = boss.combine(action, window_for_dispatch=target)
    if not ran:
        show(f"kitty ran nothing for `{action}`: no such action, or it does nothing in the Target window.")
    return ran


@dataclass(slots=True)
class RunAfterClose:
    """What was asked of one float, by its program or by the launcher that opened it: heard while the float is open,
    done once kitty has closed it.

    Only the first request (`run` or `fail`) counts; it closes the overlay. What it asked for runs on a later tick
    of kitty's main loop against the Target window, and every failure shows in kitty's error window.

    A request heard once kitty has run the overlay's close actions (from its close watchers, which kitty calls after
    them, Boss.on_child_death) finds nothing to close: it is done on a later tick at once. Asking kitty to close a
    window it already removed would do nothing, and the request would never be done.
    """

    boss: FloatBoss
    target_window_id: int
    error_title: str
    later: Callable[[Callable[[], None]], None]
    """Run on a later tick of kitty's main loop, once kitty is done closing the overlay."""
    _pending: Callable[[], None] | None = field(default=None, init=False)
    """What to do once the overlay has closed; None until the program asks."""
    _closed: bool = field(default=False, init=False)
    """Whether kitty has run the overlay's close actions, this one's on_close among them."""

    def run(
        self,
        overlay: KittyWindow,
        what: str,
        act: Callable[[KittyWindow], object],
        *,
        gone: Callable[[], None] | None = None,
    ) -> None:
        """Close `overlay`, then `act` on the Target window, its answer dropped; `what` names it should the Target
        window be gone, which shows in kitty's error window and then calls `gone`, when given, in place of `act`."""
        self._ask(overlay, partial(self._run, what, act, gone))

    def fail(self, overlay: KittyWindow, message: str) -> None:
        """Close `overlay`, then show `message`."""
        self._ask(overlay, partial(self.show, message))

    def on_close(self, _overlay: KittyWindow) -> None:
        """kitty is closing the overlay: do what was asked for once kitty is done."""
        self._closed = True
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
        if self._pending is not None:
            return
        self._pending = pending
        if self._closed:
            self.later(pending)
        else:
            self.boss.mark_window_for_close(overlay)

    def _run(self, what: str, act: Callable[[KittyWindow], object], gone: Callable[[], None] | None) -> None:
        target = self.boss.window_id_map.get(self.target_window_id)
        if target is None:
            self.show(f"The Target window (id {self.target_window_id}) closed before {what} could run.")
            if gone is not None:
                self._guarded(gone)
            return
        self._guarded(partial(act, target))

    def _guarded(self, act: Callable[[], object]) -> None:
        """Do `act`, its answer dropped, its traceback shown should it raise."""
        try:
            _ = act()
        except Exception:  # kitty's timer would only log it
            self.show(traceback.format_exc())
