# ZenTerm features, and how to build each in this kitty config

A catalogue of ZenTerm's user-facing features, each set against what this kitty config already has and how the rest could be custom-built with kitty 0.51.1's own mechanisms (the version the ADRs measure against). Sources: the clone's `README.md`, `docs/` (config references, release notes, the control, navigator and theme protocols, the design system, architecture), `specs/`, and `Sources/` where behaviour needed confirming; zen-navigator.nvim and zen-theme.nvim are known only through the protocol docs in the clone. Upstream: `reference/zen-term` at `394d025` (2026-12-08). Vocabulary follows `CONTEXT.md`: Workspace, Workspace recipe, Workspace snapshot, Sidebar, Drawer, Tab drawer, Picker, Picker source, Command palette, Target window, Leader chord, Chord spec, Resumable program, Main kitty.

Corrected on 2026-12-09 against kitty 0.51.1 and the code, while writing the pre-PRD briefs for the shortlisted features: kitty implements OSC 7501 program status itself (§16), several kitty behaviours once marked `[INFERENCE]` are now checked, Repo status is built (§7), and line references are current. Each shortlisted feature has a brief under `.scratch/<feature>/BRIEF.md` that goes further than its section here; where the two disagree, the brief is newer. Updated on 2026-12-22: Agent state and attention is built (§16).

Each section has five parts. **ZenTerm** says what the feature does, with evidence. **Here** gives its status in this repo: *built*, *partial*, *missing* or *not applicable*, citing a file in this repo for every built part. **Build** names the kitty mechanisms. **Cost** covers process count, polling or events, and main-thread time. **Limits** says what kitty cannot do. Claims about kitty that were only checked by finding the name in the installed bundle (`~/.local/kitty.app/lib/kitty-extensions/python-lib.bypy.frozen`), and not exercised, are marked `[INFERENCE]`.

## kitty building blocks this document reuses

