"""Workspace repos: the Workspace repo of each row the Sidebar shows, and this kitty's Repo status store while it shows one.

The row step (sidebar_push) hands over the rows and tabs of the Sidebar's
OS window. Each Workspace's active window is its window focused last
(`TabRead.active_window` of each of its tabs, the active tab first on a tie);
its directory is the one its shell last reported (kitty_workspaces_reports),
else the one read from the system. A window running ssh has no Workspace
repo, whatever it reported. The directory's repository (repo_files.locate)
is the Workspace repo; the store (repo_status_store) is told which ones the
rows use, and each row gets its Repo status from it.

A row step locates only directories the one before did not: a window that
stays in one directory keeps its repository until an event on it (a
directory reported, a finished command, focus) locates it again, so `git
init` or a removed `.git` shows after that window's next event.

The ssh check (`WindowPlace.is_remote`) runs only for a window in a
repository, and its answer is kept per window while the window's
foreground process group and directory stay the same: a new foreground job
or a new directory reported (a remote shell's included) checks again, a
focus change or a row step costs one `tcgetpgrp`. The answers of windows
no longer in the Sidebar's OS window are dropped. Nothing reports ssh
starting, so ssh that starts inside an unchanged foreground job (a script
that runs it) is seen only once the window's group or directory changes;
and a remote shell reporting the very path the window last had locally,
inside the same job, keeps the local answer.

The store exists only while the kitty shows a Sidebar: the first row step
that finds one creates it, which reads every shown Workspace repo's facts
and schedules its dirty check, and a row step that finds none drops it,
killing its running checks. A repository resting after a timed-out check
(repo_status_store.BACKOFF_S) rests on across that: the next store takes
over its rest. kitty's events (the watcher, through
sidebar_push.RowPasses) `touch` the Workspace repo of the window concerned,
or the one a directory named by the nvim save hook is in (`touch_directory`,
`REPO_TOUCHED_VAR`), which does nothing while there is no store; the row
step's tick timer (`tick`, `next_tick_s`) runs the store's checks, and
`close` kills them when kitty quits.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Final

from kitty_workspaces_reports import WindowReportStore

from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.kitty_read import TabRead, WindowPlace
from kitty_workspaces.repo_files import RepoFiles, RepoPlace, locate, names_a_directory
from kitty_workspaces.repo_status_store import RepoStatusStore, Spawner

RemoteAnswer = tuple[tuple[int, str], bool]
"""A window's ssh answer, with the foreground process group and directory it holds for."""

REPO_TOUCHED_VAR: Final = "repo_touched"
"""The kitty user var the nvim save hook (scripts/repo-status-nvim-hook.lua) sets to a directory, then clears."""


