"""Live Repo status: the Sidebar's Repo status line follows a Workspace's active window through real git repositories.

Each test runs its own private kitty (live_support) with the real Sidebar
docked, and compares the Sidebar's screen text exactly with the rendered
view. The private kitty's shell is /bin/sh, with no shell integration, so
the tests send what kitty's shell integration would: the directory after a
`cd` (OSC 7) and a command's start and end around it (OSC 133 C and D).
The dirty mark tests put a `git` ahead of the real one on the private
kitty's PATH, which notes the pid of each dirty check kitty starts, so a
test can wait until every check has ended, and can make a check hang. The
no-git test gives kitty a PATH of links to every program on the test's own
PATH except `git`. The nvim save hook tests run nvim with the hook loaded
in a window of the private kitty, its shell reporting nothing. Runs only
with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Final
from unittest import mock

from drawer_live import private_drawer
from kitty_remote.client import RemoteControlError
from kitty_remote.live_testing import RC, KittyInstance, poll, settled, type_text, wait_until
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.kitten_command import SIDEBAR_TOGGLE
from kitty_workspaces.repo_status import Dirty, RepoStatus
from kitty_workspaces.repo_status_store import CHECK_TIMEOUT_S
from live_support import ALPHA, BETA, WorkspaceKitty
from repo_fixtures import (
    COMMIT_ENV,
    SHELL_COMMIT,
    SHELL_GIT,
    conflicting_repo,
    git,
    is_running,
    new_repo,
    short_commit,
    stopped_rebase,
    temp_dir,
    wait_for_ssh,
)
from test_live_sidebar import LiveSidebarTestCase, rows, screen
from test_repo_status_nvim_hook import hooked_nvim

_REPORT_CWD = r"""printf '\033]7;file://%s%s\033\\' "$(hostname)" "$PWD" """
_COMMAND_START = r"printf '\033]133;C\007'"
_COMMAND_END = r"printf '\033]133;D;0\007'"


def cd(kitty: KittyInstance, directory: Path) -> None:
    """`cd` in the active window's shell, then report the directory as shell integration does."""
    type_text(kitty.address, f"cd {shlex.quote(str(directory))}; {_REPORT_CWD}\r")


def finish(kitty: KittyInstance, command: str) -> None:
    """Run `command` in the active window's shell between the marks of a command's start and end."""
    type_text(kitty.address, f"{_COMMAND_START}; {command}; {_COMMAND_END}\r")


def in_repo(workspaces: tuple[WorkspaceRow, ...], name: str, status: RepoStatus) -> tuple[WorkspaceRow, ...]:
    """`workspaces` with Workspace `name` showing `status`."""
    return tuple(replace(row, repo=status) if row.name == name else row for row in workspaces)


