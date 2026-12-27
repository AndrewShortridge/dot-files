# Issue: Fixture Builder Core Infrastructure

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create the foundational fixture builder that spawns a real Kitty process via the helper (PRD 01), runs the actual save path against the live state, and persists the output to a fixture directory with metadata.json.

**Behavior:**
- Spawn real Kitty via `KittySpawner` helper
- Create empty tab/window layout (or minimal layout)
- Run the actual save path (orchestrator → skeleton → patcher → adapters → state dir)
- Persist output to `tests/fixtures/real_workflow/<name>/`
- Generate `metadata.json` with scenario description

**Implementation note:** Follow the fixture patterns in `tests/fixtures/kitty-session/` for directory structure.

## Acceptance criteria

- [ ] Fixture builder can spawn Kitty via helper
- [ ] Save path runs successfully against live state
- [ ] Output persisted to correct directory structure
- [ ] metadata.json generated with scenario info

## Blocked by

- PRD 01 completion (all 5 issues)
