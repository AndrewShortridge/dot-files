# PRD: Real Binary Restore Benchmarks

## Problem Statement

The existing benchmark suite focuses on save performance but doesn't measure restore performance. Restore latency is equally important for user experience - users wait for their session to come back.

## Solution

Implement restore benchmarks that measure time to restore from saved fixtures using ready markers as the completion signal.

## User Stories

1. As a user, I want to restore a light session and have it ready quickly, so that I can get back to work
2. As a user, I want to restore a typical session and have all windows/tabs appear, so that I can resume work
3. As a user, I want to restore a heavy session without it taking forever, so that I don't lose time waiting
4. As a performance engineer, I want per-component breakdown of restore time, so that I know where bottlenecks are

## Implementation Decisions

### Benchmark Files

Create new benchmark files in `tests/`:
- `perf_restore_real_light.rs`
- `perf_restore_real_typical.rs`
- `perf_restore_real_heavy.rs`

### Restore Flow

1. Use fixtures from PRD 02 (or generate fresh)
2. Spawn new Kitty with `--session <conf>`
3. Start timer
4. Wait for ready markers to appear
5. Stop timer
6. Collect per-component timing from trace files
7. Clean up

### Completion Signal

Use existing ready-marker infrastructure:
- `ready/nvim` - touched on `VimEnter` autocmd
- `ready/tmux` - touched before `attach-session`

Wait for all expected markers to appear, or timeout.

### Per-Component Breakdown

```
restore
├── kitty.launch
├── nvim.spawn
├── nvim.source_session
├── tmux.spawn
├── tmux.restore
└── ready.wait
```

### Scenario Definitions

Use same scenarios as save benchmarks (light, typical, heavy) from PRD 02 fixtures.

### Metrics

| Metric | Description |
|--------|-------------|
| Wall-clock to ready | Time until all ready markers appear |
| Per-component | Time in each component |
| p50, p95, p99 | Latency percentiles |
| Timeout rate | How often restore exceeds threshold |

### Runtime

| Scenario | Est. Restore Time | Iterations | Total Time |
|----------|-------------------|------------|------------|
| Light | ~300ms | 30 | ~9s |
| Typical | ~800ms | 30 | ~24s |
| Heavy | ~2s | 20 | ~40s |

### Integration with Existing Code

- Use existing ready-marker infrastructure
- Use existing `restore.sh` execution
- Use existing trace file parsing
- Use existing `ksession-restore.lua`

## Testing Decisions

- Test each scenario with multiple iterations
- Test timeout handling
- Test graceful degradation on failure
- Prior art: See `perf_restore_baseline*.rs` for existing restore patterns

## Out of Scope

- Save benchmarks (PRDs 01-04)
- Edge case restores (may be separate future PRD)
- Full-visible Kitty mode

## Further Notes

- Depends on PRD 02 (Fixture builder) having fixtures available
- Restore benchmarks can use same fixtures as save benchmarks
- May need to adjust timeouts based on initial data
- Consider adding "time to first window" vs "time to all ready" distinction