| Block | Already used here | Cost it carries |
|---|---|---|
| Global watcher (`watcher` in kitty.conf): `on_load`, `on_tab_bar_dirty`, `on_focus_change`, `on_cwd_change`, `on_cmd_startstop`, `on_close`, `on_quit`, `on_set_user_var` | `kitty.conf:2282-2291`, `scripts/kitty_workspaces_watcher.py:93-197` | Runs in kitty's process on its main thread, driven by events. A slow handler stalls kitty (ADR-0002 measured 15-20 ms for an in-process `ls`). |
| `on_title_change`, `on_color_scheme_preference_change`, `on_program_status_change` watcher events | not used | Same as above. Checked in 0.51.1: `on_title_change` passes `title` and `from_child`. `on_color_scheme_preference_change` fires once per window with `is_dark` and `via_escape_code` whenever a window's default background changes (`Boss.default_bg_changed_for`), not only when the desktop switches. `on_program_status_change` fires on each OSC 7501 report (§16). |
| Program status (OSC 7501): `kitty.program_status`, `program_status` in `kitten @ ls`, `{tab.program_status}` in tab title templates | not used | kitty parses the reports, answers the support query, clears stale states and marks the tab bar dirty itself. No process of ours (§16). |
| Direct remote-control socket client (kitty's `ESC P @kitty-cmd` wire) | `scripts/kitty_remote/client.py:1-18` | One socket round trip. A `kitten @` process costs about 31 ms to start (ADR-0001). |
| Nudge channel: an abstract unix datagram socket per kitty pid | `scripts/kitty_workspaces/nudge.py:1-29` | One non-blocking `sendto`. When nobody listens it costs one refused datagram (`nudge.py:5-7`). |
| Float host: an overlay that kitty lays out as a box over the tab area | `scripts/kitty_float/host.py:1-47`, `scripts/kitty_float/protocol.py:1-20` | Relies on kitty internals and raises `KittyInternalsMissing` when one changes. One float per tab. |
| Starting a window's program without forking kitty | ADR-0003, ADR-0004, `scripts/kitty_float/spawn.py` | Saves the 15-25 ms that kitty's fork costs per window (ADR-0003). |
| `kitten quick-access-terminal` per `--instance-group`, with a private tmux backend | `scripts/kitty_drawer/kitty_window.py:4,67`, `scripts/kitty_drawer/tmux_backend.py:1-30` | One kitty process per shown Drawer, plus one tmux server. |
| `launch --type=os-window-dock` / `tab-dock` | `scripts/kitty_workspaces/adapter.py:45` (Sidebar); `tab-dock` is only planned (`.scratch/workspaces-drawer/PRD.md`, Tab drawer) | One window each. |
| User vars (OSC 1337 `SetUserVar`) | the Picker's reply (`crates/picker/src/protocol.rs:6-9`), the float box request (`kitty_float/protocol.py:3-5`) | One escape sequence. No process and no round trip. |
| `map --when-focus-on <match>` | not used | No cost. Documented in kitty's bundled `mapping.html`, with an nvim example. One condition per key: the last mapping in kitty.conf wins. |
| Tab title template fields `{bell_symbol}{activity_symbol}`, `{custom}` from `tab_bar.py`, `{tab.last_focused_progress_percent}` (OSC 9;4), `{tab.program_status}` (OSC 7501) | `kitty.conf:1737,1812`, `tab_bar.py:1-44`; progress and program status are not used | Computed per tab-bar redraw, in-process. |
| `notify_on_cmd_finish`, `kitten notify` (OSC 99) | not set | kitty raises the notification itself, with no process of ours. |

Two cost rules recur below. First, anything on a key press must stay off kitty's fork and off a `kitten @` process when it sits on the 16 ms first-frame path (ADR-0001, ADR-0003). Second, kitty has no subscribe or long-poll API, so every "tell me when" feature is a watcher pushing over a nudge-style socket, never a client polling `ls`.

---

## 1. Tiling panes and directional focus

**ZenTerm.** Split right or down, and move between panes by direction rather than by order (`reference/zen-term/README.md:54-55`). Defaults: `split_vertical=cmd+d`, `nav_*=cmd+opt+arrow`, `prev_pane`/`next_pane` cycling with wrap, and `resize_*` (`reference/zen-term/docs/config/config:449-464`). Dragging a pane gap resizes it (`docs/release-notes/v1.9.0.md`). `nav_left` past the leftmost pane focuses the docked sidebar (`docs/config/config:455`; `docs/nvim-navigator-protocol.md:52-53`).

**Here: built**, except for the Sidebar edge. Layouts are `splits,stack` (`kitty.conf:1262`). Focus is `alt+h/j/k/l` → `neighboring_window` (`kitty.conf:3707-3710`). Resize is `ctrl+alt+h/j/k/l` (`kitty.conf:3200-3204`). The Leader chord gives splits, swaps and an interactive resize (`kittens/which_key_spec.py:91-98`, `KEYBINDS.md:167-176`). Pane labels use `focus_visible_window` (`kitty.conf:3737`).

**Build (Sidebar edge).** Map `alt+h` to a no-UI kitten that runs `neighboring_window left` and, when focus did not move, does what `g f` does (focus the Sidebar). It runs in kitty's process, as `scripts/workspace_kitten.py` does for the Workspace keys.

**Cost.** None beyond one in-process call. **Limits.** kitty's neighbour search does reach an OS-window dock that can take focus. The Sidebar is out of its reach only because it is launched with `--dock-skip-focus` (`scripts/kitty_workspaces/adapter.py:48`), so either the kitten decides or that flag goes. Brief: `.scratch/nvim-navigator/BRIEF.md`.

## 2. Focus Mode, Fill Screen, pane cycling

**ZenTerm.** `toggle_focus_mode` makes one pane or drawer fill the window. `fill_screen` maximizes without a macOS Space. A drawer toggle while zoomed zooms that drawer (`docs/config/config:479-480`; `docs/release-notes/v1.11.0.md`; `docs/architecture.md:569-575`).

**Here: built.** Stack-layout zoom is on `alt+z` / `ctrl+shift+z` (`kitty.conf:3303,3718`) and on `ctrl+space m` (`KEYBINDS.md:174`). The active tab shows `⧉N` while stacked (`kitty.conf:1812`). kitty's own maximize and fullscreen defaults cover Fill Screen (`KEYBINDS.md:693-705`). While stacked, `alt+h/l` already moves to the previous or next window in creation order and the tab stays zoomed; Ghostty's `split-preserve-zoom = navigation` (`reference/ghostty/src/config/Config.zig:1085-1099`) differs in moving by position, which the nvim navigator brief takes up.

**Limits.** Drawers here are separate kitty instances or docks, so zooming never hides them. That is the opposite of ZenTerm's rule, and harmless.

## 3. Drawers (bottom and right, per tab)

**ZenTerm.** Each tab has two drawers, bottom and right, each running its own shell and resizable from the keyboard (`README.md:56-57`). Sizes are fractions with a ceiling (`docs/config/config:143-152`). A Workspace recipe can start a command in each (`docs/config/workspaces:52-57`). A hidden drawer is detached from its view rather than hidden, because a 0x0 view resizes its PTY to zero columns and crashes TUIs (`docs/architecture.md:411-412`). A hidden drawer's toolbar button shows a dot while its shell is busy (`docs/config/config:112-120`; `docs/release-notes/v1.3.0.md`).

**Here: partial.** The global Drawer is built. It is a bottom-edge `quick-access-terminal` on the Leader chord `d` (`kittens/which_key_spec.py:193-199`, `scripts/drawer.py`). Hiding it closes it while the private tmux backend keeps its processes (`scripts/kitty_drawer/toggle.py:1-15`, `scripts/kitty_drawer/tmux_backend.py:1-8`). Its look is set in `quick-access-terminal.conf`. The per-Workspace Drawer and the Tab drawer are designed but not built (`.scratch/workspaces-drawer/issues/06-per-workspace-drawer.md`, `07-tab-drawer-tmux-backend.md`, PRD stories 32-36). The identity a Tab drawer needs is already built: Lasting tab ids (`scripts/kitty_workspaces/lasting_tab_ids.py:1-20`). There is no right drawer.

**Build.** A no-UI kitten toggles `launch --type=tab-dock` (bottom or right) running `TmuxBackend.attach_argv` keyed by `<edge>-<lasting tab id>`, and marks the window with `--var kitty_drawer=<edge>` and `--var ksession_skip=1` (the PRD's Tab drawer decision). Hiding closes the dock window and tmux keeps the shell. This sidesteps ZenTerm's zero-column PTY trap by construction, because no client means no resize. `on_close` of a tab's last window calls the backend's `reap_orphans` (planned in `scripts/kitty_drawer/ports.py:25`). For the busy dot, `tmux list-panes -F '#{pane_current_command}'` is a poll, so prefer the shell's `on_cmd_startstop`. That only arrives while the dock is shown, so the dot is limited to "something was started and not finished when you hid it".

**Cost.** A hidden Tab drawer is a shell inside the shared tmux server, with no kitty window. A shown one is one kitty window plus one tmux client. Toggling stays off kitty's fork if the dock's launch goes through ADR-0004's `posix_spawn` path. **Limits.** tmux sits between kitty and the program: a second VT parse, kitty graphics and keyboard-protocol features filtered by tmux, and scrollback owned by tmux. The PRD keeps the backend behind `DrawerBackend` so a custom engine can replace it (`.scratch/workspaces-drawer/issues/08-custom-drawer-backend.md`).

## 4. Scratch (a per-tab float shell)

**ZenTerm.** On `cmd+;`, a blank login shell in a card over the tab. Dismissing it keeps it running. `exit` ends it. Each tab gets its own, and it closes with its tab (`docs/config/config:297-304`; `docs/release-notes/v0.9.0.md`).

**Here: missing.** The global Drawer is the nearest thing (§3).

**Build.** Scratch is a Tab drawer shown through the float host instead of a dock: `kitty_float` `open_placed` with a fixed box, running `tmux -L <drawer server> new-session -A -s scratch-<lasting tab id>`. It toggles under its own float Kind, so its key closes it (`scripts/kitty_float/host.py:31-36`).

**Cost.** Same as a Tab drawer. **Limits.** One float per tab (`host.py:31-34`), so Scratch and an open Picker displace each other.

## 5. Tool floats

**ZenTerm.** Any command named in the config becomes a card over your work, on a chord you pick (`README.md:58-60,153-158`). A `float =` line has `title`, `command`, `key`, `dir`, `git` (open only inside a repo), `width`/`height` (fraction, default 0.85) and `persist`. The persist values are `none` (fresh every open), `dir` (one instance per repo root, re-anchored by discarding and respawning) and `window` (one instance for the window) (`docs/config/config:289-361`; `Sources/ZenTerm/Features/ToolFloats/ToolFloat.swift:15-24`). The `key:` is the single source of truth for both the chord and the palette row (`config:291-295`). Panes under an open float fade toward their background (`docs/design-system.md:205-209`). Tool floats get no `$ZEN_*` environment (`docs/control-protocol.md:45`).

**Here: partial.** The float machinery is built and used by the Which-key popup and every Picker (`scripts/kitty_float/host.py`, `scripts/leader_chord/popup.py`, `scripts/picker_kitten.py`), with Kinds that make a key toggle its own float (`host.py:31-36`). There is no tool float, and the Workspaces PRD lists tool floats as out of scope (`.scratch/workspaces-drawer/PRD.md:192`). Because a tab holds one float, opening the Leader chord, a Picker or the Command palette over a tool float closes it. Brief: `.scratch/tool-floats/BRIEF.md`.

**Build.**
- **Definition.** One typed table (a `tools` module beside the Chord spec) generates both the Leader chord leaves and the Command palette rows, mirroring ZenTerm's single-source `key:`. A `tool` Kind per entry makes its key a toggle.
- **`persist:none`.** `open_placed` with the box from `width`/`height`. The no-fork float spawn (`kitty_float/spawn.py:19-20`) does not change to the window's directory, so the tool would start in kitty's own; the session-window start path in the same file does. kitty's `PATH` also lacks `~/miniconda3/bin`, where lazygit and yazi live, so the tool's path is resolved before launch.
- **`persist:dir` / `window`.** A reopen is an attach to a session in the Drawer's tmux server. Keep one session per tool id, as ZenTerm does: a reopen in another anchor kills the session and starts a new one (`config:327-330`), which bounds memory by construction. Only the backend module may mention tmux (`.scratch/workspaces-drawer/PRD.md:157`), and its `attach_argv` takes no command (`scripts/kitty_drawer/ports.py:28-30`), so the backend interface gains one. The anchor is the Target window's repository, found by `repo_files.locate` (`scripts/kitty_workspaces/repo_files.py:125-146`), which Repo status already uses, from the cwd that `on_cwd_change` reports (`scripts/kitty_workspaces_watcher.py:149-156`). `git:true` refuses when there is none.
- **Veil.** `launch --color` already restyles one overlay (`scripts/pickers/theme.py:9-13`). Dimming the panes underneath would need `kitten @ set-colors` on each and a restore afterwards. Skip it.

**Cost.** `none`: one window and a cold start of the tool (lazygit's own start dominates). `dir`/`window`: one resident tool process per tool id, plus a tmux client while shown. **Limits.** kitty cannot hide an overlay (ADR-0001, Considered Options), so "warm" means the process lives on in tmux and a reopen redraws through a new client. Images inside a tool float do not get through at all with the Drawer's tmux as configured, because `allow-passthrough` is off; it can be turned on per pane. `[INFERENCE]` Reparenting a live window parked in a hidden tab into the float box would avoid tmux, but kitty overlays belong to their parent's window group and moving them needs internals the float host does not touch today.

## 6. Workspaces (a folder plus a layout)

**ZenTerm.** A deliberate, hand-curated list. ZenTerm never scans directories (`docs/config/workspaces:1-6`). Each `[Title]` section has `path`, `tab` lines with `main`/`right`/`bottom` commands, one `focus`, `env` injected into every pane, and `carry` (§9) (`docs/config/workspaces:26-61`). Several Workspaces live in one window, each with its own tabs (`docs/release-notes/v1.5.0.md`). Opening one that is already open goes to it (`docs/control-protocol.md:215-219`). A rename lasts for the session only (`control-protocol.md:248-252`).

**Here: built, and ahead on recovery.** Workspaces are kitty native sessions in the main OS window. They open from Workspace recipes (`.kitty-session` files), are never discovered by scanning (`.scratch/workspaces-drawer/PRD.md`, Glossary), and are kept in Workspace order with Workspace recency (`CONTEXT.md:29-55`; `KEYBINDS.md:223-266`). Ad-hoc Workspaces and the save-recipe prompt exist (`KEYBINDS.md:196-199`). Workspace snapshots resume every Workspace after an exit or a crash, with Resumable programs and coding agents resuming their conversation (ADR-0002; `resumable-programs.json`). ZenTerm only gained relaunch restore in v1.14 through a resident server (`docs/release-notes/v1.14.0.md`). Rename is excluded on purpose (`CONTEXT.md:30`).

**Gaps and build.** Per-Workspace `env` maps to `launch --env K=V` lines in the recipe `[INFERENCE: kitty session files accept launch options]`. Per-tab drawer commands need the Tab drawer (§3). A recipe could then carry a `launch --type=tab-dock …` line, if session files accept the dock type `[INFERENCE]`. **Cost.** None at runtime. Recipes load one tab per tick (ADR-0004).

## 7. Sidebar

**ZenTerm.** It lists the window's Workspaces with their branch, worktrees nested under them, remote hosts, and an Agents section. A helper's commands nest under the agent that started them, and a dot marks an agent waiting on you or finished (`README.md:128-140`; `docs/architecture.md:501-520`). It takes the keyboard: arrows, Return, Esc (`docs/release-notes/v1.5.0.md`). A peek shows a collapsed sidebar over the panes without taking focus (`docs/config/config:413-416,475`; `docs/release-notes/v1.13.0.md`). A branch switch in a pane must reach it (`docs/release-notes/v1.6.0.md`, Fixed).

**Here: partial.** The Sidebar is built as a left `os-window-dock` (`scripts/kitty_workspaces/adapter.py:45`). Rows are `▸2+scratch-api 3` (marker, number, Ad-hoc `+`, name, tab count; `scripts/kitty_workspaces/sidebar_view.py:1-17`), pushed once per burst over the nudge channel with no polling (`scripts/kitty_workspaces/sidebar_push.py:1-21`). It has its own keys after `g f` (`KEYBINDS.md:268-297`). Each Workspace with a Workspace repo has a Repo status line: branch or commit, a linked-worktree glyph, any operation in progress and an uncommitted-changes mark (ADR-0005; `KEYBINDS.md:277-290`; `.scratch/archive/sidebar-repo-status/PRD.md`). There is no worktree nesting, no Agents section and no peek.

**Build.**
- **Branch.** Built, as Repo status (above). It reads `HEAD` and the repository's files without a git process, and runs `git status` in the background only for the uncommitted-changes mark (ADR-0005).
- **Agents section.** Rows from §16's per-window agent state, pushed on the same channel.
- **Peek.** Not applicable. A dock cannot appear over panes without a relayout. The Workspace picker (`g o`) already covers "glance and jump".

**Cost.** See ADR-0005 for Repo status. **Limits.** A branch switch made by a program that is not a shell command (an IDE, for example) shows only at the next re-read: a directory change, a command end, a focus change or an nvim save.

## 8. Workspace picker

**ZenTerm.** It has three groups: open in this window, open elsewhere, configured. Worktrees are listed under their Workspace, and each row shows its branch with staged, modified and untracked counts (`docs/release-notes/v1.3.0.md`, `v1.5.0.md`). Remote hosts come last (`v1.10.0.md`). Rows lead with a process chip in the Workspaces tint (`docs/design-system.md:257`).

**Here: built**, without git details. The Workspace picker (`scripts/pickers/workspaces.py`; `KEYBINDS.md:391-419`) is ranked by Workspace recency. The Session picker lists OS windows, ksession Sessions, ssh hosts and project folders (`scripts/pickers/sessions.py`, `scripts/pickers/ssh_hosts.py`; `CONTEXT.md:25-27`).

**Build.** Branch would come from the Repo status store, read in-process when rows are built, but that store exists only while a Sidebar is shown (`scripts/kitty_workspaces/workspace_repos.py:28-38`) and the Workspace picker does not read it yet. For change counts, the row file is written once per open (`crates/picker/src/protocol.rs:1-11`; there is no row update), so counts must already be known. Compute them in a background process after each command end (one `git status --porcelain=v2 -z` per repo, time-limited as ZenTerm limits git reads to 30 s, `docs/architecture.md:1224-1227`), and cache the result for the launcher to read.

**Cost.** One `git status` per repo per finished command, off kitty's thread. The Picker's open path only reads a cache. **Limits.** Counts can be one command stale.

## 9. Worktrees

**ZenTerm.** Create a worktree with `⌥⏎` over a picker or Sidebar row, and remove one with `⌘⇧⌫` (`docs/config/config:427-432`). Worktrees live at `~/.zenterm/worktrees/<repo-slug>-<digest>/<branch-slug>`, and git is the whole registry (`docs/architecture.md:1112-1117`). Branch and folder are claimed rather than checked, with an ordered rollback (`architecture.md:1130-1137`). `carry` copies named ignored files (`.env`, `node_modules`) into a new worktree with APFS clones, and refuses tracked files and paths that leave the Workspace (`docs/config/workspaces:62-95`; `architecture.md:1150-1174`). The removal confirm lists uncommitted and untracked files and commits no branch holds (`architecture.md:1176-1191`). A worktree removed outside ZenTerm is marked, never auto-closed (`architecture.md:1195-1204`). It is scriptable through `worktree.list/create/remove` (`docs/control-protocol.md:607-663`).

**Here: missing as a feature.** Worktrees are already used by hand under `~/.config/kitty-worktrees/`, in folders named after the branch without its `issue/NN-` prefix (branch `issue/10-delete-rows-from-a-picker` lives in `delete-rows-from-a-picker`). Brief: `.scratch/worktree-workspaces/BRIEF.md`.

**Build.**
- **Rows.** The Workspace picker gains child rows per recipe whose path is a repo. Reading `<common-dir>/worktrees/*/{gitdir,HEAD,locked}` took about 0.33 ms for 12 worktrees; one `git worktree list --porcelain -z` took a median of 5.5 ms, so the file read belongs on the open path. No cache of either exists yet.
- **Create.** A Picker key over a row, but the Picker protocol has only run, delete and error replies, so this needs a new protocol version, and the Picker binary drops any key with a modifier other than `ctrl` or `shift` (`crates/kitty_picker/src/main.rs:252-255,268`), so `alt+Enter` does not reach it today. A prompt overlay (`scripts/kitty_workspaces/prompt_overlay.py`) asks for the branch. Then run `git branch --no-track -- <b> <base>`, `mkdir` the folder (no parents, so it is a claim), and `git worktree add <dir> <b>`, rolling back in ZenTerm's order on failure. A Workspace named `<workspace>.<branch-slug>` fits the Workspace name alphabet only within 64 characters, and a `/` in the branch must be mapped (`scripts/kitty_workspaces/domain.py:17`). It opens with the parent's recipe rewritten: saved recipes put `--cwd=` on every `launch` line, and hand-written ones may use a `cd` line. Workspace recipes open through kitty's own `goto_session` (`scripts/kitty_workspaces/adapter.py:104-105`), which forks per window; ADR-0004's one-tab-per-tick load covers only the Session picker's load mode.
- **Carry.** `cp -pR --reflink=auto` per entry. On btrfs/xfs that is a clone. `/home` here is ext4, where it is a full copy, so show the size first: the disk is near full.
- **Remove.** `git status --porcelain=v2 --untracked-files=all -z` plus a lost-commit count go into a confirm overlay, then the Workspace closes and `git worktree remove --force` runs. Reusing `ctrl+d` for it would clash with the Picker staying open after a delete.

**Cost.** git processes only on explicit actions, all off kitty's main thread and time-limited. **Limits.** None from kitty. This is plain process work behind a Picker.

## 10. Command palette

**ZenTerm.** It lists every action by group with its current shortcut, filters as you type, and follows a rebind live (`README.md:62-64,116-120`). Typing got cheaper by not rebuilding rows per character (`docs/release-notes/v0.5.0.md`), and the palette opens in half the time (`v1.12.0.md`). A "New Tool Float" form in the palette writes the config line (`docs/config/config:304-305`).

**Here: built, and measured.** A Rust binary draws it in about 2 ms against 84-150 ms for a kitty Python kitten (ADR-0001). It starts without kitty's fork (ADR-0003), has a warmed Command table (`scripts/picker_warmup_watcher.py:1-12`), frecency ranking (`.scratch/archive/command-palette/issues/03-frecency-keys-and-leader-cutover.md`), and live keymap rows (`CONTEXT.md:17-19,67-69`). Code: `crates/picker`, `crates/kitty_picker`, `scripts/pickers/commands.py`.

**Build.** Only the tool-float rows (§5) remain, generated from the same table.

## 11. One action, one shortcut

**ZenTerm.** Every action has exactly one shortcut. `keybind = action=none` hands the chord back to the program. A line that takes a default's chord raises a notice with Accept/Revert, and chords the menu owns are refused (`docs/config/config:362-403,516-560`).

**Here: partial.** The Leader chord has one source, the Chord spec (`CONTEXT.md:71-73`; `kittens/which_key_spec.py:1-10`). Direct `map` lines (57 of them) and the shadowed-defaults list are kept by hand (`KEYBINDS.md:746-767`).

**Build.** Add a test that parses `kitty.conf` `map` lines and the Chord spec and fails when one key sequence is bound twice, or when a binding shadows a kitty default that is not listed in `KEYBINDS.md`. **Cost.** None at runtime.

## 12. Scroll mode and Find

**ZenTerm.** `⌘⇧S` gives vim motions with counts, `v`/`V`/`y`, and `{`/`}` to prompts, over the live buffer. The cursor stays on its text while output arrives (`docs/config/config:578-640`; `docs/release-notes/v0.10.0.md`). `⌘F` turns the pane header into a find field over the whole scrollback, seeded from the selection, with wrap-around stepping, returning to where you were on close (`config:641-688`; `docs/architecture.md:923-953`).

**Here: built differently.** Copy mode opens the scrollback plus screen in nvim on the same rows, with hybrid numbers, `[[`/`]]` prompt jumps and images (`scripts/copy-mode.sh`, `scripts/copy-mode.lua`, `kittens/copy_mode_images.py`; `KEYBINDS.md:619-640`). kitty-scrollback.nvim covers the full scrollback and the last command output (`kitty.conf:2834,3018-3022`). Find is nvim's `/` inside either.

**Build (selection-seeded find).** A map that launches copy mode with the selection as an initial `/` search. kitty's `launch` can pass the selection to the script `[INFERENCE: @selection placeholder]`.

**Cost.** An nvim start per entry. **Limits.** Copy mode is a snapshot ("Nothing is sent back to the window", `KEYBINDS.md:624`). kitty has no in-terminal cursor mode that follows live output.

## 13. Screen utilities and background completion

**ZenTerm.** `write_screen_file` writes the screen to a file and types its path, copies it or opens it (`docs/config/config:718-725`). `paste_selection` and `clear_screen` exist. A long command finishing in a background tab raises a card, because OSC 133 `COMMAND_FINISHED` crossed a threshold (`docs/architecture.md:544-547`). Hovering a tab shows its focused pane's cwd (`docs/release-notes/v1.5.2.md`).

**Here: partial.** Prompt jumps and copying the last output are built (`KEYBINDS.md:600-609`). The tab title shows a remote cwd (`tab_bar.py:29-42`). `notify_on_cmd_finish` is not set (no such line in `kitty.conf`).

**Build.** Add one line, `notify_on_cmd_finish invisible 10.0 notify`: kitty itself notifies when a command over 10 s ends in a window you cannot see. For `write_screen_file`, use `launch --type=background --stdin-source=@screen_scrollback` running a script that writes to `$XDG_RUNTIME_DIR` and sends the path back with `kitten @ send-text --match id:$KITTY_WINDOW_ID`.

**Cost.** Completion costs no process of ours. The screen file costs one script process per press.

## 14. Control protocol and CLI

**ZenTerm.** One `AF_UNIX` socket per instance carries newline-delimited JSON. Lines are capped at 64 KiB and idle connections close after 30 s (`docs/control-protocol.md:7-21`). The socket is `0600` and checks the peer's uid (`:23-34`). Every pane gets `$ZEN_CONTROL_SOCK` and `$ZEN_PANE`, so a command with no target acts on its caller (`:36-59,129-133`). Anything opened lands behind the current view unless `focus` is passed (`:135-141`). A close that would end running work is `refused`, with `details` of what `force` would stop (`:87-110`). Commands cover workspaces, tabs, panes, worktrees, `action`, `awake.*` and `ssh.askpass` (`:143-722`). `zen <noun> <verb>` has exit codes 0/1/2/3, plus 4/5/6 for waits (`:723-780`).

**Here: partial.** kitty's remote control is enabled: `allow_remote_control socket-only` and `listen_on unix:/tmp/kitty` (`kitty.conf:2167,2197`). A direct wire client (`scripts/kitty_remote/client.py`) and an in-memory fake (`scripts/kitty_remote/fake_kitty.py`, which answers only the first request) exist. kitty already supplies the caller identity: `$KITTY_WINDOW_ID` plays `$ZEN_PANE` and `$KITTY_LISTEN_ON` plays `$ZEN_CONTROL_SOCK`. It also has most verbs: `ls`, `launch --keep-focus` (opens behind), `launch --wait-for-child-to-exit` (holds the connection until the program exits and returns its exit code or signal), `send-text --bracketed-paste`, `send-key`, `get-text --extent last_cmd_output|all`, `signal-child`, `close-window`, `focus-window`, `set-user-vars`, `action`. Missing are ZenTerm's semantics on top: refusal unless `--force`, names and parents, and waits on anything but a program's exit. Brief: `.scratch/kw-cli/BRIEF.md`.

**Build.** A small `kw` CLI. Rust in `crates/` gives about 2 ms starts, like the Picker; `python3 -I -S` gives about 12 ms (ADR-0001). It speaks kitty's wire through the same framing as `kitty_remote/client.py`:
- **Refusal.** Before `close-window`/`close-tab`, read `ls` for the target's `foreground_processes`. Anything but the shell is `refused` unless `--force`.
- **Waits without polling.** The global watcher sends each event for window N (command start/stop with its exit status, title, program status change, close) as one datagram to `\0kw-<uid>-<kitty pid>-w<N>`, exactly the nudge pattern (`nudge.py:25-29`). `kw wait N` binds that address and blocks. kitty pays one refused `sendto` when nobody waits.
- **Exit status.** `on_cmd_startstop` carries `is_start`, `cmdline` and, on a stop, `exit_status` as an int (`Window.handle_cmd_end`; handled here at `scripts/kitty_workspaces_watcher.py:159-169`). It fires only when shell integration recorded the command's start, so a program launched straight into a window sends no stop event; `launch --wait-for-child-to-exit` covers that case.

**Cost.** One CLI process per call. Waits block in the client, never in kitty. **Limits.** kitty's socket accepts any process of the user, and with `socket-only` a `remote_control_password` does not restrict it. `listen_on unix:/tmp/kitty` creates `/tmp/kitty-<pid>` with mode `srwxrwxr-x` under umask 0002; the group `andrew` has no other members, so today only the user can connect, but that rests on the group. `unix:${XDG_RUNTIME_DIR}/kitty` gets ZenTerm's 0700-folder property for free.

## 15. Agent orchestration (`pane.run`, `send`, `wait`)

**ZenTerm.** `pane.run` starts a command or a helper agent in a pane, records the caller as its parent, and opens it hidden as a float when the caller is an agent. Children close with their parent. A `name` addresses the pane and `replace` restarts it (`docs/control-protocol.md:376-417`). A `task` is pasted once the program's first OSC 7501 report says it is ready (`:419-437`). The parent hears `stopped`/`blocked`/`resumed`/`exited` notes, pasted in an envelope `<zen from="34 review" reply="…">` (`:444-472,362-367`). `pane.send` is queued while the person has unsent text at the agent's prompt (`:331-361`). `pane.wait` and `children any|all` answer with a reason, an exit code, the last 40 lines and an output file of the last 2,000 lines. The 64 most recent exits are kept (`:536-605`).

**Here: missing.** The agent programs are already named once, in the Resumable programs table (`resumable-programs.json`: `claude`; `pi`/`opi`/`omp`).

**Build** on `kw` (§14):
- **Run.** `launch --type=tab --keep-focus --cwd=<caller cwd> --var kw_parent=$KITTY_WINDOW_ID --var kw_name=<name>`. Not `--add-to-session=<workspace>.runs`: every kitty session name is read as a Workspace (`scripts/kitty_workspaces/kitty_snapshot.py:60-66`, `scripts/kitty_workspaces/kitty_read.py:145-151`), so a `.runs` session would appear in the Sidebar and the Workspace picker and get a Workspace snapshot. Keep run tabs in the caller's Workspace instead, marked by a user var that `tab_bar_filter` (`kitty.conf:1619`) hides on, with `ksession_skip=1` keeping them out of ksession. The Agent picker (§16) reveals them.
- **Close with the parent.** The watcher's `on_close` closes windows whose `kw_parent` names the closed window, in-process.
- **Output file.** A `kw-exec` wrapper runs the command, keeps `$?`, writes `get-text --extent all` for its own window into `$XDG_RUNTIME_DIR/kw/`, keeps the newest 64, then exits.
- **Notes to the parent.** On a child's state change (§16) or exit, the watcher pastes the envelope with `send-text --bracketed-paste` plus Enter into the parent's window.
- **Skill.** A `SKILL.md` teaching agents `kw run|wait|read|send`, as ZenTerm ships `Sources/AgentSetup/Claude/SKILL.md` (§17).

**Cost.** One kitty window per run (forked by kitty unless launched in-process through ADR-0004's spawn swap). Waits and notes are event-driven. **Limits.** A watcher sees no keystrokes, so ZenTerm's "hold the send while the person is typing" rule (`control-protocol.md:338-353`) cannot be copied. Refuse while the agent is `blocked` instead. kitty also cannot keep a hidden window that is not in a tab.

## 16. Agent state and attention

**ZenTerm.** An agent is working, waiting (blocked or a turn end) or idle. A program's own OSC 7501 report outranks everything (`docs/architecture.md:415-418`; `Sources/TerminalKit/TerminalSurface.swift:66-80`: `idle`, `working`, `done`, `blocked(permission|question|auth)`, `failed`). ZenTerm patches libghostty to answer the 7501 support query, because "Claude Code sends 7501 only to a terminal that answers its query" (`architecture.md:118-121`). Without a report, typed rules read the title and OSC 9;4 progress. A title-flicker fall is held briefly, and "no match falls back to idle, never blocked" (`architecture.md:419-436`). Attention is latched per surface with a `seen` flag that means on screen, not focused (`:437-453`). A tab dot shows blocked over done over working (`:534-538`). Banners fire only when the app is in the background (`:457-460`; `docs/config/config:208-233`). `next_waiting_agent` (`⌘⇧A`) and an agent picker (`⌘⇧O`) jump to agents (`docs/release-notes/v1.5.1.md`, `v1.10.0.md`). Colours: working yellow, done blue, blocked red, whatever the accent (`docs/design-system.md:22-24`).

**Here: built, on kitty's own records.** kitty 0.51.1 implements OSC 7501 itself (`kitty.program_status`): it parses each report into program status records kept per window, keyed by the report's `id`, with the states `idle`, `working`, `done`, `blocked` and `error` and the kinds `permission`, `question` and `auth`, and ranks a window's records blocked, error, done, working, idle, the latest report winning a tie (`ProgramStatus.most_urgent`). It answers the support query, so programs that wait for an answer report. It exposes the records as `program_status` in `kitten @ ls`, as `{tab.program_status}` in tab title templates and through the `on_program_status_change` watcher event. On every change, its own clears included, it calls the watchers and marks the tab bar dirty; an identical report changes nothing and calls no one. It drops `idle`, `working` and `blocked` when a new shell prompt starts (shell integration) or a program run with `launch --hold` exits, `done` and `error` when the window gains focus or takes a non-modifier key press, and every record on a full reset. A window's own program that exits clears nothing: the window closes (`on_close`) with no program status change. Each rule this rests on is pinned in a private kitty (`scripts/tests/workspaces/test_live_program_status.py`).

Both coding agents report with no setup, each as one root record, with no progress and no record dropped mid-turn. omp 19.8.6: `working`, then `done`; `blocked` while its ask tool or a permission prompt waits; no record at rest once its `done` is Seen (`.scratch/archive/agent-state/issues/02-omp-reports-through-a-turn.md`; `scripts/tests/workspaces/test_live_omp_turns.py`). Claude Code 2.1.354: `idle` at start, `working`, then `done`, which it holds at rest; `blocked` with `kind=permission` at a Bash permission prompt and at its folder trust dialog, so a Claude started in a new folder is a Waiting agent until the dialog is answered (`issues/03-claude-code-reports-through-a-turn.md` there; `test_live_claude_turns.py`).

What is built on those records (PRD: `.scratch/archive/agent-state/PRD.md`; brief beside it; ADR-0006):

- **Tab bar.** `{tab.program_status}` right after the index in both tab title templates: kitty's glyph for the most urgent state among the tab's windows, its count, and a working Agent's progress. Inactive tabs colour it by state; the active tab keeps its own foreground (`kitty.conf:1737-1764,1843-1850`).
- **Agent table.** One derived table per kitty, fed only by `on_program_status_change` and dropped per window on `on_close` (`scripts/kitty_workspaces_watcher.py:214-227`; `scripts/kitty_workspaces_agents.py:94`). It holds each window's most urgent record, the time its state was entered and the id of its notification, in a process-wide store that a reload of kitty's config keeps (`:209`).
- **State fold, waiting order, walk.** Pure functions over Agent entries: the most urgent state and the number of entries in it (`scripts/kitty_workspaces/agent_state.py:73`); `blocked` oldest first, then `error` and `done` together, then working, then idle; the next Waiting agent after the Target window, never the Target window itself (`scripts/kitty_workspaces/waiting_order.py:47,52`).
- **Sidebar mark.** One mark per Workspace row, left of the tab count: the state's glyph, then the count when it is more than one; blocked and error red, working yellow, done blue, idle nothing; the name is cut before the mark is. It travels in row message version 4, and a Sidebar that reads kitty itself folds the same mark from `ls` (`scripts/kitty_workspaces/row_codec.py:36`, `sidebar_push.py`, `sidebar_view.py:95-100`, `terminal.py:74-77`, `kitty_snapshot.py:96-99`).
- **Next waiting agent** (`ctrl+space > a`). Goes to the next Waiting agent in the waiting order after the window it is pressed in, across Workspaces and OS windows, in kitty's process; with no other Waiting agent it opens the Agent picker (`scripts/pickers/next_waiting_agent.py:80,99`; `kittens/which_key_spec.py:181-190`; `KEYBINDS.md:585`).
- **Agent picker** (`ctrl+space > A`). Every Agent with its state word, how long it has been in it, and its Workspace, in the waiting order; the footer gives a blocked Agent's kind, then its message, app, window and directory. A window running a coding agent from the Resumable programs' rules and holding no record is listed `idle`, last, found from the window's foreground process when the Picker opens (`scripts/pickers/agents.py:129,190,320`; `scripts/kitty_workspaces/resumable_programs.py:99`; `KEYBINDS.md:529`).
- **Waiting notification.** A window that becomes `blocked`, `error` or `done` while its OS window is not focused raises one desktop notification through kitty's notification manager, under the application name `kitty agent state`. A click goes to the Agent through the Window picker's go-to port; it is withdrawn when the window stops waiting or closes (`scripts/kitty_workspaces/waiting_notification.py:88,171`; `scripts/pickers/windows.py:384`).
- **The agents' own notifications** are dropped by two `filter_notification` rules: omp's by its application name, Claude Code's by its empty application name and its `Claude Code` title (`kitty.conf:2318-2337`).

**Build.** What the PRD left out remains: Agents of a Drawer or another kitty in the Main kitty's Sidebar, Agent picker and Next waiting agent (a push between watchers, added as more Agent entries; it waits on the Workspaces PRD's issues 06 and 07); theme roles for the state colours, which are ANSI slots until §20 and §21 land; Keep Awake reading the Agent table (§22); and marks for a program that does not report, which gets none: hooks, title rules and OSC 9;4 progress were the plan once written here, and ADR-0006 records why it was rejected.

**Cost.** No polling, no hook process, and nothing forks kitty. The watcher's work per report is a dictionary update and, on a change of state, a time stamp and at most one notification call. A report that changes no state sends no row message. Next waiting agent starts no process, and the Agent picker's first frame is held to the 16 ms key-press budget by a live trace test (`scripts/tests/picker/test_live_agent_picker.py`). **Limits.** Accepted in ADR-0006 and listed in its Consequences: Seen is kitty's rule (focus gained or a key pressed in the window), not ZenTerm's "on screen"; an Agent that dies mid-turn leaves no mark; closing a window loses its unseen mark; nothing is kept across a restart. Each kitty stands alone, so a Drawer's Agents show only in the Drawer. The rule for Claude Code's notifications stops matching if Claude starts sending an application name.

## 17. Agent setup (`zen setup claude|pi`)

**ZenTerm.** Installs a zen skill plus a `SessionStart` hook into the agent's config, and removes them with `--remove`. Shipped digests tell a user edit from an old copy (`README.md:39-44`; `Sources/AgentSetup/ClaudeSetup.swift:3-104`). The hook says nothing outside a live pane, and tells a helper who its parent is and how to report back (`Sources/AgentSetup/Claude/zenterm-context.sh:1-41`).

**Here: missing.** **Build.** `kw setup claude|omp` writes the skill and hooks from files kept in this repo, using the same "exit 0 unless the socket answers" guard. **Cost.** One hook process per agent session start.

## 18. Agent work (spec, not shipped)

**ZenTerm.** It plans to show an agent's pull requests, test runs, builds, dev servers and links under it (`specs/agent-work.md:1-5`). Pull requests come from one `gh api graphql` call per repo, polled every 2 minutes and at once when a window comes forward (`:43-45`). Links are capped at 20 per pane (`:55`). A server is Ready when a port listens (`:31`). The first observation after launch is a baseline and never toasts (`:35`).

**Here: missing.** **Build** after §15/§16: `kw work link|pr` stores items on the caller's window as a user var, and a background process outside kitty runs the `gh` poll and pushes results to the watcher over the nudge channel. **Cost.** A network poll every 2 minutes, kept out of kitty. **Limits.** Low priority until §16 exists.

## 19. nvim navigator (one motion across nvim splits and panes)

**ZenTerm.** Opt-in `ctrl+hjkl → nav_*` plus zen-navigator.nvim. nvim runs `wincmd` and, at its edge, sends `{"cmd":"focus","dir":…,"pane":$ZEN_PANE}` over a persistent socket, "with no per-keystroke process spawn" (`docs/nvim-navigator-protocol.md:32-62`). `setvim` with `hold:true` flags the pane as nvim so the terminal passes the keys through. The flag clears when the connection reaches EOF, however nvim dies (`:64-101`; `Sources/ZenTerm/Core/Control/NavRegistry.swift`). The latched form caused the v1.3.0 bug where `Ctrl-hjkl` stopped working after nvim crashed (`docs/release-notes/v1.3.0.md`). The config admits the cost: it takes `⌃L` and `⌃K` from the shell (`docs/config/config:570-576`).

**Here: missing.** Pane focus is `alt+h/j/k/l` (`kitty.conf:3707-3710`). Bare `ctrl+hjkl` is deliberately unbound so zsh, fzf and nvim keep them (`KEYBINDS.md:577-579`), and `alt+n`/`alt+p` are left to nvim (`KEYBINDS.md:592-593`). nvim already runs vim-tmux-navigator on `ctrl+h/j/k/l` (`~/.config/nvim/lua/andrew/plugins/init.lua:26-28`). Brief: `.scratch/nvim-navigator/BRIEF.md`.

**Build.**
- **kitty side, no code.** Keep `map alt+h neighboring_window left` and add `map --when-focus-on var:IS_NVIM alt+h` with no action, which passes the key to nvim in a window flagged as nvim. kitty's bundled `mapping.html` documents this form with an nvim example.
- **nvim side** (a Lua module shipped from this repo and loaded by the nvim config, as `scripts/repo-status-nvim-hook.lua` is, `~/.config/nvim/init.lua:23-29`). On `VimEnter`/`VimResume`, write `ESC ] 1337 ; SetUserVar=IS_NVIM=<base64> BEL` to the terminal. On `VimLeave`/`VimSuspend`, clear it. `<A-h>` runs `wincmd h`, and if the window number did not change, asks kitty for its neighbour. Either through one `vim.fn.sockconnect('pipe', <path in $KITTY_LISTEN_ON>)` channel opened lazily, writing kitty's RC frame for `action neighboring_window left` (framing as `scripts/kitty_remote/client.py:7-12`), or by setting and clearing a second user var in one write that the global watcher acts on, as the Repo status nvim hook signals kitty. The user var needs no socket path, works over plain ssh, and reaches a kitty that listens on an abstract socket, as the Drawer's does. Either way, no `kitten @` (about 31 ms) per crossing.
- **Stale-flag backstop.** In the global watcher, clear `IS_NVIM` on the `on_cmd_startstop` stop event for that window (the shell's prompt came back, so nvim is gone). This is kitty's equivalent of ZenTerm's EOF hold, with no extra connection.
- **Leftmost pane → Sidebar.** Compose with §1.

**Cost.** No process per key on either side. **Limits.** It works only where shell integration reports the prompt (it is enabled, `kitty.conf:2399`). An nvim started straight from a launch with no shell around it relies on `VimLeave` alone. ksession saves every user var it does not own (`scripts/ksession-rs/src/conf/mod.rs:127-135`), so `IS_NVIM` would be saved into ksession Sessions and could come back stuck after a restore; Workspace snapshots save no such var (`scripts/kitty_workspaces/snapshot_writer.py:10-12`). nvim inside the Drawer's tmux cannot set kitty user vars, because passthrough is off there.

## 20. Themes, and nvim recolouring with the terminal

**ZenTerm.** It bundles 66 themes and accepts a user theme file. A theme colours the whole app, and `accent-color` picks any palette slot (`README.md:71-72`; `docs/config/config:14-43`). It publishes `theme.json` (name, dark, `nvimColorscheme`, background, foreground, cursor, selection, accent, the 16 ANSI colours) at launch and on every change. The write is atomic, and readers must watch the directory, not the file, because the inode is replaced (`docs/nvim-theme-protocol.md:13-57`). The Neovim mapping lives in the theme file as `nvim-colorscheme`, a key the colour parser ignores (`:59-73`). The plugin sets `background` from `dark` and applies through `pcall` (`:75-89`).

**Here: partial.** The kitty theme is `include current-theme.conf` (One Dark; `kitty.conf:3750`, inside the `kitten themes` markers at 3748-3751). `current-theme.conf` carries a hand edit (`color5` and `color13` are `#c678dd`) that kitty's built-in One Dark lacks. The Picker's colours are hard-coded One Dark constants, and switching kitty's theme does not restyle the Picker (`scripts/pickers/theme.py:1-13`); `scripts/tests/picker/test_live_picker.py:223-231` pins that. Brief: `.scratch/theme-state-file/BRIEF.md`.

**Build.** A theme Command runs `kitten themes`, then writes `$XDG_STATE_HOME/kitty/theme.json` atomically. `kitten themes` does more than rewrite `current-theme.conf`: it comments out every colour set in `kitty.conf` (`cursor`, `cursor_text_color`, `cursor_trail_color`, the two border colours and the tab-bar colours after the theme include) and writes `kitty.conf.bak`, so the tuned tab bar is lost on the first switch unless those settings move. Take the payload from a small table mapping theme name → `nvimColorscheme`, and the colours from what kitty applied, read in kitty's process, not by parsing `current-theme.conf`: automatic theme files (`*-theme.auto.conf`), when present, override it. Use the same file in three places:
- nvim watches the directory with `vim.uv.new_fs_event`.
- The Picker launcher runs in kitty's process and shares module state with the watchers (`scripts/picker_warmup_watcher.py`), so it takes the colours from memory for its `launch --color` slots, with no file read on the open path.
- The which-key box and Sidebar styles read it as well.

kitty's `on_color_scheme_preference_change` event (checked, see the building blocks) can drive the light/dark switch. COSMIC reports the preference through the desktop portal. The event follows any change of a window's background, so it needs a guard against reacting to its own theme switch.

**Cost.** Event-driven (inotify), one small file. **Limits.** None from kitty.

## 21. Design system

**ZenTerm.** Every colour resolves from roles, never literals (`docs/design-system.md:9-35`). Agent states have their own roles (working yellow, done blue, blocked red) that "never borrow" other roles (`:22-32`). Accent is rare and listed exhaustively (`:61-75`). There are four ink weights, "no fifth" (`:37-48`), one state ladder for every row (`:113-133`), and motion and space as tokens (`:152-241`). A dot means state, not unread (`specs/agent-work.md:18`).

**Here: partial, implicit.** The Picker's tokens are named after the nvim highlight groups they copy (`scripts/pickers/theme.py:21-30`). The Sidebar has a `LineStyle` enum (`scripts/kitty_workspaces/sidebar_view.py:83-92`); its escape codes are in `scripts/kitty_workspaces/terminal.py:50-67`. The Which-key popup's frame is palette slot 4 (`crates/kitty_picker/src/which_key.rs`, `pen`), which matches the active border only under One Dark.

**Build.** One Python module of semantic roles (`accent`, `muted`, `faint`, `working`, `done`, `blocked`) resolved from `theme.json` (§20) to palette slots. The Sidebar, which-key, `tab_bar.py` and the Picker's `launch --color` slots all consume it. Agent states map to ANSI 3/4/1, as ZenTerm does. **Cost.** None at runtime.

## 22. Keep Awake

**ZenTerm.** Holds the Mac awake until turned off, for a set time, or until the working agents finish (plus a grace period), with a battery stop. A pane can take its own hold with `zen awake on` (`README.md:84-85`; `docs/config/config:235-257`; `docs/control-protocol.md:676-709`). One power assertion covers every hold. "Until agents finish" counts working agents plus panes a `zen wait` is pending on, and the battery is read on change notifications, never polled (`docs/architecture.md:1233-1255`).

**Here: missing.** **Build.** The watcher holds one `systemd-inhibit --what=idle:sleep --mode=block --why=… sleep infinity` background process while any hold is on, and kills it when the last hold ends. "Until agents finish" has no working count to reuse: the agent state PRD builds none and leaves Keep Awake out of scope, and its State fold gives only the most urgent state and the number of entries in it. Keep Awake would read the watcher's Agent table instead (ADR-0006's derived table, §16), holding while any Agent's state is `working` and starting the grace timer when the last one leaves it; the table changes only on kitty's `on_program_status_change` and `on_close`, so nothing polls. **Cost.** One sleeping process while held. **Limits.** Whether COSMIC honours a logind idle inhibitor is `[INFERENCE]`. Battery stop is skipped (UPower D-Bus).

## 23. Programs that survive the terminal (zen-server)

**ZenTerm.** Since v1.14, shells, drawers and Scratch run in ZenTerm Server and keep running when the app quits. The layout reopens, and after a reboot each pane starts a login shell in its last folder (`docs/release-notes/v1.14.0.md`). The client keeps one framed connection, with reattach on drop (`docs/architecture.md:1278-1306`). Machines extends this across SSH (`specs/machines.md:1-40`).

**Here: built differently.** Workspace snapshots restore layout, directories and Resumable programs after an exit, crash or logout (ADR-0002; `CONTEXT.md:45-63`). ksession covers deeper captures (scrollback dumps, nvim; `KEYBINDS.md:189-194,648-654`). Only the Drawer's processes outlive their window (`scripts/kitty_drawer/tmux_backend.py:1-8`).

**Build.** Not recommended. Running every pane under the tmux backend would add a second VT layer to every window and break kitty-native features (graphics, keyboard protocol, shell-integration marks) for a gain that Resumable programs already give the programs that matter. **Cost if done anyway:** one tmux client per window.

## 24. Remote hosts and Machines

**ZenTerm.** `ssh-host` entries in the sidebar and picker. A host's panes share one ssh login, and askpass prompts go over the control socket (`docs/config/config:187-205`; `docs/release-notes/v1.7.0.md`; `docs/control-protocol.md:711-722`). Machines will replace hosts with per-machine servers (`specs/machines.md:7-37`).

**Here: partial.** The Session picker lists concrete ssh `Host` aliases (`scripts/pickers/ssh_hosts.py:1-18`). kitty's ssh kitten is configured (`ssh.conf`). The tab title shows a remote cwd (`tab_bar.py:29`). A remote-cwd mockup exists (`.scratch/archive/ssh-remote-cwd/mockup.html`).

**Build.** A Workspace recipe per host whose tabs run `kitten ssh <host>` (the kitten shares connections `[INFERENCE: ssh kitten default]`). **Limits.** Machines (remote Workspaces mirrored live) is not applicable: kitty has no remote session server.

## 25. Odds and ends

- **Cursor shaders** (`docs/config/config:74-84`). Built differently with kitty's `cursor_trail` (`kitty.conf:364-409`). ZenTerm notes a shader redraws the whole surface every frame (`config:80-83`). kitty's trail costs only while the cursor moves `[INFERENCE]`.
- **Translucency** (`config:86-93`). kitty's `background_opacity` (used in `quick-access-terminal.conf`).
- **Pane headers** (process chip, folder, buttons; `docs/design-system.md:259`). Not applicable: kitty draws no per-window title bar. The closest is the tab title, `tab_bar.py`.
- **Menu bar, auto-update, Export Diagnostics, Report an Issue, VoiceOver, microphone access** (`docs/config/config:259-287`; release notes v0.2.0, v0.3.1, v0.7.0, v1.10.0). Not applicable: these are app-shell concerns of a macOS app.

---

## Ranked shortlist: what to build next

1. **Agent state in the tab bar and Sidebar, with next-waiting-agent and an Agent picker (§16).** Built, on kitty's own OSC 7501 program status records (ADR-0006), with a waiting notification as well. It is the foundation for §15, §18 and §22. PRD: `.scratch/archive/agent-state/PRD.md`.
2. **nvim navigator on `alt+hjkl` (§19).** About two kitty.conf lines per direction and a small Lua module. No process per key; the watcher's prompt-return event backs up a stale flag, and ksession must not save it. Brief: `.scratch/nvim-navigator/BRIEF.md`.
3. **Tab drawer, then Scratch on the float host (§3, §4).** Already designed in the PRD, with Lasting tab ids and the Drawer backend built. It adds per-tab throwaway shells that survive hiding.
4. **Tool floats from one table (§5).** Reuses the float host and the Drawer backend. Lazygit or btop over the work on a Leader chord, with `persist:dir` warmth bounded to one instance per tool. Brief: `.scratch/tool-floats/BRIEF.md`.
5. **`kw` CLI with event-pushed waits (§14, §15).** Lets an agent run tests or a dev server in a hidden run tab and wait on it, without polling kitty. The exit status is confirmed (`on_cmd_startstop`'s `exit_status`, and `launch --wait-for-child-to-exit`). Brief: `.scratch/kw-cli/BRIEF.md`.
6. **Worktrees in the Workspace picker (§9).** Formalises a workflow already done by hand in `~/.config/kitty-worktrees/`. Plain git behind a Picker key, a carry that is a full copy on this ext4 disk, and a confirm that lists what removal loses. Brief: `.scratch/worktree-workspaces/BRIEF.md`.
7. **Theme state file shared by kitty, the Picker and nvim (§20, §21).** Removes the hard-coded One Dark in `scripts/pickers/theme.py` and gives every surface one set of semantic roles. It is the base the agent-state colours in item 1 need. Brief: `.scratch/theme-state-file/BRIEF.md`.
8. **Branch on Sidebar rows (§7).** Built, as Repo status (ADR-0005), with worktree, operation and uncommitted-changes marks as well.

Not from ZenTerm, but briefed alongside: reopening a recently closed tab, after Ghostty's `undo` of a close (`reference/ghostty/src/config/Config.zig:2740-2759`; macOS only there). Brief: `.scratch/undo-close-tab/BRIEF.md`.
