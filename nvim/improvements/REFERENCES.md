# Reference codebases for vault work

Other note apps and editors, kept as local source for comparing designs while
working on `lua/andrew/vault/`, its markdown ftplugin and the markdown
renderers. They are reference only: nothing in this config loads, requires or
builds them, and they matter to no other plugin. That is why they are listed
here and not in `AGENTS.md`.

Each is a shallow clone (latest commit only) in `~/references/`. To update one,
run `git -C ~/references/<name> pull`.

| Path | Commit | What it is | Where to look |
|---|---|---|---|
| `~/references/zed` | `6b72097302` (2026-11-15) | Zed editor, in Rust. The vault ports cited as "Zed's" in code comments come from here (`char_bag`, `summary_tree`, `watch_channel`, `event_coalescer`, `slot_map`). | `crates/`: `fuzzy`, `sum_tree`, `text`, `worktree`, `fs`, `markdown`, `markdown_preview`, `outline_panel`, `search`, `editor/src/display_map`, `journal` |
| `~/references/zennotes` | `bc3f57f` (2026-11-25, v2.93.0) | ZenNotes: keyboard-first notes kept as local Markdown files, with Vim motions (Electron desktop app and web app, in TypeScript). Its vault marker, `.zennotes`, is one of the project markers in `lua/andrew/utils/root.lua`. Its databases and queries are the model for the vault's next query engine (`ARCHITECTURE.md` Q2). | `packages/shared-domain/src/database*.ts` (databases, records, operations, transforms; ~2,070 lines with tests), `packages/app-core/src/components/Database*View.tsx` (table and board views, filter and column menus), `packages/app-core/src` (editor, navigation, notes, calendar, tasks), `packages/portable-vault`, `docs/` |
| `~/references/zennotes-tui` | `a8cf367` (2026-11-27, v0.19.0) | `zn`, ZenNotes' CLI and terminal app (`zn tui`), in Go, from `github.com/ZenNotes/tui`. Reads and writes the same vault formats as the desktop app; the closest model for a keyboard-only UI in Neovim. | `internal/database` (schema, operations, transforms, CSV), `internal/tui` (table and board screens, keys, overlays), `internal/vault` (parsing, tasks), `internal/search`, `internal/cli/commands_base.go`, `docs/shared-contracts.md` |
| `~/references/logseq` | `948163b` (2026-11-27, desktop 2.0.3) | Logseq `master`, in ClojureScript. It now stores notes in a database rather than Markdown files, so its storage layer does not carry over to a Markdown vault; its outliner, query and search ideas do. | `deps/` (`db`, `outliner`, `graph-parser`), `src/main/frontend` (`handler/`, `search/`, `components/`), `CODEBASE_OVERVIEW.md` |
| `~/references/ghostty` | `c77492e` (2026-11-28, 1.4.1-dev) | Ghostty terminal emulator, in Zig (`github.com/ghostty-org/ghostty`). Not a note app: kept as a model of long-lived code built from small, well-tested primitives with one owner each, and of a core library (`libghostty-vt`) kept apart from every platform front end. | `src/datastruct/` (`circ_buf`, `segmented_list`, `cache_table`, `intrusive_linked_list`, `split_tree`, `blocking_queue`), `src/terminal/` (`PageList.zig`, `page.zig`, `ref_counted_set.zig`, `Parser.zig`, `stream.zig`, `search/`), `src/lib_vt.zig` + `include/ghostty/vt/` (the C API boundary), `src/apprt/` (platform runtimes behind one interface), `HACKING.md`, `AGENTS.md` |

`~/references/zed` also holds three untracked notes of yours from earlier work
on Zed's Vim/Helix mode: `implementation-guide-for-helix.md`,
`visual-marks-code-reference.md` and `visual-marks-research.md`.

What has been taken from these so far: `ZED-IDEAS.md` (Zed),
`ZENNOTES-QUERIES.md` (ZenNotes' databases, workflows, planned live queries,
tasks and search), `OBSIDIAN-DATAVIEW-BASES.md` (Obsidian Dataview and
Bases tested against ZenNotes) and `QUERY-LANDSCAPE.md` (Datacore, Obsidian
Tasks, core search, Omnisearch, the Projects plugin, ZenNotes' handling of
each, and a census of the vault's own queries). Nothing has been taken from
Logseq or Ghostty yet.

`QUERY-LANDSCAPE.md` also read Datacore and Obsidian Tasks from scratch
clones in `/tmp/dvres/` (`datacore` at `1a83c5b`, `obsidian-tasks` at
`ba73fbf`, docs only). They are not kept in `~/references/`; clone them again
from `github.com/blacksmithgu/datacore` and
`github.com/obsidian-tasks-group/obsidian-tasks` if needed.
