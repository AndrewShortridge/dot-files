"""A fake kitty for the Leader chord's launcher: kitty's keyboard mode stack and its key dispatch against the top
mode, the mode internals the launcher builds the mode from, and sources of chords: a test Chord spec file, chords in
memory, and a source counting the loads of another; and count sources for the popup's numbered rows.

The fake dispatch keeps kitty 0.51.1's rules (`Mappings.dispatch_possible_special_key`): with no mode on the stack a
key goes to the active window's program; otherwise the top mode's definition for the key runs (the last of the key's
definitions, as kitty picks the one that applies), a modifier key the
mode does not hold goes on to the program with the mode left in place, and any other key the mode does not hold
follows the mode's `on_unknown` (`ignore`: the key is dropped, the mode stays; `beep`, kitty's default: the same, and
the bell rings through `ring_bell`, the call the launcher rings it with too, counted in `bells`). kitty runs a
matched definition with `Boss.combine`, which runs the launcher's kitten, which hands the key, or a root shortcut's
own action, to the launcher: here the definition
goes to `run` directly, so the Boss's `ran` holds only what the launcher ran. kitty's root shortcuts (kitty.conf's
maps) are in its root mode, `Boss.mappings.keyboard_modes['']`, where a test may map some (`FakeMappings.map`); the fake
dispatch never matches a key against them (with no mode on the stack every key goes to the program) and walks no
multi-key shortcut.

kitty's main-loop timers are fake (FakeTimers): a timer runs only when a test expires it. The Which-key popup opens
through the real float host over the fake kitty, its binary a path the test chooses and its no-fork launch a fake
that keeps the pipe's read end as the binary would hold it (FakeNoFork); kitty's launch of the overlay moves focus to
it, as kitty's does.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
from collections.abc import Callable, Generator, Hashable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import Final, Literal, NamedTuple

import float_fakes
from float_fakes import OTHER_PANE_ID, OVERLAY_ID, PANE_ID, ActionRunningBoss
from kitty_float.host import KittyWindow
from kitty_remote.live_testing import CTRL, FUNCTIONAL_KEYS, SHIFT
from kitty_workspaces.snapshot_fakes import FakeKittyTab, FakeTabManager
from leader_chord.chord_code import ChordSpecFile
from leader_chord.chords import Chords, ChordSource
from leader_chord.launcher import Launcher
from leader_chord.level import UNKNOWN_COUNTS, CountSource, NumberedCounts
from leader_chord.mode import ModeInternals, RootShortcut, SingleKey
from leader_chord.popup import Popups, PopupWorld
from leader_chord.trace import Tracing
from leader_chord_kitten import LEADER_KEY
from pickers.json_object import JsonObject, parse_json

REPO: Final = Path(__file__).resolve().parents[3]
LEVEL_FIXTURES: Final = REPO / "crates" / "which_key" / "tests" / "fixtures"
"""The level message's fixtures, shared with the Rust crate's contract test."""
CHORD_SPEC: Final = REPO / "kittens" / "which_key_spec.py"
MODE_NAME: Final = "leader_chord_test"
KEY_ACTION: Final = "kitten leader_chord_kitten.py key {}"
"""The test chords' key action, its key name filled in."""
SHORTCUT_ACTION: Final = "kitten leader_chord_kitten.py shortcut {}"
"""The test chords' shortcut action, the root shortcut's own action filled in (unencoded: encoding is the kitten's)."""
ENDING_KEYS: Final = ("escape", "backspace", LEADER_KEY)
"""The keys that end a chord at the root: Esc, Backspace, and the Leader key pressed again."""


def level_fixture(name: str) -> str:
    """The level message fixture `name` (LEVEL_FIXTURES)."""
    return (LEVEL_FIXTURES / name).read_text(encoding="utf-8")


