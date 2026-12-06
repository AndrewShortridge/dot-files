# Vault improvements roadmap

Written 2026-11-27, after the audit that deleted 53 docs whose work had already
been done. This file covers all 14 items still open. Each item's original
design doc stays next to this file. Those docs are months old, and their line
numbers, file names and some of their designs are out of date. **The plans
below were re-checked against the current code and replace the docs' designs
wherever the two differ.** Delete an item's doc, and its section here, once the
item is merged.

**The order of work is now `IMPLEMENTATION-ROADMAP.md`** (2026-11-28). It
ranks every open idea of every document, re-verified against the code, from
the biggest improvement to the smallest. It folds items 1–13 into its
programs and drops items 6a, 8, 9, 10 (standalone), 11b and 12 (standalone)
(its §3). The "Order" table below is kept for the item details, but its
order is superseded.

Design references: the Zed, ZenNotes and Logseq source clones listed in
`REFERENCES.md`. Ideas not yet planned are in `ZED-IDEAS.md` (performance)
and `ARCHITECTURE.md` (behaviour bugs, shared models, deduplication,
layering); its §13 says how its phases interleave with the items below.

Conventions every item follows (from `AGENTS.md`): descriptive names, a `desc`
on every keymap, the config code kept free of lua_ls diagnostics, fully
annotated specs (`---@type SpecHelper`), new highlight groups defined in
`colors.lua`, and messages logged through `vault_log` / `notify`, never raw
`vim.notify`.

## Order

| # | Item | Type | Effort | Risk | Depends on | Doc |
|---|---|---|---|---|---|---|
| 1 | Path validation for note creation | bug (safety) | M | low | — | `41-wikilink-auto-create-path-validation.md` |
| 2 | Index updates lost during a build | bug (data loss) | M | med | — | `37-fix-vault-index-concurrent-build-race.md` |
| 3 | Inline-field `::` parsing | bug | S | low | — | `46-fix-task-inline-field-parsing.md` |
| 4 | JSON store error logging | bug | S | low | — | `43-json-parse-error-logging.md` |
| 5 | Markdown fold consolidation | bug | L | med | — | `markdown_fold/01-…`, `02-…` |
| 6 | Quickfix + move-lines keymaps | feature | S | low | — | `38-add-missing-common-keymaps.md` |
| 7 | Search discoverability | feature | S–M | low | — | `39-improve-search-discoverability.md` |
| 8 | Recurrence patterns | feature | M | low | — | `40-extend-recurrence-patterns.md` |
| 9 | Per-tag colours | feature | M | med | — | `52-per-tag-color-customization.md` |
| 10 | Frontmatter schema (MVP) | feature | M (MVP) / L | low–med | — | `55-frontmatter-schema-system.md` |
| 11 | Kanban/timeline bulk operations | feature | L | med | 3 (shares the inline-field writer) | `35-kanban-bulk-operations.md` |
| 12 | Calendar week + agenda views | feature | XL | med | 8 (optional) | `37-calendar-agenda-week-view.md` |
| 13 | Bases: read Obsidian bases, later ZenNotes databases | feature | XL (5 phases; phase 1 L) | med | — | `BASES.md` |
| — | SQLite full-text index | feature | — | — | **deferred, no-go** | `36-sqlite-full-text-index.md` |

```mermaid
flowchart LR
  subgraph P1[Phase 1: bugs]
    B41[1 path validation] --> B37[2 index race] --> B46[3 inline fields] --> B43[4 JSON logging] --> F[5 folds]
  end
  subgraph P2[Phase 2: quick UX]
    K38[6 keymaps] --> S39[7 search help]
  end
  subgraph P3[Phase 3: features]
    R40[8 recurrence] --> T52[9 tag colours] --> FM55[10 schema MVP] --> KB35[11 bulk ops] --> C37[12 calendar views]
  end
  P1 --> P2 --> P3
  B46 -. inline-field writer .-> KB35
  R40 -. item shape in get_deadlines .-> C37
```

Items 1 to 4 are independent and touch different files, so they can be done in
parallel. Item 11 should come after item 3, so that its priority/due writer
uses the corrected inline-field pattern. Items 8 and 12 both extend the item
table in `calendar.lua`'s `add_date(...)`; if they are done together, make one
of them own that change.

## Open questions (answers needed before the marked items start)

1. **Item 7**: is the cosmetic rewrite of the help float wanted (Quick Start
   section, box title, `]`/`[` section jumps, width 68), or only the real gaps
   (`task-scheduled:` undocumented, the `KEYMAPS.md` rows missing)?
