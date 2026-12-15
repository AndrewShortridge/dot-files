"""Repo status store: this kitty's Repo statuses, one entry per git directory a shown Sidebar row uses (ADR-0005).

kitty's Workspace watcher owns one while its kitty shows a Sidebar
(workspace_repos), and none otherwise. The row step tells it which git
directories the shown rows use, each with its working tree (`retain`): it
adds an entry for each new one, its file facts read at once, and drops the
rest. kitty's events `touch` the git directory of the window concerned,
which re-reads that entry's facts; a git directory no row uses is not an
entry and a touch of it does nothing, so nothing is read for a repository
the Sidebar does not show. `version` increases whenever an entry is added
or dropped or a Repo status changes, so the watcher pushes rows only when
something did.

Branch, linked worktree and operation are file facts (repo_files). Dirty
comes from a check, `git status` in the entry's working tree
(git_status_check), which the store starts through a Spawner and collects
without ever waiting on it. A new entry, and each touch, schedule a check:
the entry becomes due, or, while its check runs, is marked for one rerun
after it, however many touches come meanwhile. `tick`, which kitty's
main-loop timer runs only while `next_tick_s` asks for it
(sidebar_push.RowPasses), first collects every finished check, then starts
due ones, at most STARTS_PER_TICK, asking for the next tick at once while
more are due: a Sidebar appearing over many repositories spreads their
spawns (about 0.6 ms each, git_status_check) over that many main-loop
iterations instead of stalling one. An entry has at most one check
running. Dropping the entry (`retain`) and `close` kill its check, and its
result is never read. A result is laid over the entry's file facts, and a
touch keeps the last result over the facts it re-reads, so neither moves
the version unless the Repo status really changed. An entry whose files
tell no Repo status (no readable HEAD) is never checked. Without a spawner
(kitty's exit notifications moved, kitty_objects.exit_watch) no check runs
and dirty stays "not yet checked". A spawn that fails (no git) gives
"unknown", never "clean", as does a check git ends with a non-zero exit.

A check still running CHECK_TIMEOUT_S after it started is killed at the
first tick past that and gives "unknown"; its entry then rests for
BACKOFF_S: touches meanwhile still re-read its file facts but start no
check and queue no rerun, the rerun a touch queued during the check
included, and the first touch after the rest checks it again. Nothing
starts a check when a rest ends: with no touch, no tick timer runs. So a
repository too slow for git costs at most one spawn per BACKOFF_S, however
busy its windows are, and an idle one none. Dirty is "unknown" only after
a check was tried, never before a first result. The rest outlives the
entry: a git directory dropped while it rests (its rows' windows left the
repository) and added again before the rest ends shows "unknown" at once
and is checked only by a touch after the rest; a rest that ended is
forgotten at the next `retain`. A store made when the Sidebar shows again
takes over the rests of the one before (`rests`, workspace_repos).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Final, Protocol

from kitty_workspaces.repo_files import RepoFiles, read_facts
from kitty_workspaces.repo_status import Dirty, RepoStatus

CHECK_POLL_S: Final = 0.02
"""How often running checks are polled. A result shows this long after git ends at most, plus the row burst."""
CHECK_TIMEOUT_S: Final = 2.0
"""A check still running this long after it started is killed and gives "unknown": git that takes longer, in a
huge or slow (network-mounted) working tree, tells nothing a row needs in time, and must not keep running."""
BACKOFF_S: Final = 30.0
"""After a timed-out check its repository rests this long, whatever touches come: git on it would likely time out
again, and a busy window's every finished command must not spawn another git into the same slow tree."""
STARTS_PER_TICK: Final = 1
"""The most checks one tick starts; the next tick follows at once while more are due."""


class CheckChild(Protocol):
    """One running dirty check."""

    def poll(self) -> Dirty | None:
        """Its result once it has one, without blocking; None while it runs."""
        ...

    def close(self) -> None:
        """Stop it if it still runs and release what it holds; a result it would give is dropped. Idempotent."""
        ...


class Spawner(Protocol):
    def start(self, work_tree: str) -> CheckChild:
        """A dirty check of the working tree `work_tree`, running; OSError when it cannot start."""
        ...


class _Entry:
    """One git directory's Repo status and its check."""

    __slots__ = ("child", "dirty", "due", "facts", "quiet_until", "rerun", "started_at", "status", "work_tree")

    def __init__(self, work_tree: str, facts: RepoStatus | None) -> None:
        self.work_tree = work_tree
        self.facts = facts
        """What its files tell, dirty not yet checked; None when they tell none."""
        self.dirty = Dirty.NOT_YET_CHECKED
        """The last check's result."""
        self.status = facts
        """`facts` with `dirty` laid over them: what `status` returns."""
        self.child: CheckChild | None = None
        """Its running check."""
        self.due = False
        """A check is to start at the next tick."""
        self.rerun = False
        """A touch came while `child` ran: a check is due once it ends."""
        self.started_at = 0.0
        """When `child` started, on the clock `tick` is given."""
        self.quiet_until = 0.0
        """Its check timed out, or it was added again while it rested: touches before this time start no check
        (BACKOFF_S)."""


