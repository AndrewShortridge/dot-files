# Issue: nvim Launch Integration

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Add the ability to launch nvim with controlled state (buffers, tabs, splits) inside spawned Kitty windows.

**Required functionality:**
- Launch nvim with specific files open
- Create nvim with dirty buffers (modified files)
- Create nvim with multiple tabs
- Create nvim with split windows

**Implementation:**
- Add `KittySpawner::launch_nvim()` method
- Support passing file paths, buffer states
- Support nvim session loading

## Acceptance criteria

- [ ] Can launch nvim with specific files
- [ ] Can create dirty buffer state
- [ ] Can create multiple nvim tabs
- [ ] Can create nvim split windows

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
