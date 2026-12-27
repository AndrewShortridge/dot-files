# Issue: Fixture Verification Tests

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Write tests that verify the generated fixtures can be restored successfully and maintain determinism.

**Test cases:**
- **Restore test**: Restore each fixture and verify it loads correctly
- **Determinism test**: Same input produces same output (hash fixture contents)
- **Fixture validity test**: Verify conf/, state/, and metadata.json are present and valid

**Behavior:**
- Use `#[ignore]` with descriptive message matching existing pattern
- Test against all scenario types (light, typical, heavy, very heavy)
- Test against all nvim state fixtures
- Test against all tmux session fixtures

## Acceptance criteria

- [ ] Restore test passes for all pre-built fixtures
- [ ] Determinism test verifies fixture stability
- [ ] Validity test checks all required files present
- [ ] All tests use existing skip pattern from codebase

## Blocked by

- [02-02-light-typical-fixtures](./02-02-light-typical-fixtures.md)
- [02-03-heavy-fixtures](./02-03-heavy-fixtures.md)
- [02-04-very-heavy-fixtures](./02-04-very-heavy-fixtures.md)
- [02-05-nvim-state-fixtures](./02-05-nvim-state-fixtures.md)
- [02-06-tmux-session-fixtures](./02-06-tmux-session-fixtures.md)
