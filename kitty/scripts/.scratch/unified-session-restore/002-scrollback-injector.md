---
labels: ready-for-agent
status: open
parent: PRD.md
---

## Parent

[PRD.md](./PRD.md)

## What to build

Tiny binary for scrollback replay before executing a program.

The injector:
- Reads `$SCROLLBACK_FILE` env var
- Outputs scrollback content to stdout
- Exec's remaining arguments (the actual program to run)

This allows scrollback to be replayed transparently - the terminal receives the scrollback content before the program starts.

## Acceptance criteria

- [ ] Reads `$SCROLLBACK_FILE` env var
- [ ] Outputs scrollback content to stdout before exec
- [ ] Exec's remaining arguments (program + its args)
- [ ] Handles missing scrollback file gracefully (just exec without output)

## Blocked by

None - can start immediately (this is a standalone binary, but will be used by issue 003)
