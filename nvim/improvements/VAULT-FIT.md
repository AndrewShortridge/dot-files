# How each query methodology fits the Neovim vault

A study made on 2026-11-28 by five agents. Each agent mapped some of the
methodologies of `QUERY-LANDSCAPE.md` onto the code under
`lua/andrew/vault/` and onto the owner's setup.

**How it was checked:**
- **Runs on a copy.** Each agent ran the vault's own code headless
  (`nvim --headless -u NONE`, with `vim.g.vault_path` set) on a copy of the
  live vault under `/tmp`. Those copies are deleted.
- **Nothing was changed** in the config or the live vault.
- **Labels:** RUN means observed by running code; STATIC means read in
  Obsidian 1.15.1's bundle; [INFERENCE] means not verified.
- **Checked by hand:** two findings that change priorities, the `js2lua` hang
  (F1) and the link resolver (F2).

This document builds on `ARCHITECTURE.md`, `BASES.md` and
`QUERY-LANDSCAPE.md`. §6 lists the bugs found, F1–F29. §7 lists the
corrections already made to the other documents.

## 1. The short answer

| Methodology | What in the vault does that job today | How well it fits | Verdict |
|---|---|---|---|
| **Obsidian Bases** | nothing: a `.base` file opens as plain text with no filetype; embeds show error boxes | the index holds nearly all the data, but a few pieces are wrong (§2) | **adopt** (`BASES.md`), after fixing the index (§2.2) |
| **Dataview DQL** | `query/` (`:VaultQuery`, `<leader>vq*`), on demand | 28 of 113 real blocks give Dataview's answer, and 27 of those are empty in both engines. Output is invisible under md-render | **keep for task-level blocks**, fix bugs; stop rendering what cannot work |
| **DataviewJS / inline `$=`** | `query/js2lua` + `query/api` | 0 of 73 `dataviewjs` blocks work; one JS shape **freezes Neovim**. 6 of 10 `$=` counts work | **fix the hang now**; then stop rendering, except the counts |
| **Datacore** | nothing; `query/index.lua` and `search_filter/ast_split.lua` already do "index first, then scan" | not installed, no blocks | **leave**; reuse the id-set maps for Bases |
| **Obsidian Tasks plugin** | `tasks.lua` (toggle, `[completion:: ]`), `recurrence.lua`, the `task-*` search conditions | the vault reads fields anywhere on a line (B6); Tasks cannot read the owner's lines | **leave** its language and parser; write `[cancelled:: ]` as Tasks does |
| **Dataview `TASK`** (29 daily blocks) | `query/` (broken for these: task fields are not copied) and, natively, kanban/timeline | the native tools are better, but cannot be scoped to a folder | **fix `query/`** (S); add a folder condition to task filters (M) |
| **ZenNotes task views** | kanban (board by state), timeline (buckets), calendar, `f` filter group, carry-forward | close; the timeline hides overdue tasks, carry-forward duplicates | **adopt** two of its ideas: forward marks the source `[>]`, overdue always visible |
| **TaskNotes (one note per task)** | the task template, quick task, metaedit | 0 task notes exist; the two writers disagree on the folder | **fix the writers**; read task notes in views later |
| **Obsidian core search, `query` blocks** | `search_query.lua` + `search_filter/` (`<leader>vfs`) | a richer language than Obsidian's, but mixing text and metadata under OR/NOT gives wrong results | **keep as the vault's one condition language**; fix it; do not add `query` blocks |
| **Omnisearch, ZenNotes search** | fzf pickers over paths, frecency | fuzzy over paths only | **reuse**; optionally add aliases and tags to the picker lines |
| **ZenNotes workflows** | the search language covers the filter stages; nothing sorts, limits or renders in a note | a third language | **do not adopt** |
| **ZenNotes live queries** | nothing embeds search results | every part exists | **deliver as Bases' vault-native views** (`BASES.md` §9), not a new fence |
| **ZenNotes databases** | nothing reads them; their pages are indexed as ordinary notes | no CSV reader, watcher ignores non-`.md` | **adopt at phase 4** as designed; four small guards now (§5.3) |

