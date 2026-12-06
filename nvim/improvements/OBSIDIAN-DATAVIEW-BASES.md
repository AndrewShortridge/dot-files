# Obsidian Dataview and Bases, and how they relate to ZenNotes

A study made on 2026-11-27 by five agents. Three read sources: the Obsidian
documentation, changelogs and API typings; the Dataview documentation,
repository and installed bundle; and both ZenNotes codebases. Two ran the
installed programs in scratch vaults under `~/lab/`:

- **Obsidian:** 1.15.1 (Flatpak) with Dataview 0.5.68 and the core Bases
  plugin, driven over the Chrome DevTools Protocol.
- **ZenNotes:** the desktop app (v2.93.0) on its own profile, and `zn`
  v0.17.1.

Both lab runs left the owner's vaults and app settings unchanged: they
compared file times and checksums before and after.

A source marked **LAB** was observed in the running program. Lab scripts and
outputs are kept in `~/lab/obsidian-lab-scripts/` and `~/lab/zennotes-lab-scripts/`.
This document builds on `ZENNOTES-QUERIES.md`. `QUERY-LANDSCAPE.md`
(2026-11-28) adds Datacore, Obsidian Tasks, core search, the Projects plugin
and a census of the vault's own queries, and corrects five points here.

## 0. First: which vault is the real one

| Vault | Notes | Opened by | Query blocks |
|---|---|---|---|
| `~/Documents/Obsidian-Vault` | 495 | Obsidian (`"open": true`); `zn status` → "Workspace: /home/andrew/Documents/Obsidian-Vault" | 39 `dataview` (36 notes), 73 `dataviewjs` (23 files: 58 in notes, 15 in templates; an earlier count of 45 missed the blocks inside `> ` callouts), **34 `base` blocks (16 notes), 7 `.base` files, 130 `![[X.base#View]]` embeds in 40 notes**, 16 `` `= …` `` and 17 `` `$= …` `` inline queries, 1 ZenNotes database folder (`Untitled Database.base/`) |
| `~/Documents/Personal-Vault-Copy-02` | 205 | the Neovim vault until 2026-11-28; now its "Copy" entry | 89 `dataview`, 23 `dataviewjs`, no Bases |

**Resolved 2026-11-28 (V1):** `engine.lua` now points "Main" at
`~/Documents/Obsidian-Vault`. It used to point "Main" at the copy, and its
"Obsidian" entry at `~/Documents/Obsidian-Vault/Obsidian-Vault`, a subfolder
that no longer exists; that entry is gone.

The census in `ZENNOTES-QUERIES.md` §7 counted the copy. The live vault leans
on Bases far more than on Dataview: 130 embeds of `.base` views, and most of
its DQL blocks call `date()`.

## 1. Dataview

### 1.1 Data model

- **A page is a file plus its fields.** The `file.*` fields are `path`,
  `folder`, `name`, `link`, `outlinks`, `inlinks`, `tags` (parents
  expanded), `etags`, `aliases`, `lists`, `tasks`, `ctime`/`cday`,
  `mtime`/`mday`, `size`, `starred`, `frontmatter`, `ext`, and `day` (from a
  `date`/`day` field or a date in the file name).
  - Sources: `main.js:9502-9540`; LAB `api.page(...)`.
- **Values are typed by their shape**, in both frontmatter and inline fields:
  - an ISO string becomes a Luxon DateTime in the local time zone;
  - `3 days` becomes a Duration;
  - `"[[X]]"` becomes a Link;
  - numbers and booleans pass through.
  - Inline `a, b` is text, but `"a", "b"` is a list. A key that repeats
    becomes a list. Keys get a lower-case, hyphenated alias.
  - Sources: `main.js:9699-9743`, `:9290-9303`; LAB.