ERROR_TITLE: Final = "Leader chord test failed"
TARGET_ID: Final = PANE_ID
"""The Target window: the window with focus at the press, or the one a Picker floats over."""
OTHER_ID: Final = OTHER_PANE_ID
_MODIFIERS: Final = {"shift": SHIFT, "ctrl": CTRL}
_NAMED_KEYS: Final = {"slash": "/", "bar": "|", "minus": "-", "left_bracket": "[", "space": " "}
_MODIFIER_KEYS: Final = {name: FUNCTIONAL_KEYS[name] for name in ("left_shift", "left_control")}
"""The modifier keys: keys kitty never matches against a mode's on_unknown."""
_FUNCTIONAL_KEYS: Final = {**FUNCTIONAL_KEYS, "esc": FUNCTIONAL_KEYS["escape"]}
"""The functional keys the tests press under their kitty names (FUNCTIONAL_KEYS), and Esc's other name `esc`."""
_NATIVE_PREFIX: Final = "XF86"
"""Key names kitty finds only in the keyboard layout (xkb), not among its own key names."""
MS_NS: Final = 1_000_000
"""A millisecond in ns: how far the trace tests' clock moves at every read."""
CLOCKS: Final = (
    "monotonic",
    "monotonic_ns",
    "perf_counter",
    "perf_counter_ns",
    "time",
    "time_ns",
    "process_time",
    "process_time_ns",
    "thread_time",
    "thread_time_ns",
    "clock_gettime",
    "clock_gettime_ns",
)
"""The clocks of Python's time module."""
MISSING_BINARY: Final = REPO / "target" / "no-such-kitty-which-key"
"""The popup's binary unless a test hands one: not installed, so a pause ends the chord with kitty's error window
naming it."""


@dataclass
class FakeTimers:
    """kitty's main-loop timers (kitty.fast_data_types.add_timer, remove_timer): each runs only when a test expires
    it, once, as a one-shot timer does."""

    running: dict[int, tuple[Callable[[int | None], None], float]] = field(
        default_factory=dict[int, tuple[Callable[[int | None], None], float]]
    )
    """The timers neither expired nor removed, by id: each callback and its interval."""
    started: list[float] = field(default_factory=list[float])
    """Every timer's interval, in the order they were added."""
    removed: list[int] = field(default_factory=list[int])
    _ids: int = 0

    def add_timer(self, callback: Callable[[int | None], None], interval: float, repeats: bool, /) -> int:
        assert not repeats, "the fake runs one-shot timers only"
        self._ids += 1
        self.running[self._ids] = (callback, interval)
        self.started.append(interval)
        return self._ids

    def remove_timer(self, timer_id: int, /) -> None:
        self.removed.append(timer_id)
        self.running.pop(timer_id, None)

    def expire(self) -> None:
        """The interval of every running timer passes: each is called with its id, then gone."""
        due, self.running = self.running, {}
        for timer_id, (callback, _interval) in due.items():
            callback(timer_id)


@dataclass
class FakeNoFork:
    """The no-fork launch the popup enters around its overlay's launch: the binary's end of the pipe, as the binary
    holds it once started (a copy of the read end, so it outlives kitty's process closing its own)."""

    binary_ends: list[int] = field(default_factory=list[int])
    """The binary's end of each popup's pipe, in order; the test closes them (close_binary_ends)."""

    @contextmanager
    def launching(self, pipe: int) -> Generator[None]:
        self.binary_ends.append(os.dup(pipe))
        yield

    def close_binary_ends(self) -> None:
        for end in self.binary_ends:
            os.close(end)
        self.binary_ends.clear()


class FakeKey(NamedTuple):
    """kitty.fast_data_types.SingleKey."""

    mods: int
    is_native: bool
    key: int


