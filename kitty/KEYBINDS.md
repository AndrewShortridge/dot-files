# Kitty Keybind Reference

Generated from `~/.config/kitty/kitty.conf` and kitty's built-in defaults
(extracted via `kitty +runpy` against the installed version). `kitty_mod` =
`ctrl+shift`.

Reload after editing config: `ctrl+shift+f5` (or `kitty @ load-config`).

---

## Conventions used below

- **Leader** = `ctrl+space` chord prefix. Tap and release `ctrl+space`, then
  tap the next key. No need to hold. The leader is driven by **the launcher**
  (`scripts/leader_chord/`), a no-UI kitten that pushes a kitty keyboard mode
  so kitty itself matches each key, over a declarative chord spec
  (`kittens/which_key_spec.py`), not by native `map ctrl+space>…` lines;
  "Leader chord" under Custom bindings says how the popup behaves. To
  add/change a chord, edit
  `kittens/which_key_spec.py`.
- "Shadowed" = a default kitty binding that this config replaces with
  something else. The default action is no longer reachable on that key.

---

## Physical layer (keyd) — home-row mods

`keyd/default.conf` (installed to `/etc/keyd/default.conf` by
`keyd/install.sh`) makes the home-row keys dual-role, mirrored on both hands
(pinky → index), so you never reach for Super/Alt/Shift/Ctrl. `hjkl` always
means a direction; the held mod picks the scope.

| Hold → | **Super** | **Alt** | **Shift** | **Ctrl** |
|---|---|---|---|---|
| Left hand | `a` | `s` | `d` | `f` |
| Right hand | `;` | `l` | `k` | `j` |

Tapping any of them types the letter. `Caps Lock` is plain `Esc`.

Use the mod on the *opposite* hand from the key it modifies; hold several to
stack them:

| Chord | Emits | Scope / action |
|---|---|---|
| `a + hjkl` | `Super+hjkl` | COSMIC: focus window left/down/up/right |
| `a + d + hjkl` | `Super+Shift+hjkl` | COSMIC: move window |
| `a`/`; + 1…9` (opposite hand), add `d`/`k` | `Super+N` / `Super+Shift+N` | COSMIC: go to / move window to workspace N |
| `a + n` / `p` | `Super+n` / `Super+p` | COSMIC: next / previous workspace (custom) |
| `a + [` / `]` | `Super+[` / `Super+]` | COSMIC: previous / next workspace on this monitor (custom) |
| `a + d + [` / `]` | `Super+Shift+[` / `]` | COSMIC: move window to previous / next workspace on this monitor (custom) |
| `; + q` / `a + m` / `; + s` / `; + g` / `a + o` | `Super+…` | COSMIC: close / maximize / stack / float / orientation |
| `a + Enter` | `Super+Return` | COSMIC: launch kitty (custom) |
| `a + Space` | `Super+space` | COSMIC: launcher (custom) |
| `; + k + b` | `Super+Shift+b` | COSMIC: bookmarks picker (`~/.local/bin/bookmarks --popup`, custom) |
| `` a + ` `` | `Super+grave` | COSMIC: toggle the Drawer (`~/.config/kitty/scripts/drawer.py`, custom); same Drawer as `ctrl+space > d` in the leader table |
| `a + f + hjkl` | `Super+Ctrl+hjkl` | COSMIC: prev/next workspace |
| `; + Tab` | `Super+Tab` | COSMIC: window switcher |
| `j + key` / `f + key` | `Ctrl+key` | `Ctrl+c/v/z/…`, `Ctrl+l` clear, `Ctrl+k` kill-line, fzf `Ctrl+j/k` |
| `j + k + c` / `v` | `Ctrl+Shift+c` / `v` | copy/paste in kitty |
| `s + hjkl` | `Alt+hjkl` | kitty: focus pane |
| `s + d + hjkl` | `Alt+Shift+hjkl` | kitty: swap pane |
| `s + \` / `-` | `Alt+\` / `Alt+-` | kitty: vertical / horizontal split |
| `l + x` / `z` | `Alt+x` / `Alt+z` | kitty: close pane / toggle stack (zoom) |
| `s + [` / `]` | `Alt+[` / `Alt+]` | kitty: previous / next tab |
| `s`/`l + 1…9` / `0` (opposite hand) | `Alt+1…9` / `Alt+0` | kitty: go to tab N / last-visited tab |
| `l + w` / `l + k + w` | `Alt+w` / `Alt+Shift+w` | kitty: pick pane by label / swap with picked pane |
| `l + k + t` / `l + k + x` | `Alt+Shift+t` / `Alt+Shift+x` | kitty: pane → new tab / pane → chosen tab |

Notes:

- Each mod is `lettermod(<mod>, <key>, 150, 200)`: struck within 150 ms of
  the previous letter it is always the letter (normal typing has no lag);
  otherwise it becomes the mod once held 200 ms or as soon as another key is
  tapped while it is down.
- Holding a home-row key for key-repeat no longer works (it becomes a mod).
- The real Super/Alt/Shift/Ctrl keys are untouched; `Tab`, `Space` and
  `Enter` are plain keys again.
- Panic exit if a config change wedges input: `Backspace+Esc+Enter` kills keyd.
- Reload after editing: `./keyd/install.sh apply` (or `sudo keyd reload`).
- swhkd is intentionally **not** used: COSMIC's own shortcut config already
  spawns commands (`Spawn("…")` entries in
  `~/.config/cosmic/com.system76.CosmicSettings.Shortcuts/v1/custom`), so a
  second hotkey daemon grabbing the keyboard adds nothing.

### Navigation layers (held `v` / `n`)

Hold `v` or `n` and the *other* hand becomes arrows and paging keys,
finger-for-finger mirrored like the mods. Tapping `v` / `n` types the letter
(same `lettermod` timing as the home row).

| Emits → | Left | Down | Up | Right | PageUp | Home | End | PageDown |
|---|---|---|---|---|---|---|---|---|
| Hold `v` (`nav_r`) | `h` | `j` | `k` | `l` | `u` | `i` | `o` | `p` |
| Hold `n` (`nav_l`) | `g` | `f` | `d` | `s` | `r` | `e` | `w` | `q` |

- Keys a nav layer does not bind keep their `[main]` meaning, so the mods on
  the hand holding the layer key still stack: `v + d + h` = `Shift+Left`,
  `n + k + g` = `Shift+Left`, `v + a + l` = `Super+Right`.
- Ctrl is the exception: `f` shares a finger with `v` and `j` with `n`, so
  `Ctrl+arrow` needs the real Ctrl key.
- `nav_l` is a true mirror, so Left/Right and Home/End are spatially
  reversed on the left hand (`g` = Left, `s` = Right).

### Number and symbol layers (held `c` / `x`)

Hold `c` or `x` with the left hand and the right hand becomes a numpad or a
symbol block. Tapping `c` / `x` types the letter (same `lettermod` timing as
the home row). Adding `d` while `x` is held switches to the second symbol
tier.

| Key → | `y` | `u` | `i` | `o` | `p` | `h` | `j` | `k` | `l` | `;` | `n` | `m` | `,` | `.` | `/` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Hold `c` (`num_r`) | `*` | `7` | `8` | `9` | `+` | `.` | `4` | `5` | `6` | `-` | `0` | `1` | `2` | `3` | `/` |
| Hold `x` (`sym_r`) | `~` | `_` | `{` | `}` | `$` | `=` | `(` | `)` | `"` | `:` | `#` | `-` | `,` | `.` | `/` |
| Hold `x + d` | `` ` `` | `^` | `[` | `]` | `%` | `+` | `&` | `*` | `'` | `!` | `\|` | `\` | `<` | `>` | `?` |