In one sentence: the vault already has three of the four engines it needs:
- **the index** (data);
- **the search language** (conditions);
- **the task tools** (task rows).

The fourth, the Bases engine, is planned. Dataview's `query/` is legacy: it
is worth fixing where the vault's own blocks depend on it, and not worth
growing.

## 2. Where each piece sits

```mermaid
flowchart TB
  subgraph Data["Data: the vault index (vault_index*.lua)"]
    idx["notes: frontmatter, tags, links, tasks, file stats<br/>.md files only; persisted in .vault-index/"]
  end
  subgraph Engines["Engines"]
    search["search language<br/>search_query + search_filter"]
    tasks["task tools<br/>kanban, timeline, calendar, task_filter"]
    dql["query/ (Dataview DQL + js2lua)<br/>legacy"]
    bases["bases/ (planned)<br/>Obsidian bases now, ZenNotes databases at phase 4"]
  end
  subgraph Surfaces["Surfaces"]
    pickers["fzf pickers"]
    boards["kanban / timeline windows"]
    vlines["virt_lines on the source buffer"]
    basebuf["base buffer (phase 1), embeds (phase 2)"]
  end
  idx --> search & tasks & dql & bases
  search -- "task-* conditions" --> tasks
  search -. "Search leaf (BASES §9)" .-> bases
  search --> pickers
  tasks --> boards
  dql --> vlines
  bases --> basebuf
  vlines -. "invisible under md-render (default)" .-> X(( ))
```

## 3. Obsidian Bases

### 3.1 Today

Three things happen today (RUN):
- **Opening a `.base` file.** `vim.filetype.match` returns nil, so the buffer
  has no highlighting and no keymaps. Saving it fires no invalidation, and
  the watcher ignores Obsidian rewriting it (`engine_watcher.lua:179-191`).
- **Following a link to one.**
  - `gf` on `[[Projects/Project.base#View]]` opens the YAML; the view name is
    ignored.
  - `gf` on a bare `[[Related.base]]` **creates a `Related.base.md` buffer**
    and says "created" (`wikilinks.lua:316-342`; F19).
- **Embeds.** `![[Projects/Project.base#Simulations]]` resolves to the file,
  then shows `[Heading not found: #Simulations]` in a bordered box
  (`link_utils.lua:396-399`). A dashboard with nine views draws nine error
  boxes under render-markdown. Under md-render the embed becomes
  `📎 Projects/Project.base`, and clicking it opens Obsidian. `BASES.md` §8
  said such an embed "finds no note"; for path-qualified embeds that was
  wrong.

### 3.2 What the index supplies

| Bases needs | Index today | Status |
|---|---|---|
| `file.name`, `basename`, `path`, `size`, `ctime`, `mtime` | `basename`, `rel_path`, `size`, epoch-second times | have (convert times to ms) |
| `file.fullname`, `file.ext`, `file.embeds`, `asLink()`, `inFolder()` | — | derive |
| `file.folder` | `""` at the root; Obsidian `"/"` [INFERENCE] | fix in `source_notes` |
| `file.tags` | sorted set **with every parent tag added** (`vault_index_parser.lua:210-218`); 116 parent-only tags in 114 notes | **wrong**: keep a leaf-only list too (F12) |
| `file.links` / `hasLink()` | raw outlinks, not resolved; no resolver that takes the source note | **missing** (F2) |
| `file.backlinks` | one record per occurrence, stem without `.md`, self-links dropped | derive (dedupe; M1) |
| `hasProperty()`, `file.properties` | keys with empty values are dropped: 471 keys | **wrong** (F13) |
| list properties | inline arrays split at commas inside quotes and links: 21 values | **wrong** (F14) |
| value types | raw strings, numbers, booleans, arrays | enough. Obsidian types **by the value's shape**, not from `types.json` (STATIC), so `value.lua` does it |
| non-Markdown files as rows | `.md` only | missing; one view wants it; leave |

