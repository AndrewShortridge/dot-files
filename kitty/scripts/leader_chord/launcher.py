"""The launcher: the Leader chord in kitty's process, where kitty itself reads the chord's keys.

The press pushes the mode (leader_chord.mode), built from the chords of the source the launcher is handed, so kitty
matches the next key itself and hands it back here, inside that key's own dispatch: no key can reach a window in
between. The mode is built once and kept with the chords it was built from; a press pushes the kept one while the
source's stamp is unchanged, and builds both again once it changed, so a Chord spec edit applies on the next press
and nothing is written to disk. The warm-up as kitty starts (Launcher.warm_up) builds and keeps the mode as a press
does, pushing nothing, so the first press pushes the kept one. A chord key kitty cannot read is left out of the mode
and named in kitty's error window once per build, by the press that first pushes it; every other chord runs. A Chord
spec edit while a chord is pending does not cancel it: the chord finishes on the build it started with. Each key goes
through the navigation reducer (the chords' `step`) at the end of the path so far. A prefix key moves the chord one
level down the trie and leaves the
mode on kitty's stack, so kitty goes on reading keys into it; Backspace below the root moves it one level up. The mode
holds every key name of every level, so it needs no change between levels: the reducer reads each key against the
current level only. A leaf at any depth first takes the mode off kitty's stack,
so an action that pushes a mode or opens a Picker finds a clean stack, then runs the leaf's action against the Target
window as a key map would (`Boss.combine`): aliases expand, and a failure shows in kitty's error window. No process
starts and no window opens. Esc, a Leader key pressed again and Backspace at the root end the chord with nothing run;
a typo (a key nothing is bound to at this level) leaves it pending. Ending a chord with nothing run is one path,
`Launcher.end_chord`, which also ends it should the reducer fail: kitty never goes on reading keys into a mode that
no longer answers.

The mode also holds a copy of kitty's root shortcuts, taken as it is built, so the user's other kitty shortcuts work
mid-chord: one the mode matched (a chord key or a key that ends a chord wins where the two share a key) ends the
chord through `end_chord`, then runs against the chord's Target window as kitty runs a root shortcut pressed there
(`Boss.combine`), so a Picker's key opens that Picker over the Target window with no list of Picker keys; with the
popup showing, it runs in its key's call once the popup's overlay has handed the Target window back, as a leaf does
then (below). kitty replaces its root shortcuts with a new mapping on every config reload and never changes them in
place, so each press reads them and pushes the kept mode only while they are the very mapping it was built from
(`is`): any reload, one that changed nothing the mode holds included, builds the mode again on the next press. A
reload while a chord is pending does not cancel it: as for a Chord spec edit, the chord finishes on the build it
started with, as kitty itself keeps its mode stack through a reload.

Pressed in a Picker (a float whose kind gives way to the Leader chord), kitty's active window, the press closes the
Picker and takes its Target window as the chord's, in the same call that pushes the mode, handing the Target window
back at once (kitty_float.host.leader_chord_target, ADR-0008): the Picker's patches undone, the Target window kitty's
active window again and drawn, the tab floating nothing, then the Picker marked for close. kitty dispatches no key
between the press and the push, so a key typed while kitty removes the Picker goes to the mode, and once the chord
ends (a leaf, Esc) to the Target window's program; the popup opens over the Target window on the turn after the
press, whether kitty has removed the Picker by then or not. The chord remembers the Picker's kind, so a leaf that
would open that Picker again only closes it and opens nothing (pressed_again). A second press of the Leader key,
kitty having removed the Picker or not, finds nothing that gives way: its chord targets the Target window with no kind
remembered, so that leaf opens the Picker. The hand back's focus change is the press's own doing,
made before the chord's hook goes on: it ends nothing. Pressed in another window of the Picker's tab, the press
targets that window and leaves the Picker open; no popup opens while it floats.

The press hooks the Target window (leader_chord.focus_loss): the window losing focus (a click on another pane, a
tab switch, another app taking focus) or closing ends the chord with nothing run, inside kitty's own callback for it,
before kitty dispatches another key, so no key typed elsewhere is read as a chord key. A focus gain ends nothing.
Ending a chord, however it ends, takes the hook off. It takes the mode off kitty's stack only while that mode is the
very object this chord pushed, with any sequence modes kitty pushed over it for a multi-key shortcut part way typed
(ModeStack.take_off): a hook left by a copy of this module loaded afresh mid-chord removes itself the next time it is
called, and takes no newer copy's mode off. A press over no window (none had focus, or it closed) pushes nothing: no
focus loss could end that chord.

Every kitty internal the press relies on is checked before the mode is pushed, the mode's own ones (load_mode_internals)
as the mode is built, which kitty's internals cannot outlast: they change only with a kitty restart. A missing or
changed one raises KittyInternalsMissing naming it, and nothing goes on kitty's mode stack. kitty's root shortcuts are
read on every press, before the kept mode is looked up, and handed to the build.

The kitten hands each of kitty's calls to LeaderChordKitten, which reads its arguments (leader_chord.kitten_arguments)
and calls the launcher, so that the kitten file, which kitty compiles afresh on every call, stays small. The warm-up
watcher loads the launcher as the kitten does (the kitten's APP and CODE) and calls LeaderChordKitten.warm_up with the
kitten's mode name, Leader key and file; the kitten holds no warm-up. It binds the
popup's count source to the running kitty (leader_chord.live_counts): a level leaves out the numbered rows beyond the
tabs the tab bar shows and the Workspaces open, read off kitty's objects as the level is built, with no remote-control
query; the key of a row left out still runs its chord. The press binds the chord's Target window into the chord's
level builder, so both counts are those of the Target window's own OS window, whichever OS window has focus as the
level is built.

While kitty runs with KITTY_PICKER_TRACE=1 (the Picker's switch, read by the kitten at every call, so it may be flipped
in a running kitty (leader_chord.trace)), each chord appends one line to
its trace log (leader_chord.trace): when the press and each key were handled, and how the chord ended, ran, cancelled
or failed. The line is written by whichever call takes the chord's mode off kitty's stack, a leaf's once its action
has run (its end still stamped as the mode came off), so a
chord writes one however it ends: a chord whose launcher copy was replaced mid-chord is written by the new copy,
failed, its earlier stamps lost with the old copy; a chord whose new copy fails to load is written by the old copy's
hook, failed, as kitty's error window takes focus; a chord whose mode something else took off is written failed at
the next press, and none is written for it should its Target window lose focus first. With the trace off no clock is
read.

One chord at a time: LAUNCHER holds it, and the kept mode, between keys while kitten_loading keeps this module's copy:
the copy the warm-up loaded and built in, as kitty started, is the one the first press reuses. A copy loaded afresh,
after a source file changed, holds neither: a key reaching it only ends the mode, and its first press builds the mode
from the new source.

A launcher source file changing while the popup shows loses the chord's state with the old copy, and the chord is
cancelled: the next key or kitty shortcut reaches the new copy, which holds no chord. It takes the mode off kitty's
stack and closes the float that gives way to the Leader chord in the tab of the window kitty handed it (its active
window, the popup's overlay), handing the Target window back as a press there would (leader_chord_target); the old
copy's hook on the overlay hears the overlay lose focus to the Target window and ends the old chord, closing its pipe
and taking its hooks off, with no error. Nothing of the old chord
survives the reload but the float host's own mark on the tab, which names the open float. A kitty shortcut then runs
against the Target window the popup floated over. A key the Chord spec uses nowhere reaches neither copy (kitty drops it
by the mode's rule, ringing once the popup shows), so the popup stays until the next key the mode holds.

The press also starts the chord's wait (leader_chord.popup_wait), of 0 s: on kitty's main-loop turn after the press,
with the chord still pending, kitty's timer calls back here and the launcher opens the Which-key popup
(leader_chord.popup) over the Target window, showing the level the chord is at, as the chords' level builder makes it,
while the chord stays pending: kitty's mode still reads every key (the turn order, and keys kitty dispatches in the
press's own turn: leader_chord.popup_wait). A chord such keys finish opens nothing and starts no process; each key the
launcher hears that leaves the chord pending (a chord key unbound at this level, a prefix, Backspace below the root)
starts the wait again. Once asked for, the wait is over; once shown, the popup stays up until the chord ends. A typo
in the mode's sense, a key the Chord spec uses nowhere, never reaches the launcher (kitty drops it by the mode's rule
for a key it does not hold, leader_chord.mode), so it does not start the wait again: the wait runs on from the key
before it. The timer checks the chord is still pending before opening one.
A typo of either kind rings the bell once the popup shows, through the one call kitty's rule makes
(Mappings.ring_bell), and is silent in the press's own turn: a chord key unbound at the level rings from the
launcher, a key the Chord spec uses nowhere by the mode's rule, which reads ringing from the popup's open until the
chord ends; the chord stays pending and the popup is sent nothing. Opening the popup takes the focus part of
the Target window's hook off first, since kitty moves focus to the popup's overlay inside the launch; the Target
window closing still ends the chord. Once the open returns, the launcher hangs the same hook on the popup's overlay,
which then has focus: the overlay losing focus (a click on another pane, a tab switch, another app taking focus, and
a click on the box itself, which kitty hands to the pane under the box) ends the chord with nothing run, as does the
overlay closing unasked (its tab closing; its binary exiting fails the popup, below), which takes the mode off kitty's
stack so no later key is read as a chord key. The launcher alone hears these: neither the float host nor the binary
acts on focus. Every ending of a chord takes the overlay's hook off first, so the launcher's own close of the overlay
ends nothing, then cancels its wait and closes the popup's pipe, which closes the popup. Every ending of the
launcher's own (a leaf, a kitty shortcut, Esc, a Leader key pressed again, Backspace at the root, a failure) then
closes the overlay handing the Target window back at once (kitty_float.host.hand_back, ADR-0008): the float released,
the Target window kitty's active window again, in that call, so the next key reaches it. The demotion's own focus
change finds the overlay's hook already off and the Target window's focus gain ends nothing. A focus loss or a close
of either window ends the chord without it: focus has gone elsewhere, or there is nothing to hand back to, and kitty
closes the overlay as its binary exits. No popup opens while the tab
floats something, nor does a later key of that chord start the wait again; the chords still run. The popup's binary
is looked up with one file status check each time a chord asks for the popup (Popups.ready). The first chord that finds
it not installed ends, failed, through `end_chord`, then kitty's error window names the binary's path and the command
that installs it: no process starts and no overlay opens. The launcher remembers the failure it showed (not installed,
or from another build, below), and a later chord that finds the same failure opens nothing and shows nothing: it stays
pending and its keys work, as with the tab floating something. A different failure shows its error; a binary found
again (installed mid-session, no reload) opens the popup and clears what was shown, so a later failure shows once more.
What was shown lives with LAUNCHER, so once per kitty process: a copy of this module loaded afresh shows it once more.
A chord whose keys all come in the press's own turn never looks for the binary, so it still runs.
A popup that fails to open ends the chord, failed, with kitty's error window saying why. The timer is checked as the
mode is built; nothing else of the popup is loaded on a press or a key.

With the popup showing, each key that changes the chord's level (a prefix, Backspace below the root) sends the popup
the new level at once, as one message on its pipe (Launcher._moved): built as the popup's first level is, its title
the keys pressed so far as they show, its numbered rows following the live counts at that moment. The popup draws it
in the place of the level before, with no wait. A key that leaves the level as it was (a chord key unbound at this
level) sends nothing, nor does a key that ends the chord, nor any key before the popup shows or of a chord with no
popup. A level that fails to build or to send ends the chord, failed, and the error shows in kitty's error window
once the mode is off kitty's stack, as the navigation reducer's does.

A popup that fails after it started ends its chord, failed, through one path (Launcher._popup_failed), then kitty's
error window says why as the Target window is handed back (OpenPopup.fail), so the error opens over the Target window,
never over the dying popup. Its first cause: the binary refusing a level (another message version, naming both
versions and the command that installs it again, or a malformed level, saying what is wrong), reported through a user
var on the popup's overlay, which kitty delivers before it closes the overlay. The path checks the chord's identity: a
failure of a popup whose chord already ended, however it ended, or of an earlier chord's popup, shows nothing, so a
report followed by the binary's exit shows one error. A refusal of another message version that shows is remembered
against the binary's file (FromAnotherBuild): later chords finding that same file open no popup, as for a binary not
installed; one heard after its chord ended shows nothing and so is not remembered. The level's version is read only as
the popup opens, so a chord whose keys all come in the press's own turn still runs while the binary's version differs.

The binary exiting while its chord is pending (it crashed, was killed, or ended early) takes the same path: kitty
removes the overlay as its program exits, and the overlay's hook hears a close kitty attributes to the program exiting
(leader_chord.focus_loss.program_exited), so kitty's error window names the binary's path and the command that
installs it again, on a later tick once kitty has removed the overlay. Every other close of the overlay while hooked
(its tab or OS window closing, kitty quitting, the float host closing it) ends the chord with nothing run and no error,
as the Target window closing does; every ending of the launcher's own unhooks the overlay before the binary exits, so
its exit is heard by no hook. A level change the pipe cannot take (the binary stopped reading: the pipe is full) or
cannot send at all (the binary has gone) takes the same path, without waiting: the chord ends, failed, the overlay
hands the Target window back and asks kitty to close it (a stopped binary is not reading the pipe's end-of-file, but
kitty's close hangs it up), and the error window names the full pipe or the binary's exit. The exit status is not in
the error: kitty reaps its children itself, and its report of a pid's death may come after the overlay's close (or
never, for a pid reaped before it was asked for), so waiting for it would leave a callback behind.

While the popup shows, its overlay is kitty's active window and the tab floats it, so a leaf pressed then ends the
chord as any leaf does (the mode off kitty's stack, the pipe closed), then hands its action to the float package's
run-after-close path on the popup's overlay (leader_chord.popup.OpenPopup), which hands the Target window back
(kitty_float.host.hand_back) and runs the action in the key's own call, the float released and the Target window
kitty's active window, as kitty runs a key map there: aliases expand, a failure shows in kitty's error window, an
action that works on the tab's active window acts relative to the Target window, a Picker it opens finds a clean stack
and a tab floating nothing, and the Picker that gave way at the press still opens nothing (pressed_again). A kitty
shortcut the mode matched while the popup shows takes the same path: it ends the chord, its trace line written
cancelled at its key, then runs in the same call against the Target window, as kitty runs a root shortcut pressed
there, so a new split opens beside the Target window and a Picker's key opens that Picker over it; like any kitty
shortcut mid-chord it runs as if the chord had not started, so the Picker that gave way at the press opens again. The
Target window cannot be gone by then: its close hook ends the chord in the call of kitty's that removes it. kitty
removes the dying overlay a few milliseconds later, no longer the top of its group, with no focus change, so a key
typed in the meantime goes to the window the action left active, as at kitty's root, and the Leader key pressed then
starts a chord over that window.
"""

