"""Driver for test_mode_keys.py, run under kitty's own interpreter (`kitty +launch mode_keys_driver.py`).

It builds the Leader chord's mode from this checkout's whole Chord spec, the keys that end a chord and this checkout's
kitty.conf's root shortcuts with kitty's real parser (the launcher's load_mode_internals, root_shortcuts and
build_mode, the kitten's shortcut action), then types each chord key's character as a US keyboard sends it and asks
kitty's real matcher (kitty.keys.get_shortcut) which of the mode's keys it hits. Then it pushes the mode onto kitty's
real key dispatch (a
kitty.keys.Mappings with kitty.conf loaded, as kitty's own tests drive it) and hands it one key of each kind: each key
that ends a chord, a text key the Chord spec does not use, a chord key bound only below the root, the bare modifiers,
kitty shortcuts (new tab, pane navigation), and a multi-key kitty shortcut: whole, its first key alone, and its first
key followed by a key that completes nothing; and, with the mode's rule set as while the popup shows, the unused text
key again and Up, a key with no text the mode does not hold. It prints one JSON object (`ModeKeysReport`): the key
names, how many keys the mode holds handing a key back and how many copies of root shortcuts it holds, the root
shortcuts whose copy does not hand back their own action on their own keys and map options, per key name the
character typed and the key name the matched definition hands back (null when none matched), and per key handed to
the dispatch what kitty did with it; and the keys the build left out, if any, as `error`. No kitty window opens and
no running kitty is touched.
"""

from __future__ import annotations

import importlib
import json
import string
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Final, Protocol, TypedDict, cast

REPO: Final = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))

from chord_keys import display_key  # noqa: E402 -- scripts/ is on sys.path only now
from kitty_remote.live_testing import KeyPress  # noqa: E402
from leader_chord.chord_code import ChordSpecFile  # noqa: E402
from leader_chord.chords import Chords, chord_key_names  # noqa: E402
from leader_chord.kitten_arguments import shortcut_action, shortcut_definition  # noqa: E402
from leader_chord.level import UNKNOWN_COUNTS, NumberedCounts  # noqa: E402
from leader_chord.mode import (  # noqa: E402
    KittyMode,
    ModeInternals,
    RootShortcut,
    RootShortcuts,
    SingleKey,
    build_mode,
    load_mode_internals,
    mode_stack,
    root_shortcuts,
    set_unknown_key_rule,
)
from leader_chord_kitten import LEADER_KEY  # noqa: E402

CHORD_SPEC: Final = REPO / "kittens" / "which_key_spec.py"
KITTY_CONF: Final = REPO / "kitty.conf"
KITTEN: Final = str(REPO / "scripts" / "leader_chord_kitten.py")
KEY_ACTION_PREFIX: Final = "hand back "
SHORTCUT_HANDED_BACK: Final = "shortcut "
"""Heads a root shortcut's own action, as the mode's copy of it handed it back."""
UNUSED_TEXT_KEY: Final = "unused text key"
UNUSED_TEXT_KEY_SHOWN: Final = "unused text key, the popup showing"
NO_TEXT_KEY_SHOWN: Final = "up, the popup showing"
"""Up, a key that types no text and that the mode does not hold, dispatched with the popup showing."""
POPUP_SHOWING: Final = (UNUSED_TEXT_KEY_SHOWN, NO_TEXT_KEY_SHOWN)
"""The keys handed to the dispatch with the mode's rule for a key it does not hold set as while the popup shows."""
BELOW_THE_ROOT_ONLY: Final = "chord key below the root only"
MODIFIER_KEYS: Final = ("left_shift", "left_control")
SHORTCUTS: Final = ("ctrl+shift+t", "alt+h")
"""kitty.conf's new-tab and pane-navigation shortcuts, handed to the dispatch under their own names."""
MULTI_KEY: Final = "multi-key shortcut"
MULTI_KEY_FIRST: Final = "multi-key shortcut's first key"
MULTI_KEY_UNFINISHED: Final = "multi-key shortcut's first key, then a key that completes nothing"


