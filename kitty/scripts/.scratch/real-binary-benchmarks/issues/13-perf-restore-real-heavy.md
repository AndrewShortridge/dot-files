# perf_restore_real_heavy benchmark

## What to build

Create `tests/perf_restore_real_heavy.rs` — a real-binary restore benchmark for the heavy scenario (5-6 tabs, 12-20 windows, multiple nvim instances + tmux sessions).

The test should:
1. Load the `heavy_001` fixture (generate at runtime if not cached)
2. For each iteration: spawn kitty with the fixture's session.conf
3. Wait for all ready markers (6+ nvim instances, 2-3 tmux sessions)
4. Collect per-component timing
5. After 20 iterations (fewer due to ~2s per iteration), report stats and assert p95 budget

This is the restore stress test — it should reveal whether ready-marker wait time scales linearly with window count or if there are serialization bottlenecks in nvim/tmux startup.

## Acceptance criteria

- [ ] `tests/perf_restore_real_heavy.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty with heavy_001 session.conf
- [ ] Waits for ready markers from all nvim/tmux instances
- [ ] Runs 20 iterations
- [ ] Reports per-component breakdown
- [ ] Includes p95 budget assertion (~2s expected)
- [ ] Handles timeout gracefully (reports timeout rate)
- [ ] Gracefully skips if binaries unavailable
- [ ] Cleans up between iterations
- [ ] `cargo test --release --test perf_restore_real_heavy -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — fixture needs valid state/
- #10 (Restore path spans) — needs per-component spans
