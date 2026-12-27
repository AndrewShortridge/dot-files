# Launch real nvim/tmux in fixture builder

## What to build

The fixture builder currently creates tabs and windows but only spawns bare shell processes. The `nvim_*` and `tmux_*` fixtures don't actually launch nvim or tmux — they're shell windows with nvim/tmux-like metadata.

Integrate the KittySpawner's existing nvim and tmux launch methods into the fixture builder's generation path:

- `nvim_clean`: launch nvim with no files
- `nvim_dirty`: launch nvim, modify buffers (use `launch_nvim_dirty`)
- `nvim_multi_tab`: launch nvim with multiple tab pages (`launch_nvim_multi_tab`)
- `nvim_splits`: launch nvim with split windows (`launch_nvim_splits`)
- `tmux_single`: create and attach a tmux session
- `tmux_multi_window`: create tmux session with multiple windows
- `tmux_multi_session`: create multiple tmux sessions
- `tmux_panes`: create tmux session with split panes

The save pipeline should then capture real nvim/tmux state (mksession, buffer dumps, restore.sh) rather than bare shell state.

## Acceptance criteria

- [ ] Regenerated `nvim_*` fixtures have nvim detected by the adapter (not BareShell)
- [ ] Regenerated `tmux_*` fixtures have tmux detected by the adapter (not BareShell)
- [ ] `nvim_dirty` fixture captures modified-buffer state
- [ ] `tmux_multi_session` fixture produces per-session `restore.sh` files in state/
- [ ] `cargo test --test fixture_verification -- --ignored` restore tests pass against regenerated fixtures
- [ ] KittySpawner nvim/tmux methods are called from FixtureBuilder (not duplicated)

## Blocked by

- #02 (Populate state directories) — state must persist before we can verify program artifacts