class Dispatched(TypedDict):
    """What kitty's key dispatch did with one key, the mode on top of its stack."""

    key: str
    """The key's name."""
    consumed: bool
    """Whether kitty kept the key from the window."""
    handed_back: list[str]
    """The key names the mode's definitions handed back, in order; a root shortcut's own action, headed
    `shortcut `, for its copy."""
    mode_on_stack: bool
    stack: list[str]
    """The names of the modes on kitty's stack afterwards, bottom first."""
    stack_once_taken_off: list[str]
    """The names of the modes left on kitty's stack once the launcher then took the mode off (ModeStack.take_off), as
    a focus loss of the Target window does, bottom first."""
    bells: int


class ModeKeysReport(TypedDict):
    names: list[str]
    ending_keys: list[str]
    mode_keys: int
    """How many keys the mode holds handing a key back: chord keys and keys that end a chord."""
    root_shortcut_copies: int
    """How many keys the mode holds a copy of kitty's root shortcuts on."""
    copies_changed: list[str]
    """Each root shortcut whose copy does not hand back its own action on its own keys and map options."""
    multi_key: str | None
    """The action of the first of kitty.conf's root shortcuts taking two keys whose first key the mode holds a copy
    of: the multi-key shortcut handed to the dispatch."""
    typed: dict[str, tuple[str, str | None]]
    dispatched: dict[str, Dispatched]
    error: str | None


class _Definition(Protocol):
    @property
    def definition(self) -> str: ...


class _KeyAction(Protocol):
    """kitty.types.KeyAction, as kitty parses an action."""

    @property
    def func(self) -> str: ...
    @property
    def args(self) -> tuple[object, ...]: ...


class _FastDataTypes(Protocol):
    """kitty.fast_data_types, as this driver uses it."""

    GLFW_FKEY_LEFT_SHIFT: int
    GLFW_FKEY_LEFT_CONTROL: int
    GLFW_MOD_CONTROL: int

    def KeyEvent(self, *, key: int, shifted_key: int, mods: int, text: str) -> object: ...


class _KittyKeys(Protocol):
    """kitty.keys, as this driver uses it."""

    def get_shortcut(self, keymap: Mapping[object, list[_Definition]], ev: object) -> Sequence[_Definition] | None: ...


class _Dispatch(Protocol):
    """A kitty.keys.Mappings that records what it runs (_recording_mappings)."""

    actions: list[str]
    bells: int
    keyboard_mode_stack: list[KittyMode]

    def dispatch_possible_special_key(self, ev: object) -> bool: ...


def key_action(key: str) -> str:
    return f"{KEY_ACTION_PREFIX}{key}"


def no_counts(_target_window_id: int) -> NumberedCounts:
    """The count source of chords the driver builds no level from."""
    return UNKNOWN_COUNTS


def handed_back(action: str) -> str:
    """What the mode's action `action` hands back: a key name, or a root shortcut's own action headed `shortcut `,
    read from the kitten's arguments as kitty parses them (kitty.options.utils.parse_key_action)."""
    if action.startswith(KEY_ACTION_PREFIX):
        return action.removeprefix(KEY_ACTION_PREFIX)
    parse = cast("Callable[[str], _KeyAction]", importlib.import_module("kitty.options.utils").parse_key_action)
    parsed = parse(action)
    match parsed.func, parsed.args:
        case "kitten", (str(), "shortcut", str(encoded)):
            return SHORTCUT_HANDED_BACK + shortcut_definition(encoded)
        case _:
            return action


def pressed(keys: _FastDataTypes, key: SingleKey) -> object:
    """The key event of pressing `key` with its modifiers."""
    return keys.KeyEvent(key=key.key, shifted_key=0, mods=key.mods, text="")


def typed_on_us_keyboard(keys: _FastDataTypes, character: str) -> object:
    """The key event a US keyboard sends for `character` (KeyPress.typing)."""
    press = KeyPress.typing(character)
    return keys.KeyEvent(key=press.key, shifted_key=press.shifted_key, mods=press.mods, text=press.text)