from __future__ import annotations

import binascii
import os
import shlex
import sys
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Final

from kitty_float.host import KittyWindow, failure_report, leader_chord_target, require_attributes
from kitty_float.last_built import LastBuilt
from kitty_float.runner import ActionBoss, combine_against, require_combine

from leader_chord.chord_code import ChordSpecFile
from leader_chord.chords import (
    ChordNode,
    Chords,
    ChordSource,
    Descend,
    End,
    GoUp,
    RunLeaf,
    Step,
    Unbound,
    chord_key_names,
)
from leader_chord.focus_loss import FocusLossHook, require_hookable
from leader_chord.kitten_arguments import USAGE, chord_spec, key_action, shortcut_action, shortcut_definition
from leader_chord.level import Level, LevelBuilder
from leader_chord.live_counts import kitty_counts
from leader_chord.mode import (
    RELIED_ON_BY,
    KittyMode,
    ModeInternals,
    ModeStack,
    RootShortcuts,
    build_mode,
    load_mode_internals,
    mode_stack,
    root_shortcuts,
    set_unknown_key_rule,
)
from leader_chord.popup import (
    BinaryFailure,
    FromAnotherBuild,
    NotInstalled,
    Opening,
    OpenPopup,
    Popups,
    exited_message,
    load_popups,
    pipe_full_message,
)
from leader_chord.popup_wait import PopupWait
from leader_chord.trace import ChordTrace, Ending, Heard, Tracing, tracing, write_unpressed

