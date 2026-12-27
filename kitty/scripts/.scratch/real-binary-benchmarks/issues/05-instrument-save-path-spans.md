# Instrument save path with per-component spans

## What to build

The save pipeline currently has `save.total`, `save.discover`, and `save.capture` spans but lacks the per-component breakdown needed by PRD 03 benchmarks. Add the following spans to the save path:

- `kitty.ls_session` — time spent in the kitty RPC call that retrieves session layout
- `conf.render` — time spent rendering the final .conf file from the patched skeleton
- `fs.write` — time spent writing conf + state artifacts to disk

Note: `nvim.mksession` already exists as `nvim.rpc.mksession`. The `tmux.capture` span should wrap the per-session tmux capture work.

Use the existing `perf::span!()` macro. Place spans at boundaries where they capture meaningful I/O or compute — not inside tight loops.

## Acceptance criteria

- [ ] `kitty.ls_session` span appears in trace output during save
- [ ] `conf.render` span appears in trace output during save
- [ ] `fs.write` span appears in trace output during save
- [ ] `tmux.capture` span wraps per-session tmux capture (if not already present)
- [ ] Existing `perf_save_budget.rs` tests still pass (spans are additive)
- [ ] `perf_spans_l3_l4.rs` or equivalent validates new spans appear in trace
- [ ] No measurable overhead when perf is disabled (`perf_off_is_zero_cost` still passes)

## Blocked by

None - can start immediately
