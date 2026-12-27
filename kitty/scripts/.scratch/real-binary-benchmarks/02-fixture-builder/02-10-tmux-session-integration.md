# Issue: tmux Session Integration

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Add the ability to create tmux sessions with controlled state inside spawned Kitty windows.

**Required functionality:**
- Create tmux sessions
- Add multiple windows to tmux sessions
- Create multiple independent tmux sessions
- Create split panes

**Implementation:**
- Add tmux session creation to FixtureBuilder
- Use existing tmux adapter from ksession
- Capture tmux state via restore.sh

## Acceptance criteria

- [ ] Can create single tmux session
- [ ] Can add multiple windows to session
- [ ] Can create multiple sessions
- [ ] Can create split panes

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