_BOSS_INTERNALS: Final = ("window_id_map", "show_error")
_LEFT_OUT: Final = "Left out of the Leader chord, every other chord runs:"
"""Heads the error window naming the chord keys the mode cannot hold."""
_BuildKey = tuple[Hashable, RootShortcuts]
"""What the kept mode was built from: the source's stamp and kitty's root shortcuts."""


@dataclass(frozen=True, slots=True)
class _Chord:
    """A pending chord."""

    target_window_id: int
    path: tuple[ChordNode, ...]
    """The trie's nodes from the root to the current level."""
    keys: tuple[str, ...]
    """The trie's key names pressed from the root to the current level, one fewer than `path`: the level's title."""
    step: Step
    replaced: str | None
    """The kind of the Picker that gave way to this chord at the press; None when none did."""
    mode: KittyMode
    """The mode the press pushed: this copy's kept one."""
    stack: ModeStack
    """kitty's mode stack as the press found it (Boss.mappings, which kitty keeps for its whole life)."""
    hook: FocusLossHook
    """The hook on the Target window, which ends this chord as the window loses focus or closes."""
    trace: ChordTrace | None
    """The chord's stamps; None while the trace is off."""
    level: LevelBuilder
    """The chords' level builder with this chord's Target window bound, which the popup shows a level of."""
    popups: Popups
    wait: PopupWait
    """The wait before the popup shows, cancelled as the chord ends."""
    popup: OpenPopup | None = None
    """The open popup, its pipe closed as the chord ends; None while no popup is open."""
    popup_hook: FocusLossHook | None = None
    """The hook on the popup's overlay, the window the chord has focus in once the popup shows: it ends this chord as
    the overlay loses focus or closes unasked. None while no popup is open."""

    def level_now(self) -> Level:
        """The level the chord is at, built now: its numbered rows follow the live counts at this moment."""
        return self.level(self.keys, self.path[-1])


