"""Frecency, zoxide-style: how often and how recently each row of a Picker was run, kept in a usage store per Picker source.

The launcher records every run (`record`): the row's usage key (a Command's
action string) gets one more use and its time. At open it ranks every key used
(`ranks`): a use counts 4 within the hour, 2 within the day, 0.5 within the
week and 0.25 after that; scripts/tests/picker/test_frecency.py holds `score`
to the decay fixtures in scripts/tests/frecency/fixtures. The store is JSON
written atomically (a temporary file, then a rename); a missing or corrupt one
reads as no usage, and the next run writes it anew. It keeps one entry per key
run and not deleted since (`forget`), so it grows only with the distinct rows run.

No lock: two kitty processes recording at the same moment can lose one count,
but the rename never leaves a torn store.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeVar

from pickers.files import write_new
from pickers.json_object import JsonObject, parse_json

STORE_VERSION: Final = 1
"""The usage store's schema: `{"version":1,"uses":{"<key>":{"count":N,"last_used":T}}}`, T in seconds since the epoch."""
_HOUR: Final = 3600.0
_DECAY: Final = ((_HOUR, 4.0), (24 * _HOUR, 2.0), (7 * 24 * _HOUR, 0.5))
"""(age below, weight) of a use, youngest first."""
_OLD: Final = 0.25
"""The weight of a use a week old or older."""

_Item = TypeVar("_Item")


@dataclass(frozen=True, slots=True)
class Use:
    """How often a key was run, and when last (seconds since the epoch)."""

    count: int
    last_used: float


Usage = Mapping[str, Use]


def score(use: Use, now: float) -> float:
    """The key's frecency at `now`: its count, weighted by how long ago it was last run."""
    age = now - use.last_used
    return use.count * next((weight for below, weight in _DECAY if age < below), _OLD)


def bump(usage: Usage, key: str, now: float) -> dict[str, Use]:
    """`usage` with one more use of `key`, at `now`."""
    used = usage.get(key)
    return {**usage, key: Use((used.count if used else 0) + 1, now)}


def ranks(usage: Usage, now: float) -> dict[str, int]:
    """Each used key's rank at `now`: 1 for the least frecent up to the number of keys for the most; ties go to the
    one run last, then to the key that sorts last. A key never run has no rank (0 where a rank is sent)."""
    ordered = sorted(usage, key=lambda key: (score(usage[key], now), usage[key].last_used, key))
    return {key: rank for rank, key in enumerate(ordered, start=1)}


def frecent_first(items: Sequence[_Item], rank_of: Callable[[_Item], int], top: int) -> list[_Item]:
    """`items` with the `top` of highest rank above 0 moved to the front, highest first; the rest keep their order."""
    item_ranks = [rank_of(item) for item in items]
    used = sorted((index for index, rank in enumerate(item_ranks) if rank > 0), key=lambda index: -item_ranks[index])
    first = used[:top]
    moved = set(first)
    return [items[index] for index in first] + [item for index, item in enumerate(items) if index not in moved]


def load(path: Path) -> dict[str, Use]:
    """The usage in the store at `path`; none when it is missing, unreadable or not a store of this version. Entries
    that are not a positive count and a time are left out."""
    try:
        document = parse_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError: not UTF-8, or not JSON
        return {}
    if not isinstance(document, JsonObject):
        return {}
    uses = document.get("uses")
    if document.get("version") != STORE_VERSION or not isinstance(uses, JsonObject):
        return {}
    return {key: use for key, entry in uses.items() if (use := _use(entry)) is not None}


def _use(entry: object) -> Use | None:
    if not isinstance(entry, JsonObject):
        return None
    count, last_used = entry.get("count"), entry.get("last_used")
    if type(count) is not int or count < 1 or not isinstance(last_used, int | float) or isinstance(last_used, bool):
        return None
    when = float(last_used)
    return Use(count, when) if math.isfinite(when) else None


def save(path: Path, usage: Usage) -> None:
    """Write `usage` to the store at `path` atomically, its directory made if missing; raises OSError.

    Not synced to disk: a crash at worst leaves a store that reads as no usage.
    """
    uses = {key: {"count": use.count, "last_used": use.last_used} for key, use in usage.items()}
    text = json.dumps({"version": STORE_VERSION, "uses": uses}, ensure_ascii=False, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = write_new(path.parent, f".{path.name}.", ".tmp", text)
    try:
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def record(path: Path, key: str, now: float) -> None:
    """Record a run of `key` at `now` in the store at `path` (a corrupt one is written anew); raises OSError."""
    save(path, bump(load(path), key, now))


def forget(path: Path, key: str) -> None:
    """Drop `key` from the store at `path` (its row was deleted); nothing is written when it holds no use of `key`.
    Raises OSError."""
    usage = load(path)
    if usage.pop(key, None) is not None:
        save(path, usage)
