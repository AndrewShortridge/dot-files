# Real Binary Benchmarks - PRD Index

This directory contains PRDs for adding real-binary performance benchmarks to ksession-rs.

## Overview

The goal is to add realistic save/restore benchmarks using real Kitty, nvim, and tmux binaries while keeping existing mock-based tests intact.

See [ADR 0007](../ksession-rs/docs/adr/0007-real-binary-benchmarks.md) for architectural decisions.

## PRDs

| # | Title | Depends On | Description |
|---|-------|------------|-------------|
| 01 | [Kitty Spawner Helper](01-kitty-spawner-helper.md) | - | Infrastructure for spawning real Kitty processes |
| 02 | [Fixture Builder](02-fixture-builder.md) | 01 | Building and persisting save state fixtures |
| 03 | [Save Benchmarks (Happy Path)](03-save-benchmarks-happy-path.md) | 01, 02 | Light, typical, heavy save scenarios |
| 04 | [Save Edge Cases](04-save-edge-cases.md) | 01, 02 | Dirty nvim, dead panes, crashes |
| 05 | [Restore Benchmarks](05-restore-benchmarks.md) | 02, 03 | Restore from fixtures using ready markers |

## Dependency Graph

```
PRD 01: Kitty Spawner
    │
    ├──────────────────┐
    │                  │
    ▼                  ▼
PRD 02            PRD 03
Fixture          Save Happy
Builder          Path
    │              │
    │              ▼
    │          PRD 04
    │          Edge Cases
    │
    ▼
PRD 05
Restore
```

## Running the Benchmarks

Once implemented, run with:
```bash
cargo test --release --test perf_save_real_kitty_light -- --ignored --nocapture
cargo test --release --test perf_save_real_kitty_typical -- --ignored --nocapture
cargo test --release --test perf_save_real_kitty_heavy -- --ignored --nocapture
cargo test --release --test perf_save_real_edge_cases -- --ignored --nocapture
cargo test --release --test perf_restore_real_light -- --ignored --nocapture
# etc.
```

## Notes

- All benchmarks use `#[ignore]` to avoid running in normal test suite
- Graceful skip if binaries unavailable
- Each PRD can be implemented independently (within dependency constraints)