- **Inline fields** take three forms: `key:: value` on its own line, and
  `[key:: value]` or `(key:: value)` anywhere on a line.
  - A field on a plain list item lifts to the page. A field on a task stays
    on the task.
  - A bare `due:: x` on a task line is ignored (LAB).
  - Code blocks are not excluded from the scan [INFERENCE from `worker.js:9128-9150`].
- **Task fields** come only from `[k:: v]`/`(k:: v)` and from the Tasks
  plugin's emoji dates (`📅 ⏳ 🛫 ✅ ➕`).
  - Tasks priority (`⏫`), recurrence (`🔁`) and ZenNotes tokens
    (`due:… !high @status:…`) are not read (LAB).
  - `[/]` and `[-]` count as `checked` but not `completed`.

### 1.2 Index and refresh

- **Dataview keeps its own index on top of Obsidian's metadata cache.**
  - Two web workers re-read each file to extract inline fields and list items.
  - The index is cached in IndexedDB and reused when the file's mtime and
    the plugin version match.
- **Refreshing is coarse.** Any change bumps a revision and, after a 2,500 ms
  debounce, re-runs every visible block. There is no per-query dependency
  tracking (`main.js:20402-20404`, `:18609-18620`).
- **Measured (LAB):** the index updated 102 ms after a file edit; the
  rendered block updated after 2,608 ms.

### 1.3 DQL

```
query   := header [FROM source] clause*
header  := TABLE [WITHOUT ID] (expr [AS name]),* | LIST [WITHOUT ID] [expr] | TASK | CALENDAR expr
clause  := WHERE expr | SORT (expr [ASC|DESC]),+ | LIMIT n | GROUP BY expr [AS name] | FLATTEN expr [AS name]
source  := #tag | "folder" | [[note]] | outgoing([[note]]) | csv("path") | -source | (source) | source and|or source
```

(`main.js:15830-15918`.) Clauses run in the order written.

**Behaviours that surprise, and that any reimplementation must match or
refuse:**
- **Nothing sorts below null.** `null <= date(today)` is true. So
  `WHERE due < date(today)` returns undated rows. LAB: the owner's real
  "Overdue" block listed undated tasks.
- **Null sorts first** when ascending.
- **Values of different types** are compared by type name; strings with
  `localeCompare`.
- **`FLATTEN`** of an empty list removes the row.
- **A row whose expression errors** is dropped silently, unless every row
  errors.
- **`GROUP BY`** yields `{key, rows}`, and `rows.x` fetches `x` from every
  row.
- **`contains(list, x)`** matches substrings inside elements; `econtains`
  matches whole elements.

**Functions:** 65 (`main.js:14303`). There is no `now()` or `folder()`: write
`date(now)` and `file.folder`. In the owner's vaults, `now(`/`folder(` come
from Templater tags inside templates.

### 1.4 `dataviewjs` is unsandboxed

- **It is plain `eval`.** `dataviewjs` blocks and `` `$= …` `` run through
  `eval` with the full Obsidian `app`, Node `require` and `dv.io`
  (`main.js:19025-19047`). `dv.view()` loads `.js` files from the vault.
