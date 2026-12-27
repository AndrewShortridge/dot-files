# Issue: tmux Session Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create fixtures with tmux sessions of varying complexity to benchmark tmux capture and restore performance.

**tmux Variations:**
- **Single session**: One tmux session with single window
- **Multiple windows**: One session with multiple windows
- **Multiple sessions**: Two or more independent tmux sessions
- **Panes**: Windows with multiple split panes

**Behavior:**
- Launch tmux inside Kitty windows
- Create tmux sessions with varying complexity
- Capture via tmux adapter (produces `restore.sh`)
- Store in `tests/fixtures/real_workflow/tmux_<variant>/`

## Acceptance criteria

- [ ] Single tmux session fixture captured
- [ ] Multiple windows fixture captured
- [ ] Multiple sessions fixture captured
- [ ] Panes fixture captured
- [ ] Each fixture includes valid restore.sh

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
