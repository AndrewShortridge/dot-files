"""Chords loaded from a Chord spec file inside kitty: its trie, the navigation reducer's step over it, and the level
builder the Which-key popup shows levels from (the trie's sections, less the numbered rows the reducer's
filter_numbered_sections leaves out for the live counts, keys shown as the reducer's chord_keys shows them).

kitty's process has its own `kittens` package, so `import kittens.chord_trie` would find kitty's: the chord trie
(chord_trie.py) and the navigation reducer (which_key_nav.py) beside the Chord spec file are loaded by path, as the
Command palette loads the Chord spec (pickers.commands). The reducer imports its neighbours by name, the Chord spec's
module among them (for its numbered rows): while it loads, the spec's directory and the scripts/ beside this package
are first on sys.path, and every module it imported from either is dropped from sys.modules afterwards, so the next
load reads them from disk again and nothing of a load outlives the trie and step it made.

The stamp is kitten_loading's check of the launcher's own sources, over the files a load reads: each with its mtime
and size; with the mode's name, key action, shortcut action and Leader key, which the kitten hands over afresh on
every press.
chord_keys is left out: the Pickers' warm-up imports it by name at kitty's start, so a load reuses that copy and an
edit to it reaches the reducer only once the Pickers' launcher reloads it, stamped or not.

The keys that end a chord are handed to the reducer as its own tokens: Esc as its Esc, Backspace as its Backspace, and
the Leader key, pressed again mid-chord, as Esc. The reducer decides what each does where (Backspace ends the chord at
the root and goes up a level below it).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from operator import attrgetter
from pathlib import Path
from types import ModuleType
from typing import Final, cast

from leader_chord.chords import ChordNode, Chords, Descend, End, GoUp, Move, RunLeaf, Step, Unbound
from leader_chord.level import CountSource, LevelRows, NumberedFilter, SectionRows, build_level

_SCRIPTS_DIR: Final = Path(__file__).resolve().parents[1]
"""scripts/, which holds chord_keys, the key name table the reducer imports."""
_ACTION: Final = attrgetter("action")
_NODE: Final = attrgetter("node")
_CHORD_TRIE: Final = "chord_trie.py"
_NAVIGATION: Final = "which_key_nav.py"
CHORD_SPEC_MODULE: Final = "_leader_chord_spec"
"""The module name a build loads the Chord spec under."""

Stamp = tuple[str, str, str, str, frozenset[tuple[str, int, int]]]
"""The mode's name, its key action for an empty key name, its shortcut action for an empty action, its Leader key,
and files, each with its mtime (ns) and size, as kitten_loading stamps the launcher's sources."""


