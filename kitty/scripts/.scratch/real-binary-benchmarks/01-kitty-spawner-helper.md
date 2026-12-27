# PRD: Real Kitty Spawner Helper for Benchmarks

## Problem Statement

The existing benchmark suite uses mock Kitty servers to test the save/restore pipeline. These mocks don't capture real-world performance characteristics like process spawn overhead, actual scrollback capture latency, or user-perceived save/restore latency. To accurately benchmark realistic workflows, we need to spawn real Kitty processes with controlled state.

## Solution

Create a reusable helper module that spawns real Kitty processes with controlled tab/window layouts for use in benchmarks. This helper will be used by all subsequent benchmark implementations.

## User Stories

1. As a benchmark developer, I want to spawn a real Kitty process with a known tab/window layout, so that I can create reproducible test conditions
2. As a benchmark developer, I want to verify that Kitty is available and usable before running benchmarks, so that tests gracefully skip when Kitty isn't available
3. As a benchmark developer, I want to clean up spawned Kitty processes after benchmarks complete, so that no processes leak between test runs

## Implementation Decisions

### Module Design

Create a new module `tests/helpers/kitty_spawner.rs` (or similar) with the following capabilities:

- **Availability check**: Detect if Kitty binary is available and can run (handles missing binary, no display)
- **Process spawning**: Spawn Kitty with controlled arguments (`--start-as-hidden`, `--config NONE`, `--listen-on`)
- **Window/tab setup**: Programmatically create tabs and windows via Kitty's RC socket
- **Cleanup**: Ensure processes are killed on drop

### Kitty Spawning Strategy

- Use nearly-headless mode with `--start-as-hidden --config NONE` for reproducibility
- Support both controlled socket path and auto-generated temporary socket
- Wait for RC socket to be ready before returning
- Future enhancement could add full-visible mode (Option A from ADR 0007)

### Skip Behavior

- Gracefully skip if no Kitty binary available
- Gracefully skip if no display and Xvfb not available
- Print informative skip messages matching existing pattern

### Integration with Existing Code

- Reuse existing `KittyRpc` client from `src/kitty/rpc.rs` to communicate with spawned Kitty
- Reuse existing span infrastructure for timing
- Do NOT modify existing mocks - this is additive only

## Testing Decisions

- Test availability detection works on systems with/without Kitty
- Test process cleanup on normal exit
- Test process cleanup on test cancellation
- Prior art: See `real_kitty_roundtrip.rs` for existing Kitty spawning patterns

## Out of Scope

- Creating actual benchmark scenarios (separate PRDs)
- Modifying existing mock infrastructure
- Full-visible Kitty mode (future enhancement)

## Further Notes

This is foundational infrastructure. All subsequent benchmark PRDs depend on it.
