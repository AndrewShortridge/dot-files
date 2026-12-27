# Issue: Drop-based process cleanup

**Triage: ready-for-agent**

## Parent

[01-kitty-spawner-helper.md](../01-kitty-spawner-helper.md)

## What to build

Implement automatic cleanup of spawned Kitty processes using Rust's Drop trait. Ensures no processes leak between test runs.

**Behavior:**
- Spawner handle implements `Drop`
- On drop: send graceful shutdown via RC socket (`close-window --match all`)
- Fallback: SIGTERM after timeout
- Fallback: SIGKILL if still alive
- Clean up temp directory containing socket

**Implementation note:** Reuse the Guard pattern from `real_kitty_roundtrip.rs` lines 133-139 but integrate into the handle's Drop impl.

## Acceptance criteria

- [ ] Process cleaned up on normal function return
- [ ] Process cleaned up on test panic/assertion failure
- [ ] Temp directory removed after process exit
- [ ] No zombie processes remain after test suite

## Blocked by

- [01-02-basic-spawner](./01-02-basic-spawner.md)