- **The CVE is still open.** CVE-2021-42057 (issue #615) has been open since
  2021, and the promised sandbox never shipped.
- **JavaScript is off by default; the owner's settings turn it on.**
- **Obsidian Tasks 8.0 made the same call**: JavaScript in its queries is now
  disabled by default. ZenNotes says "never" (`live-queries.md:73`).

### 1.5 TASK and write-back

TASK is the only DQL type that writes to files.
- Ticking a result rewrites the source line, after checking that the line
  has not changed (`main.js:15678-15703`).
- With the owner's settings it also appends `[completion:: yyyy-MM-dd]`.
- The owner's Tasks plugin is set to write Dataview format (`[due:: …]`),
  not emoji. The vault has no ` ```tasks ` blocks.

### 1.6 Maintenance and successor

- **Dataview:** 0.5.68 is installed; master is at 0.5.70, a 2025-04 beta.
  There have been no commits since 2025-04-08, and 672 issues are open. It is
  in maintenance mode.
- **Datacore** is its successor by the same author. Its latest release is
  0.1.29 (2026-03-23), cut by a collaborator; the author's own last commit
  there is from 2025-09.
  - Views are written in React/JSX, and DQL is dropped from views.
  - Inline fields are a plugin setting, on by default. The roadmap wants
    them opt-in, and the author calls them "a very non-standard Markdown
    extension".
  - `QUERY-LANDSCAPE.md` §2 has the full study.

## 2. Obsidian Bases

### 2.1 What it is

- **A core plugin.** It shipped in 1.9.0 (2025-05-21, early access) and has
  been public since 1.9.10 (2025-08-18).
- **A base is YAML**: either a `Name.base` file or a ` ```base ` block in a
  note. It describes saved views over vault files.
- **One row per file.** A row's data is the file's frontmatter plus `file.*`.
  There is no `FROM`: the whole vault is in scope until filters narrow it.
- **Bases does not read** inline fields, tasks, list items or body text.
  - Obsidian: Bases "only read the YAML/Properties and cached metadata about
    files" (forum 106720, a moderator relaying a user). The authoritative
    statement is Licat's (Obsidian team): the cache stores only that a task
    exists and where, and "the actual task details are in the file contents,
    which aren't read by bases" (forum 103074 #10, 2025-06-28).
  - LAB: inline-field columns came out empty, and `file.tasks` failed with
    `Cannot find "tasks" on type File`.

### 2.2 The file

```yaml
filters:                     # string or {and|or|not: [...]} tree; leaves are expressions
  and:
    - file.inFolder("Projects")
    - 'status != "done"'
formulas:                    # name -> expression (stored as strings)
  days_left: (date(deadline) - today()).days
properties:                  # display names only
  formula.days_left: { displayName: Days left }
summaries:                   # custom summary formulas over `values`
views:
  - type: table              # table | cards | list | kanban (1.14) | map (plugin)
    name: Active
    filters: { and: [ 'status == "active"' ] }   # ANDed with the global filters
    groupBy: { property: note.category, direction: ASC }   # camelCase; one property
    order: [ file.name, status, formula.days_left ]
    sort: [ { property: deadline, direction: ASC } ]
    limit: 50
    summaries: { formula.days_left: Average }
    columnSize: { file.name: 240 }               # any other key: per-view data the layout reads
```

- **Keys the help pages omit:** 1.15.1 also reads `newItemFolder`,
  `newItemTemplate` and `groupOrder` (since 1.14.3), and keeps keys it does
  not know.
  - Source: the unpacked `obsidian.asar`.
  - Note: `groupBy` is camelCase, not `group_by`.
- **Property prefixes:** a property without one is normalised to `note.x`.
- **Embedding:**
  - `![[Name.base]]` shows the first view.
  - `![[Name.base#View]]` shows the named view.
  - A ` ```base ` block embeds the whole base.
  - Inside an embed, `this` means the embedding note. That is how
    `Projects/Project.base` in the live vault shows each project's
    simulations from that project's dashboard.

### 2.3 Expression language

- **The language is JavaScript-like**, used by both filters and formulas:
  - arithmetic, comparisons, `! && ||`;
  - methods on typed values;
  - `filter`, `map` and `reduce` with implicit `value`, `index` and `acc`;
  - regex literals;
  - `date ± "7d"` arithmetic.
- **Functions**, by type:
  - **global:** `date duration file link list if max min now today number html image icon escapeHTML random`
  - **file:** `inFolder hasTag hasLink hasProperty asLink`
  - **list:** `contains containsAll containsAny filter map reduce join unique sort flat slice`
  - **string:** `contains startsWith lower replace split trim`
  - **date:** `format relative date time` and fields
  - **link:** `asFile().properties.x`, for lookups across notes
- **Language history** (from the changelogs):
  - 1.9.1 changed to camelCase function names.
  - 1.9.2 was a breaking rewrite to methods.
  - 1.10 added `reduce`, grouping and a plugin API for custom views
    (`registerBasesView`).
  - There is no API for plugins to add functions.

### 2.4 Bases writes

All of these were observed in the lab (LAB):
- **Cell edits** write the note's frontmatter. Formula and `file.*` cells are
  read-only.
- **Dragging a kanban card** writes the grouped property; grouping by
  `file.folder` moves the file instead.
- **"New"** creates a note in the folder given by `file.inFolder`, with the
  values the equality filters imply.
- **Sort, hide-column and group changes** made in the UI are written into the
  `.base` file.
- **Opening a `.base` file can rewrite it.** Obsidian rewrote
  `- 'type == "project-dashboard"'` without its quotes and reordered the view
  keys, before any edit.
- **Writing frontmatter reformats it**: `tags: [person]` was rewritten as a
  block list.
- **Editing a column that holds an inline field** adds a frontmatter key with
  the same name. Dataview then reads it as a two-element list.

### 2.5 Speed

Bases runs on Obsidian's metadata cache, which needs no body scan. LAB: an
embedded base re-rendered about 100 ms after a frontmatter edit, against
Dataview's 2.6 s. `file.backlinks` and lookups through `asFile()` do not
refresh by themselves.

## 3. Dataview and Bases side by side

| | Dataview | Bases |
|---|---|---|
| Ships with | community plugin, maintenance mode | Obsidian core, active (kanban in 1.14) |
| Rows | pages, tasks, list items (`FLATTEN`) | files only |
| Data | frontmatter, inline fields, task fields, `csv()` | frontmatter and `file.*` only |
| Source | `FROM` tag/folder/link/csv | none; filters over every file |
| Language | DQL plus 65 functions; JavaScript (`eval`) | YAML plus a JS-like expression language; no scripts |
| Grouping | `GROUP BY` (any expression) | one property per view |
| Writes | TASK checkboxes | cells, kanban drags, "New", the `.base` file itself |
| Refresh | debounced 2.5 s, re-runs every visible block | metadata cache, about 0.1 s |
| Saved views | no | yes (`views:`) |

Kepano, Obsidian's CEO: "I was able to translate ~3,000 dataview queries into
30 bases." They coexist: Dataview ignores `.base` files, and the two fenced
block types are handled separately.

## 4. How they relate to ZenNotes

### 4.1 Two things named `.base`

| | Obsidian `Name.base` | ZenNotes `Name.base/` |
|---|---|---|
| What | a YAML **file**: saved views over notes | a **folder**: `data.csv` + `schema.json` (+ record pages) |
| Rows | notes; edits write frontmatter | CSV rows; only record pages are notes |
| ZenNotes' counterpart | its planned live queries or "smart folders" | — |

What each program does with the other's:

- **ZenNotes desktop and web: an Obsidian `.base` file disappears.** A
  predicate checks names only. `isDatabaseInternalPath("Projects.base")` is
  true because any path segment ending in `.base` counts as a database
  folder, so the file is filtered out of the asset list; its comment calls
  this a "legacy sidecar" filter (`databases.ts:178-190`,
  `vault.ts:4486`). LAB: `listAssets()` returned `[]`.
  - `![[Projects.base]]` renders as an attachment chip pointing at a path
    relative to the note, which does not exist.
- **`zn` and the TUI: the file shows as an attachment** (Go `ListAssets`
  does not have that predicate).
  - LAB: `zn base rows Projects.base` → "No database matches".
  - LAB: `zn read Projects.base` → "Not a Markdown note".
- **Creating a ZenNotes database with the same name** fails differently in
  each program:
  - `zn base create Projects` → `lstat …/Projects.base/data.csv: not a directory`.
  - The desktop silently names it `Projects 2.base`.
  - The Obsidian file survives byte for byte (LAB).
- **Importing from Obsidian** copies `.base` files unchanged. Its report
  says: "Obsidian Bases — These came over as files. ZenNotes databases are a
  different format, so they don't open as databases." No conversion exists,
  and nothing is planned (no issue, document or code mentions it).
- **Obsidian treats a ZenNotes `Name.base/` folder as an ordinary folder**
  (LAB). `data.csv` and `schema.json` are listed as unsupported files.
  Record pages are ordinary notes, which Bases lists and Dataview indexes.
  Two traps:
  - **Link resolution:** `[[People.base]]` resolved to an unrelated Obsidian
    file `Bases/People.base` elsewhere in the vault.
  - **Display names:** record pages written with capitalised CSV headers
    (`Role`) changed Obsidian's display name of the lowercase `role`
    property everywhere.
- **Dataview can read a ZenNotes database** directly
  (`FROM csv("People.base/data.csv")`, LAB). Bases cannot.

### 4.2 Dataview in ZenNotes

- **Inert.**
  - ` ```dataview `, ` ```dataviewjs `, ` ```tasks ` and ` ```base ` render as
    highlighted code.
  - `` `= …` `` stays literal.
  - `key:: value` is plain text, and is missing from `zn read --meta` (LAB).
- **Import counts only part of it.** It counts ` ```dataview(js) ` blocks,
  not ` ```tasks `, ` ```base ` or inline queries (`obsidian-import/links.ts:294`).
- **A bare `due:: 2026-12-01` on a task line is garbled.** ZenNotes' `due:`
  regex eats the `due:`, leaving "… 2026-12-01" as the task's text, with no
  due date (LAB, both `zn` and desktop).
- **The plan** (`live-queries.md`, design only): render a DQL subset all or
  nothing; a review-first "convert" command that lifts `key::` into
  frontmatter and `[due::]` into ZenNotes task tokens; inline fields read
  only inside the query engine.

### 4.3 Task syntax across the three

| Syntax | Dataview | Obsidian Tasks | Bases | ZenNotes |
|---|---|---|---|---|
| `[due:: 2026-12-01] [priority:: high]` | yes, anywhere on the line | only when the fields END the line and the priority is a word (`QUERY-LANDSCAPE.md` §3.2). The owner's lines start with the fields and use numbers, so Tasks reads none of them | no | no (left as text) |
| `due:: 2026-12-01` (bare, on a task) | no | no | no | **garbled** |
| `📅 2026-12-01 ⏫ 🔁 every week` | dates only | yes | no | no |
| `due:2026-12-01 !high @status:doing` | no (only `#tags`) | no | no | yes |
| `[/] [-] [>]` | checked, not completed | custom statuses | — | in progress, cancelled, forwarded |
| note frontmatter `due` / `status` / `priority` | page fields | no | yes (frontmatter) | **inherited by every task in the note** |
| whole-note task `tags: [task]` (TaskNotes) | page | no | yes | yes |

The only metadata every one of these programs reads is frontmatter. Inline
fields work only in Dataview, and the task syntaxes do not overlap at all.

### 4.4 Frontmatter compatibility

ZenNotes reads frontmatter with a flat parser that keeps strings only
(`frontmatter.ts:33-72`, LAB probe). It loses:
- keys with spaces (`Due Date`);
- nested maps;
- `>` and `|` block scalars;
- types (numbers and booleans become strings);
- an unquoted `[[X]]`, which it misreads as the list `["[X]"]`.

Quoted `"[[X]]"` and block lists survive. Obsidian, for its part, rewrites
inline lists as block lists when it edits frontmatter.

## 5. What this means for the Neovim vault

1. **Bases matters more than Dataview in the live vault.** It has 130 embeds
   of `.base` views, 34 ` ```base ` blocks and 7 `.base` files, and the
   Neovim vault reads none of them (no match for `.base`, ` ```base ` or
   `bases` in `lua/andrew/vault`). A Bases reader is a well-defined job:
   - YAML, plus a JS-like expression language;
   - frontmatter, `file.*`, tags and links, all of which the vault index
     already holds;
   - no body scan.
   Obsidian's CLI (`obsidian base:query path=… format=json`, needs the app
   running) can produce the reference results to test against.