2. **Item 8**: should `:VaultRecurrenceBuild` be a read-only **quickfix preview**
   of upcoming occurrences (recommended), or the doc's generator that writes
   tasks into future daily logs? Also: support `fifth <weekday>` (skip the
   months that have none) or reject it?
3. **Item 10**: which note types get a schema after `task` / `meeting` /
   `concept`? Should the schema diagnostics be on by default?
4. **Item 12**: ship as two pieces of work (week view, then agenda)? Is
   filtering the agenda by tag required in v1, or is text + priority enough?
5. **Deferred**: do you agree that the SQLite index is a no-go for now? If so,
   what should make us revisit it: vault size or measured latency?

---

## 1. Path validation for note creation

Bug, safety. M. Risk low. Doc: `41-wikilink-auto-create-path-validation.md`.

**Problem.** `follow_link()`'s auto-create branch (`wikilinks.lua:316-337`)
falls back to `engine.vault_path .. "/" .. link .. ".md"` when
`engine.is_vault_path()` fails, then runs `mkdir` + `:edit`.
`is_vault_path` (`engine.lua:565-566`) is a bare `vim.startswith` on an
un-normalized string, so `{vault}/../../x` passes it. The audit found the same
flaw in three more places:

- `graph.lua:143-148` ("Create note"), which has no `is_path_like` pre-filter.
- `rename.lua:349-350,419-421`: the new name typed at the prompt can contain `../`.
- `autofile.lua:24-85`: `domain: ../../tmp` in frontmatter moves the note out of
  the vault (`link_utils.wikilink_display_name` returns raw text).

`engine_file_io.lua` `F.write_note` (~:174) takes `extract.lua`'s prompt text
as a relative path. `people.lua` `sanitize` and `quicktask.lua` are already safe.

**Design.** Add `engine.validate_vault_path(target, vault?) -> ok, reason`:

- `vim.fs.normalize` both paths, then compare prefixes with a trailing `/`, so
  `vault-other` does not match.
- `fs_realpath` the nearest ancestor that exists and check it against the
  vault's realpath. That catches escapes through symlinks and handles a vault
  root that is itself a symlink.
- Reject NUL bytes.

Gate the write sites with it and leave `is_vault_path` alone: it is on hot read
paths (highlighting, buffer gating). Do not strip `/` from link text, because
`[[Sub/Note]]` and `[[../Sibling]]` must keep working.

**Steps.**
1. `engine.lua`: `validate_vault_path` after `is_vault_path`; point
   `is_vault_path`'s doc comment at it.
2. `wikilinks.lua:316-337`: drop the fallback concatenation and validate before
   `mkdir` / `:edit`. On failure, `notify.vault_boundary_rejected(link, reason)`
   (a new helper in `notify.lua`) and return.
3. `graph.lua:143-148`: the same gate and notification.
4. `rename.lua` `do_rename`: validate `new_path` before the `filereadable`
   check and before any async work.
5. `autofile.lua` `get_expected_dir`: reject a segment containing `/` or `..`
   (fall back to the base dir). In `M.move`, validate `dest` before
   `vim.fn.rename`.
6. `engine_file_io.lua` `F.write_note`: validate before `ensure_dir`.

**Tests.** New `tests/wikilink_autocreate_path_validation_spec.lua`, using a
scratch vault (`vim.g.vault_path` set to `vim.fn.tempname() .. "-vault"`, as
`audit_vault_a_callout_clear_spec.lua:21-23` does). Cases:

- Accepts a path inside the vault.
- Rejects `/../escape.md`.
- Rejects the `vault-other/` prefix collision.
- A symlinked subdir: accepted when it points inside the vault, rejected when it
  points outside.
- `gf` on `[[../../../tmp/escape]]` warns and creates nothing.
- `[[Sub/New]]` still creates `{vault}/A/Sub/New.md`.
- Rename rejects `../x`.
- autofile with `domain: ../../tmp` never moves the note out of the vault.

## 2. Index updates lost during a build

Bug, data loss. M. Risk med. Doc: `37-fix-vault-index-concurrent-build-race.md`.

**Problem.** Every mutation of the index goes through `B.update_files_batch`.
At `vault_index_build.lua:614`, `if index._building then return end` silently
drops the update. The callers are `VaultIndex:update_file*`, `rename.lua`,
`graph.lua`, `people.lua`, `wikilinks.lua`, `invalidate_caches({scope="files"})`
and the watcher. The watcher (`engine_watcher.lua:90`) only invalidates caches
while a build runs, so a file saved externally during a build is not re-indexed
until the next full rebuild. There is no `remove_file` any more: a delete is an
`fs_stat` miss inside `update_files_batch`.

**Design.** Use a dedup set, `index._pending_update_paths: table<string, true>`.

