# perf_restore_real_light benchmark

## What to build

Create `tests/perf_restore_real_light.rs` — a real-binary restore benchmark for the light scenario.

The test should:
1. Load the `light_001` fixture (or generate if missing)
2. For each iteration: spawn a new kitty with `--session <fixture>/conf/session.conf`
3. Start timer
4. Wait for all ready markers to appear (ready/nvim, ready/tmux as applicable)
5. Stop timer, collect per-component timing from trace
6. Clean up kitty instance
7. After 30 iterations, report stats and assert p95 budget

Use the ready marker infrastructure (`perf::ready::wait_for_all`). Follow patterns from `perf_restore_baseline.rs` but execute against a real kitty instance loading a real session file, not replaying fixture data in-memory.

## Acceptance criteria

- [ ] `tests/perf_restore_real_light.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty with `--session` pointing to fixture conf
- [ ] Waits for ready markers as completion signal
- [ ] Runs 30 iterations
- [ ] Reports per-component breakdown (kitty.launch, nvim.spawn, ready.wait, etc.)
- [ ] Includes p95 budget assertion (~300ms expected for light)
- [ ] Gracefully skips if kitty binary unavailable
- [ ] Cleans up between iterations (no process leaks)
- [ ] `cargo test --release --test perf_restore_real_light -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — fixture needs valid state/ for restore to work
- #10 (Restore path spans) — needs per-component spans for breakdown reporting
