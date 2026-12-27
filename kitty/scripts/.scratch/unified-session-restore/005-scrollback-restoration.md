---
labels: ready-for-agent
status: open
parent: PRD.md
---

## Parent

[PRD.md](./PRD.md)

## What to build

Scrollback restoration: restore terminal scrollback when loading a session.

Uses the scrollback_injector binary (issue 002) to replay scrollback content:
- Pass `--env SCROLLBACK_FILE=/path/to/scrollback.ansi` to each launch
- Path reconstruction: `$SESSIONS_DIR/<name>.state/scrollback/win-<id>.ansi`
- Works for shell, nvim, raw programs
- Tmux handled separately (existing mechanism)

## Acceptance criteria

- [ ] Pass `--env SCROLLBACK_FILE=/path/to/scrollback.ansi` to launch commands
- [ ] Path reconstruction: `$SESSIONS_DIR/<name>.state/scrollback/win-<id>.ansi`
- [ ] Use scrollback_injector for scrollback replay
- [ ] Works for shell, nvim, raw programs
- [ ] Graceful handling when scrollback file doesn't exist (no error, just no scrollback)

## Blocked by

- [002-scrollback-injector](./002-scrollback-injector.md) - need the injector binary
- [003-basic-into-current-restore](./003-basic-into-current-restore.md) - need restore to integrate with