class RepoStatusTestCase(LiveSidebarTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.scratch = scratch = temp_dir(self)
        self.plain = scratch / "plain"
        self.plain.mkdir()
        self.repo = new_repo(scratch / "repo")
        self.other_repo = new_repo(scratch / "other", branch="trunk")

    def show_alpha(self) -> tuple[WorkspaceRow, ...]:
        """Open Workspace alpha and show the Sidebar with its row; that row, no Repo status on it."""
        self.open(ALPHA)
        alpha = rows(ALPHA, (ALPHA, 2))
        self.show_sidebar(alpha)
        return alpha

    def assertDetaches(self, alpha: tuple[WorkspaceRow, ...], repo: Path) -> None:
        """A finished `git switch --detach` in the active window shows alpha's row at `repo`'s commit, detached."""
        detached = in_repo(alpha, ALPHA, RepoStatus(short_commit(repo), detached=True))
        self.assertRefreshed(lambda: finish(self.kitty, "git switch -q --detach"), detached)


class BranchLineTest(RepoStatusTestCase):
    def test_the_branch_line_follows_cd_switch_detach_and_cd_out(self) -> None:
        alpha = self.show_alpha()

        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))
        self.assertRefreshed(
            lambda: finish(self.kitty, "git switch -q -c other"), in_repo(alpha, ALPHA, RepoStatus("other"))
        )
        self.assertDetaches(alpha, self.repo)
        self.assertRefreshed(lambda: cd(self.kitty, self.plain), alpha)
        self.assertLogClean(self.kitty)

    def test_focusing_a_window_in_another_repository_switches_the_row_to_it(self) -> None:
        alpha = self.show_alpha()
        first = self.kitty.active_window()
        assert first is not None, "no window has focus"
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))

        before = self.kitty.window_ids()
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")
        second = self.kitty.opened_since(before)
        assert second is not None, "the split never opened"
        self.assertTrue(wait_until(lambda: self.kitty.active_window() == second), "the split never took focus")
        self.assertRefreshed(lambda: cd(self.kitty, self.other_repo), in_repo(alpha, ALPHA, RepoStatus("trunk")))

        self.assertRefreshed(lambda: self.kitty.focus_window(first), in_repo(alpha, ALPHA, RepoStatus("main")))
        self.assertRefreshed(lambda: self.kitty.focus_window(second), in_repo(alpha, ALPHA, RepoStatus("trunk")))
        self.assertLogClean(self.kitty)

    def test_a_window_running_ssh_shows_no_repo_status_whatever_it_reported(self) -> None:
        self.assertSshHidesTheBranchLine("bash -c 'exec -a ssh sleep 600'")

    def test_a_window_running_ssh_inside_a_pipeline_shows_no_repo_status(self) -> None:
        # The private kitty's /bin/sh has job control: the members of a pipeline are its children, siblings of sleep.
        self.assertSshHidesTheBranchLine("sleep 600 | bash -c 'exec -a ssh sleep 600'")

    def assertSshHidesTheBranchLine(self, command: str) -> None:
        """In a window that reported a repository, `command` starting ssh hides the branch line at the next row step."""
        alpha = self.show_alpha()
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))
        window_id = self.kitty.active_window()
        assert window_id is not None, "no window has focus"
        window = self.kitty.window(window_id)
        assert window is not None, "the active window closed"

        type_text(self.kitty.address, f"{command}\r")
        # A row step before `exec -a ssh` would cache the job as local, so let ssh run first.
        wait_for_ssh(window["pid"])

        # Nothing kitty reports marks ssh starting: a tab-bar change runs the row step.
        self.assertRefreshed(lambda: self.kitty.action("set_tab_title", "remote"), alpha)
        self.assertLogClean(self.kitty)

    def test_a_sidebar_toggled_on_shows_the_branch_lines_at_once(self) -> None:
        self.open(BETA, ALPHA)
        cd(self.kitty, self.repo)
        workspaces = rows(ALPHA, (BETA, 2), (ALPHA, 2))
        self.show_sidebar(in_repo(workspaces, ALPHA, RepoStatus("main")))

        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.assertSidebarGone()
        self.show_sidebar(in_repo(workspaces, ALPHA, RepoStatus("main")))
        self.assertLogClean(self.kitty)


class CheckoutKindTest(RepoStatusTestCase):
    def test_a_linked_worktree_shows_the_worktree_glyph_and_its_main_checkout_the_branch_glyph(self) -> None:
        worktree = self.scratch / "worktree"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(worktree))
        alpha = self.show_alpha()

        side = RepoStatus("side", linked_worktree=True)
        self.assertRefreshed(lambda: cd(self.kitty, worktree), in_repo(alpha, ALPHA, side))
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))
        self.assertLogClean(self.kitty)

    def test_a_submodule_shows_its_own_branch_or_commit_never_the_worktree_glyph(self) -> None:
        git(self.repo, "submodule", "add", "-q", str(self.other_repo), "lib")
        submodule = self.repo / "lib"
        alpha = self.show_alpha()

        self.assertRefreshed(lambda: cd(self.kitty, submodule), in_repo(alpha, ALPHA, RepoStatus("trunk")))
        self.assertDetaches(alpha, submodule)
        self.assertLogClean(self.kitty)


