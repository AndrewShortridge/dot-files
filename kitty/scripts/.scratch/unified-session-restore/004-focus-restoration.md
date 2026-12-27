---
labels: ready-for-agent
status: open
parent: PRD.md
---

## Parent

[PRD.md](./PRD.md)

## What to build

Focus restoration: restore active tab and split focus when loading a session.

After the basic restore (issue 003), we need to track and restore focus:
- Maintain `ksession_idx` → `kitty_window_id` mapping during parallel launches
- Apply `focus_matching_window` after concurrent launches complete within a tab
- Apply `focus_tab` for tab-level focus

## Acceptance criteria

- [ ] Track `ksession_idx` → `kitty_window_id` mapping during window launches
- [ ] Apply `focus_matching_window` after all parallel launches in a tab finish
- [ ] Apply `focus_tab` for tab-level focus
- [ ] Works correctly with concurrent window launches

## Blocked by

- [003-basic-into-current-restore](./003-basic-into-current-restore.md) - depends on basic restore being in place
