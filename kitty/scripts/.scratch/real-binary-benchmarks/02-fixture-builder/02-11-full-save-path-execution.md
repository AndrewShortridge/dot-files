# Issue: Full Save Path Execution

**Triage: ready-for-agent**

## Parent

[02-fixture-builder.md](../02-fixture-builder.md)

## What to build

Modify `FixtureBuilder::build()` to run the actual ksession save path against live state, not just capture ls output.

**Current behavior:**
- Only captures `kitty @ ls_session` output
- Only captures `kitty @ ls` output

**Required behavior:**
- Run full orchestrator → skeleton → patcher → adapters → state dir pipeline
- Capture nvim state via adapters
- Capture tmux state via adapters
- Capture shell state
- Produce complete fixture with conf/ and state/

## Acceptance criteria

- [ ] build() runs full ksession save path
- [ ] nvim state captured via adapters
- [ ] tmux state captured via adapters
- [ ] Shell state captured
- [ ] Complete fixture with conf/ and state/

## Blocked by

- [02-08-state-directory-support](./02-08-state-directory-support.md)
- [02-09-nvim-launch-integration](./02-09-nvim-launch-integration.md)
- [02-10-tmux-session-integration](./02-10-tmux-session-integration.md)