class WorkspaceRepos:
    """The Workspace repos of one kitty's shown rows, read through `files`, with the directories windows reported in
    `reports`; their dirty checks start through `spawner` (None: none run)."""

    def __init__(self, reports: WindowReportStore, files: RepoFiles, spawner: Spawner | None) -> None:
        self._reports = reports
        self._files = files
        self._spawner = spawner
        self._store: RepoStatusStore | None = None
        self._rests: dict[str, float] = {}
        """The rests the store held when the Sidebar was hidden (RepoStatusStore.rests), for the next store."""
        self._shown: Mapping[str, str] = {}
        """The git directories the rows of the last row step used, each with its working tree."""
        self._row_git_dirs: dict[str, str | None] = {}
        """Each row's git directory at the last row step, by Workspace name; None for none."""
        self._located: dict[str, RepoPlace | None] = {}
        """The repository of each directory the last row step used, None for none: what it need not locate again."""
        self._remote: dict[int, RemoteAnswer] = {}
        """The ssh answer of each window of the Sidebar's OS window checked so far, by window id."""
        self._window_git_dirs: dict[int, str | None] = {}
        """The git directory of each row's active window at the last row step, by window id; None for none and for ssh."""

    @property
    def showing(self) -> bool:
        """Whether the kitty showed a Sidebar at the last row step: only then is there Repo status work."""
        return self._store is not None

    def shown(self, rows: Sequence[WorkspaceRow], tabs: Sequence[TabRead], now: float) -> tuple[WorkspaceRow, ...]:
        """`rows`, those of the Sidebar's OS window with `tabs`, each with its Repo status at the time `now`; only those
        stay in the store."""
        if self._store is None:
            self._store = RepoStatusStore(self._files, self._spawner, self._rests)
            self._rests = {}
        store = self._store
        windows = active_windows(tabs)
        located: dict[str, RepoPlace | None] = {}
        remote: dict[int, RemoteAnswer] = {}
        places = {row.name: self._place(windows.get(row.name), located, remote) for row in rows}
        git_dirs = {name: None if place is None else place.git_dir for name, place in places.items()}
        self._row_git_dirs = git_dirs
        self._window_git_dirs = {windows[row.name].window_id: git_dirs[row.name] for row in rows if row.name in windows}
        self._located = located
        open_windows = {window_id for tab in tabs for group in tab.groups for window_id in group}
        self._remote = {
            window_id: answer for window_id, answer in (self._remote | remote).items() if window_id in open_windows
        }
        self._shown = {place.git_dir: place.work_tree for place in places.values() if place is not None}
        store.retain(self._shown, now)
        return self._with_repos(store, rows)

    def last_shown(self, rows: Sequence[WorkspaceRow]) -> tuple[WorkspaceRow, ...]:
        """`rows`, each with the current Repo status of the Workspace repo it had at the last row step.

        No window is read and nothing is located: for a row step that only
        a recipe save ran, since anything else that changed armed a burst
        whose full row step follows. A Workspace the last row step did not
        have gets no Repo status until then.
        """
        store = self._store
        return tuple(rows) if store is None else self._with_repos(store, rows)

    def hidden(self, now: float) -> None:
        """The kitty shows no Sidebar at the time `now`: drop the store and every Repo status in it, killing its running
        checks and keeping the rests it held for the next store."""
        if self._store is not None:
            self._rests = self._store.rests(now)
        self.close()
        self._store = None
        self._shown = {}
        self._row_git_dirs = {}
        self._located = {}
        self._remote = {}
        self._window_git_dirs = {}

    def tick(self, now: float) -> bool:
        """The store's tick (RepoStatusStore.tick): whether a Repo status changed; False while there is no store."""
        return self._store is not None and self._store.tick(now)

    def next_tick_s(self) -> float | None:
        """How soon the store's tick has work (RepoStatusStore.next_tick_s); None while there is no store."""
        return None if self._store is None else self._store.next_tick_s()

    def close(self) -> None:
        """Kill every running dirty check: for kitty quitting."""
        if self._store is not None:
            self._store.close()

    def touch(self, window: WindowPlace, now: float) -> bool:
        """Something may have changed where `window` is: re-read its Workspace repo; whether the rows may show otherwise.

        They may when a Repo status changed; when the window's directory,
        one the last row step may have used for a row, is now in another
        repository, or in one or none of a sudden (`git init`, a removed
        `.git`); and when the window, a row's active window, now resolves
        to another repository or none (ssh started or ended, or a directory
        changed with none reported).
        """
        store = self._store
        if store is None:
            return False
        directory = self._directory(window)
        was_located = directory in self._located
        was = self._located.pop(directory, None)
        place = self._place(window, self._located, self._remote)
        git_dir = None if place is None else place.git_dir
        changed = git_dir is not None and self._touched(store, (git_dir,), now)
        relocated = was_located and self._located[directory] != was
        window_id = window.window_id
        moved = window_id in self._window_git_dirs and self._window_git_dirs[window_id] != git_dir
        if moved:
            self._window_git_dirs[window_id] = git_dir
        return changed or relocated or moved

    def touch_shown(self, now: float) -> bool:
        """Re-read every Workspace repo the rows show, when the window concerned cannot be read; whether a Repo status changed.

        The next row step locates every directory again.
        """
        self._located = {}
        return self._store is not None and self._touched(self._store, self._shown, now)

    def touch_directory(self, directory: str, now: float) -> bool:
        """Something may have changed in `directory`: touch the shown Workspace repo it is in; whether a Repo status changed.

        A git directory a row shows is its own repository, wherever it
        lies: inside another one's (a linked worktree's or a submodule's,
        where git writes the commit message, sits in its main checkout's
        `.git`) or in no working tree at all (a bare repository's linked
        worktree, a `--separate-git-dir` checkout). Any other directory is
        located, and touches nothing unless a row shows its repository.
        """
        store = self._store
        if store is None or not names_a_directory(directory):
            return False
        own = self._files.real_path(directory)
        if own in self._shown:
            return self._touched(store, (own,), now)
        place = locate(own, self._files)
        return place is not None and place.git_dir in self._shown and self._touched(store, (place.git_dir,), now)

    def _with_repos(self, store: RepoStatusStore, rows: Sequence[WorkspaceRow]) -> tuple[WorkspaceRow, ...]:
        """`rows`, each with the Repo status of its git directory at the last row step."""
        git_dirs = self._row_git_dirs
        return tuple(
            row if (git_dir := git_dirs.get(row.name)) is None else replace(row, repo=store.status(git_dir))
            for row in rows
        )

    def _touched(self, store: RepoStatusStore, git_dirs: Iterable[str], now: float) -> bool:
        before = store.version
        for git_dir in git_dirs:
            store.touch(git_dir, now)
        return store.version != before

    def _directory(self, window: WindowPlace) -> str:
        return self._reports.cwds.get(window.window_id) or window.system_directory()

    def _place(
        self, window: WindowPlace | None, located: dict[str, RepoPlace | None], remote: dict[int, RemoteAnswer]
    ) -> RepoPlace | None:
        """The repository `window` is in, noted in `located`; None for none, and for a window running ssh.

        A directory the last row step located is not located again. The ssh
        check, the dearer read, runs only for a window in a repository.
        """
        if window is None:
            return None
        directory = self._directory(window)
        if directory in located:
            place = located[directory]
        elif directory in self._located:
            place = self._located[directory]
        else:
            place = locate(directory, self._files)
        located[directory] = place
        return None if place is None or self._is_remote(window, directory, remote) else place

    def _is_remote(self, window: WindowPlace, directory: str, remote: dict[int, RemoteAnswer]) -> bool:
        """Whether `window`, in `directory`, runs ssh; the answer noted in `remote`, and reused while its group and directory hold."""
        group = window.foreground_group()
        if group is None:
            return window.is_remote()
        key = (group, directory)
        kept = remote.get(window.window_id) or self._remote.get(window.window_id)
        answer = kept[1] if kept is not None and kept[0] == key else window.is_remote()
        remote[window.window_id] = (key, answer)
        return answer


def active_windows(tabs: Sequence[TabRead]) -> dict[str, WindowPlace]:
    """Each Workspace's active window among `tabs`: the one focused last, the active tab's on a tie."""
    found: dict[str, WindowPlace] = {}
    for tab in sorted(tabs, key=lambda tab: not tab.is_active):
        if tab.workspace is None:
            continue
        window = tab.active_window()
        if window is None:
            continue
        best = found.get(tab.workspace)
        if best is None or window.last_focused_at > best.last_focused_at:
            found[tab.workspace] = window
    return found
