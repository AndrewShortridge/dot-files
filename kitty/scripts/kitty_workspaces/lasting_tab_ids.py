"""Lasting tab ids: the identity each Workspace tab in the Main kitty keeps across a restart. Pure, no I/O.

kitty numbers its tabs afresh at every start, so a Tab drawer cannot belong
to kitty's tab id. Instead the Main kitty's snapshot pass gives every
Workspace tab without one a random Lasting tab id, set as the user var
`lasting_tab_id` (snapshot_writer.LASTING_TAB_ID_VAR) on each of the tab's windows, and the Workspace snapshot
writes it into each `launch` line, so a restored tab carries the id it had.
A window that joins a tab later (a split, a window moved in) gets the tab's
id at the next pass. A tab of no Workspace gets none, and neither does any
tab of a kitty that is not the Main kitty.

Which id a tab keeps: the one most of its windows carry, a tie going to the
one carried first in layout order, so a window moved in from another tab
brings that tab's id along without taking over. Ids stay unique: when two
tabs claim one id (a window detached into a tab of its own, a recipe saved
with ids opened again), the tab with more windows carrying it keeps it, the
earlier tab on a tie, and the other gets a new id.

What a Tab drawer's orphan cleanup keeps (`ids_to_keep`): the ids open tabs
carry, plus those in the snapshot index, whose tabs a restart brings back. A
Workspace closed on purpose leaves the index at the next pass, its ids with it.
"""

from __future__ import annotations

import secrets
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.snapshot_index import SnapshotIndex


class LastingTabIdSetter(Protocol):
    """What assigning ids asks of kitty."""

    def set_lasting_tab_id(self, window_ids: Sequence[int], lasting_tab_id: str) -> None:
        """Set the user var `lasting_tab_id` of each window of `window_ids` to the id `lasting_tab_id`."""
        ...


def new_lasting_tab_id() -> str:
    """A random Lasting tab id: 64 bits as 16 hex digits, plain in a session line and a match expression alike."""
    return secrets.token_hex(8)


@dataclass(frozen=True, slots=True)
class IdWrite:
    """Windows of one tab that do not carry its id yet."""

    lasting_tab_id: str
    window_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class IdPlan:
    read: KittyRead
    """The read as it is once the writes are made: every window of a Workspace tab carries its tab's id."""
    writes: tuple[IdWrite, ...]
    """One per tab with a window to set, in tab order; none when every Workspace tab is settled."""


@dataclass(frozen=True, slots=True)
class _Claim:
    lasting_tab_id: str
    """'' when no window of the tab carries an id."""
    rank: tuple[int, int]
    """(windows carrying it, minus the tab's position): the highest rank keeps a contested id."""


def plan_ids(read: KittyRead, new_id: Callable[[], str]) -> IdPlan:
    """The id each Workspace tab of `read` keeps or gets (`new_id` makes new ones) and the windows to set.

    The same plan as plan_all_ids, which it skips when every tab is settled (`_settled`), as it is on most passes.
    """
    return IdPlan(read, ()) if _settled(read) else plan_all_ids(read, new_id)


def plan_all_ids(read: KittyRead, new_id: Callable[[], str]) -> IdPlan:
    """plan_ids worked out tab by tab: the reference its fast path is tested against."""
    claims: dict[int, _Claim] = {}
    winners: dict[str, tuple[int, int]] = {}
    for position, tab in enumerate(read.tabs()):
        if tab.workspace is None or not tab.window_tab_ids:
            continue
        claim = _claim(tab.window_tab_ids, position)
        claims[position] = claim
        if claim.lasting_tab_id and winners.get(claim.lasting_tab_id, (-1, 0)) < claim.rank:
            winners[claim.lasting_tab_id] = claim.rank
    taken = set(winners)
    writes: list[IdWrite] = []
    settled: dict[int, TabRead] = {}
    for position, tab in enumerate(read.tabs()):
        claim = claims.get(position)
        if claim is None:
            continue
        kept = claim.lasting_tab_id if winners.get(claim.lasting_tab_id) == claim.rank else _fresh(new_id, taken)
        if all(carried == kept for carried in tab.window_tab_ids):
            continue
        window_ids = (window_id for group in tab.groups for window_id in group)
        unset = tuple(
            window_id for window_id, carried in zip(window_ids, tab.window_tab_ids, strict=True) if carried != kept
        )
        writes.append(IdWrite(kept, unset))
        settled[position] = replace(tab, window_tab_ids=(kept,) * len(tab.window_tab_ids))
    if not writes:
        return IdPlan(read, ())
    return IdPlan(_with_tabs(read, settled), tuple(writes))