def parse_shortcut(name: str) -> FakeKey:
    """kitty's parse_shortcut for the key names the tests use: `shift+` and `ctrl+` modifiers, then one character,
    one of kitty's character key names, or a functional key the tests press. As in kitty, another modifier raises
    ValueError (InvalidMods), an xkb name is a native key, and any other name is no key (key 0)."""
    *modifiers, rest = name.split("+")
    if any(modifier not in _MODIFIERS for modifier in modifiers):
        raise ValueError("Invalid shortcut")
    mods = sum(_MODIFIERS[modifier] for modifier in set(modifiers))
    if rest.startswith(_NATIVE_PREFIX):
        return FakeKey(mods, True, 1)
    if rest in _FUNCTIONAL_KEYS:
        return FakeKey(mods, False, _FUNCTIONAL_KEYS[rest])
    character = _NAMED_KEYS.get(rest, rest)
    return FakeKey(mods, False, ord(character) if len(character) == 1 else 0)


@dataclass
class FakeMode:
    """kitty.options.utils.KeyboardMode, with kitty's defaults."""

    name: str
    keymap: dict[SingleKey, list[object]] = field(default_factory=dict[SingleKey, list[object]])
    on_unknown: str = "beep"
    on_action: str = "keep"


class FakeFallback(Enum):
    """kitty.options.utils.KeyFallbackType."""

    shifted = "shifted"
    alternate = "alternate"


@dataclass(frozen=True)
class FakeKeyMapOptions:
    """kitty.options.utils.KeyMapOptions."""

    allow_fallback: tuple[FakeFallback, ...] = (FakeFallback.shifted,)


@dataclass(frozen=True)
class FakeKeyDefinition:
    """kitty.options.utils.KeyDefinition, as kitty 0.51.1 declares it: an action on a key."""

    is_sequence: bool = False
    trigger: SingleKey = FakeKey(0, False, 0)
    rest: tuple[SingleKey, ...] = ()
    definition: str = ""
    options: FakeKeyMapOptions = FakeKeyMapOptions()


def _key_definition(trigger: SingleKey, definition: str) -> FakeKeyDefinition:
    return FakeKeyDefinition(trigger=trigger, definition=definition)


def _shortcut_definition(shortcut: RootShortcut, action: str) -> FakeKeyDefinition:
    assert isinstance(shortcut, FakeKeyDefinition), shortcut
    return dataclasses.replace(shortcut, definition=action)


@dataclass
class FakeRootMode:
    """kitty's root keyboard mode (Boss.mappings.keyboard_modes['']): kitty.conf's maps, by their first key."""

    keymap: dict[SingleKey, list[FakeKeyDefinition]] = field(default_factory=dict[SingleKey, list[FakeKeyDefinition]])


MODE_INTERNALS: Final = ModeInternals(FakeMode, _key_definition, parse_shortcut, _shortcut_definition)
"""The fake kitty's mode internals."""


def mode_internals() -> ModeInternals:
    """The fake kitty's mode internals, as load_mode_internals loads the running kitty's."""
    return MODE_INTERNALS


def _unused_definition(_definition: str) -> None:
    raise AssertionError("kitty ran a definition of a mode the test pushed nothing into")


