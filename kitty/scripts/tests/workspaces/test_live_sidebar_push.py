"""Live Sidebar push tests: kitty pushes the real Sidebar its rows, and the Sidebar reads kitty only when it must.

Each test runs its own private kitty (live_support) whose child processes
load a `sitecustomize` that logs every `ls` the Sidebar sends over remote
control, with its outcome, so a test can count the Sidebar's reads of kitty.
The Sidebar's screen text is compared exactly with the rendered view. Runs
only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import statistics
import tempfile
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Final, cast

from drawer_live import private_drawer
from kitty_remote.fake_kitty import unused_address
from kitty_remote.live_testing import QUIET_S, REPO, binary, real_conf_line, settled, wait_until
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.kitten_command import SIDEBAR_TOGGLE
from kitty_workspaces.nudge import nudge_address
from kitty_workspaces.row_codec import VERSION
from kitty_workspaces.sidebar_push import ROW_MAX_WAIT_S
from kitty_workspaces.snapshot_pass import BUDGET_S
from live_support import ALPHA, BETA, GAMMA, WATCHER, WorkspaceKitty
from repo_fixtures import new_repo
from test_live_sidebar import LiveSidebarTestCase, rows

_READ_LOGGER: Final = '''\
"""Logs each `ls` this process sends over remote control, with its outcome (test_live_sidebar_push)."""
import json
import os
import sys

sys.path.append({scripts!r})
from kitty_remote.client import KittyRemoteControl

_ls = KittyRemoteControl.ls


def _logged_ls(self, address):
    try:
        tree = _ls(self, address)
    except BaseException as error:
        _log(type(error).__name__)
        raise
    _log("ok")
    return tree


def _log(outcome):
    with open(os.environ["SIDEBAR_READS_LOG"], "a") as log:
        log.write(json.dumps({{"pid": os.getpid(), "outcome": outcome}}) + "\\n")


KittyRemoteControl.ls = _logged_ls
'''
_BURST_TABS: Final = 6
BURST: Final = "burst"
"""A recipe of several tabs: opening it is a burst of tab-bar changes."""
_KITTY_UNREACHABLE_S: Final = 2.5
"""Longer than the Sidebar's remote-control timeout (KittyRemoteControl.timeout, 2 s)."""
PUSH_BOUND_S: Final = 0.15
"""How soon a pushed change shows, the action included: the row step's burst timer (30 ms quiet, 100 ms at most)."""
_COST_RUNS: Final = 200
_COST_KITTEN: Final = '''\
"""No-UI kitten for the live push tests: times the row step on kitty's main thread."""
import json
import os
import sys
import time

sys.path.insert(0, {scripts!r})
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.sidebar_push import RowPasses, this_kittys_rows
from kitty_workspaces.transports import BossTransport


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    out, runs = args[1], int(args[2])
    reader = KittyObjectReader(boss)
    rows = this_kittys_rows(boss)
    passes = RowPasses(reader, lambda: LsReader(BossTransport(boss)), rows, lambda _delay, _fire: None)
    samples = []
    for _ in range(runs):
        rows.sidebar_listening()  # every step sends, as when the rows changed
        start = time.perf_counter_ns()
        passes.run_pass()
        samples.append(time.perf_counter_ns() - start)
    read = reader.read()
    result = {{"windows": sum(len(group) for tab in read.tabs() for group in tab.groups), "samples": samples}}
    with open(out + ".new", "w") as file:
        json.dump(result, file)
    os.replace(out + ".new", out)


handle_result.no_ui = True
'''


@contextmanager
def logged_kitty() -> Generator[tuple[WorkspaceKitty, Path]]:
    """A private kitty with the Workspace watcher whose Sidebar logs its reads; the kitty and the read log."""
    with tempfile.TemporaryDirectory(prefix="ws-live-reads-") as scratch:
        site = Path(scratch)
        (site / "sitecustomize.py").write_text(_READ_LOGGER.format(scripts=str(REPO / "scripts")))
        reads = site / "reads.jsonl"
        conf = (
            real_conf_line("tab_bar_filter"),
            f"watcher {WATCHER}",
            f"env PYTHONPATH={site}",
            f"env SIDEBAR_READS_LOG={reads}",
        )
        with WorkspaceKitty.private(conf, prefix="ws-live-push-") as kitty:
            yield kitty, reads


@contextmanager
def second_kitty(kitty: WorkspaceKitty) -> Generator[WorkspaceKitty]:
    """Another kitty on `kitty`'s config, runtime and state dirs: not the Main kitty, as `kitty` holds the lock."""
    address = unused_address()
    argv = [binary("kitty"), "--listen-on", address]
    with WorkspaceKitty.running(argv, address, kitty.config_dir, "second.log") as second:
        yield second


