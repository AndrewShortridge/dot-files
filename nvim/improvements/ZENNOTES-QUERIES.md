# How ZenNotes handles databases and queries

A study of ZenNotes, made on 2026-11-27 because the vault's next query design
is to follow it (`ARCHITECTURE.md`, decision Q2). Eight read-only scouts read
both ZenNotes codebases: the app and its documents, and `zn`, its CLI and
terminal app. The headline claims were checked by hand against the code and
the design documents. Nothing here is decided for the vault yet: §6 proposes a
direction and §7 lists the questions that decide it.

| Clone | Commit | Language |
|---|---|---|
| `~/references/zennotes` (desktop and web app) | `bc3f57f`, v2.93.0 | TypeScript |
| `~/references/zennotes-tui` (`zn`, `zn tui`) | `a8cf367`, v0.19.0 | Go |

Paths below are relative to those two directories. `REFERENCES.md` lists both.

## 1. The model in one sentence

ZenNotes keeps three table-shaped systems apart on purpose, and says so in one
sentence (`docs/ideas/live-queries.md:136`): **"databases are rows you edit,
queries are views you read, workflows are changes you run."**

```mermaid
flowchart LR
  subgraph Databases["Databases: rows you edit"]
    base["Name.base/<br/>data.csv + schema.json + pages/"]
    view["views: table, board<br/>filters, sorts, picks (data, no language)"]
  end
  subgraph Workflows["Workflows: changes you run"]
    pipe["pipeline language<br/>tag #book | where rating >= 4 | sort rating desc"]
    ops["plan = list of write operations,<br/>applied separately"]
  end
  subgraph Queries["Live queries: views you read (designed, not built)"]
    fence["a query code block = a read-only workflow pipeline"]
  end
  notes["Markdown notes + frontmatter"]
  tasks["Tasks: checkbox lines, fixed views<br/>(list, board, calendar)"]
  notes --> pipe
  pipe --> ops
  pipe -. "same parser and engine, mutating steps refused" .-> fence
  base -. "record pages are notes" .-> notes
  notes --> tasks
```

| System | Exists? | What it is |
|---|---|---|
| Databases | shipped | Editable rows in a CSV file, with typed columns and saved views. Not a view of notes. |
| Workflows | shipped (v2.20, web v2.29) | A pipeline language over notes: a source, then filters, sorts and limits, then rendering or changes. |
| Live queries | **design only** (`docs/ideas/live-queries.md:5`, "Design document, nothing shipped") | Dataview's role: a code block in a note that renders a read-only view. Planned as a read-only workflow pipeline. |
| Task views | shipped | Fixed functions that bucket checkbox tasks into list sections, board columns and calendar days. No query language. |
| Search | shipped | A scored fuzzy finder over titles, paths, excerpts and `#tag` tokens, plus full-text search (ripgrep or a line scan). No query language. |

## 2. Databases

### 2.1 On disk

```
Name.base/data.csv      rows; an `id` UUID column gives each row its identity
Name.base/schema.json   field types, select options, views, row → page map
Name.base/pages/        one optional markdown note per row ("record page"); `zn` 0.17.1 writes them directly in Name.base/ instead
```

(`packages/shared-domain/src/databases.ts:16-47`; Go: `internal/database/schema.go:8-21`.)

- **The folder is the database.** Renaming or moving it needs no path
  rewriting: record-page paths are stored relative to it.
- **A loose `Name.csv` is also a database.** Its schema sidecar is
  `Name.csv.base.json`, and it can have no record pages until converted
  (`zn base convert`, `:dbconvert`). This is the layout from before v2.4.0,
  still read and migrated (`apps/desktop/src/main/vault.ts:1916`).
- **Cells stay strings.** Each cell is the raw CSV string; a field's type is
  applied only when values are parsed, formatted and compared, so a file
  edited by hand round-trips unchanged.
- **CSV columns are matched to fields by header name**, so reordering columns
  outside the app is harmless (Go: `internal/database/csv.go:117-124`).
