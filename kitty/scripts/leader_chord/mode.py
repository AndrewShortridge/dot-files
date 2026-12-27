"""The mode: the kitty keyboard mode the launcher pushes, so kitty itself reads a Leader chord's keys.

It holds one key definition per key name the chords use, at every level, and one per key that ends a chord (Esc,
Backspace, the Leader key), each running the action that hands that key back to the launcher, which decides what it
does. kitty reads each name as kitty.conf's `map` does (`parse_shortcut`) and matches a key
against the mode before any window sees it (`Mappings.dispatch_possible_special_key`, the top mode first), with its
shifted fallback: `|` typed as `shift+\\` matches `bar`. The mode is built from an object, so kitty.conf declares no
mode for it (`Mappings._push_keyboard_mode` takes the object, as kitty's own visual window select does).

With a mode on its stack kitty consults only that mode's keys, so the mode also holds a copy of kitty's root
shortcuts (kitty.conf's maps, as kitty matches them with no mode on its stack), taken as the mode is built: each on
the same key or keys and with the same map options as kitty's own, so kitty still picks the definition that applies
(the last one, `--when-focus-on` judged against the active window) and walks a multi-key shortcut itself, but each
running the action that hands the shortcut's own action back to the launcher, which ends the chord and then runs it.
A chord key or a key that ends a chord wins on every key it shares with a root shortcut.

Any other key is dropped by kitty's own rule for a key the mode does not hold (`on_unknown`), so a typo leaves the
chord pending and never reaches the Target window's program, and the mode stays: until the Which-key popup shows the
rule is silent (`ignore`), and while it shows it rings the bell (`beep`: kitty calls Mappings.ring_bell, as the
launcher does for a chord key unbound at the level), so a typo then rings once the popup shows. kitty reads
the rule on each key, from the mode object on its stack, which the launcher keeps from chord to chord: the rule is set
in one function (set_unknown_key_rule), silent as the mode is built and as every chord ends, ringing as the popup
opens, so a press always pushes the mode silent. kitty's ringing rule also rings for a key with no text the mode does
not hold (an arrow, Enter, Tab, a function key): kitty has no rule that tells them apart. A modifier pressed alone never
reaches the mode: kitty passes it on to the window before it looks at `on_unknown`, so it leaves the chord pending too,
and rings nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from functools import partial
from operator import attrgetter, methodcaller
from typing import Final, Protocol, cast, get_args

from kitty_float.host import (
    KittyInternalsMissing,
    kitty_attribute,
    kitty_module,
    parameters,
    require_attributes,
    require_fields,
)

from leader_chord.chords import Chords

RELIED_ON_BY: Final = "the Leader chord's launcher (scripts/leader_chord)"
"""How a KittyInternalsMissing raised here names what needs the internal."""
UNKNOWN_KEY_SILENT: Final = "ignore"
"""kitty's rule for a key the mode does not hold until the popup shows: the key is dropped, no bell rings, the mode
stays."""
UNKNOWN_KEY_RINGS: Final = "beep"
"""kitty's rule for a key the mode does not hold while the popup shows: the key is dropped, kitty rings the bell
(Mappings.ring_bell, kitty/keys.py:239-242), the mode stays."""
_KEY_DEFINITION_PARAMETERS: Final = ("is_sequence", "trigger", "rest", "definition", "options")
_MODE_ATTRIBUTES: Final = ("name", "keymap", "on_unknown", "on_action")
_SINGLE_KEY_ATTRIBUTES: Final = ("mods", "is_native", "key")
_MAPPINGS_METHODS: Final = (
    ("_push_keyboard_mode", ("mode",)),
    ("pop_keyboard_mode_if_is", ("name",)),
    ("dispatch_possible_special_key", ("ev",)),
    ("ring_bell", ()),
)
"""The parts of kitty's Boss.mappings the launcher relies on, each with its parameters."""
_ALLOW_FALLBACK: Final = attrgetter("options.allow_fallback")
_KEYBOARD_MODE_STACK: Final = attrgetter("keyboard_mode_stack")
_RING_BELL: Final = methodcaller("ring_bell")
SEQUENCE_MODE: Final = "__sequence__"
"""The mode kitty pushes over the top mode as a key that mode holds starts a multi-key shortcut, holding the keys that
go on with it; kitty takes it off as the sequence ends (Mappings.dispatch_possible_special_key, kitty/keys.py:255-262)."""
_ROOT_MODE: Final = "Boss.mappings.keyboard_modes['']"
"""Where kitty keeps its root shortcuts: the keymap it matches a key against with no mode on its stack."""


