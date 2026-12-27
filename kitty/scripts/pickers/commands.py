"""The Command palette's Picker source: a Command for every kitty action and every Chord spec leaf.

The Command table is built from the running kitty and the Chord spec, and is
never stale: it is reused only while it was built from kitty's live options
object and the Chord spec's current leaves (command_table):
- kitty's palette data builder (`kittens.command_palette.main.collect_keys_data`)
  gives every action in kitty's registry, mapped or not, each `map` of the live
  keymap and every `action_alias`, with kitty's group and short help;
- the Chord spec (kittens/which_key_spec.py, loaded by path) gives every Leader
  chord leaf, launches that are not plain kitty actions included, with its
  description and section. kitty's keymap knows only the Leader key itself, so
  every Leader chord key sequence comes from here.

Commands merge by normalised action string (aliases expanded, arguments
canonical, as kitty's alias map resolves them), so a Command bound both directly
and through the Leader chord is one row with both key sequences. A Command is
titled with its Chord spec description, else its action made readable; its
category is its Chord spec section, else kitty's group. With an empty query
the rows show the FRECENT_ROWS most frecent Commands first, then every other
Command grouped by category: Chord spec sections in declared order, then
kitty's groups in kitty's order. Each row carries its Command's frecency rank,
which breaks ties in a query's matches; a run is recorded under its action
string. Running a Command runs its action inside kitty against the Target
window, as a key map would: no remote control, no other process.
"""

from __future__ import annotations

import importlib.util
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache, lru_cache
from pathlib import Path
from types import ModuleType
from typing import Final, Protocol, cast

from chord_keys import display_key
from kitty_float.host import KittyInternalsMissing, KittyWindow
from kitty_float.last_built import LastBuilt

from pickers.frecency import frecent_first
from pickers.protocol import Field, Row
from pickers.source import RELIED_ON_BY, Opening, PickerBoss, kitty_function, kitty_options

TITLE: Final = "Command palette"
PLACEHOLDER: Final = "Run a command…"
CHORD_SPEC: Final = Path(__file__).resolve().parents[2] / "kittens" / "which_key_spec.py"
"""The Chord spec beside this checkout's scripts/ (`import kittens.which_key_spec` would find kitty's own `kittens`)."""
CHORD_TRIE: Final = CHORD_SPEC.with_name("chord_trie.py")
"""The which-key chord trie, the Chord spec's reader, beside it and loaded by path the same way."""
LEADER: Final = "␣"
UNMAPPED: Final = "—"
FRECENT_ROWS: Final = 8
"""How many of the most frecent Commands an empty query shows first."""
_MODIFIER_GLYPHS: Final = (("ctrl", "⌃"), ("shift", "⇧"), ("alt", "⌥"), ("super", "⌘"))
"""Modifier glyphs, in the order they are written."""
_GLYPHED: Final = frozenset(modifier for modifier, _ in _MODIFIER_GLYPHS)
_KITTY_MOD_BITS: Final = (("shift", 1), ("alt", 2), ("ctrl", 4), ("super", 8))
"""kitty's modifier bits, as `opts.kitty_mod` holds them."""
_ROLE: Final = re.compile(r":[\w.-]+:`([^`<]*?)\s*(?:<[^>]*>)?`")
"""An RST role, `:doc:\u0060custom shaders <custom-shaders>\u0060`: its text is what shows."""
_LITERAL: Final = re.compile(r"``([^`]*)``|`([^`]*)`")


@dataclass(frozen=True, slots=True)
class Binding:
    """One entry of kitty's palette data: an action, mapped to `key` or not (`key` empty), in kitty's group."""

    category: str
    key: str
    """kitty's human form of the key sequence (`kitty_mod+t`, `kitty_mod+p > f`); empty when unmapped."""
    definition: str
    """The action as written, with its arguments (`neighboring_window left`, an alias name)."""
    help: str
    """kitty's short help, in RST."""


@dataclass(frozen=True, slots=True)
class ChordLeaf:
    """One Chord spec leaf: the Leader chord keys after the leader, and what they run."""

    path: tuple[str, ...]
    action: str
    desc: str
    section: str


@dataclass(frozen=True, slots=True)
class Command:
    """One thing kitty can be told to do, as the palette lists it."""

    title: str
    category: str
    keys: tuple[str, ...]
    """Each key sequence bound to it, in glyphs: direct keys first, then the Leader chord."""
    help: str
    """kitty's short help, plain text."""
    action: str


