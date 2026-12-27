# Issue: Scenario Parameter Enforcement

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Ensure that scenario parameters (num_tabs, num_windows, etc.) are actually used to create the fixture, not just stored in metadata.

**Current issue:**
- `num_tabs` and `num_windows` are set but never used
- Fixtures don't actually contain the specified number of tabs/windows

**Required behavior:**
- Use num_tabs to create actual tabs via KittySpawner
- Use num_windows to create actual windows per tab
- Ensure light/typical/heavy/very_heavy scenarios match their definitions

## Acceptance criteria

- [ ] num_tabs creates actual Kitty tabs
- [ ] num_windows creates actual windows per tab
- [ ] Light scenario: 1-2 tabs, 2-4 windows
- [ ] Typical scenario: 3-4 tabs, 6-10 windows
- [ ] Heavy scenario: 5-6 tabs, 12-20 windows
- [ ] Very heavy scenario: 6+ tabs, 20+ windows

## Blocked by

- [02-09-nvim-launch-integration](./02-09-nvim-launch-integration.md)
- [02-10-tmux-session-integration](./02-10-tmux-session-integration.md)