- **Unknown field types degrade.** They render as text and round-trip
  untouched (`packages/bridge-contract/src/databases.ts:1-9`, issue #500).
  The Go side keeps `schema.json` as an order-preserving JSON object so that
  unknown keys survive byte for byte (`internal/database/ordered.go`).
- **A CSV without a sidecar has its schema inferred from 50 sample rows**:
  checkbox, then number, then date, else text. Select columns are never
  inferred: they need the user's intent (`database-csv.ts` `inferColumnType`).

```ts
// packages/bridge-contract/src/databases.ts (trimmed)
type FieldType = 'text'|'number'|'checkbox'|'date'|'select'|'multiSelect'|'note'|'noteMulti'
interface DbField { id: string /* uuid, not the header */; name: string /* CSV header */
  type: FieldType; options?: SelectOption[]; optionsSource?: SelectOptionsSource
  width?: number; hidden?: boolean }
interface DbRow { id: string; cells: Record<string /* field id */, string> }
interface DatabaseSidecar { version: 1; idFieldId: string; fields: DbField[]
  views: DbView[]; activeViewId: string; pages?: Record<string /* row id */, string /* path */> }
```

Field types worth noting:

| Type | Stored as | Why |
|---|---|---|
| `select`, `multiSelect` | plain strings, comma-joined for multi | Grouping, filters and older builds rely on ordinary strings (`docs/ideas/database-note-links.md`). An option may not contain a comma. |
| `note`, `noteMulti` | `[[A]] [[B]]` | Titles can contain commas, and the raw CSV stays readable in Obsidian. |
| `optionsSource` on a select | picker setting: every note, a folder subtree, or a `#tag` | Offers note titles as options; the stored value is still a plain string. |

### 2.2 Record pages

A row can own a note under `pages/`. Its frontmatter is the row's fields
(except the id and the title field) and its heading is the title
(`database-records.ts` `composePageBody`). The row is the source of truth; the
page is re-mirrored when opened. "Create pages for all records" adopts a
matching file that is already there instead of writing `Title 2.md`
(`recordPageToAdopt`, `planRecordPages`).

**Only record pages enter the link graph.** A `[[link]]` inside `data.csv` is
not a backlink. "Indexing CSV cells means teaching every indexer (desktop
main, MCP, Go, mobile) about databases: a cross-cutting decision for its own
day" (`docs/ideas/database-note-links.md`).

### 2.3 Views, filters and sorts: data, not a language

```ts
type FilterOp = 'is'|'isNot'|'contains'|'notContains'|'isEmpty'|'isNotEmpty'
              |'gt'|'lt'|'before'|'after'|'checked'|'unchecked'
interface FilterRule { fieldId: string; op: FilterOp; value?: string }
interface SortRule { fieldId: string; direction: 'asc'|'desc' }
interface DbView {
  id: string; name: string; type: 'table'|'board'
  filters: FilterRule[]; filterConjunction?: 'and'|'or'   // one conjunction for the whole list
  sorts: SortRule[]
  pickedRowIds?: string[]                                 // "picks": a hand-picked subset
  columnOrder?: string[]; hiddenFieldIds?: string[]; columnWidths?: Record<string, number>
  groupByFieldId?: string                                 // board: a select field
  boardColumnOrder?: string[]; cardFieldIds?: string[]
}
```

- **Evaluation is a fixed pipeline**: pick → filter → sort
  (`database-transforms.ts` `viewRows`; Go `transforms.go`).
- **Comparisons follow the field's type**: numbers numerically, checkboxes as
  0/1, dates as ISO strings, text with locale-aware numeric collation. Empty
  values sort last in both directions.
- **Board grouping** buckets rows by a select field in option order, plus an
  "empty" column. Moving a card writes the group-by cell, including clearing
  it for the empty column.
- **Picks** are applied before filters. A picked row that was deleted is
  ignored rather than pruned, so that "a deleted row never costs a schema
  write". A row added while a picked view is active joins the picks, so it
  does not vanish.
- **Conjunction**: `filterConjunction` was added later as an optional field,
  so views saved before it keep AND. There is no nesting.
- **No query language**: views are edited only through menus. Go's
  `zn base` CLI cannot filter, sort or choose a view at all; it is row CRUD by
  id or title.

### 2.4 Execution