@dataclass
class FakeMappings:
    """kitty's Boss.mappings: its keyboard mode stack, and its key dispatch against the top mode."""

    keyboard_mode_stack: list[FakeMode] = field(default_factory=list[FakeMode])
    keyboard_modes: dict[str, FakeRootMode] = field(default_factory=lambda: {"": FakeRootMode()})
    """kitty's root mode alone: the fake has no modes of kitty.conf's own (`map --new-mode`)."""
    run: Callable[[str], None] = _unused_definition
    """How kitty runs a matched definition: Boss.combine, which runs the launcher's kitten."""
    bells: int = 0

    @property
    def root(self) -> dict[SingleKey, list[FakeKeyDefinition]]:
        """kitty's root shortcuts (kitty.conf's maps), by their first key."""
        return self.keyboard_modes[""].keymap

    def map(self, key: str, *definitions: str) -> None:
        """kitty.conf's `map key definition`, once per definition in order: the last one is the one kitty runs."""
        trigger = parse_shortcut(key)
        self.root[trigger] = [
            *self.root.get(trigger, ()),
            *(FakeKeyDefinition(trigger=trigger, definition=d) for d in definitions),
        ]

    def unmap(self, key: str) -> None:
        """kitty.conf's maps of `key` deleted: kitty runs nothing for it at the root."""
        del self.root[parse_shortcut(key)]

    def reload_config(self) -> None:
        """kitty.conf read again, as Mappings.update_keymap does: kitty's root shortcuts in a new mapping, a copy of
        the old one, in a new root mode; the old mapping never changes again. A test edits kitty.conf by mapping or
        unmapping after this, on the new mapping, as kitty never changes a mapping a press may have read."""
        self.keyboard_modes = {**self.keyboard_modes, "": FakeRootMode(dict(self.root))}

    def _push_keyboard_mode(self, mode: FakeMode) -> None:
        self.keyboard_mode_stack.append(mode)

    def pop_keyboard_mode_if_is(self, name: str) -> bool:
        if self.keyboard_mode_stack and self.keyboard_mode_stack[-1].name == name:
            self.keyboard_mode_stack.pop()
        return False

    def dispatch_possible_special_key(self, ev: str) -> bool:
        """Dispatch the key named `ev` as kitty does; whether a mode took it (else it goes to the program)."""
        if not self.keyboard_mode_stack:
            return False
        mode = self.keyboard_mode_stack[-1]
        key = parse_shortcut(ev)
        definitions = mode.keymap.get(key)
        if definitions is None:
            return key.key not in _MODIFIER_KEYS.values() and self._unknown(mode)
        definition = definitions[-1]
        assert isinstance(definition, FakeKeyDefinition), definition
        self.run(definition.definition)
        return True

    def _unknown(self, mode: FakeMode) -> bool:
        match mode.on_unknown:
            case "ignore":
                pass
            case "beep":
                self.ring_bell()
            case other:
                raise ValueError(f"the fake kitty has no on_unknown {other!r}")
        return True

    def ring_bell(self) -> None:
        """Mappings.ring_bell: one bell, counted."""
        self.bells += 1


@dataclass
class TabBarTabManager(FakeTabManager):
    """kitty's tabs of one OS window with its `tabs_to_be_shown_in_tab_bar`: every tab but the ones `tab_bar_filter`
    hides (`hidden`, by tab id)."""

    hidden: frozenset[int] = field(default_factory=frozenset[int])

    @property
    def tabs_to_be_shown_in_tab_bar(self) -> Iterator[FakeKittyTab]:
        return (tab for tab in self.tabs if tab.id not in self.hidden)


@dataclass
class ChordBoss(ActionRunningBoss):
    """kitty's Boss as the launcher uses it: running actions, the error window, its mode stack, and each OS window's
    tabs."""

    mappings: FakeMappings = field(default_factory=FakeMappings)
    os_window_map: dict[int, TabBarTabManager] = field(default_factory=dict[int, TabBarTabManager])
    """Each OS window's tabs, by OS window id; none unless a test adds them."""
    active_tab_manager: TabBarTabManager | None = None
    """The tabs of the OS window kitty acts on: the focused one, else the last focused one."""
    stack_depths: list[int] = field(default_factory=list[int])
    """How many modes were on kitty's stack each time an action ran, in order."""
    active_window_id: int | None = TARGET_ID
    """kitty's active window: the one it sends the keys no mode takes to, and runs an action given no window against."""

    def combine(self, action_definition: str, window_for_dispatch: KittyWindow | None = None) -> bool:
        self.stack_depths.append(len(self.mappings.keyboard_mode_stack))
        return super().combine(action_definition, window_for_dispatch)


