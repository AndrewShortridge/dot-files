# Issue: Very Heavy Scenario Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create runtime-generated fixtures for very heavy scenarios - the most complex fixtures for stress testing.

**Very Heavy Scenario:**
- Tabs: 6+
- Windows: 20+
- Buffers: 60+
- nvim tabs: 6+
- tmux sessions: 3+

**Behavior:**
- Generate fixture at runtime on first run (similar to heavy)
- Cache to `tests/fixtures/real_workflow/very_heavy_001/` after generation
- Include conf/ and state/ directories
- Generate metadata.json with maximum complexity level
- Consider adding a "regenerate fixtures" script for maintenance

## Acceptance criteria

- [ ] Very heavy scenario fixture generated at runtime
- [ ] Generated fixture cached for subsequent runs
- [ ] metadata.json correctly describes very heavy scenario
- [ ] Handles high resource usage gracefully

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
