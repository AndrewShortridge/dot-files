# Issue: nvim State Fixtures

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Create fixtures with nvim in various states to test edge cases in save/restore workflows.

**nvim States to capture:**
- **Clean nvim**: No open files, no changes
- **Dirty buffers**: Modified files with unsaved changes
- **Multiple nvim tabs**: nvim with multiple tab pages
- **Split windows**: nvim with horizontal/vertical splits

**Behavior:**
- Spawn Kitty with nvim in each state
- Use nvim's session functionality to capture state
- Create separate fixtures per nvim state variation
- Store in `tests/fixtures/real_workflow/nvim_<state>/`

## Acceptance criteria

- [ ] Clean nvim fixture captured
- [ ] Dirty buffer fixture captured
- [ ] Multiple nvim tabs fixture captured
- [ ] Split windows fixture captured
- [ ] Each fixture can be restored successfully

## Blocked by

- [02-01-core-infrastructure](./02-01-core-infrastructure.md)