No index and no incremental computation. A database is read whole on open,
`pick → filter → sort` runs over every row on each render, and each edit
rewrites the file: `data.csv` alone for cell edits, both files when the schema
changes. Writes are atomic, and the watcher ignores its own temporary files.
One pure module (`database-ops.ts`, behind a `DatabaseFileOps` interface)
serves the desktop, web and server transports. A load that fails is not
retried automatically: it once showed the same error 1,089 times in one
session (`DatabaseView.tsx`).

### 2.5 Keyboard

The grid's keys are one pure, separately tested function,
`databaseGridKeyAction(event, vimMode)` (`packages/app-core/src/lib/database-grid-keys.ts`):

- **Keys that always work**: arrows; Enter to edit; Space to select or toggle
  a checkbox; Escape; Delete with confirmation ("a row has no undo"); Shift+F10
  for the menu.
- **Vim mode adds letters**: `hjkl`, `H`/`L` to move a column, `0`/`^`/`$`,
  `gg`/`G`, `dd`, `i` to edit, `x` to select, `a` to add a row, `o` to open
  the record page, `O` to create pages for every row, `c` for the columns
  menu, `m` for the menu.
- **Chords** (Ctrl, Alt, Cmd) are never claimed by the grid.
- **The board mirrors the tasks kanban** so the keys carry over: `h`/`l`
  across columns, `j`/`k` between cards, `H`/`L` to move a card.

`zn tui` (`internal/tui/views_database.go:694-858`) adds:

- **Header row**: `k` on the first row enters it. There `t` sets the column
  type, `H`/`L` move the column, `x` hides it, `a` adds a field, `dd` deletes
  it, `s` sorts and `f` filters on it.
- **Grid**: `s` cycles the sort (ascending, descending, none), `v`/`V` switch
  and manage views, `R` shows the raw JSON.
- **Cell edits by type**: a date accepts `today`, `+3d` or `fri`; a select
  mints a new option when you type one; a note field opens a note picker and
  writes `[[Title]]`.
- **After every edit** the cursor returns to the same row by id.

## 3. Workflows: the one pipeline language

`packages/shared-domain/src/workflows/` (`parse.ts`, `nodes.ts`, `engine.ts`,
`validate.ts`, `serialize.ts`; 3,253 lines for the four core files) is the
single implementation behind the canvas, the text editor and the planned MCP
tools. A workflow is a markdown file in `.zennotes/workflows/`: frontmatter
(`name`, `trigger`, `status`) and one statement per line.

```
# books worth re-reading
good = tag book | where rating >= 4
good | sort rating desc | render table title, rating, author | write "Lists/Best books.md"
```

```ebnf
Statement := [Wire "="] Segment ("|" Segment)*      (* parse.ts:200-266 *)
Segment   := Verb Token*                             (* quotes respected; "#" at column 0 is a comment *)
First     := Source | Wire                           (* a wire read twice is how a pipeline branches *)
```

| Kind | Verbs |
|---|---|
| source | `all`, `folder F`, `tag T`, `search Q` (reads bodies), `current`, `selection` |
| filter | `where FIELD OP VALUE` (reads bodies), `tagged T`, `not-tagged T`, `no-tags`, `in F`, `matching GLOB`, `contains TEXT` (reads bodies), `since DURATION` |
| order | `sort FIELD [asc\|desc]`, `limit N`, `dedupe` |
| combine | `union WIRE`, `subtract WIRE` |
| change (mutating) | `set`, `add-tag`, `remove-tag`, `move`, `rename`, `append`, `prepend`, `apply-template`, `archive`, `trash` |
| render | `render table\|list\|count\|links [columns]` |
| sink (mutating) | `write`, `write-section`, `create-each`, `notify`, `clipboard` |
| compose | `call WORKFLOW` |

Operators: `= != > >= < <= contains matches`. One field vocabulary serves
`where`, `sort` and `render table`: `title`, `path`, `folder`, `created`,
`updated`, then any flat frontmatter key (`engine.ts:506-521`).

The engine's rules (`engine.ts:10-33`):

1. **Nothing throws.** Every failure is a diagnostic, and planning continues.
2. **A step that cannot be evaluated never widens the set**: it yields
   nothing rather than passing everything through.
