# perf_save_real_kitty_heavy benchmark

## What to build

Create `tests/perf_save_real_kitty_heavy.rs` — a real-binary save benchmark for the heavy scenario (5-6 tabs, 12-20 windows, 40-60 buffers, 2-3 tmux sessions, 4-6 nvim tab pages).

The test should:
1. Spawn a real kitty instance via KittySpawner
2. Set up a heavy workload matching the heavy scenario definition
3. Run 20 iterations (fewer than light/typical due to longer per-iteration time)
4. Collect per-component timing via span infrastructure
5. Report stats and assert p95 budget
6. Identify scaling bottlenecks relative to the light/typical results

This is the stress test — it should reveal whether save time scales linearly or worse with window/buffer count.

## Acceptance criteria

- [ ] `tests/perf_save_real_kitty_heavy.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty with 5-6 tabs, 12-20 windows
- [ ] Workload includes multiple nvim instances and 2+ tmux sessions
- [ ] Runs 20 iterations of the save path
- [ ] Reports per-component breakdown stats
- [ ] Includes p95 budget assertion (generous ceiling, ~1.5s expected)
- [ ] Gracefully skips if binaries unavailable
- [ ] Cleans up all spawned processes
- [ ] `cargo test --release --test perf_save_real_kitty_heavy -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — needs working save pipeline output
- #05 (Save path spans) — needs per-component spans to report breakdown
