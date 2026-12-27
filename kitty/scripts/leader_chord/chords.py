"""What the launcher is handed: a source of chords, each load a chord trie, the navigation reducer's step over it, the
level builder the Which-key popup is shown from, the keys that end a chord, and how the mode calls back."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from leader_chord.level import TargetLevelBuilder


class ChordNode(Protocol):
    """A node of the chord trie (kittens/chord_trie.py `Node`, untyped), as the launcher reads it."""

    @property
    def children(self) -> Mapping[str, ChordNode]: ...
    @property
    def order(self) -> Sequence[str]:
        """The node's keys in declared order; none on a leaf."""
        ...


@dataclass(frozen=True, slots=True)
class RunLeaf:
    """The key chose a leaf: run its kitty action."""

    action: str


@dataclass(frozen=True, slots=True)
class Descend:
    """The key led into a prefix: the chord goes one level down, to `node`."""

    node: ChordNode


@dataclass(frozen=True, slots=True)
class GoUp:
    """Backspace below the root: the chord goes one level up."""


@dataclass(frozen=True, slots=True)
class Unbound:
    """Nothing is bound to the key at this level."""


@dataclass(frozen=True, slots=True)
class End:
    """The key ends the chord with nothing run."""


Move = RunLeaf | Descend | GoUp | Unbound | End
"""What a key does at the end of a path through the trie."""
Step = Callable[[Sequence[ChordNode], str], Move]
"""The navigation reducer: what the key with this name does at the end of this path from the root."""


@dataclass(frozen=True, slots=True)
class Chords:
    """One leader's chords, as the launcher is handed them."""

    trie: ChordNode
    step: Step
    mode_name: str
    """The name of the mode the press pushes, which the mode's key actions hand back."""
    key_action: Callable[[str], str]
    """The kitty action that hands the key with this name back to the launcher."""
    shortcut_action: Callable[[str], str]
    """The kitty action that hands this kitty shortcut's action (its kitty.conf `map` definition) back to the
    launcher."""
    ending_keys: tuple[str, ...]
    """The key names, beside the chord keys, the mode holds and hands back: Esc, Backspace and the Leader key."""
    level: TargetLevelBuilder
    """The level message of a trie node for the Target window with the id given first, for the Which-key popup
    (leader_chord.level.build_level)."""


class ChordSource(Protocol):
    """Where one leader's chords come from: stamped cheaply on every press, loaded only when the stamp changed."""

    def stamp(self) -> Hashable:
        """Equal to the stamp before it while nothing the chords are built from changed; raises OSError when a file
        they are built from cannot be read."""
        ...

    def load(self) -> Chords:
        """The chords as they are now; raises what loading raises."""
        ...


def chord_key_names(trie: ChordNode) -> list[str]:
    """Every key name the chords under `trie` use, at every level, each once: level by level, in declared order."""
    names: dict[str, None] = {}
    level: list[ChordNode] = [trie]
    while level:  # one level deeper on each pass; a leaf has no keys, so a finite trie ends it
        names.update(dict.fromkeys(key for node in level for key in node.order))
        level = [node.children[key] for node in level for key in node.order]
    return list(names)
