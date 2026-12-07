"""Snapshot index: which Workspaces the Main kitty resumes at start-up, in which OS windows, and which one was active. Pure, no I/O.

The index is a small JSON document beside the Workspace snapshots. It holds:

- the Main kitty's OS windows in order, as groups: each with its Workspaces in
  Workspace order and whether it held the Sidebar. Only OS windows holding a
  Workspace's tab or the Sidebar are groups. A Workspace whose tabs were split
  over two OS windows is in both groups; its snapshot says which tab was in
  which (snapshot_writer). OS window size and monitor are not recorded;
- the active Workspace;
- Workspace recency (per Workspace name: when it was last active and how often);
- the Lasting tab ids of each Workspace's tabs.

It carries its format version and the minimum version a reader must support
to read it (as Ghostty versions its saved window state): a newer kitty config
may add fields an older one can skip, and raises the minimum only when
skipping would misread the file. A file outside the versions this code
supports, or one that does not parse, is refused with SnapshotIndexError,
never guessed at. A version-1 index (one list of Workspaces, written before
OS windows were recorded) reads as one OS window holding the Sidebar, which
is where kitty put the Sidebar then.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Final, TypeGuard, cast

from kitty_workspaces_recency import RecencyEntry

from kitty_workspaces.kitty_read import KittyRead

FORMAT_VERSION: Final = 2
"""The version this code writes, and the newest it reads."""
OLDEST_READABLE: Final = 1
"""The oldest version this code still reads."""
MIN_VERSION: Final = 2
"""The minimum reader version written into the index: the oldest code that reads what this code writes."""
_SINGLE_LIST_VERSION: Final = 1
"""The version whose Workspaces are one list, all in one OS window."""


class SnapshotIndexError(ValueError):
    """The snapshot index cannot be read: it is corrupt, or its format is outside the supported versions."""


@dataclass(frozen=True, slots=True)
class OSWindowGroup:
    """One OS window of the Main kitty, as a restore brings it back."""

    workspaces: tuple[str, ...]
    """The Workspaces with a tab in it, in its Workspace order."""
    has_sidebar: bool = False


@dataclass(frozen=True, slots=True)
class SnapshotIndex:
    os_windows: tuple[OSWindowGroup, ...]
    """The OS window groups in order: the first one is kitty's start-up OS window on restore."""
    active: str | None
    """The active Workspace; None when the active tab belonged to none."""
    recency: Mapping[str, RecencyEntry] = field(default_factory=dict[str, RecencyEntry])
    """Workspace recency, by Workspace name; may name Workspaces that are not open."""
    lasting_tab_ids: Mapping[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    """The Lasting tab ids of each Workspace's tabs, in tab order; only Workspaces of the index."""

    @property
    def workspaces(self) -> tuple[str, ...]:
        """Every Workspace of the index once: the first OS window's in Workspace order, then each later one's new ones."""
        return tuple(dict.fromkeys(name for group in self.os_windows for name in group.workspaces))


def os_window_groups(read: KittyRead, kept: Collection[str]) -> tuple[OSWindowGroup, ...]:
    """The OS window groups of `read`, naming only the Workspaces in `kept` (those that have a snapshot)."""
    groups: list[OSWindowGroup] = []
    for index in read.os_window_groups():
        names = dict.fromkeys(tab.workspace for tab in read.os_windows[index] if tab.workspace in kept)
        groups.append(
            OSWindowGroup(
                workspaces=tuple(name for name in names if name is not None),
                has_sidebar=index == read.sidebar_os_window,
            )
        )
    return tuple(groups)


def index_text(index: SnapshotIndex) -> str:
    """The index as written to disk; equal indexes give equal text."""
    document = {
        "version": FORMAT_VERSION,
        "min_version": MIN_VERSION,
        "os_windows": [
            {"workspaces": list(group.workspaces), "sidebar": group.has_sidebar} for group in index.os_windows
        ],
        "active": index.active,
        "recency": {
            name: {"activated_at": entry.activated_at, "count": entry.count}
            for name, entry in sorted(index.recency.items())
        },
        "lasting_tab_ids": {name: list(ids) for name, ids in sorted(index.lasting_tab_ids.items())},
    }
    return json.dumps(document, indent=1) + "\n"


def parse_index(text: str) -> SnapshotIndex:
    """The index in `text`; SnapshotIndexError when it is corrupt or its version is not supported."""
    try:
        document: object = json.loads(text, object_pairs_hook=_JsonObject)
    except ValueError as error:
        raise SnapshotIndexError(f"the snapshot index is not JSON ({error})") from error
    if not isinstance(document, _JsonObject):
        raise SnapshotIndexError("the snapshot index is not a JSON object")
    version = _check_version(document.get("version"), document.get("min_version"))
    groups = _single_list(document) if version == _SINGLE_LIST_VERSION else _groups(document.get("os_windows"))
    index = SnapshotIndex(
        os_windows=groups,
        active=_active(document.get("active"), groups),
        recency=_recency(document.get("recency", _JsonObject())),
        lasting_tab_ids=_lasting_tab_ids(document.get("lasting_tab_ids", _JsonObject())),
    )
    if unknown := index.lasting_tab_ids.keys() - set(index.workspaces):
        raise SnapshotIndexError(f"the snapshot index has Lasting tab ids of Workspaces it lacks: {sorted(unknown)}")
    return index


class _JsonObject(dict[str, object]):
    """A JSON object as parsed here: its keys are always strings."""


def _single_list(document: _JsonObject) -> tuple[OSWindowGroup, ...]:
    workspaces = document.get("workspaces")
    if not _is_str_list(workspaces):
        raise SnapshotIndexError("the snapshot index has no list of Workspace names")
    return (OSWindowGroup(workspaces=_unique(workspaces), has_sidebar=True),)


def _groups(value: object) -> tuple[OSWindowGroup, ...]:
    if not isinstance(value, list):
        raise SnapshotIndexError("the snapshot index has no list of OS windows")
    groups: list[OSWindowGroup] = []
    for item in cast("list[object]", value):
        if not isinstance(item, _JsonObject):
            raise SnapshotIndexError("an OS window of the snapshot index is not a JSON object")
        workspaces, sidebar = item.get("workspaces"), item.get("sidebar")
        if not _is_str_list(workspaces) or not isinstance(sidebar, bool):
            raise SnapshotIndexError("an OS window of the snapshot index lacks its Workspaces or its Sidebar flag")
        groups.append(OSWindowGroup(workspaces=_unique(workspaces), has_sidebar=sidebar))
    if sum(group.has_sidebar for group in groups) > 1:
        raise SnapshotIndexError("the snapshot index has the Sidebar in more than one OS window")
    return tuple(groups)


def _unique(names: list[str]) -> tuple[str, ...]:
    if len(set(names)) != len(names):
        raise SnapshotIndexError(f"an OS window of the snapshot index names a Workspace twice: {names}")
    return tuple(names)


def _active(active: object, groups: tuple[OSWindowGroup, ...]) -> str | None:
    if active is None:
        return None
    if not isinstance(active, str) or all(active not in group.workspaces for group in groups):
        raise SnapshotIndexError(f"the snapshot index's active Workspace {active!r} is not among its Workspaces")
    return active


def _recency(value: object) -> dict[str, RecencyEntry]:
    if not isinstance(value, _JsonObject):
        raise SnapshotIndexError("the snapshot index's Workspace recency is not a JSON object")
    recency: dict[str, RecencyEntry] = {}
    for name, entry in value.items():
        activated_at = entry.get("activated_at") if isinstance(entry, _JsonObject) else None
        count = entry.get("count") if isinstance(entry, _JsonObject) else None
        if not _is_int(activated_at) or not _is_int(count):
            raise SnapshotIndexError(f"the snapshot index's recency of {name!r} is not two whole numbers")
        recency[name] = RecencyEntry(activated_at=activated_at, count=count)
    return recency


def _lasting_tab_ids(value: object) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, _JsonObject):
        raise SnapshotIndexError("the snapshot index's Lasting tab ids are not a JSON object")
    ids: dict[str, tuple[str, ...]] = {}
    for name, tab_ids in value.items():
        if not _is_str_list(tab_ids):
            raise SnapshotIndexError(f"the snapshot index's Lasting tab ids of {name!r} are not a list of strings")
        ids[name] = tuple(tab_ids)
    return ids


def _is_str_list(value: object) -> TypeGuard[list[str]]:
    # json.loads makes every array a list; widening its unknown items to object loses nothing.
    return isinstance(value, list) and all(isinstance(item, str) for item in cast("list[object]", value))


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_version(version: object, min_version: object) -> int:
    """The index's format version, once it is one this code reads."""
    if not _is_int(version) or not _is_int(min_version):
        raise SnapshotIndexError("the snapshot index carries no format version")
    if min_version > FORMAT_VERSION:
        raise SnapshotIndexError(
            f"the snapshot index needs a reader of version {min_version} or newer; this one reads up to {FORMAT_VERSION}"
        )
    if version < OLDEST_READABLE:
        raise SnapshotIndexError(
            f"the snapshot index has version {version}; this reader supports {OLDEST_READABLE} to {FORMAT_VERSION}"
        )
    return version
