"""Drawer domain: Drawer groups. Pure, no I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass

_GROUP_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


@dataclass(frozen=True, slots=True)
class DrawerGroup:
    """Identifies one Drawer instance.

    Adapters put the name into socket, lock, log and backend session names, so
    it is kept short and to a safe alphabet.
    """

    name: str

    def __post_init__(self) -> None:
        if _GROUP_PATTERN.fullmatch(self.name) is None:
            raise ValueError(f"invalid Drawer group {self.name!r}: use 1-64 of A-Z a-z 0-9 . _ -")


GLOBAL_GROUP = DrawerGroup("drawer")