- `num_r` emits plain digits, so the left hand's mods stack: `c + a + m` =
  `Super+1` (workspace 1), `c + s + j` = `Alt+4` (kitty tab 4). `c` sits under
  the Shift finger, so there is no Shift in `num_r`.
- `sym_r` leaves `, . /` as themselves, so `",` `),` `):` and `~/` are typed
  without releasing `x`. The second tier is the partner of the first:
  `{ }` → `[ ]`, `=` → `+`, `"` → `'`, `~` → `` ` ``, `_` → `^`.
- A layer key struck within 150 ms of a letter is always the letter: pause
  before `x` for a mid-word `(` or `_`.
- Holding `x` or `c` for key-repeat no longer works (vim `x`: use a count).
- `@` and `;` are not on the symbol layer: number row and a plain tap.

## Custom bindings

### Leader chord (`ctrl+space > …`)

Defined in `kittens/which_key_spec.py`. Pressing `ctrl+space` starts the
chord; each key runs at once, with no process started. The popup shows from
kitty's next main-loop turn after the press (`WAIT_S` in
`scripts/leader_chord/popup_wait.py` is 0), at the root level, so a key typed
after the press normally finds it open. Keys kitty receives together with the
press (a macro, keys read in one go) run first: a chord they finish shows
nothing, and one they leave pending shows the popup on the next turn at the
level they reached. Once shown it stays until the chord ends and redraws at
once on every level change. The chord ends on a leaf, `Esc`, `Backspace` out
of the root, `ctrl+space`, any other kitty shortcut (which then runs), or the
focus moving away; a key the current level does not bind is ignored: silently
in the press's own turn, with the bell once the popup shows.
Its rows are grouped under headers — Windows, Navigate, Tabs, Go to tab,
Sessions, Tools, Workspaces — set by each entry's `"section"` label in the spec
(display only; the keystroke is still `ctrl+space > key`). `g` is the only
prefix group: under it the popup shows the Workspaces, Go to Workspace and
Sidebar headers.

The popup is a floating box with a rounded frame (palette slot 4, One Dark's blue)
whose top edge reads `which-key` plus the keys typed so far. It is sized to the
current level and sits at the bottom-right of the tab area, one cell in from
the edges, across splits; the panes around it stay visible and are never
resized, and it resizes when you descend into `g`. Keys are captured from the
moment `ctrl+space` is pressed, while the box is still invisible. Anything that
takes focus from the popup cancels the chord with no action: clicking the box
(which focuses the pane under it), clicking another pane, or switching to
another window or app. Pressing `ctrl+space` again ends the chord, with or
without the box; press it again to start a new one.

Known limitation: the largest box is fixed when the popup opens. If
the kitty window grows while the popup is open, the box stays capped at the
old size until it is next opened. With the Sidebar open in two kitty
windows at different font sizes, that cap can be slightly off; the box is
still kept inside the tab area.

The box is the `kitty-which-key` binary (Rust, `crates/kitty_picker` and
`crates/which_key`), floated by the float host (`scripts/kitty_float`), which
relies on kitty internals; if a kitty upgrade removes one, `ctrl+space` shows
an error naming it. The box only draws: the launcher runs the chosen chord's
action inside kitty against the window `ctrl+space` was pressed in. If the
binary is not installed, or is from another build, the first chord that asks
for the box ends with kitty's error window naming the binary's path and the
command that installs it. After that, chords run without the box: no window
opens, and every chord key still works. The error shows again only when the
failure changes (missing to another build, or the reverse) or kitty restarts.
Installing the binary brings the box back on the next chord, with no
reload; if it later goes missing or out of date, the error shows again. The
one command under [Command palette](#command-palette) installs it beside
`kitty-picker`.

If a chord's action fails, kitty's error window shows why.

kitty builds the chord's mode from the spec once as it starts (the
`picker_warmup_watcher.py` watcher in `kitty.conf`, Drawers included), so the
first `ctrl+space` is as quick as the later ones; an edit to the spec, or a
config reload, builds it again on the next press. A failure there shows in
kitty's error window as "Leader chord warm-up failed", and the first press
then builds the mode itself. The watcher must sit in the same directory as
the kitten the `ctrl+space` map runs, or the first press builds again.

| Chord | Action |
|---|---|
| `ctrl+space > \|` (`bar`) | Vertical split |
| `ctrl+space > -` (`minus`) | Horizontal split |
| `ctrl+space > c` | Close window (split) |
| `ctrl+space > h` / `j` / `k` / `l` | Focus neighbor left/down/up/right |
| `ctrl+space > H` / `J` / `K` / `L` | Swap window left/down/up/right |
| `ctrl+space > m` | Toggle maximize (stack layout) |
| `ctrl+space > w` | Pick a pane by overlay label (`focus_visible_window`) |
| `ctrl+space > r` | Interactive resize mode (arrows nudge, Enter commits, Esc cancels) |
| `ctrl+space > t` | New tab in current cwd |
| `ctrl+space > x` | Close tab |
| `ctrl+space > n` | Next tab |
| `ctrl+space > p` | Previous tab |
| `ctrl+space > N` / `P` | Move tab forward / backward among the tabs the tab bar shows, as kitty's own move, but never changing Workspace order (`scripts/workspace_kitten.py`, see Workspaces below) |
| `ctrl+space > R` | Rename current tab |
| `ctrl+space > 1` … `9` | Go to tab N among the tabs the tab bar shows (tab titles are prefixed `N:`); the popup lists only reachable tabs, except on a tab of no Workspace, where it lists them all (see Workspaces below) |
| `ctrl+space > 0` | Go to last-visited tab (toggle between two tabs) |
| `ctrl+space > /` | Scrollback in nvim (kitty-scrollback.nvim) |
| `ctrl+space > [` | Copy mode: scrollback + screen in nvim, hybrid line numbers (`copy-mode.sh`) |
| `ctrl+space > ?` (`shift+/`) | Command palette (the same as `ctrl+shift+;`) |
| `ctrl+space > d` | Toggle the Drawer: bottom-edge throwaway terminal (`scripts/drawer.py` → `kitten quick-access-terminal`); hide closes it while the Drawer backend (tmux for now, private server) keeps its processes for the next show; exit its shell to discard. Look: `quick-access-terminal.conf`; failures: `~/.cache/kitty-drawer/drawer.log` |
| `ctrl+space > s` | Session picker: go to an OS window of this kitty, restore a ksession Session, or open an ssh host or project folder (see "Session picker" below) |
| `ctrl+space > S` | Save current OS window as a named session (ksession) |
| `ctrl+space > f` | Window picker: go to any window of this kitty, across all Workspaces (the same as `ctrl+shift+i`; see "Window picker" below) |
| `ctrl+space > F` | Tab picker: go to any tab of this kitty, across all Workspaces (see "Tab picker" below) |
| `ctrl+space > a` | Next waiting agent: go to the next Waiting agent of this kitty after the window you are in, `blocked` ones first, then `error` and `done` ones, the longest wait first; pressed again it moves on, wrapping at the end; switches Workspace and OS window when needed, and opens the Agent picker when no other Agent waits (see "Next waiting agent" below) |
| `ctrl+space > A` | Agent picker: go to any Agent of this kitty, with its Agent state, across all Workspaces (see "Agent picker" below) |
| `ctrl+space > v` | View this window's saved scrollback (ksession `.ansi` dump) in `less` |
| `ctrl+space > o` | Session picker in load mode: load a ksession Session into this OS window, closing its other tabs (not a Workspace recipe: that is `g o`; see "Session picker" below) |
| `ctrl+space > g o` | Workspace picker: go to an open Workspace, or open a Workspace recipe as one (see "Workspace picker" below) |
| `ctrl+space > g c` | Create a Workspace: asks for a name in an overlay (Esc or an empty name cancels) and opens one tab in this window's directory as the new, active Workspace; an already-open name offers a switch to it instead |
| `ctrl+space > g s` | Save the active Workspace as its Workspace recipe `workspaces/<name>.kitty-session`, replacing an older one: its tabs, layouts and split sizes, each window in its directory, and each Resumable program (`nvim` on the same files, a coding agent resuming its conversation) started again; every other window becomes a shell. Saving does not stall kitty |
| `ctrl+space > g 0` | Last Workspace: go to the most recent Workspace other than the active one that is still open, by Workspace recency, which counts every switch (keys, Sidebar, Workspace picker, `goto_session`) but not window switches inside one Workspace, and which the Main kitty keeps across a restart. Does nothing when no other Workspace is open (`scripts/workspace_kitten.py last`) |
| `ctrl+space > g x` | Close the active Workspace and all of its tabs (asks first if a window is busy). An Ad-hoc Workspace (no recipe) first asks in an overlay "save recipe first? [y/N/Esc]": `y` saves its recipe (as `g s`) then closes, `N` or Enter closes, Esc keeps it open. On a tab of no Workspace it only rings the bell (`close_session .`) |
| `ctrl+space > g n` / `g p` | Next / previous Workspace in Workspace order (`scripts/workspace_kitten.py`) |
| `ctrl+space > g 1` … `9` | Go to Workspace N in Workspace order; the popup lists only open Workspaces |
| `ctrl+space > g b` | Toggle the Sidebar (Workspace list docked on the left): hide it in the OS window that has it; in any other OS window, move it here |
| `ctrl+space > g f` | Focus the Sidebar for keys (below); it is shown first if hidden, and moved here first if it is in another OS window |

tmux equivalents of `s` / `S` / `f`, backed by `ksession tmux …` (needs
`make install` in `~/.config/kitty/scripts/ksession-rs` so
`~/.local/bin/ksession` has the `tmux` subcommand): `C-a s` session picker
(running + saved sessions; Enter switches/restores, `d` in normal mode
kills/removes after y/N and is refused on the current session), `C-a S`
save prompt, `C-a f` pane picker. Modal keys: type to filter; Esc → normal:
`j`/`k`, `g`/`G`, `ctrl-d`/`ctrl-u`, `d`, `i`, `q`/Esc. Bound and documented
in `~/.config/tmux/tmux.conf`; full key table in
`scripts/ksession-rs/README.md` ("tmux session manager").

Pausing ~0.4 s after `C-a` (or `C-a Space`) opens a which-key panel for
tmux that mirrors the kitty kitten: a borderless popup across the bottom
of the whole window (`scripts/whichkey.sh`, no plugin) listing every
`C-a` key at once under Panes / Navigate / Windows / Sessions / Tools
headers packed into columns. Any key fires immediately (replayed as the
real binding); fast chords never show the panel. `r` descends into a
transient resize panel (`h`/`j`/`k`/`l` repeat, `BSpace` back); Esc/`q` close.

### Workspaces (`ctrl+space > g …`)

A **Workspace** is a kitty native session in the main OS window, named by
its `session_name`. It is opened from a **Workspace recipe**: a
`.kitty-session` file in `~/.config/kitty/workspaces/` whose file stem is
the Workspace name (`kitty-config.kitty-session` opens this config dir).
Keep the two session ideas apart:

| | ksession **Session** | **Workspace recipe** |
|---|---|---|
| Lives in | `sessions/*.conf` (+ `.state` dumps) | `workspaces/*.kitty-session` |
| Written by | `ctrl+space > S` (ksession save) | hand, or `ctrl+space > g s` (saves the active Workspace) |
| Opened by | `ctrl+space > s` (ksession restore) / `ctrl+space > o` (load mode) | `ctrl+space > g o` (the Workspace picker) |
| Result | a new kitty (`s`), or tabs loaded into this OS window (`o`) | a Workspace: tabs tagged with its name |

`tab_bar_filter session:~ or session:^$` (kitty.conf) shows the active
Workspace's tabs plus tabs that belong to no Workspace (the active tab
always shows). On a tab of no Workspace, `session:~` also matches the
Workspace switched to last, so its tabs show too. `goto_tab` (`alt+N`,
`ctrl+space > N`), `next_tab` and `previous_tab` move only among the
visible tabs. New tabs and splits (`ctrl+space > t`, `|`, `-`,
`ctrl+shift+t`, `ctrl+shift+enter`, …) inherit the cwd and so join the
active Workspace.

`ctrl+space > N` / `P` end with the tab bar exactly as kitty's own
`move_tab_forward`/`move_tab_backward` would leave it. kitty's own move
carries the tab past every hidden tab between it and its visible
neighbour, which can renumber the Workspaces (a one-tab Workspace moved
past a tab of no Workspace jumps over every hidden Workspace). When it
would carry a Workspace's tab past hidden tabs, the neighbour of no
Workspace moves the other way instead, so `g 1`–`g 9` and the Sidebar
keep their numbers. Dragging a tab with the mouse is kitty's own and may
still change Workspace order.

To start a project that has no recipe yet, `g c` in a window of its
directory: name it (1–64 of `A-Z a-z 0-9 . _ -`, starting with a letter,
digit or `_`) and its first tab opens there. Such a Workspace is an
Ad-hoc Workspace: closing it forgets it. `g x` on it first offers to save
its recipe; closing its last tab by hand does not ask. `g s` on any of
its tabs saves it as a recipe, after which the Workspace picker (`g o`)
lists it; `g s` again updates the recipe with the Workspace's current tabs,
directories and Resumable programs. A recipe never carries a tab's Lasting
tab id and never takes in a Workspace snapshot: opening it starts the
Workspace fresh.

#### Sidebar

The **Sidebar** lists the open Workspaces of its OS window in Workspace
order: number, name and tab count, `▸` on the active one, and a muted `+`
right after the number of each Ad-hoc Workspace, one with no recipe
(`▸2+scratch-api 3`); saving its recipe (`g s`, or "y" at `g x`) takes the
`+` away at once. A recipe added or removed outside kitty shows the next
time a Workspace opens in the Sidebar's OS window.

A Workspace with an Agent (a window whose program reports its state to
kitty, whatever the program, windows docked to its tabs included) shows
the most urgent Agent state among its windows left of the tab count, as
the glyph kitty's tab bar uses: blocked U+F071, error U+E654, done U+F00C,
working U+F110, in that order of urgency; `idle` shows nothing. When more
than one Agent of the Workspace is in that state, their number follows the
glyph after a space (two blocked Agents: U+F071 `2`), as kitty's tab bar
counts the windows of a tab; one Agent shows the glyph alone, and the
count shows at most 255. The mark, glyph and count, is drawn in its
state's colour from kitty's palette, as on the tab bar: blocked and error
red, working yellow, done blue, on the active and the selected row too
(where it sits outside the selection bar, with the cell kitty draws a lone
glyph across); the rest of the row keeps its look. The mark is never cut:
in a narrow Sidebar the Workspace name is cut with `…` first, then dropped,
and only a Sidebar too narrow for the marker, number, mark and tab count
cuts the line itself. The mark goes when
kitty drops the report: a
`done` or `error` Agent once Seen (its window gains focus or takes a key
press), any other once its command ends, and any when its window closes. A
`blocked` Agent that is only looked at keeps its mark.

A Workspace whose active window (the one focused last) is in a git
repository gets a second, muted line under its name: the branch glyph
(nf-dev-git_branch) and the branch name, or the commit glyph
(nf-oct-git_commit) and a 7-character commit hash when no branch is checked
out. In a linked worktree (one made with `git worktree add`) the worktree
glyph (nf-oct-repo_forked) takes the branch glyph's place, and the commit
glyph still wins when no branch is checked out; a submodule shows its own
branch or commit, as a repository of its own. A name too long for the line
is cut with `…`. While a rebase, merge, cherry-pick, revert or bisect is in
progress the line ends in `REBASE`, `MERGE`, `PICK`, `REVERT` or `BISECT`
in red; while the repository has uncommitted changes (staged, unstaged or
untracked files, not ignored ones; an edit inside a submodule's own tree
does not count, nor does a stash alone) it ends in a yellow `●`, after the
word when both show. Neither is ever cut: the branch name is cut first.
Whether there are
changes comes from `git status`, which kitty runs in the background after
each of the events below and never waits on, so `●` shows a moment after
the command that changed it; it never takes the lock a `git commit` needs.
When git cannot tell (`git status` still running after 2 seconds, failing,
or no `git` on kitty's `PATH`) a faint `?` takes the `●`'s place; nothing
shows before the first answer. A repository whose `git status` took over 2
seconds is not checked again for 30 seconds, whatever happens in it and
wherever its windows go meanwhile; the first of the events below after
that checks it again.
The line follows a directory change the shell reports, a finished command
(`git switch`, `git checkout`, `git rebase --abort`, `git commit`), focus
moving between windows, a file saved in nvim with the save hook loaded
(`scripts/repo-status-nvim-hook.lua`, which the nvim config loads; it
updates the row of whichever Workspace has that file's repository) and a git
command fugitive runs from nvim, such as `:Git commit`; a window running
ssh, and one outside any repository, shows none. Either line of a Workspace
is part of its row: a click on it switches, and `j`/`k` and the numbers count
Workspaces, not lines. The line comes only from kitty's pushes: while the
Sidebar reads kitty itself (at start, or after a message it cannot read),
every row is one line until the next push; the agent mark shows either way.
kitty has one
Sidebar at most, docked on the left of the first OS window at a first
start; after a restart that resumes the Workspaces it is back in the OS
window that had it (or stays hidden if it was). `g b` or `g f` in another
OS window moves it there. It never takes
keyboard focus by itself: a click on a row switches Workspace and leaves
focus where it was. Keys reach it only after `g f`, which selects the
active Workspace:

| Key (Sidebar focused) | Action |
|---|---|
| `j` / `k`, `↓` / `↑` | Move the selection |
| `Enter` (keypad `Enter` too) | Switch to the selected Workspace and hand focus back |
| `1` … `9` | Switch to Workspace N and hand focus back |
| `q` / `Esc` | Hand focus back without switching |
| click a row (either line) | Switch to that Workspace; a click on a focused Sidebar hands focus back first |

When focus leaves the Sidebar any other way (a click in another window,
`alt+h`/`l`, a tab or Workspace switch), it becomes unfocusable again
until the next `g f`. Failures: a `g` chord that fails
opens kitty's error window; the Sidebar keeps its rows and shows an error
line while kitty cannot be reached, and logs a fatal error to
`~/.cache/kitty-workspaces/sidebar.log` before it closes.

### Direct bindings — Command palette

| Key | Action |
|---|---|
| `ctrl+shift+;` | Command palette: every kitty action, mapped or not, and every `ctrl+space` chord; press again to close it |
| `ctrl+space > ?` | The same Command palette |

The Command palette floats as a box at the top-centre of the tab, over the
panes, and shrinks to fit a small tab (such as the Drawer's). It lists one row
per Command: every kitty action, every `action_alias` and every leaf of the
`ctrl+space` chord spec, including the launches that are not kitty actions. A
Command bound both directly and through `ctrl+space` is one row. Typing
`go to` finds the four "go to" Commands, "go to window", "go to tab", "go to
agent" and "go to workspace", each opening its Picker over the same window.
Each row shows:

- its **title**: the chord's description from the which-key spec ("session
  picker"), else the action made readable ("copy and clear or interrupt",
  "neighboring window left");
- its **keys** in glyphs: `⌃` ctrl, `⇧` shift, `⌥` alt, `⌘` super, `␣` the
  `ctrl+space` leader (`␣ s` is `ctrl+space > s`, `␣ g o` is
  `ctrl+space > g > o`), sequences separated by spaces (`⌥x ⌃⇧w ␣ c`), `—` when
  nothing is bound;
- its **category**: the chord's which-key section, else kitty's group
  ("Copy/paste").

The footer under the rows describes the selected Command: kitty's short help,
and the raw action string it runs. A long title is cut with `…` before its
keys and category are.

With nothing typed, the 8 Commands you run most often and most recently come
first, then every other Command grouped by category, the which-key sections
first in their order, then kitty's groups. Recent runs weigh more: a run within
the hour counts 4, within the day 2, within the week ½, older ¼, the same
weights as the session picker. The runs are kept in
`~/.cache/kitty/picker-usage/commands.json`; deleting it forgets them, and a
damaged file is ignored and written anew on the next run.

Type to filter (words ANDed in any order; fzf's `'exact`, `^prefix`,
`suffix$` and `!not`; smart case) over each Command's title, category and
action, so `sessions` narrows to the Sessions category; keys are not searched.
The best match comes first; between equally good matches the one you run more
comes first, then the shorter title. The matched characters are highlighted in
green, in the footer when they are in the action. The box uses your Neovim
pickers' One Dark colours (`scripts/pickers/theme.py`). The input line shows
`Run a command…` until you type, and how many rows match (`12/206`); "No
matches" when none do.

| Key | In the palette |
|---|---|
| `↑`/`↓`, `ctrl+k`/`ctrl+j`, `ctrl+p`/`ctrl+n` | Move the selection (wrapping) |
| `PgUp`/`PgDn` | Move the selection a page (stopping at the ends) |
| `Backspace` | Delete a character |
| `ctrl+w` | Delete the last word |
| `ctrl+u` | Clear the query |
| `Enter`, or a click on a row | Run the Command against the window the palette was opened over |
| Mouse wheel | Scroll the rows |
| `ctrl+d` | Delete the selected row, in a picker that deletes rows (the Session picker): the footer asks `press ctrl+d again to delete <row>`, a second `ctrl+d` deletes it and the picker stays open (it closes once no row is left), any other key cancels and acts as usual. Elsewhere (the palette included) the footer says `nothing to delete here` |
| `Esc`, `ctrl+shift+;`, or a click outside the box | Close |

Switching between the palette, the Workspace picker, the Window picker, the
Tab picker, the Agent picker, the Session picker and the Leader chord follows the one-Picker-per-tab rule under
[Workspace picker](#workspace-picker).

The box keeps its One Dark look whatever kitty's theme is: the frame in grey, the
prompt and the selection marker `▌` in purple, matches in green and the
selected row a step lighter than the box (`scripts/pickers/theme.py`).
Switching kitty's theme does not restyle it.

The box is drawn by the `kitty-picker` binary (Rust, `crates/`). If kitty's
error window says it is not installed, or names a protocol version mismatch
(the installed binary is older than the launcher), install it with this one
command, which installs both `kitty-picker` and the Which-key popup's
`kitty-which-key`:

```sh
cargo install --path /home/andrew/.config/kitty/crates/kitty_picker --root ~/.local
```

kitty builds the Command table once as it starts (the
`picker_warmup_watcher.py` watcher in `kitty.conf`, Drawers included), so the
first open is as quick as the later ones; a failure there shows in kitty's
error window as "Command palette warm-up failed".

To see where an open's time goes, start kitty with `KITTY_PICKER_TRACE=1` in
its environment (`KITTY_PICKER_TRACE=1 kitty`; kitty.conf's `env` does not
reach kitty itself). Each open then appends one JSON line to
`$XDG_RUNTIME_DIR/kitty-picker.trace`: the launcher's build and total time,
kitty starting the box, the binary waiting for kitty to size the box, the
binary's start to its first frame, the handler's start to the first frame,
and each keystroke to its frame, in microseconds.
The binary's error output goes to that file too. The same variable traces
each Leader chord: each chord appends one JSON line to
`$XDG_RUNTIME_DIR/kitty-which-key.trace`, with when the press and each key
were handled, in microseconds after the press, and how the chord ended
(`ran`, `cancelled` or `failed`). Without the variable nothing is timed and
nothing is written.

A chord that showed the Which-key popup also has a `popup` part in its
line, in microseconds after the press: `wait_ended_us` (the wait ended, on
kitty's turn after the press), `asked_us` (the popup's box asked of kitty,
its first level already sent), `opened_us` (kitty opened the box and started the
popup's program), then the popup's own stamps: `started_us` (it started),
`ready_us` (kitty had sized its box) and `first_frame_us` (the popup wrote
its first frame; kitty shows it a few milliseconds later). `first_frame_us`
minus `wait_ended_us` is how long the popup took to write its first frame
once the wait ended. The popup sends its stamps just after it writes that
frame, so a chord ended while the popup was opening or within a few
milliseconds of it showing (or a popup that refused its level) has only the
first three. A chord that never showed the popup has no `popup` part.

### Workspace picker

| Key | Action |
|---|---|
| `ctrl+space > g o` | Workspace picker: go to a Workspace, or open a Workspace recipe; `ctrl+space > g o` in it closes it |

The Workspace picker is the Command palette's box over Workspaces instead of
Commands, with the same keys. It lists the open Workspaces of the OS window,
in Workspace order (the Sidebar's), then the Workspace recipes in
`workspaces/` that are not open, marked `recipe` on the right. The footer says
how many tabs an open Workspace has (and which one is active), or which recipe
file a recipe row opens. Type to filter by name; typing `recipe` narrows to
the recipes. `Enter` (or a click) goes to an open Workspace, or opens a recipe
as its Workspace; the Sidebar shows the switch as it does any other.

With nothing typed, the Workspaces you go to most often and most recently come
first (the palette's weights), then the rest in the order above. The runs are
kept by Workspace name in `~/.cache/kitty/picker-usage/workspaces.json`.

One Picker floats per tab: pressing a Picker's key while it is open closes it,
and pressing another Picker's key (or `ctrl+space`) while one is open closes
that one and opens the other over the same window. A Picker's `ctrl+space`
chord closes it too: `ctrl+space` in it closes it and starts the Leader chord
over the window it was opened over, and its own chord there (`g o` for the
Workspace picker, `f` for the Window picker, `F` for the Tab picker, `A` for
the Agent picker, `s` for the Session picker, `?` for the Command palette)
opens nothing. Any other chord runs against the window the Picker was opened
over, and a Picker's key pressed mid-chord ends the chord and opens that
Picker.

### Window picker

| Key | Action |
|---|---|
| `ctrl+shift+i` | Window picker: go to any window of this kitty, across all Workspaces and OS windows; press again to close it |
| `ctrl+space > f` | The same Window picker |

The Window picker is the Command palette's box over windows, with the same
keys. Each row reads `tab › window title · cwd` (`~` for your home, `?` when
kitty cannot read it), with the window's Workspace on the right; the footer
shows the window's id and its full directory. Docks such as the Sidebar are
not listed.

With nothing typed, the windows come in kitty's last-focused order, most
recent first, except the window the picker was opened over, which comes last:
the top row is the window you were in before, so `Enter` goes straight back.
Nothing is stored, since window ids do not survive a restart. Type to filter
over the row and the Workspace name; between equally good matches the more
recently focused window comes first.

`Enter` (or a click) focuses the window, raising its tab and OS window, and
switches to its Workspace when that is not the one shown, so `ctrl+space > g 0`
flips back. A window closed while the picker was open shows
`window <id> is gone` in kitty's error window, and nothing else is focused.

### Tab picker

| Key | Action |
|---|---|
| `ctrl+space > F` (`shift+f`) | Tab picker: go to any tab of this kitty, across all Workspaces and OS windows; `ctrl+space > F` in it closes it |

The Tab picker is the Command palette's box over tabs, with the same keys.
Each row is the tab's title (the name you gave it, else its active window's
title), with the tab's Workspace on the right; the footer shows the tab's id
and how many windows it has. Docks such as the Sidebar are not counted.

With nothing typed, the tabs come in last-focused order (a tab was focused
when one of its windows was; focusing the Sidebar does not count), most
recent first, except the tab the picker was opened over, which comes last:
the top row is the tab you were in before, so `Enter` goes straight back.
Nothing is stored, since tab ids do not survive a restart. Type to filter
over the title and the Workspace name.

`Enter` (or a click) focuses the tab's active window (its most recently
focused other window when that is the Sidebar), raising the tab and its OS
window, and switches to its Workspace when that is not the one shown, so
`ctrl+space > g 0` flips back. A tab closed while the picker was open shows
`tab <id> is gone` in kitty's error window, and nothing else is focused.

### Agent picker

| Key | Action |
|---|---|
| `ctrl+space > A` (`shift+a`) | Agent picker: go to any Agent of this kitty, across all Workspaces and OS windows; `ctrl+space > A` in it closes it |

The Agent picker is the Command palette's box over Agents, with the same keys.
An Agent is a window whose program reports its own state to kitty (OSC 7501:
omp, Claude, a `terraform apply` at its prompt). Each row reads
`tab › window title · cwd` as in the Window picker, with the Agent state's
word (`blocked`, `error`, `done`, `working`, `idle`) and how long the Agent
has been in it, then the window's Workspace, on the right: `blocked 4m`,
`done 10m`. The duration is seconds under a minute, minutes under an hour,
then hours and minutes (`1h5m`); it counts from the Agent's last change of
state (a reworded question keeps it), is worked out when the picker opens
and does not tick while it is open. An Agent with no known time shows its
word alone, and so does an `idle` one. No other place shows a duration.
The footer says what the selected Agent wants: for a `blocked` Agent the
kind of block (`permission`, `question`, `auth`), then the Agent's own
message, the reporting program's
name, the window's id and its full directory; a part the Agent did not report
is left out, and a long message is cut first. The kind stays in the footer:
a blocked row always reads `blocked`. Docks count: an Agent in a tab's dock
is in its tab's Workspace, one in the OS window's dock (where the Sidebar
sits) in none.

The rows come in the waiting order: `blocked` Agents first, the longest
wait first, since a blocked Agent usually takes one key to release; then
`error` and `done` Agents together, the longest wait first; then `working`
ones; then `idle` ones. Within each, an Agent with no known time comes after
those with one, and Agents that entered their state at the same moment keep
kitty's order of windows. Equally good matches keep this order while you
type. Nothing is stored, since window ids do not survive a restart. Type to
filter over the row, the state and the Workspace name: `blocked` leaves the
Agents waiting for an answer. With no Agent the box opens on `No matches`.

A coding agent at rest is listed too, so you can find a free one to give
work to: a window running a coding agent the Resumable programs name (omp,
Claude, pi, ...; past `bun` or `node` too) that reports no state reads `idle`,
after every Agent that does, its footer naming the program (`omp`). It looks
the same as a Claude at rest, which reports `idle`. The picker looks at what
each window runs in its foreground when it opens, so an agent that exited
back to its shell is not listed. Nothing else shows an agent at rest: the
Sidebar and the tab bar draw no mark for it.

`Enter` (or a click) focuses the Agent's window, raising its tab and OS
window, and switches to its Workspace when that is not the one shown, as the
Window picker does, so `ctrl+space > g 0` flips back. A window closed while
the picker was open shows `window <id> is gone` in kitty's error window, and
nothing else is focused.

kitty counts the `ctrl+space` press as the window you are in being Seen, so
its own `done` or `error` is gone before the picker lists: opened by its
chord, the Agent picker never shows the window it was opened over as `done`
or `error`. Going to a `done` or `error` Agent sees it in turn.

### Next waiting agent

| Key | Action |
|---|---|
| `ctrl+space > a` | Next waiting agent: go to the next Waiting agent of this kitty after the window you are in, wrapping at the end |

A Waiting agent is an Agent in `blocked`, `error` or `done`: it wants you.
Next waiting agent walks the Agent picker's waiting order, across all
Workspaces and OS windows of this kitty: `blocked` Agents first, then
`error` and `done` ones together, the longest wait first within each. It
goes to the first Waiting agent after the window you are in, wrapping at
the end, and to the first of the order when the window you are in is not a
Waiting agent. So pressed again it moves on instead of coming back: you can
defer a hard question and still reach the others. It keeps nothing between
presses; where the last press took you is all it needs. With two `blocked`
Agents A and D and finished ones B and C, presses go A, D, B; visiting B
makes it Seen, so the next press starts from the top: A, D, C. Every
Waiting agent is reached, and `blocked` ones come round again each lap.
It goes there as the Agent picker's `Enter` does: it focuses the Agent's
window, raising its tab and OS window, and switches to its Workspace when
that is not the one shown, so `ctrl+space > g 0` flips back. It starts no
process.

The window you are in is never the one it goes to, even when it is the only
`blocked` Agent: a blocked Agent stays blocked while you are in it. With no
other Waiting agent, none at all or only the window you are in, the key opens
the Agent picker over the window you are in, as `ctrl+space > A` does, so you
see every Agent and why nothing moved; `ctrl+space > A` pressed in it closes
it, and so does `ctrl+space > a` while still no other Agent waits. Going to a
`done` or `error` Agent makes it Seen, so its mark goes; a `blocked` one
stays marked until its agent reports something else.

### Session picker

| Key | Action |
|---|---|
| `ctrl+space > s` | Session picker: go to an OS window of this kitty, restore a ksession Session, or open an ssh host or a project folder as a new OS window; `ctrl+space > s` in it closes it |
| `ctrl+space > o` | The Session picker in load mode, titled "Load session": the same rows, but `Enter` on a Session loads it into this OS window; `ctrl+space > o` in it closes it |
| `ctrl+d` twice, in either mode | Delete the selected row: close the OS window, delete the Session's files, or forget the ssh host's or folder's use |

The Session picker is the Command palette's box over four kinds of row, each
named on its right (type `session`, `ssh` or `folder` to narrow to one kind):

- **Window**: an OS window of this kitty, titled by its project name when it
  is a project's (class `kitty-project-<name>`), else by its active window's
  title. The footer shows its id, tab count and directory. Windows of other
  kitty processes are not listed.
- **Session**: a ksession Session in `sessions/*.conf`
  (`$KITTY_PROJECT_SESSIONS_DIR` if set) that no OS window of this kitty has
  open as its project. The footer shows its description and file.
- **SSH**: a host of `~/.ssh/config` and the files it includes (patterns
  such as `Host *` and `Match` blocks are skipped) whose OS window is not
  open.
- **Folder**: a folder directly inside a project root,
  `$KSESSION_PROJECT_ROOTS` (colon-separated; default
  `~/Desktop/Personal-Projects:~/Desktop`, none when set but empty), that has
  neither a Session nor an open OS window. A name already listed from an
  earlier root becomes `<root>-<name>`.

`Enter` (or a click) on a Window focuses that OS window; on a Session runs
`ksession restore <name>` (`$KSESSION_IMPL`, else `~/.local/bin/ksession`)
in the background, which opens it in a new kitty process, so its row stays
listed here; on an ssh host opens a new OS window of this kitty running
`ssh <host>`, class `kitty-project-ssh-<host>`; on a folder opens a new OS
window of this kitty in it, class `kitty-project-<name>`, so
`ksession save <name>` saves it under that name.

In load mode (`ctrl+space > o`) `Enter` on a Session loads it into the OS
window the picker was opened in instead: kitty reads the Session file itself,
as `kitty --session` does, and adds its tabs after the others, one tab per
frame, with their layouts, split sizes, directories and programs, in the
Workspace of the tab the picker was opened from. Once the last is in, the tab
the Session focuses is focused, and every other tab of that OS window closes
without asking, programs and all (in the main OS window that is every other
Workspace's tabs too), except the tab the picker was opened from. Each tab's
windows start without forking kitty, so kitty never stalls for more than a
frame for tabs of up to three windows. Every other row runs as under `s`.

With nothing typed, the rows you run most often and most recently come first
(the palette's weights), then the rest in the order above. The runs are kept
by project name (`ssh-<host>` for a host) in
`~/.cache/kitty/picker-usage/sessions.json`, so a project's Session, folder
and OS window share them, and so do both modes; an OS window of no project is
not recorded. A run counts as soon as it starts, even when the restore fails
afterwards; a load that fails on its first tab is not recorded.

`ctrl+d` twice deletes the selected row, as `d` did in the old fzf session
picker. A Window's OS window closes, whichever it is (the one the picker was
opened over closes the picker with it); a Session is deleted by
`ksession rm <name>` (its `<name>.conf` and its state directories); an ssh
host or a folder keeps everything on disk and is hidden until the next open.
Every kind's runs are forgotten in the usage store, so a project's other rows
lose theirs too.

Failures show in kitty's error window: an OS window or folder gone while the
picker was open, a missing ksession binary (install it with `make install`
in `~/.config/kitty/scripts/ksession-rs`), a restore or `ksession rm` that
fails, with its exit code and output, and in load mode a Session file kitty
cannot read or parse (with kitty's reason), one that opens no window, or tabs
kitty fails to start, or the OS window closing while the Session loads. A load
that fails leaves the OS window's tabs as they were.

### Direct bindings — window navigation & splits

Bare `ctrl+h/j/k/l` is intentionally **not** bound: those keys reach zsh
(`ctrl+l` clear, `ctrl+k` kill-line), fzf (`ctrl+j/k`) and nvim unchanged.
Pane focus lives on the Alt layer (held `s` / `l`) and the leader.

| Key | Action |
|---|---|
| `ctrl+shift+h` / `j` / `k` / `l` | Swap window left/down/up/right |
| `ctrl+shift+\` (i.e. `ctrl+\|`) | Vertical split |
| `ctrl+shift+-` | Horizontal split |
| `ctrl+shift+w` | Close window |
| `ctrl+shift+r` | Rotate split orientation |
| `ctrl+shift+z` | Toggle stack (zoom/unzoom) |

### Direct bindings — Alt layer (held `s` / `l` via keyd)

Same actions as above, reachable without Ctrl. `alt+n`/`alt+p` are left
unbound on purpose: nvim uses `<A-n>`/`<A-p>` (Snacks.words).

| Key | Action |
|---|---|
| `alt+h` / `j` / `k` / `l` | Focus neighbor left/down/up/right |
| `alt+shift+h` / `j` / `k` / `l` | Swap window left/down/up/right |
| `alt+\` | Vertical split |
| `alt+-` | Horizontal split |
| `alt+x` | Close window |
| `alt+z` | Toggle stack (zoom/unzoom) |
| `alt+[` / `alt+]` | Previous / next tab |
| `alt+1` … `alt+9` | Go to tab N (tab titles are prefixed `N:`) |
| `alt+0` | Go to last-visited tab (toggle between two tabs) |
| `alt+w` | Pick a pane by overlay label (`focus_visible_window`) |
| `alt+shift+w` | Swap current pane with a picked pane |
| `alt+shift+t` | Detach current pane into a new tab |
| `alt+shift+x` | Detach current pane into a chosen tab (`detach_window ask`) |

Layouts are `splits,stack` (`enabled_layouts`): `--location=vsplit/hsplit`
only works in `splits`, and `toggle_layout stack` only works when `stack` is
enabled.

Shadowed readline/zle bindings on these keys (now intercepted by kitty):
`alt+l` downcase-word, `alt+x` (unbound), `alt+-` negative digit argument,
`alt+\` delete-horizontal-space, `alt+]` character-search.

### Direct bindings — resize (held-modifier)

| Key | Action |
|---|---|
| `ctrl+alt+h` / `l` | Narrower / wider |
| `ctrl+alt+k` / `j` | Taller / shorter |
| `ctrl+alt+0` | Reset size |

### Direct bindings — tabs

| Key | Action |
|---|---|
| `ctrl+shift+t` | New tab in current cwd |
| `ctrl+shift+q` | Close tab |
| `ctrl+tab` | Next tab |
| `ctrl+shift+tab` | Previous tab |

### Direct bindings — prompt navigation & last command output

Require shell integration (enabled). Clearing the screen is plain `ctrl+l`
(zsh) again.

| Key | Action |
|---|---|
| `ctrl+shift+up` / `down` | Jump to previous / next shell prompt |
| `ctrl+shift+x` | Jump to next prompt (kitty default, no longer shadowed) |
| `ctrl+shift+f4` | Copy last command's output to clipboard |

### Scrollback (kitty-scrollback.nvim)

| Key | Action |
|---|---|
| `ctrl+shift+f1` | Browse full scrollback in nvim |
| `ctrl+shift+f2` | Browse last command's output in nvim |
| `ctrl+shift+right-click` on a prompt | Open that command's output in nvim |

### Copy mode (`scripts/copy-mode.sh`)

tmux-style: the window's scrollback + screen open in nvim on the same rows,
cursor on the terminal's cursor, hybrid line numbers in the gutter. Your
whole nvim config applies; the tabline and statusline stay and cover a row
each. Nothing is sent back to the window.

| Key | Action |
|---|---|
| `ctrl+shift+f3` / `ctrl+space > [` | Enter copy mode |
| `y…` (any yank to the clipboard) | Copy and leave; soft-wrapped rows are joined |
| `"ay…` (yank to a named register) | Yank and stay |
| `[[` / `]]` | Previous / next shell prompt |
| `q` / `Esc` (in Normal mode) | Leave |

The gutter takes columns the window used for text: rows wider than that
scroll sideways.

Images the window showed (kitty graphics protocol, e.g. `kitten icat`) are
shown too, each loaded when its rows are first drawn. This part relies on
kitty internals (`kittens/copy_mode_images.py`); if a kitty update breaks it,
the images are missing and the rest of copy mode is unaffected.

---

## Helper scripts (invoked by leader bindings)

Located in `~/.config/kitty/scripts/`.

- **`scrollback-viewer.sh`** — bound to `ctrl+space > v`. Opens the current
  window's **saved** scrollback (the `.ansi` dump captured by `ksession
  save`) in `less -R +G`. Resolves the window's `ksession_id` user var via
  `kitty @ ls`, finds the matching entry across `sessions/*.state/
  manifest.json` (newest generation wins), and errors gracefully if the
  window has no saved session or the dump is missing/empty. Needs `jq`;
  fzf not required.
- **`copy-mode.sh`** + **`copy-mode.lua`** — bound to `ctrl+shift+f3` and
  `ctrl+space > [`. kitty's `launch --stdin-source=@screen_scrollback
  --stdin-add-formatting --stdin-add-line-wrap-markers` pipes the window's
  rows to the script; it moves them to fd 3 and starts nvim, which sources
  `copy-mode.lua` to put them in a read-only buffer, colouring each row
  when it is first drawn. The text needs neither `jq`, `fzf` nor remote
  control. Images are not in what kitty pipes: nvim asks kitty for them with
  `kitten @ kitten kittens/copy_mode_images.py` (remote control), which
  writes their pixels to `/dev/shm` for nvim to hand to the overlay window.

---

## Kitty defaults (still active)

These are kitty's built-in bindings that this config does **not** override,
so they still work.

### Clipboard

| Key | Action |
|---|---|
| `ctrl+shift+c` | Copy to clipboard |
| `ctrl+shift+v` | Paste from clipboard |
| `ctrl+shift+s` | Paste from selection |
| `shift+insert` | Paste from selection |
| `ctrl+shift+o` | Pass selection to program |

### Scrolling (in the kitty pager / terminal)

| Key | Action |
|---|---|
| `ctrl+shift+page_up` | Scroll one page up |
| `ctrl+shift+page_down` | Scroll one page down |
| `ctrl+shift+home` | Scroll to top |
| `ctrl+shift+end` | Scroll to bottom |
| `ctrl+shift+g` | Show last command output |
| `ctrl+shift+/` | Search scrollback |

### Window / OS-window

| Key | Action |
|---|---|
| `ctrl+shift+enter` | New kitty window in current tab, current cwd (joins the active Workspace) |
| `ctrl+shift+n` | New OS window, current cwd (joins the active Workspace) |
| `ctrl+shift+]` / `[` | Next / previous window |
| `ctrl+shift+f` / `b` | Move window forward / backward |
| `` ctrl+shift+` `` | Move window to top |
| `ctrl+shift+1` … `9` / `0` | Focus 1st … 9th / 10th window (tabs are `alt+N`) |
| `ctrl+shift+F7` | Focus visible window (picker; also `alt+w`) |
| `ctrl+shift+F8` | Swap with window (picker; also `alt+shift+w`) |

### Tabs

| Key | Action |
|---|---|
| `ctrl+shift+right` / `left` | Next / previous tab |
| `ctrl+shift+.` / `,` | Move tab forward / backward |
| `ctrl+shift+alt+t` | Rename current tab |

### Font size

| Key | Action |
|---|---|
| `ctrl+shift+=` / `+` / `kp_add` | Font size +2 |
| `ctrl+shift+kp_subtract` | Font size −2 (see shadow note below) |
| `ctrl+shift+backspace` | Reset font size |

### Hints / picker

| Key | Action |
|---|---|
| `ctrl+shift+e` | Open URL with hints |
| `ctrl+shift+p` | Hints menu — path/line/word/hash/linenum/hyperlink, choose-files, choose-dir |

### Miscellaneous

| Key | Action |
|---|---|
| `ctrl+shift+F1` | Show kitty docs (overview) |
| `ctrl+shift+F2` | Edit config file |
| `ctrl+shift+F5` | Reload config file |
| `ctrl+shift+F6` | Show debug config |
| `ctrl+shift+F10` | Toggle maximized |
| `ctrl+shift+F11` | Toggle fullscreen |
| `ctrl+shift+u` | Unicode input |
| `ctrl+shift+escape` | Open kitty shell in new window |
| `ctrl+shift+a` | Background opacity submenu (`+0.1` / `−0.1` / `1` / default) |
| `ctrl+shift+delete` | Clear terminal (full reset) |

---

## Defaults shadowed by this config

| Key | What it used to do | What it does now |
|---|---|---|
| `ctrl+shift+F3` | kitty's built-in command palette | Copy mode (the Command palette is `ctrl+shift+;`) |
| `ctrl+shift+up` | Scroll one line up | Scroll to previous prompt |
| `ctrl+shift+down` | Scroll one line down | Scroll to next prompt |
| `ctrl+shift+h` | Show scrollback in pager (`less`) | Swap window left |
| `ctrl+shift+j` | Scroll line down | Swap window down |
| `ctrl+shift+k` | Scroll line up | Swap window up |
| `ctrl+shift+l` | Next layout | Swap window right |
| `ctrl+shift+r` | Start interactive resize | Rotate split orientation (use `ctrl+space > r` for resize) |
| `ctrl+shift+z` | Scroll to previous prompt | Toggle stack layout |
| `ctrl+shift+\` | (no default) | Vertical split |
| `ctrl+shift+-` (`minus`) | Font size −2 | Horizontal split (use `ctrl+shift+kp_subtract` to decrement font) |
| `ctrl+shift+t` | New tab | New tab in current cwd |
| `ctrl+shift+enter` | New window | New window in current cwd (joins the active Workspace) |
| `ctrl+shift+n` | New OS window | New OS window in current cwd (joins the active Workspace) |
| `ctrl+shift+q` | Close tab (same) | Close tab |

---

## Mental model

- **`hjkl` is always a direction; the held mod is the scope** (keyd):
  `a+hjkl` (Super) = COSMIC window, `s+hjkl` (Alt) = kitty split. Add `d`
  (Shift) to either to *move* instead of *focus*.
- **Bare `ctrl+hjkl` reaches the shell/nvim** — kitty does not intercept it.
- **`ctrl+shift+hjkl`** / **`alt+shift+hjkl`** = swap splits.
- **`alt+N`** = tab N (titles show the number); **`alt+0`** = last tab;
  **`alt+w`** = jump to any visible pane by label.
- **`ctrl+shift+up/down`** = walk shell prompts; **`ctrl+shift+f2`/`f4`** =
  last command's output in nvim / to clipboard.
- **`ctrl+alt+hjkl`** = resize splits (hold to repeat).
- **`ctrl+space` leader** = everything tab-related, command palette, pickers,
  and a mirror of split/window actions for when single-tap chords feel
  awkward. Driven by the launcher over the chord spec
  (`kittens/which_key_spec.py`): kitty matches each key; the Which-key popup
  of the available continuations shows from the turn after the press.
- **`ctrl+space > g`** = Workspaces: go to one or open a recipe (the
  Workspace picker, `g o`), create or save a Workspace recipe, flip, close,
  walk or jump between Workspaces, and the Sidebar. The tab bar and tab
  navigation stay inside the active Workspace.
- **`ctrl+space > ?`** (or `ctrl+shift+;`) opens the Command palette — a
  searchable list of every action kitty knows, even those without a
  keybinding, and every `ctrl+space` chord, the ones you run most on top.
- **`ctrl+space > f`** (or `ctrl+shift+i`) opens the Window picker — every
  window of this kitty across all Workspaces, the one you were in before on
  top; `Enter` goes there, switching Workspace if needed.
- **`ctrl+space > F`** opens the Tab picker — every tab of this kitty across
  all Workspaces, the one you were in before on top; `Enter` goes there,
  switching Workspace if needed.
- **`ctrl+space > a`** goes to the next Waiting agent — the next `blocked`,
  then `error` or `done`, Agent of this kitty after the window you are in,
  the longest wait first, wrapping at the end; pressed again it moves on;
  switching Workspace and OS window if needed; with none it opens the Agent
  picker.
- **`ctrl+space > A`** opens the Agent picker — every Agent of this kitty
  across all Workspaces with its state and how long it has been in it
  (`blocked 4m`), `blocked` ones on top; `Enter` goes there, switching
  Workspace if needed.
- **`ctrl+space > s`** opens the Session picker — this kitty's OS windows,
  the ksession Sessions not open in it, your ssh hosts and project folders;
  `Enter` goes to the OS window, restores the Session, or opens the host or
  folder as a new OS window.