Normalise = Callable[[str], str]
"""An action string to the key Commands merge by."""


@dataclass(frozen=True, slots=True)
class KittyKeys:
    """What the Command table needs from the running kitty."""

    bindings: tuple[Binding, ...]
    """Every entry of kitty's palette data, kitty's groups in kitty's order."""
    kitty_mod: int
    normalise: Normalise


@dataclass(slots=True)
class _Draft:
    title: str
    category: str
    action: str
    help: str = ""
    direct: list[str] = field(default_factory=list[str])
    leader: list[str] = field(default_factory=list[str])


def build(keys: KittyKeys, leaves: Iterable[ChordLeaf]) -> list[Command]:
    """The Command table: kitty's bindings merged with the Chord spec's leaves, grouped by category."""
    drafts: dict[str, _Draft] = {}
    categories: dict[str, None] = {}
    """Every category in order: Chord spec sections, then kitty's groups."""
    for leaf in leaves:
        key = keys.normalise(leaf.action)
        draft = drafts.get(key)
        if draft is None:
            draft = drafts[key] = _Draft(leaf.desc, leaf.section, leaf.action)
        draft.leader.append(" ".join((LEADER, *map(display_key, leaf.path))))
        categories[leaf.section] = None
    help_by_action: dict[str, str] = {}
    for binding in keys.bindings:
        help_by_action.setdefault(_action_name(binding.definition), binding.help)
        key = keys.normalise(binding.definition)
        draft = drafts.get(key)
        if draft is None:
            draft = drafts[key] = _Draft(readable(binding.definition), binding.category, binding.definition)
        draft.help = draft.help or binding.help
        if binding.key:
            draft.direct.append(render_keys(binding.key, keys.kitty_mod))
        categories[binding.category] = None
    order = {category: rank for rank, category in enumerate(categories)}
    commands = [_command(draft, help_by_action) for draft in drafts.values()]
    return sorted(commands, key=lambda command: order[command.category])


def _command(draft: _Draft, help_by_action: Mapping[str, str]) -> Command:
    keys = tuple(dict.fromkeys(draft.direct + draft.leader))
    help_text = draft.help or help_by_action.get(_action_name(draft.action), "")
    return Command(draft.title, draft.category, keys, plain_help(help_text), draft.action)


def _action_name(definition: str) -> str:
    """The action's name: the first word of its definition."""
    return definition.partition(" ")[0]


def readable(definition: str) -> str:
    """An action string made readable: its name's underscores as spaces, then its arguments as written."""
    name, _, arguments = definition.strip().partition(" ")
    return " ".join(part for part in (name.replace("_", " "), arguments.strip()) if part)


@lru_cache(maxsize=1024)  # keyed by content; the same keys come back on every open
def render_keys(sequence: str, kitty_mod: int) -> str:
    """kitty's human form of a key sequence in glyphs: `kitty_mod+t` is `⌃⇧t`, `kitty_mod+p > f` is `⌃⇧p f`."""
    return " ".join(_render_shortcut(shortcut, kitty_mod) for shortcut in sequence.split(" > "))


def _render_shortcut(shortcut: str, kitty_mod: int) -> str:
    if shortcut.endswith("+"):  # the key itself is `+`: `kitty_mod++`
        names, key = shortcut[:-1].split("+"), "+"
    else:
        *names, key = shortcut.split("+")
    modifiers: set[str] = set()
    for name in filter(None, names):
        if name == "kitty_mod":
            modifiers.update(modifier for modifier, bit in _KITTY_MOD_BITS if kitty_mod & bit)
        else:
            modifiers.add(name)
    glyphs = "".join(glyph for modifier, glyph in _MODIFIER_GLYPHS if modifier in modifiers)
    spelled = "".join(f"{name}+" for name in sorted(modifiers - _GLYPHED))
    return glyphs + spelled + key


def keys_text(keys: Sequence[str]) -> str:
    """The keys cell: every key sequence, or `—` when there is none."""
    return " ".join(keys) or UNMAPPED


@lru_cache(maxsize=1024)  # keyed by content; the same help comes back on every open
def plain_help(text: str) -> str:
    """kitty's short help without its RST markup, on one line."""
    text = _ROLE.sub(lambda match: match.group(1), text)
    text = _LITERAL.sub(lambda match: match.group(1) or match.group(2) or "", text)
    return " ".join(text.split())