@dataclass(frozen=True, slots=True)
class _Built:
    """The chords of one load, the mode built from them, and how a chord of them shows the popup."""

    chords: Chords
    mode: KittyMode
    popups: Popups


def _same_build(kept: _BuildKey, new: _BuildKey) -> bool:
    """Whether the mode built from `kept` is the one for `new`: the very root shortcuts it was built from
    (root_shortcuts says why identity is enough; LastBuilt holds them, so `is` is safe) and an equal source stamp."""
    return kept[1] is new[1] and kept[0] == new[0]


class Launcher:
    """Holds the pending chord, if any, the mode last built, and the failure of the popup's binary kitty's error window
    last showed, between kitty's calls."""

    __slots__ = ("_built", "_chord", "_left_out", "_shown")

    def __init__(self) -> None:
        self._chord: _Chord | None = None
        # A failed build keeps nothing, so the next press builds again.
        self._built: LastBuilt[_BuildKey, _Built] = LastBuilt(_same_build)
        # Not on the kept Popups: a build (a Chord spec edit, a config reload) would forget it.
        self._shown: BinaryFailure | None = None
        # The chord keys the warm-up's build left out, held for the first press that pushes that build.
        self._left_out: tuple[_Built, str] | None = None

    def press(
        self,
        boss: ActionBoss,
        window_id: int,
        source: ChordSource,
        internals: Callable[[], ModeInternals],
        popups: Callable[[], Popups],
        error_title: str,
        *,
        tracing: Tracing | None = None,
    ) -> None:
        """Start a chord of `source`'s chords pressed in window `window_id`, the window kitty handed: the Target
        window, or a Picker floating over it, which closes and hands the chord its Target window. Push the mode,
        holding every key name of the trie, the keys that end the chord and a copy of kitty's root shortcuts, built
        from the mode internals `internals()` loads when the source's stamp or kitty's root shortcuts (a config
        reload) changed since the last build, and start the chord's wait for the popup `popups()` loads with it. The
        press that first pushes a build, its own or the warm-up's, names the chord keys the mode cannot hold in kitty's
        error window under `error_title`, which also titles a popup's failures.

        A chord still held ends first (_end_held): cancelled while its mode is still on kitty's stack, failed when
        something else took it off. A press over no window pushes nothing.

        Raises KittyInternalsMissing naming a kitty internal missing or changed, and what the source raises as it
        stamps or loads; either way before anything is pushed or closed.

        With `tracing`, the press's trace (the trace on), a press that raises or pushes nothing writes its chord's
        line at once, failed.
        """
        trace = None if tracing is None else ChordTrace(tracing)
        pushed = False
        try:
            pushed = self._start(boss, window_id, source, (internals, popups), error_title, trace)
        finally:
            if not pushed and trace is not None:
                trace.write(Ending.FAILED)

    def _start(
        self,
        boss: ActionBoss,
        window_id: int,
        source: ChordSource,
        loads: tuple[Callable[[], ModeInternals], Callable[[], Popups]],
        error_title: str,
        trace: ChordTrace | None,
    ) -> bool:
        """Launcher.press, the mode internals and the popups loaded by `loads` at a build, the chord's stamps
        `trace`; whether it pushed the mode."""
        self._end_held(boss)
        stack = mode_stack(boss)
        require_combine(boss, RELIED_ON_BY)
        require_attributes(boss, "Boss", _BOSS_INTERNALS, RELIED_ON_BY)
        handed = boss.window_id_map.get(window_id)
        if handed is not None:
            require_hookable(handed, RELIED_ON_BY)
        show = partial(boss.show_error, error_title)
        built = self._kept(boss, source, loads, show)
        held, self._left_out = self._left_out, None
        if held is not None and held[0] is built:  # LastBuilt keeps the build itself, so `is` finds the warm-up's
            show(held[1])
        # A Picker handing the Target window back and the mode pushed in this one call leave kitty no key to dispatch
        # in between; the hand back's focus change comes before the hook below goes on.
        target = leader_chord_target(boss, window_id, RELIED_ON_BY)
        window = boss.window_id_map.get(target.window_id)
        if window is None:
            return False
        hook = FocusLossHook(window, partial(self._lost, boss), RELIED_ON_BY)
        stack.push(built.mode)
        hook.hook()
        chords = built.chords
        wait = PopupWait(built.popups.timer, partial(self._wait_over, boss, error_title))
        self._chord = _Chord(
            target.window_id,
            (chords.trie,),
            (),
            chords.step,
            target.replaced,
            built.mode,
            stack,
            hook,
            trace,
            partial(chords.level, target.window_id),
            built.popups,
            wait,
        )
        wait.start()
        return True

    def warm_up(
        self,
        boss: ActionBoss,
        source: ChordSource,
        internals: Callable[[], ModeInternals],
        popups: Callable[[], Popups],
    ) -> None:
        """Build the mode from `source`'s chords and keep it, as a press would, so the next press with the source's
        stamp and kitty's root shortcuts unchanged pushes it with nothing to build: the warm-up as kitty starts. It
        pushes nothing, hooks nothing, starts no wait and leaves a pending chord as it is; a mode already kept for
        them is kept as it is. It shows nothing: the chord keys its build leaves out are held for the first press
        that pushes this build, which names them as a press's own build would, so a kitty (or a Drawer) where the
        Leader key is never pressed shows nothing.

        Raises what a press's build raises (KittyInternalsMissing, what the source raises as it stamps or loads),
        keeping nothing, so the next press builds.
        """
        left_out: list[str] = []
        built = self._kept(boss, source, (internals, popups), left_out.append)
        if left_out:
            self._left_out = (built, left_out[0])

    def _kept(
        self,
        boss: ActionBoss,
        source: ChordSource,
        loads: tuple[Callable[[], ModeInternals], Callable[[], Popups]],
        report: Callable[[str], None],
    ) -> _Built:
        """The build kept for `source`'s stamp and kitty's root shortcuts now, built first (_build) when either
        changed since the last build, its chord keys left out going to `report`."""
        shortcuts = root_shortcuts(boss)
        return self._built.get((source.stamp(), shortcuts), lambda _key: _build(source, loads, shortcuts, report))

    def key(
        self,
        boss: ActionBoss,
        window_id: int,
        mode_name: str,
        key: str,
        error_title: str,
        *,
        tracing: Tracing | None = None,
    ) -> None:
        """Hear the key named `key`, which the mode named `mode_name` matched in kitty's window `window_id` (its active
        window). A typo leaves the chord pending at its level; a prefix moves the chord one level down, leaving the
        mode on kitty's stack, and Backspace below the root moves it one level up; a leaf at any depth ends the chord,
        then runs against the Target window, its failures shown in kitty's error window under `error_title`; a key
        that ends the chord ends it with nothing run. A key that leaves the chord pending starts its wait again
        (PopupWait.key). With the popup showing, a key that changes the level sends the popup the new level (_moved).
        With no chord pending (a fresh copy of this module) the key takes the mode off kitty's stack and closes the
        popup an older copy left (_end_lost_chord).

        Raises KittyInternalsMissing when kitty's mode stack, or kitty's objects closing a popup an older copy left,
        lack a part the launcher relies on, and what the navigation reducer raises, or what building the popup's new
        level raises (_moved), once the chord has ended.

        `tracing` is this call's trace (_hear).

        A chord key unbound at this level rings the bell once the popup shows, as kitty's rule for a key the mode does
        not hold then does (ModeStack.ring_bell), and is silent before; the popup is sent nothing for it.
        """
        chord = self._chord
        _hear(chord, tracing, "key", key)
        if chord is None:
            _ = _end_lost_chord(boss, mode_name, window_id)
            return
        try:
            move = chord.step(chord.path, key)
        except Exception:  # re-raised: kitty's error window shows it once the mode is off kitty's stack
            self.end_chord(boss, Ending.FAILED)
            raise
        match move:
            case Unbound():  # a typo: the chord stays pending at this level, ringing the bell once the popup shows
                if chord.popup is not None:
                    chord.stack.ring_bell()
            case Descend(node=node):  # the mode stays on kitty's stack
                self._moved(boss, replace(chord, path=(*chord.path, node), keys=(*chord.keys, key)))
            case GoUp():  # the reducer answers it only below the root, so the path keeps the root
                self._moved(boss, replace(chord, path=chord.path[:-1], keys=chord.keys[:-1]))
            case RunLeaf(action=action):
                self._run_leaf(boss, chord, action, error_title)
                return
            case End():
                self.end_chord(boss)
                return
        # The chord stays pending: its wait starts again from this key, until the popup has been asked for. A leaf or
        # an ending key skips it, its ending cancelling the wait with one remove_timer.
        chord.wait.key()

    def _moved(self, boss: ActionBoss, chord: _Chord) -> None:
        """Hold `chord`, the pending chord moved to another level, and send its popup, if showing, the new level as
        one message. A pipe that cannot take it now (full: the binary stopped reading) or at all (the binary has gone)
        fails the popup (_popup_failed), with no wait and no traceback.

        Raises what building the new level (the chord's level builder and its count source) or LevelPipe.send raises
        otherwise, once the chord has ended, failed.
        """
        self._chord = chord
        if chord.popup is None:
            return
        try:
            chord.popup.pipe.send(chord.level_now())
        except BlockingIOError:
            failure = pipe_full_message(chord.popups.binary)
        except BrokenPipeError:
            failure = exited_message(chord.popups.binary)
        except Exception:  # re-raised: kitty's error window shows it once the mode is off kitty's stack
            self.end_chord(boss, Ending.FAILED)
            raise
        else:
            return
        # Outside the `except`: the error shows at once, and kitty adds a traceback prompt while one is handled.
        self._popup_failed(boss, chord.wait, failure)

    def end_chord(self, boss: object, ending: Ending = Ending.CANCELLED) -> None:
        """End the pending chord, if any, with nothing run (_end), then, with the popup showing, close its overlay
        handing the Target window back at once (OpenPopup.close), so the next key reaches the Target window.

        Raises KittyInternalsMissing when kitty's mode stack lacks a part the launcher relies on, the hooks already off
        and the Target window handed back.
        """
        chord = self._chord
        try:
            self._end(boss, ending)
        finally:
            if chord is not None and chord.popup is not None:
                chord.popup.close()

    def _end(self, boss: object, ending: Ending) -> None:
        """End the pending chord, if any, with nothing run: forget it, take its hooks off the popup's overlay and the
        Target window and its mode off kitty's stack (ModeStack.take_off). Its trace line says `ending`, written when
        this took the mode off. The popup's overlay, if any, is left to kitty, which closes it as its binary exits.

        Raises KittyInternalsMissing when kitty's mode stack lacks a part the launcher relies on, the hooks already off.
        """
        chord, self._chord = self._chord, None
        if chord is not None and _take_off(boss, chord):
            _write(chord, ending)

    def _fail(self, boss: ActionBoss, show: Callable[[str], None], message: str) -> None:
        """End the pending chord, failed, then `show` `message` in kitty's error window, even when ending it raised,
        and then re-raise: the error window takes focus from a Target window with nothing hooked on it. It shows outside
        any exception, so kitty adds no traceback prompt to it (Boss.show_error)."""
        raised: BaseException | None
        try:
            self.end_chord(boss, Ending.FAILED)
        except BaseException as error:
            raised = error
        else:
            raised = None
        show(message)
        if raised is not None:
            raise raised

    def _popup_failed(
        self, boss: ActionBoss, wait: PopupWait, message: str, other_build: FromAnotherBuild | None = None
    ) -> None:
        """The popup of the chord whose wait is `wait` failed after it started (its binary refused a level or exited, or
        its pipe failed): end that chord, failed, and show `message` in kitty's error window over the Target window
        handed back (OpenPopup.fail), remembering `other_build`, when given, as the failure shown (Popups.ready).
        Nothing when that chord already ended, however it ended, or another chord is pending: the first failure of a
        popup is its chord's only error."""
        chord = self._chord
        if chord is None or chord.wait is not wait or chord.popup is None:
            return
        if other_build is not None:
            self._shown = other_build
        self._fail(boss, chord.popup.fail, message)

    def _end_held(self, boss: object) -> None:
        """End a chord still held as a press comes. Its mode still on kitty's stack (the press came by remote control or
        another map), this ends it with nothing run, cancelled. Its mode taken off kitty's stack by something else
        (kitty clearing its modes, the kitten freeing the keyboard), nothing wrote its line, which says failed; a mode
        of another's over it keeps it on kitty's stack, and the key that takes it off writes the line."""
        chord, self._chord = self._chord, None
        if chord is None:
            return
        if _take_off(boss, chord):
            _write(chord, Ending.CANCELLED)
        elif chord.trace is not None and all(mode is not chord.mode for mode in mode_stack(boss).modes()):
            chord.trace.write(Ending.FAILED)

    def _run_leaf(self, boss: ActionBoss, chord: _Chord, action: str, error_title: str) -> None:
        """End `chord`, then run its leaf `action` against its Target window (_LeafRun, _run_against_target). Its trace
        line, written once the action returned or raised, has the end stamped before it ran."""
        self._chord = None
        took_off = _take_off(boss, chord)
        leaf = _LeafRun(boss, chord, action, error_title, took_off, None if chord.trace is None else chord.trace.now())
        _run_against_target(boss, chord, action, leaf.run)

    def _lost(self, boss: object, hook: FocusLossHook) -> None:
        """The window `hook` is on, the Target window or the popup's overlay, lost focus or closed: end the chord, when
        `hook` is one of its hooks, cancelled, or failed when this copy of the module was replaced mid-chord
        (_replaced: kitty's error window taking focus as the new copy fails to load). Nothing is handed back (_end):
        focus went elsewhere, which a hand back would take back, or the window closed. A hook whose chord already ended
        (in the same callback of kitty's, or unseen by a copy of this module loaded afresh) only takes itself off."""
        chord = self._chord
        if chord is not None and (chord.hook is hook or chord.popup_hook is hook):
            self._end(boss, Ending.FAILED if _replaced() else Ending.CANCELLED)
        else:
            hook.unhook()

    def _popup_exited(self, boss: ActionBoss, hook: FocusLossHook) -> None:
        """kitty removed the popup's overlay that `hook` is on because its binary exited: when `hook` is the pending
        chord's and this copy of the module is still kitten_loading's, the popup failed (_popup_failed), the error
        naming the binary; otherwise as any close (_lost)."""
        chord = self._chord
        if chord is None or chord.popup_hook is not hook or _replaced():
            self._lost(boss, hook)
            return
        self._popup_failed(boss, chord.wait, exited_message(chord.popups.binary))

    def _wait_over(self, boss: ActionBoss, error_title: str, wait: PopupWait) -> None:
        """The chord's wait `wait` ended, on kitty's timer: open the popup over the Target window, showing the level the
        chord is at, when `wait` is the pending chord's and this copy of the module is still kitten_loading's.
        Kitty only prints what a timer callback raises, so a failure here ends the chord, failed, and shows in kitty's
        error window under `error_title` (_fail): a missing kitty internal as its message, anything else as its
        traceback. A binary not installed is no failure raised: _open_popup fails the chord with no traceback, or
        leaves it pending once that error has shown."""
        chord = self._chord
        if chord is None or chord.wait is not wait or _replaced():
            return
        if chord.trace is not None:
            chord.trace.wait_ended()
        try:
            self._open_popup(boss, chord, error_title)
        except Exception as error:  # shown below: kitty would only print it
            self._fail(boss, partial(boss.show_error, error_title), failure_report(error))

    def _open_popup(self, boss: ActionBoss, chord: _Chord, error_title: str) -> None:
        """Open the popup over `chord`'s Target window, showing the level it is at; nothing while the tab floats
        something or the popup's binary fails as kitty's error window already showed; with the binary not installed
        otherwise, remember that, end the chord, failed, and show kitty's error window under `error_title` naming the
        binary's path and the command that installs it (Popups.ready). A binary found clears what was shown."""
        match chord.popups.ready(boss, chord.target_window_id, error_title, chord.trace, self._shown):
            case None:  # the tab floats something, or the failure already showed: no popup, and the chord stays pending
                return
            case NotInstalled(report=report) as missing:  # shown outside any `except`: no traceback prompt
                self._shown = missing
                self._fail(boss, partial(boss.show_error, error_title), report)
            case Opening() as opening:
                self._shown = None
                level = chord.level_now()
                # kitty moves focus to the overlay inside the launch: the launcher's own focus loss, which ends nothing.
                chord.hook.unhook_focus()
                popup = opening.open(level, partial(self._popup_failed, boss, chord.wait))
                # The overlay already has focus: hung now, the hook hears only a focus loss the launcher did not cause.
                popup_hook = FocusLossHook(
                    popup.window, partial(self._lost, boss), RELIED_ON_BY, exited=partial(self._popup_exited, boss)
                )
                popup_hook.hook()
                self._chord = replace(chord, popup=popup, popup_hook=popup_hook)
                set_unknown_key_rule(chord.mode, popup_shows=True)

    def shortcut(
        self, boss: ActionBoss, window_id: int, mode_name: str, definition: str, *, tracing: Tracing | None = None
    ) -> None:
        """Hear a kitty root shortcut the mode named `mode_name` matched in kitty's window `window_id` (its active
        window), its action `definition` as kitty.conf's map writes it: end the chord, then run it against the chord's
        Target window as kitty runs a root shortcut pressed there, `Boss.combine`: aliases expand, and kitty shows its
        own failures. The Target window is kitty's active window, except while the popup shows, when the popup's
        overlay is: then it runs once the overlay has handed the Target window back, in this call, as a leaf does
        (_run_against_target).
        With no chord pending (a fresh copy of this module), the mode is taken off kitty's stack all the same and it
        runs against the Target window of the popup an older copy left, which closes (_end_lost_chord), or else with
        no window, so against the active window.

        Raises KittyInternalsMissing when kitty's mode stack lacks a part the launcher relies on, before anything runs.

        `tracing` is this call's trace (_hear).
        """
        chord = self._chord
        _hear(chord, tracing, "shortcut", definition)
        run = partial(_run_shortcut, boss, definition)
        if chord is None:
            run(_end_lost_chord(boss, mode_name, window_id))
            return
        self.end_chord(boss)
        _run_against_target(boss, chord, definition, run)


