# Distilled reference: Ghostty, libghostty, Zed, ZenTerm

What these codebases do to stay fast and memory-lean, and what this kitty config can take from them. Each document below cites the clone under `reference/` at file and line level (Ghostty `67dd25c`, ghostling `63842bf`, Zed `dae18d9`, ZenTerm `394d025`); claims that are not in the source are marked `[INFERENCE]`. The clones and how to refresh them: `docs/agents/reference-codebases.md`. The condensed rules these documents support are the "Architecture" section of the user's `RULES.md`, which every session already loads.

| Role | Document | Covers |
|---|---|---|
| Foundation primitives | [ghostty-terminal-core.md](ghostty-terminal-core.md) | Page memory, 8-byte cells, side tables, pools, scrollback bounds and compression, pins, the VT parser table, SIMD fast paths, invariant checks |
| Foundation primitives | [ghostty-threads-render-fonts.md](ghostty-threads-render-fonts.md) | Thread topology, fixed-size messages, mailboxes, lock scope, dirty tracking, PTY batching, GPU buffers, shared font grids, shaping cache |
| Foundation primitives | [libghostty-embedding.md](libghostty-embedding.md) | The C API as a thin shell over the app's core, opaque handles, caller allocators, result codes, additive ABI checked by the build, pulled render state, seams kitty does and does not offer |
| Integrated, fast app | [zed-gpui-runtime.md](zed-gpui-runtime.md) | Single-owner entity store, deferred effects, cancel-on-drop, scoped invalidation, per-frame arenas, two-frame reuse, bounded text caches, executors, keymap dispatch, seeded test scheduler |
| Integrated, fast app | [zed-text-data-structures.md](zed-text-data-structures.md) | SumTree, rope chunks with bitmaps, anchors, version vectors, patches, the display-map stage chain, time-budgeted reparse and wrap |
| Integrated, fast app | [zed-feature-integration.md](zed-feature-integration.md) | One store per concern, fakes, one protocol, background scan with snapshot handoff, burst merging, lazy startup, settings, persistence, terminal, search, fuzzy matching; Zed's picker compared with `crates/picker` |
| Features to build | [zenterm-architecture.md](zenterm-architecture.md) | The `TerminalSurface` seam, pane tree, hidden surfaces, the control socket, socket ownership by lock, zen-server, persistence, testing with budgets; each compared with this config |
| Features to build | [zenterm-features-for-kitty.md](zenterm-features-for-kitty.md) | 25 ZenTerm features, each with its status here and how to build it with kitty mechanisms, plus a ranked shortlist |

## Principles that recur across the codebases

A principle that more than one codebase arrived at on its own is the strongest signal. Section numbers point into the documents above (`core` = ghostty-terminal-core, `threads` = ghostty-threads-render-fonts, `embed` = libghostty-embedding, `gpui`, `text`, `integ` = zed-feature-integration, `zarch` = zenterm-architecture).

| Principle | Ghostty / libghostty | Zed | ZenTerm |
|---|---|---|---|
| Contiguous data, indices or offsets instead of pointers | core 1 | text 1, 16 | |
| Small hot record; rare data in side tables behind ids, id 0 needs no lookup | core 3 | text 9 | |
| The zero value means empty or default | core 2, embed 6 | | |
| The primitive has fixed capacity and returns a typed error; the owner decides growth | core 4 | gpui 11 | |
| Cached summaries let whole regions be skipped; flags may be wrongly set, never wrongly clear | core 5, threads 6 | text 4, 7 | |
| Readers get a snapshot or a copy, not a lock; copy under the lock, derive after | core 15, threads 5, embed 9 | text 2, integ 4 | |
| Stable identities instead of positions; generations expose reuse | core 9 | text 5 | zarch 5, 13 |
| Change is a pulled set of ranges passed down a chain of stages | embed 9 | text 10, 11, gpui 4 | zarch 2 |
| Drain everything ready, act once; deliver the first event at once, batch only a burst | threads 3, 8, core 11 | integ 5, 12 | zarch 10 |
| Small fixed-size messages on bounded queues; never block while holding the consumer's lock | threads 2, 4 | | zarch 4 |
| The interactive thread works within a millisecond-scale budget; the rest runs elsewhere | threads 5 | text 12, 13, gpui 12 | zarch 10 |
| Caches are bounded and keyed by content; misses are cached too | threads 11, 12 | gpui 8, 9 | |
| Idle costs nothing: no frame, no timer, no work when nothing changed or nothing is visible | threads 6, 7, 9 | gpui 7, 13 | zarch 3 |
| Shared expensive resources keyed by config, ref-counted, replaced instead of mutated | threads 10 | integ 8 | |
| Cancellation is dropping a handle; late results are checked against a version | | gpui 3, integ 11 | zarch 8 |
| Backends and options chosen at build or start-up time | threads 14, embed 10 | gpui 15 | |
| A public interface is a thin shell over the same core, grows only by addition, and the build checks it | embed 1, 5, 6, 7 | integ 3 | zarch 4, 6 |
| One enforced seam with deterministic fakes for every external effect | embed 10 | integ 2 | zarch 1, 12 |
| Correctness is code: debug-only invariant checkers, failure injection, fuzzing, shrunken capacities, budgets as tests | core 16, threads 15 | text 17, gpui 16 | zarch 12 |

## What this config can take from them

