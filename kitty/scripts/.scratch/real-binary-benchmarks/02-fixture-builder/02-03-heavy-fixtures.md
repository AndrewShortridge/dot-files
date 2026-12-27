# Issue: Heavy Scenario Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create runtime-generated fixtures for heavy scenarios. These are generated on first benchmark run then cached.

**Heavy Scenario:**
- Tabs: 5-6
- Windows: 12-20
- Buffers: 40-60
- nvim tabs: 4-6
- tmux sessions: 2-3

**Behavior:**
- Generate fixture at runtime on first run
- Cache to `tests/fixtures/real_workflow/heavy_001/` after generation
- Include conf/ and state/ directories
- Generate metadata.json with scenario complexity level

**Implementation note:** Heavy scenarios are more tedious to hand-craft, hence runtime generation with caching.

## Acceptance criteria

- [ ] Heavy scenario fixture generated at runtime
- [ ] Generated fixture cached for subsequent runs
- [ ] metadata.json correctly describes heavy scenario
- [ ] Cached fixture is reusable across benchmark runs

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