LAUNCHER: Final = Launcher()
"""The launcher of this module's copy."""


def press_in_kitty(
    boss: ActionBoss, window_id: int, source: ChordSource, error_title: str, call_tracing: Tracing | None
) -> None:
    """The kitten's press: Launcher.press with the running kitty's mode internals and popups."""
    LAUNCHER.press(boss, window_id, source, load_mode_internals, load_popups, error_title, tracing=call_tracing)


def warm_up_in_kitty(boss: ActionBoss, source: ChordSource) -> None:
    """The kitten's warm-up: Launcher.warm_up with the running kitty's mode internals and popups."""
    LAUNCHER.warm_up(boss, source, load_mode_internals, load_popups)


def key_in_kitty(
    boss: ActionBoss, window_id: int, mode_name: str, key: str, error_title: str, call_tracing: Tracing | None
) -> None:
    """The kitten's key: Launcher.key."""
    LAUNCHER.key(boss, window_id, mode_name, key, error_title, tracing=call_tracing)


def shortcut_in_kitty(
    boss: ActionBoss, window_id: int, mode_name: str, definition: str, call_tracing: Tracing | None
) -> None:
    """The kitten's shortcut: Launcher.shortcut."""
    LAUNCHER.shortcut(boss, window_id, mode_name, definition, tracing=call_tracing)


