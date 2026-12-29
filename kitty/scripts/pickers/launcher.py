"""The launcher: opens a Picker over the Target window, from inside kitty's process (docs/adr/0001).

On each open it:
- ranks the rows run before by the source's usage store (pickers.frecency),
  then makes the Picker source for the Target window with those ranks
  (source.Opening), asks it for its rows and keeps it, to act on the reply;
- writes the rows to a per-open row file under $XDG_RUNTIME_DIR (protocol.encode);
- opens `kitty-picker <row file>` in a float placed at the top-centre of the tab
  area, sized once for the whole open (palette_size), shown at once, in the
  Picker's look (theme.LAUNCH_COLOURS), the binary
  started without forking kitty (kitty_float.spawn, docs/adr/0003);
- on a run reply (a user var, protocol.parse_reply), closes the overlay
  handing the Target window back at once (kitty_float.host.hand_back), then the
  source runs the row against the Target window in the same call, and the run
  is recorded in the usage store;
- on each delete reply (`ctrl+d` twice, only for a source.DeletingSource,
  which the row file says), has the source delete the row on a later tick of
  kitty's main loop while the Picker stays open, then forgets the row's use in
  the usage store;
- deletes the row file when the overlay closes, whatever closed it.

One Picker floats per tab, and nothing is built for an open the float host
turns down (host.claim). A Picker's key pressed while it is open closes it:
its key map over the Picker, or its Leader chord, whose Leader key pressed in
the Picker closed it, the Target window handed back at once
(host.leader_chord_target), and whose leaf then opens nothing
(host.pressed_again). Pressed while another Picker or the Which-key popup is
open, it closes that one and opens over the same Target window once kitty has
removed it (the float host's Kind).

While the trace is on (World.trace: kitty started with KITTY_PICKER_TRACE=1),
the row file also carries when the kitten's handler started and when the rows
were built, on CLOCK_MONOTONIC, and the binary runs with `--trace=<ns>`, when
the launcher asked kitty for the overlay: it adds its own stamps and appends
the open's line to TRACE_LOG (crates/picker/src/trace.rs).
With the trace off no clock is read. `warm_up` builds the Command palette's
rows once without opening it, as kitty starts (scripts/picker_warmup_watcher.py).

Every failure shows in kitty's error window with its cause: a missing binary
(with the command that installs it), a row file that cannot be written, a
reply from another protocol version, a vanished Target window, a row that
cannot run or be deleted (source.RunFailed, source.DeleteFailed, their
message alone), a run that cannot be recorded or a delete whose use cannot be
forgotten. Nothing falls back to kitty's built-in palette.

Given `next-waiting-agent` instead of a Picker source, it runs Next waiting
agent (next_waiting_agent) from the same copy; when no Waiting agent other
than the Target window exists, that opens the Agent picker over the Target
window as the source's own name opens it (AGENT_PICKER), its World made only
then.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Final

from kitty_float.geometry import Anchor
from kitty_float.host import Kind, KittyInternals, KittyWindow, Placement, claim, load_internals, open_placed
from kitty_float.host import KittyInternalsMissing as KittyInternalsMissing  # picker_kitten.py catches it from here
from kitty_float.protocol import BoxSize
from kitty_float.runner import RunAfterClose, require_combine
from kitty_float.spawn import INSTALL_DIR, load_no_fork, not_installed

from pickers import agents, commands, frecency, next_waiting_agent, session_load, sessions, tabs, windows, workspaces
from pickers.files import write_new
from pickers.protocol import (
    CHROME_LINES,
    REPLY_VAR,
    Delete,
    Failed,
    ProtocolError,
    RowFile,
    Run,
    Trace,
    encode,
    parse_reply,
)
from pickers.source import (
    RELIED_ON_BY,
    DeleteFailed,
    DeletingSource,
    Opening,
    PickerBoss,
    PickerSource,
    RunFailed,
    failure_title,
    kitty_cache_dir,
)
from pickers.theme import LAUNCH_COLOURS

BINARY: Final = INSTALL_DIR / "kitty-picker"
"""The Pickers' binary, where kitty_float.spawn.INSTALL puts it."""
SourceFactory = Callable[[Opening], PickerSource]
"""A Picker source for one open: its Target window and the frecency ranks of its usage keys."""


@dataclass(frozen=True, slots=True)
class Registered:
    """A Picker source as the launcher knows it before making one for an open."""

    title: str
    """The Picker's name, in its frame and its error window's title; it names its failures before the source is made."""
    placeholder: str
    """The muted hint on the input line while the query is empty."""
    make: SourceFactory
    usage: str | None = None
    """The name of the source whose usage store this one shares, for rows run either way; None for its own."""


