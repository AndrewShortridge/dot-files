# Issue: Availability detection helper

**Triage: ready-for-agent**

## Parent

[01-kitty-spawner-helper.md](../01-kitty-spawner-helper.md)

## What to build

Create a helper module that detects whether a usable Kitty binary is available on the system. This is a foundational check that all subsequent benchmark tests will use to gracefully skip when Kitty isn't available.

**Behavior:**
- Check if `kitty --version` executes successfully
- Check if `kitten --version` executes successfully (needed for RC communication)
- Detect "no display" conditions (Xvfb availability)
- Return a clear enum indicating: available, missing binary, or no display

## Acceptance criteria

- [ ] `kitty --version` availability check works
- [ ] `kitten --version` availability check works  
- [ ] Graceful skip message printed matching existing pattern in `real_kitty_roundtrip.rs`
- [ ] No false positives: correctly identifies when Kitty is usable

## Blocked by

None - can start immediately
