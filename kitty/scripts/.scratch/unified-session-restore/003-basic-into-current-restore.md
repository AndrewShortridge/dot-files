---
labels: ready-for-agent
status: open
parent: PRD.md
---

## Parent

[PRD.md](./PRD.md)

## What to build

Basic "into-current" restore: load session into existing kitty instance (without focus/scrollback).

This adds the `--into-current` CLI flag to `ksession restore` and implements the core restore logic:
1. Validate session exists
2. Verify running within kitty (check `KITTY_WINDOW_ID`)
3. Query current instance state via `kitty @ ls`
4. Identify current OS window and tab
5. Collect tab IDs to close (all except current tab)
6. Parse `.conf` file via conf_parser
7. For each tab in session: launch all windows via `kitty @` APIs
8. Close old tabs

## Acceptance criteria

- [ ] Add `--into-current` CLI flag to `ksession restore`
- [ ] Validate running within kitty (`KITTY_WINDOW_ID`)
- [ ] Parse .conf via conf_parser
- [ ] Create tabs/windows via `kitty @` APIs
- [ ] Close old tabs (except current tab)
- [ ] Handle error: "Session '<name>' not found" when missing
- [ ] Handle error: "Must be run from within a kitty instance for --into-current"

## Blocked by

- [001-conf-parser](./001-conf-parser.md) - need to parse .conf to know what windows to create