class OperationTest(RepoStatusTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.conflicted = conflicting_repo(self.scratch / "conflicted")
        # The stopped rebase leaves `f` unmerged: the repository is dirty.
        self.rebasing = replace(stopped_rebase(self.conflicted), dirty=Dirty.DIRTY)

    def test_a_rebase_stopped_on_a_conflict_shows_until_it_is_aborted(self) -> None:
        git(self.conflicted, "switch", "-q", "topic")
        alpha = self.show_alpha()
        on_topic = in_repo(alpha, ALPHA, RepoStatus("topic"))
        self.assertRefreshed(lambda: cd(self.kitty, self.conflicted), on_topic)

        rebasing = in_repo(alpha, ALPHA, self.rebasing)
        status_line = self.rendered(rebasing)[2]
        self.assertIn(self.rebasing.branch_label, status_line)
        self.assertTrue(status_line.endswith(" REBASE ●"), f"the dock cuts the word or the mark: {status_line!r}")
        self.assertRefreshed(lambda: finish(self.kitty, f"{SHELL_GIT} rebase main >/dev/null 2>&1"), rebasing)
        self.assertRefreshed(lambda: finish(self.kitty, "true"), rebasing)
        self.assertRefreshed(lambda: finish(self.kitty, f"{SHELL_GIT} rebase --abort"), on_topic)
        self.assertLogClean(self.kitty)

    def test_a_rebase_in_a_linked_worktree_shows_on_its_row_only(self) -> None:
        worktree = self.scratch / "wt"
        git(self.conflicted, "worktree", "add", str(worktree), "topic")
        alpha = self.show_alpha()
        self.assertRefreshed(lambda: cd(self.kitty, self.conflicted), in_repo(alpha, ALPHA, RepoStatus("main")))

        both = in_repo(rows(BETA, (ALPHA, 2), (BETA, 2)), ALPHA, RepoStatus("main"))
        self.assertRefreshed(lambda: self.open(BETA), both)
        on_topic = in_repo(both, BETA, RepoStatus("topic", linked_worktree=True))
        self.assertRefreshed(lambda: cd(self.kitty, worktree), on_topic)
        rebasing = in_repo(both, BETA, replace(self.rebasing, linked_worktree=True))
        self.assertRefreshed(lambda: finish(self.kitty, f"{SHELL_GIT} rebase main >/dev/null 2>&1"), rebasing)
        self.assertRefreshed(lambda: finish(self.kitty, f"{SHELL_GIT} rebase --abort"), on_topic)
        self.assertLogClean(self.kitty)


_PUSHED_S: Final = 0.3
"""How long after a dirty check ends its push has surely shown: the check's tick (20 ms), the row burst (100 ms at
most) and the Sidebar's draw."""
_CHECKS_TIMEOUT_S: Final = 20.0


class DirtyCheckTestCase(RepoStatusTestCase):
    """A private kitty whose `git` notes the pid of each dirty check it runs, then runs the real git as it is."""

    def setUp(self) -> None:
        bin_dir = temp_dir(self) / "bin"
        bin_dir.mkdir()
        real_git = shutil.which("git")
        assert real_git is not None, "no git on PATH"
        self.real_git = real_git
        self.check_log = bin_dir / "checks"
        self.check_log.touch()
        self.git_on_path = bin_dir / "git"
        self.dirty_check_runs()
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}))
        super().setUp()

    def dirty_check_runs(self, then: str = "") -> None:
        """kitty's `git` notes a dirty check's pid, then runs the shell `then` (git's first argument is its first
        option), then the real git, which every other git command runs at once."""
        self.git_on_path.write_text(
            f'#!/bin/sh\nif [ "$1" = --no-optional-locks ]; then\n'
            f"echo $$ >> {shlex.quote(str(self.check_log))}\n{then}\nfi\n"
            f'exec {shlex.quote(self.real_git)} "$@"\n'
        )
        self.git_on_path.chmod(0o755)

    def checks(self) -> list[int]:
        """The pids of the dirty checks started so far, in order."""
        return [int(pid) for pid in self.check_log.read_text().split()]

    def checks_settled(self, more_than: int) -> int:
        """Wait until more than `more_than` dirty checks started and none has run for a while; how many started."""
        count, running = settled(
            lambda: (len(pids := self.checks()), any(is_running(pid) for pid in pids)), _PUSHED_S, _CHECKS_TIMEOUT_S
        )
        self.assertGreater(count, more_than, "no dirty check started")
        self.assertFalse(running, "a dirty check never ended")
        return count

    def check_started_after(self, count: int) -> int:
        """The pid of the first dirty check started after the first `count`, once it starts."""
        started = poll(lambda: self.checks()[count:] or None, _CHECKS_TIMEOUT_S, 0.002)
        assert started is not None, "no dirty check started"
        return started[0]

    def assertShowsOnceChecked(self, expected: tuple[WorkspaceRow, ...], more_than: int) -> int:
        """Once more than `more_than` checks ran and ended, and their push had time to show, the Sidebar shows
        `expected`; how many checks started."""
        count = self.checks_settled(more_than)
        time.sleep(_PUSHED_S)
        self.assertEqual(screen(self.kitty, self.sidebar), self.rendered(expected))
        return count


