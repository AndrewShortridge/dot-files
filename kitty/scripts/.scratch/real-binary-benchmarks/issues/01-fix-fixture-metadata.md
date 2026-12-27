# Fix fixture metadata inconsistencies

## What to build

Fix two metadata bugs in the pre-built real_workflow fixtures:

1. `typical_001/metadata.json` reports `tab_count: 0` and `window_count: 0` despite the fixture containing 3 tabs and ~9 windows. The `count_tabs_windows_from_ls()` helper is failing silently for this fixture's ls.json structure.

2. `heavy_001/metadata.json` is missing the `scenario` object entirely (min/max ranges for tabs, windows, buffers, nvim, tmux). All other fixtures include this field. The generation path for heavy fixtures skips scenario emission.

Both are data-only fixes — no new test infrastructure needed.

## Acceptance criteria

- [ ] `typical_001/metadata.json` has correct non-zero `tab_count` and `window_count` matching its `ls.json`
- [ ] `heavy_001/metadata.json` includes a `scenario` object with appropriate min/max ranges for the heavy tier
- [ ] `cargo test --test fixture_verification` passes (specifically `test_metadata_matches_fixture_content`)
- [ ] No changes to fixture conf/ or state/ directories

## Blocked by

None - can start immediately