AGENT_PICKER: Final = "agents"
"""The Picker source Next waiting agent opens when no Waiting agent other than the Target window exists."""
SOURCES: Final[Mapping[str, Registered]] = {
    "commands": Registered(commands.TITLE, commands.PLACEHOLDER, commands.source),
    "workspaces": Registered(workspaces.TITLE, workspaces.PLACEHOLDER, workspaces.source),
    "windows": Registered(windows.TITLE, windows.PLACEHOLDER, windows.source),
    "tabs": Registered(tabs.TITLE, tabs.PLACEHOLDER, tabs.source),
    AGENT_PICKER: Registered(agents.TITLE, agents.PLACEHOLDER, agents.source),
    "sessions": Registered(sessions.TITLE, sessions.PLACEHOLDER, sessions.source),
    "load-session": Registered(session_load.TITLE, session_load.PLACEHOLDER, session_load.source, usage="sessions"),
}
"""The Picker sources by the name the kitten is given."""
KIND_PREFIX: Final = "picker "
"""Before a Picker source's name, the name of its Picker's float Kind."""
USAGE_DIR: Final = "picker-usage"
"""The directory in kitty's cache dir holding each Picker source's usage store, `<source name>.json` (the name of the
source it shares with, if any: Registered.usage)."""
ROW_FILE_PREFIX: Final = "kitty-picker-"
TRACE_LOG: Final = "kitty-picker.trace"
"""The trace log in $XDG_RUNTIME_DIR: one line per traced open (named outside ROW_FILE_PREFIX's files)."""
WARM_SOURCE: Final = "commands"
"""The Picker source `warm_up` builds: the Command palette, whose cold build is the one worth paying at start-up."""
MAX_ROWS: Final = 12
"""Rows shown at once."""
WIDTH_SHARE: Final = 0.6
"""The box's share of the tab area's columns, before clamping to MIN_COLUMNS..MAX_COLUMNS."""
MIN_COLUMNS: Final = 60
MAX_COLUMNS: Final = 100


@dataclass(frozen=True, slots=True)
class Tracing:
    """The trace of an open: when the kitten's handler started, the clock that stamped it (CLOCK_MONOTONIC, ns),
    and the trace log."""

    started: int
    clock: Callable[[], int]
    log: Path


@dataclass(frozen=True, slots=True)
class World:
    """What an open uses beyond kitty's Boss: the binary, where row files go, kitty's internals, the usage store and
    the clock, the launch without forking kitty, and the trace when it is on."""

    binary: Path
    runtime_dir: str | None
    """$XDG_RUNTIME_DIR; None when it is not set."""
    internals: KittyInternals
    usage_path: Path
    """The Picker source's usage store."""
    clock: Callable[[], float]
    """The time, in seconds since the epoch: what frecency is reckoned by."""
    no_fork: Callable[[], AbstractContextManager[None]]
    """Entered around the overlay's launch: kitty starts the binary without forking itself (spawn.NoFork)."""
    trace: Tracing | None = None
    """None while the trace is off: then nothing reads the trace's clock."""


def open_in_kitty(
    boss: PickerBoss, target_window_id: int, args: Sequence[str], error_title: str, started: int | None
) -> None:
    """The kitten's entry: open the Picker source `args` names over window `target_window_id`, or, for
    next_waiting_agent.NEXT_WAITING_AGENT, run Next waiting agent from it (run_next_waiting_agent); `started` is when
    the kitten's handler started (time.monotonic_ns) while the trace is on, else None.

    A usage error shows in kitty's error window under `error_title`.
    Raises KittyInternalsMissing when kitty lacks something the Pickers, the float or Next waiting agent rely on.
    """
    if len(args) == 1 and args[0] == next_waiting_agent.NEXT_WAITING_AGENT:
        run_next_waiting_agent(boss, target_window_id, partial(_world, usage_name(AGENT_PICKER), started))
        return
    if len(args) != 1 or args[0] not in SOURCES:
        usage = "|".join((*SOURCES, next_waiting_agent.NEXT_WAITING_AGENT))
        boss.show_error(error_title, f"usage: picker_kitten.py {usage} (got {list(args)})")
        return
    name = args[0]
    _open_source(boss, target_window_id, name, partial(_world, usage_name(name), started))