- The guard adds the paths to the set instead of returning.
- The set is drained wherever `_building` goes back to false: the end of
  `_apply_staged` (`vault_index.lua:~757-797`) and the `on_error` path of
  `B.build_async` (`vault_index_build.lua:595`).
- The drain calls `update_files_batch` again, and that call re-stats each path,
  so creates, deletes and create→delete→recreate all settle to the state on
  disk. This is why the doc's per-path `"update"|"delete"` tags are not needed.
- A second `build_async` during a build is already merged into the running one
  by `request_coalescer.lua:149` (`index_pool`).

**Steps.**
1. `vault_index.lua` `VaultIndex.new`: the field and its `---@field` annotation.
2. `vault_index_build.lua:614`: add the paths to the set, then return.
3. `vault_index.lua`: `VaultIndex:_drain_pending_updates()` takes the keys,
   resets the set and calls `build_mod.update_files_batch`. Call it at the end
   of `_apply_staged`, after `_notify_update`.
4. `vault_index_build.lua:595`: drain after `_building = false`, before
   `reject(err)`.
5. `engine_watcher.lua:90-100`: always call `idx:update_files_batch(paths)`.
   Remember `was_building` and keep the `scope="all"` invalidation when
   `was_building or #paths > 10`.
6. Check that the drained `update_files_batch` cannot start a build itself; if
   it does, the drain must not re-enter `_apply_staged`.

**Tests.** Extend `tests/vault_index_snapshot_spec.lua`, and add an integration
spec on a real temp vault (the pattern of
`tests/inlink_outlink_unchanged_skip_spec.lua`):

- An update during a build is queued, not applied.
- The same path queued twice is queued once.
- A file deleted before the drain ends up removed from the index.
- Create→delete→recreate ends up at the final content on disk.
- The drain runs once, with `_building` already false.
- A failed build still drains.
- A second `build_async` does not re-run `_detect_changes`.

## 3. Inline-field `::` parsing

Bug. S. Risk low. Doc: `46-fix-task-inline-field-parsing.md`.

**Problem.** Two separate faults:

- `completion_inline_fields.lua:14,21,24` require `::%s+`, so `[due::2025`
  (no space, which Dataview allows) never offers completion.
- `inline_fields.lua` `make_delimited_field` (~:97) and `make_standalone_field`
  (~:187) compute `space_skip` as 0 or 1 only, so the highlight of
  `[due::  2025-01-01]` starts on a space.

The index parser (`vault_index_parser.lua`, `pat.INLINE_FIELD_*` in
`patterns.lua`) already uses `%s*` and is correct.

**Steps.**
1. In the three patterns, change `%s+` to `%s*`.
2. In both helpers, set
   `space_skip = #(line:sub(col_sep_end + 1):match("^%s*"))`. This runs once per
   matched field, so the scan counted by the byte-scan perf gate is unchanged.

**Tests.** Extend the spec that exercises `inline_fields.parse_line` with:

- `[due::2025-01-01]`: `col_val_start` is on the `2`.
- `[due::  2025-01-01]`: the value columns cover the date exactly.
- `status::active`: the same check for a standalone field.

Also extend `tests/completion_inline_fields_gate_bytescan_perf_spec.lua`:
`[status::` and `status::` now return items, and the existing no-trigger case
still asserts `match_count <= 4`.

## 4. JSON store error logging

Bug. S. Risk low. Doc: `43-json-parse-error-logging.md`. The `vault_index.lua`
half is already done (`:965-967`, `:1201-1205`).

**Problem.** These are the stores of frecency, pins, saved searches, search
history, callout folds and graph presets, plus the URL validation cache:

- `engine_file_io.lua:44-51` `json_store().load()` falls back to the defaults
  silently when the file is corrupt.
- `engine_file_io.lua:53-60` `save()` opens the file with `"w"`, which empties
  it, **before** calling `vim.json.encode` unprotected. An encode error
  therefore wipes the file on disk.
- `url_validate.lua:233-241` `load_cache()` and `:249-267` `_persist()` have the
  same two faults.

**Design.** Follow the `vault_index.lua` precedent: `vault_log.scope("file_io")`
and `.scope("url_validate")`, `log.warn` on a decode failure, `log.error` on an
encode failure, and **encode before `io.open`**. Do not keep `.corrupt` backups:
these are small caches that rebuild themselves, and nothing in the config keeps
backups today.

**Steps.**
1. `engine_file_io.lua`: the logger. `load()` gets separate messages for
   "decode failed" and "expected object, got <type>". `save()` does
   `pcall(vim.json.encode)` first and opens the file only on success.
