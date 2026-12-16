# Ideas from the Zed codebase, and vault performance findings

Written 2026-11-27 by 10 read-only scouts. Eight compared a Zed area with its
vault counterpart: markdown preview, fuzzy matching and pickers, data
structures, worktree/fs, the display layer, outline and navigation, search,
and journal/tasks/paste. Two audited the vault's own edit path and its
startup path. Zed source: `~/references/zed` at `6b72097302` (2026-11-15);
the reference clones are listed in `REFERENCES.md`.

Nothing here is planned yet. Items that turn into work move to `ROADMAP.md`.
Anything already on the roadmap is left out, or marked as interacting with it.
Claims marked [INFERENCE] were not measured.

## Measured on this machine

Taken while the scouts were running:

| What | Value |
|---|---|
| Notes in the active vault | 205 `.md` files, 832 KB of markdown |
| Persisted index (`.vault-index/index.json`) | 552,599 bytes |
| `vim.json.decode` of that file | 5.1 ms per decode (mean of 10) |
| `idx:load()` (read + decode + rebuild the derived indexes) | 28.8 ms, on the main thread |

The vault already borrows a lot from Zed: `char_bag.lua`, `summary_tree.lua`,
`watch_channel.lua` (Zed's `watch`), `event_coalescer.lua` (`ready_chunks`),
`slot_map.lua` (`entity_map`), `structural_sharing.lua`, and dirty-range
tracking in `region_tracker`. Most of what remains are features rather than
data structures.

**Caveat for every in-buffer decoration below** (inlays, fold text,
virtual text). The default markdown backend is `md-render`
(`utils/markdown_renderer.lua:46`), and outside Insert mode its window shows a
separate rendered buffer, so a decoration placed on the source buffer is
visible only:

- while editing (Insert mode),
- in the source half of `:MdRender split`,
- under the `render-markdown` backend.

Each such item must say which buffer it draws in.

---

## Tier 1: small, concrete, low risk (S)

| # | Idea | Kind | Where | What to do |
|---|---|---|---|---|
| 1 | **O(1) count-capped LRU** | perf | `lru_cache.lua:16-46` | `M.new`'s `promote` does a linear scan plus `table.remove` on every hit, and eviction is `table.remove(order, 1)`, so both cost O(n) at sizes up to 5000 (`date_parse_max`; also `slug_max` 2000, `image_path_max`, `fold_state_max`). The same file already has an O(1) linked list (`new_weighted`, :104-290); build `M.new` on it with weight 1. Zed: `language_core/src/highlight_cache.rs` (the `lru` crate). The code was read and confirmed. |
| 2 | **Nanosecond mtime in change detection** | correctness | `vault_index_parser.lua:741`, `vault_index.lua:1397-1399` | Only `mtime.sec` is stored. Two writes in the same second that leave the size unchanged are missed by the mtime+size check. Also store `stat.mtime.nsec` and compare it. Zed: `fs/src/fs.rs:341,405-422` (`MTime(SystemTime)`). |
| 3 | **Kill superseded ripgrep processes** | perf | `search_filter/ripgrep.lua:213,534`, `search/advanced.lua:149-154` | `spawn_rg_async` returns a `cancel` handle that is never passed up. A search made stale by a new keystroke runs to completion and holds a slot of the process limit. Return it from `ripgrep_in_files` and call it where `is_stale` is checked, as `_active_eval_cancel` (:28-46) does. Zed: dropping the `Task` cancels it. |
| 4 | **Pasted images never overwrite each other** | bug | `images.lua:7-19` | The name is `img-<timestamp to the second>.png` and the shell redirect `>` overwrites. Two pastes within one second lose the first image. Append `-2`, `-3`, … while `fs_stat` finds a file. Zed: `editor/src/clipboard.rs:736` (`unused_image_path`). |
| 5 | **Cursor inside the alt text after an image paste** | UX | `images.lua:38-48` | Put the cursor at `col + 2` (inside `![]`) rather than after the link, as Zed's `![$1](file)$0` does (`clipboard.rs:340`). |
| 6 | **Rank wikilink completion by visits and folder** | feature | `completion_base.lua:397-401` | `sortText` is mtime only. Fold in `frecency.lua`'s visit score (:48-62; DB already loaded) and, as the first tiebreak, the shared-directory score of `link_utils.pick_closest` (:493-520) against the current note. Zed: `file_finder.rs:1068-1135` (history first), `fuzzy/src/paths.rs:70-82` (`distance_to_relative_ancestor`). |
| 7 | **Recall earlier queries with Up/Down in fzf** | feature | `search/live.lua`, `search/prompt.lua`, `command_palette.lua` | Pass `fzf_opts["--history"] = <stdpath("state")/…>`. fzf stores and cycles the history itself. This complements `search_history.lua`'s picker of executed queries. Zed: `command_palette.rs:209-293` (`QueryHistory`). |
| 8 | **Whole-word search** | feature | `search_filter/ripgrep.lua:17-80`, `search_query.lua` | No `--word-regexp` or `\b` exists anywhere. Add a word flag (e.g. `/pat/w`, plus a plain-text form) that becomes `--word-regexp`, and document it in `search/help.lua`. Zed: `project/src/search.rs:493-520`. |
| 9 | **Outline picker opens at the current heading** | UX + perf | `outline.lua:14-20,60-78` | Parse the heading query once at module level instead of on every call. Preselect the deepest heading above the cursor. Zed: `outline/src/outline.rs:323-390`. |
| 10 | **Size cap per entry in `WeightedCache`** | perf | `lru_cache.lua:133-152` | One oversized entry can evict a whole cache (`file_content_bytes` 5 MB, …). Add `max_entry_bytes` (default `max_bytes / 8`) and skip caching anything larger. Zed: `highlight_cache.rs:15-17,189-191`. |
| 11 | **Fold text that describes the fold** | UX | `ftplugin/markdown.lua:107-113` | `MarkdownFoldText` reads `first line (N lines)` for every fold. A code fence could show its language and line count, and a heading its open/total tasks. Zed: `crease_map.rs` `CreaseMetadata` / `FoldPlaceholder`. Do it after ROADMAP item 5 (folds). Caveat above applies. |
| 12 | **Double-click a link in the preview float** | UX | `preview.lua:248-264` | Bind `<2-LeftMouse>` to `follow_link(false)` next to `gf` / `K`. |
| 13 | **Ask which note an ambiguous link means** | correctness | `link_utils.lua:530-549` | When several notes share a basename, `pick_closest` chooses one silently. When the top two scores are close, ask through `engine.select()` instead. Zed: `lsp_locations.rs:159-182` opens a picker when there are 2 or more matches. |
| 14 | **Check whether the CharBag pre-filter ever runs** | perf | `config.lua:590-599` | `min_candidates_for_charbag = 500`. Wikilink candidates (205 notes + aliases) probably stay below that, so the ported CharBag filter likely never runs for the biggest source [INFERENCE]. Count the candidates per source, then set a threshold per source or document why the filter stays off. |
| 15 | **Reopen the last closed note** | feature | `event_dispatch.lua`, `preview/history.lua` | Push `{path, cursor}` onto a bounded ring on `BufDelete` of a vault buffer, and add `:VaultReopenClosed`. The ring logic already exists in `preview/history.lua`. Zed: `workspace/src/pane.rs:477` (`closed_stack`). |
| 16 | **New time-stamped heading in today's log** | feature | `navigate.lua` | `daily_now()`: open or create today's log, append `## HH:MM`, enter Insert mode. `capture.lua` covers only one-line bullets. Zed: `journal/src/journal.rs:62-100`. |

## Tier 2: medium (M)

**Correctness and the index**

- **Index symlinked notes and folders, with a loop guard.** `_walk_files`
  (`vault_index.lua:1327-1331`) and the watcher's scan
  (`engine_watcher.lua:233-253`) skip `ftype == "link"`, so symlinked notes and
  folders are **silently left out** of the index (checked: `fs_scandir_next`
  reports a symlink as `"link"`). For a link, `fs_stat` the target. Index a
  file normally; recurse into a directory while carrying a set of ancestor
  inodes, and skip any directory whose inode is already in it. This was doc
  42's concern, now real because symlinks would be followed. Zed:
  `worktree.rs:3078-3094,3288-3300` (`ancestor_inodes`).
- **Recognise renames made outside Neovim by inode.** Store `stat.ino`. In
  `_detect_changes`, pair a deleted path with a new path that has the same
  inode and size. Copy the parsed entry across instead of re-parsing it, and
  move the keys of pins, frecency and saved searches, which now become
  orphans. Zed: `worktree.rs:3261-3345` (`reuse_entry_id`).
- **Load the index on first vault use, not at every startup.** `init.lua:963-968`
  runs `idx:load()` + `build_async()` 50 ms after **every** start, even a
  session that never opens a note. That is 28.8 ms on the main thread plus the
  retained `files` table. Trigger it on the first vault `FileType markdown`, or
  on the first vault command. Risk: anything that reads the index before then
  (`<leader>vf` from a non-vault buffer, `get_name_cache`) must start the load
  and wait for it. Zed: the worktree scanner is created only when a project is
  opened.
- **Line references that survive edits (extmarks).**
  `task_kanban.lua:270-296` writes to the line number `task.line` captured when
  the board was built. If the loaded buffer was edited since, without being
  saved, the toggle can hit the wrong line. For a loaded buffer, keep an
  extmark per card and read its row back before writing. Zed:
  `text/src/anchor.rs`. **Fold this into ROADMAP item 11** (bulk ops), which
  writes the same way.

**Edit-path performance** (from the audit of the editing path; the handler
table is in agent output `VaultHotPathPerf`)

- **Compose line shifts before handing them out.** `line_tracker` returns one
  `LineShift` per edit. `transform_pipeline.lua:83-89` then calls three
  `shift_lines` per shift, each a scan over the cached lines
  (`line_parse_cache.lua:751-800`). Merge consecutive shifts first: S edits
  cost O(C) instead of O(S×C) during a paste or a held key. Put the
  renumbering shared by `line_parse_cache` and `semantic_resolution` into one
  `edit_patch.apply_line_shift` (`render_diff` keeps its own version, which
  also recreates extmarks). Zed: `text/src/patch.rs` (`compose`).
- **One buffer-change listener instead of three.** `line_tracker.lua:33`,
  `link_scan.lua:118` and `region_tracker.lua:285` each call
  `nvim_buf_attach` and redo the same row bookkeeping on every edit. Add one
  `edit_feed.lua` that attaches once per buffer and hands the event to every
  subscriber; `region_tracker` already works this way internally. Zed:
  `language/src/buffer.rs:3108-3122` (one `BufferEvent::Edited`).
- **Embed sync skips edits that cannot affect an embed.**
  `embed.on_text_changed` (`embed.lua:1311-1319`) starts its 500 ms timer on
  every edit in a file that has embeds. Check the changed ranges first, as
  `task_hierarchy` already does (`#invalid_ranges == 0`).

**Features**

- **Line bookmarks with labels.** `pins.lua` pins whole files only. Add
  `bookmarks.lua`, storing `{rel_path, lnum, line_text, label}` through
  `engine.json_store`. Re-find the line by its text when the file has shifted.
  An fzf picker lists them. Zed: `project/src/bookmark_store.rs:293-320`,
  `project_bookmarks.rs`.
- **Tick a task in the preview float.** `preview.lua:159,428` keeps the float
  read-only. Add a key that writes the checkbox to the source (the
  `set_task_status` logic, which moves to `task_ops.lua` in ROADMAP item 11)
  and re-renders the float. Zed: `markdown_preview_view.rs:1183-1233`.
- **Due-date countdown after `due::`.** Show `2d left` / `3d overdue` as
  virtual text through a pipeline consumer of inline-field tokens, using the
  day-difference calculation `task_notify.lua:17-68` already has. Zed: inlays
  (`display_map/inlay_map.rs`). Caveat above.
- **Reference count on block ids.** `(3 refs)` after a line ending in
  `^blockid`. The index already extracts `block_ids`
  (`vault_index_parser.lua:293`); count incoming `#^id` links per block. The
  file-level backlinks panel cannot show this.
- **Count of open tasks after each heading**, and for **ambiguous or aliased
  links**, the number of matches or the real note title (`rt.status` is
  already computed in `pipeline_consumers.lua:22-130`). Both only in the lines
  on screen.
- **Live cursor link in `:MdRender split`.** `md_render_cursor.lua` already maps
  a position between the source and the rendered view, but it runs only when
  the two are swapped. In split layout, a throttled `CursorMoved` in either
  window would move the other window's cursor to the same place.
- **Paste a bare URL as `[page title](url)`.** `utils/smart-paste.lua` wraps a
  URL around selected text only. With nothing selected, insert the URL, fetch
  `<title>` asynchronously through `url_validate.lua`'s rate-limited curl, and
  replace the URL with the link. Also detect image content on the clipboard
  (`wl-paste --list-types` / `xclip -t TARGETS`) so that one key handles an
  image, a URL or text. Zed: `clipboard.rs:258` (`paste_item`).
- **`path:line` in the file pickers.** Typing or selecting `Note.md:42` opens
  line 42. Today it works only in `outline.lua`'s hand-built entries. Zed:
  `util/src/paths.rs:524-641` (`PathWithPosition`).
- **Source-note variables in templates.** `source_file`, `source_line` and
  `source_link` in `engine_templates.lua` `BUILTIN_VARS`, set by `capture.lua`
  and `tasks.lua`, so that a note or task made from a line links back to it.
  Zed: `task/src/task.rs:154` (`ZED_FILE`, `ZED_ROW`).
- **Repair suggestion shown with the diagnostic.** Put `link_repair`'s best
  candidate in `diagnostic.user_data` and show it in the virtual text, so the
  common case needs no picker. Zed: `diagnostics/src/diagnostic_renderer.rs`.
- After ROADMAP item 5: **frontmatter folded by default**, its fold text a
  summary (`tags=…, status=…`); and **peek at a closed fold** in a float on
  `CursorHold`, without opening it (opening a callout fold writes the fold
  JSON).

## Tier 3: large (L/XL)

- **Results view built from excerpts.** One piece of infrastructure that would
  serve three proposals:
  - search results with N lines of context per match;
  - every broken link in the vault, with context;
  - backlinks with context.

  It is a scratch buffer of blocks per file, each tied to its source through
  extmarks. `:w` writes each changed block back to its source file. Zed:
  `multi_buffer` (`Excerpt`, `ExcerptAnchor`), `diagnostics.rs`,
  `project_search.rs`. Build it once in `vault/excerpt_buffer.lua`; each
  consumer is then small.
- **Find and replace across the vault, with a preview** (builds on the excerpt
  buffer). Nothing like it exists (`unlinked/wrapper.lua` does autolinking
  only). Zed: `project_search.rs:1407-1481`.
- **Outline panel in the sidebar** that follows the cursor and folds sections.
  The sidebar has backlinks, tags and meta panels only. Zed:
  `outline_panel.rs` (`reveal_entry_for_selection`, 50 ms debounce).
- **`.obsidian-ignore` (gitignore syntax) for the index.** Today the index
  skips directories only by name (`config.index.skip_dirs`). Use a stack of
  compiled matchers that skips a whole subtree once an ancestor matches. Zed:
  `worktree/src/ignore.rs` (`IgnoreStack`).
- **Parse on worker threads for a cold build**: first install, or a
  `SCHEMA_VERSION` bump. The parser uses no `vim.*`, and the
  `vim.uv.new_work` pattern exists in `jsonl/record_preview.lua`. Low value at
  205 notes; worth it only if the vault grows.

## Rejected

| Idea | Why |
|---|---|
| Mermaid rendering | md-render.nvim already renders Mermaid and PlantUML through `mmdc` / `plantuml`, its README says. Only the render-markdown backend lacks it. |
| Git history of a note | Already exists: `<leader>gf` (fzf `git_bcommits`, follows renames) and `<leader>gt` (CodeDiff file history). The vault is a git repo. |
| `rg --hidden --no-ignore` so search matches the index | The vault's `.gitignore` excludes only `.claude/`, `.tar.gz` and `.obsidian/workspace*`, never a note. |
| Asynchronous read of `index.json` | Reading 552 KB from the page cache costs well under the 5 ms decode. Deferring the whole load (Tier 2) is what pays. |
| Decoding JSON on a worker thread | `vim.json` does not exist in a worker's Lua state, and the result comes back only as strings. |
| Porting `SumTree` / `Rope` / CRDT anchors | `summary_tree.lua` already does the aggregation. Neovim keeps the line index in C. One user, so `changedtick` plus the index generation is enough. |
| Sizing the cache budgets from the vault | The caps are ceilings, not allocations, so they cost nothing. They are oversized for 832 KB, which means `memory_profiler`'s hit-rate alerts never fire; note that as a fact, nothing to fix. |
| One timer for the three `TextChanged` debounces | Saves about 2 timer resets per keystroke; no measurable gain. |
| Parallel directory scan, poll-watcher fallback, GFM slug dedup, data-URI images, choice placeholders in snippets | No gain at 205 local notes, already covered, or it would break existing `[[note#heading]]` links (slugs). |
