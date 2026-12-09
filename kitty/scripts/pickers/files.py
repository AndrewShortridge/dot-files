"""Files the Pickers read and write: new ones only this user can read, never left half-written."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def visible_stems(directory: Path, suffix: str) -> list[str]:
    """The stems of the `suffix` files in `directory`, sorted, hidden ones and non-files left out; none when the
    directory is missing. Raises OSError when it cannot be read otherwise."""
    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError:
        return []
    return sorted(
        entry.name.removesuffix(suffix)
        for entry in entries
        if entry.name.endswith(suffix) and not entry.name.startswith(".") and entry.is_file()
    )


def write_new(directory: Path, prefix: str, suffix: str, text: str) -> Path:
    """Write `text` to a new file only this user can read (0600), named `<prefix>…<suffix>` in `directory`; its path.

    Raises OSError; a failed write leaves no file behind.
    """
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=directory)
    path = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
