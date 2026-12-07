# Workspace snapshots are read from kitty's objects in its process, and Resumable programs are matched against a table generated from ksession-rs

Workspace snapshots are written from kitty's own process, because only kitty's tab-bar signal says when a Workspace changed. That signal fires on kitty's main thread, possibly on every title change. So a change only marks its Workspace, and a main-loop timer (about 200 ms, as in Zed) does one pass per burst. The pass reads kitty's tab and window objects directly. That read goes through private attributes, isolated in one module that fails loudly when a kitty upgrade moves them, as `dock_focus.py` does. The Workspace rows for the Sidebar, the snapshot index (Workspace order, the active Workspace, Workspace recency) and the content of each changed Workspace all come from that one pass. A window's foreground process is found from its terminal (`tcgetpgrp`), then its cwd and command line from `/proc/<pid>/`, and only for the windows of Workspaces that changed. A snapshot file is written only when its text differs from the last one written. When the private module reports that kitty changed, the pass falls back to one in-process `ls`: slower, but correct. `g s` saves recipes through the same path.

Most of what a snapshot needs arrives as watcher events, so the pass rarely asks the system for it (kitty 0.51.1 watcher API, `launch.rst`). `on_cwd_change` reports a window's cwd from shell integration (OSC 7), and `on_cmd_startstop` reports the command line a shell starts and when it stops. The watcher keeps both per window and marks that window's Workspace changed. A pass then reads `tcgetpgrp` and `/proc/<pid>/` only for a window with no such reports, such as one launched straight into a program. `on_tab_bar_dirty` passes the OS window's `tab_manager` in its event data, which the pass reads its tabs from. `on_quit` with `confirmed` runs one last pass at once, so a deliberate quit loses nothing to the timer.

Resumable programs are not defined in Python. ksession-rs prints its rules (agent names, resume flags, skip flags, script runtimes) as JSON at build time, and kitty loads that file once at start. A differential test runs the same command lines through ksession-rs and the Python matcher, and fails when they disagree.

## Measurements

Private kitty, Workspaces of 5 tabs, timed inside kitty's process (2026-12-06, kitty 0.51.1):

| On kitty's main thread | 21 windows | 41 windows |
|---|---|---|
| in-process `ls` | 14.7 ms | 19.5 ms |
| `save_as_session --match` for one 5-window Workspace | 207 ms | |
| the same with `--use-foreground-process` | 300 ms | 511 ms (10-window Workspace) |

`save_as_session` serializes every tab of the kitty before `--match` filters them (`kitty/tabs.py:1998`). For each window, the cwd lookup (`window.py:2598` → `child.py:919 get_pid_for_cwd` → `process_group_map`) reads the whole of `/proc`: 10,953 file opens for 21 windows. Its cost is therefore every window in the kitty times every process on the machine, all of it on kitty's main thread.

## Considered Options

- **`save_as_session` on every pass:** reuses kitty's serializer, but stalls kitty for 0.2–0.5 s after every burst (measured above).
- **One in-process `ls` on every pass:** public API only, but costs 15–20 ms of main-thread time per burst, growing with every window in the kitty. It is kept as the fallback.
- **A ksession-rs subcommand run on every save:** one implementation of the rules, but it starts a process and waits on its pipe inside kitty's main thread.
- **A shared hand-written data file, or a hand-written Python port:** the rules or their matching logic would live in two places, with nothing to stop them drifting.
- **Full ksession-rs capture (nvim buffers, scrollback):** too slow to run on every change, and a crash runs no exit hook. It is left for later.
- **kitty's own `restore_session_after_logout`** (kitty 0.50): it restores every kitty instance with its scrollback, but only after a logout, restart or shutdown, never after a crash or a quit. It runs no programs again, and it would restore the Workspaces a second time beside the Main kitty's own restore. It stays off. Its scrollback restore is a candidate for the later full capture.
