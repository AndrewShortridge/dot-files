---
labels: ready-for-agent
status: open
parent: PRD.md
---

## Parent

[PRD.md](./PRD.md)

## What to build

Parse kitty `.conf` files into structured Tab→Windows representation.

This is a Rust module that reads the .conf file format and emits a structured representation:
- Tab → Windows with metadata
- Parse directives: `new_tab`, `cd`, `layout`, `launch`, `focus_matching_window`, `focus_tab`
- Extract `--var ksession_idx=N` and `--var ksession_win=N` from launch lines

## Acceptance criteria

- [ ] Parse `new_tab`, `cd`, `layout`, `launch`, `focus_matching_window`, `focus_tab` directives
- [ ] Extract `--var ksession_idx=N` and `--var ksession_win=N` from launch lines
- [ ] Emit structured representation: Tab → Windows with metadata

## Blocked by

None - can start immediately