**The 41 real bases** reference 37 note properties.
- **What the index has:** all of them except three that no note in the
  vault has (`isbn10`, `priority`, `related`). Those are authoring gaps in
  the bases, not index gaps.
- **Templater placeholders:** 31 notes in `Templates/` are rows in both apps.
  Their `<% … %>` dates will give per-row `date()` errors, counted as B3
  warnings.

### 3.3 What phase 1 should reuse, and what it must not duplicate

- **Reuse:**
  - `link_utils.parse_target`;
  - `vault_index.tag_matches` for `hasTag`;
  - `get_inlinks`, `snapshot_files`;
  - `subscribe` through `resource_cleanup.subscription_handle`;
  - `all_frontmatter_keys` for completion later;
  - `notify`, `colors.setup`, `command_palette.register_command`;
  - `engine.vault_fzf_opts`;
  - `config.index.skip_dirs` for listing bases.
- **Do not add:**
  - **a fifth link resolver**: build one `idx:resolve_link(target, from)`
    for inlinks, `gf` and Bases (F2);
  - **a third value model**: `query/types.lua` exists; the merge is planned
    in `BASES.md` §8;
  - **a second table formatter** next to `query/render.lua`;
  - **a fourth YAML-ish reader**: `bases/yaml.lua` should become the M4 reader;
  - **a second set of md-render wrappers**: `md_render_math.lua` already wraps
    the same md-render functions, and pins v3.11.2 while v3.15.0 is
    installed. Make one shared hook layer.
- **Refresh on `subscribe`, not on `User VaultCacheInvalidate`.** That event
  fires right after an async build starts, before the index is current
  (`engine.lua:104-120`). A subscriber must register **no** interests,
  because `diff_entry` reports frontmatter as changed only when keys change,
  not values (`vault_index.lua:480-492`). `BASES.md` §12.8 is corrected.

## 4. Dataview, DataviewJS and Datacore

### 4.1 The engine and where its output goes

- **Commands:** `:VaultQuery`, `:VaultQueryAll`, `:VaultQueryClear[All]`,
  `:VaultQueryToggle`, `:VaultQueryRebuild` (`<leader>vqr/vqa/vqc/vqx/vqq/vqi`).
  Nothing renders automatically.
- **Output:** results are `virt_lines` boxes on the source buffer.
- **Under md-render (the default):** invisible outside Insert mode. The
  rendered view has 0 of those extmarks, and `<leader>vqr` pressed there says
  "cursor not inside a code block" (RUN).
- **Under render-markdown:** visible, but wider than the window and cut off,
  with raw HTML (`<progress>`) as text (RUN).

### 4.2 Coverage on the live vault (RUN)

All 113 blocks and 22 inline queries were run through the engine's own calls.

| Family | Blocks | Result |
|---|---|---|
| daily `TASK … due = date(D)` | 29 | 27 empty in both engines; 1 wrong (0 instead of 1: task fields are not copied, F6); 1 is an unexpanded Templater copy |
| weekly review | 4 | the callout `TASK` gives 317 tasks instead of 2; the lambda table fails to parse |
| study log, `FLATTEN file.lists` | 8 | all fail (`contains(` does not parse, F8; `[0]` indexing); `file.lists` is always empty |
| dashboards A–D, home page E | 52 | all fail (`rows.sort`, block-bodied arrows, `new Map`) |
| progress bars F/G | 3 | run; NIUVT shows 0/0 because all 8 of its tasks are in a callout (F4) |
| Ghost Protocol H, study J | 8 | three **hang Neovim** (F1); the rest fail |
| `dv.view` I | 7 | fail (`await`, `dv.view`) — should never run |
| inline `$=dv.pages(…).length` | 10 | 6 correct |
| inline `$=` statements | 5 | fail: wrapped as `return <code>` (F10) |
| inline `= this.x` | 9 | never rendered: nothing calls `parse_expr` |