@dataclass(frozen=True, slots=True)
class LeaderChordKitten:
    """The Leader chord kitten's calls, read from its arguments (kitten_arguments) and handed to the launcher."""

    mode_name: str
    leader_key: str
    error_title: str
    """Titles kitty's error window for every failure."""

    def call(self, boss: ActionBoss, window_id: int, args: Sequence[str], started: int | None) -> bool:
        """Do what kitty's call of the kitten with arguments `args` in window `window_id` asks: the press, a key or a
        kitty root shortcut the mode handed back; other arguments show the usage. A failure shows in kitty's error
        window: a missing kitty internal as its message, anything else as its traceback. `started` is when the
        kitten's handler started (time.monotonic_ns), for the chord's trace; None while the trace is off.

        Answers False when a key or a shortcut failed, its mode left on kitty's stack for the kitten to take off; True
        otherwise (a failed press pushed nothing).
        """
        try:
            return self._call(boss, window_id, args, tracing(started))
        except Exception as error:  # shown, since a key map has no output
            boss.show_error(self.error_title, failure_report(error))
        return not args[1:]

    def warm_up(self, boss: ActionBoss, kitten: str) -> None:
        """Build and keep the mode a press of the kitten at path `kitten` pushes, pushing nothing (Launcher.warm_up):
        the warm-up as kitty starts. A failure shows in kitty's error window, as `call`'s do, and keeps nothing, so
        the first press builds.

        `kitten` is the kitten module's __file__ as the warm-up watcher imported it, from the directory kitty.conf
        names the watcher in. The mode's definitions run the kitten by its path, so it is named as kitty.conf's map
        writes it: absolute, with no `..` (an import path such as test_cutover's `…/which_key/../..` puts one in
        __file__), symlinks kept. A press then finds this build only while kitty.conf names the watcher and the map
        from the same directory."""
        try:
            warm_up_in_kitty(boss, self._source(boss, os.path.abspath(kitten)))
        except Exception as error:  # shown, since a watcher has no output
            boss.show_error(self.error_title, failure_report(error))

    def _source(self, boss: ActionBoss, kitten: str) -> ChordSpecFile:
        """The Chord spec file a press of the kitten at path `kitten` builds its mode from."""
        return ChordSpecFile(
            chord_spec(kitten),
            self.mode_name,
            partial(key_action, kitten),
            partial(shortcut_action, kitten),
            self.leader_key,
            partial(kitty_counts, boss),
        )

    def _call(self, boss: ActionBoss, window_id: int, args: Sequence[str], call_tracing: Tracing | None) -> bool:
        kitten = args[0]
        match args[1:]:
            case []:
                press_in_kitty(boss, window_id, self._source(boss, kitten), self.error_title, call_tracing)
            case ["key", key]:
                key_in_kitty(boss, window_id, self.mode_name, key, self.error_title, call_tracing)
            case ["shortcut", encoded]:
                try:
                    definition = shortcut_definition(encoded)
                except (binascii.Error, UnicodeDecodeError):
                    boss.show_error(self.error_title, f"{USAGE}\nnot base64url-encoded: {encoded}")
                    return False
                shortcut_in_kitty(boss, window_id, self.mode_name, definition, call_tracing)
            case _:
                boss.show_error(self.error_title, f"{USAGE}\ngot: {shlex.join(args[1:])}")
        return True


