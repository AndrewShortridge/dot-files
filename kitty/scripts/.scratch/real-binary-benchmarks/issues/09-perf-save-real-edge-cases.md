# perf_save_real_edge_cases benchmark

## What to build

Create `tests/perf_save_real_edge_cases.rs` with 5 benchmark functions that exercise failure modes and non-happy-path scenarios against real binaries:

1. **bench_dirty_nvim_buffers** — nvim has unsaved changes. Verify save completes (degraded or full capture). Measure time impact vs clean nvim.

2. **bench_dead_tmux_panes** — tmux pane where the process has exited. Verify save doesn't fail entirely. Measure handling time.

3. **bench_nvim_crash_during_capture** — kill nvim process mid-save. Verify other windows still save successfully. Measure partial save completion and error propagation.

4. **bench_mixed_degraded_state** — some windows successful, some failed. Verify successful windows commit, degradations are reported. Measure overall save time with mixed state.

5. **bench_tmux_session_disappears** — delete tmux session during capture. Verify graceful error handling and crash safety.

Use KittySpawner to set up state, then inject failures (kill processes, modify buffers, destroy sessions) before/during save. Leverage existing degradation handling (Program::BareShell fallback, exit code 2, stderr warnings).

## Acceptance criteria

- [ ] `tests/perf_save_real_edge_cases.rs` exists with 5 `#[tokio::test]` + `#[ignore]` functions
- [ ] Each benchmark spawns real kitty + relevant programs
- [ ] Dirty nvim test uses `launch_nvim_dirty` or equivalent
- [ ] Crash test actually kills a process mid-save (not just before)
- [ ] Each test reports timing metrics (wall clock, component breakdown where applicable)
- [ ] Tests verify save doesn't panic/abort — degradation is graceful
- [ ] Tests verify exit code and stderr warnings match expectations
- [ ] Gracefully skips if binaries unavailable
- [ ] `cargo test --release --test perf_save_real_edge_cases -- --ignored --nocapture` runs all 5

## Blocked by

- #03 (Launch real programs) — needs nvim/tmux running to test failures
- #05 (Save path spans) — needs spans for timing breakdown