2. **Bases is closer to the ZenNotes direction than DQL is.** It is a
   read-mostly view over notes, its views are stored as data, and it has no
   script language. Its writes go through frontmatter. A Bases evaluator
   could be the "views you read" engine of `ZENNOTES-QUERIES.md` §6, with the
   search language as the picker front end. That would make the format
   Obsidian users already write the vault's query format, instead of a
   ZenNotes pipeline syntax that has not shipped (question V2).
3. **Detect a file from a folder.** A `.base` **file** is Obsidian's YAML; a
   `.base` **folder** holding `data.csv` and `schema.json` is a ZenNotes
   database. Never use ZenNotes' name-only test. Never create a ZenNotes
   database whose name matches an Obsidian base reached by `[[Name.base]]`.
4. **If DQL stays, it needs Dataview's rules for null and types**, or a
   refusal when results would depend on them. The live vault's "overdue"
   blocks are wrong in Obsidian itself, because undated tasks compare below
   every date. The vault's own `filter()` ignores its predicate
   (`query/executor_builtins.lua:204-216`, "simplified: just returns
   non-nil/non-false items"), so `length(filter(file.tasks, (t) =>
   t.completed))` counts every task. That is a bug to fix or a function to
   refuse.
5. **`dataviewjs` is a liability, not a feature to port.** It is
   unsandboxed `eval`, with an open CVE. ZenNotes refuses scripts; Obsidian
   Tasks allows them only behind a setting that is off by default. The 73
   blocks and 17 `$=` queries in the live vault run only in Obsidian today;
   `js2lua` is the vault's attempt to run them too.
6. **For metadata that must work everywhere, use frontmatter.** It is the one
   format all four programs read. For tasks there is no common syntax:
   choose a canonical one (Z1, plus V3 below) or plan a converter. Avoid bare
   `due::` on task lines, which ZenNotes garbles.
7. **Any frontmatter writer**, whether a Neovim board or Bases itself, should
   keep unknown keys, quote links, use block lists (as Obsidian does), and
   avoid keys with spaces or nested maps (as ZenNotes requires).

## 6. Verified facts worth keeping

- **Bases layouts in 1.15.1:** `table`, `cards`, `list`, `kanban`
  (LAB: `internalPlugins.getPluginById('bases').instance.registrations`).
- **`(date(x) - today()).days`** is fractional across a daylight-saving
  change: −57.04 (LAB).
- **Obsidian has no handler for `.csv` or `.json`** (LAB).
- **Dataview `csv()` parses `[[…]]` cells into links** (LAB).
- **The ZenNotes desktop keeps database files unchanged when opened**
  (LAB: `data.csv`/`schema.json` mtimes stayed the same). Obsidian does not
  do the same for `.base` files.

## 7. Questions

| # | Question | Why it matters |
|---|---|---|
| V1 | Which vault is the Neovim vault for? | **Answered 2026-11-28:** `~/Documents/Obsidian-Vault` ("Main" in `engine.lua`). |
| V2 | Should the vault's read-only query engine speak Obsidian Bases (YAML views plus expressions) rather than a ZenNotes-style pipeline? | **Answered 2026-11-28:** yes, Obsidian bases first, ZenNotes databases later through the same layer. The design is `BASES.md`. |
| V3 | Canonical task syntax: Dataview `[due:: ]` (what Obsidian Tasks writes here), or ZenNotes `due: !high @k:v`? | **Answered 2026-11-28:** Dataview `[due:: ]` (`BASES.md` B6). |
| V4 | Keep DQL rendering at all, given Bases covers page-level views and DQL's null and type rules are a trap? | If kept, DQL is limited to what Bases cannot do: TASK, `FLATTEN` and inline fields. |
