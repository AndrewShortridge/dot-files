# Reference Codebases

Read-only shallow clones under `reference/` (gitignored). Use them as prior art when designing anything here: look up how they solve a problem before inventing a solution, and cite the file you borrowed from. Never edit, build, or import from them.

Distilled findings, with file-level evidence and what applies to this config: `docs/reference/README.md`. Read the relevant document there first; open the clone for details it doesn't cover.

| Dir | Upstream | What to learn from it |
|---|---|---|
| `reference/ghostty/` | [ghostty-org/ghostty](https://github.com/ghostty-org/ghostty) | Terminal core, renderer, IO threading, fonts, SIMD |
| `reference/ghostty/` (libghostty) | same repo | Embeddable C API over the same core |
| `reference/ghostling/` | [ghostty-org/ghostling](https://github.com/ghostty-org/ghostling) | Minimal terminal built on the libghostty C API (`main.c`) |
| `reference/zed/` | [zed-industries/zed](https://github.com/zed-industries/zed) | GPUI, shared-state ownership, incremental derived views |
| `reference/zen-term/` | [praxis-labs-io/zen-term](https://github.com/praxis-labs-io/zen-term) | macOS terminal on libghostty: panes, drawers, floats, workspaces, control protocol |

## Where to look

### Ghostty
- `src/terminal/` — `PageList.zig`, `page.zig` (contiguous page memory, offsets not pointers), `Screen.zig`, `Terminal.zig`, `Parser.zig`, `parse_table.zig` (precomputed VT state table), `ref_counted_set.zig`, `bitmap_allocator.zig`, `style.zig` (styles behind small ids).
- `src/termio/` + `src/renderer/Thread.zig`, `src/renderer/message.zig` — IO / render thread split, fixed-size messages, mailbox wakeups.
- `src/renderer/` — `generic.zig` over `Metal.zig` / `OpenGL.zig` backends chosen at build time; `State.zig` (lock, copy, release).
- `src/font/` — `SharedGrid.zig`, `SharedGridSet.zig` (ref-counted sets keyed by config), `Atlas.zig`, `shaper/`.
- `src/simd/` — vectorised UTF-8 decode, codepoint width, base64, with scalar fallbacks.
- `src/benchmark/`, `src/datastruct/`, `src/tripwire.zig` (failure injection).
- `AGENTS.md`, `HACKING.md` — upstream conventions.

### libghostty
- Headers: `include/ghostty/vt.h` + `include/ghostty/vt/` (libghostty-vt), `include/ghostty.h` (full embedding API used by the macOS app).
- C ABI shell: `src/terminal/c/` (`abi/`, `result.zig`, `ghostty-vt.map` symbol list), `src/lib_vt.zig`, `src/main_c.zig`.
- `PACKAGING-LIBGHOSTTY.md`, `dist/doxygen/`, `example/` — install layout, docs, usage samples.

### Zed
- `crates/gpui/` — app/entity ownership, weak handles, effect queue flushed after updates, executors.
- `crates/sum_tree/`, `crates/rope/`, `crates/text/` — persistent B-tree with summaries, O(1) snapshots.
- `crates/multi_buffer/`, `crates/editor/` (display map chain of incremental stages).
- `crates/terminal/`, `crates/terminal_view/` — terminal integration (alacritty_terminal) and rendering.
- `crates/project/`, `crates/worktree/`, `crates/fs/` — one store per concern, local/remote variants, fake FS.
- `AGENTS.md` — upstream conventions.

### ZenTerm
- `docs/architecture.md` — the `TerminalSurface` seam (`Sources/TerminalKit/TerminalSurface.swift`).
- `Sources/` — `TerminalKit`, `PaneKit`, `TabKit`, `ServerKit`, `ControlProtocol`, `ZenTerm`, `zen` (CLI).
- `docs/control-protocol.md`, `docs/nvim-navigator-protocol.md`, `docs/nvim-theme-protocol.md`, `docs/design-system.md`.
- `CLAUDE.md`, `docs/swift-conventions.md` — upstream conventions.

## Refresh

```sh
for d in reference/*/; do git -C "$d" pull --depth 1 --ff-only; done
```

Re-create from scratch:

```sh
mkdir -p reference && cd reference
git clone --depth 1 https://github.com/ghostty-org/ghostty.git
git clone --depth 1 https://github.com/ghostty-org/ghostling.git
git clone --depth 1 https://github.com/zed-industries/zed.git
git clone --depth 1 https://github.com/praxis-labs-io/zen-term.git
```