class DirtyMarkTest(DirtyCheckTestCase):
    def test_an_untracked_file_shows_the_mark_until_committed_and_an_ignored_one_never_does(self) -> None:
        (self.repo / ".gitignore").write_text("ignored\n")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-q", "-m", "ignore")
        alpha = self.show_alpha()
        clean = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.CLEAN))
        dirty = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.DIRTY))
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), clean)
        count = self.checks_settled(0)

        self.assertRefreshed(lambda: finish(self.kitty, "echo x > new"), dirty)
        count = self.checks_settled(count)
        finish(self.kitty, f"{SHELL_GIT} add new")
        count = self.assertShowsOnceChecked(dirty, count)
        self.assertRefreshed(lambda: finish(self.kitty, f"{SHELL_COMMIT} -q -m new"), clean)
        count = self.checks_settled(count)
        finish(self.kitty, "echo x > ignored")
        self.assertShowsOnceChecked(clean, count)
        self.assertLogClean(self.kitty)

    def test_two_workspaces_in_one_repository_run_one_check_per_trigger(self) -> None:
        self.open(ALPHA)
        cd(self.kitty, self.repo)
        self.open(BETA)
        cd(self.kitty, self.repo)
        main = RepoStatus("main", dirty=Dirty.CLEAN)
        self.show_sidebar(in_repo(in_repo(rows(BETA, (ALPHA, 2), (BETA, 2)), ALPHA, main), BETA, main))
        count = self.checks_settled(0)

        finish(self.kitty, "true")
        self.assertEqual(self.checks_settled(count), count + 1)
        self.assertLogClean(self.kitty)

    def test_a_commit_while_a_check_runs_never_finds_the_index_locked(self) -> None:
        # 10,000 files whose stat info the index no longer matches: each check re-reads them all. The check waits
        # 0.1 s before git starts, so commits from the test process already run when git looks at the index.
        big = new_repo(self.scratch / "big")
        for directory in range(100):
            (big / f"d{directory}").mkdir()
            for file in range(100):
                (big / f"d{directory}" / f"f{file}").write_text("x\n")
        git(big, "add", "-A")
        git(big, "commit", "-q", "-m", "files")
        self.dirty_check_runs("sleep 0.1")
        alpha = self.show_alpha()
        self.assertRefreshed(lambda: cd(self.kitty, big), in_repo(alpha, ALPHA, RepoStatus("main")))
        count = self.checks_settled(0)

        beside = 0
        for round_ in range(5):
            stale_s = time.time() - 1000 * (round_ + 1)
            for path in big.glob("d*/f*"):
                os.utime(path, (stale_s, stale_s))
            finish(self.kitty, "true")
            pid = self.check_started_after(count)
            while is_running(pid):
                self.commit_beside(big)
                beside += 1
            count = self.checks_settled(count)
        self.assertGreater(beside, 0, "no commit ran beside a check")
        self.assertLogClean(self.kitty)

    def commit_beside(self, repo: Path) -> None:
        try:
            git(repo, "commit", "-q", "--allow-empty", "-m", "beside")
        except subprocess.CalledProcessError as error:
            self.fail(f"git commit failed beside a dirty check: {error.stderr}")

    def test_quitting_kitty_kills_a_running_check(self) -> None:
        self.dirty_check_runs("exec sleep 600")
        count = len(self.checks())
        alpha = self.show_alpha()
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))
        pid = self.check_started_after(count)
        started = time.monotonic()
        self.assertTrue(is_running(pid))

        with suppress(RemoteControlError, OSError):
            self.kitty.action("quit")
        self.assertTrue(wait_until(lambda: not RC.is_listening(self.kitty.address)), "kitty did not quit")
        self.assertLess(time.monotonic() - started, CHECK_TIMEOUT_S, "the check's timeout, not quitting, may kill it")
        self.assertTrue(wait_until(lambda: not is_running(pid), 5.0), "the dirty check outlived kitty")


