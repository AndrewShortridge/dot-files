# perf_restore_real_typical benchmark

## What to build

Create `tests/perf_restore_real_typical.rs` — a real-binary restore benchmark for the typical scenario (3-4 tabs, 6-10 windows, nvim + tmux).

The test should:
1. Load the `typical_001` fixture (or generate if missing)
2. For each iteration: spawn kitty with the fixture's session.conf
3. Wait for all ready markers (multiple nvim instances + tmux sessions)
4. Collect per-component timing
5. After 30 iterations, report stats and assert p95 budget

The typical scenario is the most representative of daily usage and should reveal whether nvim sourcing or tmux restoration dominates restore time.

## Acceptance criteria

- [ ] `tests/perf_restore_real_typical.rs` exists with `#[tokio::test]` + `#[ignore]`
- [ ] Spawns real kitty with typical_001 session.conf
- [ ] Waits for ready markers from multiple nvim instances and tmux sessions
- [ ] Runs 30 iterations
- [ ] Reports per-component breakdown including nvim.source_session and tmux.restore
- [ ] Includes p95 budget assertion (~800ms expected)
- [ ] Gracefully skips if binaries unavailable
- [ ] Cleans up between iterations
- [ ] `cargo test --release --test perf_restore_real_typical -- --ignored --nocapture` runs successfully

## Blocked by

- #02 (Populate state directories) — fixture needs valid state/
- #10 (Restore path spans) — needs per-component spans
