# Issue: State Directory Support in Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Add support for capturing and persisting the `state/` directory in fixtures, including nvim session files, buffer dumps, tmux restore.sh, and scrollback.

**Current state:**
- Fixtures only have `conf/` directory
- Missing `state/` directory that should contain:
  - nvim session files
  - Buffer dumps
  - tmux restore.sh
  - Scrollback files

**Behavior:**
- Modify `FixtureBuilder::build()` to capture state directory
- Run the full ksession save path to produce state/
- Ensure state/ is persisted in fixture output

## Acceptance criteria

- [ ] state/ directory created in fixture output
- [ ] nvim session files captured
- [ ] Buffer dumps captured
- [ ] tmux restore.sh captured (when tmux is present)
- [ ] Scrollback captured

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
