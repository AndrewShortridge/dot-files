# Loading a Session adds one tab per main-loop tick, its windows started without forking kitty

The Session picker's load mode (`ctrl+space o`) loads a ksession Session into the Target window's OS window inside kitty's process. kitty's own `TabManager.add_tabs_from_session` adds a whole Session in one call, and kitty forks its whole process for every window it starts (ADR-0003). For the issue's Session of two tabs and three windows that one call held kitty's main thread for 40-56 ms, against the 16 ms an open may take. Load mode therefore adds one Session tab per main-loop tick, still through kitty's `add_tabs_from_session`, handed a copy of the Session holding that tab alone, so each tab's layout, split sizes, directories, programs and focused window come out as `kitty --session` lays them out. After the last tab it focuses the tab kitty would have focused (`focus_tab`, else the Session's active tab) and closes the OS window's other tabs, except the Picker's.

Around each tab, kitty's `fast_data_types.spawn` is swapped, as ADR-0003 swaps it for the Picker's overlay, but for a Session window it is `os.posix_spawn` of the system Python (`python3 -I -S` from `/bin:/usr/bin`) running a short script (`kitty_float.spawn.SESSION_WINDOW`) that does the rest of what kitty's forked child does: wait for kitty's own ready pipe on fd 3 (kitty closes it once the window is sized and any restored scrollback is written), change to the window's cwd (staying put, or going to `/`, as kitty does when it cannot), reset SIGPIPE and SIGXFSZ, which Python ignores, and exec the program with kitty's argv and environment, or kitty's hold kitten when it cannot. The session leader, controlling terminal, signal defaults and closed fds come from posix_spawn as in ADR-0003. A window kitty hands stdin data, extra fds (`--allow-remote-control`) or forwarded stdio still forks kitty. The systemd scope move runs 50 ms later. Without a system python3 the windows fork kitty, as before.

The cost: a dependence on kitty's 14-argument spawn call and its ready pipe (a changed shape raises `KittyInternalsMissing`), a Python start (about 8 ms, off kitty's main thread) before each Session window's program, and a load that is spread over a few frames, during which the OS window shows the tabs added so far beside the old ones. A failure on a later tick closes the tabs added and shows in kitty's error window, but the run is already recorded.

## Measurements

Private kitty 0.51.1, main-thread time per tick, four runs each (2026-12-07). Every load was checked against kitty's whole-Session add of the same file: the same tabs, layouts, window counts, focused tab and window, working directories and argv.

| Session | One tab per tick, no fork | kitty's whole add, forking |
|---|---|---|
| tabs of 1 window | 2.6-6.9 ms a tick | 15-19 ms (one tab) |
| tabs of 2 windows | 5.7-9.9 ms a tick | 45-65 ms (two tabs) |
| tabs of 3 windows | 8.3-15.4 ms a tick | 74-88 ms (two tabs) |
| the issue's Session (two tabs, three windows) | 6.0-8.0, then 3.2-3.9 ms | 40-56 ms |
| one tab of 6 windows | 23-28 ms | 67-89 ms |

The limit accepted: a tab of four or more windows takes one tick over 16 ms. The user's Sessions have at most two windows a tab.

## Considered Options

- **One `add_tabs_from_session` of the whole Session, kitty forking:** kitty's atomic path, but 40-56 ms for the issue's Session, growing with every window.
- **One window per tick, kitty forking:** kitty's fork alone costs 10-19 ms a window, so a tick still misses 16 ms.
- **The whole Session in one call, no fork:** 12-14 ms for two tabs of three windows and 23-25 ms for two tabs of five; it misses the budget as the Session grows.
- **One window per tick, no fork:** 2-4 ms a tick whatever the tab size, but it re-implements kitty's session startup (focus, when the layout state is applied), and a prototype got the focused tab and window wrong.
- **A shell as the Session window's start script:** `dash` cannot keep the program's `argv[0]`, and `bash` runs `$BASH_ENV` and changes `SHLVL` and `OLDPWD` in the program's environment.
