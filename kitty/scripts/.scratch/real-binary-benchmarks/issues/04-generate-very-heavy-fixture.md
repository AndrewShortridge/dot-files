# Generate very_heavy_001 fixture

## What to build

The `test_build_very_heavy_001()` test exists in `fixture_builder.rs` (7 tabs, 4 windows per tab = 28 windows) but the fixture has never been generated and committed. The `fixture_verification.rs` lists it in `RUNTIME_FIXTURES` (not pre-built).

Generate the fixture with real programs running (nvim instances, tmux sessions) so it represents a genuinely heavy workload. Decide whether it should be:
- Pre-built and committed (like light/typical), or
- Runtime-generated and cached (current classification)

If runtime-generated, ensure the generation path works end-to-end when invoked and produces a valid fixture with populated state/.

## Acceptance criteria

- [ ] `very_heavy_001` fixture can be generated via `cargo test --test fixture_builder test_build_very_heavy_001 -- --ignored`
- [ ] Generated fixture has 6+ tabs and 20+ total windows (per PRD scenario definition)
- [ ] Generated fixture has populated state/ with manifest.json
- [ ] Generated fixture includes nvim and tmux program state (not all BareShell)
- [ ] Metadata includes `scenario` object with very_heavy ranges
- [ ] `cargo test --test fixture_verification` passes with the fixture present

## Blocked by

- #03 (Launch real programs in fixture builder) — needs nvim/tmux to produce realistic heavy state