def _build(
    source: ChordSource,
    loads: tuple[Callable[[], ModeInternals], Callable[[], Popups]],
    shortcuts: RootShortcuts,
    report: Callable[[str], None],
) -> _Built:
    """The chords `source` loads now and their mode, built from the mode internals `loads` loads first with a copy of
    kitty's root shortcuts `shortcuts`, with the popups it loads second; the chord keys the mode cannot hold go to
    `report`, in one message."""
    internals, popups = loads
    mode_internals = internals()
    loaded_popups = popups()
    chords = source.load()
    built = build_mode(chords, chord_key_names(chords.trie), mode_internals, shortcuts)
    if built.unreadable:
        report("\n".join((_LEFT_OUT, *built.unreadable)))
    return _Built(chords, built.mode, loaded_popups)


@dataclass(frozen=True, slots=True)
class _LeafRun:
    """A leaf's action about to run for an ended chord, and the chord's trace line it writes as it runs."""

    boss: ActionBoss
    chord: _Chord
    action: str
    error_title: str
    """Titles kitty's error window for an action kitty ran nothing for."""
    took_off: bool
    """Whether the leaf's call took the chord's mode off kitty's stack, and so writes the chord's trace line."""
    ended: int | None
    """When the mode came off kitty's stack, for the trace line; None while the trace is off."""

    def run(self, target: KittyWindow) -> None:
        """Run the action against the Target window `target`; one that opens a Picker of the kind that gave way to the
        chord there opens nothing (combine_against's `replaced`). The trace line says ran, or failed when kitty ran
        nothing for it or it raised, which propagates."""
        ran = False
        try:
            show = partial(self.boss.show_error, self.error_title)
            ran = combine_against(self.boss, self.action, target, show, replaced=self.chord.replaced)
        finally:
            if self.took_off:
                _write(self.chord, Ending.RAN if ran else Ending.FAILED, self.ended)