@dataclass(frozen=True, slots=True)
class ChordSpecFile:
    """The chords of the Chord spec in file `spec` (its `SPEC`), read by the chord trie and walked by the navigation
    reducer beside it, for a mode named `mode_name` whose key actions are `key_action` and whose copies of kitty's
    root shortcuts run `shortcut_action`, started by the key named `leader_key`, which ends the chord when pressed
    again, their levels' numbered rows following the live counts `counts` reads: a ChordSource.

    `counts` is read only as a level is built for the popup, never by a load or a key. It is not in the stamp: the
    kitten binds it to the running kitty, whose objects it reads, and kitty has one for its whole life.

    The kitten hands over `mode_name`, `key_action`, `shortcut_action` and `leader_key` afresh on every press, so the
    stamp holds them too, the key and shortcut actions as they write an empty key name and action: each names the
    kitten's path as kitty.conf's map writes it. A kitty.conf reload that moves the kitten, or an edit to the kitten's
    mode name, key action, shortcut action or Leader key, builds the mode again on the next press; an edit that
    changes only how a non-empty key name or action is written is not seen.
    """

    spec: Path
    mode_name: str
    key_action: Callable[[str], str]
    shortcut_action: Callable[[str], str]
    leader_key: str
    counts: CountSource

    def stamp(self) -> Stamp:
        """The mode's name, the key action for an empty key name, the shortcut action for an empty action, the Leader
        key, and the Chord spec, the chord trie and the navigation reducer, each with its mtime and size; raises
        OSError when one cannot be read."""
        files = (self.spec, self.spec.with_name(_CHORD_TRIE), self.spec.with_name(_NAVIGATION))
        return (
            self.mode_name,
            self.key_action(""),
            self.shortcut_action(""),
            self.leader_key,
            frozenset((str(path), (stat := os.stat(path)).st_mtime_ns, stat.st_size) for path in files),
        )

    def load(self) -> Chords:
        """The chords as the files are now; raises what loading raises."""
        spec = self.spec
        search = (spec.parent, _SCRIPTS_DIR)
        chord_trie = _load("_leader_chord_trie", spec.with_name(_CHORD_TRIE), search)
        build = cast("Callable[[object], ChordNode]", chord_trie.build)
        chord_spec: object = getattr(_load(CHORD_SPEC_MODULE, spec, search), "SPEC", None)
        navigation = _load("_leader_chord_navigation", spec.with_name(_NAVIGATION), search)
        tokens = _ending_tokens(navigation, self.leader_key)
        # The level shows keys as the reducer reads them: through the chord_keys copy it imported.
        level = partial(
            build_level,
            LevelRows(
                cast("Callable[[ChordNode], SectionRows]", chord_trie.sections),
                cast("NumberedFilter", navigation.filter_numbered_sections),
                self.counts,
                cast("Callable[[str], str]", navigation.display_key),
            ),
        )
        return Chords(
            build(chord_spec),
            _step(navigation, tokens),
            self.mode_name,
            self.key_action,
            self.shortcut_action,
            tuple(tokens),
            level,
        )


def _ending_tokens(navigation: ModuleType, leader_key: str) -> dict[str, str]:
    """Each key that ends a chord, by its kitty name, with the navigation reducer's token for it."""
    esc = cast("str", navigation.KEY_ESC)
    return {"escape": esc, "backspace": cast("str", navigation.KEY_BACKSPACE), leader_key: esc}


def _step(navigation: ModuleType, tokens: Mapping[str, str]) -> Step:
    """The navigation reducer's `nav_step`, its answers to a key as the launcher's moves; a key in `tokens` goes to
    the reducer as its token there."""
    nav_step = cast("Callable[[Sequence[ChordNode], str], object]", navigation.nav_step)
    dispatch, descend, pop = (
        cast("type", navigation.Dispatch),
        cast("type", navigation.Descend),
        cast("type", navigation.Pop),
    )
    stay, cancel = navigation.STAY, navigation.CANCEL

    def step(path: Sequence[ChordNode], key: str) -> Move:
        result = nav_step(path, tokens.get(key, key))
        if isinstance(result, dispatch):
            return RunLeaf(cast("str", _ACTION(result)))
        if isinstance(result, descend):
            return Descend(cast("ChordNode", _NODE(result)))
        if isinstance(result, pop):  # Backspace below the root; the launcher already holds the level above
            return GoUp()
        if result is stay:
            return Unbound()
        if result is cancel:
            return End()
        # The reducer answers nothing else: an answer it gains later fails loudly here rather than being guessed at.
        raise ValueError(f"the navigation reducer answered {result!r} to the key `{key}`")

    return step


def _load(name: str, path: Path, search: Sequence[Path]) -> ModuleType:
    """The module in file `path`, run under `name` with `search` first on sys.path; the modules it imports from
    `search` are dropped from sys.modules once it has run. Raises OSError when it cannot be read."""
    before = set(sys.modules)
    directories = [str(directory) for directory in search]
    sys.path[:0] = directories
    try:
        module_spec = importlib.util.spec_from_file_location(name, path)
        if module_spec is None or module_spec.loader is None:
            raise FileNotFoundError(f"cannot load {path}")
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
        return module
    finally:
        for directory in directories:
            sys.path.remove(directory)
        for imported in set(sys.modules) - before:
            if _found_in(sys.modules[imported], directories):
                del sys.modules[imported]


def _found_in(module: ModuleType, directories: Sequence[str]) -> bool:
    origin = getattr(module, "__file__", None)
    return isinstance(origin, str) and str(Path(origin).parent) in directories