def _recording_mappings() -> type[_Dispatch]:
    """kitty's real kitty.keys.Mappings, kitty's own options loaded, recording the actions it runs and the bells it
    rings instead of running them (as kitty_tests/keys.py drives it)."""
    mappings = cast("type", importlib.import_module("kitty.keys").Mappings)
    options = cast("object", importlib.import_module("kitty.config").load_config(str(KITTY_CONF)))

    def init(self: _Dispatch) -> None:
        self.actions = []
        self.bells = 0
        mappings.__init__(self)

    def combine(self: _Dispatch, action_definition: str) -> bool:
        self.actions.append(action_definition)
        return True

    def ring_bell(self: _Dispatch) -> None:
        self.bells += 1

    def get_options(_self: _Dispatch) -> object:
        return options

    def no_global_shortcuts(_self: _Dispatch, _options: object) -> dict[str, object]:
        return {}

    def nothing(*_args: object, **_kwargs: object) -> None:
        return None

    methods: dict[str, object] = {
        "__init__": init,
        "combine": combine,
        "ring_bell": ring_bell,
        "get_options": get_options,
        "get_active_window": nothing,
        "debug_print": nothing,
        "set_ignore_os_keyboard_processing": nothing,
        "set_cocoa_global_shortcuts": no_global_shortcuts,
    }
    return cast("type[_Dispatch]", type("RecordingMappings", (mappings,), methods))


def is_copy(definitions: Sequence[_Definition]) -> bool:
    """Whether a key's `definitions` in the mode are copies of root shortcuts, not a chord key or a key ending a
    chord."""
    return not definitions[0].definition.startswith(KEY_ACTION_PREFIX)


def each_root_shortcut(shortcuts: RootShortcuts) -> Iterator[RootShortcut]:
    return (shortcut for on_key in shortcuts.values() for shortcut in on_key)


def multi_key(shortcuts: RootShortcuts, mode: KittyMode) -> RootShortcut | None:
    """The first of kitty.conf's root shortcuts taking two keys whose first key the mode holds a copy of."""
    keymap = cast("Mapping[SingleKey, Sequence[_Definition]]", mode.keymap)
    return next(
        (s for s in each_root_shortcut(shortcuts) if s.is_sequence and len(s.rest) == 1 and is_copy(keymap[s.trigger])),
        None,
    )


def multi_key_events(
    shortcuts: RootShortcuts, shortcut: RootShortcut, keys: _FastDataTypes
) -> dict[str, tuple[str, tuple[object, ...]]]:
    """The presses of `shortcut`, a multi-key shortcut: whole, its first key alone, and its first key then a text key
    that is the second key of no multi-key shortcut."""
    first, second = (pressed(keys, key) for key in (shortcut.trigger, *shortcut.rest))
    seconds = {other.rest[0].key for other in each_root_shortcut(shortcuts) if other.rest}
    completes_nothing = next(character for character in string.ascii_lowercase if ord(character) not in seconds)
    return {
        MULTI_KEY: (shortcut.definition, (first, second)),
        MULTI_KEY_FIRST: (shortcut.definition, (first,)),
        MULTI_KEY_UNFINISHED: (shortcut.definition, (first, typed_on_us_keyboard(keys, completes_nothing))),
    }


