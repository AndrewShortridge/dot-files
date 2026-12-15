"""Snapshot files: where the Workspace snapshots and their index live, written atomically and only when changed.

Snapshots live in a state directory of their own,
`$XDG_STATE_HOME/kitty-workspaces/snapshots` (`~/.local/state` without
XDG_STATE_HOME), never in the Workspace recipes directory: each Workspace's
snapshot is `<name>.kitty-session`, so kitty takes the file stem as the
Workspace name when it opens it, and the snapshot index is `index.json`
beside them.

Every write goes to a temporary file in the same directory that then
replaces the old one, so a crash mid-write leaves the old file whole. A file
is written only when its text differs from the last text written (read back
from disk once per file after kitty starts), so a pass that changes nothing
touches no file. Files are not fsynced: that would put a disk flush on
kitty's main thread, and a power cut costs at most the last change.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Final

INDEX_FILE: Final = "index.json"
SNAPSHOT_SUFFIX: Final = ".kitty-session"
_NAME_MAX: Final = 255 - len(SNAPSHOT_SUFFIX)


def snapshots_dir(environ: Mapping[str, str]) -> Path:
    """The state directory of the Workspace snapshots."""
    state_home = environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state_home) / "kitty-workspaces" / "snapshots"


def snapshot_file_name(name: str) -> str | None:
    """The file name of Workspace `name`'s snapshot; None when the name cannot be a file stem (it then gets none)."""
    if name in ("", ".", "..") or "/" in name or "\0" in name or len(name.encode()) > _NAME_MAX:
        return None
    return f"{name}{SNAPSHOT_SUFFIX}"


def write_atomically(path: Path, text: str) -> None:
    """Write `text` to `path` through a temporary file beside it that replaces it, creating its directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text)
    temporary.replace(path)


class SnapshotFiles:
    """The snapshot directory of the Main kitty, which alone writes it."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._written: dict[str, str] = {}
        """The text last written to (or read from) each file, by file name."""

    def snapshot_path(self, name: str) -> Path | None:
        file_name = snapshot_file_name(name)
        return None if file_name is None else self.directory / file_name

    def read_snapshot(self, name: str) -> str | None:
        """Workspace `name`'s snapshot text; None when it has no snapshot file."""
        path = self.snapshot_path(name)
        try:
            return None if path is None else path.read_text(errors="replace")
        except (FileNotFoundError, IsADirectoryError):
            return None

    def write_snapshot(self, name: str, text: str) -> bool:
        """Write Workspace `name`'s snapshot unless it holds `text` already; whether it was written."""
        file_name = snapshot_file_name(name)
        return file_name is not None and self._write(file_name, text)

    def remove_snapshot(self, name: str) -> None:
        file_name = snapshot_file_name(name)
        if file_name is None:
            return
        self._written.pop(file_name, None)
        with suppress(FileNotFoundError):
            (self.directory / file_name).unlink()

    def read_index(self) -> str | None:
        """The index text; None when there is no index."""
        try:
            return (self.directory / INDEX_FILE).read_text(errors="replace")
        except FileNotFoundError:
            return None

    def write_index(self, text: str) -> bool:
        """Write the index unless it holds `text` already; whether it was written."""
        return self._write(INDEX_FILE, text)

    def _write(self, file_name: str, text: str) -> bool:
        path = self.directory / file_name
        if file_name not in self._written:
            with suppress(OSError):
                self._written[file_name] = path.read_text(errors="replace")
        if self._written.get(file_name) == text:
            return False
        write_atomically(path, text)
        self._written[file_name] = text
        return True