- **In total:** 34 of 113 blocks run without an error, and 28 of those give
  Dataview's answer.
- **The count of `dataview` blocks is 40, not 39.** `Log/Week 07 Review 2026.md:133`
  is a `TASK` block inside a callout.
- **`render_all` never reaches the 29 blocks inside callouts** (F5).

### 4.3 What "bug fixes only" (ARCHITECTURE Q2) means here

- **Fixes**, where accepted syntax gives a result Dataview would not:
  - F1 (the hang), F5 (callout blocks) and F6 (task fields);
  - F7–F11;
  - B4, B14, and B18 as corrected below.
  - F9 (clause order, per-task sort) is a fix too, but larger.
- **New features, so out of scope:** lambdas, list-item rows, `task.section`,
  `GROUP BY` `rows`, `= expr`, `dv.view`, and `Array.sort`/`Map` in `js2lua`.
- **B18 is wrong as written.** `filter(file.tasks, (t) => t.completed)` never
  reaches the predicate-ignoring code: the DQL grammar has no lambdas, so it
  is a parse error. The bug shows only with a non-lambda argument
  (`filter(file.tasks, "x")` keeps 60 of 60). ARCHITECTURE B18 is corrected.

### 4.4 The Neovim templates write Dataview

**What they write:**
- **Ten template modules** write 28 `dataview` and 7 `dataviewjs` blocks:
  `project_dashboard` 9+4, `domain_moc` 4, `yearly_review` 3,
  `area_dashboard` 2, `monthly_review` 2+1, `quarterly_review` 2,
  `weekly_review` 2+2, `person` 2, `asset` 1, `daily_log` 1.
- **`fragments.lua:60-108`** adds two DQL snippets and a `dataviewjs`
  scaffold.

**Why it is a problem:**
- **Most are page-level queries,** and most use `contains()`, which the
  vault's own parser rejects (F8).
- **This conflicts with `BASES.md` rule 8.**

ARCHITECTURE B19 is widened from `project_dashboard` to all of them.

### 4.5 Datacore

**What the vault already shares with Datacore:**
- **A partial object model.** An index entry has `headings`, `block_ids`,
  and tasks with `line` and `indent_level`, from which `task_hierarchy`
  builds a tree.
- **The executor.** `query/index.lua:316-423` answers `FROM` as id sets,
  then evaluates `WHERE` on the survivors. That is Datacore's "index first,
  then scan".

**Verdict: leave it.**
- No Datacore blocks exist in the vault.
- Its script views must not be copied.
- The cheapest step toward its object model is a `section` on each task.
  Only the Ghost Protocol family would use it.

## 5. Tasks, search and ZenNotes

### 5.1 Task methodologies

**What the index holds** (RUN):
- **The tasks:** 687 tasks: 514 open, 120 done, 53 cancelled; no `/`, `>`
  or `X`.
- **The fields:** read anywhere on the line, as B6 decided:
  - 127 of 148 due dates;
  - 135 of 148 priorities;
  - 10 of 11 completion dates.
- **What it misses:** the rest are empty `[due:: ]`, 8 `[due:: TBD]`, and a
  Templater placeholder.

**What the index does not see:**
- **523 checkbox lines inside callouts** (`> - [ ]`), because `TASK_DETECT` is
  anchored at `^%s*[-*]` (`patterns.lua:89`; F4). That includes 346 in
  `Projects/`, and the 8 open priorities on the NIUVT dashboard. Obsidian
  sees them [INFERENCE].
- **311 empty `- [ ]` lines.** The trailing space is required; the
  daily-log template writes two per log.
- **Tab-indented subtasks** flatten to roots: 9 of 13 (F25).

**How each methodology fits:**