class Commands:
    """The Command palette's rows and how they run: `commands`, the FRECENT_ROWS of highest rank in `ranks` (by
    action string, pickers.frecency.ranks) moved to the front. Immutable: its rows are built once."""

    def __init__(self, commands: Sequence[Command], ranks: Mapping[str, int]) -> None:
        self._ranks = ranks
        self._commands = tuple(frecent_first(commands, self._rank, FRECENT_ROWS))
        self._rows: tuple[Row, ...] | None = None

    def rows(self) -> tuple[Row, ...]:
        if self._rows is None:
            self._rows = tuple(
                Row(
                    command.title,
                    cells=(Field(keys_text(command.keys)), Field(command.category, search=True)),
                    footer=(Field(command.help), Field(command.action, search=True)),
                    frecency=self._rank(command),
                )
                for command in self._commands
            )
        return self._rows

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        boss.combine(self._commands[row].action, window_for_dispatch=target)

    def usage_key(self, row: int) -> str:
        """A Command's run is recorded under its action string, as written."""
        return self._commands[row].action

    def _rank(self, command: Command) -> int:
        return self._ranks.get(command.action, 0)


def source(opening: Opening) -> Commands:
    """The Command palette of an open (launcher.SOURCES): its palette ranked by the opening's ranks."""
    return palette(opening.ranks)


def palette(ranks: Mapping[str, int]) -> Commands:
    """The Command palette over the running kitty's actions, keymap and aliases, and the Chord spec, ranked by `ranks`:
    the last one while its Command table and ranks are the same, so an open reuses its rows (about 0.5 ms, and no
    new objects for kitty's garbage collector to scan)."""
    table = command_table(kitty_options(), load_chord_spec(CHORD_SPEC))
    return _last_palette.get((table, ranks), lambda key: Commands(*key))


_last_palette: LastBuilt[tuple[tuple[Command, ...], Mapping[str, int]], Commands] = LastBuilt(
    lambda last, new: last[0] is new[0] and last[1] == new[1]
)
"""The Command palette `palette` last made, from the Command table and the ranks it was made from."""


_last_table: LastBuilt[tuple[object, tuple[ChordLeaf, ...]], tuple[Command, ...]] = LastBuilt(
    lambda last, new: last[0] is new[0] and last[1] is new[1]
)
"""The Command table last built, from the kitty options object and the Chord spec leaves it was built from."""


def command_table(options: object, leaves: tuple[ChordLeaf, ...]) -> tuple[Command, ...]:
    """The Command table of kitty's options `options` and the Chord spec's `leaves`: the one last built while both
    are the same objects, else built anew (about 2 ms of an open's 3 ms budget, warm).

    Never stale: everything the table is built from is either kitty's action registry, fixed for kitty's life, or
    inside `options` (keymap, keyboard modes, `action_alias`, kitty_mod), which kitty never changes in place and
    replaces with a new object on every config load; load_chord_spec returns the same leaves until the Chord spec
    file changes. Raises KittyInternalsMissing as load_kitty_keys does.
    """
    return _last_table.get((options, leaves), lambda key: tuple(build(load_kitty_keys(key[0]), key[1])))


_loaded_specs: dict[Path, tuple[tuple[int, int], tuple[ChordLeaf, ...]]] = {}
"""Each Chord spec loaded, by path, with the (mtime, size) it was loaded at."""


def load_chord_spec(path: Path) -> tuple[ChordLeaf, ...]:
    """The Chord spec's leaves in `path`, loaded again whenever the file changed (an edit shows on the next open);
    raises OSError when it cannot be read. Malformed entries are skipped, as the which-key chord trie skips them."""
    status = path.stat()
    stamp = (status.st_mtime_ns, status.st_size)
    loaded = _loaded_specs.get(path)
    if loaded is not None and loaded[0] == stamp:
        return loaded[1]
    leaves = tuple(chord_leaves(getattr(_load_module("_chord_spec", path), "SPEC", None)))
    _loaded_specs[path] = (stamp, leaves)
    return leaves


def _load_module(name: str, path: Path) -> ModuleType:
    """The module in file `path`, run under `name`; raises OSError when it cannot be read."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _TrieNode(Protocol):
    """What the palette reads of a which-key chord trie node (kittens/chord_trie.py `Node`, untyped)."""

    children: Mapping[str, _TrieNode]
    order: Sequence[str]
    """Its keys in declared order."""
    action: str | None
    """A leaf's kitty action; None on a prefix."""
    desc: object
    """A leaf's description as written, else its key."""
    section: str | None