3. **An erroring statement contributes no writes**, but its wire is still
   published, so the canvas never goes blank while you type.
4. **Bodies are read lazily**, only for steps whose definition says
   `needsBody`, and cached for the run: "a `where` over 5000 notes touches disk
   exactly zero times" when nothing downstream needs a body.

Other properties:

- **Read-only is structural.** The `VaultReader` the planner gets has no write
  method (`types.ts:257`). Planning returns a list of operations, and a
  separate applier runs them, so a dry run is simply the plan.
- **Statements run in dependency order** (a topological sort on wire names),
  not file order. A cycle is reported per statement.
- **Comparisons**: numeric when both sides are numbers, otherwise
  case-insensitive text. A typed `YYYY-MM-DD` is bridged to the epoch fields
  `created` and `updated`; without that bridge a text comparison would match
  everything or nothing (`engine.ts:566-599`).
- **`matches` is a hand-written Thompson NFA** limited to what RE2 can run
  (no backreferences, no lookaround, bounded states), so that a shared
  workflow file cannot trigger catastrophic backtracking, and so a Go port can
  run the same patterns (`matches.ts`).
- **Known gap**: `render table` with a frontmatter column does not declare
  `needsBody` and shows empty cells (`live-queries.md:99-101`).
- **Not in Go.** `zn tui` refuses `:workflow` ("desktop only",
  `internal/tui/commands.go:31,716`). Remote runs are planned in the browser
  and applied by a Go server in a third repository that we do not have.

## 4. Live queries: the design ZenNotes chose for Dataview's role

From `docs/ideas/live-queries.md`. Not implemented in either codebase.

- **A query block is a read-only workflow pipeline** (`:81`): a ` ```query `
  block whose body is ordinary workflow statements, planned by the same
  engine. Read-only is enforced by refusing mutating verbs in the registry,
  not by forking the parser. A refused verb shows a card: "queries are views;
  to change notes, make this a workflow".
- **No second language** (`:72`): "DQL ... Not adopted for authoring; two
  query languages in one app is a bug."
- **Dataview blocks are read through a translator, all or nothing**: `TABLE`,
  `LIST` and `TASK` with `FROM #tag|"folder"|[[note]]`, `WHERE` with and/or
  comparisons, `SORT` and `LIMIT`. Anything else (`GROUP BY`, `FLATTEN`,
  functions) shows an information card: "executing half of someone's query is
  worse than declining" (`:176`).
- **`dataviewjs`: never.** "It is a plugin platform by another name, and that
  platform was built and reverted on purpose."
- **Dataview inline fields (`key:: value`)** are read only inside the query
  engine's own body parse, never by other indexers.
- **Phases**: 1, the `query` block. 2, `TASK`-style views joined against the
  existing task index, plus a "convert this block" command. 3, saved queries
  as "smart folders" in the sidebar (called the highest-leverage addition),
  and "convert to workflow", which promotes a view into a change.
- **Liveness** re-plans on note-store changes, debounced, keyed by
  (block text, notes revision). How finely to invalidate when bodies are
  needed is left open.
- **One evaluation feeds both the editor widget and the reading view**, so
  they cannot disagree. Keyboard navigation through a rendered result is
  required: "learned the hard way".

## 5. Tasks and search

### 5.1 Tasks

- **Model** (`packages/bridge-contract/src/tasks.ts`; Go `internal/vault/tasks.go`):
  - A task is a checkbox line (`[ ]`, `[x]`, `[>]` forwarded, `[-]`
    cancelled, `[/]` in progress), or a whole "file task", a note with
    `tags: [task]`.
  - Metadata is an inline grammar: `due:2026-12-01`, `!high|!med|!low`,
    `@waiting`, `@key:value`, `#tag`, a trailing `^blockid`. It is not
    Dataview's `[due:: ...]`.
  - Id: `path#index`.
  - A note can opt out with frontmatter `tasks: false|note`.
- **No query language and no persisted index**:
  - Every refresh rescans the vault.
  - The list view uses fixed buckets: today, upcoming, undated, waiting, done,
    forwarded, cancelled.
  - The board groups by status, priority, a due-date bucket, folder or any
    `@field`.
  - The calendar buckets tasks by due and by scheduled date. A scheduled entry
    is marked `»`, and done, cancelled and forwarded tasks without an explicit
    date are dropped.