Suggestions collected from all eight documents, merged where several arrived at the same one. None is applied yet. Per `RULES.md`, an optimisation goes in with its measurement: time it before and after.

### Picker (`crates/picker`, `crates/kitty_picker`)

- Read every queued input event before refiltering and drawing (`event::poll(Duration::ZERO)` after `event::read` in `crates/kitty_picker/src/main.rs`), so a paste costs one filter and one frame. Raised by threads 3, gpui 13, integ 16.
- Keep the previous frame and rewrite only the lines that changed. Write each frame in one call from a reused buffer, wrapped in synchronized output (`CSI ?2026h`/`l`) as `scripts/kitty_workspaces/terminal.py` already does. Raised by core 5, threads 6, gpui 6.
- Compute row display widths once when the rows load, with an ASCII fast path. Raised by gpui, text 15, core 13.
- Cap the row file size, failing with an error that names the limit. Raised by gpui 11, core 14.
- Protocol: let an optional field be added without bumping the version, as libghostty does (embed 5, 6).
- Decide on purpose between Zed's scoring, where an uppercase letter in the query only lowers the score, and the current smart case, which rejects the row (integ 16).
- Do not adopt Zed's threaded, asynchronous matching. It exists for 100,000-path projects and would cost the startup time ADR-0001/0003 bought (integ 15, 16).

### Sidebar and Workspaces (`scripts/sidebar.py`, `scripts/kitty_workspaces/`)

- Skip the redraw when the new view equals the one on screen, instead of clearing with `CSI 2J` every time (threads 6, gpui 4).
- Push the first change of a burst immediately and merge only what follows, instead of always waiting out the 30 ms quiet period (threads 8, integ 12).
- Rewrite the input decoder as a small state machine with a capped pending buffer, and test that every way of splitting the input gives the same result (core 10, 14, 16).
- Snapshot pass: skip it when an activity counter has not moved, keep a counter per Workspace, dedupe pending work by Workspace name, and run it from the timer rather than inside a kitty callback (core 5, text 14, gpui 2, embed 8).
- Snapshot writes: cap the debounce at a maximum wait, add a schema number and never overwrite a newer one, restore before recording (zarch 8).
- Remote control: one call per pass rather than one per window (embed 5), and re-check a window id after any other `kitten @` call before acting on it (core 9).
- Enforce the `Transport` seam with a ruff import ban, after measuring how many diagnostics it produces (zarch 1).

### Tests

- Inject a failure at each step of the snapshot pass and check nothing is left half-written (threads 15, core 16).
- Seeded random-event tests with a fake clock for the change tracker; a reference-model test for the Picker's `State` (gpui 16, text 17).
- Make the row codec's limits injectable, so the "did not fit" path runs with a few rows, and pin the largest row message under the datagram limit (text 17, threads 2).
- Turn the timings recorded in the ADRs into failing budget tests, as ZenTerm does for memory and keystroke latency (zarch 12).
- Record the kitty internals that `kitty_float` and ADR-0003 depend on, such as the arguments of `fast_data_types.spawn`, and check them in a test so a kitty upgrade fails there first (embed 7).

### kitty.conf

- `listen_on unix:/tmp/kitty` (`kitty.conf:2197`) puts the control socket in shared `/tmp`, as `/tmp/kitty-<pid>` with mode `srwxrwxr-x` under umask 0002; only the user's group membership keeps others out. A path under `$XDG_RUNTIME_DIR` is private to the user (features §14, Limits).
- `scrollback_lines 20000` (`kitty.conf:422`) bounds scrollback by lines only; `scrollback_pager_history_size` adds a cap in megabytes (core 7).
- The Leader chord's kept mode (`scripts/leader_chord/chord_code.py`) is keyed by a stamp of the mtime and size of the Chord spec and the files loaded beside it; a content hash survives touches and checkouts (gpui 8).

### Features from ZenTerm, ranked

From [zenterm-features-for-kitty.md](zenterm-features-for-kitty.md#ranked-shortlist-what-to-build-next), which also gives each one's kitty mechanism and cost. Each open item has a pre-PRD brief for a grilling session under `.scratch/<feature>/BRIEF.md`, newer than the reference documents where they disagree:

1. Agent state in the tab bar and Sidebar, with next-waiting-agent and an Agent picker. Built: kitty 0.51.1 tracks each agent's state itself through OSC 7501 program status, and omp and Claude Code report it, so nothing is polled and no hook is needed (`.scratch/archive/agent-state/`).
2. nvim navigator on `alt+hjkl` via `map --when-focus-on var:IS_NVIM`, with no process per key press (`.scratch/nvim-navigator/`).
3. The per-tab Drawer (already designed in the PRD), then Scratch on the float host.
4. Tool floats defined in one table, with an opt-in lifetime per tool (`persist: none|dir|window`) (`.scratch/tool-floats/`).
5. A `kw` CLI over remote control, with waits pushed as events from the watcher (`.scratch/kw-cli/`).
6. Worktrees in the Workspace picker (`.scratch/worktree-workspaces/`).
7. One theme state file shared by kitty, the Picker and nvim, replacing the hard-coded One Dark in `scripts/pickers/theme.py` (`.scratch/theme-state-file/`).
8. The git branch on Sidebar rows: built, as Repo status (ADR-0005).

From Ghostty: reopening a recently closed tab, after its `undo` of a close (`.scratch/undo-close-tab/`).