def reads(log: Path, pid: int | None = None) -> list[str]:
    """The outcome of every read the Sidebar process `pid` (default: any) made, in order."""
    if not log.exists():
        return []
    entries = [cast("Mapping[str, object]", json.loads(line)) for line in log.read_text().splitlines()]
    return [str(entry["outcome"]) for entry in entries if pid is None or entry["pid"] == pid]


def window_pid(kitty: WorkspaceKitty, window_id: int) -> int:
    """The pid of the process running in window `window_id`."""
    window = kitty.window(window_id)
    assert window is not None, f"window {window_id} is closed"
    return cast("int", cast("Mapping[str, object]", window)["pid"])


def parent_pid(pid: int) -> int:
    stat = Path(f"/proc/{pid}/stat").read_text()
    return int(stat[stat.rindex(")") + 2 :].split()[1])


class PushTestCase(LiveSidebarTestCase):
    reads_log: Path

    def setUp(self) -> None:
        self.kitty, self.reads_log = self.enterContext(logged_kitty())
        for name, tab_count in ((ALPHA, 2), (BETA, 2), (GAMMA, 1), (BURST, _BURST_TABS)):
            self.kitty.add_recipe(name, tab_count)

    def sidebar_reads(self) -> list[str]:
        return reads(self.reads_log, window_pid(self.kitty, self.sidebar))

    def assertRefreshed(self, step: Callable[[], None], expected: tuple[WorkspaceRow, ...]) -> None:
        """`step` shows `expected` in the Sidebar within PUSH_BOUND_S, counted from before `step` runs."""
        wanted = self.rendered(expected)
        started = time.monotonic()
        step()
        latency = self.assertShows(wanted, since=started)
        print(f" {latency * 1000:.0f} ms", end="", flush=True)
        self.assertLessEqual(latency, PUSH_BOUND_S, f"the Sidebar took {latency * 1000:.0f} ms")


class PushedRowsTest(PushTestCase):
    def test_a_burst_shows_in_the_sidebar_with_no_read_of_kitty(self) -> None:
        self.open(ALPHA)
        self.show_sidebar(rows(ALPHA, (ALPHA, 2)))
        self.assertEqual(self.sidebar_reads(), ["ok"], "the Sidebar did not read kitty once at start-up")

        steps: dict[str, tuple[Callable[[], None], tuple[WorkspaceRow, ...]]] = {
            "open a recipe of 6 tabs": (lambda: self.open(BURST), rows(BURST, (ALPHA, 2), (BURST, _BURST_TABS))),
            "switch": (lambda: self.open(ALPHA), rows(ALPHA, (ALPHA, 2), (BURST, _BURST_TABS))),
            "open another": (lambda: self.open(BETA), rows(BETA, (ALPHA, 2), (BURST, _BURST_TABS), (BETA, 2))),
            "open a tab": (
                lambda: self.kitty.action("new_tab_with_cwd"),
                rows(BETA, (ALPHA, 2), (BURST, _BURST_TABS), (BETA, 3)),
            ),
            "close a tab": (
                lambda: self.kitty.action("close_tab"),
                rows(BETA, (ALPHA, 2), (BURST, _BURST_TABS), (BETA, 2)),
            ),
            "close a Workspace": (
                lambda: self.kitty.action("close_session", "."),
                rows(None, (ALPHA, 2), (BURST, _BURST_TABS)),
            ),
        }
        for name, (step, expected) in steps.items():
            with self.subTest(step=name):
                self.assertRefreshed(step, expected)

        settled(self.sidebar_reads, QUIET_S)
        self.assertEqual(self.sidebar_reads(), ["ok"])
        self.assertLogClean(self.kitty)

    def test_a_sidebar_started_after_the_last_push_reads_the_right_rows(self) -> None:
        self.show_sidebar()
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.assertSidebarGone()

        self.open(ALPHA, BETA, GAMMA, BETA)
        self.kitty.action("new_tab_with_cwd")

        self.show_sidebar(rows(BETA, (ALPHA, 2), (BETA, 3), (GAMMA, 1)))
        self.assertEqual(self.sidebar_reads(), ["ok"])
        self.assertLogClean(self.kitty)

    def test_a_kitty_that_is_not_the_main_kitty_pushes_its_sidebar_its_rows(self) -> None:
        self.kitty = self.enterContext(second_kitty(self.kitty))
        self.show_sidebar()
        self.assertRefreshed(lambda: self.open(GAMMA), rows(GAMMA, (GAMMA, 1)))
        self.assertRefreshed(lambda: self.open(BURST), rows(BURST, (GAMMA, 1), (BURST, _BURST_TABS)))
        settled(self.sidebar_reads, QUIET_S)
        self.assertEqual(self.sidebar_reads(), ["ok"])
        self.assertLogClean(self.kitty)