- **Filters**:
  - The shared filter is plain substring matching over text, `#tag`, `!prio`
    and `@field:value`.
  - `zn tui` adds an opt-in structured grammar behind a `where:` prefix: terms
    such as `due:today is:open -tag:x`, joined by AND, with `-` to negate
    (`internal/tui/views_tasks.go:146-220`).
  - Saved filters (`:savefilter`) live in `config.toml`. "Shared saved
    queries have the desktop's substring semantics. The terminal's structured
    operators remain available behind an explicit where: prefix"
    (`internal/tui/task_filters.go:11`).
- **Writing back**:
  - Moving a card rewrites the single token on that line, or the frontmatter
    field of a file task (`setTask*AtIndex` in `tasklists.ts`).
  - A board grouped by folder is read-only.
  - Checking off a recurring task inserts the next occurrence above the line
    and turns the finished line into a record. The next date is the first one
    after both the due date and today, computed in UTC days.

### 5.2 Search

- **Note finder** (`note-search.ts`; Go `internal/search/notes.go`):
  - Whitespace-split. A `#tag` token is a hard AND filter; the rest is free
    text.
  - Scoring tiers: exact 1000, prefix 900, word start 700, substring 500,
    then fuzzy subsequence.
  - Fuzzy is tried only for queries of 4 or more characters, and only when
    nothing else matched.
  - Fields are weighted: title 0.7, path 0.25, excerpt 0.2, tags 0.1.
  - Diacritics are folded (NFD, then combining marks removed;
    `internal/search/fold.go`).