def _settled(read: KittyRead) -> bool:
    """Every Workspace tab's windows carry one id of their own: the common case, which plans no write.

    Measured on 41 settled one-window Workspace tabs (fake kitty objects, CPython 3.13, 2026-12-06): a median of
    7.5 µs, against 42 µs for plan_all_ids, which gives the same plan (test_lasting_tab_ids.DifferentialTest).
    """
    seen: set[str] = set()
    for tab in read.tabs():
        carried = tab.window_tab_ids
        if tab.workspace is None or not carried:
            continue
        first = carried[0]
        if not first or first in seen or carried.count(first) != len(carried):
            return False
        seen.add(first)
    return True


@dataclass(frozen=True, slots=True)
class LastingTabIds:
    """The Main kitty's id assignment: plans the ids of a read and sets them in kitty through `setter`."""

    setter: LastingTabIdSetter
    new_id: Callable[[], str] = new_lasting_tab_id

    def assign(self, read: KittyRead) -> KittyRead:
        """Give every Workspace tab of `read` its id on each of its windows; the read as it is afterwards."""
        plan = plan_ids(read, self.new_id)
        for write in plan.writes:
            self.setter.set_lasting_tab_id(write.window_ids, write.lasting_tab_id)
        return plan.read


def ids_to_keep(open_ids: Iterable[str], index: SnapshotIndex | None) -> frozenset[str]:
    """The ids of open tabs (`open_ids`, '' for a window with none) and of the snapshot index's tabs, if any."""
    kept = {lasting_tab_id for lasting_tab_id in open_ids if lasting_tab_id}
    if index is not None:
        for ids in index.lasting_tab_ids.values():
            kept.update(ids)
    return frozenset(kept)


def _claim(carried: tuple[str, ...], position: int) -> _Claim:
    first = carried[0]
    if first and carried.count(first) == len(carried):
        return _Claim(first, (len(carried), -position))
    counts = Counter(lasting_tab_id for lasting_tab_id in carried if lasting_tab_id)
    if not counts:
        return _Claim("", (0, -position))
    most = max(counts.values())
    # Counter keeps first-seen order, so the first id reaching `most` is the one carried first in layout order.
    chosen = next(lasting_tab_id for lasting_tab_id, count in counts.items() if count == most)
    return _Claim(chosen, (most, -position))


def _fresh(new_id: Callable[[], str], taken: set[str]) -> str:
    while (lasting_tab_id := new_id()) in taken or not lasting_tab_id:
        pass
    taken.add(lasting_tab_id)
    return lasting_tab_id


def _with_tabs(read: KittyRead, settled: Mapping[int, TabRead]) -> KittyRead:
    os_windows: list[tuple[TabRead, ...]] = []
    start = 0
    for os_window in read.os_windows:
        os_windows.append(tuple(settled.get(start + offset, tab) for offset, tab in enumerate(os_window)))
        start += len(os_window)
    return KittyRead(os_windows=tuple(os_windows), active_os_window=read.active_os_window)


def indexed_ids(shapes: Mapping[str, Sequence[TabRead]], kept: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """The snapshot index's ids: each Workspace of `kept` with the ids of its tabs in `shapes`, in tab order.

    A Workspace whose tabs carry none is left out.
    """
    indexed: dict[str, tuple[str, ...]] = {}
    for name in kept:
        if ids := tuple(lasting_tab_id for tab in shapes[name] if (lasting_tab_id := tab.lasting_tab_id)):
            indexed[name] = ids
    return indexed