class Kitty:
    """A kitty with two windows, the Target window focused, its key dispatch, the float host on the Target window's
    tab (`floats`, where a Picker floats), and the launcher with chords from `source`."""

    def __init__(self, source: ChordSource) -> None:
        self.floats = float_fakes.Kitty()
        self.target = self.floats.pane
        self.target.is_focused = True
        self.boss = ChordBoss(self.floats.boss.window_id_map)
        self.floats.boss = self.boss
        self.boss.mappings.run = self._run
        self.source = source
        self.timers = FakeTimers()
        self.no_fork = FakeNoFork()
        # kitty makes a launched overlay its tab's active window inside the launch (window_list.py:738-746).
        launch = self.floats.internals.launch

        def launch_focused(boss: object, args: Sequence[str], tab: object) -> KittyWindow | None:
            overlay = launch(boss, args, tab)  # pyright: ignore[reportArgumentType] -- the fake's own boss and tab
            self.move_focus(OVERLAY_ID)
            return overlay

        self.floats.internals = dataclasses.replace(self.floats.internals, launch=launch_focused)
        self.popups = Popups(
            self.timers, MISSING_BINARY, lambda: PopupWorld(self.floats.internals, self.no_fork.launching)
        )
        """The popups the next build loads: the binary missing until a test hands one."""
        self.launcher = Launcher()
        self.received: dict[int, list[str]] = {TARGET_ID: [], OTHER_ID: [], OVERLAY_ID: []}
        """The keys that reached each window's program, in order."""
        self.program = self.received[TARGET_ID]
        """The keys that reached the Target window's program, in order."""
        self.traced: tuple[Callable[[], int], Path] | None = None
        """The trace's clock and log while kitty runs with the trace on; None while it is off."""

    @property
    def stack(self) -> list[FakeMode]:
        return self.boss.mappings.keyboard_mode_stack

    @property
    def active(self) -> int:
        """kitty's active window (ChordBoss.active_window_id), which every test of the fake keeps."""
        active = self.boss.active_window_id
        if active is None:
            raise LookupError("the fake kitty has no active window")
        return active

    def press(self) -> None:
        """The Leader chord's key, with the Target window focused."""
        self.press_in(TARGET_ID)

    def press_in(self, window_id: int) -> None:
        """The Leader chord's key, with window `window_id` focused: kitty hands the launcher that window."""
        self.launcher.press(
            self.boss, window_id, self.source, mode_internals, self.popups_now, ERROR_TITLE, tracing=self.call_tracing()
        )

    def popups_now(self) -> Popups:
        """The popups as a build loads them: `popups` as it is then."""
        return self.popups

    def call_tracing(self) -> Tracing | None:
        """A kitten call's trace, its start stamped on the trace's clock as the kitten stamps it; None while the trace
        is off."""
        if self.traced is None:
            return None
        clock, log = self.traced
        return Tracing(clock(), clock, log)

    def type(self, *keys: str) -> None:
        """Type the keys named `keys` one after another, through kitty's key dispatch."""
        for key in keys:
            if not self.boss.mappings.dispatch_possible_special_key(key):
                self.received[self.active].append(key)

    def window(self, window_id: int) -> float_fakes.FakeWindow:
        return self.boss.window_id_map[window_id]

    def move_focus(self, window_id: int) -> None:
        """kitty giving window `window_id` keyboard focus, as it does for a click into another pane
        (Boss.switch_focus_to_in_active_tab, then WindowList.notify_on_active_window_change) and for a tab switch (the
        tab manager's active_tab_idx setter): the window active till now loses focus, then that one gains it."""
        previous, self.boss.active_window_id = self.active, window_id
        self.window(previous).focus_changed(False)
        self.window(window_id).focus_changed(True)

    def os_window_focus(self, focused: bool) -> None:
        """The compositor's focus callback for kitty's OS window (Boss.on_focus): the active window's focus changes;
        `False` is another app taking focus."""
        self.window(self.active).focus_changed(focused)

    def close_window(self, window_id: int, *, requested: bool = True) -> None:
        """Window `window_id` closing as kitty closes a window whose program exited (Boss.on_child_death): out of the
        window map, its close actions, destroyed (its close watchers, the close event's cause `closed` when the close
        was `requested`, else `program_exit`); then the other window, active, gains focus."""
        window = self.boss.window_id_map.pop(window_id)
        window.close()
        window.destroy({"reason": "window", "cause": "closed" if requested else "program_exit"})
        if self.active == window_id:
            self.boss.active_window_id = next(
                other for other in (TARGET_ID, OTHER_ID) if other in self.boss.window_id_map
            )
            self.window(self.active).focus_changed(True)

    def close_marked(self) -> None:
        """kitty's next pass of its main loop: each window marked for close (Boss.mark_window_for_close) and still open
        closes (close_window, as Boss.on_child_death), leaves the tab's group and the tab is laid out again; then the
        later tick runs what the closes left for it, and what that leaves (float_fakes.Kitty.tick)."""
        marked, self.boss.closing = self.boss.closing, []
        for window in marked:
            still_open = self.boss.window_id_map.get(window.id)
            if still_open is not None and still_open is window:
                self._remove(still_open, requested=True)
        self.floats.tick()

    def popup_binary_exits(self) -> None:
        """The popup's binary exits (it read end-of-file, crashed or was killed) and kitty removes its overlay unasked,
        as it removes any window whose program exited, its close event's cause `program_exit` (close_window); then
        kitty's next pass (close_marked)."""
        self._remove(self.window(OVERLAY_ID), requested=False)
        self.close_marked()

    def _remove(self, window: float_fakes.FakeWindow, *, requested: bool) -> None:
        """`window` closing (close_window), out of the tab's group, and the tab laid out again."""
        self.close_window(window.id, requested=requested)
        tab = self.floats.tab
        tab.group = [member for member in tab.group if member is not window]
        tab.relayout()

    def close_tab(self) -> None:
        """kitty's tab closing (Tab.destroy): each window destroyed with no close actions, its close event kitty's for
        a close requested, the popup's overlay first when open (as observed: kitty destroys a tab's windows in its own
        order), then out of the window map."""
        self._destroy_all({"reason": "window", "cause": "closed"})

    def close_os_window(self) -> None:
        """kitty's OS window closing (Boss.on_os_window_closed, then Tab.destroy): each window destroyed with no close
        actions, the popup's overlay first when open, then out of the window map."""
        self._destroy_all({"reason": "os_window", "cause": "closed"})

    def _destroy_all(self, close_event: dict[str, str]) -> None:
        for window_id in (OVERLAY_ID, TARGET_ID, OTHER_ID):
            window = self.boss.window_id_map.pop(window_id, None)
            if window is not None:
                window.destroy(close_event)

    def _run(self, definition: str) -> None:
        shortcut = definition.removeprefix(SHORTCUT_ACTION.format(""))
        if shortcut != definition:
            self.launcher.shortcut(self.boss, self.active, MODE_NAME, shortcut, tracing=self.call_tracing())
            return
        action, _, key = definition.rpartition(" ")
        assert f"{action} {{}}" == KEY_ACTION, definition
        self.launcher.key(self.boss, self.active, MODE_NAME, key, ERROR_TITLE, tracing=self.call_tracing())


