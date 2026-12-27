# Issue: Integration tests for spawner helper

**Triage: ready-for-agent**

## Parent

[01-kitty-spawner-helper.md](../01-kitty-spawner-helper.md)

## What to build

Write integration tests that verify the spawner helper works correctly with a real Kitty instance.

**Test cases:**
- Test availability detection on systems with/without Kitty
- Test process spawn creates socket within timeout
- Test cleanup on normal exit
- Test cleanup on test cancellation (via `std::panic::catch_unwind`)
- Test tab/window creation via RC

**Pattern:** Use `#[ignore]` attribute with descriptive message matching `real_kitty_roundtrip.rs` pattern.

## Acceptance criteria

- [ ] Availability test skips gracefully when no Kitty
- [ ] Spawn test passes when Kitty available
- [ ] Cleanup test verifies no leaked processes
- [ ] All tests use existing skip pattern from codebase

## Blocked by

- [01-03-drop-cleanup](./01-03-drop-cleanup.md)