| Methodology | Fit | Do |
|---|---|---|
| Obsidian Tasks | toggling and `[completion:: ]` match; filters are a superset for dates/priority but have no path, sort, group or limit | leave its language; write `[cancelled:: date]` on `-` (S); fix F22 |
| Dataview `TASK` | the native tools do it better, except folder scoping | fix `query/` (F6, S); add a task path condition, a "this note's date" value and a command (M) |
| ZenNotes task views | kanban ≈ board by state, timeline ≈ buckets, calendar ≈ calendar | forward marks the source `[>]` (removes F27); overdue always visible (F24) |
| TaskNotes | 0 task notes; writers disagree (F28) | unify the writers (S); metaedit sets `date_completed` (S); views read task notes later (M) |

**Other display problems:**
- **The kanban and timeline do not strip fields.** A card's title shows
  `**[due:: 2026-10-11]** : [priority::…` and cuts off the description
  (ARCHITECTURE B13 is wider than recorded).
- **Toggling on the default backend** (md-render) in Normal mode reads the
  rendered buffer, which has no vault keymaps [INFERENCE] (F26).

### 5.2 Search

The search language is the vault's one condition language. The kanban and
timeline already use it (`task_filter.lua`), and Bases' `Search` leaf will
too.
- **Fix before reuse:** S1, now F15. Text mixed with metadata under OR, NOT
  or parentheses gives wrong results. `(tag:project Groove) OR (type:person Heuze)`
  gives 153 notes; the right answer is 3 (RUN).
- **Fix:** each text condition becomes a file set through `rg -l`, then the
  whole query is evaluated per note. A prototype was exact on every test
  (M).
- **Smaller bugs:** F16–F18.
- **Obsidian syntax fails silently.** `[status:done]` becomes a regex
  character class and matches 257 files; `content:` and `line:` match
  nothing. A warning naming the vault's equivalent would help (S).
- **Do not add `query` blocks,** a pipeline language, or `sort:`/`limit:`
  directives in search strings. Ordering, limits and columns belong to a
  `BaseView`. ZenNotes' live queries become Bases' vault-native views: a
  `BaseView` whose filter is a `Search` leaf, stored on the vault side
  (Obsidian files cannot hold one; B2).
- **Fuzzy finding:** fzf ranks paths only. The cheapest improvement is to
  feed `<leader>vff` lines of `basename · aliases · #tags · path` (S), if
  wanted. The owner's search history has one entry, and no saved searches
  exist.

### 5.3 ZenNotes databases

**What the vault does with one today** (RUN, on a copy with real `zn`
databases):

| File | What happens |
|---|---|
| `data.csv`, `schema.json`, legacy `X.csv` + sidecar | not indexed; the watcher drops non-`.md` events |
| `[[X.base]]` | resolves to nil; `gf` creates `X.base.md` (F19) |
| record pages | indexed as ordinary notes |
| `.zennotes/workflows/*.md` | indexed as notes (F20) |

**What breaks with record pages:**
- **Frontmatter keys with spaces are dropped** (`Due Date`), and empty values
  too.
- **A comma-separated `tags:` becomes one tag** (F21). The live vault already
  has one.
- **ZenNotes rewrites a record page's whole frontmatter** from the row
  (RUN). Editing the page's frontmatter alone is lost; a cell must be
  written to `data.csv`, then mirrored.
- **The vault's `modified:` stamp and `autofile` fight that mirror.**
  `autofile` may offer to move a page out of its database.

**The watcher never watches a folder created at runtime whose name has a
dot** (F3). A database created while Neovim runs stays invisible, and so
does `v1.2/`.

**Phase 4 effort is M** (CSV reader S, codec S, rule evaluator S–M, locate
and folder watching M):
- The vault has no CSV parser, so one must be written.
- `vim.json` and `date_utils` can be reused.

**Phase 5 needs:**
- an atomic writer, which the vault does not have anywhere;
- an undo stack;
- echo suppression beyond `.md`.

Proposed: Neovim never writes `schema.json`, as B2 says for `.base` files
(question Q7).

