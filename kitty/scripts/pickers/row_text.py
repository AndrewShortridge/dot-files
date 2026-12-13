"""How the Pickers' rows write counts and paths."""

from __future__ import annotations


def counted(count: int, noun: str) -> str:
    """`count` `noun`s: `1 tab`, `3 tabs`."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def home_relative(path: str, home: str) -> str:
    """`path` as a row shows it: under the home directory `home`, from `~`."""
    if path == home:
        return "~"
    inside = path.removeprefix(home + "/")
    return path if inside == path else f"~/{inside}"
