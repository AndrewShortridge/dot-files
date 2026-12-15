"""A cache of one: the value last built and the key it was built from, reused while a new key is that key."""

from __future__ import annotations

from collections.abc import Callable
from typing import Generic, TypeVar

_K = TypeVar("_K")
_V = TypeVar("_V")


class LastBuilt(Generic[_K, _V]):
    """The one value last built and the key it was built from, while `same` says a new key is that key.

    Holding the key keeps the identities of the objects in it from being reused, so `same` may compare them with `is`.
    """

    __slots__ = ("_entry", "_same")

    def __init__(self, same: Callable[[_K, _K], bool]) -> None:
        self._same = same
        self._entry: tuple[_K, _V] | None = None

    def get(self, key: _K, build: Callable[[_K], _V]) -> _V:
        """The value last built, while `key` is the same as its key; else `build(key)`, kept as the last one."""
        entry = self._entry
        if entry is not None and self._same(entry[0], key):
            return entry[1]
        value = build(key)
        self._entry = (key, value)
        return value