_TIMEOUT_S: Final = 2.0
_BACKOFF_S: Final = 30.0
"""The issue's limit on a dirty check and its back-off after one timed out, written out so that a store with other
numbers fails."""
_UNKNOWN_BY_S: Final = 5.0
"""How long after `cd` a hanging check's `?` has surely shown: its 2-second limit, a tick, the row burst and a draw."""
_TRIGGER_GAP_S: Final = 1.0


class SlowGitTest(DirtyCheckTestCase):
    def test_a_check_past_2_seconds_shows_unknown_and_no_trigger_checks_again_for_30_seconds(self) -> None:
        self.dirty_check_runs("exec sleep 600")
        count = len(self.checks())
        alpha = self.show_alpha()
        before_cd = time.monotonic()
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main")))
        pid = self.check_started_after(count)
        finish(self.kitty, "true")  # queues a rerun after the check, which its timeout drops

        unknown_rows = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.UNKNOWN))
        unknown = self.rendered(unknown_rows)
        self.assertRegex(unknown[2], r" main +\?$", "the branch, then `?` at the right edge")
        shown_at = poll(
            lambda: time.monotonic() if screen(self.kitty, self.sidebar) == unknown else None, _UNKNOWN_BY_S, 0.01
        )
        if shown_at is None:
            self.fail(f"the Sidebar shows {screen(self.kitty, self.sidebar)}, never {unknown}")
        self.assertGreaterEqual(shown_at - before_cd, _TIMEOUT_S, "`?` before the check ran its 2 seconds")
        self.assertTrue(wait_until(lambda: not is_running(pid)), "the timed-out check still runs")

        self.assertRefreshed(lambda: cd(self.kitty, self.plain), alpha)
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), unknown_rows)
        self.assertEqual(len(self.checks()), count + 1, "leaving the repository and coming back ended its rest")

        # The timeout came at most a tick, the row burst and a draw (about 0.3 s) before `?` showed, never after, so
        # the rest ends between shown_at + 29.7 s and shown_at + 30 s: triggers until shown_at + 28 s all land in it,
        # and one at shown_at + 30.5 s after it.
        triggers: tuple[Callable[[], object], ...] = (
            lambda: finish(self.kitty, "true"),
            lambda: cd(self.kitty, self.repo),
            lambda: self.kitty.action("set_tab_title", "slow"),
            self.leave_and_return,
        )
        sent = 0
        while time.monotonic() < shown_at + _BACKOFF_S - 2.0:
            triggers[sent % len(triggers)]()
            sent += 1
            time.sleep(_TRIGGER_GAP_S)
        self.assertGreater(sent, 15, "too few triggers in the rest")
        time.sleep(_PUSHED_S)
        self.assertEqual(len(self.checks()), count + 1, "a check started while its repository rests")
        self.assertEqual(screen(self.kitty, self.sidebar), unknown)

        time.sleep(max(0.0, shown_at + _BACKOFF_S + 0.5 - time.monotonic()))
        finish(self.kitty, "true")
        second = self.check_started_after(count + 1)
        self.assertTrue(wait_until(lambda: not is_running(second), _UNKNOWN_BY_S), "the second check still runs")
        self.assertLogClean(self.kitty)

    def leave_and_return(self) -> None:
        cd(self.kitty, self.plain)
        time.sleep(_PUSHED_S)
        cd(self.kitty, self.repo)