def run_next_waiting_agent(boss: PickerBoss, target_window_id: int, world: Callable[[], World]) -> None:
    """Run Next waiting agent from window `target_window_id` (next_waiting_agent.in_kitty); with no Waiting agent other
    than that window, open the Agent picker over it as its own chord does, in the World `world` makes then: going to
    an Agent makes none, so it loads no kitty internals and opens no Picker.

    Raises KittyInternalsMissing when kitty lacks something Next waiting agent, the Pickers or the float rely on.
    """
    open_agent_picker = partial(_open_source, boss, target_window_id, AGENT_PICKER, world)
    next_waiting_agent.in_kitty(boss, target_window_id, open_agent_picker)


def _open_source(boss: PickerBoss, target_window_id: int, name: str, world: Callable[[], World]) -> None:
    """Open the Picker source `name` over window `target_window_id`, in the World `world` makes once kitty is known to
    run the kitten inside `combine`."""
    require_combine(boss, RELIED_ON_BY)
    open_picker(boss, target_window_id, name, SOURCES[name], world())


def usage_name(name: str) -> str:
    """The name of the usage store the Picker source `name` keeps its runs in: its own, or the one it shares."""
    return SOURCES[name].usage or name


def warm_up() -> None:
    """Build the WARM_SOURCE Picker's rows and row file once, as an open does, without opening anything: the first
    open after kitty starts then finds the launcher imported and kitty's palette data code loaded.

    Raises KittyInternalsMissing when kitty lacks something the Pickers or the float rely on.
    """
    world = _world(WARM_SOURCE, None)
    encode(RowFile(commands.TITLE, commands.palette(_ranks(world)).rows(), commands.PLACEHOLDER))


def _world(usage: str, started: int | None) -> World:
    """The World of an open of a Picker source in the running kitty, keeping runs in the usage store of the source
    named `usage`, traced from `started` if given."""
    internals = load_internals()
    usage_path = usage_store(kitty_cache_dir(), usage)
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    trace = None
    if started is not None and runtime_dir:
        trace = Tracing(started, time.monotonic_ns, Path(runtime_dir) / TRACE_LOG)
    no_fork = load_no_fork().launching
    return World(BINARY, runtime_dir, internals, usage_path, time.time, no_fork, trace)


def _ranks(world: World) -> Mapping[str, int]:
    """The frecency ranks of the usage keys in the world's usage store, now."""
    return frecency.ranks(frecency.load(world.usage_path), world.clock())


def open_picker(boss: PickerBoss, target_window_id: int, name: str, registered: Registered, world: World) -> None:
    """Open the Picker of the source `registered` as `name` over window `target_window_id`; failures show in kitty's
    error window. Raises KittyInternalsMissing when kitty lacks something the source or the float relies on."""
    error_title = failure_title(registered.title)
    kind = Kind(KIND_PREFIX + name, _Reopening(boss, name, registered, world).reopen, gives_way_to_leader_chord=True)
    claimed = claim(boss, target_window_id, kind, error_title)
    if claimed is None:  # the tab floated something, which closes instead, or this Picker's key was pressed again
        return
    report = not_installed(world.binary)
    if report is not None:
        boss.show_error(error_title, report)
        return
    source = registered.make(Opening(boss, target_window_id, _ranks(world)))
    rows = source.rows()
    trace = None if world.trace is None else Trace(world.trace.started, world.trace.clock(), str(world.trace.log))
    try:
        row_file = write_row_file(
            world.runtime_dir,
            RowFile(
                registered.title,
                rows,
                registered.placeholder,
                trace=trace,
                deletes=isinstance(source, DeletingSource),
            ),
        )
    except OSError as error:
        boss.show_error(error_title, f"Cannot write the row file for kitty-picker: {error}")
        return
    after = RunAfterClose(boss, target_window_id, error_title, world.internals.later)
    session = _Session(boss, source, row_file, len(rows), after, world)
    placement = Placement(
        partial(palette_size, row_count=len(rows)), Anchor.TOP_CENTRE, session.on_user_var, error_title
    )
    # The launcher's last stamp, while traced: all its work done but asking kitty for the overlay.
    traced = () if world.trace is None else (f"--trace={world.trace.clock()}",)
    argv = [*LAUNCH_COLOURS, str(world.binary), *traced, str(row_file)]
    try:
        with world.no_fork():
            overlay = open_placed(boss, claimed, argv, placement, world.internals)
    except BaseException:
        row_file.unlink(missing_ok=True)
        raise
    overlay.actions_on_close.append(session.on_close)


@dataclass(frozen=True, slots=True)
class _Reopening:
    """What open_picker was given besides the Target window: how its Picker opens again in another float's place."""

    boss: PickerBoss
    name: str
    registered: Registered
    world: World

    def reopen(self, target_window_id: int) -> None:
        """Kind.reopen: open the Picker over window `target_window_id` once the float that gave way has closed."""
        open_picker(self.boss, target_window_id, self.name, self.registered, self.world)