class SingleKey(Protocol):
    """Mirrors kitty.fast_data_types.SingleKey: a key with its modifiers, as kitty matches it; hashable."""

    @property
    def mods(self) -> int: ...
    @property
    def is_native(self) -> bool:
        """Whether the key is only a key of this keyboard layout (an xkb name), not a key name kitty knows."""
        ...

    @property
    def key(self) -> int:
        """The key's code; 0 when kitty read no key."""
        ...


class KittyMode(Protocol):
    """Mirrors kitty.options.utils.KeyboardMode, a keyboard mode kitty can push."""

    @property
    def name(self) -> str: ...
    @property
    def keymap(self) -> MutableMapping[SingleKey, list[object]]: ...

    on_unknown: str
    """What a key the mode does not hold does, read by kitty on each key (set_unknown_key_rule)."""
    on_action: str
    """What happens to the mode once a key it holds ran: `keep` leaves it to the launcher."""


class RootShortcut(Protocol):
    """Mirrors kitty.options.utils.KeyDefinition as kitty.conf's `map` made it: one of kitty's root shortcuts."""

    @property
    def is_sequence(self) -> bool:
        """Whether it takes more than one key (`map a>b`)."""
        ...

    @property
    def trigger(self) -> SingleKey: ...
    @property
    def rest(self) -> tuple[SingleKey, ...]:
        """The keys after the first, for a multi-key shortcut."""
        ...

    @property
    def definition(self) -> str:
        """Its action as kitty.conf's `map` writes it, aliases unresolved."""
        ...

    @property
    def options(self) -> object:
        """Its map options (kitty.options.utils.KeyMapOptions): `--when-focus-on`, `--allow-fallback` and the like."""
        ...


RootShortcuts = Mapping[SingleKey, Sequence[RootShortcut]]
"""kitty's root shortcuts by their first key, each key's in kitty.conf's order (kitty.options.utils.KeyMap)."""


@dataclass(frozen=True, slots=True)
class ModeInternals:
    """The kitty internals the mode is built from (load_mode_internals), which change only with a kitty restart; tests
    swap in fakes. kitty's root shortcuts, which a config reload replaces, are not among them (root_shortcuts)."""

    keyboard_mode: Callable[[str], KittyMode]
    """A new, empty keyboard mode with this name (kitty.options.utils.KeyboardMode)."""
    key_definition: Callable[[SingleKey, str], object]
    """The key definition running this action on this key (kitty.options.utils.KeyDefinition)."""
    parse_shortcut: Callable[[str], SingleKey]
    """The key a key name means to kitty, as kitty.conf's `map` reads it (kitty.options.utils.parse_shortcut)."""
    shortcut_definition: Callable[[RootShortcut, str], object]
    """A copy of this root shortcut, on the same key or keys and with the same map options, running this action
    instead (kitty.options.utils.KeyDefinition)."""


@dataclass(frozen=True, slots=True)
class ModeStack:
    """kitty's keyboard mode stack (Boss.mappings), as the launcher uses it."""

    push: Callable[[KittyMode], None]
    """Put the mode on top: kitty matches the next key against it (Mappings._push_keyboard_mode)."""
    pop_if_is: Callable[[str], object]
    """Take the top mode off when it has this name (Mappings.pop_keyboard_mode_if_is)."""
    modes: Callable[[], Sequence[KittyMode]]
    """The modes on kitty's stack now, the top one last (Mappings.keyboard_mode_stack, which kitty rebinds)."""
    ring_bell: Callable[[], None]
    """Ring the bell as kitty's rule for a key the mode does not hold rings it (Mappings.ring_bell, read at each call,
    as kitty's rule calls `self.ring_bell()`): once, unless kitty.conf turns the audio bell off."""

    def take_off(self, mode: KittyMode) -> bool:
        """Take `mode`, this very object, off kitty's stack, with any sequence modes kitty pushed over it for a
        multi-key shortcut part way typed; whether this took it off. Nothing comes off while `mode` is not on the
        stack (a mode of the same name is another copy's) or a mode of anything else is over it."""
        modes = self.modes()
        found = next((index for index in range(len(modes) - 1, -1, -1) if modes[index] is mode), None)
        if found is None:
            return False
        over = modes[found + 1 :]
        if any(other.name != SEQUENCE_MODE for other in over):
            return False
        for _ in over:
            self.pop_if_is(SEQUENCE_MODE)
        self.pop_if_is(mode.name)
        return True