- **Full-text search**:
  - ripgrep, or a built-in line scan.
  - The Templates folder is excluded unless the query starts with its path
    (issue #1024).
- **No saved searches.**
- **`zn tui` keeps the interface responsive**:
  - A 120 ms debounce before searching.
  - Every request carries a generation number, and stale results are dropped.
  - Its own writes are patched into the in-memory index at once, and their
    file-watch echoes are ignored for 2 s.
  - Any external change reloads everything.

## 6. What this means for the vault

> **Superseded in part (2026-11-28).** The owner chose Obsidian Bases as the
> vault's first query format and ZenNotes databases as the second, through
> one layer: see `BASES.md`. Point 1 below (a ZenNotes-style pipeline as the
> engine) is replaced by that design; points 2 and 4 to 7 still hold, and
> §2's database model is what `BASES.md` §7 builds on.

The vault today has more query machinery than ZenNotes, and in more
languages:

| Vault today | ZenNotes counterpart |
|---|---|
| DQL blocks (`query/`: `TABLE/LIST/TASK ... FROM ... WHERE ... SORT ... GROUP BY`) | live queries (design): read-only pipelines; DQL only translated, all or nothing |
| `dataviewjs` through `query/js2lua` (2,959 lines) | rejected permanently |
| Picker search language (`field:value`, `has:`, `task-*:`, `graph:`, AND/OR/NOT) | the note finder (no language) and the task filter's `where:` grammar |
| Kanban / timeline `f` filter group (search-language task conditions) | task board filter: substring by default, `where:` structured |
| Vault index (JSON, incremental) | none: rescans; the in-memory index is rebuilt wholesale |
| No editable tables | databases (`.base`) |
| No change pipeline | workflows |

Proposed direction, for the owner to confirm (§7):

1. **One read-only query engine built as a pipeline over the vault index.**
   - The AST is a list of steps over a note set: source, filter, sort, limit,
     render.
   - Its reader has no write method; render returns lines and diagnostics.
   - It follows the four engine rules of §3: no throwing, never widen a set,
     an erroring step contributes nothing, lazy `needsBody`.
   - The vault index already holds what the metadata-only steps need, so most
     queries never read a file.
2. **The search language stays and becomes the pipeline's condition
   language.** A `where` step takes a search-language expression, so
   `task-due:<7d -#waiting` means the same thing in a picker, on the kanban
   board and in a query block. That keeps ZenNotes' "one language" rule
   without dropping our AND/OR/NOT, `has:` and `graph:`, which ZenNotes'
   `where FIELD OP VALUE` lacks. The kanban filter
   (`task_filter.lua`) already works this way.
3. **DQL becomes a translator, all or nothing.**
   - A DQL block that translates completely into the pipeline renders.
   - Anything else (`GROUP BY`, `FLATTEN`, functions) shows "not supported"
     with the reason; nothing is ever partly executed.
   - A "convert this block" command rewrites a block into the pipeline form
     after review.
   - What happens to `dataviewjs` and `js2lua` is Q2 below.
4. **Saved views are data, in ZenNotes' `DbView` shape**: filters, a
   conjunction, sorts, picks, group-by and columns. They serve the kanban and
   timeline (saved filters, picks for "this week's tasks") and, later, the
   "smart folders" of §4.
5. **Board moves write one field.** Moving a card writes the group-by value
   on the task line or in the frontmatter as a single-token edit. A grouping
   that has no sensible edit (folder) is read-only. ARCHITECTURE M3's
   `task_ops` is where this lives.
6. **Copy these small things whatever the larger decisions are**:
   - the tiered scorer with field weights and the 4-character fuzzy
     threshold;
   - diacritic folding;
   - generation numbers on asynchronous picker requests;
   - ignoring the file-watch echoes of the vault's own writes;
   - stopping after a failed load (no retry storms);
   - the dual key layer (keys that always work, plus Vim letters, chords
     never claimed) for any new grid or board.
7. **Do not copy**:
   - **Rescanning on every change**: the vault index is already better.
   - **A CSV store**, unless Z1 says the vault is shared with ZenNotes.
     Without that, "a folder of notes whose frontmatter is the row" gives
     ZenNotes' table and board views with no second file format.

## 7. Questions that decide the design

`OBSIDIAN-DATAVIEW-BASES.md` (2026-11-27) answers part of Z1 from evidence:
the live vault, `~/Documents/Obsidian-Vault`, is open in both Obsidian and
ZenNotes and uses Obsidian Bases heavily. Its questions V1-V4 come before
Z2-Z3.

| # | Question | Why it matters |
|---|---|---|
| Z1 | Is this vault also opened in ZenNotes (desktop or `zn`)? `utils/root.lua` already treats `.zennotes` as a vault marker. | If yes, the vault should read and write ZenNotes' formats exactly: `.base` databases, the inline task grammar (`due:`, `!high`, `@key:value`), workflow files. If no, notes-as-rows and the Dataview task fields can stay. |
| Z2 | Retire DQL as a way of writing queries (translator only) and delete `dataviewjs` / `js2lua`? | ZenNotes' strongest rule. It deletes the largest and least-tested part of `query/` (ARCHITECTURE D36-D42, D48, A6), but most blocks already in the vault would stop rendering unless the translator grows (census below). |
| Z3 | Pipeline syntax: ZenNotes' workflow verbs as they are, or the vault's own? | Their verbs make blocks portable to ZenNotes if live queries ship there. Our own could be terser, at the cost of portability. |
| Z4 | Are editable databases (rows you edit) wanted at all, or only queries? | Decides whether §2 is a model to build or only a reference. |
| Z5 | Are workflows (changes you run) in scope? | A pipeline built read-only, with plans as data, leaves room for them later at no cost now. |

**What is in the vault now** (`~/Documents/Personal-Vault-Copy-02`, counted
on 2026-11-27): 89 `dataview` blocks in 28 notes (9 of the notes in
`Templates/`) and 23 `dataviewjs` blocks in 9 notes (3 in `Templates/`); no
other query block. 60 of the 89 DQL blocks call a function or use
`GROUP BY`, which ZenNotes' all-or-nothing translator would decline. The
functions used: `contains` (in 28 blocks), `link` (21), `date` (14), `dur`
(4), `now` (2), and one each of `folder`, `round`, `filter`, `default`,
`length`, `dateformat`; `GROUP BY` appears twice. A translator for this vault
would need at least `contains`, `link`, `date` and `dur`, or most blocks would
stop rendering. The 23 `dataviewjs` blocks would need rewriting, by hand or
with a one-off conversion, before `js2lua` could go.
