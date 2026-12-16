# Vault architecture review

Written 2026-11-27 by 19 read-only scouts plus spot checks, over all of
`lua/andrew/vault/`: 228 files, about 69,000 lines. Fourteen scouts each took
one area (index, engine and bootstrap, links, embeds and preview, tasks,
query DSL, js2lua, search, graph, completion, decoration, UI, infrastructure
primitives, templates). Five took one concern across the whole tree:
duplicated markdown parsing, duplicated utilities, domain language, layering,
and runtime cost.

Nothing here is planned yet. `ROADMAP.md` holds planned work and
`ZED-IDEAS.md` holds performance ideas; neither is repeated here, and an item
that touches one of them says so. Items that turn into work move to
`ROADMAP.md`.

**How the claims were checked.** Findings marked **(verified)** were
re-checked in the code or with a headless probe during the review (§11 lists
the probes). Everything else is from a scout's reading, with file:line
evidence that was correct on 2026-11-27 but has not been re-read since. Claims
marked [INFERENCE] were not checked at all.

Item IDs: `B` behaviour bug, `L` language, `M` shared model, `D`
deduplication, `A` architecture, `P` performance, `T` tests, `X` dead code or
stale documentation, `Q` decision for the owner.

## Contents

1. Overall picture
2. Behaviour bugs found during the review
3. Ubiquitous language
4. Shared models
5. Deduplication catalogue
6. Architecture and layering
7. Infrastructure primitives
8. Performance
9. Test gaps
10. Dead code and stale documentation
11. Measurements and probes
12. Decisions
13. Suggested order
14. What to keep as it is
15. Corrections to scout output

## 1. Overall picture

**The foundations are better than the features built on them.** `config`,
`patterns`, `vault_log`, `notify`, `resource_cleanup`, `date_utils`,
`link_utils`, `slug` and the `VaultIndexEntry` model are small, consistent
and widely reused. The problems are above that layer:

- **One concept, several implementations that disagree.** A tag means
  different things to the index and to the buffer highlighter (B1). The
  meaning of "done" depends on the module (B12). There are four name→path
  resolvers (B5). The Dataview source grammar has two parsers (B4). None of
  this is cosmetic: each pair already gives different answers on real input.
