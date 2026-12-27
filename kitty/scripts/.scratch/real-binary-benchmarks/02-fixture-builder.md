# PRD: Real Workflow Fixture Builder

## Problem Statement

To benchmark realistic save/restore workflows, we need pre-configured save states (conf + state directory) that represent various usage scenarios (light, typical, heavy). These fixtures should be hand-crafted to represent real-world usage patterns.

## Solution

Create a fixture builder that programmatically creates save states with controlled nvim, tmux, and shell state, then runs the actual save path to produce persisted fixtures.

## User Stories

1. As a benchmark developer, I want to create a save fixture with a specific number of tabs, windows, and buffers, so that I can benchmark against controlled state
2. As a benchmark developer, I want to create save fixtures with nvim in various states (clean, dirty buffers, multiple tabs), so that I can test edge cases
3. As a benchmark developer, I want to create save fixtures with tmux sessions of varying complexity, so that I can benchmark tmux capture performance
4. As a benchmark developer, I want persisted fixtures that can be committed to the repo, so that benchmarks are reproducible across machines

## Implementation Decisions

### Fixture Structure

Each fixture should contain:
- **Kitty skeleton** (`.conf`): Captured layout via `kitty @ ls_session`
- **State directory**: nvim session files, buffer dumps, tmux restore.sh, scrollback
- **Metadata**: JSON file describing the scenario (buffer count, tab count, tmux session count, complexity level)

### Fixture Scenarios

| Scenario | Tabs | Windows | Buffers | nvim Tabs | tmux Sessions |
|----------|------|---------|---------|-----------|----------------|
| Light | 1-2 | 2-4 | 4-8 | 1-2 | 0-1 |
| Typical | 3-4 | 6-10 | 15-25 | 2-4 | 1-2 |
| Heavy | 5-6 | 12-20 | 40-60 | 4-6 | 2-3 |
| Very Heavy | 6+ | 20+ | 60+ | 6+ | 3+ |

### Fixture Storage

Store fixtures in `tests/fixtures/real_workflow/`:
```
tests/fixtures/real_workflow/
├── light_001/
│   ├── conf/
│   ├── state/
│   └── metadata.json
├── typical_001/
│   └── ...
└── ...
```

### Build Process

1. Spawn real Kitty via helper (PRD 01)
2. Create tabs/windows via RC socket
3. Launch nvim inside with controlled state (buffers, tabs, splits)
4. Launch tmux sessions if needed
5. Run actual save path against the live state
6. Persist output to fixture directory
7. Generate metadata.json

### Runtime Fixture Generation

For heavy scenarios that are tedious to hand-craft, generate fixtures at runtime on first run, then cache. Light/typical scenarios can be pre-built.

## Testing Decisions

- Test that generated fixtures can be restored successfully
- Test fixture determinism (same input produces same output)
- Prior art: See existing fixture patterns in `tests/fixtures/kitty-session/`

## Out of Scope

- Actual benchmark implementations (separate PRDs)
- Edge case fixtures (dirty nvim, dead panes) - separate PRD

## Further Notes

- Depends on PRD 01 (Kitty spawner helper)
- Fixtures should be rebuilt periodically as nvim/kitty/tmux behavior changes
- Consider adding a "regenerate fixtures" script for maintenance