def global_close_watcher(_boss: object, _window: object, _event: object) -> None:
    """A close watcher kitty copies into every window (the user's workspace watcher among them)."""


def hooks(window: float_fakes.FakeWindow) -> tuple[list[object], list[object]]:
    """What is hung on `window`'s focus actions and close watchers."""
    return list[object](window.actions_on_focus_change), list[object](window.watchers.on_close)


def lines_of(log: Path) -> list[JsonObject]:
    """The trace lines in `log`, parsed; none while there is no log."""
    if not log.exists():
        return []
    parsed = [parse_json(line) for line in log.read_text().splitlines()]
    whole = [line for line in parsed if isinstance(line, JsonObject)]
    assert len(whole) == len(parsed), parsed
    return whole


PALETTE: Final = "kitten picker_kitten.py commands"
"""The Command palette's action, as a chord names it."""
PALETTE_KIND: Final = ("picker", "commands")
"""The Command palette's float kind, as the fake kitty opens it."""


def picker_kitten(kitty: Kitty, argv: tuple[str, ...]) -> Callable[[KittyWindow], KittyWindow | None]:
    """The Pickers' kitten as `combine` runs it: the Picker of kind `argv` claims the window it runs against; what the
    open answered."""
    return lambda window: kitty.floats.open(argv, window.id)


