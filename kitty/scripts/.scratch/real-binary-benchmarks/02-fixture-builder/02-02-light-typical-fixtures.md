# Issue: Light and Typical Scenario Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create pre-built fixtures for light and typical scenarios that can be committed to the repo for reproducible benchmarks.

**Light Scenario:**
- Tabs: 1-2
- Windows: 2-4
- Buffers: 4-8
- nvim tabs: 1-2
- tmux sessions: 0-1

**Typical Scenario:**
- Tabs: 3-4
- Windows: 6-10
- Buffers: 15-25
- nvim tabs: 2-4
- tmux sessions: 1-2

**Behavior:**
- Use fixture builder to create each scenario
- Store in `tests/fixtures/real_workflow/light_001/`, `tests/fixtures/real_workflow/typical_001/`, etc.
- Include conf/ and state/ directories
- Generate metadata.json with buffer count, tab count, complexity level

## Acceptance criteria

- [ ] Light scenario fixture created with correct structure
- [ ] Typical scenario fixture created with correct structure
- [ ] metadata.json correctly describes each scenario
- [ ] Fixtures are deterministic (same input produces same output)

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