2. `url_validate.lua`: the same for `load_cache()` / `_persist()`.
3. Leave `completion_citations.lua:86` (already notifies) and
   `user_templates.lua:140` (a deliberate two-step parse) alone.

**Tests.** New `tests/engine_file_io_json_store_spec.lua` and
`tests/url_validate_cache_spec.lua`, stubbing `vim.notify` the way
`mini_diff_spec.lua:241-256` does. Cases:

- A missing file returns the defaults with no message.
- Corrupt JSON returns the defaults and warns, naming the file.
- JSON that is not an object returns the defaults and warns.
- `save` then `load` round-trips.
- An encode failure (a function value) reports an error and **leaves the
  previous file's bytes on disk**.

## 5. Markdown fold consolidation

Bug. L. Risk med. Docs: `markdown_fold/01-markdown-fold-research.md` (background)
and `02-markdown-fold-implementation.md`. This plan replaces 02's
`fold_manager.lua` design.

**Problem.** Four faults:

1. `apply_callout_folds` (`plugins/render-markdown.lua:82-98`) sets
   `foldmethod=manual`, runs `normal! zE`, and recreates **only the callout**
   folds. Any note with a callout loses its heading, code-block and list folds
   in that window. Notes without callouts return early (`:201-205`) and are
   unaffected.
2. [INFERENCE, reproduce first] Under the default backend, `md-render`
   (`utils/markdown_renderer.lua:46`), the scheduled swap to the rendered view
   runs before the 50 ms `vim.defer_fn` in `render-markdown.lua:191-223`. That
   callback then sees another buffer and returns (`:194`). If so, the automatic
   collapse of `-` callouts, and the restore of saved state, never run when a
   file is opened.
3. Two implementations of the toggle: `ftplugin/markdown.lua:115-141`
   `smart_fold_toggle` and `render-markdown.lua:100-152` `toggle_callout_fold`.
4. Fold logic sits inside a renderer plugin's `config()` instead of the vault's
   `FileType markdown` dispatcher (`vault/event_dispatch.lua:177-203`).

**Design.** A new `lua/andrew/vault/markdown_folds.lua`, run **synchronously at
`FileType`** from `event_dispatch`, so it finishes before any scheduled
renderer swap.

- A note without callouts keeps `foldmethod=expr` (the treesitter `foldexpr`
  and `queries/markdown/folds.scm`).
- A note with callouts gets manual folds built from **both** sources: the
  ranges the treesitter `folds` query yields once, plus the callout ranges,
  nested by a sort-and-stack pass.
- Scope: **every markdown file**, in the vault or not (decided 2026-11-27,
  `ARCHITECTURE.md` Q7), as callout folds behave today. `markdown_folds` must
  not check `engine.is_vault_buf`; the vault's `FileType markdown` loader in
  `vault/init.lua:218` already fires for any markdown buffer.
- Rejected: 02's debounced `TextChanged` recompute, because it duplicates
  Neovim's incremental fold engine and races edits.
- Rejected: only fixing the timer, because that leaves fault 1 and keeps the
  logic tied to one renderer.

**Steps.**
1. `markdown_folds.lua`:
   - `compute_structural_regions` (the `folds` query, with trailing blank lines
     trimmed).
   - `compute_callout_regions` (from `callout_folds.get_all_blocks`).
   - `assign_levels`.
   - `apply(bufnr)`: return if there are no callouts; otherwise manual, `zE`,
     create the folds deepest first, the `-` / `+` defaults, then
     `callout_folds.restore`. Guard it with `w:vault_markdown_folds_tick`.
   - `toggle_callout`, merged from both existing implementations.
   - `on_ft_markdown(ev)`: the `<leader>mz` keymap, `apply`, and a `BufWinEnter`
     fallback for a second window on the same buffer.
2. `event_dispatch.lua:187-194`: call it.
3. `plugins/render-markdown.lua`: delete `apply_callout_folds`,
   `toggle_callout_fold` and the `VaultCalloutCollapse` augroup (~:75-226).
4. `ftplugin/markdown.lua:115-141`: `smart_fold_toggle` delegates to
   `markdown_folds.toggle_callout`. Lines 37-44 stay.