def unknown_counts(_target_window_id: int) -> NumberedCounts:
    """A count source that knows neither count."""
    return UNKNOWN_COUNTS


@dataclass
class RecordingCounts:
    """A count source answering `counts` to every read, recording the Target window id each read was for."""

    counts: NumberedCounts = UNKNOWN_COUNTS
    reads: list[int] = field(default_factory=list[int])

    def __call__(self, target_window_id: int) -> NumberedCounts:
        self.reads.append(target_window_id)
        return self.counts


def chord_spec_file(scratch: Path, spec: Sequence[object], counts: CountSource = unknown_counts) -> ChordSpecFile:
    """Chord spec `spec` as the kitten hands it to the launcher: a copy of kittens/ in `scratch`, its Chord spec
    holding `spec` alone, which a test may edit; its levels' numbered rows following `counts`."""
    kittens = scratch / "kittens"
    shutil.copytree(CHORD_SPEC.parent, kittens, ignore=shutil.ignore_patterns("__pycache__"))
    edit_chord_spec(kittens / CHORD_SPEC.name, f"SPEC[:] = {list(spec)!r}")
    return ChordSpecFile(
        kittens / CHORD_SPEC.name, MODE_NAME, KEY_ACTION.format, SHORTCUT_ACTION.format, LEADER_KEY, counts
    )


def edit_chord_spec(spec: Path, line: str) -> None:
    """Edit the Chord spec in file `spec` as a user would, ending it in `line`: its size changes, so its stamp does
    whatever the file system's timestamp resolution."""
    with spec.open("a") as chord_spec:
        chord_spec.write(f"\n{line}\n")


@dataclass
class MemoryChords:
    """A source of `chords`, held in memory: its stamp is how many times a test edited them; a load raises
    `failure` while it is set."""

    chords: Chords
    edits: int = 0
    failure: Exception | None = None

    def stamp(self) -> int:
        return self.edits

    def load(self) -> Chords:
        if self.failure is not None:
            raise self.failure
        return self.chords


@dataclass
class CountingSource:
    """`inner`, with the chords of each of its loads kept in order: how many times the launcher built the mode."""

    inner: ChordSource
    loaded: list[Chords] = field(default_factory=list[Chords])

    def stamp(self) -> Hashable:
        return self.inner.stamp()

    def load(self) -> Chords:
        chords = self.inner.load()
        self.loaded.append(chords)
        return chords


def kitty_options_utils(**changed: object) -> dict[str, ModuleType]:
    """sys.modules entries for a kitty whose kitty.options.utils is 0.51.1's as the mode uses it, with `changed`
    attributes replaced (None removes one), and whose main-loop timers (kitty.fast_data_types) never run."""
    timers = FakeTimers()
    fast_data_types = ModuleType("kitty.fast_data_types")
    for name, timer_function in (("add_timer", timers.add_timer), ("remove_timer", timers.remove_timer)):
        setattr(fast_data_types, name, timer_function)
    utils = ModuleType("kitty.options.utils")
    attributes: dict[str, object] = {
        "KeyboardMode": FakeMode,
        "KeyDefinition": FakeKeyDefinition,
        "KeyFallbackType": FakeFallback,
        "OnUnknown": Literal["beep", "end", "ignore", "passthrough", "passthrough_and_end"],
        "parse_shortcut": parse_shortcut,
        **changed,
    }
    for name, value in attributes.items():
        if value is not None:
            setattr(utils, name, value)
    return {
        "kitty": ModuleType("kitty"),
        "kitty.fast_data_types": fast_data_types,
        "kitty.options": ModuleType("kitty.options"),
        "kitty.options.utils": utils,
    }
