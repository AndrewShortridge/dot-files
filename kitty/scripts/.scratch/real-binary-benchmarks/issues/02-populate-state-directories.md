# Populate state directories during fixture build

## What to build

The fixture builder's `run_save_pipeline()` method completes successfully but the resulting `state/` directories contain only `.gitkeep` — no nvim session files, tmux restore.sh, scrollback, or manifest.json are persisted.

Fix the fixture build pipeline so that `state/` directories contain the actual save artifacts produced by `ksession save`. This likely means either:
- The `copy_state_artifacts()` method isn't finding the gen-stamped state directory output
- The save pipeline is writing to a temp location that isn't being copied back
- The save path isn't actually executing against the live kitty instance

After this fix, each fixture's `state/` dir should contain the same artifacts a real `ksession save` produces: `manifest.json`, nvim mksession scripts, buffer dumps, tmux restore.sh (where applicable), and scrollback files.

## Acceptance criteria

- [ ] `light_001/state/` contains `manifest.json` after regeneration
- [ ] `typical_001/state/` contains `manifest.json` after regeneration
- [ ] Fixtures with nvim windows have nvim session/buffer artifacts in state/
- [ ] Fixtures with tmux sessions have `tmux/<sess>/restore.sh` in state/
- [ ] `cargo test --test fixture_verification` still passes
- [ ] Pre-built fixtures can be regenerated with `cargo test --test fixture_builder -- --ignored`

## Blocked by

None - can start immediately