**Four guards to add now (each S):**
1. add `.zennotes` to `config.index.skip_dirs`;
2. fix the watcher (F3);
3. stop `gf` creating `X.base.md` (F19);
4. make `autofile` skip pages inside `*.base/`.

## 6. Bugs found

F-numbers are new; none is in ARCHITECTURE B1–B19. **P1** means fix soon:
it freezes the editor, gives wrong answers silently, or loses data. Paths
are under `lua/andrew/vault/`.

| # | Bug | Evidence | Fix | Effort | P |
|---|---|---|---|---|---|
| F1 | **`js2lua` never returns** on an anonymous `function (x) { … }`; `<leader>vqa` on such a note freezes Neovim. Three real blocks have it | checked by hand: `const f = function (x) { return x; };` hits a 10 s timeout. `query/js2lua.lua:39-41` → `js2lua/statement.lua:50` makes no progress | make the statement loop always consume a token; refuse an unknown shape | S | P1 |
| F2 | **The index's link resolver picks a wrong or random note for path-qualified links.** It falls back to the bare name and takes `paths[1]`: 106 links in notes resolve wrong (`[[ME5110 Advanced Thermodynamics/Dashboard]]` → `Areas/Finance/Dashboard.md`, changing between runs). This feeds backlinks and the inlink graph | checked by hand: `vault_index.lua:1652-1700` | one `idx:resolve_link(target, from)` with path-suffix match, then proximity; used by inlinks, `gf` and Bases (M2, B5) | M | P1 |
| F3 | **Folders created at runtime whose name has a dot are never watched** (`X.base/`, `v1.2/`) | `engine_watcher.lua:133-141` skips `fs_stat` | stat on every `rename` event | S | P1 |
| F4 | **Tasks inside callouts are invisible to every task tool**: 523 lines | `patterns.lua:89` | accept a `>`-prefix in `TASK_DETECT` and the toggle; bump the index schema | S–M | P1 |
| F5 | `render_all` skips query blocks inside callouts: 29 of 113 | the fence scan ``^%s*``` `` does not match `> ` | shared fence scanner (D1) that accepts `> ` | S | P2 |
| F6 | DQL `TASK` rows lose `due`, `priority`, `completion`, `scheduled`, `fields` | `query/index.lua:88-97` | copy them | S | P1 |
| F7 | A second `WHERE` replaces the first | `query/parser.lua:108-111` | keep a list of clauses | S | P2 |
| F8 | `contains(…)` as a function does not parse; it is in every study block and in most template queries | `parser/tokenizer.lua:51`, `parser/expressions.lua:207,245` | allow keyword-named calls | S | P2 |
| F9 | Clause order is fixed; `GROUP BY` gives one table per group with no `rows`; `SORT`/`LIMIT` act on pages in `TASK` | `query/executor.lua:393-412` | follow Dataview's order; sort task rows | M | P2 |
| F10 | Statement-style `$=` fails; errors show as the bare word "error" | `query/init.lua:305-324,509-527` | run as a block; show the message | S | P2 |
| F11 | Small DQL differences: empty `FLATTEN` keeps the row; `date("…").year` reads `page.year`; `date(today)` is nil; `regexmatch` argument order and pattern flavour; `file.ext` has a dot | `executor.lua:250-258,134-147`; `executor_builtins.lua:219-225`; `query/index.lua:111` | one fix each | S each | P3 |
| F12 | `file.tags` would include parent tags Obsidian does not list: 116 in 114 notes | `vault_index_parser.lua:210-218` | store a leaf-only list beside the expanded set | S | P2 |
| F13 | Frontmatter keys with empty values are dropped: 471 keys | `vault_index_parser.lua:165-178` | keep them as empty | S | P2 |
| F14 | Inline YAML arrays split at commas inside quotes and links: 21 values | `patterns.lua:155`, used at `vault_index_parser.lua:184` | use the existing `CSV_ITEM_COMPLEX` | S | P2 |
| F15 | **Search: text mixed with metadata under OR/NOT/parentheses gives wrong results** (153 instead of 3) | `search_filter/ast_split.lua:39-49,140-151`, `search/advanced.lua:126-147` | text conditions → file sets, then evaluate per note | M | P1 |
| F16 | Search: `tag:-archived` gives 3 with the bloom filter, 443 without | `search_filter.lua:350-366` | skip the bloom check when there are no includes | S | P2 |
| F17 | Search: `tag:#x` matches nothing | `filter_utils.lua:150-167` | strip `#`, as `task_filter.lua:107` does | S | P3 |
| F18 | Search: upper-case frontmatter keys (`PDF`, 12 notes) cannot be queried | `match_helpers.lua:101-105` | match keys case-insensitively | S | P3 |
| F19 | `gf` on `[[X.base]]` creates `X.base.md`; embeds of bases draw error boxes | `wikilinks.lua:316-342`, `embed.lua:208,231` | refuse `.base`/`.csv` targets with a notice; skip `.base` embeds until phase 2 | S | P2 |
| F20 | `.zennotes/` is indexed and watched; workflow files become notes | `config.lua:358-365` | add it to `skip_dirs` | S | P2 |
| F21 | Frontmatter keys with spaces are dropped; `tags: a, b` becomes one tag; `Tags:` is not read | `patterns.lua:80`, `vault_index_parser.lua:223-233` | widen the key pattern; split tag strings on commas | S | P3 |
| F22 | **A kanban move on a recurring task leaves the new occurrence unsaved**: `:write` runs before recurrence | `task_kanban.lua:298,305` | recur, then write | S | P1 |
| F23 | The calendar keeps one task per file per day: 52 of 127 dated tasks dropped | `calendar.lua:58` | include the line in the key | S | P2 |
| F24 | The timeline shows overdue tasks only within ±14 days: 0 of 118 visible | `task_timeline.lua:113-123` | always show the overdue section | S | P2 |
| F25 | Tab-indented subtasks become roots | `vault_index_parser.lua:433` | count a tab as one level | S | P3 |
| F26 | On md-render's rendered view, task toggling and query keys read the wrong buffer [INFERENCE] | `utils/markdown_renderer.lua:40-42` | map the keys in the view to its source, or notify | S | P3 |
| F27 | Carry-forward copies open tasks and leaves the source open: 118 overdue rows are 57 tasks | `templates/daily_log.lua:71-152` | mark the source `[>]` | S | P2 |
| F28 | Task-note writers disagree: `Tasks/` vs `tasks/`, `date_created` vs `created`, no `due` from quick task; nothing sets `date_completed` | `templates/task.lua:65`, `quicktask.lua:78`, `autofile.lua:40` | one shape and folder | S | P3 |
| F29 | Documentation: KEYMAPS.md calls `<leader>vfs` a plain grep and `<leader>vfn` a name finder (both wrong); `vfA`, `vfH` and the graph float's keys are undocumented; a `match_entry` comment contradicts the code | KEYMAPS.md:1094-1095 | fix the text | S | P3 |

