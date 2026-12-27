# PRD: Real Binary Save Benchmarks (Edge Cases)

## Problem Statement

Real-world usage includes edge cases like dirty nvim buffers, dead tmux panes, and process crashes. The current mock-based tests don't exercise these paths. We need benchmarks that capture save behavior under non-ideal conditions.

## Solution

Implement edge case benchmarks that exercise failure modes and non-happy-path scenarios to ensure the save pipeline handles them gracefully.

## User Stories

1. As a user, I want to save when nvim has dirty (unsaved) buffers, so that I know what happens
2. As a user, I want to save when tmux has dead panes, so that the save doesn't fail entirely
3. As a user, I want to save when nvim crashes during capture, so that other windows still save
4. As a performance engineer, I want to measure the time impact of edge cases, so that I can plan for them

## Implementation Decisions

### Edge Case Scenarios

**1. Dirty nvim buffers**
- nvim has buffers with unsaved changes
- Should either: capture current state (degraded) or skip nvim capture
- Measure: time taken, final save state

**2. Dead tmux panes**
- tmux pane where the process has exited
- Should either: capture empty state or skip
- Measure: time taken, final save state

**3. nvim crash during capture**
- Kill nvim process mid-save
- Should: continue save for other windows, degrade failed window
- Measure: partial save success, error propagation

**4. Mixed degraded state**
- Some windows successful, some failed
- Should: commit successful, report degradation
- Measure: which windows succeeded, error reporting

**5. tmux session disappears**
- tmux session deleted during capture
- Should: handle gracefully, report error
- Measure: error handling, crash safety

### Benchmark Files

Create `tests/perf_save_real_edge_cases.rs` with separate test functions:
- `bench_dirty_nvim_buffers`
- `bench_dead_tmux_panes`
- `bench_nvim_crash_during_capture`
- `bench_mixed_degraded_state`
- `bench_tmux_session_disappears`

### Metrics

- Time to complete (or timeout)
- Success/failure of save
- Which components degraded
- Error messages produced
- Final state quality

### Integration with Existing Code

- Use existing degradation handling from `Program::BareShell`
- Use existing exit code handling (non-zero for degradations)
- Use existing stderr warning infrastructure

## Testing Decisions

- Test each edge case in isolation
- Test recovery from edge cases
- Prior art: See `partial_degrade_commits.rs` for degradation patterns

## Out of Scope

- Happy path scenarios (separate PRD 03)
- Restore edge cases (may be separate future PRD)
- Full-visible Kitty mode

## Further Notes

- Depends on PRD 01 (Kitty spawner) and PRD 02 (Fixture builder)
- These benchmarks verify robustness, not just performance
- May reveal issues not caught by happy-path tests
- Consider adding to CI as stress tests
