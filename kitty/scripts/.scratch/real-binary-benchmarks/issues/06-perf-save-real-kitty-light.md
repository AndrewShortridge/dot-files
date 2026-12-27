# perf_save_real_kitty_light benchmark

## What to build

Create `tests/perf_save_real_kitty_light.rs` — a real-binary save benchmark for the light scenario (1-2 tabs, 2-4 windows, 4-8 buffers).

The test should:
1. Spawn a real kitty instance via KittySpawner
2. Set up a light workload (use `light_001` fixture or build fresh state)
3. Run 30 save iterations against the live kitty instance
4. Collect per-component timing via span infrastructure (kitty.ls_session, nvim.mksession, tmux.capture, conf.render, fs.write)
5. Report stats (min, mean, p50, p95, p99, max)
6. Assert p95 budget threshold (establish after initial data, start with a generous ceiling)

Follow the pattern established by `perf_save_budget.rs` and `perf_nvim_capture_budget.rs`. Mark with `#[ignore]` to avoid running in normal test suite. Gracefully skip if kitty/kitten unavailable.

## Acceptance criteria

- [ ] `tests/perf_save_real_kitty_light.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty, not a mock server
- [ ] Runs 30 iterations of the save path
- [ ] Reports per-component breakdown stats
- [ ] Includes p95 budget assertion (threshold can be generous initially)
- [ ] Gracefully skips if kitty binary unavailable
- [ ] Cleans up spawned processes on completion and on failure
- [ ] `cargo test --release --test perf_save_real_kitty_light -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — needs working save pipeline output
- #05 (Save path spans) — needs per-component spans to report breakdown
