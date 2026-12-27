# PRD: Real Binary Save Benchmarks (Happy Path)

## Problem Statement

The existing performance benchmarks use mocks that don't capture real-world save performance. We need benchmarks that measure actual save latency using real Kitty, nvim, and tmux binaries to identify genuine bottlenecks.

## Solution

Implement save benchmarks for light, typical, and heavy scenarios using real binaries. Measure per-component breakdown using existing span infrastructure.

## User Stories

1. As a performance engineer, I want to benchmark save time for a light workflow (4-8 buffers), so that I can establish a baseline
2. As a performance engineer, I want to benchmark save time for a typical workflow (15-25 buffers), so that I can compare against baseline
3. As a performance engineer, I want to benchmark save time for a heavy workflow (40-60 buffers), so that I can identify scaling issues
4. As a performance engineer, I want per-component breakdown (kitty RPC, nvim mksession, tmux capture, conf render, fs write), so that I know where time is spent

## Implementation Decisions

### Benchmark Files

Create new benchmark files in `tests/`:
- `perf_save_real_kitty_light.rs`
- `perf_save_real_kitty_typical.rs`
- `perf_save_real_kitty_heavy.rs`

Each file contains separate `#[tokio::test]` functions following existing pattern.

### Component Spans

Reuse existing L1-L5 span hierarchy with new span names:
```
save
├── kitty.ls_session
├── nvim.mksession (per nvim instance)
├── tmux.capture (per tmux session)
├── conf.render
└── fs.write
```

### Scenario Definitions

**Light**:
- 1-2 tabs, 2-4 windows, 4-8 buffers
- 0-1 tmux sessions
- 1-2 nvim tabs per instance

**Typical**:
- 3-4 tabs, 6-10 windows, 15-25 buffers
- 1-2 tmux sessions
- 2-4 nvim tabs per instance

**Heavy**:
- 5-6 tabs, 12-20 windows, 40-60 buffers
- 2-3 tmux sessions
- 4-6 nvim tabs per instance

### Metrics Collected

For each scenario:
- Wall-clock time (total save)
- Per-component breakdown (min, mean, p50, p95, p99, max)
- Iteration count (30 iterations for light/typical, 20 for heavy)
- Budget assertions (p95 should be under threshold)

### Runtime

| Scenario | Est. Save Time | Iterations | Total Time |
|----------|---------------|------------|------------|
| Light | ~200ms | 30 | ~6s |
| Typical | ~500ms | 30 | ~15s |
| Heavy | ~1.5s | 20 | ~30s |

### Integration Points

- Use Kitty spawner helper (PRD 01)
- Use fixture builder (PRD 02) to create initial state
- Use existing `perf::span!` macros
- Use existing `perf::stats::summarise` for output
- Do NOT modify existing benchmarks

## Testing Decisions

- Each scenario should have its own test function
- Graceful skip if binaries unavailable
- Budget assertions to catch regressions
- Prior art: See `perf_nvim_capture_budget.rs`, `perf_tmux_control_budget.rs`

## Out of Scope

- Edge cases (dirty nvim, dead panes) - separate PRD
- Restore benchmarks - separate PRD
- Full-visible Kitty mode

## Further Notes

- Depends on PRD 01 (Kitty spawner) and PRD 02 (Fixture builder)
- Can start with in-memory state creation (skip fixture persistence) for faster iteration
- Add budget thresholds after collecting initial data