ARCHITECTURE's numbering keeps B1–B19 for the review. Its §2 points here
for F1–F29.

## 7. Corrections made to the other documents

| Document | Was | Now |
|---|---|---|
| `BASES.md` §3, §12.2, §12.3 | values typed from `.obsidian/types.json` | typed by the value's shape, as Obsidian does (STATIC); `types.json` is for the schema UI only (ROADMAP 10). The file has 26 entries, not 60 |
| `BASES.md` §12.3 | `folder` is `""` at the root; `file.aliases` | `"/"` at the root [INFERENCE until the fixtures]; `aliases` is not a file key; `fullname` added |
| `BASES.md` §8 | a `.base` embed finds no note | a path-qualified one finds the file and shows an error |
| `BASES.md` §12.8 | refresh on `User VaultCacheInvalidate` | refresh through `idx:subscribe` with no interests |
| `QUERY-LANDSCAPE.md` §3.3 | 13 `[priority:: N]` "left in" | all 13 are in documentation, not task lines |
| `QUERY-LANDSCAPE.md` §9.1 | 39 `dataview` blocks | 40 (one more in a callout) |
| `ARCHITECTURE.md` B13, B18, B19, Q2 | as reviewed | B13 wider (kanban, timeline, pickers do not strip either); B18 restated; B19 covers all ten templates; Q2's fix list includes F1, F5–F11 |
| `ZENNOTES-QUERIES.md` §2.1 | record pages live under `pages/` | they may also sit directly in the folder (what `zn` 0.17.1 writes) |
| `CONTEXT.md` (Excluded directories) | `.zennotes` is indexed | it is indexed today, and F20 removes it |