class UnreachableKittyTest(PushTestCase):
    def test_a_message_of_an_unknown_version_makes_the_sidebar_read_and_it_recovers_after_kitty_was_unreachable(
        self,
    ) -> None:
        self.open(ALPHA)
        self.show_sidebar(rows(ALPHA, (ALPHA, 2)))
        sidebar_pid = window_pid(self.kitty, self.sidebar)
        kitty_pid = parent_pid(sidebar_pid)
        # A push from the burst that docked the Sidebar would clear the error itself: let it land first.
        time.sleep(3 * ROW_MAX_WAIT_S)

        os.kill(kitty_pid, signal.SIGSTOP)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
                sender.sendto(bytes([VERSION + 1, 0]), nudge_address(os.getuid(), kitty_pid))
            time.sleep(_KITTY_UNREACHABLE_S)
        finally:
            os.kill(kitty_pid, signal.SIGCONT)

        def outcomes() -> list[str]:
            return reads(self.reads_log, sidebar_pid)

        self.assertTrue(
            wait_until(lambda: "TimeoutError" in outcomes() and outcomes()[-1] == "ok", 10.0),
            f"the Sidebar's reads: {outcomes()}; it never read kitty again after the failure",
        )
        self.assertEqual(outcomes()[0], "ok", "no start-up read")
        self.assertShows(self.rendered(rows(ALPHA, (ALPHA, 2))))
        self.assertRefreshed(lambda: self.open(BETA), rows(BETA, (ALPHA, 2), (BETA, 2)))


class NoSidebarTest(PushTestCase):
    def test_without_a_sidebar_and_in_a_drawer_kitty_events_log_no_errors(self) -> None:
        log = self.kitty.quiet_log()
        self.open(ALPHA, BETA, ALPHA)
        self.kitty.action("new_tab_with_cwd")
        self.kitty.action("close_tab")
        self.kitty.action("close_session", ".")
        self.assertEqual(self.kitty.quiet_log(), log)

        with private_drawer(self.kitty, WorkspaceKitty, f"ws-live-drawer-{os.getpid()}") as drawer:
            drawer_log = drawer.quiet_log()
            drawer.action("new_tab")
            drawer.action("next_tab")
            drawer.action("close_tab")
            self.assertEqual(drawer.quiet_log(), drawer_log)
            self.assertLogClean(drawer)
        self.assertEqual(reads(self.reads_log), [])


class RowStepCostTest(PushTestCase):
    def measure(self) -> tuple[int, list[int]]:
        """(windows, ns of kitty's main thread per row step)."""
        kitten = self.kitty.config_dir / "measure_row_step.py"
        kitten.write_text(_COST_KITTEN.format(scripts=str(REPO / "scripts")))
        out = self.kitty.config_dir / "row_step.json"
        out.unlink(missing_ok=True)
        self.kitty.action("kitten", str(kitten), str(out), str(_COST_RUNS))
        self.assertTrue(
            wait_until(out.exists, 10.0), f"the measuring kitten never answered:\n{self.kitty.log.read_text()}"
        )
        measured = cast("dict[str, object]", json.loads(out.read_text()))
        return cast("int", measured["windows"]), cast("list[int]", measured["samples"])

    def test_the_row_step_stays_within_the_pass_budget(self) -> None:
        new_repo(
            self.kitty.config_dir
        )  # every Workspace's windows sit in it: each row step resolves its Workspace repo
        names = [f"w{n}" for n in range(8)]
        for name in names:
            self.kitty.add_recipe(name, 5)
        self.show_sidebar()
        for windows, opened, sidebar in ((21, names[:4], True), (41, names[4:], True), (41, (), False)):
            self.open(*opened)
            if not sidebar:
                self.kitty.kitten(SIDEBAR_TOGGLE)
                self.assertSidebarGone()
            with self.subTest(windows=windows, sidebar=sidebar):
                counted, samples = self.measure()
                self.assertEqual(counted, windows)
                median, p90 = statistics.median(samples) / 1e6, statistics.quantiles(samples, n=10)[-1] / 1e6
                print(f"\n  {windows} windows, Sidebar {sidebar}: row step median {median:.3f} ms, p90 {p90:.3f} ms")
                self.assertLess(median, BUDGET_S * 1e3)
                self.assertLess(p90, BUDGET_S * 1e3)
