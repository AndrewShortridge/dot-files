# perf_save_real_kitty_typical benchmark

## What to build

Create `tests/perf_save_real_kitty_typical.rs` — a real-binary save benchmark for the typical scenario (3-4 tabs, 6-10 windows, 15-25 buffers, 1-2 tmux sessions).

The test should:
1. Spawn a real kitty instance via KittySpawner
2. Set up a typical workload with nvim instances and tmux sessions
3. Run 30 save iterations against the live kitty instance
4. Collect per-component timing via span infrastructure
5. Report stats and assert p95 budget

Follow the same pattern as perf_save_real_kitty_light but with increased complexity. The typical scenario is the most representative of daily usage.

## Acceptance criteria

- [ ] `tests/perf_save_real_kitty_typical.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty with 3-4 tabs, 6-10 windows
- [ ] Workload includes at least 1 nvim instance and 1 tmux session
- [ ] Runs 30 iterations of the save path
- [ ] Reports per-component breakdown stats including nvim.mksession and tmux.capture
- [ ] Includes p95 budget assertion
- [ ] Gracefully skips if kitty/nvim/tmux binaries unavailable
- [ ] Cleans up all spawned processes
- [ ] `cargo test --release --test perf_save_real_kitty_typical -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — needs working save pipeline output
- #05 (Save path spans) — needs per-component spans to report breakdown