## 8. Order of work

1. **Now (P1, each S unless noted):**
   - the editor freezes: F1. Since B7 retires Dataview, the fix is to stop
     running `dataviewjs` and `$=` in Neovim (`BASES.md` phase 0), not to
     repair `js2lua`;
   - data loss: F22;
   - invisible tasks: F4, S–M (decided: callout tasks count everywhere,
     `BASES.md` B9);
   - the watcher: F3;
   - wrong search answers: F15, M;
   - wrong backlinks: F2, M.
2. **Before Bases phase 1:** F2 (the resolver), F12–F14, a public
   `generation()`, a `.base` change signal, and F19's stop-gaps. These are the
   "index prerequisites"; they bump `SCHEMA_VERSION`.
3. **Bases phase 1** as planned, reusing §3.3's modules.
4. **Alongside, small:**
   - `query/` fixes F5–F11, within Q2's "bug fixes only";
   - task fixes F23–F25, F27, F28;
   - search fixes F16–F18;
   - the four ZenNotes guards (§5.3).
5. **Phase 2:** the splice adapter, as one hook layer shared with
   `md_render_math.lua`. That is also the only way query output becomes
   visible under md-render, if wanted (question Q3).
6. **Templates:** move page-level queries in all ten templates to base embeds
   (B19, M).

## 9. Open questions

| # | Question | Why it matters |
|---|---|---|
| Q1 | Fix the link resolver now, knowing it changes what `gf`, backlinks and the sidebar pick for ambiguous names such as "Dashboard"? | F2 is a correctness bug, but users may rely on today's picks. |
| Q2 | Should tasks inside callouts count everywhere (F4)? | **Answered 2026-11-28: yes** (`BASES.md` B9): the index, kanban, timeline, overdue list, calendar, progress, carry-forward, toggling and search, with writes keeping the `> ` prefix. |
| Q3 | Should DQL output be made visible under md-render, or should the vault stop rendering Dataview in Neovim altogether? | **Answered 2026-11-28:** Dataview is retired everywhere (`BASES.md` B7, §13). Every query becomes a base, and `query/` is deleted. F5–F11 will not be fixed. |
| Q4 | Should the daily `TASK` blocks also cover `Log/`? | Superseded by `BASES.md` §13.4: the blocks become one `Log/Tasks.base` view over `Projects/` and `Log/`, due today or overdue (82 of 127 dated tasks are in `Log/`). |
| Q5 | Should quoted search phrases become case-insensitive and unquoted words literal (Obsidian's behaviour)? | Today `"Plan"` is case-sensitive and `pulse.duration` is a regex. No saved searches would change. |
| Q6 | Where do vault-native views live: the saved-searches store, a vault-only file, or a note's frontmatter? | A `Search` leaf cannot go into an Obsidian file. |
| Q7 | Does ZenNotes own `schema.json` the way Obsidian owns `.base` files (Neovim never writes views)? | Writing views needs an order-preserving JSON writer (M–L). |
| Q8 | Should record pages of a ZenNotes database also be rows of Obsidian bases and DQL folder queries? | They are notes and rows at once; titles collide with existing notes. |
| Q9 | Should the md-render view get task and query keys, or a notice? | F26. |
