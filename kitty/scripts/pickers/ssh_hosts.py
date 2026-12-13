"""The concrete Host aliases of an ssh config, for the Session picker's ssh rows.

It reads the config as ssh does, by its own rules simplified to what the
Session picker needs:
- `#` starts a comment, anywhere on a line; keywords are case-insensitive and
  take their arguments after whitespace or `=`;
- `Host` lines name aliases, several per line; an alias holding `*` or `?`
  (a pattern) or starting with `!` (a negation) is no concrete host;
- `Match` blocks are ignored; only `Host` lines name hosts;
- `Include` reads more files in place: `~/` is the home directory, an absolute
  path stays, and a relative one is looked up next to the including file,
  then under `~/.ssh/` (ssh's rule for the user's config); each is a glob.
  Includes nest at most MAX_INCLUDE_DEPTH deep, ssh's own limit, so an Include
  cycle ends.
A missing or unreadable file names no hosts; bytes that are not UTF-8 are
read as U+FFFD. scripts/tests/picker/test_ssh_hosts.py holds it to the
fixtures in scripts/tests/ssh_hosts.
"""

from __future__ import annotations

import glob
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

MAX_INCLUDE_DEPTH: Final = 16
"""How deep Includes nest before deeper ones are ignored: ssh's READCONF_MAX_DEPTH."""
_KEYWORD_END: Final = re.compile(r"[\s=]")
"""What ends a config line's keyword: whitespace, or the `=` before its arguments."""


def ssh_hosts(config: Path, home: Path) -> tuple[str, ...]:
    """The concrete Host aliases of the ssh config `config` and the files it includes, sorted and unique; none when it
    is missing. `home` is the home directory Includes resolve `~/` and `~/.ssh/` against."""
    return tuple(sorted(set(_hosts(config, home, 0))))


def _hosts(config: Path, home: Path, depth: int) -> Iterator[str]:
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:  # missing, unreadable, or a directory: no hosts, as ssh skips a missing Include
        return
    for line in text.splitlines():
        keyword, arguments = _parse(line)
        if keyword == "host":
            yield from (alias for alias in arguments if _is_concrete(alias))
        elif keyword == "include" and depth < MAX_INCLUDE_DEPTH:
            for pattern in arguments:
                for included in _included(pattern.removeprefix('"').removesuffix('"'), config.parent, home):
                    yield from _hosts(included, home, depth + 1)


def _parse(line: str) -> tuple[str, list[str]]:
    """The config line's keyword, lowercased, and its arguments; ("", []) for a blank or comment line."""
    content = line.partition("#")[0].strip()
    end = keyword_end.start() if (keyword_end := _KEYWORD_END.search(content)) else len(content)
    return content[:end].lower(), content[end:].lstrip().removeprefix("=").split()


def _is_concrete(alias: str) -> bool:
    return "*" not in alias and "?" not in alias and not alias.startswith("!")


def _included(pattern: str, config_dir: Path, home: Path) -> list[Path]:
    """The files an Include `pattern` of a config in `config_dir` names, sorted."""
    if pattern.startswith("~/"):
        return _matches(home / pattern.removeprefix("~/"))
    if Path(pattern).is_absolute():
        return _matches(Path(pattern))
    return _matches(config_dir / pattern) or _matches(home / ".ssh" / pattern)


def _matches(pattern: Path) -> list[Path]:
    return [Path(match) for match in sorted(glob.glob(str(pattern)))]
