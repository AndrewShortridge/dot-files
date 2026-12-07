"""What a Picker source is to the launcher, what it is made for, the part of kitty's Boss running a row may use, and
kitty's options, cache and config directories."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from kitty_float.host import KittyInternalsMissing, KittyWindow, kitty_attribute, kitty_module
from kitty_float.runner import ActionBoss

from pickers.protocol import Row

RELIED_ON_BY = "the Pickers (scripts/pickers)"
"""How a KittyInternalsMissing raised here names what needs the internal."""


class PickerBoss(ActionBoss, Protocol):
    """The part of kitty's Boss the launcher and the Picker sources use."""


@dataclass(frozen=True, slots=True)
class Opening:
    """What one open of a Picker makes its Picker source for."""

    boss: PickerBoss
    target_window_id: int
    """The Target window."""
    ranks: Mapping[str, int]
    """The frecency ranks of the source's usage keys (pickers.frecency.ranks)."""


class RunFailed(Exception):
    """Running a row cannot be done; its message says why, and is all kitty's error window shows."""


class PickerSource(Protocol):
    """Gives one kind of Picker its rows and decides what running one does."""

    def rows(self) -> tuple[Row, ...]: ...

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Run row `row` (an index into `rows()`) against the Target window, once the Picker has closed; raises
        RunFailed when it cannot."""
        ...

    def usage_key(self, row: int) -> str | None:
        """What a run of row `row` is recorded under in the usage store; None when this source keeps no usage."""
        ...


def kitty_function(module: str, name: str) -> Callable[..., object]:
    """kitty's function `module.name`; raises KittyInternalsMissing when it is missing or not callable."""
    function = kitty_attribute(kitty_module(module, RELIED_ON_BY), name, RELIED_ON_BY)
    if not callable(function):
        raise KittyInternalsMissing(f"{module}.{name}", RELIED_ON_BY)
    return function


def kitty_options() -> object:
    """kitty's live options (`kitty.fast_data_types.get_options()`); raises KittyInternalsMissing when kitty lacks it."""
    return kitty_function("kitty.fast_data_types", "get_options")()


def kitty_cache_dir() -> Path:
    """kitty's cache directory (`kitty.constants.cache_dir()`); raises KittyInternalsMissing when kitty lacks it."""
    return _kitty_path("kitty.constants.cache_dir", kitty_function("kitty.constants", "cache_dir")())


def kitty_config_dir() -> Path:
    """kitty's config directory (`kitty.constants.config_dir`); raises KittyInternalsMissing when kitty lacks it."""
    constants = kitty_module("kitty.constants", RELIED_ON_BY)
    return _kitty_path("kitty.constants.config_dir", kitty_attribute(constants, "config_dir", RELIED_ON_BY))


def _kitty_path(qualified_name: str, value: object) -> Path:
    """`value`, kitty's `qualified_name`, as a path; raises KittyInternalsMissing when it is not a string."""
    if not isinstance(value, str):
        raise KittyInternalsMissing(qualified_name, RELIED_ON_BY)
    return Path(value)