def dispatched(
    chords: Chords, names: Sequence[str], internals: ModeInternals, shortcuts: RootShortcuts
) -> dict[str, Dispatched]:
    """Each kind of key handed to kitty's real key dispatch, a fresh mode on top of its stack each time."""
    keys = cast("_FastDataTypes", importlib.import_module("kitty.fast_data_types"))
    recording = _recording_mappings()
    events: dict[str, tuple[str, tuple[object, ...]]] = {}
    for name in (*chords.ending_keys, *SHORTCUTS):
        events[name] = (name, (pressed(keys, internals.parse_shortcut(name)),))
    unused = next(character for character in string.ascii_lowercase + string.digits if character not in names)
    events[UNUSED_TEXT_KEY] = (unused, (typed_on_us_keyboard(keys, unused),))
    events[UNUSED_TEXT_KEY_SHOWN] = events[UNUSED_TEXT_KEY]
    events[NO_TEXT_KEY_SHOWN] = ("up", (pressed(keys, internals.parse_shortcut("up")),))
    below = next(name for name in names if name not in chords.trie.order)
    events[BELOW_THE_ROOT_ONLY] = (below, (typed_on_us_keyboard(keys, display_key(below)),))
    events["left_shift"] = (
        "left_shift",
        (keys.KeyEvent(key=keys.GLFW_FKEY_LEFT_SHIFT, shifted_key=0, mods=0, text=""),),
    )
    events["left_control"] = (
        "left_control",
        (keys.KeyEvent(key=keys.GLFW_FKEY_LEFT_CONTROL, shifted_key=0, mods=keys.GLFW_MOD_CONTROL, text=""),),
    )
    if (shortcut := multi_key(shortcuts, build_mode(chords, names, internals, shortcuts).mode)) is not None:
        events.update(multi_key_events(shortcuts, shortcut, keys))
    report: dict[str, Dispatched] = {}
    for label, (name, presses) in events.items():
        dispatch = recording()
        mode: KittyMode = build_mode(chords, names, internals, shortcuts).mode
        stack = mode_stack(SimpleNamespace(mappings=dispatch))  # a Boss, as the launcher reaches kitty's stack
        stack.push(mode)
        # set once the mode is on kitty's stack, as the popup's open sets it: kitty reads it from the mode at each key
        set_unknown_key_rule(mode, popup_shows=label in POPUP_SHOWING)
        consumed = [dispatch.dispatch_possible_special_key(event) for event in presses][-1]
        handed = [handed_back(action) for action in dispatch.actions]
        mode_on_stack = mode in dispatch.keyboard_mode_stack
        on_stack = [pushed.name for pushed in dispatch.keyboard_mode_stack]
        stack.take_off(mode)
        report[label] = {
            "key": name,
            "consumed": consumed,
            "handed_back": handed,
            "mode_on_stack": mode_on_stack,
            "stack": on_stack,
            "stack_once_taken_off": [left.name for left in dispatch.keyboard_mode_stack],
            "bells": dispatch.bells,
        }
    return report


def copies_changed(shortcuts: RootShortcuts, mode: KittyMode) -> list[str]:
    """The action of each root shortcut of `shortcuts` whose copy in the mode (a chord key or a key ending a chord
    aside) does not hand back that action on the shortcut's own keys and map options."""
    keymap = cast("Mapping[SingleKey, Sequence[RootShortcut]]", mode.keymap)
    changed: list[str] = []
    for key, on_key in shortcuts.items():
        if not is_copy(copies := keymap[key]):
            continue
        for shortcut, copy in zip(on_key, copies, strict=True):
            kept = (copy.is_sequence, copy.trigger, copy.rest, copy.options)
            same = (shortcut.is_sequence, shortcut.trigger, shortcut.rest, shortcut.options)
            if kept != same or handed_back(copy.definition) != SHORTCUT_HANDED_BACK + shortcut.definition:
                changed.append(shortcut.definition)
    return changed


def report() -> ModeKeysReport:
    source = ChordSpecFile(
        CHORD_SPEC, "leader_chord_test", key_action, partial(shortcut_action, KITTEN), LEADER_KEY, no_counts
    )
    chords = source.load()
    names = chord_key_names(chords.trie)
    internals = load_mode_internals()
    shortcuts = root_shortcuts(SimpleNamespace(mappings=_recording_mappings()()))  # a Boss, as the launcher has
    built = build_mode(chords, names, internals, shortcuts)
    mode = built.mode
    keys = cast("_FastDataTypes", importlib.import_module("kitty.fast_data_types"))
    get_shortcut = cast("_KittyKeys", importlib.import_module("kitty.keys")).get_shortcut
    keymap = cast("Mapping[object, list[_Definition]]", mode.keymap)
    typed: dict[str, tuple[str, str | None]] = {}
    for name in names:
        character = display_key(name)
        matched = get_shortcut(keymap, typed_on_us_keyboard(keys, character))
        hits = [definition.definition.removeprefix(KEY_ACTION_PREFIX) for definition in matched or ()]
        typed[name] = (character, hits[0] if len(hits) == 1 else None)
    held = sum(1 for definitions in keymap.values() if not is_copy(definitions))
    shortcut = multi_key(shortcuts, mode)
    return {
        "names": names,
        "ending_keys": list(chords.ending_keys),
        "mode_keys": held,
        "root_shortcut_copies": len(keymap) - held,
        "copies_changed": copies_changed(shortcuts, mode),
        "multi_key": None if shortcut is None else shortcut.definition,
        "typed": typed,
        "dispatched": dispatched(chords, names, internals, shortcuts),
        "error": "\n".join(built.unreadable) or None,
    }


if __name__ == "__main__":
    print(json.dumps(report()))
