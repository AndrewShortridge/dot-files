"""The focus-loss hook: what the launcher hangs on the window a pending chord has focus in (the Target window while the
popup is hidden, the Which-key popup's overlay once it shows), so the chord ends the moment that window loses focus or
closes, inside kitty's own callback for it, before kitty dispatches another key.

kitty calls each of a window's `actions_on_focus_change` inside `Window.focus_changed` (kitty/window.py:1661-1672),
which it calls for a click on another pane (`Tab.set_active_window`), a tab switch (the tab manager's active tab) and
another app taking focus (`Boss.on_focus`, from the compositor's focus callback). It calls each of the window's
`watchers.on_close` inside `Window.destroy` (window.py:2311) on every close path, its OS window closing included,
which `actions_on_close` misses. `watchers.on_focus_change` would come too late: kitty delivers focus watchers on a
timer, on the next pass of its main loop (window.py:447-489), after a key typed meanwhile was read.

A hook may tell a close kitty attributes to the window's program exiting from every other close: kitty's close event
says `program_exit` when it removes a window whose program exited with no close requested (`Boss.on_child_death`,
boss.py:1182-1202, which calls the window's close actions first and its close watchers after, in `Window.destroy`),
and `closed` for a close the launcher, the float host or the user asked for. A tab or an OS window closing says
`closed` or `os_window` and quitting says `quit`, though the tab's windows may be destroyed in any order: a tab closing
was seen to reach the popup's overlay before its Target window. A close event of another shape reads as a close.

kitty iterates each list while it calls the hooks in it, so the hook never takes itself out of a list in place, which
would skip the entry after it: unhook binds the window a new list without it. A window carrying a hook is left out of
a saved session (`Window.as_launch_command`, window.py:2607), so the hook goes as its chord ends.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from kitty_float.host import KittyInternalsMissing

FocusAction = Callable[[object, bool], None]
"""An entry of kitty's Window.actions_on_focus_change: called with the window and whether it now has focus."""
CloseWatcher = Callable[[object, object, object], None]
"""An entry of kitty's Window.watchers.on_close: called with the Boss, the window and the close event."""


@runtime_checkable
class _FocusActions(Protocol):
    actions_on_focus_change: list[FocusAction]


@runtime_checkable
class _Watched(Protocol):
    watchers: object


@runtime_checkable
class _CloseWatchers(Protocol):
    on_close: list[CloseWatcher]


class FocusLossHook:
    """A hook on one kitty window the chord has focus in that calls `lost` with itself the first time the window loses
    focus or closes once hooked. A focus gain calls nothing: a hand back gives the window focus (the Which-key popup's
    overlay handing the Target window back as the chord ends)."""

    __slots__ = ("_close_watcher", "_exited", "_focus_action", "_lost", "_watchers", "_window")

    def __init__(
        self,
        window: object,
        lost: Callable[[FocusLossHook], None],
        relied_on_by: str,
        *,
        exited: Callable[[FocusLossHook], None] | None = None,
    ) -> None:
        """A hook on `window`, not yet hooked, calling `exited` in place of `lost`, when given, for a close kitty
        attributes to the window's program exiting (program_exited). Raises KittyInternalsMissing, for
        `relied_on_by`, naming the first list `window` lacks."""
        self._window, self._watchers = _hook_lists(window, relied_on_by)
        self._lost = lost
        self._exited = exited
        # Bound once: unhook finds them by identity, and each attribute read would bind a new method object.
        self._focus_action: FocusAction = self._on_focus_change
        self._close_watcher: CloseWatcher = self._on_close

    def hook(self) -> None:
        """Hang the hook on the window."""
        self._window.actions_on_focus_change = [*self._window.actions_on_focus_change, self._focus_action]
        self._watchers.on_close = [*self._watchers.on_close, self._close_watcher]

    def unhook(self) -> None:
        """Take the hook off the window; again, or before hook, it does nothing."""
        self.unhook_focus()
        close_watchers = self._watchers.on_close
        if self._close_watcher in close_watchers:
            self._watchers.on_close = [w for w in close_watchers if w is not self._close_watcher]

    def unhook_focus(self) -> None:
        """Take the focus part of the hook off the window, keeping the close part: the launcher opening the Which-key
        popup over the window takes its focus (kitty makes the overlay active inside the launch), which must end
        nothing. Again, or before hook, it does nothing."""
        focus_actions = self._window.actions_on_focus_change
        if self._focus_action in focus_actions:
            self._window.actions_on_focus_change = [a for a in focus_actions if a is not self._focus_action]

    def _on_focus_change(self, _window: object, focused: bool) -> None:
        if not focused:
            self._lost(self)

    def _on_close(self, _boss: object, _window: object, close_event: object) -> None:
        if self._exited is not None and program_exited(close_event):
            self._exited(self)
        else:
            self._lost(self)


def program_exited(close_event: object) -> bool:
    """Whether kitty's close event `close_event`, handed to a close watcher, says the window closed because its program
    exited, no close requested (boss.py:1201); any other close event, one of a shape kitty no longer sends included,
    says no."""
    match close_event:
        case {"cause": "program_exit"}:
            return True
        case _:
            return False


def require_hookable(window: object, relied_on_by: str) -> None:
    """Raise KittyInternalsMissing, for `relied_on_by`, naming the first list kitty's `window` lacks for a hook: every
    kitty window has the same ones, so a press checks the window kitty handed before a Picker over its Target window
    closes."""
    _hook_lists(window, relied_on_by)


def _hook_lists(window: object, relied_on_by: str) -> tuple[_FocusActions, _CloseWatchers]:
    if not isinstance(window, _FocusActions):
        raise KittyInternalsMissing("Window.actions_on_focus_change", relied_on_by)
    watchers = window.watchers if isinstance(window, _Watched) else None
    if not isinstance(watchers, _CloseWatchers):
        raise KittyInternalsMissing("Window.watchers.on_close", relied_on_by)
    return window, watchers