- **No shared models above the index.** A note has three shapes
  (`VaultIndexEntry`, the query engine's `Page`, `ConnectionNoteData`), a link
  has none (each consumer re-shapes `parse_target`'s table), and a task's
  state vocabulary is half config-driven and half hard-coded.
- **Stateful markdown scanning is hand-rolled everywhere.** The single-line
  patterns are central in `patterns.lua`, but "am I inside a fence /
  frontmatter / heading" loops exist 9, 4–5 and 3 times.
- **God modules at the composition root.** `init.lua` (1518 lines) registers
  about 150 user commands, 131 palette entries and 233 keymaps, mostly as a
  hand-written triple per feature. `engine.lua` is a service locator for 10
  concerns, including fzf-lua option builders. `vault_index.lua` (2154 lines)
  holds 7 responsibilities.
- **The domain and the UI share files.** 37 top-level feature files call
  `vim.keymap.set` next to their domain logic; there is no seam to test the
  logic without the UI.
- **A large decoration pipeline whose output is often not on screen.** The
  default markdown backend is md-render, so outside Insert mode the window
  shows a separate rendered buffer. Highlights, embeds, footnotes, autolink
  hints and task-hierarchy text on the source buffer are visible only in
  Insert mode, in the source half of `:MdRender split`, or under the
  render-markdown backend (Q1).
- **Infrastructure built ahead of need.** Of 28 primitives, `rate_limiter`
  (280 lines) and `batch_drain` each have one caller, `summary_tree` (506
  lines) has one caller and no measurement justifying it at 205 notes, and
  there are four "is this cache entry still valid" models.

Target layering (arrows are allowed dependencies; nothing points up):

```mermaid
flowchart TD
  entry["Composition root<br/>init.lua: feature table + registrar"]
  ui["UI<br/>sidebar, pickers, floats, kanban, calendar views"]
  adapters["Adapters<br/>fzf-lua picker, blink sources, md-render / render-markdown, Snacks images"]
  services["Services<br/>vault index, file watcher, stores, ripgrep runner, event dispatch"]
  domain["Domain (pure, no vim.api)<br/>note, link, task, note type, query and search evaluation"]
  syntax["Markdown syntax<br/>patterns, fence, frontmatter, heading, callout, tag, block id"]
  infra["Infrastructure<br/>caches, schedulers, coalescers, interning"]
  config["config"]
  entry --> ui
  entry --> adapters
  entry --> services
  ui --> adapters
  ui --> services
  ui --> domain
  adapters --> services
  adapters --> domain
  services --> domain
  services --> infra
  domain --> syntax
  syntax --> config
  infra --> config
```

## 2. Behaviour bugs found during the review

The cheapest high-value work in this document. Each one is a case where two
parts of the vault disagree today.

| # | Bug | Evidence | Fix | Effort |
|---|---|---|---|---|
| B1 | **The index and the buffer highlighter disagree on what a tag is** (verified by probe). `**#project**`, `#fff` and `#2024review` are tags to the index (`patterns.gmatch_tags`), so they appear in completion, the tag tree and search, but `line_parse_cache` never highlights them or makes them navigable. | Index: reject-list boundary `patterns.lua:48-51,234-256`. Buffer: allow-list boundary `line_parse_cache.lua:43-47`, CSS-hex exclusion `:49-55`, a must-start-with-a-letter rule `:96-97` (LPeg) and `:300` (legacy). | Decided (Q5): the index's rule plus the hex-colour exclusion, as `CONTEXT.md` defines **Tag**. Put it in the syntax layer and give LPeg a compiled form of the same rule. `#fff` then stops being a tag in the index too, so diff the tag counts on the real vault before landing. Pin the four probe lines in a spec. | M |
| B2 | **Deferred tasks `- [>]` are not task tokens** (verified by probe): the buffer tokenizer hard-codes the marks `[ xX/-]`, while `config.task_states` includes `>`. The `task` token itself appears to have no consumer (grep found none), so the likely fix is deleting it. | `line_parse_cache.lua:132,327,405,501` (4 copies of the literal), `config.lua:32-38`. | If the `task` token is unused, delete the 4 sites; otherwise build the mark set from `config.task_states`. | S |
| B3 | **Cache warming uses the wrong key for block links and aliased embeds** (verified): `[[Note^blk-1]]` warms `"Note^blk-1"` and `![[Note\|alias]]` warms `"Note\|alias"`, neither of which resolves, so the warm does nothing. | `cache_warming.lua:92,100`: `^([^#^]+)` is missing `\|` and `^([^#\|]+)` is missing `^`. | Use `link_utils.parse_target(inner).name` for both. | S |
| B4 | **`dv.pages()` drops `!` and parentheses** (verified): a second hand-written source parser in `query/api.lua` skips any token it does not recognise, so `dv.pages("!#tag")` quietly means `dv.pages("")`, while a DQL `FROM !#tag` works. | `query/api.lua:354-431` (`parse_atom`/`parse_source`, exported at `:888`) vs `query/parser/source.lua`. | Delete the copy; call `query/parser/source.lua`. Add `!#tag` and `(#a OR #b) AND "F"` cases to `tests/query_source_index_parity_spec.lua`. | S |
| B5 | **`:VaultLinkCheck` and `gf` can pick different files for an ambiguous name** (verified): linkcheck takes `resolve_name(...)[1]`, while following a link uses `pick_closest` (proximity). It can report a heading as missing that exists in the file `gf` would open. | `linkcheck.lua:41-52` vs `link_utils.lua:531-549`. Other direct `resolve_name` callers: `cache_warming.lua:114`, `filter_utils.lua:92`, `stats.lua:108,110`, `search/completion.lua:161`. | One "best single match" API (`resolve_note_via_index`); keep `resolve_name` only for callers that want every candidate (M2). | S |
| B6 | **Accepting an autolink hint ignores aliases** (verified): the inline hint writes `[[text]]`, while the same mention accepted from `:VaultUnlinked` writes `[[Note\|text]]`. | `autolink.lua:215,265` vs `unlinked/wrapper.lua:56-65`. | Call `wrapper.build_wikilink_text` from `autolink`. | S |
| B7 | **Wrong LSP completion kinds** (verified against the LSP enum): `Variable = 10` (Property), `File = 18` (Reference), `Reference = 22` (Struct). The citation source uses its own correct `18`, so wikilinks and citations show different icons for the same kind of item. | `completion_base.lua:16-24`, `completion_citations.lua:36`. | Use the real values (6/17/18); delete the citation copy. Check blink's icon map before and after. | S |
| B8 | **`config.footnotes.render = false` ("opt-in") is never read** (verified): footnotes always render (`M.enabled = true`). Every sibling highlight module binds `enabled` to config. | `config.lua:125-138`, `footnotes.lua:14`, registration `footnotes.lua:791`. | Decided (Q4): opt-in. `M.enabled = config.footnotes.render`, so footnote virtual text is off until turned on; the runtime toggle stays. Wire or delete `auto_render` ("auto-render on BufReadPost, only when render = true"), which is not read either. | S |
| B9 | **The guard leak detector can never be turned on** (verified): it reads `config.guards`, which does not exist. | `guard.lua:29,55`; `config.lua` has no `M.guards`. | See X5 (delete `guard.lua` or add the config). | S |
| B10 | **Ad hoc ripgrep scans ignore the search exclusions** (verified: none of `navigate.lua`, `rename.lua`, `linkcheck.lua` require `search_exclude`), so broken-link, URL and review scans include `.obsidian/` and `Templates/` matches that every picker hides. | 6 sites, listed in D10. | Decided (Q3): scans skip `.obsidian`, `Templates` and `.zennotes` (the **Excluded directories** of `CONTEXT.md`). Done 2026-11-27: `.zennotes` is in `config.search.exclude_dirs`, so pickers already skip it. Left: the shared ripgrep runner (D10) applies `search_exclude.rg_args()` by default, so scans agree with pickers. | S once D10 exists |
| B11 | **The note-type list has drifted from the templates** (verified): `config.note_types` has 9 entries; templates write 20 distinct `type:` values. 12 of them (e.g. `person`, `asset`, `project-dashboard`, `recurring-task`) are missing from the list, and the list's `"journal"` is never written: the journal template writes `journal-entry`. | `config.lua:43-53`; `rg '"type: ' templates/`. | The note-type registry (M5). Until then, fix the list by hand. | S |
| B12 | **"Done" means two things**: the index sets `completed` for `x`/`X` only, so a cancelled subtask drags down its parent's percentage. The timeline treats `-` as finished, and kanban, notify and recurrence each compare raw marks. | `vault_index_parser.lua:431`, `task_hierarchy.lua:88-91`, `task_timeline.lua:43`, `task_kanban.lua:200,303`, `task_notify.lua:27`, `tasks.lua:141`. | M3: `is_done` vs `is_resolved`, both derived from `config.task_states`. | S–M |
| B13 | **Task lines are displayed with their inline fields**: the calendar strips only the displayed field, so `[priority:: 2] [repeat:: …]` and the bold `**` stay visible; the kanban, timeline and pickers strip nothing, so a card title can be all fields and no description (`VAULT-FIT.md` §5.1). | `calendar.lua:85-99`; `task_kanban.lua`, `task_timeline.lua` titles. | Strip every field span returned by `inline_fields.parse_line`, in one shared display helper. | S |
| B14 | **An unsupported JS regex silently becomes `""`**: `/a\|b/` turns into an empty pattern, so `.replace` matches everywhere or nowhere instead of reporting an error. | `query/js2lua/expression.lua:447-452`. | Raise; `js2lua.lua:35-43` already turns errors into a transpile error. | S |
| B15 | **The `graph:` search filter's reachable-set cache is unbounded**: it is cleared only when the index generation changes and is not registered with the profiler, unlike its two sibling caches. | `search_filter/graph_traversal.lua:64-77`. | Use `graph_filter/traversal.lua`'s BFS cache, or bound it with `lru.new_weighted`. | S–M |
| B16 | **The debug memory estimate never matches**: `EST_BYTES` keys say `vault_tags` / `vault_frontmatter` / `vault_inline_fields`, but the sources are named `tags` / `frontmatter` / `inline_fields`. | `completion_base.lua:920,943`. | Rename the keys. | S |
| B17 | **Description drift between the three registrations of one command**, e.g. `:VaultOutline`'s command desc vs its keymap desc. | `outline.lua:88-92` vs `:104`. | Fixed structurally by A3. | — |
| B18 | **DQL `filter(list, predicate)` ignores a non-lambda predicate** (verified): `filter(file.tasks, "x")` keeps 60 of 60 tasks. The case first reported, `length(filter(file.tasks, (t) => t.completed))`, fails earlier: the DQL grammar has no lambdas, so it is a parse error (`VAULT-FIT.md` §4.3). | `query/executor_builtins.lua:204-216` ("simplified: just returns non-nil/non-false items"); `query/parser/expressions.lua:162-262`. | Refuse a non-lambda second argument with a diagnostic. Lambdas are a new feature, outside Q2. | S |
| B19 | **The Neovim templates write Dataview queries that every note made in Obsidian has dropped** (verified): `project_dashboard.lua` writes nine `dataview` blocks where all nine project dashboards embed the nine views of `Projects/Project.base`. Ten template modules write 28 `dataview` and 7 `dataviewjs` blocks in all, plus `fragments.lua:60-108`; most use `contains()`, which the vault's own parser rejects (`VAULT-FIT.md` §4.4). | `templates/project_dashboard.lua:220-342`; `rg -c 'Project.base#' Projects/*/Dashboard*.md` in the vault. | Write base embeds for page-level queries; keep `TASK` blocks. A template change, so B2 of `BASES.md` (never write `.base` files) does not apply. | M |

**More bugs, F1–F29, are in `VAULT-FIT.md` §6** (2026-11-28): found by running
the vault's code against a copy of the live vault. Four of them are urgent:
`js2lua` freezes Neovim on `function (x) {…}` (F1), the index's link
resolver picks wrong notes for path-qualified links (F2), tasks inside
callouts are invisible to every task tool (F4), and the search language gives
wrong results when text and metadata mix under OR/NOT (F15).

Overlaps: `url_validate.lua:263-277` drops a failed cache write silently; that
belongs to ROADMAP item 4 (JSON store error logging), not here.

## 3. Ubiquitous language

The vault's terms are in `CONTEXT.md`, section "Vault", added on 2026-11-27
from this review together with five flagged ambiguities (task, status,
basename, journal, backlink/inlink). The renames below bring the code onto
those terms.

### 3.1 Renames, by value

| # | Current | Proposed | Scope | Why |
|---|---|---|---|---|
| L1 | `idx` holding `vault_index.current()` | `index` | ~60 files | `idx` is also the loop counter (`embed.lua:988`); abbreviation |
| L2 | `link_utils.get_basename` / `get_tail` / `rel_to_stem` | `note_name_of(path)` / `file_name_of(path)` / `rel_path_without_extension(rel_path)` | `link_utils.lua` + ~30 callers | "basename" here strips the extension, the opposite of POSIX; `rel_to_stem` keeps the directory |
| L3 | Task vocabulary in code: `status` for a task's mark, `completed` | `state` / `mark`, `is_done` / `is_resolved` | task modules | B12; frees "status" for **Task note** |
| L4 | `recurring_task.lua`'s display name "Recurring Task" | "Recurring Task Note" | 1 template, picker text | collides with a **Task** that has a **Repeat rule** |
| L5 | `cache_weighers.lua:92` `backlink_like`, `graph_filter/traversal.lua:36-37` `forward_like` / `backlink_like` | `inlink_nodes` / `outlink_nodes` | 2 files | mixes UI and index vocabulary |
| L6 | BFS frontier fields `{ rel, d }` | `{ rel_path, depth }` | `bfs.lua`, 2 traversals, 1 spec | abbreviation, ~25 uses |
| L7 | `ctx` for two types (event context `{bufnr, file, is_vault_md}` and `InvalidationContext`) | `event` / `invalidation` | ~32 files | two meanings, one abbreviation |
| L8 | `cfg` for config | `config` (`vault_config` where `config` is taken) | 15+ files | abbreviation |
| L9 | `fp` = fingerprint (`callout_folds.lua`) and file path (`search_filter/ripgrep.lua:331`) | `fingerprint`, `file_path` | 2 files | one abbreviation, two meanings |
| L10 | `images.lua` (clipboard paste) vs `embed_images.lua` (embed placement) | `image_paste.lua` | 1 file | unrelated jobs, near-identical names |
| L11 | `link_scan.lua` (1223 lines, mostly code-span exclusion) | split out `code_exclusion.lua` | ~5 requires | the name says link scanning |
| L12 | `metaedit.lua` vs `frontmatter_editor.lua` | `frontmatter_quick_edit.lua` | 1 file | one concept, two roots ("meta", "frontmatter") |
| L13 | `autofile.lua:14` key `"journal"` (a Daily-log subfolder) | `"daily_log_journal"` or fold into `"log"` | 1 file | collides with **Journal entry** |
| L14 | `embed.lua`'s 9 local names for one per-buffer state (`pf_bst`, `gc_bst`, `scroll_bst`, ...) | `buffer_state` | 1 file | reads as 9 concepts |
| L15 | calendar items `{ file, abs_file }` | `{ rel_path, abs_path }` | `calendar.lua` | matches `VaultTaskItem` |
| L16 | `connections.lua` `total_pages` | `total_notes` | 1 file | "page" belongs to `query/` |
| L17 | `query/executor.lua` `group_key` vs `executor_results.lua` `group_key_str` | `group_identity_key` / `format_group_label` | 2 files | near-identical names, incompatible contracts |
| L18 | `buf` vs `bufnr` vs `float_buf` for a buffer handle | `bufnr` | 58 files | do opportunistically |

## 4. Shared models

The deduplication in §5 mostly follows from settling these. Each model lives
in the domain layer (no `vim.api`), typed with `---@class`.

### M1. Note: one record, views over it

- `VaultIndexEntry` (`vault_index_parser.lua:534-596`, with its single writer
  `make_entry` and the lazy derived fields of `vault_index.lua:71-121`) is the
  canonical model and already the cleanest code in the vault.
- `query/index.lua:73-164` copies it field by field into a `Page` on every
  rebuild. It re-parses scalars with its own `_parse_scalar` /
  `_parse_scalar_from_vi` (a third scalar parser, after `frontmatter_parser`
  and `vault_index_parser`), and already shipped one bug from the drift (the
  `page.tags` comment at `query/index.lua:156-160`). Make `Page` a view with
  lazy accessors, the way `make_entry_mt` already works, and move the typing
  (`Date`, `Link`) to one `coerce_scalar` shared with the frontmatter parser.
- `ConnectionNoteData` (`connections.lua:332-398`) keeps only what it derives
  (`outlink_targets`, `neighbors`) and reads the rest from the entry.
- **Inlink records gain `rel_path`** (`vault_index_inlinks.lua:17` already has
  `source_entry.rel_path` in scope). Today `inlink.path` is the extensionless
  stem and **8 call sites** append `".md"` themselves (verified:
  `backlinks.lua` ×3, `bfs.lua`, `graph/collect.lua`, `rename.lua`,
  `sidebar_backlinks.lua` ×2). `query/index.lua:548-567` is a ninth consumer
  of the stem, and `connections.lua:371-377` guards against both forms.

### M2. Link: parse once, resolve once

```lua
---@class VaultLink
---@field note_name string     -- "" for same-note links
---@field heading? string
---@field block_id? string
---@field display? string
---@field is_embed boolean

---@class VaultResolvedLink : VaultLink
---@field status "valid"|"broken_note"|"broken_heading"|"broken_block"|"external"|"ambiguous"
---@field rel_path? string
```

- `link_utils.parse_target` becomes the only parser of a wikilink's inside.
  Four call sites hand-roll a subset today: `backlinks.lua:44,57`,
  `rename.lua:197`, and the two in `cache_warming.lua` (B3).
- One resolver returning one path (B5), plus `resolve_all` for callers that
  want every candidate (rename, search).
- One same-note-vs-other-note branch. It is written three times:
  `embed_resolver.lua:14-18`, `preview/target.lua:20-44` and `:55-70`.
- One issue type. Today the broken-link kind is spelled three ways:
  `linkcheck` `kind = "note"|"heading"|"block"`, `linkdiag`
  `_type = "broken_note"|...`, `link_repair` `type = "note"|"heading"`.
- `rename.lua:183-193` re-implements `link_utils.replace_link_note` (which
  `link_repair` and `linkdiag` already use).

### M3. Task: one item, states from config

- `VaultTaskItem` (`task_utils.lua:5-20`) and `vault_index_parser.extract_tasks`
  are already the single parser. What is missing is the state vocabulary:
  add a `category` (`active` / `done` / `cancelled`) to each
  `config.task_states` entry, plus `task_utils.is_done(task)` and
  `is_resolved(task)`. Then replace the hard-coded comparisons at
  `task_utils.lua:72-77`, `task_timeline.lua:43`, `task_kanban.lua:200,303`,
  `task_notify.lua:27` and `tasks.lua:141` (B12).
- `task_ops.set_state(task_reference, mark)` covers both "cursor line" and
  `{abs_path, line}`. `tasks.cycle_task` (`tasks.lua:112-150`) and
  `task_kanban.set_task_status` (`:287-328`) are the two copies of locate →
  apply completion metadata → write → recurrence → invalidate. ROADMAP item 11
  already plans `task_ops.lua`; this is its shape.
- Done 2026-11-27 (Q6): the kanban board and the timeline filter through
  `task_filter.lua`, whose clauses are search-language conditions matched by
  `search_filter/match_task.lua`; `filter_utils.passes_task_filter` is gone.

### M4. Frontmatter: one reader, one writer

| Concern | Copies today | Target |
|---|---|---|
| Parse a scalar | `frontmatter_parser.parse_value` (`:12-30`), `vault_index_parser.parse_frontmatter` (`:150-191`, interns strings and does not unwrap wikilinks), `query/index.lua` `_parse_scalar*` | one `frontmatter.parse_value`; the index layers interning on top |
| Find the block | `vault_index_parser.split_frontmatter`, `vault_index_chunker.lua:26-44`, `link_scan.lua:1181` (literal `lines[1] == "---"`), `graph/collect.lua:47-63`, `frontmatter_parser.cursor_in_frontmatter` | `markdown/frontmatter.bounds(lines)` |
| Format a value | `metaedit.lua:16-29`, `frontmatter_editor/type_utils.lua:68-77` (identical) | `frontmatter.format_value` |
| Build a block | 17 templates by string concatenation, `capture.lua:64-71,85-90`, `extract.lua:32-37`, `quicktask.lua:19-24`, `project_dashboard.lua:35-40`, `user_templates.build_frontmatter` (`:132-150`, the only generic one) | `frontmatter.build(ordered_fields) -> string[]`, ordered so built-in output stays byte-identical |
| Edit a list field | `tags.lua:162-448` (on file text) vs `frontmatter_editor/field_ops.lua:30-104` (on buffer lines) | `frontmatter.upsert_list_item` / `remove_list_item` on a `string[]` |

The two index-side parsers must keep `SCHEMA_VERSION`-compatible output
(`vault_index.lua:33-41`); reconcile the wikilink-unwrapping difference first.

### M5. Note type registry

One `note_types.lua`, one entry per `type:` value, feeding everything that
today keeps its own list:

```lua
note_types.task = {
  display_name = "Task Note",
  directory = function(vars) return config.dirs.projects .. "/" .. vars.project .. "/Tasks" end,
  prompts = { ... },                 -- shared prompt types (project/area/domain pickers)
  frontmatter = { { key = "type", value = "task" }, { key = "status", value = "{{status}}" }, ... },
  schema = { required = { "status" }, enums = { status = config.status_values } },
  body_template = [[ ... ]],
}
```

Consumers: `templates/init.lua` (17 run() skeletons become data, D-templates),
ROADMAP item 10's schema, `config.search.field_enums`,
`completion_base.known_field_values`, `type_utils.CYCLE_FIELDS`, `autofile`'s
directory map, and `config.note_types` (derived, which fixes B11). User
templates stay as a second source of the same `Template` shape and share the
prompt dispatch (`user_templates.lua:90-120`). Their ~150-line YAML subset
parser (`_parse_yaml_simple`, `:155-260`) can use M4's reader.

### M6. Search request and result

`saved_searches` entries and `search_history` items are the same
`{query, scope, type, advanced}` tuple under two names. Name it `SearchSpec`,
have one `search_dispatch.run(spec)`, and name the
`{entries, needs_previewer}` table `SearchResult`; its `@return` is spelled
inline four times in `search/advanced.lua`.

### M7. The invalidation payload

`User VaultCacheInvalidate` has 5 listeners (`cache_warming.lua:233`,
`highlight_coordinator.lua:493`, `completion_base.lua:554`,
`linkdiag.lua:627`, `sidebar.lua:436`) reading `ev.data` ad hoc, and only 2
use `filter_utils.should_invalidate_buffer`. Type the payload once
(`---@class VaultInvalidation`) and route every listener through the
predicate. Sidebar's deliberate "always refresh" becomes an explicit flag.

## 5. Deduplication catalogue

Copies are counted sites, not files, unless stated. "Shared home" is the
proposed owner.

### 5.1 Markdown syntax

| # | Concept | Copies | Where | Shared home | Effort |
|---|---|---|---|---|---|
| D1 | "Inside a code fence" state loop | 9 | `link_scan.lua:1166-1174`, `url_validate.lua:55-66`, `vault_index_chunker.lua:21,45`, `vault_index_parser.lua:123-128` and `:419-425` (same file twice), `graph/collect.lua:49,68`, `search_filter/match_field.lua:137-142`, `query/init.lua:179-196,421-429` | `markdown/fence.lua`: `scan(lines) -> boolean[]` with one documented rule for the delimiter line (the copies disagree on it) | M |
| D2 | Frontmatter bounds | 5 | M4 | `markdown/frontmatter.lua` | M |
| D3 | Heading line pattern | 3 variants | `patterns.lua:61` (`^#+%s+`), `line_parse_cache.lua:294,441` and `link_scan.lua:1072,1220` (`^#+ `, documented as deliberate hot-path copies), `vault_index_chunker.lua:51` (`^#+%s`) | one constant in a dependency-free leaf both hot paths read | S |
| D4 | Tag grammar | 2 | B1 | `markdown/tag.lua` | M |
| D5 | Task checkbox | 2 shapes, 5 literals | `patterns.lua:88-90`; `line_parse_cache.lua` ×4 (B2); `recurrence.lua:131` re-types `pat.TASK_TEXT` | `patterns` | S |
| D6 | ISO date literal `%d%d%d%d%-%d%d%-%d%d` | 7 | `calendar.lua:95`, `recurrence.lua:166`, `navigate.lua:64`, `templates/daily_log.lua:354`, `frontmatter_editor/type_utils.lua:26`, `graph_filter/sub_filters.lua:60`, `query/index.lua:514` | `pat.ISO_DATE_INLINE` (the existing constants are anchored) | S |
| D7 | Callout header regexes outside `patterns.lua` | 2 | `callout_utils.lua:9` | `patterns` | S |
| D8 | `WIKILINK_EXACT` re-typed | 1 | `inline_fields.lua:32` | `pat.WIKILINK_EXACT` (anchored, so greedy vs lazy gives the same match result) | S |
| D9 | Block-id constants aliased both ways | 2 | `block_patterns.lua:11-14` and `patterns.lua:94-96` each say they mirror the other | `block_patterns` re-exports `patterns` | S |

Migration order for a `markdown/` package (lowest risk first):
`block_patterns` → `callout` → move `patterns` (47 requires, a pure rename)
→ `fence` → `frontmatter` → `heading` (hot paths last).

### 5.2 Services and utilities

| # | Concept | Copies | Where | Shared home | Effort |
|---|---|---|---|---|---|
| D10 | Ripgrep spawn: semaphore → `vim.system` → release → `vim.schedule` | 6 + 2 | `navigate.lua:119-144,355-384`, `rename.lua:110-130,446-471`, `linkcheck.lua:276-320,516-543`; also `unlinked/rg_pipeline.lua:46-74` and `search_filter/ripgrep.lua:213` | `ripgrep_runner.run(args, opts, on_lines) -> cancel`, applying `search_exclude` (B10) and `config.search` caps; pairs with ZED-IDEAS Tier 1 #3 (cancel handle) | M |
| D11 | `engine.vault_path .. "/" .. rel` | 40 in 22 files (verified) | e.g. `pickers.lua` ×6, `navigate.lua` ×5, `tags.lua:191` (with its own absolute-path special case) | `engine.absolute_path(rel_path)`, the inverse of `vault_relative` | S |
| D12 | Read a whole buffer | 38 in 23 files (verified) | e.g. `embed.lua` ×5, `footnotes.lua` ×4, `wikilinks.lua` ×4 | `text_utils.buffer_lines(bufnr)`; a `changedtick`-memoised variant for the hot callers | S |
| D13 | Directory scan loop (`fs_scandir_next`) | 8 files (verified) | `vault_index.lua:1316`, `calendar.lua`, `engine_watcher.lua` ×2, `navigate.lua`, `people.lua`, `pickers.lua` ×5, `user_templates.lua`, `templates/daily_log.lua` | `fs_walk.list(dir)` / `fs_walk.walk(dir, opts)` | M |
| D14 | `stat`-validated JSON cache | 3 | `file_cache.lua:40-80`, `completion_citations.lua:71-99`, `url_validate.lua:233-282` | `engine.json_store` with an optional mtime check | M |
| D15 | Thin `load_db` / `save_db` wrappers over `json_store` | 3 | `callout_folds.lua:66-91`, `frecency.lua:25-31`, `search_history.lua:21-27` | inline | S |
| D16 | Lua-pattern escape | 2 + 2 dead constants | `engine.rg_escape` (`engine.lua:645`), `tags.lua:38-40`; unused `patterns.LUA_SPECIAL_CHARS`/`LUA_PATTERN_ESCAPE` (`:172-173`, verified unused) | one `pattern_escape` in `patterns`, one `rg_escape` | S |
| D17 | Outlink-resolution loop | 3 | `bfs.lua:54-56` (keep, it interleaves the visited set), `connections.lua:357-365`, `graph/search_graph.lua:30-34` | `filter_utils.resolved_outlinks(entry, resolve)` | S |
| D18 | Safe file-name from a title | 2+ | `templates/literature.lua:175`, `user_templates.lua:176` | `link_utils.safe_note_name(title)` | S |
| D19 | "Current note name" | 4 | `engine.current_note_name` (`engine.lua:613`), private copy `blockid.lua:34-37`, `breadcrumbs.lua:32`, `export.lua:320` | `engine.current_note_name` | S |
| D20 | Generic set/list equality buried as locals | — | `vault_index.lua:447-532` | `table_diff.lua` (check against `structural_sharing.share_unchanged` first) | S |

### 5.3 UI

| # | Concept | Copies | Where | Shared home | Effort |
|---|---|---|---|---|---|
| D21 | Command + keymap + palette entry for one feature | 150 commands, 131 palette entries, 233 keymaps (verified) | `init.lua` and 27+ feature `setup()`s; the desc is written two or three times | A3's `feature.declare` | M |
| D22 | Hover markdown float (dims, open, render, close on `CursorMoved`/`BufLeave`) | 2 | `preview.lua:70-75,451-470`, `footnotes.lua:641-730` | `ui.open_hover_markdown_float(opts)` | M |
| D23 | Direct `nvim_open_win` instead of `ui.*` | 7 sites in 6 files outside `ui.lua` | `frontmatter_editor.lua:308`, `memory_profiler.lua:382,456`, `preview.lua:410`, `preview/edit_float.lua:52`, `search/prompt.lua:30`, `vault_index_collisions.lua:188`; four carry "not using ui.* because" | widen `ui.create_float_*` (`footer`, `relative`, `row`/`col`, `enter`, `reuse_buf`); `memory_profiler` has no reason | S |
| D24 | `WinClosed` cleanup augroup | 3 | `preview.lua:153-177,462-470`, `preview/edit_float.lua:85-93` | `resource_cleanup.on_win_closed(win, fn)` next to `on_buf_delete` | S |
| D25 | Highlight-list → extmarks loop | 4 loops, 7 inline pcalls | `sidebar.lua:180-190`, `sidebar_backlinks.lua:138-147`, `sidebar_meta.lua:255-264`, `sidebar_tags.lua:116-178` | `hl_util.apply_many(buf, ns, start_line, highlights)` | S |
| D26 | `{"Yes","No"}` confirm | 5 | `frontmatter_editor.lua:240`, `frontmatter_editor/editors.lua:290`, `link_repair.lua:446`, `rename.lua:361`, `sidebar_meta.lua:330` | `engine.confirm(prompt)` (coroutine) | S |
| D27 | `pcall(require, "fzf-lua")` guard | 4 | `breadcrumbs.lua:54`, `link_repair.lua:203,507`, `task_notify.lua:128` | the picker adapter (A5) | S |
| D28 | Buffer-local keymap opts merge | 20+ | sidebar family; `capture.lua:112-114` invents a second form | `keymap_util.buffer_map(bufnr, lhs, fn, desc)` | S |
| D29 | Open a backlink by edit/split/vsplit | 3 | `sidebar_backlinks.lua:157-220` | one local `open_backlink(command)` | S |
| D30 | Projects-directory scan | 3 | `pickers.lua:23-39,71-87,179-195` (+ area/domain at `:117-152`) | `list_projects()` over D13 | S |
| D31 | Candidate picker in link repair | 2 | `link_repair.lua:246-265,266-283` | one local helper | S |
| D32 | Template lookup by name | 2 | `init.lua:33-65,67-80` | `templates.find(name)` | S |
| D33 | Graph view keymaps written one call at a time | 11 | `graph.lua` `render_graph_with_links` | a keymap table and one loop | S |
| D34 | Highlight groups defined outside `colors.lua` | 12 groups | `breadcrumbs.lua:128-130`, `frontmatter_editor.lua:409-416` (not re-applied on `ColorScheme`) | `colors.lua` | S |
| D35 | Tag-category → ANSI colour kept by hand | 2 maps | `tag_tree.lua:9-15` vs `config.tag_highlights.categories`; a 5th category gets no colour in the fzf tree | derive from `colors.lua` | M |

### 5.4 Query, search and templates

| # | Concept | Copies | Where | Shared home | Effort |
|---|---|---|---|---|---|
| D36 | Dataview source grammar | 2 | B4 | `query/parser/source.lua` | S |
| D37 | Parser state (`peek/advance/match/expect`) and the or/and/not ladder | 2 | `query/parser/state.lua`, `expressions.lua:24-45` vs `search_query.lua:325-430` | `parser_kit.lua` (the grammars stay separate) | M |
| D38 | Operator string → boolean (`=`, `!=`, `<`, ...) | 2 | `query/executor.lua:139-152`, `search_filter/match_helpers.lua:9-53` | `compare_ops.apply(op, comparison)`; the value models stay separate (different performance envelopes) | S |
| D39 | `shallow_copy`, `expr_to_name` (acknowledged in a comment) | 2 each | `query/executor.lua:14-52`, `executor_results.lua:8-32` | `query/executor_values.lua` | S |
| D40 | Block type → executor dispatch | 4 | `query/init.lua:338,396,424,438` | `BLOCK_EXECUTORS` table | S |
| D41 | Inline `` `$=expr` `` evaluation | 2 | `query/init.lua:306-316,505-520` | `evaluate_inline_expression` | S |
| D42 | `startswith` (DQL builtin) vs `startsWith` (JS sandbox), different code | 2 | `query/executor_builtins.lua`, `query/api.lua` env | one implementation, two names | S |
| D43 | Sync and async twins of every query-resolution branch | 4 branches × 2 | `search/advanced.lua:195-300` | one continuation-passing core | M |
| D44 | Search entry points building fzf-lua options by hand | 7 | `search.lua:14-75`, `search/live.lua:39-170`, `search/prompt.lua:9-15`, `search_history.lua:103-150`, `saved_searches.lua:77-104` | `search_dispatch.run(SearchSpec)` (M6) | M |
| D45 | "Prefix → filter → quote" completion block | ~9 | `search/completion.lua:40-272` | `complete_field(candidates, lead, prefix, opts)` | S |
| D46 | Built-in template `run()` skeleton | 17 | `templates/*.lua` | M5 | L |
| D47 | Review-template scaffolding: the areas table and the `dataviewjs` "tasks completed" / "overdue" scripts | ≥6 | `weekly_review`, `monthly_review`, `quarterly_review`, `yearly_review`, `daily_log`, `project_dashboard` | `templates/blocks.lua`; the area list goes to config | M |
| D48 | `js2lua` balanced-argument loop; `transform_token_list` | ~20; 2 | `query/js2lua/expression.lua` (20 sites), `statement.lua:13-27` vs `expression.lua:93-107` | `context.collect_call_arguments`; waits for the ZenNotes study (Q2) | M |

### 5.5 Events and lifecycle

| # | Concept | Copies | Where | Target |
|---|---|---|---|---|
| D49 | `BufEnter` handlers outside the dispatcher | 4 | `event_dispatch.lua:109`, `highlight_coordinator.lua:478-490`, `cache_warming.lua:217-230`, `pickers.lua:228-242` | `event_dispatch` (keep `cache_warming`'s FocusLost/InsertEnter cancels separate) |
| D50 | `BufReadPost *.md`, each with its own vault check | 4 | `engine.lua:769-779,792-803`, `embed.lua:1237-1252`, `task_hierarchy.lua:579-583` | a `BufReadPost` block in `event_dispatch` |
| D51 | `VimLeavePre` | 2 | `event_dispatch.lua:236` (its header at `:20` says "single autocmd"; `:233` admits the exception), `init.lua:972` | one ordered teardown, `event_dispatch.on_teardown(fn)` |
| D52 | Save-time invalidation in two augroups | 2 | `init.lua:811-828`, `event_dispatch.lua:215-230` | one vault-check helper; keep the event-set difference |
| D53 | Debounce timers and region trackers per decoration feature | 3 + 3 | coordinator (`"hl_coord"`), `embed.lua:815,827,898`, `task_hierarchy.lua:113,209` | register embed and task hierarchy as coordinator updaters, or correct the coordinator's docstring (`highlight_coordinator.lua:1-6`) |
| D54 | Namespace created twice under the same name | 4 | `wikilink_highlights.lua:7`, `tag_highlights.lua:7`, `highlights.lua:6`, `inline_fields.lua:14` and again in `pipeline_consumers.lua:25,138,176,219` | consumers read `require(feature).ns` |
| D55 | Two "defer a require" mechanisms | 2 | `init.lua:1-26` (palette proxy), `init.lua:315-330` (`lazy_mod`) | `lazy.require(path)`; the palette proxy goes away with A3 |

## 6. Architecture and layering

### A1. Split `vault_index.lua` along its own section banners

2154 lines, ~65 methods. The banners already mark the seams: subscribers and
waiters (`:277-583`, `:2072-2154`), persistence and WAL (`:800-1313`), walk
and change detection (`:1314-1486`), names and aliases (`:1496-1652`,
`:1895-1935`). Follow the existing `vault_index_build` / `_parser` /
`_chunker` / `_inlinks` / `_collisions` pattern: `vault_index_subscribers`,
`vault_index_persist`, `vault_index_scan`, `vault_index_names`, plus
`vault_index_schema` holding `SCHEMA_VERSION`, `DERIVED_FIELDS`,
`PERSIST_OMIT_KEYS` and the version history as data rather than a comment.
`VaultIndex` stays the class shell with delegating methods. It is a pure
move. Do it after ROADMAP item 2 (build race), which edits the same staging
code. `vault_index.tag_matches` (`:1981`) has no index dependency; move it to
the tag module. Later, consumers get a read-only facade (`get_entry`,
`resolve`, `all_tags`, ...) instead of the whole object; diagnostics
(`file_count`, `intern_pool_stats`) get their own port.

### A2. Split `engine.lua`

863 lines, 10 concerns. 37 files read `engine.vault_path`, 20 register
caches, 15 use `run`/`input`/`select`, 15 use the fzf builders, 20 use the
file-I/O re-exports.

| New module | Takes | Callers |
|---|---|---|
| `vault_identity` | `vault_path`, `vaults`, `switch_vault`, `is_vault_path`, `is_vault_buf`, `vault_relative`, D11's `absolute_path`, `current_note_name` | ~45 files |
| `cache_registry` | `register_cache`, `invalidate_caches`, `cache_stats`, `cache_debug` | 20 files |
| the picker adapter (A5) | `rg_base_opts`, `vault_fzf_opts`, `vault_search_fzf_opts`, `vault_fzf_actions` | 15 files |
| owners, re-exported no more | `engine_file_io`, `engine_templates`, `engine_watcher` | callers require the owner |
| `engine` keeps | `run` / `input` / `select` / `confirm` (the prompt flow), date helpers until they move to `date_utils` | — |

Do it as re-export shims first, then repoint module by module.
`cache_warming` ↔ `engine` is a documented require cycle
(`cache_warming.lua:252-266`, `engine.lua:506-517`); re-check it against the
new boundaries.

### A3. Declarative feature registration; `init.lua` becomes a table

```lua
feature.declare({
  name = "VaultOutline", desc = "Find: heading outline of the current note",
  category = "Navigate", keymap = "<leader>vfo",
  action = function() require("andrew.vault.outline").outline() end,
  nargs = 0, complete = nil,
})
```

One call creates the user command, the keymap and the palette entry, so the
desc exists once (B17). `command_palette._infer_category`
(`command_palette.lua:97-139`, a name-sniffing fallback that defaults to
"Meta") then only catches commands nobody declared; make it log those. The
12 debug commands in `init.lua:1194-1518` move into the modules they inspect,
through one `debug_panel.register(name, collect_lines)` renderer. The six
index lifecycle commands (`:957-1193`) go to an index `setup()`. What stays
in `init.lua` is the tiered bootstrap and a feature table. 44 modules already
have a `setup()`, so that is the convention to finish, not a new one.

### A4. A seam between domain and UI in feature files

37 feature files call `vim.keymap.set` next to their domain logic (e.g.
`wikilinks.lua:490-507`, `autolink.lua:133,459-473`,
`task_hierarchy.lua:178,499-566`, `calendar.lua:699-721`,
`navigate.lua:443-539`). Do not split them all. Split a module when it is
next touched for ROADMAP work: `task_hierarchy`, `autofile` and `rename`
first, as `<feature>.lua` (pure) plus `<feature>_ui.lua`. Same for
`vault_index_collisions.lua:175-188`: it computes collisions and also opens
its own float.

### A5. A picker adapter

Picker-plugin code lives in the core: ~27 files `require("fzf-lua")`, and
`engine.lua:649-719` builds fzf-lua option tables. Add one
`andrew.vault.picker` module that owns the fzf-lua shape, the "is it
installed" check (D27) and the shared actions. That is also where a
snacks.picker backend would go, the way `utils/file_picker.lua` already
switches backends. There are two prompt styles, the coroutine
`engine.select`/`input` (27 sites) and raw `vim.ui.*` (22 sites). Document
the rule: coroutine for any flow with more than one prompt. Migrate the worst
cases (`link_repair.lua`'s nested callbacks, kanban's four-prompt filter).

### A6. Decompose the remaining large features

| Module | Lines | Split |
|---|---|---|
| `connections.lua` | 1108 | `connections/scoring.lua` (5 signals), `note_data.lua`, `top_k.lua` (heap), `picker.lua`; the façade keeps `compute*`, `setup`, `teardown`. Its peers `graph` and `graph_filter` were already split this way. |
| `footnotes.lua` | 793 | decoration provider vs `footnote_preview.lua` (float, jump, orphans) |
| `search_query.lua` | 627 | `search_query/{tokenizer,field_tokens,parser,field_suggest}.lua`, the house style of `query/parser/` |
| `query/executor_builtins.lua` | 632 | `executor_builtins/{array,string,numeric,date,util}.lua` |
| `link_scan.lua` | 1223 | L11 |
| `embed_state.lua` record | — | group the per-buffer fields by their one writer: `render` (`embed.lua`), `sync` (`embed_sync.lua`), `images` (`embed_images.lua`) |
| `query/js2lua/expression.lua` | 1643 (one 1236-line function) | a method-handler table; waits for the ZenNotes study (Q2) |

### A7. Require cycles

| Cycle | State | Fix |
|---|---|---|
| `engine` ↔ `cache_warming` | documented, broken with `vim.schedule` | keep; re-check after A2 |
| `sidebar` ↔ `sidebar_tags` / `sidebar_meta` | undocumented; panels call back into `sidebar.render()` (`sidebar_tags.lua:199,208,218`, `sidebar_meta.lua:294`) | panels request a redraw through a callback the sidebar passes in |
| `linkdiag` ↔ `link_repair` | undocumented; works only because `linkdiag.lua:607` requires lazily | `linkdiag` exposes its issues and `link_repair` pulls them |

`engine.register_cache` is the dependency-inversion pattern that already
breaks two cycles (`init.lua:1026-1049`); a small `callback_registry` of the
same shape covers both undocumented ones.

### A8. Plugin specs that hold vault logic

- `plugins/render-markdown.lua:79-230` holds callout-fold apply and toggle and
  their autocmds inside a plugin spec; today they also run for
  `blink-cmp-documentation` floats. Decided (Q7): callout folds apply to
  every markdown file, not only vault notes, so the move into
  `vault/markdown_folds.lua` (ROADMAP item 5) must not add a vault gate.
  That item's test "a scratch buffer outside the vault still gets folds"
  pins it.
- `plugins/render-markdown.lua:66` requires `andrew.vault.latex_warm` and
  `plugins/fzf-lua.lua:48` requires `andrew.vault.frecency`. Both are
  therefore public API of the vault; name them as such or route them through
  `andrew.vault`.

### A9. Decorations under md-render (Q1: deferred)

Decided: not now. Investigate this later, and in any case if the main
markdown renderer changes. The finding, for then:

Every source-buffer decoration (coordinator updaters, pipeline consumers,
embeds, footnotes, autolink, task hierarchy) is drawn on a buffer that the
default backend replaces with `<file> [render]` outside Insert mode. Nothing
in `embed.lua` / `embed_images.lua` checks for this (grep:
`md_render|markdown_renderer` has no hit in `lua/andrew/vault`). Options:

1. **Skip work while not shown.** A `markdown_renderer.is_source_shown(win)`
   check short-circuits `render_embeds`, `on_win_scrolled` and the prefetch,
   and they resume on the swap-back the backend switch already handles. This
   is the cheapest real saving.
2. **Carry the semantic highlights into the rendered view** (wikilink
   validity, tag category, inline-field type) through md-render's render
   hook, as `md_render_math.lua` does for math.
3. **Document it and size the decoration effort to the editing experience**
   (`viewport`, `render_arena`, `frame_cache` and prefetch exist for
   scrolling performance that a reader in Normal mode never sees).

[INFERENCE] `readable_width.lua:69-76` pads only `filetype == "markdown"`
windows; whether its pads are torn down and recreated on every Insert ⇄
Normal swap was not run.

## 7. Infrastructure primitives

28 modules. Callers are production files (from `require` greps).

| Primitive | Callers | Verdict |
|---|---|---|
| `work_scheduler` | 15+ | keep; the most depended-on |
| `file_cache` | 16 | keep; later a client of a versioned cache |
| `lru_cache` | 11 | keep; ZED-IDEAS Tier 1 #1 fixes its O(n) plain variant |
| `memoize`, `gen_cache` | 6, 3 | fold into one `versioned_cache(version_fn, build_fn, weigher?)` with `file_cache`'s mtime as one `version_fn`; design note first |
| `rate_limiter` | **1** (`url_validate.lua:23-30`), no spec | delete; `process_semaphore` plus a per-domain cooldown table in `url_validate` |
| `batch_drain` | **1** (`completion_base.lua:493-510`, count threshold only) | delete with its spec; inline a counter |
| `event_coalescer` | **1** (`event_dispatch` BufEnter) | merge into `watch_channel` as an adaptive-delay mode, or document when each applies |
| `watch_channel` | 4 | keep; replace `readable_width.lua:333-353`'s hand-rolled cancel-and-reschedule timer with it |
| `operation_tracker` | 2 | finish the migration: `embed_images.lua:62-113` still hand-rolls generation counters |
| `summary_tree` | 1 (`vault_index.lua:249`), 506 lines | keep, but add the measurement that justifies it at 205 notes, or a "kept for growth" note |
| `sort_utils` | 4, one 10-line function | merge into `text_utils` |
| `memory_profiler` | ~24 inline requires | hoist the requires; `profiler.wrap(name, fn)` so a `stop()` cannot be skipped on error. Keep it hoisted per `tests/hoist_requires_perf_spec.lua` |
| `guard` | 2 (`preview.lua:380`, `preview/edit_float.lua:43`) | X5 |
| others (`cache_weighers`, `table_pool`, `string_intern`, `structural_sharing`, `slot_map`, `bloom_filter`, `char_bag`, `yield_iter`, `request_coalescer`, `process_semaphore`, `vault_crc32`, `ansi`, `text_utils`, `frame_cache`) | 2–6 each | keep |

Also: 9 copies of the same `_hits` / `_misses` / `stats()` block (the caches
above plus `table_pool.lua:66-75`, `string_intern.lua:64-74`,
`frame_cache.lua:62-76`) can become one `cache_stats` counter.
`cache_warming.lua` is policy, not infrastructure; it stays a feature module.
Add a one-page `infra/README.md` with two decision tables, "which cache" and
"which queue/coalescer", so the next author does not pick by name
similarity.

## 8. Performance

Measured and inferred costs that ZED-IDEAS.md does not already cover.

| # | Item | Evidence | Change | Effort |
|---|---|---|---|---|
| P1 | The file watcher starts 200 ms after every Neovim start, vault or not | `init.lua:952-953` (the index load follows at `:964-967`); per-directory watches in `engine_watcher.lua:233-253` | start it with the index on first vault use (ZED-IDEAS Tier 2 covers the index half) | S |
| P2 | Callout-fold scan for every markdown buffer | A8 | none: folds apply to all markdown files (Q7) | — |
| P3 | `:VaultLinkCheckAll` spawns ripgrep over the vault and re-parses every link the index already holds | `linkcheck.lua:243-320` | iterate the index's outlinks; ripgrep only while the index is not ready, as `rename.lua:58-65,104-119` does | M |
| P4 | `extract_tasks` re-runs fence detection although `stripped_lines` already marks fenced lines | `vault_index_parser.lua:419-440` | derive the skip from `stripped_lines` | S |
| P5 | Two memoised callout scans where one filters the other | `callout_folds.lua:14-45` | one scan, filter for suffixed blocks | S |
| P6 | A render-arena scope per embed inside the per-render scope | `embed.lua:294-435` | [INFERENCE] drop the inner scope if embeds per note stay in single digits; measure first | S |
| P7 | Embed rendering while md-render's view is on screen | A9 option 1 | deferred with Q1 | M |
| P8 | 5 `VaultCacheInvalidate` listeners, 4 `BufEnter`, 4 `BufReadPost` handlers each repeating the vault check | D49–D52, M7 | consolidate | M |
| P9 | `require("andrew.vault")` at startup: 4.5 ms total, 1.8 ms self (measured) | §11 | none needed; the deferred tiers are where the cost is | — |

## 9. Test gaps

The vault's specs concentrate on the pure core
(index, query, search filter, js2lua, structural sharing). Largest gaps,
ordered by planned work and pure logic that is cheap to test:

| Module(s) | Why first |
|---|---|
| `line_parse_cache` tag and task tokens | B1, B2: a spec with the four probe lines and `- [>]` |
| `embed_resolver.resolve_embed_lines` (`:66-171`) | recursive transclusion with cycle detection, depth limit and a line budget, entirely pure |
| `unlinked/*` (6 files) | `build_wikilink_text` (B6), `_build_rg_pattern` (exported for tests, unused by any), `batch_list`, `find_name_at_col` |
| `graph_filter/sub_filters.parse_date_range` | pure, table-driven |
| `calendar.lua`, `navigate.lua`, `preview.lua` | 26, 21 and 17 KB with no direct spec; calendar is ROADMAP item 12 |
| `event_dispatch`, `highlight_coordinator` | ordering the code calls load-bearing (coordinator before embed on `WinScrolled`) is asserted nowhere; extract the per-event bodies into named functions that take their modules |
| `rate_limiter`, `operation_tracker`, `process_semaphore` | state machines with no spec; before §7 changes them |
| `query/js2lua` method branches | 10 of 21 untested (`.has`, `.get`, `.set`, `.keys()`, `.trim()`, `.startsWith`, `.endsWith`, `.toUpperCase`, `.toString()`, for-in / C-style for); specs are allowed under Q2 and pin today's behaviour for the redesign |
| `preview/breadcrumb.truncate`, `preview/history` | pure |
| `latex_warm` | that the upvalue-shape-changed path degrades (it reads a private upvalue of render-markdown, `latex_warm.lua:30-50`) |

## 10. Dead code and stale documentation

| # | Item | Evidence | Action |
|---|---|---|---|
| X1 | `patterns.LUA_SPECIAL_CHARS`, `LUA_PATTERN_ESCAPE` | `patterns.lua:172-173`, no reader (verified) | D16 |
| X2 | `config.footnotes.render` / `auto_render` | B8 (verified) | wire them: footnotes are opt-in (Q4) |
| X3 | 34 inert `*_collapsed` / `*_expanded` callout entries | `plugins/render-markdown.lua` ~333-404; its own comment says they never match | delete |
| X4 | "Mirrors X.apply_range / process_lines" comments naming functions that no longer exist | `pipeline_consumers.lua:22,135,173` | say what is true |
| X5 | `guard.lua`: 2 callers, a dead config gate, overlaps `resource_cleanup` | B9 | delete and inline with `resource_cleanup`, or add `config.guards` and make it the documented idiom |
| X6 | `line_parse_cache` legacy tokenizer (~250 lines) | reachable only with `config.pipeline.use_lpeg = false`; Neovim ships LPeg [INFERENCE: nobody sets the flag] | delete, or move to its own file |
| X7 | `line_parse_cache` `task` token | B2 | delete if no consumer |
| X8 | `tag_highlights.lua:21-26` fallback categories identical to config | may exist for test isolation | delete or say why |
| X9 | `config.lua` header out of place: `-- Command palette` above `M.cache`, `M.command_palette` below it without a header | `config.lua` ~870-900 | move the header |
| X10 | `highlight_coordinator`'s "single coordination point" docstring | D53 | correct it or make it true |
| X11 | `docs/rust-dataview-engine-plan.md` (961 lines) plans to delete `js2lua` and most of `query/` | Q2 | not going ahead (Q2); its header now says so |

Also: `config.lua` (1156 lines, 132 importers) has no validation, so a
mistyped key reads as `nil` silently. A startup check of the handful of
numeric budgets and thresholds (type and range, reported through
`vault_log.error`) is enough. ROADMAP item 10 is note-level schema, a
different concern.

## 11. Measurements and probes

- **Tag grammar** (B1, B2): a throwaway `nvim --headless -u NONE -l` script
  on 2026-11-27 fed each line to `patterns.gmatch_tags` (what the index uses)
  and `line_parse_cache.tokenize_line(line, 0, function() return false end)`
  (what the highlighter uses):

  | Line | Index tags | Buffer tokens |
  |---|---|---|
  | `**#project** done` | `project` | none |
  | `colour #fff here` | `fff` | none |
  | `see #2024review` | `2024review` | none |
  | `a (#ok) b` | `ok` | tag `ok` |
  | `- [>] deferred thing` | — | none (no task token) |

- **Startup**: `nvim --headless --startuptime` with the real config:
  `require('andrew.vault')` 4.509 ms total, 1.847 ms self; `engine` 2.662 ms
  (0.325 self); no other vault module above 1 ms.
- **Counts** (rg over `lua/andrew/vault`): 150 `nvim_create_user_command`,
  131 `register_command(`, 233 keymap sets; 40 `vault_path .. "/"` joins in
  22 files; 38 whole-buffer `nvim_buf_get_lines(…, 0, -1` reads in 23 files;
  8 files with an `fs_scandir_next` loop; 20 distinct `type:` values in
  `templates/` vs 9 in `config.note_types`.
- **Verified by reading**: B3–B9, B11, X1, the 8 inlink `".md"` appends, the
  4 `[ xX/-]` literals, D51's two `VimLeavePre` autocmds, and that none of
  `navigate` / `rename` / `linkcheck` requires `search_exclude`.

## 12. Decisions

Answered by the owner on 2026-11-27.

| # | Question | Decision | What it changes |
|---|---|---|---|
| Q1 | What are source-buffer decorations for, given md-render is the default? | Deferred: investigate later, and whenever the main markdown renderer changes. | A9 and P7 wait. |
| Q2 | Is the Rust Dataview engine (`docs/rust-dataview-engine-plan.md`) going ahead? | No. The next query design is Obsidian Bases first and ZenNotes databases later, through one layer (`BASES.md`), informed by `ZENNOTES-QUERIES.md` and `OBSIDIAN-DATAVIEW-BASES.md`. **Revised 2026-11-28:** Dataview is retired everywhere (`BASES.md` B7, §13). | `query/` and `js2lua` are deleted once every query in the vault and the templates is a base (`BASES.md` §13.5). Until then: stop running `dataviewjs` (phase 0) and no other fixes. B4, B14, B18, D36–D42, D48, A6's `expression.lua` row and `VAULT-FIT.md` F5–F11 close as removed. |
| Q3 | Should broken-link and URL scans include `Templates/` and `.obsidian/`? | No; skip `.zennotes` too. | B10; `.zennotes` is in `config.search.exclude_dirs` (done). |
| Q4 | Footnote virtual text: on by default or opt-in? | Opt-in. | B8, X2: footnote virtual text turns off by default, a visible change. |
| Q5 | The one tag grammar | The index's rule plus the hex-colour exclusion. | B1, D4; the rule is `CONTEXT.md`'s **Tag**. |
| Q6 | Kanban/timeline filters as one search-language prompt instead of four keymaps | An `f` key group in both views. Done 2026-11-27. | M3's filter half; `KEYMAPS.md` "Tasks" lists the keys. |
| Q7 | Callout folds in non-vault markdown files | Yes: every markdown file. | A8, P2; ROADMAP item 5 keeps folds ungated. |

**Q6, as built.** `task_filter.lua` holds the filter (one clause per key,
each a search-language condition, joined with AND); `task_filter_keymaps.lua`
binds `fp` priority, `fd` due, `fs` scheduled, `fS` task state, `ft` text,
`fP` project tag, `ff` a free task query and `fr` reset in both floats, and
registers the `f` group with which-key. The float's title shows the query in
use. Pinned by `tests/task_filter_spec.lua`. Two differences from the old
filters: priority `2` now leaves out tasks with no priority (the old filter
kept them), and the project tag matches the tag or its children
(`project` matches `project/alpha`) instead of any tag containing the text.

## 13. Suggested order

| Phase | Items | Why here |
|---|---|---|
| 0. Bug fixes | B1–B16 (B10 after D10) | small, independent, user-visible; most need one spec case |
| 1. Language | L1–L18 mechanically, one module per commit (the glossary is already in `CONTEXT.md`) | every later change then uses the agreed names |
| 2. Markdown syntax layer | D1–D9, `markdown/` package | removes the disagreements at their source; M2–M4 build on it |
| 3. Shared models | M1–M7 | most of §5.2–5.4 falls out of these |
| 4. Composition root | A3 (feature registration), A2 (engine split), A5 (picker adapter), D49–D55 | mechanical but wide; needs phases 1–3 so it moves settled code |
| 5. Module splits | A1 (after ROADMAP item 2), A6, A4 per module as touched | pure moves |
| 6. Infrastructure | §7 | last: least user value, most callers |

Interactions with `ROADMAP.md`: item 2 before A1; item 3 (inline fields)
alongside M3; item 5 (folds) takes A8, for every markdown file (Q7); item 9
(tag colours) after D35 and B1; item 10 (schema) is M5's `schema` field, so
build it on M5; item 11 (kanban bulk ops) is M3's `task_ops`; item 12
(calendar) after B13 and the calendar spec
in §9. `query/` refactoring waits for the ZenNotes study (Q2).

## 14. What to keep as it is

Patterns the review found sound, to copy rather than change:

- `VaultIndexEntry`: one writer (`make_entry`), lazy derived fields,
  explicit persisted-vs-derived split.
- `slug.lua` → `link_utils.heading_to_slug`: the one heading-slug rule,
  used everywhere.
- `query/parser/*`: small single-purpose files, no `vim.*`, one function per
  precedence level.
- `bfs.lua`: the only graph traversal; both traversal front ends delegate
  to it.
- `filter_utils.lua` and `search_exclude.lua`: shared by search and graph
  filters, with good domain comments.
- `engine.json_store`: 6 consumers, consistent error reporting.
- `people.lua`: a small domain module extracted from templates.
- `event_dispatch.lua`: the right idea; D49–D52 finish it.
- `patterns.lua`: required by 47 files; most literals elsewhere are
  documented hot-path variants, not drift.
- `latex_warm`: off by default, so it costs nothing unless enabled.

## 15. Corrections to scout output

- The query scout placed `api.lua`'s second source parser at `:179-234`; it is
  at `:354-431` (`parse_atom` at `:354`, `parse_source` at `:388`).
- The runtime-cost scout had no shell. Its latency figures were in-repo
  comments; §11's startup numbers replace them.
- The parsing scout said a tab after `#` (`#\tTitle`) is not a heading to the
  buffer tokenizer. The probe shows the LPeg tokenizer does treat it as a
  heading. The three heading-pattern variants exist (D3), but the tab case
  was not reproduced; `link_scan.is_heading_line` was not probed.
- The engine scout said the two `VimLeavePre` autocmds "silently" contradict
  the dispatcher. `event_dispatch.lua:233` does mention the `init.lua` one;
  only the header at `:20` is wrong.
- The utilities scout found no helper re-defined under the same name in
  three or more files beyond `load_db` / `save_db` (D15), `walk` (different
  jobs), `get_vault_index` (3, trivial) and `add_hl` (3, different
  signatures). Cross-file duplication is by idea, not by name, which is why
  §5 counts patterns rather than function names.
- Scout suggestions to rename the index variable to `vault_index` would
  shadow the module of the same name; L1 uses `index`.