def _run_against_target(boss: ActionBoss, chord: _Chord, action: str, run: Callable[[KittyWindow], object]) -> None:
    """`run` the ended `chord`'s leaf or kitty shortcut `action` against its Target window, in this call, the Target
    window still in kitty's window map, since its close hook ends the chord in the call of kitty's that removes it:
    with the popup showing, once its overlay has handed the Target window back (OpenPopup.run_after_close). The
    chord's ending took the hook off the overlay before the overlay closes, so neither the demotion's focus change nor
    the close ends anything."""
    if chord.popup is not None:
        chord.popup.run_after_close(action, run)
        return
    _ = run(boss.window_id_map[chord.target_window_id])


def _run_shortcut(boss: ActionBoss, definition: str, target: KittyWindow | None) -> None:
    """Run the kitty shortcut `definition` against `target` (None: kitty's active window) as kitty runs a root
    shortcut. Its answer is dropped: a shortcut kitty runs nothing for (one that passes its key through) has no key
    left to pass on, the mode's own action having taken it, and kitty shows nothing for it at the root either."""
    _ = boss.combine(definition, window_for_dispatch=target)


def _end_lost_chord(boss: ActionBoss, mode_name: str, window_id: int) -> KittyWindow | None:
    """A key or kitty shortcut of a chord this copy of the module does not hold (an older copy's, its state lost as a
    source file changed) reached kitty's window `window_id` through the mode named `mode_name`: take that mode off
    kitty's stack, then close the float that gives way to the Leader chord in that window's tab, the older copy's
    Which-key popup while it shows, handing its Target window back as a press there would (leader_chord_target). The
    older copy's hook on the overlay hears it lose focus and ends its chord. The window that float floated over, the
    chord's Target window, when one closed; None otherwise, nothing closed. Raises KittyInternalsMissing when kitty's
    mode stack lacks a part the launcher relies on, and, before closing anything, when kitty's objects lack what the
    close reads."""
    mode_stack(boss).pop_if_is(mode_name)
    target = leader_chord_target(boss, window_id, RELIED_ON_BY)
    if target.replaced is None:
        return None
    return boss.window_id_map.get(target.window_id)


def _take_off(boss: object, chord: _Chord) -> bool:
    """Set the kept mode's rule for a key it does not hold silent again, take the hook off `chord`'s popup's overlay,
    before anything closes the overlay, cancel its wait, close its popup's pipe (the popup closes), take its hook off
    the Target window and its mode off kitty's stack (ModeStack.take_off); whether this took the mode off. Raises
    KittyInternalsMissing when kitty's mode stack lacks a part the launcher relies on, the chord's trace line written,
    failed.

    Every ending of a chord passes here, a chord still held at the next press included (Launcher._end_held), so the
    rule's reset has this one home: a press pushes a mode that is either built silent or kept silent by this."""
    set_unknown_key_rule(chord.mode, popup_shows=False)
    if chord.popup_hook is not None:
        chord.popup_hook.unhook()
    chord.wait.cancel()
    if chord.popup is not None:
        chord.popup.pipe.close()
    chord.hook.unhook()
    try:
        return mode_stack(boss).take_off(chord.mode)
    except BaseException:
        _write(chord, Ending.FAILED)
        raise


def _replaced() -> bool:
    """Whether kitten_loading no longer holds this copy of the module: its source changed, and the new copy took its
    place or failed to load."""
    module = sys.modules.get(__name__)
    return module is None or vars(module) is not globals()


def _write(chord: _Chord, ending: Ending, ended: int | None = None) -> None:
    """Write `chord`'s trace line, if traced (ChordTrace.write)."""
    if chord.trace is not None:
        chord.trace.write(ending, ended)


def _hear(chord: _Chord | None, call_tracing: Tracing | None, heard: Heard, name: str) -> None:
    """Stamp the key or kitty shortcut `name` the launcher hears in a kitten call traced `call_tracing` (None while the
    trace is off): on `chord`'s trace, or, with no chord pending (a copy of this module loaded afresh mid-chord, its
    mode left by an older copy), as that chord's line, failed."""
    if call_tracing is None:
        return
    if chord is None:
        write_unpressed(call_tracing, heard, name)
    elif chord.trace is not None:
        chord.trace.hear(heard, name, call_tracing.started)