5. `callout_folds.lua`: no change; its public API is enough.
6. Check the Insert-mode guard of the callout-fold pass (`AGENTS.md`:
   `normal! zE` moving an end-of-line cursor under md-render's auto mode). Keep
   the guard if `apply` can run while Insert mode is active.

**Tests.** New `tests/markdown_folds_apply_spec.lua`, and rewrite
`tests/callout_fold_skip_empty_spec.lua` to call `apply()` itself. Cases:

- No callouts: `foldmethod` stays `expr` and headings fold.
- A heading plus a `[!NOTE]-`: the callout is closed **and the heading still
  folds**.
- `-` is closed and `+` is open.
- A saved toggle survives `apply()` running again.
- A scratch buffer outside the vault still gets folds.
- A second window gets its own folds.

## 6. Quickfix + move-lines keymaps

Feature. S. Risk low. Doc: `38-add-missing-common-keymaps.md`. `<C-Arrow>`
resize is already done (`core/keymaps.lua:110-113`).

**Steps.** In `lua/andrew/core/keymaps.lua`:

1. A `-- Quickfix Navigation` block next to `]d`/`[d`: `]q` / `[q` run
   `<cmd>cnext<CR>zz` / `<cmd>cprev<CR>zz`. Markdown's buffer-local `]q`/`[q`
   (blockquote motions, `utils/md-textobjects.lua:668-669`) take precedence
   there; say so in a comment.
2. A `-- Move Lines` block in mode **`"x"`**, not `"v"`: `"v"` also covers
   Select mode, where typing `J` or `K` would move lines. Make it count-aware,
   as LazyVim is:
   `:<C-u>execute "'<,'>move '>+" . v:count1<CR>gv=gv` and
   `:<C-u>execute "'<,'>move '<-" . (v:count1 + 1)<CR>gv=gv`.
   Visual `J` (join) is still `gJ`. Visual `K` (keywordprg) is given up.

**Tests.** Test behaviour, not the rhs strings:

- In a scratch buffer, select lines 2-3 and feed `J`: the lines move down and
  stay selected.
- `K` moves them up. `2J` moves them two lines.
- With a quickfix list of 3 entries, `]q` goes to the next entry.

Put these in a new `tests/core_keymaps_misc_spec.lua`. Docs: in `KEYMAPS.md`,
add the bracket navigation row (noting the markdown override) and the core
table row.

## 7. Search discoverability

Feature. S (gaps only) or M (with the help-float rewrite). Risk low. Doc:
`39-improve-search-discoverability.md`.

**Problem.**

- `task-scheduled:` is parsed (`search_query.lua:162-175`, matched in
  `search_filter/match_task.lua:243`) but documented nowhere: not in
  `search/help.lua`, `search/advanced.lua:49-53` `SEARCH_HEADER`, or
  `search/prompt.lua:40-46`. Every other operator is documented correctly.
- `KEYMAPS.md` (repo root; the doc calls it `KEYMAPS-REFERENCE.md`) has no
  `<leader>vfA` / `<leader>vfH` rows and no `:VaultSearch*` commands.

**Steps.**
1. `search/help.lua` Task Filters: add `task-scheduled:this-week`.
2. `KEYMAPS.md` `<leader>vf` table: add `vfA` (advanced, live) and `vfH`
   (search history).
3. `KEYMAPS.md` User Commands: add `:VaultSearchAdvanced`,
   `:VaultSearchAdvancedLive` and `:VaultSearchHelp`.
4. Only if open question 1 says yes: the float rewrite (Quick Start, section
   jumps), keeping `ui.create_float_display`.

**Tests.** In `tests/search_query_spec.lua`, a `task-scheduled:this-week` query
filters on scheduled date, unless that is already covered. No test asserts the
help text.

## 8. Recurrence patterns

Feature. M. Risk low. Doc: `40-extend-recurrence-patterns.md`.

**Problem.** `recurrence.parse_rule` (`recurrence.lua:9-62`) returns nil for
"every other …", "every mon, wed, fri" and "every 2nd tuesday" / "last friday".
The task then silently stops recurring. `next_date` (`:70-120`) has no branch
for weekday-anchored rules.

**Design.** Two new rule types:

- `weekly_on {n, weekdays[]}`.
- `monthly_ordinal {n, ordinal (1-4 or -1 = last), weekday}`.

Plus sugar: `every other X` sets `n = 2`, and bare `every N months` is allowed.
Branches go most specific first. Use `date_utils.days_in_month` /
`first_weekday` (Mon=1..Sun=7) and none of the doc's re-implemented helpers.
None of the callers (`tasks.lua` `cycle_task`, `task_kanban.lua:302-307`,
`vault_index_parser.lua:465`, `search_filter/match_task.lua:204-226`) inspect
the rule's type, so nothing else changes.

Correction to the scout plan: the 1st to 4th weekday exists in every month.
Only a **5th** can be missing. That edge case exists only if `fifth` is
accepted (open question 2); then "skip to the next month that has one".

**Steps.**
1. `recurrence.lua`:
   - `WEEKDAY_NUMS` and `ORDINAL_WORDS` (+ `fifth` if accepted).
   - `parse_day_list` (case-insensitive, abbreviations, dedup + sort, nil if any
     token is unknown).
   - The new `parse_rule` branches, and a `---@class RecurrenceRule`
     annotation.
   - The `weekly_on` and `monthly_ordinal` branches of `next_date`.
2. `recurrence.lua`: `M.build_occurrences(rule, from, to, opts)`, a pure
   function capped at 500 iterations.
3. `init.lua`: `:VaultRecurrenceBuild [--from D] [--to D]`, loaded through
   `lazy_mod` next to `VaultRenamePreview` (`:517-531`). It reads
   `task_utils.get_raw_tasks()` and fills the quickfix list with one entry per
   upcoming date. It also gets a palette entry. The read-only form is the
   recommended one; see open question 2.

**Tests.** Extend `tests/task_logic_spec.lua`. Parsing cases:

- `every other day`, `every other week`.
- `every week on Monday`; `every 2 weeks on mon, wed` (deduped and sorted).
- `first Monday` and `last Friday`.
- `every other month`, `every 3 months`.
- Unknown words give nil.

`next_date` cases: the next weekday in the same week, and one in the next cycle;
first and last weekday for each weekday that day 1 can fall on; Dec→Jan. And
`build_occurrences`: the count over a window, and the cap on an `n = 0` rule.

## 9. Per-tag colours

Feature. M. Risk med (dynamic highlight groups). Doc:
`52-per-tag-color-customization.md`.

**Problem.** `tag_highlights.lua:18-64` resolves colour only through prefix
`categories` (`find_tag_category`), so a single tag cannot be coloured.
`find_tag_category` has three consumers: `pipeline_consumers.lua:160-161`
(buffer), `sidebar_tags.lua:70`, and `tag_tree.lua:31` (fzf, through a fixed
`HL_TO_ANSI` table).

**Design.** A new `config.tag_highlights.tag_colors`, checked inside
`find_tag_category` before `categories`. It returns the same
`{prefix, highlight}` shape, so no consumer changes.

- Values: either a highlight-group name (no new group is created), or an
  attribute table whose `fg` / `bg` / `sp` are hex or `"palette.<key>"` (read
  live from `colors.palette`; there is no `colors.get`). An attribute table
  creates **one** `VaultTagCustom_<key>` group per config entry, which keeps
  well clear of Neovim's highlight-group limit.
- Matching is hierarchical at `/` boundaries: `urgent` covers `urgent/high`,
  not `urgentcase`. The longest key wins.
- Build lazily when the table identity changes, as the `_category_memo_src`
  pattern does.

**Steps.**
1. `config.lua` (in `M.tag_highlights`, ~:186): `tag_colors = {}`, documented.
2. `tag_highlights.lua`: `build_tag_color_entries`, lazy rebuild in
   `find_tag_category`, and a `ColorScheme` autocmd in the `VaultTagHL` group.
3. `ansi.lua`: `hex_to_ansi_fg`. `tag_tree.lua` `colorize_tag`: for
   `VaultTagCustom_*`, read `nvim_get_hl(...).fg`, falling back to magenta.

**Tests.** New `tests/tag_highlights_per_tag_color_spec.lua`. Cases:

- A string value resolves to that group and creates no group.
- A table value creates `VaultTagCustom_urgent`.
- `urgent/high` inherits the colour; `urgentcase` does not.
- `status/blocked` beats `status`, and beats a `categories` prefix.
- Swapping the table rebuilds the entries.
- `palette.<key>` resolves.

Keep the FIX1 memo cases in `tests/memo_cleanups_pass_spec.lua` green.

## 10. Frontmatter schema (MVP)

Feature. M for the MVP, L in full. Risk low (MVP); med if the diagnostics are on
by default. Doc: `55-frontmatter-schema-system.md`. **Keep the doc after the
MVP** for phases 3-4.

**Problem.** The status / priority / maturity / type lists are written out in
four places:

- `config.lua:292-298`
- `config.lua:551` `search.field_enums`
- `frontmatter_editor/type_utils.lua:5-10` `CYCLE_FIELDS`
- `completion_base.lua:658-666` `known_field_values`

Nothing validates them. The `type:` values the templates actually write
(`project-dashboard`, `area-dashboard`, `financial-snapshot`, `journal-entry`,
`recurring-task`, …) barely overlap `config.note_types`. The schema **cannot be
derived from `templates/*.lua`**: they build frontmatter by string
concatenation.

**Design.** A hand-written `config.frontmatter_schema` (`_default`, `task`,
`meeting`, `concept`, using the templates' real `type:` strings) and a thin
`frontmatter_schema.lua`. Validation is a diagnostic namespace, kept live the
way `linkdiag.lua:599-646` does it (on the `User VaultCacheInvalidate` event,
with `fm_parser.parse_buffer_cached`), at severity WARN. A type with no schema
gets no errors. `search.field_enums` stays separate: it is vault-wide, with no
note type to look at.

**Steps.**
1. `config.lua`: the schema table and an enable flag.
2. `frontmatter_schema.lua`: `get_schema`, `get_required_fields`,
   `get_missing_fields`, `get_field_enum`, `validate`, the diagnostics and
   `setup()`.
3. `completion_base.lua:658` and `type_utils.lua` `CYCLE_FIELDS`: read the enums
   from the schema.
4. `init.lua:253`: `frontmatter_schema.setup()` next to `linkdiag.setup()`.
5. Later phases (not in the MVP): default frontmatter when a note is created,
   and missing-field UI in the frontmatter editor.

**Tests.** New `tests/frontmatter_schema_spec.lua`. Cases:

- The type schema merges over `_default`.
- `get_required_fields` returns the required names.
- A missing required field gives an error.
- A bad enum value gives a message listing the allowed values.
- A type with no schema gives no errors.
- `known_field_values().status` is unchanged.

## 11. Kanban / timeline bulk operations

Feature. L. Risk med. Doc: `35-kanban-bulk-operations.md`.

**Problem.** `task_kanban.lua:702,724` (`m`/`M`) change one task at a time
through a local `set_task_status` (`:271-325`). `task_timeline.lua` has no
mutations at all. There is no selection and no undo.

**Design.**

- A new `task_ops.lua` holds `task_key`, `set_task_status` (moved out of the
  kanban), `set_task_priority` / `set_task_due` (through one bracket-field
  writer that uses `pat.INLINE_FIELD_BRACKET`, after item 3), and
  `bulk_apply(tasks, mutate)`. Both views require it; no view requires another.
- `bulk_apply` groups tasks by file and works bottom-up within each file, so
  the lines a recurrence inserts do not shift the tasks still to come. Edits to
  one file are joined with `:undojoin` and written once.
- **Undo is the buffer's own undo.** Our stack records only which buffers a
  batch touched, and `u` runs `silent undo` in each, then writes. That also
  removes recurrence-inserted lines, which the doc's design admits it cannot.
  Risk: the history is lost if the buffer is wiped in between (no
  `'undofile'`). Then report it and drop that stack entry.
- Selection highlight in the kanban is limited to the card's column
  (`(col_index-1)*(col_width+3)`), not the whole row.
- `VaultKanbanSelected` / `VaultTimelineSelected` go in `colors.lua`.

**Steps.**
1. `task_ops.lua` (new); delete the kanban's local `set_task_status`.
2. `task_kanban.lua`:
   - `selected` and `undo_stack` in the state, and a selection namespace.
   - `<Space>` toggles a card, `V` selects the column, and `<Esc>` clears the
     selection first.
   - `bm` / `bp` / `bd` set status / priority / due, through `vim.ui.select` /
     `vim.ui.input`.
   - `u` undoes and `?` shows help; the window title shows the selection count.
   - Invalidate `_kanban_cache` once per batch.
3. `task_timeline.lua`: the same, with row-wide highlights (one task per row),
   invalidating `_timeline_cache` and `_render_cache`.
4. `config.lua` `M.kanban`: `bulk_confirm = true` and `max_undo_stack = 20`.

**Tests.** New `tests/task_bulk_ops_spec.lua` on temp files (stub `vault_log` as
`tests/audit_vaultc_tasks_spec.lua:24-29` does). Cases:

- Priority / due are inserted, replaced and removed.
- Three recurring tasks in one file give the right 6 lines (processed
  20→15→10).
- `task_key` stays the same across a re-render.
- Undo restores the file's bytes **and** removes the inserted recurrence line.
- The kanban selection range stays inside its column.
- Bad input changes nothing.

## 12. Calendar week + agenda views

Feature. XL; consider doing it as two pieces (open question 4). Risk med. Doc:
`37-calendar-agenda-week-view.md`.

**Problem.** `calendar.lua` has a single month renderer (`render_calendar`,
:278-440). There is no linear view of deadlines across several days.

**Design.**

- A `state.mode` ("month" / "week" / "agenda") over the same state, the same
  `get_deadlines()` / `_deadline_cache`, and the same
  `ui.apply_incremental_render`. That last one already redraws the whole buffer
  when the line count changes, so the doc's hand-written redraw is not needed.
- `render_month` / `render_week` / `render_agenda` each return
  `{lines, highlights, item_positions}`.
- `week_bounds` is built on `date_utils.days_since_monday`; weeks start on
  Monday, so there is no `week_start` option.
- Agenda v1 filters by text + priority. A tag filter needs a file→tags lookup
  (`idx:snapshot_files()[file].tags`), because `filter_utils.get_tags` does not
  exist.

**Steps.**
1. `scan_single_file_dates` (:160-233): add `priority` and `status` to the item
   table.
2. Rename `render_calendar` to `render_month`. Add `week_bounds`, `render_week`
   and `render_agenda`, exported as `M.*` so they can be tested.
3. `M.calendar` state (:477-497): `mode`, `selected_day`, and the agenda fields.
   The float size depends on the mode, within the screen
   (`ui.get_screen_dims`).
4. `redraw` (:510-528) dispatches on the mode. `switch_mode` resizes the float
   and syncs the month.
5. Replace the inline keymaps (:696-724) with `set_keymaps(buf, state)`:
   - `m` / `w` / `a` pick a mode, `v` cycles them, `t` goes to today.
   - `h` / `l` / `H` / `L` and `j` / `k` depend on the mode.
   - `<CR>` opens the day (month) or the item (week / agenda).
   - The agenda adds `f` / `F` / `+` / `-`.
   - These clash with none of the current `h l H L j k <CR> q <Esc>`.
6. `config.lua` `M.calendar` (:684-706): `default_view`, `agenda_days = 14`,
   `agenda_hide_empty` and `week_col_width`. Reuse the existing
   `VaultCalendarDeadline` / `VaultCalendarDim` groups rather than adding new
   ones.

**Tests.** New `tests/calendar_views_spec.lua`; `calendar_dates_spec.lua` keeps
to pure date logic only. Cases:

- `week_bounds` for a mid-week date, for a Monday, and for Dec 29 2025 →
  Jan 4 2026.
- Two items on one day are ordered by priority.
- The overdue bucket holds only dates before today.
- `agenda_hide_empty` hides empty days.
- The text and priority filters include and exclude correctly.

Docs: the calendar section of `lua/andrew/vault/README.md`.

## 13. Bases

Feature. XL; phase 1 (an engine and a buffer that shows one view of an
Obsidian base) is L. Risk med. Doc: `BASES.md`, which holds:
- the methodology adopted on 2026-11-28;
- the architecture: one format-free `Base` model, a `RowSource` port, codecs
  per format, a pure engine, and surfaces separated from it;
- the phases, and in §12 the interfaces phase 1 is to be built against (not
  started).

Since the owner's decision of 2026-11-28 (B7), Bases is the only query
method. The plan now also includes:
- **phase 0:** stop running `dataviewjs`, and make callout tasks tasks
  everywhere (B9);
- **phase 3:** task views (Tasklines' layouts, B8 decided);
- **migration (M):** every Dataview query in the vault and the templates
  becomes a base;
- **removal (R):** `query/` and its commands are deleted (`BASES.md` §13).

Related work:
- It shares a property-type registry with item 10.
- Its board layout replaces item 11's kanban in the "later" phase.
- `VAULT-FIT.md` §8 lists the index prerequisites to do before phase 1: the
  link resolver, leaf tags, empty keys, inline arrays, a public generation
  and a `.base` change signal. It also lists the urgent bugs F1–F29.

## Deferred: SQLite full-text index (no-go)

Doc: `36-sqlite-full-text-index.md`. Keep the doc as the record of the decision.

- **No binding exists.** No sqlite plugin is installed and there is no FFI code.
  The only raw materials are `/usr/lib/x86_64-linux-gnu/libsqlite3.so.0` and
  `~/miniconda3/bin/sqlite3`.
- **The vault is small.** The active vault (`engine.lua` "Main",
  `~/Documents/Obsidian-Vault`) holds **495 `.md` files, 3.2 MB of markdown**
  (measured 2026-11-28). The doc's numbers assume 1000-2000+ notes.
- **The doc's bottleneck has since been fixed.**
  - `search_filter/ripgrep.lua` runs ripgrep asynchronously, limited by a
    semaphore. It streams the output and stops the process early, runs the
    branches of an OR in parallel, and narrows the right side of an AND to the
    left side's files.
  - `search/live.lua` caches parsed queries, and reuses the previous result
    when the new query only extends it.
  - The results header already shows `elapsed_ms`.
- **Revisit when:** live search is visibly slow. The cheap trigger is to log
  through `vault_log` when `elapsed_ms` goes over 150 ms (`search/live.lua:109`),
  the same value as the live-search debounce. Fix item 2 first: an FTS index
  would face the same build race.
- Update the doc's `Status:` line to "Deferred (no-go)" and copy these findings
  into it when this is confirmed.
