# Bases in the Neovim vault: methodology and architecture

Written 2026-11-28. Decided by the owner:

- The vault adopts the **Obsidian Bases methodology** now.
- It plans to support **ZenNotes databases** later.
- The abstraction layer is designed so that the second format is an added
  adapter, not a rewrite.
- **Bases is the only query method** (decided later the same day, B7).
  Every Dataview query is migrated to a base: `dataview`, `dataviewjs`,
  `$=` and `=`, in notes, Obsidian templates, Neovim templates and snippets.
  Then `query/` (DQL and `js2lua`) is deleted. §13 is that plan.
- **Tasks inside callouts are tasks everywhere** (B9).

The evidence behind this is in `OBSIDIAN-DATAVIEW-BASES.md` (Obsidian
Dataview and Bases, tested) and `ZENNOTES-QUERIES.md` (ZenNotes' databases,
workflows and planned live queries). The same goes for `QUERY-LANDSCAPE.md`
(the rest of the query landscape, and a census of the vault's queries) and
`VAULT-FIT.md` (how each method fits the vault's code, and bugs F1–F29).

This document is the plan; ROADMAP item 13 points here. Nothing is
implemented yet.

## 1. Methodology (adopted 2026-11-28)

For `~/Documents/Obsidian-Vault` (`engine.lua` "Main"):

1. **`.base` means an Obsidian base** (a YAML file, or a ` ```base ` block).
   A ZenNotes database is a `.base/` folder. Until the ZenNotes phase lands,
   create none in this vault. `Untitled Database.base/` has a header and no
   rows.
2. **A row is a note; its data is frontmatter.** A field a view needs goes in
   frontmatter, never in `key:: value`: Bases cannot see inline fields.
3. **Views live in `.base` files and are embedded with `![[X.base#View]]`.**
   A ` ```base ` block is for a one-off view. Today 22 of the 34 blocks are
   distinct, and the repeats come from templates; move those into `.base`
   files.
4. **A `.base` file lives with the folder it describes**, as the existing
   seven do (`Projects/`, `Library/`, `Domains/`, `Areas/`, ...).
5. **Bases keep to the supported subset** (§6.3): frontmatter, `file.*`,
   tags, links, dates, filter trees, formulas, sort, one `groupBy`, `limit`.
   Avoid `asFile()` lookups across notes, `html()`, `image()` and map views.
   The one plugin whose views are allowed is **Tasklines**
   (`tasklines`, `tasklines-board`, `tasklines-calendar`; B8),
   because Neovim implements those views itself (§13.3).
6. **Obsidian owns `.base` files.** Neovim reads them and never writes them.
   A hand edit in Neovim is fine; Obsidian re-quotes and reorders on its next
   open. The one-time migration of §13 writes `.base` files as content, by
   hand or by a reviewed script, checked in Obsidian. The plugin code never
   writes them.
7. **Checkbox tasks reach a base through a task view** (Tasklines' layouts,
   B8). The base's filters pick the notes, and the view lists their tasks. A
   task note (`type: task` with `status`, `due` and `priority` in
   frontmatter) remains the way to make one task a row of a note view.
8. **No Dataview of any kind.** Dataview is being retired (B7): no new
   `dataview` or `dataviewjs` blocks, and no `$=` or `=` inline queries.
   Existing ones migrate under §13, and `query/` is deleted once none is
   left.
9. **A task inside a callout is a task** (B9). The index, the kanban, the
   timeline, the overdue list, the calendar, progress counts, carry-forward,
   toggling and search all see `> - [ ]` lines, and writing one back keeps
   its `> ` prefix.

ZenNotes stays an editor for this vault, not a viewer: its desktop app hides
Obsidian `.base` files.

## 2. What the layer must serve

| Use | Obsidian phase | ZenNotes phase |
|---|---|---|
| Open a base and see a view | `X.base` file | `X.base/` folder, legacy `X.csv` + `X.csv.base.json` |
| Show a view inside a note | `![[X.base]]`, `![[X.base#View]]`, a `base` code block (with `this` = the host note) | `![[X.base]]` [INFERENCE: ZenNotes embeds a database the same way; check before that phase] |
| Rows | notes (vault index entries) | database rows in `data.csv` (+ an optional row page each) |
| Row values | `file.*`, `note.*` (frontmatter), `formula.*` | the database row's fields, typed by `schema.json` |
| Filters | an `and`/`or`/`not` tree of expression strings | a flat list of `{field, op, value}` rules, one `and`/`or` |
| Sort | a list of `{property, direction}` | a list of `{fieldId, direction}` |
| Grouping | `groupBy` one property | the board's `groupByFieldId` (a select field) |
| Hand-picked subset | — | `pickedRowIds` |
| Layouts | table, list, cards, kanban (map, plugin views) | table, board |
| Writes (later) | a cell edit writes frontmatter | a cell edit rewrites `data.csv` |
| Who writes the view file | Obsidian only | ZenNotes; Neovim later, order-preserving |

Both formats are the same shape: **a set of named views over typed rows**.
The differences are where rows come from, how a condition is written, and
who may write what. The abstraction follows those three seams.

## 3. Domain model

```mermaid
classDiagram
  class Base {
    location: BaseLocation
    views: BaseView[]
    formulas: map name→Expression
    property_labels: map property→display name
    global_filter: Condition
  }
  class BaseView {
    name
    layout: table|list|cards|board
    filter: Condition
    sort: SortKey[]
    group_by: GroupKey?
    limit: int?
    columns: ColumnSpec[]
    summaries: map property→Summary
    picked_row_ids: string[]?
    layout_options: map
  }
  class Condition {
    <<union>>
    All(children) / Any(children) / Not(child)
    Expression(ast)  — Obsidian
    Rule(property, op, value)  — ZenNotes
  }
  class RowSource {
    <<port>>
    rows(context) Row[]
    schema() PropertySchema
    writer() RowWriter?
  }
  class Row {
    id
    get(property) Value
    note: NoteRef?
  }
  class Value {
    <<union>>
    null / boolean / number / string / date / duration / link / list / file
  }
  Base --> BaseView
  BaseView --> Condition
  Base --> RowSource : rows from
  RowSource --> Row
  Row --> Value
```

- **Base**: the format-free form of a base, whichever file it came from.
  Codecs build it (§4); nothing downstream knows which format it was.
- **Condition** is one tree type holding both ways of writing a filter:
  - an Obsidian expression string becomes an `Expression` leaf;
  - a ZenNotes `FilterRule` becomes a `Rule` leaf;
  - ZenNotes' `filterConjunction` becomes `All` or `Any`.

  The engine evaluates the whole tree; each leaf kind has one evaluator. A
  third leaf kind, the vault's search-language AST (as the kanban filter
  uses), fits the same slot later (§9).
- **Property**: one name space for what a row can be asked for: `file.*`,
  `note.*` (frontmatter for a note, a field for a database row), `formula.*`. A
  property without a prefix means `note.x`, as in Obsidian 1.15.1.
  - ZenNotes fields are addressed by id internally and by name in the UI;
    the codec maps both to `note.<name>`.
- **Value** follows Obsidian's semantics, the stricter of the two:
  - null propagates through arithmetic;
  - `date - date` is a duration;
  - `date ± "7d"` parses the duration;
  - comparisons convert a string to a date when the other side is a date.

  ZenNotes' per-type comparisons (numbers numerically, checkboxes as 0/1,
  ISO dates as strings, empties last) are expressible in this model; the
  ZenNotes source converts its CSV strings to Values by field type at the
  edge.
- **RowSource** is the port between the engine and storage. It returns
  `Row`s with a lazy `get`, and a `PropertySchema` (property → type) that
  says how to convert values:
  - for notes, that is Obsidian's inference from a value's shape (a
    `[[link]]` string is a link, a date-shaped string a date). Obsidian 1.15.1
    does not consult `.obsidian/types.json` when it evaluates a base
    (`VAULT-FIT.md` §3.2, STATIC);
  - for a ZenNotes database, it is `schema.json`'s field types.

  ZenNotes has such a registry; for notes the inference is the registry.

## 4. Formats: locating and decoding a base

```mermaid
flowchart TD
  input["a path, a link target, or a ```base block"] --> locate{"base_locator"}
  locate -->|"X.base is a file"| obsidian_codec["codec_obsidian: YAML → Base"]
  locate -->|"```base block"| obsidian_codec
  locate -->|"X.base/ holds schema.json"| zennotes_codec["codec_zennotes: schema.json → Base (later)"]
  locate -->|"X.csv + X.csv.base.json"| zennotes_codec
  locate -->|"anything else"| not_a_base["not a base: diagnostic"]
  obsidian_codec --> notes_source["NotesRowSource (vault index)"]
  zennotes_codec --> csv_source["CsvRowSource (data.csv) (later)"]
  notes_source --> engine["engine.evaluate(base, view, source, context)"]
  csv_source --> engine
```

- **Detection is by what is on disk, never by the name alone.** ZenNotes'
  own name-only test is why its desktop app hides Obsidian bases
  (`OBSIDIAN-DATAVIEW-BASES.md` §4.1).
- **The locator returns a `BaseLocation`**: its format, its path, its host
  note for a block, and its view name from `#View`. A `[[X.base]]` that
  matches two bases (one of each format) is a diagnostic, not a guess.
- **A YAML subset reader** (`bases/yaml.lua`, pure Lua) covers what `.base`
  files use: block maps, block lists, lists of maps, flow lists and maps,
  single- and double-quoted scalars, plain scalars, comments.
  - The frontmatter parser cannot be reused: it is flat by design.
  - Anything outside the subset (anchors, tags, multi-document files) is a
    diagnostic for that base. It is never read partially.
- **Unknown keys are kept.** Each view's unknown keys go into
  `layout_options`, as Obsidian keeps them. That lets a later writer
  round-trip a file, and lets layouts read `columnSize`, `cardSize`, ...

## 5. Engine

`engine.evaluate(base, view_name, source, context) → ResultSet`, pure Lua.

The stages run in a fixed order:

1. **rows** from the source;
2. **picks** (ZenNotes only);
3. **filter**, `All(global_filter, view.filter)`;
4. **sort**;
5. **group**;
6. **limit**;
7. **columns**: evaluate the properties and formulas each column shows;
8. **summaries**.

`ResultSet` = `{ columns, groups = { {key, rows} }, summaries, diagnostics }`.
An ungrouped view is one group with a nil key.

Rules, taken from ZenNotes' workflow engine (`ZENNOTES-QUERIES.md` §3):

1. **Nothing throws.** Every failure is a diagnostic, with the base, view,
   property and expression named.
2. **A condition that cannot be evaluated never widens the set.**
   - A filter whose expression fails to parse, or uses an unsupported
     function, makes the whole view a diagnostic, not a partial list. This
     is ZenNotes' "executing half of a query is worse than declining".
   - A formula that errors on one row shows an error in that cell only, as
     Obsidian does.
3. **No body reads.** Every value the supported subset needs is in the vault
   index already: frontmatter, tags, links, `file.*`. Obsidian's Bases reads
   no bodies either, so this costs nothing in fidelity.
4. **Caching.** A ResultSet is cached by (base content hash, view name,
   index generation, host note path for `this`). Any index change drops it;
   at 495 notes a full evaluation is a scan of 495 entries.

`context` holds `this` (the host note for an embed or a block, the base file
when opened directly), `today` and `now`. Both times are frozen once per
evaluation, so every row sees the same instant.

## 6. Obsidian phase

### 6.1 NotesRowSource

- **A row** is a read-only view of a `VaultIndexEntry`. Like `make_entry_mt`,
  it uses lazy accessors and no copies (ARCHITECTURE M1).
- **`file.*` properties** map to index fields: `name`, `basename`,
  `fullname`, `path`, `folder`, `ext`, `size`, `ctime`, `mtime`, `tags`,
  `links` (outlinks), `embeds`, `backlinks` (inlinks), `properties`, plus the
  methods `inFolder`, `hasTag`, `hasLink`, `hasProperty` and `asLink`.
  `aliases` is not a file key in 1.15.1; `note.aliases` reads the property.
- **`note.*`** is frontmatter, matched case-insensitively as Obsidian does,
  and converted to a Value through `PropertySchema`.
- **Rows come only from markdown notes.** Obsidian also lists non-markdown
  files (attachments) that match a filter such as `file.ext == "pdf"`;
  supporting that needs the index to know about attachments. Deferred,
  listed in §11.

### 6.2 Surfaces

| Surface | What it does | Renderer independence |
|---|---|---|
| **Base buffer** | `:edit X.base` (or `gf` on a `.base` link) shows the rendered view in a scratch buffer: one view at a time, a winbar with the view's name, `]v`/`[v` to change view, `gf`/`<CR>` on a row to open the note, a key for the YAML source. | Needs no markdown renderer, so it works under md-render and render-markdown alike. |
| **Embeds in notes** | `![[X.base#View]]` and `base` code blocks render the view below the line, with `this` = the host note. | Under md-render the source buffer is not on screen outside Insert mode (Q1), so this needs an md-render adapter that splices the view into md-render's output as a markdown table, as `md_render_math.lua` does for equations. Under render-markdown, and in Insert mode, the result goes in `virt_lines` on the source buffer, as `query/render.lua` does. |
| **Picker** | `:VaultBase` picks a base and a view; another picker lists a view's rows. | Independent. |

The base buffer comes first: it needs no renderer adapter and proves the
engine on the seven real bases.

### 6.3 The supported subset, from the vault's own use

A census of the 41 bases in the live vault (7 files, 34 blocks; 2026-11-28):

- **Layouts:** 63 tables, 20 lists, 1 cards, 1 kanban.
- **Calls:** `inFolder` 52, `hasTag` 23, `isEmpty` 20, `date` 16, `hasLink`
  14, `asLink` 12, `today` 11, `if` 10, `contains` 7, `list` 6, `round` 2,
  `image` 2, `format` 2, `now` 2, `filter` 1, `join` 1.
- **Features:** `this.` in 15 bases, `limit` in 7, `groupBy` in 5, `or:` in
  4, `summaries` in 1.

The first version supports:
- every one of these calls except `image`;
- arithmetic, comparison and boolean operators;
- member access on `file`, `note`, `formula` and `this`;
- date ± duration strings, and `date - date`;
- `.days`, `.hours`, ... on durations;
- `and`/`or`/`not` filter trees;
- `sort`, a single `groupBy`, `limit`;
- `order` (the column list) and `properties.*.displayName`;
- the table and list layouts.

Cards, kanban and summaries come next; `image`, `html`, `icon` and map views
are outside it, and each shows a diagnostic naming itself.

Known traps to pin in tests (`OBSIDIAN-DATAVIEW-BASES.md`):

- **`(date(x) - today()).days`** is fractional across a daylight-saving
  change (−57.04).
- **Duration ÷ number** is a Duration, so `.round()` on it may be an error.
  The owner's `Study.base` `days_over` formula probably errors in Obsidian
  too; check before matching either behaviour.
- **A property without a prefix** means `note.x`.
- **`groupOrder: null`** means files with no value.

### 6.4 Reference results

Test against Obsidian itself.

- **Generating them:** Obsidian's CLI (1.12 and later; it works under Flatpak
  from 1.13.0) has `obsidian base:query path=… view=… format=json`, which
  needs the app running. It covers only part of the cases: it accepts
  `.base` files only, runs with `this` set to null, reads Markdown files
  only, returns no groups, and silently drops a row whose evaluation throws
  (`QUERY-LANDSCAPE.md` §6.5). The rest come from the running Obsidian
  through its debugging port, as the lab did. Store the results as fixtures.
- **The spec:** it evaluates the same bases over the same notes and compares
  row paths and cell text.
- **Updating:** new Obsidian releases change the language (1.9.2 was a
  breaking rewrite), so regenerating the fixtures is a script, not a hand
  job.

## 7. ZenNotes phase (later)

What gets added. Nothing in §3 to §5 changes.

- **`codec_zennotes`**: `schema.json` → `Base`. It maps:
  - `fields[].type` → `PropertySchema`;
  - `views[].filters` → `Rule` leaves under `All`/`Any`;
  - `sorts` → `SortKey`s;
  - `groupByFieldId` → `group_by`;
  - `pickedRowIds`, `columnOrder`, `hiddenFieldIds`, `cardFieldIds` →
    the view's fields.
- **`CsvRowSource`**: reads `data.csv` (RFC 4180, header-matched, `id`
  column) into rows whose `get` converts each cell by field type. A database
  row with a row page also answers `file.*` through that note's index entry.
- **Rule evaluator**: ZenNotes' 12 `FilterOp`s (`is`, `isNot`, `contains`,
  `notContains`, `isEmpty`, `isNotEmpty`, `gt`, `lt`, `before`, `after`,
  `checked`, `unchecked`), with its comparison rules and empties last.
- **Writes**, when wanted:
  - `RowWriter` for CSV: an atomic rewrite of `data.csv` that changes one
    cell by row id, as `database-ops.ts` does.
  - View writes to `schema.json` keep unknown keys and key order, as Go's
    `ordered.go` does.
- **Parity**: ZenNotes' shared-domain tests (`database-transforms.test.ts`)
  and Go's `internal/database` tests are the reference cases; port their
  inputs and expected outputs as fixtures.
- **Methodology change** for this vault at that point: which data lives in a
  ZenNotes database (rows you edit) and which in notes (views you read).
  That is a decision for then (§10, B5).

## 8. Module layout

One package, `lua/andrew/vault/bases/`. Everything above the line is pure Lua
(no `vim.api`, testable with `nvim -u NONE -l`), so the domain never depends
on the UI (`ARCHITECTURE.md` §6).

| Module | Layer | Job |
|---|---|---|
| `bases/value.lua` | domain | Value types, conversion, comparison, null rules |
| `bases/expression/lexer.lua`, `parser.lua` | domain | Obsidian expression strings → AST |
| `bases/expression/evaluate.lua` | domain | AST → Value, given a row and `context` |
| `bases/expression/functions/{global,file,string,number,date,list}.lua` | domain | the function library, one file per receiver type |
| `bases/condition.lua` | domain | the Condition tree and its evaluation; dispatches each leaf kind |
| `bases/model.lua` | domain | `Base`, `BaseView`, `SortKey`, ... (`---@class`) and validation |
| `bases/engine.lua` | domain | `evaluate` (§5) |
| `bases/yaml.lua` | domain | the YAML subset reader |
| `bases/codec_obsidian.lua` | domain | YAML document → `Base` |
| `bases/codec_zennotes.lua` | domain (later) | `schema.json` → `Base` |
| `bases/source_notes.lua` | service | NotesRowSource over the vault index |
| `bases/source_csv.lua` | service (later) | CsvRowSource |
| `bases/locate.lua` | service | `BaseLocation` from a path, a link or a block |
| `bases/format.lua` | domain | ResultSet → lines plus highlight spans, for the table and list layouts; one formatter for every surface |
| *— the line —* | | |
| `bases/ui_buffer.lua` | UI | the base buffer |
| `bases/ui_embed.lua` | UI | embeds and blocks in the source buffer (`virt_lines`) |
| `utils/md_render_bases.lua` | adapter | splice into md-render's view (next to `md_render_math.lua`) |

Where it meets existing code:

- **Vault index**: read through the source only. The engine never requires
  `vault_index`.
- **`query/`** (DQL) stays separate. `bases/value.lua` is the candidate for
  the shared value model that ARCHITECTURE M1 wants for `query/index.lua`'s
  Page; merge them only after the Bases engine has settled.
- **`embed.lua`**: a `![[X.base…]]` is not an image
  (`embed_images.is_image_embed` → false), so it goes down the note-embed
  path. A path-qualified target resolves to the `.base` file and shows
  `[Heading not found: #View]`; a bare name finds nothing (`VAULT-FIT.md`
  §3.1). The embed resolver should hand `.base` targets to
  `bases/ui_embed.lua`, as it hands images to `embed_images.lua`.
- **Link resolution**: `link_utils.resolve_note_via_index` returns nil for
  `Project.base`, `Projects/Project.base` and `Related.base` (checked
  2026-11-28): the index holds notes only. `.base` targets need a path
  lookup, the same hole attachments have. `gf` on a bare `[[X.base]]`
  creates `X.base.md` today (`VAULT-FIT.md` F19).
- **ROADMAP item 10** (frontmatter schema) also needs a property-type
  registry. `.obsidian/types.json` (26 entries, 22 of them the Tasks
  plugin's `TQ_*` checkboxes) can seed that one; it is not used to evaluate
  bases.
- **Glossary**: `CONTEXT.md` defines Base, Obsidian base, ZenNotes database,
  Base view, Row, Database row, Row page, Property, Formula and Base
  expression.

## 9. What the design leaves room for

- **Vault-native views**: the kanban, the timeline and saved searches can
  become `BaseView`s, using a third Condition leaf, `Search(ast)`, which
  wraps the search language. The board layout then serves the kanban, Obsidian
  `kanban` views and ZenNotes boards alike, and `task_filter.lua`'s clauses
  become a view's filter.
- **DQL translation** is no longer a "later" convenience. Every DQL block is
  migrated by hand or by a reviewed script, family by family (§13.4).
  Tasklines' "Convert Dataview task query under cursor to a base" covers part
  of the `TASK` blocks in Obsidian.
- **Writes** are a `RowWriter` per source. Notes write frontmatter through
  the existing frontmatter writer (ARCHITECTURE M4); CSV writes a cell. The
  engine stays read-only.

## 10. Decisions

| # | Decision | State |
|---|---|---|
| B1 | Obsidian Bases first; ZenNotes databases later through the same layer | **decided** 2026-11-28 |
| B2 | Neovim never writes Obsidian `.base` files | **decided** 2026-11-28 (methodology rule 6) |
| B3 | An unsupported or unparsable filter makes the whole view a diagnostic; a formula error affects only its cell | **decided** 2026-11-28 |
| B4 | Embeds under md-render get the splice adapter; this answers the deferred Q1 (decorations under md-render) for bases only | **decided** 2026-11-28 (phase 2) |
| B5 | When ZenNotes databases arrive: which data becomes database rows vs notes | **decided** 2026-11-28: decide it at phase 4 |
| B6 | Task syntax: Dataview `[due:: ]`, the vault's own convention (fields first), read with Dataview's rule: anywhere on the line. Priorities are words since B10. The installed Obsidian Tasks plugin cannot read these lines (`QUERY-LANDSCAPE.md` §3.3) | **decided** 2026-11-28; rationale corrected the same day |
| B7 | Dataview is retired. Every `dataview`, `dataviewjs`, `$=` and `=` query in the vault, in Obsidian's `Templates/` and in Neovim's templates and snippets becomes a base (§13). Neovim's engine, `query/`, was deleted early on 2026-11-28 by the owner's decision, without waiting for the census (§13.5 step 8 now covers only the content and uninstalling Dataview) | **decided** 2026-11-28; `query/` **removed** 2026-11-28 |
| B8 | Checkbox tasks appear in bases through Tasklines' three view types. Obsidian renders them with the plugin, and Neovim implements them natively (§13.2–13.3) | **decided** 2026-11-28 by the owner. It still depends on the spike of §13.5 step 1; if the spike fails, the fallback there applies and comes back to the owner |
| B9 | Tasks inside callouts (`> - [ ]`) are tasks everywhere, and writes keep the `> ` prefix | **decided** 2026-11-28 |
| B10 | Task priorities become Tasklines' words: `[priority:: highest]`, `high`, `medium`, `low`, `lowest`, replacing `1`–`5` (1 → highest … 5 → lowest). Neovim reads the words and keeps its order internally (highest first) | **decided** 2026-11-28 by the owner. Carried out in phase 0 (§13.5 step 4) |
| B11 | The study prototype's list-item analytics (`FLATTEN file.lists`, 8 blocks), its `dataviewjs` analytics (3) and its `dv.view` loaders (7, plus `Views/audit.js` and `quiz.js`) are retired, not migrated. The logs keep their data as plain text | **decided** 2026-11-28 by the owner |

## 11. Phases

| Phase | Delivers | Effort | Spec |
|---|---|---|---|
| 0 | **Now.** Stop running `dataviewjs` and `$=` in Neovim: show a one-line notice instead, which ends the freeze F1. Make callout tasks tasks everywhere (B9; F4 and its writers). Fix F22. Priorities as words (B10, §13.5 step 4) | M | index and task specs for callout tasks and word priorities |
| 1 | `value`, `expression/*`, `condition`, `model`, `yaml`, `codec_obsidian`, `engine`, `format` (table, list), `source_notes`, `locate`; the **base buffer**; the index prerequisites of `VAULT-FIT.md` §8 | L | `bases_expression_spec`, `bases_yaml_spec`, `bases_engine_spec` against Obsidian reference fixtures; the 7 real bases open without a diagnostic |
| 2 | Embeds and `base` code blocks (`this`), `embed.lua` and link hand-off, `ui_embed`, the md-render splice (B4) | M–L | embed spec; md-render adapter spec in the style of `md_render_math_spec` |
| 3 | **Task views** (§13.3): `source_tasks`, `codec_tasklines`, the task list, board and calendar layouts with their write-back. Also cards and kanban layouts, summaries, `groupOrder` | L | parity fixtures from Obsidian with Tasklines installed |
| M | **Migration** of the vault's queries (§13.4–13.5), in the vault's git repository, family by family | M–L (content) | the census of §13.5 step 8 reaches zero |
| R | **Removal** of `query/` and everything that serves it (§13.1) | M | the remaining specs pass; no reference to `andrew.vault.query` is left |
| 4 | `codec_zennotes`, `source_csv`, rule evaluator; `.base/` folders open in the base buffer | M | parity fixtures from ZenNotes' tests |
| 5 | Writes: frontmatter cell edits (notes), CSV cell edits (ZenNotes) | M | write specs, including Obsidian's reformatting of frontmatter (block lists) |
| later | Vault-native views (§9): `:VaultKanban`, `:VaultTimeline` and `:VaultCalendar` become task views over a built-in vault-wide base; attachments as rows | — | — |

Phase 0 needs nothing else. Phase 1 is self-contained. Phase 2 and phase 3
need phase 1, and phase 3 also needs the spike (§13.5 step 1). Migration
needs phases 2 and 3, because the replacements are embeds and task views
that must render in Neovim under md-render. Removal needs the migration to
be complete. Phase 4 needs only phase 1.

## 12. Phase-1 interfaces

Written 2026-11-28 as the contract for implementing phase 1. Implementation
has not started: the owner asked for documents only. This section is binding
when it does start.

### 12.1 Rules for every module

- **Package:** `lua/andrew/vault/bases/`, required as `andrew.vault.bases.<name>`.
- **Pure modules** (§8's domain rows) use plain Lua 5.1 / LuaJIT only:
  - no `vim.*`;
  - `require` only of other pure `bases` modules;
  - times via `os.time` / `os.date` in the local time zone, as Obsidian
    (moment) uses.

  They are tested with `nvim --headless -u NONE -l`.
- **No public function throws.** It returns `nil, err` instead.
- **Errors** are one type:

  ```lua
  ---@class BasesError
  ---@field kind "parse"|"unsupported"|"evaluation"
  ---@field message string        -- names the function, property or position
  ---@field position integer|nil  -- 1-based column in the expression
  ```

- **Specs** are `tests/bases_<slice>_spec.lua`, on `tests/spec_helper.lua`,
  with a "WHAT THIS IS GUARDING" header. Each sets `package.path` to its own
  checkout (as `tests/task_filter_spec.lua` does).
- **Reference behaviour** is Obsidian 1.15.1. Where the help pages are silent,
  the installed bundle answers it.
  - The bundle is `~/.local/share/flatpak/app/md.obsidian.Obsidian/x86_64/stable/*/files/resources/obsidian.asar`:
    an 8-byte header, a JSON index, then the files.
  - Its `app.js` holds Bases' expression parser as a Lezer grammar, with node
    names `LogicalExpression`, `EqualityExpression`, `RelationalExpression`,
    `AdditiveExpression`, `MultiplicativeExpression`, `UnaryExpression`,
    `Call`, `ArrayAccess`, `ObjectAccess`, `Identifier`, `NullLiteral`,
    `BooleanLiteral`, `RealNumber`, and so on (seen 2026-11-28).
  - Where neither the docs nor the bundle decide a behaviour, choose one and
    write it down in the module's header comment.

### 12.2 Value model (`value.lua`)

| Kind | Lua representation |
|---|---|
| null | `nil` |
| boolean, number, string | the Lua type |
| date | `{ kind = "date", time = <epoch seconds>, has_time = boolean }` |
| duration | `{ kind = "duration", months = integer, milliseconds = number }`; months for `M`/`y` units, applied calendar-wise |
| link | `{ kind = "link", target = string, display = string\|nil, path = string\|nil }`; `path` is the resolved relative path |
| list | `{ kind = "list", items = Value[], count = integer }`; `count` so nil items survive |
| file | `{ kind = "file", row = BasesRow }` |
| object | `{ kind = "object", fields = table<string, Value> }` |
| regex | `{ kind = "regex", pattern = string, flags = string }` |

Exports:
- `kind`, `is_truthy`, `equals`;
- `compare(a, b) -> -1|0|1`: the total order a sort uses, with null's place
  documented;
- `to_display`: Obsidian's cell text;
- constructors `list`, `date`, `duration`, `link`;
- parsers `parse_date`, `parse_duration`;
- `from_frontmatter(raw)`. Here `raw` is what the vault index stores (a
  string, boolean, number or array of strings). The kind comes from the
  value's shape, as in Obsidian: a `"[[X]]"` string becomes a link, an
  ISO date or date-time string a date. The index's `raw` is not exactly the
  YAML: quoted numbers arrive as numbers, and `|`/`>` scalars as `"|"`.

### 12.3 Row, row source and context

```lua
---@class BasesRow
---@field id string    -- for a note, its relative path
---@field note_value fun(self, name: string): any          -- frontmatter field, case-insensitive; nil when absent
---@field has_note_property fun(self, name: string): boolean
---@field note_property_names fun(self): string[]
---@field file_value fun(self, name: string): any          -- file.<name>
---@field tags fun(self): string[]                          -- without "#", body and frontmatter
---@field outlink_paths fun(self): string[]                -- resolved relative paths it links to

---@class BasesRowSource   -- source_notes now, source_csv in phase 4
---@field rows fun(self): BasesRow[]
---@field row_by_path fun(self, path: string): BasesRow|nil
---@field resolve_link fun(self, target: string, from_path: string|nil): string|nil

---@class BasesContext     -- built by the engine, read by the evaluator
---@field this BasesRow|nil
---@field now number                                 -- epoch seconds, frozen per evaluation
---@field resolve_link fun(target: string, from_path: string|nil): string|nil
---@field row_by_path fun(path: string): BasesRow|nil
---@field formulas table<string, table>              -- formula name -> AST
---@field formula_memo table                         -- per-row memo; cycles are errors
```

- **`file_value` names:** `name`, `basename`, `fullname`, `path`, `folder`
  (`"/"` at the root [INFERENCE until the fixtures pin it]), `ext`, `size`,
  `ctime`, `mtime`, `tags` (leaf tags only, as Obsidian lists them; the
  index's set adds parents, `VAULT-FIT.md` F12), `links`, `backlinks`
  (one per source note), `embeds`, `properties`, `file`. Names match
  case-insensitively.
- **`today()`** is local midnight of `now`.
- **`source_notes`:**
  - Its rows are lazy views over `VaultIndexEntry`.
  - It does not read `.obsidian/types.json` (see `from_frontmatter`).
  - It resolves outlinks through the index: an outlink has `path`,
    `display`, `embed` and `stem_lower`, and `ctime`/`mtime` on an entry are
    epoch seconds.
  - A `.base` file opened directly gets a minimal row (`file.*` only) as its
    `this`.

### 12.4 Expressions (`expression/`)

- **Parsing:** `parser.parse(source) -> ast|nil, BasesError|nil`.
  `parser.referenced_properties(ast)` gives normalised names (`note.status`,
  `file.folder`, `formula.x`) for diagnostics.
- **Evaluating:** `evaluate.evaluate(ast, row, context) -> Value, BasesError|nil`.
  An unknown function is `kind = "unsupported"`, never a throw.
- **Property names:** `evaluate.normalize_property(name)`; a bare `x` means
  `note.x`.
- **Operators:** `+ - * / %`, `== != > >= < <=`, `! && ||`, unary minus,
  member, index and method access, and list, regex and object literals.
  - Lists are 0-indexed.
  - A string compared with a date is parsed as a date.
  - `filter` and `map` have an implicit `value` and `index`.
- **Phase-1 functions** (the census of §6.3):
  - **global:** `date if list now today number duration link file max min`
  - **file:** `inFolder hasTag hasLink hasProperty asLink`
  - **any value:** `isEmpty isTruthy toString`
  - **string:** `contains startsWith endsWith lower upper trim replace split slice length title`
  - **number:** `round abs floor ceil toFixed`
  - **list:** `contains containsAll containsAny join length filter map sort unique reverse slice flat isEmpty`
  - **date:** `format` (moment tokens), `date`, `time`, `relative`, and its
    fields.
  - **duration:** the fields `days`, `hours`, `minutes`, `seconds` and
    `milliseconds`.

  `image`, `html`, `icon`, `escapeHTML`, `random` and `reduce` report
  "unsupported".

### 12.5 YAML (`yaml.lua`)

- **API:** `yaml.decode(text) -> document|nil, { line, message }|nil`.
- **Maps** decode to tables, and `yaml.key_order(map)` gives their key
  order.
- **Sequences** decode to arrays with an `n` field.
- **Scalars:** plain `true`/`false` become booleans and plain numbers become
  numbers. `null`, `~` and empty values become the sentinel `yaml.NULL`, so
  that a map keeps the key. Everything else is a string.
- **Supported:** block maps and sequences (`- key: v` included), flow
  `[...]` and `{...}`, single- and double-quoted one-line scalars, plain
  scalars (`#` starts a comment only after whitespace), `|` and `>`, comments,
  and a leading `---`.
- **Anything else** returns an error with its line: anchors, aliases, tags,
  several documents, tab indentation.
- **Acceptance:** every real `.base` file and ` ```base ` body in the vault
  decodes.

### 12.6 Model, codec, condition (`model.lua`, `codec_obsidian.lua`, `condition.lua`)

```lua
---@class BasesCondition
---@field kind "all"|"any"|"not"|"expression"|"rule"
---@field children BasesCondition[]|nil      -- all / any
---@field child BasesCondition|nil            -- not
---@field source string|nil                   -- expression: the text as written
---@field ast table|nil                       -- expression: nil when parsing failed
---@field parse_error BasesError|nil          -- expression
---@field property string|nil                 -- rule (phase 4)
---@field operator string|nil                 -- rule
---@field operand string|nil                  -- rule

---@class BasesView
---@field name string
---@field layout "table"|"list"|"cards"|"board"   -- Obsidian "kanban" -> "board"
---@field layout_name string                      -- the type as written
---@field filter BasesCondition|nil
---@field sort { property: string, direction: "ASC"|"DESC" }[]
---@field group_by { property: string, direction: "ASC"|"DESC" }|nil
---@field limit integer|nil
---@field columns { property: string, label: string }[]   -- from `order`
---@field summaries table<string, string>
---@field layout_options table<string, any>       -- every other key, kept

---@class BasesBase
---@field format "obsidian"|"zennotes"
---@field label string                            -- relative path, or "<note> (base block 2)"
---@field filter BasesCondition|nil               -- global filters
---@field formulas table<string, { source: string, ast: table|nil, parse_error: BasesError|nil }>
---@field property_labels table<string, string>
---@field views BasesView[]                       -- at least one
---@field extra table<string, any>                -- unknown top-level keys (newItemFolder, ...)

---@class BasesDiagnostic
---@field severity "error"|"warning"
---@field message string
---@field view string|nil
---@field property string|nil
---@field expression string|nil
```

- **Decoding:** `codec_obsidian.decode(document, label) -> BasesBase|nil,
  BasesDiagnostic[]`, and `decode_text(text, label)`, which also runs the
  YAML reader.
- **Conditions:** `condition.check(condition)` runs the static checks (parse
  errors, unsupported functions).
  `condition.evaluate(condition, row, context) -> boolean, BasesError|nil`.
  A `rule` leaf reports "unsupported" until phase 4.

### 12.7 Engine and format (`engine.lua`, `format.lua`)

- **Evaluating:** `engine.evaluate(base, view_name|nil, source, { this_path?, now? }) -> BasesResult`.
  A nil view name means the first view; an unknown one is a failed result.
- **Order:** rows → filter (global AND view) → sort → group → limit → cells.
  The sort is stable, over rows pre-sorted by path.
- **B3:**
  - a parse error or an unsupported function in a filter fails the view;
  - a filter error on one row excludes that row, with one counted warning;
  - a formula error stays in its cell.
- **`BasesResult`:**
  - `base`, `view` and `columns`;
  - `groups`: `{ key, label, rows = { { row, cells = { { value, error } } } } }`.
    An ungrouped view has one group whose key is nil.
  - `total`, the row count before `limit`;
  - `diagnostics`, and `failed`.
- **Rendering:** `format.render(result, { width? }) -> { lines, highlights =
  { line, start_col, end_col, group }, row_at_line }`.
  - **Table:** a header, a separator, one line per row, a group header per
    group, and a "(N rows)" footer. Widths are fitted and capped, with "…"
    for cut text.
  - **List:** `• <first column> — <others joined by " · ">`.
  - **Cards and board** render as a table, with a notice, until phase 3.
- **Highlight groups**, defined in `colors.lua`: `VaultBaseHeader`,
  `VaultBaseSeparator`, `VaultBaseGroup`, `VaultBaseLink`, `VaultBaseEmpty`,
  `VaultBaseError` and `VaultBaseFooter`.

### 12.8 Locate and the base buffer (`locate.lua`, `ui_buffer.lua`)

- **`locate.from_path(path) -> { format, absolute_path, relative_path }|nil, message`:**
  - a regular `X.base` file is Obsidian;
  - a `X.base/` folder holding `schema.json`, or a legacy `X.csv` next to an
    `X.csv.base.json`, is ZenNotes. Until phase 4 the answer is "ZenNotes
    databases are not supported yet".
  - `locate.list_bases(vault_path)` lists the bases, skipping `.obsidian`,
    `.git`, `.vault-index` and `.zennotes`.
- **The base buffer**, from `ui_buffer.open(path, { window?, view? })`:
  - **Buffer:** `<relative path> [base]`, with `buftype=nofile`,
    `bufhidden=wipe`, not modifiable, filetype `vault-base`, `nowrap`.
  - **Winbar:** `<base> · <view> (i/N) · <rows> rows`.
  - **Refresh:** re-evaluated when the index reports a change, through
    `idx:subscribe` (via `resource_cleanup.subscription_handle`) with no
    interests, debounced, and when the `.base` file is written.
    `User VaultCacheInvalidate` is not used: it fires right after an async
    build starts, before the index is current (`VAULT-FIT.md` §3.3).
- **Its keys**, buffer-local, each with a `desc`:
  - `]v` / `[v`: next and previous view.
  - `<leader>vqv`: pick a view.
  - `<CR>`: open the row's note.
  - `e`: show the YAML source in this window.
  - `R`: re-evaluate.
  - `q`: close and restore the window's previous buffer.
- **Opening a `.base` file inside the active vault** shows its view
  automatically (`config.bases.open_as_view`, default true) by swapping the
  window to the view buffer on `BufWinEnter *.base`. The YAML buffer stays
  loaded, so `e` and `:w` work. Files outside the vault are untouched, and
  the `.base` file is never written (B2).
- **Global:**
  - `:VaultBase [path]` / `<leader>vqb` picks a base and opens it.
  - `:VaultBaseView` / `<leader>vqv` opens the view of a YAML buffer, or picks
    a view in a view buffer.
  - Both are registered in `init.lua` with a palette entry, as the pins
    block is. `<leader>vq` is the existing "Query" group; `<leader>vb` is
    Bookmarks.
- **`config.bases`:** `{ open_as_view = true, max_column_width = 40,
  refresh_debounce_ms = 200 }`.
- **Failures** show in the buffer, and once through the vault's `notify`.

### 12.9 Reference fixtures

- **Fixture vault:** `tests/fixtures/bases/vault/`: about 25 notes with every
  kind of frontmatter, and about 8 `.base` files covering §12.4. Three of
  them are modelled on `Project.base`, `Books.base` and `Domain.base`. It
  holds no `.obsidian/` state except `types.json`.
- **Expected results:** `tests/fixtures/bases/expected.json`, generated by
  `tests/fixtures/bases/generate.js` (bun). The script runs the installed
  Obsidian on a COPY under `~/lab/`, over its debugging port, and backs up
  and restores `obsidian.json`. It records, for each base and view:
  - the row paths in order;
  - the group keys;
  - each column's cell text (and raw value where the app exposes it);
  - `generated_at` and the time zone, so the spec can freeze `now`.

## 13. Retiring Dataview: every query becomes a base

Decided by the owner on 2026-11-28 (B7): Dataview is no longer a query method
of this vault, in Obsidian or in Neovim. This section is the plan. The census
behind its numbers is `QUERY-LANDSCAPE.md` §9 and `VAULT-FIT.md` §4.2.

### 13.1 What is removed

| Where | What | Count |
|---|---|---|
| notes in the live vault | `dataview` blocks | 40, one of them in `Templates/` |
| notes in the live vault | `dataviewjs` blocks | 73: 58 in notes, 15 in `Templates/` |
| notes in the live vault | inline queries | about 24 in notes (`$=` counts and progress spans, `= this.x`), 5 in `Templates/` |
| study prototype | `Prototype - Study System/Views/audit.js` and `quiz.js`, loaded by `dv.view` | 2 files |
| vault documents | `CLAUDE.md`, `Templates/CLAUDE.md`, `README.md`, `Templates/README.md`, `File Placement Guide.md`, `KEYMAPS.md`, `Prototype - Study System/README.md`, `Templates/Simulation Note README.md` describe the Dataview conventions | 8 files |
| Neovim templates | `templates/*.lua`: 28 `dataview` and 7 `dataviewjs` blocks in 10 modules, plus the `$=` progress span in `project_dashboard.lua` | 10 modules |
| Neovim snippets | `fragments.lua:60-108` (two DQL snippets and a `dataviewjs` scaffold), `luasnippets/markdown.lua` | 2 files |
| Neovim engine | `lua/andrew/vault/query/`: parser, executor, `js2lua`, `api`, `render`, `index`, `types` | 8,429 lines; **removed 2026-11-28** with its commands, keys, palette entries, highlight groups, cache sizes and 15 specs |
| Neovim commands | `:VaultQuery`, `:VaultQueryAll`, `:VaultQueryClear`, `:VaultQueryClearAll`, `:VaultQueryToggle`, `:VaultQueryRebuild`; keys `<leader>vqr/vqa/vqc/vqx/vqq/vqi`; their palette entries; the `<leader>vq` which-key group; the `VaultQuery*` highlight groups; the `query_result_max` / `query_ast_max` cache sizes | 6 commands; **removed 2026-11-28** |
| Neovim specs | 15 that tested only `query/` (`dql_*`, `js2lua_*`, `query_*`, `dv_tasklist`, `inline_fields_query`, `audit_vaultc_query`), plus the query sections of `behavioral_upgrades_spec` and `test_vault_fixes` | 15 + 2; **removed 2026-11-28** |
| Neovim documents | `docs/rust-dataview-engine-plan.md`; the Dataview parts of `KEYMAPS.md`, the vault `README.md`, `AGENTS.md`, `CONTEXT.md` | **removed 2026-11-28** |
| Obsidian | the Dataview plugin (0.5.68), uninstalled by the owner at the end | 1 plugin |

The index keeps reading `[key:: value]` fields. Task fields (`due`,
`priority`, `completion`) and search depend on them, and Tasklines reads the
same syntax. Only the query languages go.

### 13.2 The final shape

After the migration, a view of the vault is one of two kinds. Both live in a
`.base` file or a ```` ```base ```` block, and are embedded with
`![[X.base#View]]`.

| Kind | Rows | Layouts | Who renders it |
|---|---|---|---|
| **Note view** | notes (frontmatter, `file.*`, formulas) | `table`, `list`, `cards`, `kanban` | Obsidian core; Neovim's engine (phases 1–3) |
| **Task view** | the checkbox tasks of the notes the base's filters select; each task carries its note's properties | `tasklines`, `tasklines-board`, `tasklines-calendar` | Obsidian with the Tasklines plugin; Neovim's engine natively (phase 3) |

There is nothing else:
- no scripts;
- no inline queries: a number shown in prose becomes a small embedded view,
  and `= this.x` is deleted, because the Properties panel already shows the
  note's own values;
- no Dataview.

**Why Tasklines** ([casazium/tasklines](https://github.com/casazium/tasklines), MIT):
- It is free and has no task limit. It makes no network requests.
- It reads Dataview fields: `[due:: ]`, `[scheduled:: ]`, `[completion:: ]`,
  `[cancelled:: ]` and any other `[key:: value]`. It also reads tasks inside
  callouts, subtasks and the nearest heading.
- It keeps each line in its own format. It changes only one line per edit,
  and refuses a line that changed since it was read.
- Its task filters, sort and grouping are stored in the `.base` file
  (`taskQuery`), so Neovim can read the same view.
- Its board and calendar match the vault's kanban and calendar.
- It has a command that converts a Dataview `TASK` block into a base.

**Alternatives considered:**
- **Bases Task Rows:** grouping is paid, and the free version stops at 200
  tasks, while the vault has about 1,200 with callouts.
- **One note per task, for every task:** about 1,200 new notes and a
  different daily workflow.
- **Keeping DQL for task queries:** ruled out by B7.

**Risks:**
- **A young plugin with one maintainer** (2026). If it dies, the `.base`
  files still render in Neovim, but not in Obsidian; Bases Task Rows is the
  fallback there.
- **Priorities as words only.** Tasklines ignores numeric priorities, which
  is why B10 rewrites them as words.
- **Fields-first lines are not verified.** The README says fields are
  "changed where they are", which suggests position-independent reading.
  The spike must confirm it.
- **Recurring tasks** are completed through the Tasks plugin, which cannot
  read fields-first lines. Today the vault has 0 `[repeat:: ]` fields, so
  this is latent.

### 13.3 Task views in Neovim

**New modules:**
- **`bases/source_tasks.lua`**, a second RowSource.
  - Its rows are the index tasks of the notes the base's filters selected,
    callout tasks included (B9).
  - A row's fields: `status`, `due`, `scheduled`, `start`, `created`,
    `completion`, `cancelled`, `priority`, `text` without the fields,
    `tags`, `section` (the nearest heading), `line` and `depth`.
  - A row also exposes its note: `note.*` and `file.*` come from
    `source_notes`.
- **`bases/codec_tasklines.lua`** decodes a Tasklines view:
  - `taskQuery`: statuses, a due preset or range, a completion window, tags,
    text, up to three sort keys, `group` and its second level;
  - `boardField` and `calendarField`.

  It keeps unknown keys. An unsupported option is a B3 diagnostic. The schema
  is pinned from Tasklines' source in the spike.

**Layouts in the base buffer:**
- **Task list:** grouped, with open, overdue and done counts per group.
- **Board:** reuses `task_kanban`'s drawing and its `m`/`M` write-back.
- **Calendar and agenda:** reuse `calendar.lua`.

**Writes:** ticking or moving a task writes that task line, through the
existing writers (`tasks.lua`, the kanban). They are made callout-safe in
phase 0, and they never touch the `.base` file, so B2 holds.

**What the index must add:** a `section` per task, callout tasks, and the
`start`, `created` and `cancelled` dates. Today those three are kept only in
`fields`.

**Later:** `:VaultKanban`, `:VaultTimeline` and `:VaultCalendar` become task
views over a built-in vault-wide base. Every task surface then runs on one
engine.

### 13.4 Family by family

| Family (census) | Count | Becomes | Changes in meaning |
|---|---|---|---|
| daily `TASK … due = date(D)` | 29 | `![[Log/Tasks.base#Due today]]`: a `tasklines` view over `Projects/` and `Log/`, due today or overdue, open | Shows today's tasks live instead of the date frozen in the note. 27 of 28 blocks were empty anyway, because the blocks queried `Projects/` while 82 of 127 dated tasks are in `Log/` |
| weekly review: `TASK … GROUP BY file.link`, callout `TASK`, progress `TABLE` | 3 + 1 JS | views in `Log/Reviews.base`: done in the last 7 days grouped by note; open grouped by note, with counts | The window is "the last 7 days", not a fixed week |
| dashboards A–D: recently completed, archived, all open, unscheduled | 40 (+4 in templates) | four task views in `Projects/Project.base`, scoped with `file.inFolder(this.file.folder)`; the task-note half is the existing "Task Notes" view | "Archived" becomes "done, older than 7 days", sorted by completion |
| home page E | 5 (+4) | task views in `Home.base` over `Projects/` and `Areas/`, grouped by project | — |
| progress F/G and the `$=` progress spans | 3 + 5 | the task list grouped by note, with its done/total counts, or Tasklines' "Note progress" column | A count with a bar, not inline prose |
| Ghost Protocol score H | 4 (+1) | tag those checkboxes `#ghost-protocol`; a task view filtered by the tag, whose group header carries the counts | The checkboxes gain a tag (a content edit) |
| `dv.view` loaders I | 4 (+3) | deleted, with `Views/audit.js` and `quiz.js` (B11) | the quiz and audit tools stop working in Obsidian |
| study analytics J, `FLATTEN file.lists` | 3 + 8 | deleted (B11); the study logs keep their `key:: value` lines as plain text | the study dashboards lose their tables |
| `$=dv.pages(…).length` counts | 6 (+4) | small embedded note views; Obsidian shows the result count | No bare number in prose |
| `= this.x` | 9 | deleted | The Properties panel shows the values |
| page-level DQL in the Neovim templates | 28 blocks in 10 modules | embeds of the existing `.base` files (`Projects/Project.base`, `Domains/Domain.base`, `Areas/…`, People, Library), or new views in them | B19 closes |

### 13.5 Steps and gates

The vault is a git repository (last commit 2026-10-19). Every content step
runs on a branch, one family per commit, so each one can be reverted alone.

1. **Spike** (S–M, before phase 3). Install Tasklines in a copy of the vault
   under `~/lab/`. Check:
   - fields-first lines, bold `**[due:: ]**`, ` : ` separators;
   - numeric and word priorities;
   - callout tasks, `- [-]`, and the format it writes for completion and
     cancellation.

   Read its source for the exact `taskQuery` schema, and record fixtures
   through the debugging port. **Gate:** if it cannot read fields-first
   lines, B8 falls back to one of two options. Either move the fields to the
   end of each line (a scripted rewrite of about 150 lines), or use task
   notes for the tasks that dashboards must show.
2. **Phase 0** (any time; independent): stop running `dataviewjs` and `$=` in
   Neovim; callout tasks everywhere; F22; priorities as words (step 4).
3. **Phases 1–3** of §11.
4. **B10** (in phase 0, before any task view exists), as one change in each
   repository:
   - **Neovim reads words.** `parse_task_fields`
     (`vault_index_parser.lua:345-408`) maps `highest` … `lowest` to the
     internal order 1–5.
   - **Everything that shows or edits a priority uses the words:** the
     kanban and timeline sort, `task-priority:` in search (which accepts
     words; numbers keep meaning the same order), and metaedit's priority
     cycling.
   - **Writers emit words:** the templates (`templates/task.lua`,
     `project_dashboard.lua`) and `fragments.lua`.
   - **The vault:** one scripted, reviewed rewrite of the 148 `[priority:: N]`
     task fields, of the `priority` frontmatter of task-note templates, and
     of the vault documents that state the 1–5 scale (`CLAUDE.md`,
     `README.md`, `Templates/`).

   Empty `[priority:: ]` fields stay empty.
5. **Content migration**, in this order, each step checked in Obsidian
   (result counts through the debugging port) and in Neovim (the same counts
   from the engine):
   1. delete `= this.x`;
   2. `$=` counts → note views;
   3. page-level DQL → views in the existing `.base` files;
   4. dashboards A–D, home page E and progress → task views in
      `Project.base` and `Home.base`;
   5. daily `TASK` blocks → the `Log/Tasks.base` embed;
   6. the weekly review;
   7. Ghost Protocol (tag, then view);
   8. the study prototype (B11): delete its 8 `FLATTEN` blocks, its 3
      analytics blocks and its 7 `dv.view` blocks (4 in notes, 3 in
      `Templates/Temporal/Study Prototype/`), the `dv.view` string built
      in `Study Ghost Write.md`, and `Views/audit.js` and `quiz.js`. Then
      mark `Prototype - Study System/README.md` as retired.
6. **Templates:** Obsidian's `Templates/`, Neovim's `templates/*.lua`,
   `fragments.lua` and `luasnippets/markdown.lua` emit only embeds and
   ```` ```base ```` blocks.
7. **Documents in the vault** (the 8 files of §13.1) state the rule: bases
   only, task views for tasks.
8. **Removal gate.** A census over the vault, `Templates/` and the Neovim
   templates and snippets must find 0 `dataview` or `dataviewjs` fences (with
   or without a `> ` prefix) and 0 `` `= `` or `` `$= `` inline queries.
   Then:
   - delete everything Neovim-side in §13.1;
   - close the items that only concerned `query/` as removed: ARCHITECTURE
     B4, B14, B18, D36–D42, D48, A6's `expression.lua` row, and `VAULT-FIT.md`
     F1 and F5–F11;
   - give `<leader>vq` to Bases alone (`vqb`, `vqv`);
   - the owner uninstalls Dataview in Obsidian.

### 13.6 What the owner decides

| # | Question | Recommendation |
|---|---|---|
| B8 | Use Tasklines for task views? | **Decided 2026-11-28: yes.** The spike still gates phase 3 |
| B10 | Priorities as words? | **Decided 2026-11-28: yes**, in phase 0 |
| B11 | The study prototype's analytics and loaders | **Decided 2026-11-28: retire them** |
| — | Daily logs show today's due tasks rather than the log's own date | Accept; the old blocks were nearly always empty |
