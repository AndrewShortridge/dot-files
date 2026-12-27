# Instrument restore path with per-component spans

## What to build

The restore path currently has `restore.dispatch` and `restore.sweep_orphans` spans but lacks the per-component breakdown needed by PRD 05 benchmarks. Add the following spans:

- `kitty.launch` — time from kitty process spawn to RC socket ready
- `nvim.spawn` — time to launch nvim in a kitty window
- `nvim.source_session` — time for nvim to source its mksession script (VimEnter to ready marker)
- `tmux.spawn` — time to launch tmux new-session
- `tmux.restore` — time to execute restore.sh and recreate session structure
- `ready.wait` — time spent polling for all ready markers to appear

Use the existing `perf::span!()` macro. The ready marker infrastructure already exists (`perf::ready::wait_for_all`) — wrap it with a span. For nvim/tmux spawning, instrument the restore.sh execution and the ksession-restore.lua sourcing.

## Acceptance criteria

- [ ] `kitty.launch` span appears in restore trace output
- [ ] `nvim.spawn` span appears per nvim window restored
- [ ] `nvim.source_session` span appears per nvim window restored
- [ ] `tmux.spawn` span appears per tmux session restored
- [ ] `tmux.restore` span appears per tmux session restored
- [ ] `ready.wait` span wraps the marker polling phase
- [ ] Existing `perf_restore_baseline.rs` tests still pass
- [ ] `perf_restore_ready_marker_smoke.rs` still passes
- [ ] No measurable overhead when perf is disabled

## Blocked by

None - can start immediately