class NoGitTest(RepoStatusTestCase):
    """kitty's PATH holds every program of the test's PATH but `git`, each linked into one directory."""

    def setUp(self) -> None:
        farm = temp_dir(self) / "bin"
        farm.mkdir()
        for directory in os.environ["PATH"].split(os.pathsep):
            with suppress(OSError):
                for entry in os.scandir(directory):
                    link = farm / entry.name
                    if entry.name != "git" and not link.is_symlink():
                        link.symlink_to(entry.path)
        self.assertIsNone(shutil.which("git", path=str(farm)), "git on the PATH meant to have none")
        self.enterContext(mock.patch.dict(os.environ, {"PATH": str(farm)}))
        super().setUp()

    def test_rows_show_their_branch_and_unknown_and_kitty_logs_no_error(self) -> None:
        alpha = self.show_alpha()
        unknown = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertRegex(self.rendered(unknown)[2], r" main +\?$", "the branch, then `?` at the right edge")
        self.assertRefreshed(lambda: cd(self.kitty, self.repo), unknown)
        self.assertRefreshed(lambda: finish(self.kitty, "true"), unknown)

        both = in_repo(rows(BETA, (ALPHA, 2), (BETA, 2)), ALPHA, RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertRefreshed(lambda: self.open(BETA), both)
        trunk = RepoStatus("trunk", dirty=Dirty.UNKNOWN)
        self.assertRefreshed(lambda: cd(self.kitty, self.other_repo), in_repo(both, BETA, trunk))
        self.assertLogClean(self.kitty)


_FUGITIVE_COMMIT: Final = """\
-- fugitive's `:Git commit` in its order of events, fugitive not being installed: the commit message is written in a
-- split and its buffer wiped; git commits after that (fugitive's editor script polls every 50 ms); once git exits,
-- `User FugitiveChanged` fires with the git directory in g:fugitive_event.
local git_dir = %s
vim.api.nvim_create_user_command("FugitiveCommit", function()
  local message = git_dir .. "/COMMIT_EDITMSG"
  vim.cmd.split(vim.fn.fnameescape(message))
  vim.bo.bufhidden = "wipe"
  vim.api.nvim_create_autocmd("BufWipeout", {
    buffer = 0,
    once = true,
    callback = function()
      vim.defer_fn(function()
        vim.system({ "git", "commit", "-q", "-F", message }, { cwd = vim.fs.dirname(git_dir) }, function()
          vim.schedule(function()
            vim.g.fugitive_event = git_dir
            vim.api.nvim_exec_autocmds("User", { pattern = "FugitiveChanged" })
            vim.g.fugitive_event = nil
          end)
        end)
      end, 50)
    end,
  })
end, {})
"""
"""A Lua file defining `:FugitiveCommit`, which commits the index of the repository at the git directory `%s`."""


class NvimSaveHookTest(DirtyCheckTestCase):
    """nvim with the save hook loaded in the private kitty's active window, whose shell reports nothing."""

    def nvim(self, file: Path, *lua_files: Path) -> None:
        """Start nvim with the save hook and `lua_files` loaded, editing `file`; returns once nvim draws it."""
        window = self.kitty.active_window()
        assert window is not None, "no window has focus"
        variables = [f"{key}={value}" for key, value in COMMIT_ENV.items()]
        command = shlex.join(["env", *variables, *hooked_nvim("nvim", *lua_files), str(file)])
        type_text(self.kitty.address, f"{command}\r")
        # A new file shows nvim's `~` filler lines below its one line.
        drawn = wait_until(lambda: sum(line.rstrip() == "~" for line in screen(self.kitty, window)) > 2, 10.0)
        self.assertTrue(drawn, "nvim never drew")

    def ex(self, command: str) -> None:
        """Run the ex `command` in the nvim in the active window."""
        type_text(self.kitty.address, f":{command}\r")

    def test_a_save_in_nvim_shows_the_dirty_mark_with_no_command_run(self) -> None:
        alpha = self.show_alpha()
        self.assertRefreshed(
            lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.CLEAN))
        )
        count = self.checks_settled(0)

        self.nvim(self.repo / "saved.txt")
        dirty = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.DIRTY))
        self.assertRefreshed(lambda: self.ex("call setline(1, 'x') | write"), dirty)
        self.assertEqual(self.checks_settled(count), count + 1, "something besides the save checked the repository")
        self.assertLogClean(self.kitty)

    def test_a_save_in_another_repository_updates_the_workspace_that_has_it(self) -> None:
        self.open(ALPHA)
        cd(self.kitty, self.repo)
        self.open(BETA)
        cd(self.kitty, self.other_repo)
        trunk = RepoStatus("trunk", dirty=Dirty.CLEAN)
        both = in_repo(
            in_repo(rows(BETA, (ALPHA, 2), (BETA, 2)), ALPHA, RepoStatus("main", dirty=Dirty.CLEAN)), BETA, trunk
        )
        self.show_sidebar(both)
        count = self.checks_settled(0)

        self.nvim(self.repo / "saved.txt")  # from beta's window, in the other repository
        dirty = in_repo(both, ALPHA, RepoStatus("main", dirty=Dirty.DIRTY))
        self.assertRefreshed(lambda: self.ex("call setline(1, 'x') | write"), dirty)
        self.assertEqual(self.checks_settled(count), count + 1, "the save checked more than alpha's repository")
        self.assertLogClean(self.kitty)

    def test_a_commit_fugitive_makes_from_nvim_clears_the_dirty_mark(self) -> None:
        alpha = self.show_alpha()
        self.assertRefreshed(
            lambda: cd(self.kitty, self.repo), in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.CLEAN))
        )
        fugitive = self.scratch / "fugitive_commit.lua"
        fugitive.write_text(_FUGITIVE_COMMIT % json.dumps(str(self.repo / ".git")))
        self.nvim(self.repo / "saved.txt", fugitive)
        dirty = in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.DIRTY))
        self.assertRefreshed(lambda: self.ex("call setline(1, 'x') | write"), dirty)
        count = self.checks_settled(0)
        git(self.repo, "add", "saved.txt")

        self.ex("FugitiveCommit")
        self.ex("call setline(1, 'saved') | wq")
        # Two checks: the message's save starts one before the commit (the file staged: dirty), fugitive's event one after.
        self.assertShowsOnceChecked(in_repo(alpha, ALPHA, RepoStatus("main", dirty=Dirty.CLEAN)), count + 1)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s"), "saved")
        self.assertLogClean(self.kitty)


class NoSidebarTest(RepoStatusTestCase):
    def test_without_a_sidebar_and_in_a_drawer_repository_events_log_no_errors(self) -> None:
        self.open(ALPHA)
        log = self.kitty.quiet_log()
        cd(self.kitty, self.repo)
        finish(self.kitty, "git switch -q -c other")
        self.kitty.action("next_tab")  # focus moves to alpha's other tab and back
        self.kitty.action("next_tab")
        cd(self.kitty, self.plain)
        self.assertEqual(self.kitty.quiet_log(), log)

        with private_drawer(self.kitty, WorkspaceKitty, f"ws-live-repo-drawer-{os.getpid()}") as drawer:
            drawer_log = drawer.quiet_log()
            cd(drawer, self.repo)
            finish(drawer, "git switch -q -c third")
            drawer.action("new_tab")
            drawer.action("close_tab")
            self.assertEqual(drawer.quiet_log(), drawer_log)
            self.assertLogClean(drawer)
