# Into-Current Restore Layout Fidelity

**Status:** ready-for-agent

## Problem Statement

When restoring a saved Session via `ctrl+space>o` (the into-current Restore path), the restored tabs and windows do not match the saved layout. Users report that the same Session restored via `ctrl+space>s` (spawn-new Restore path) correctly reproduces tabs, splits, and focus, while into-current Restore opens a noticeably different arrangement.

From the user perspective, both keybinds should restore the same Session artifact with the same visible result. Today, they do not.

## Solution

Implement a layout-fidelity Restore pipeline for into-current mode that reproduces the same tab/window geometry and focus semantics as spawn-new mode for the same Session.

The into-current Restorer should:
- treat the saved Session config as the source of truth,
- parse and preserve layout directives (including detailed layout state),
- apply layout directives in the correct order around window creation,
- restore active window/tab focus accurately,
- remain fast by keeping the Rust path as the single implementation and avoiding shell-tokenization fallbacks.

## User Stories

1. As a kitty user, I want `ctrl+space>o` to restore the same layout as `ctrl+space>s`, so that either picker method is trustworthy.
2. As a kitty user, I want split geometry restored accurately, so that I land in a familiar workspace shape.
3. As a kitty user, I want tab ordering preserved, so that my mental model of the Session remains intact.
4. As a kitty user, I want active tab focus restored, so that I resume work immediately without hunting.
5. As a kitty user, I want active window focus inside a tab restored, so that cursor location matches my last Save.
6. As a kitty user, I want overlay windows restored as overlays, so that special-purpose windows behave correctly.
7. As a kitty user, I want nvim and tmux tabs to restore with the same geometry as shell tabs, so that program type does not change layout fidelity.
8. As a user of gen-stamped state dirs, I want into-current Restore to target the correct generation artifacts, so that the right Session state is replayed.
9. As a user, I want scrollback replay to keep working while layout fidelity improves, so that I do not lose terminal context.
10. As a user, I want consistent behavior after repeated saves/restores, so that fidelity does not drift over time.
11. As a user, I want into-current Restore failures to surface clearly, so that I can diagnose and retry quickly.
12. As a user, I want into-current Restore to avoid silent fallback behavior that changes semantics, so that outcomes are predictable.
13. As a user focused on speed, I want into-current Restore to stay fast even with high-fidelity layout replay, so that switching Sessions remains snappy.
14. As a user, I want empty/synthetic tab handling to remain stable, so that tab count survives Restore.
15. As a maintainer, I want one authoritative into-current Restore engine, so that fixes land once and remain testable.
16. As a maintainer, I want layout replay logic encapsulated in a deep module, so that future changes are localized and low risk.
17. As a maintainer, I want parser output to preserve all directives needed for replay, so that executor logic does not rely on fragile heuristics.
18. As a maintainer, I want deterministic application order for layout directives, so that Restore behavior is reproducible.
19. As a maintainer, I want strong regression coverage comparing spawn-new vs into-current outcomes, so that fidelity regressions are caught early.
20. As a maintainer, I want performance benchmarks for into-current Restore, so that fidelity improvements do not regress latency budgets.

## Implementation Decisions

- The into-current Restorer remains Rust-only for execution; shell fallback parsing is not part of the target architecture.
- The restore parser model must preserve all layout-critical directives needed for replay, including:
  - tab layout mode,
  - enabled layouts,
  - serialized layout state,
  - tab/window focus directives.
- A dedicated deep module (Layout Replay Engine) will be introduced to encapsulate directive ordering and application semantics.
- Restore orchestration will apply directives in deterministic phases:
  1) create tab/window structure,
  2) apply tab layout mode and enabled layouts,
  3) apply detailed layout state,
  4) apply window focus, then tab focus.
- Into-current and spawn-new should be treated as two dispatch modes over one Session artifact contract; semantic parity is an explicit product requirement.
- Overlay window semantics remain first-class during replay and must not be collapsed into regular window behavior.
- The Restorer must continue to resolve the correct generation-scoped state artifacts for scrollback and program restore sidecars.
- Error reporting will prefer explicit, actionable restore failures over hidden behavior changes.
- Performance constraints are explicit: minimize extra kitty remote-control round-trips and avoid redundant parse/replay passes.

## Testing Decisions

- Good tests assert external behavior of Restore fidelity (observable tab count, window count, layout arrangement, focus outcomes, and restore success) rather than internal implementation details.
- Tests will target three layers:
  1) parser fidelity tests for layout directives and focus directives,
  2) replay-engine tests for directive ordering and id mapping,
  3) end-to-end Restore equivalence tests comparing into-current vs spawn-new outcomes for the same Session fixtures.
- Regression fixtures should include shell-only, nvim, tmux, mixed tabs, overlay windows, and gen-stamped state dirs.
- Prior art in the codebase includes existing parser tests, restore smoke/integration tests, and real-workflow fixtures used for save/restore validation; new tests should follow those patterns and style.
- Performance checks should be included for into-current Restore on representative light/typical/heavy scenarios.

## Out of Scope

- Redesigning Session file format.
- Replacing kitty native spawn-new Restore behavior.
- New UI workflows in picker overlays beyond error messaging and dispatch behavior.
- Non-kitty terminal support.
- Large refactors unrelated to restore fidelity.
- New feature work for save-time adapters beyond what is required for restore parity.

## Further Notes

- This PRD formalizes parity between into-current and spawn-new Restore as a user-facing contract.
- The current mismatch has two dimensions: semantic fidelity (layout/focus) and reliability (predictable execution path). Both are addressed here.
- If exact parity with native kitty behavior is impossible for a specific directive, the system should document the deviation and provide the closest deterministic behavior with a test proving it.