def palette_size(area: BoxSize, row_count: int) -> BoxSize:
    """The box for `row_count` rows in a tab area of `area` cells; the float host shrinks it to fit the area.

    At least one row, where "No matches" shows.
    """
    columns = min(max(round(WIDTH_SHARE * area.columns), MIN_COLUMNS), MAX_COLUMNS)
    return BoxSize(columns, CHROME_LINES + max(1, min(row_count, MAX_ROWS)))


def usage_store(cache_dir: Path, source: str) -> Path:
    """The usage store of the Picker source named `source`, in kitty's cache directory `cache_dir`."""
    return cache_dir / USAGE_DIR / f"{source}.json"


def write_row_file(runtime_dir: str | None, row_file: RowFile) -> Path:
    """Write `row_file` to a new file only this user can read, in `runtime_dir`; its path. Raises OSError."""
    if not runtime_dir:
        raise FileNotFoundError("XDG_RUNTIME_DIR is not set, and the row file goes there")
    return write_new(Path(runtime_dir), ROW_FILE_PREFIX, ".json", encode(row_file))


@dataclass(frozen=True, slots=True)
class _Session:
    """One open Picker: hears its replies; `after` acts on a run or a failure as the overlay closes."""

    _boss: PickerBoss
    _source: PickerSource
    _row_file: Path
    _row_count: int
    _after: RunAfterClose
    _world: World

    def on_user_var(self, overlay: KittyWindow, key: str, value: str | None) -> None:
        """The binary's reply: delete a row while the Picker stays open; or close the overlay, then run the row or show
        the failure, of which only the first counts."""
        if key != REPLY_VAR or value is None:
            return
        try:
            reply = parse_reply(value)
        except ProtocolError as error:
            # Read as the binary's own failure, shown below outside the `except`: kitty adds a traceback prompt to an
            # error shown while one is handled (Boss.show_error).
            reply = Failed(str(error))
        match reply:
            case Failed(message=message):
                self._after.fail(overlay, message)
            case Run(row=row) | Delete(row=row) if row >= self._row_count:
                self._after.fail(overlay, f"kitty-picker picked row {row}, but there are {self._row_count} rows")
            case Delete(row=row):
                self._ask_to_delete(overlay, row)
            case Run(row=row):
                self._after.run(overlay, "the row", partial(self._run, row))

    def on_close(self, overlay: KittyWindow) -> None:
        """kitty is closing the overlay: delete the row file, and tell `after`, so a reply heard from now on is acted
        on once kitty is done."""
        try:
            self._row_file.unlink(missing_ok=True)
        except OSError as error:
            self._after.later(partial(self._after.show, f"Cannot delete the row file {self._row_file}: {error}"))
        self._after.on_close(overlay)

    def _ask_to_delete(self, overlay: KittyWindow, row: int) -> None:
        """Delete `row` on a later tick, out of kitty's parsing of the binary's output; a source that deletes nothing
        fails, closing the overlay."""
        source = self._source
        if not isinstance(source, DeletingSource):
            self._after.fail(overlay, f"kitty-picker asked to delete row {row}, but this Picker deletes no rows")
            return
        self._after.soon(partial(self._delete, source, row))

    def _delete(self, source: DeletingSource, row: int) -> None:
        """Delete the row, then forget its use; a row that cannot be deleted says why, and a use that cannot be
        forgotten says so."""
        try:
            source.delete(self._boss, row)
        except DeleteFailed as failure:
            self._after.show(str(failure))
            return
        self._update_use(row, frecency.forget, "was deleted, but its use cannot be forgotten")

    def _run(self, row: int, target: KittyWindow) -> None:
        """Run the row, then record the run; a row that cannot run says why, and a run that cannot be recorded has
        still run, and says so."""
        try:
            self._source.run(self._boss, target, row)
        except RunFailed as failure:
            self._after.show(str(failure))
            return
        self._update_use(row, partial(frecency.record, now=self._world.clock()), "ran, but its use cannot be recorded")

    def _update_use(self, row: int, update: Callable[[Path, str], None], failed: str) -> None:
        """`update` the row's use in the usage store (nothing for a row of no usage key); a store that cannot be
        updated shows `` `key` <failed> in <path> ``."""
        usage_key = self._source.usage_key(row)
        if usage_key is None:
            return
        path = self._world.usage_path
        try:
            update(path, usage_key)
        except OSError as error:
            self._after.show(f"`{usage_key}` {failed} in {path}: {error}")