@cache  # the trie's reader is pure code: loaded once
def _build_chord_trie() -> Callable[[object], _TrieNode]:
    return cast("Callable[[object], _TrieNode]", _load_module("_chord_trie", CHORD_TRIE).build)


def chord_leaves(spec: object) -> list[ChordLeaf]:
    """The leaves of Chord spec `spec`, in declared order, depth first, read by the which-key chord trie: what it
    skips (and how it reads a duplicate key or an entry without a description) is the same here."""
    return _trie_leaves(_build_chord_trie()(spec), ())


def _trie_leaves(node: _TrieNode, path: tuple[str, ...]) -> list[ChordLeaf]:
    leaves: list[ChordLeaf] = []
    for key in node.order:
        child = node.children[key]
        if child.action is None:
            leaves += _trie_leaves(child, (*path, key))
        else:
            desc = child.desc if isinstance(child.desc, str) else key
            leaves.append(ChordLeaf((*path, key), child.action, desc, child.section or ""))
    return leaves


def load_kitty_keys(options: object) -> KittyKeys:
    """The bindings of kitty's palette data for `options` (kitty's live options), its kitty_mod and its alias map's
    normaliser; raises KittyInternalsMissing naming what lacks."""
    collect = kitty_function("kittens.command_palette.main", "collect_keys_data")
    kitty_mod: object = getattr(options, "kitty_mod", None)
    if not isinstance(kitty_mod, int):
        raise KittyInternalsMissing("kitty options.kitty_mod", RELIED_ON_BY)
    resolve: object = getattr(getattr(options, "alias_map", None), "resolve_aliases", None)
    if not callable(resolve):
        raise KittyInternalsMissing("kitty options.alias_map.resolve_aliases", RELIED_ON_BY)
    data = collect(options)
    return KittyKeys(parse_keys_data(data), kitty_mod, normaliser(cast("Callable[[str], object]", resolve)))


def normaliser(resolve: Callable[[str], object]) -> Normalise:
    """Normalise action strings with kitty's alias map (`resolve_aliases`: aliases expanded, arguments canonical);
    one it refuses (`combine`, an unknown action) is only whitespace-normalised."""

    def normalise(definition: str) -> str:
        try:
            actions = resolve(definition)
        except (KeyError, ValueError):
            actions = ()
        if isinstance(actions, tuple) and actions:
            return repr(cast("tuple[object, ...]", actions))
        return " ".join(definition.split())

    return normalise


_KEYS_DATA: Final = "kittens.command_palette.main.collect_keys_data()"


def parse_keys_data(data: object) -> tuple[Binding, ...]:
    """The default keyboard mode's bindings in kitty's palette data, kitty's groups in kitty's order; raises
    KittyInternalsMissing when the data has another shape (a kitty upgrade changed it)."""
    modes = _mapping(_mapping(data, _KEYS_DATA).get("modes"), f"{_KEYS_DATA}['modes']")
    categories = _mapping(modes.get(""), f"{_KEYS_DATA}['modes']['']")
    order = _mapping(_mapping(data, _KEYS_DATA).get("category_order"), f"{_KEYS_DATA}['category_order']").get("")
    if not isinstance(order, list):
        raise KittyInternalsMissing(f"{_KEYS_DATA}['category_order']['']", RELIED_ON_BY)
    names = [str(name) for name in cast("list[object]", order)]
    names += [str(name) for name in categories if str(name) not in names]
    return tuple(_binding(name, entry) for name in names for entry in _entries(categories.get(name)))


def _entries(value: object) -> list[object]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise KittyInternalsMissing(f"{_KEYS_DATA} category entries", RELIED_ON_BY)
    return cast("list[object]", value)


def _binding(category: str, entry: object) -> Binding:
    fields = _mapping(entry, f"{_KEYS_DATA} entry")
    texts = [fields.get(name) for name in ("key", "definition", "help")]
    key, definition, help_text = texts
    if not (isinstance(key, str) and isinstance(definition, str) and isinstance(help_text, str)):
        raise KittyInternalsMissing(f"{_KEYS_DATA} entry key/definition/help", RELIED_ON_BY)
    return Binding(category, key, definition, help_text)


def _mapping(value: object, name: str) -> Mapping[object, object]:
    if not isinstance(value, Mapping):
        raise KittyInternalsMissing(name, RELIED_ON_BY)
    return cast("Mapping[object, object]", value)