@dataclass(frozen=True, slots=True)
class BuiltMode:
    """The mode build_mode built, and the keys it left out."""

    mode: KittyMode
    unreadable: tuple[str, ...]
    """Why each key the mode cannot hold is not in it, one line per key."""


def load_mode_internals() -> ModeInternals:
    """The running kitty's mode internals; raises KittyInternalsMissing naming the first one missing or changed."""
    utils = kitty_module("kitty.options.utils", RELIED_ON_BY)
    keyboard_mode = cast("Callable[[str], KittyMode]", kitty_attribute(utils, "KeyboardMode", RELIED_ON_BY))
    key_definition = cast("Callable[..., object]", kitty_attribute(utils, "KeyDefinition", RELIED_ON_BY))
    parse_shortcut = cast("Callable[[str], SingleKey]", kitty_attribute(utils, "parse_shortcut", RELIED_ON_BY))
    fallback = cast("type", kitty_attribute(utils, "KeyFallbackType", RELIED_ON_BY))
    shifted = kitty_attribute(fallback, "shifted", RELIED_ON_BY)
    rules = get_args(kitty_attribute(utils, "OnUnknown", RELIED_ON_BY))
    for rule in (UNKNOWN_KEY_SILENT, UNKNOWN_KEY_RINGS):
        if rule not in rules:  # kitty reads an on_unknown it does not know as `end`: a typo would end the chord
            raise KittyInternalsMissing(f"kitty.options.utils.OnUnknown('{rule}')", RELIED_ON_BY)
    name = "kitty.options.utils.KeyDefinition"
    require_fields(name, parameters(key_definition), _KEY_DEFINITION_PARAMETERS, RELIED_ON_BY)
    require_attributes(key_definition(), name, ("options.allow_fallback",), RELIED_ON_BY)
    if shifted not in cast("Container[object]", _ALLOW_FALLBACK(key_definition())):
        # `|` typed as shift+\ matches the key name `bar` only by the shifted fallback.
        raise KittyInternalsMissing(f"{name}().options.allow_fallback(KeyFallbackType.shifted)", RELIED_ON_BY)
    require_attributes(keyboard_mode(""), "kitty.options.utils.KeyboardMode", _MODE_ATTRIBUTES, RELIED_ON_BY)
    require_attributes(parse_shortcut("a"), "kitty.fast_data_types.SingleKey", _SINGLE_KEY_ATTRIBUTES, RELIED_ON_BY)

    def definition(trigger: SingleKey, action: str) -> object:
        return key_definition(trigger=trigger, definition=action)

    def shortcut_definition(shortcut: RootShortcut, action: str) -> object:
        return key_definition(
            is_sequence=shortcut.is_sequence,
            trigger=shortcut.trigger,
            rest=shortcut.rest,
            definition=action,
            options=shortcut.options,
        )

    return ModeInternals(keyboard_mode, definition, parse_shortcut, shortcut_definition)


def root_shortcuts(boss: object) -> RootShortcuts:
    """kitty's root shortcuts on `boss`, as it matches a key with no mode on its stack; raises KittyInternalsMissing
    when they are not where kitty 0.51.1 keeps them.

    kitty replaces this mapping with a new one on every config reload, whatever starts it (Boss.load_config_file,
    Mappings.update_keymap), and never changes it in place, so whether it is the same object says whether the
    shortcuts changed. Code other than kitty changing it in place would go unseen; kitty 0.51.1 has no such path.
    """
    modes = _attribute(_attribute(boss, "Boss", "mappings"), "Boss.mappings", "keyboard_modes")
    root: object = cast("Mapping[str, object]", modes).get("") if isinstance(modes, Mapping) else None
    keymap: object = getattr(root, "keymap", None)
    if not isinstance(keymap, Mapping):
        raise KittyInternalsMissing(_ROOT_MODE, RELIED_ON_BY)
    return cast("RootShortcuts", keymap)