class RepoStatusStore:
    """The Repo status of each git directory the shown rows use, read through `files`, checked through `spawner`."""

    def __init__(self, files: RepoFiles, spawner: Spawner | None, rests: Mapping[str, float] | None = None) -> None:
        self._files = files
        self._spawner = spawner
        self._entries: dict[str, _Entry] = {}
        self._rests: dict[str, float] = {} if rests is None else dict(rests)
        """When the rest ends of each git directory dropped, or taken over from an earlier store, while it rested."""
        self.version = 0
        """Increases on every added or dropped entry and every changed Repo status."""

    def retain(self, places: Mapping[str, str], now: float) -> None:
        """Keep entries for exactly the git directories of `places` (git directory to working tree), at the time `now`.

        Each new one is read now and checked, as a touch would, unless it still
        rests: then it shows unknown and waits for a touch after the rest. The
        rest are dropped, their checks killed, their rests kept.
        """
        dropped = self._entries.keys() - places.keys()
        for git_dir in dropped:
            self._drop(git_dir, now)
        rests = self._rests
        if rests:
            for git_dir in [git_dir for git_dir, until in rests.items() if until <= now]:
                del rests[git_dir]
        added = False
        for git_dir, work_tree in places.items():
            entry = self._entries.get(git_dir)
            if entry is not None:
                entry.work_tree = work_tree
                continue
            self._add(git_dir, work_tree, now)
            added = True
        if dropped or added:
            self.version += 1

    def rests(self, now: float) -> dict[str, float]:
        """When the rest ends of each git directory still resting at the time `now`: what a later store takes over."""
        found = {git_dir: until for git_dir, until in self._rests.items() if until > now}
        for git_dir, entry in self._entries.items():
            if entry.quiet_until > now:
                found[git_dir] = entry.quiet_until
        return found

    def touch(self, git_dir: str, now: float) -> None:
        """Something may have changed in the repository of `git_dir` at the time `now`: re-read its entry, if it is
        one, and check it, unless it rests after a timed-out check."""
        entry = self._entries.get(git_dir)
        if entry is None:
            return
        entry.facts = read_facts(git_dir, self._files)
        self._show(entry)
        if now >= entry.quiet_until:
            self._schedule(entry)

    def tick(self, now: float) -> bool:
        """Collect finished checks and kill timed-out ones, then start due ones, at the time `now`; whether any Repo
        status changed. Never blocks."""
        before = self.version
        for entry in self._entries.values():
            if entry.child is not None:
                self._collect(entry, entry.child, now)
        spawner = self._spawner
        if spawner is not None:
            started = 0
            for entry in self._entries.values():
                if started == STARTS_PER_TICK:
                    break
                if entry.due:
                    self._start(entry, spawner, now)
                    started += 1
        return self.version != before

    def next_tick_s(self) -> float | None:
        """How soon `tick` has work: at once while a check is due, CHECK_POLL_S while one runs; None for none."""
        running = False
        for entry in self._entries.values():
            if entry.due:
                return 0.0
            running = running or entry.child is not None
        return CHECK_POLL_S if running else None

    def status(self, git_dir: str) -> RepoStatus | None:
        """The Repo status of `git_dir`; None when it is no entry or its files tell none."""
        entry = self._entries.get(git_dir)
        return None if entry is None else entry.status

    def close(self) -> None:
        """Kill every running check, dropping its result: for a Sidebar gone and for kitty quitting."""
        for entry in self._entries.values():
            if entry.child is not None:
                entry.child.close()
                entry.child = None
            entry.due = entry.rerun = False

    def _drop(self, git_dir: str, now: float) -> None:
        """Drop the entry of `git_dir`, killing its check and keeping its rest."""
        entry = self._entries.pop(git_dir)
        if entry.child is not None:
            entry.child.close()
        if entry.quiet_until > now:
            self._rests[git_dir] = entry.quiet_until

    def _add(self, git_dir: str, work_tree: str, now: float) -> None:
        """A new entry for `git_dir`, read now; checked, unless its rest still runs: then it shows unknown."""
        entry = self._entries[git_dir] = _Entry(work_tree, read_facts(git_dir, self._files))
        until = self._rests.pop(git_dir, 0.0)
        entry.quiet_until = until
        if now < until:
            self._set_dirty(entry, Dirty.UNKNOWN)
        else:
            self._schedule(entry)

    def _schedule(self, entry: _Entry) -> None:
        """Check `entry` at the next tick, or once its running check ends; never one whose files tell nothing."""
        if self._spawner is None or entry.facts is None:
            return
        if entry.child is None:
            entry.due = True
        else:
            entry.rerun = True

    def _collect(self, entry: _Entry, child: CheckChild, now: float) -> None:
        """Its result, if `child` has one; else, once it ran CHECK_TIMEOUT_S, kill it, give unknown and rest."""
        outcome = child.poll()
        if outcome is None:
            if now - entry.started_at < CHECK_TIMEOUT_S:
                return
            outcome = Dirty.UNKNOWN
            entry.quiet_until = now + BACKOFF_S
            entry.rerun = False
        child.close()
        entry.child = None
        self._set_dirty(entry, outcome)
        if entry.rerun:
            entry.rerun = False
            entry.due = True

    def _start(self, entry: _Entry, spawner: Spawner, now: float) -> None:
        entry.due = False
        try:
            entry.child = spawner.start(entry.work_tree)
        except OSError:
            self._set_dirty(entry, Dirty.UNKNOWN)
        else:
            entry.started_at = now

    def _set_dirty(self, entry: _Entry, dirty: Dirty) -> None:
        entry.dirty = dirty
        self._show(entry)

    def _show(self, entry: _Entry) -> None:
        """Lay `entry`'s dirty over its facts; the version moves only when that changes its Repo status."""
        facts = entry.facts
        status = facts if facts is None or facts.dirty == entry.dirty else replace(facts, dirty=entry.dirty)
        if status != entry.status:
            entry.status = status
            self.version += 1