def mode_stack(boss: object) -> ModeStack:
    """kitty's keyboard mode stack on `boss`; raises KittyInternalsMissing naming the first part missing or changed.

    `dispatch_possible_special_key`, which kitty calls with every key, is only checked: the launcher never calls it.
    """
    mappings = _attribute(boss, "Boss", "mappings")
    methods: list[object] = []
    for method, wanted in _MAPPINGS_METHODS:
        found = _attribute(mappings, "Boss.mappings", method)
        name = f"Boss.mappings.{method}"
        if not callable(found):  # parameters() of a non-callable is (), as `ring_bell`'s are
            raise KittyInternalsMissing(f"{name}({', '.join(wanted)})", RELIED_ON_BY)
        require_fields(name, parameters(found), wanted, RELIED_ON_BY)
        methods.append(found)
    push, pop_if_is, _, _ = methods
    require_attributes(mappings, "Boss.mappings", ("keyboard_mode_stack",), RELIED_ON_BY)
    return ModeStack(
        cast("Callable[[KittyMode], None]", push),
        cast("Callable[[str], object]", pop_if_is),
        cast("Callable[[], Sequence[KittyMode]]", partial(_KEYBOARD_MODE_STACK, mappings)),
        cast("Callable[[], None]", partial(_RING_BELL, mappings)),
    )


def set_unknown_key_rule(mode: KittyMode, *, popup_shows: bool) -> None:
    """Set kitty's rule for a key `mode` does not hold: ringing while the chord's popup shows, silent otherwise. kitty
    reads it on the next key; the one place the rule is set, so a mode kept from chord to chord carries no ringing
    rule into a chord whose popup is not showing."""
    mode.on_unknown = UNKNOWN_KEY_RINGS if popup_shows else UNKNOWN_KEY_SILENT


def build_mode(chords: Chords, keys: Iterable[str], internals: ModeInternals, shortcuts: RootShortcuts) -> BuiltMode:
    """The mode named after `chords`, holding a copy of each of kitty's root shortcuts `shortcuts` running the chords'
    `shortcut_action` of its own action, then each of `keys` (chord key names) and the chords' ending keys (names of
    the keys that end a chord), each running the chords' `key_action(key)` in place of any root shortcut on the same
    key; any other key is dropped silently (set_unknown_key_rule).

    A chord key kitty reads as no key, as the same key as an earlier one of `keys`, or as an ending key (which keeps
    its meaning) is left out of the mode and named in the build's `unreadable`, as is an ending key kitty reads as no
    key, so one typo in the Chord spec leaves every other chord working.
    """
    mode = internals.keyboard_mode(chords.mode_name)
    set_unknown_key_rule(mode, popup_shows=False)
    mode.on_action = "keep"
    for key, on_key in shortcuts.items():
        mode.keymap[key] = [
            internals.shortcut_definition(shortcut, chords.shortcut_action(shortcut.definition)) for shortcut in on_key
        ]
    unreadable: list[str] = []
    ending: dict[SingleKey, str] = {}
    for key_name in chords.ending_keys:
        key = _read_key(key_name, internals.parse_shortcut)
        if isinstance(key, str):
            unreadable.append(key)
        else:
            ending[key] = key_name
    held: dict[SingleKey, str] = {}
    for key_name in keys:
        if (why := _left_out(key_name, _read_key(key_name, internals.parse_shortcut), ending, held)) is not None:
            unreadable.append(why)
    for key, key_name in (*held.items(), *ending.items()):  # replacing a root shortcut's copy on the same key
        mode.keymap[key] = [internals.key_definition(key, chords.key_action(key_name))]
    return BuiltMode(mode, tuple(unreadable))


def _left_out(
    key_name: str, key: SingleKey | str, ending: Mapping[SingleKey, str], held: dict[SingleKey, str]
) -> str | None:
    """Why the chord key `key_name`, which kitty reads as `key`, is left out of the mode, or None once `held` holds it."""
    if isinstance(key, str):
        return key
    if (ends := ending.get(key)) is not None:
        return f"kitty reads the chord key `{key_name}` as `{ends}`, which ends the chord"
    if (other := held.setdefault(key, key_name)) != key_name:
        return f"kitty reads the chord keys `{other}` and `{key_name}` as the same key"
    return None


def _read_key(name: str, parse_shortcut: Callable[[str], SingleKey]) -> SingleKey | str:
    """The key kitty reads the key name `name` as, or why it reads none."""
    try:
        key = parse_shortcut(name)
    except ValueError as error:  # kitty's InvalidMods: a modifier it does not know
        return f"kitty reads no key named `{name}`: {error}"
    if not key.key:
        return f"kitty reads no key named `{name}`"
    if key.is_native:
        return f"kitty reads `{name}` only as a key of this keyboard layout, not as a key name"
    return key


def _attribute(owner: object, label: str, name: str) -> object:
    require_attributes(owner, label, (name,), RELIED_ON_BY)
    return cast("object", getattr(owner, name))
