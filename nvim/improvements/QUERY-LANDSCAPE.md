# How Obsidian and ZenNotes query notes: the rest of the landscape

A study made on 2026-11-28 by six agents. It fills the gaps that
`OBSIDIAN-DATAVIEW-BASES.md` and `ZENNOTES-QUERIES.md` left open:

- Datacore, which got one line there;
- the Obsidian Tasks query language;
- Obsidian's core search and its ```` ```query ```` blocks;
- Omnisearch;
- the direction of Bases since 1.9;
- the Obsidian Projects plugin;
- what ZenNotes does with each of these;
- a census of every non-Bases query in the live vault.

Read those two documents first; this one only adds to them or corrects them.
§10 lists the corrections, which have already been made in the other
documents. `BASES.md` is the design this feeds.

How the claims were checked:
- **Sources:** code is cited as `file:line`, and web sources by URL.
- **No programs were run.** Nothing here is marked LAB: neither Obsidian nor
  ZenNotes was launched.
- **The Obsidian bundle:** facts marked STATIC were read from the installed
  1.15.1 bundle, `obsidian.asar`.
- **Checked by hand:** the claims that change a decision. Those are the
  Tasks plugin's trailing-field rule (§3.2), the owner's task lines (§3.3)
  and the stale project-dashboard template (§9.4).

| Source | Version | Where |
|---|---|---|
| Datacore | 0.1.29 (2026-03-23); master `1a83c5b` (2026-06-22) | `/tmp/dvres/datacore` (scratch clone; may be gone) |
| Obsidian Tasks | installed 8.4.0; clone 8.7.0 (`ba73fbf`), docs only | `/tmp/dvres/obsidian-tasks` (scratch clone; may be gone) |
| Obsidian | 1.15.1 (Flatpak), the newest release (2026-11-12) | the installed bundle |
| Omnisearch | installed 1.31.0 | `.obsidian/plugins/omnisearch/` in the live vault |
| ZenNotes | desktop v2.93.0 `bc3f57f`, `zn` `a8cf367`; both match upstream on 2026-11-28 | `~/references/zennotes`, `~/references/zennotes-tui` |

## 1. The landscape in one table

| System | A row is | Reads | Language | Declarative? | Runs scripts? | Status |
|---|---|---|---|---|---|---|
| Dataview | page, task, list item | frontmatter, inline fields, tasks | DQL | yes (`TABLE`/`LIST`/`TASK`) | yes (`dataviewjs`, `$=`) | frozen; last stable 0.5.68 |
| Datacore | page, section, block, list item, task, code block, data block | frontmatter, inline fields (a setting), Tasks emoji fields | its own query and expression languages | **no**: every view is JSX | yes (`new Function`) | pre-1.0, slow |
| Obsidian Bases | file | frontmatter and `file.*` only | Bases expressions in YAML | yes | no | core, active |
| Obsidian Tasks | checklist item | the task line only | the `tasks` block language | yes | optional (`filter by function`, off by default) | active (8.7.0) |
| Obsidian core search / ```` ```query ```` | file, with matched lines | body text, tags, properties | search operators | yes | no | core, stable |
| Omnisearch | file | text, headings, tags | a few tokens | yes | no | active |
| Obsidian Projects | file | frontmatter | GUI filters stored as JSON | yes | no | **discontinued 2025-05, archived** |
| ZenNotes databases | CSV row | the database's own CSV | view settings stored as data | yes | no | shipped |
| ZenNotes workflows | note | frontmatter, tasks | the pipeline language | yes | no | desktop only |
| ZenNotes live queries | — | — | read-only workflow statements | yes | never | design only |

The table shows two families:
- **File-row systems** (Bases, core search, Projects, Omnisearch) read
  frontmatter, and nothing inside a note's body except text.
- **Body-row systems** (Dataview, Datacore, Tasks) make a task or a list item
  a row, and they read inline fields.

No system does both declaratively. Dataview's `TASK` came closest, and it is
frozen.

## 2. Datacore

### 2.1 Data model

Datacore indexes a note as a tree of objects, not as a page with tasks
(`src/index/types/indexable.ts:7-77`, `markdown.ts:35-120`). Every object can
be queried:

| Type | Notable fields |
|---|---|
| `@file` | `$path`, `$ctime`, `$mtime`, `$size`, `$extension` |
| `@page` | `$frontmatter`, `$infields`, `$sections`, `$tags`, `$links` |
| `@section` | `$name` (the heading), its blocks |
| `@block` | `$type` (`paragraph`, `yaml`, `list-block`, `codeblock`, `datablock`), `$ordinal`, `$blockId` |
| `@list-item` | `$type` (`task` or `list`), `$line`, `$parentLine`, `$text`, `$cleantext` |
| `@task` | `$status`, `$completed` (true for `x`/`X` only), Tasks emoji dates (back since 0.1.25) |
| `@codeblock` | `$languages` (a list), `$style` |
| `@datablock` | each key of a ```` ```yaml:data ```` block |

Things that differ from Dataview:
- **Fields:** intrinsic fields start with `$`. User fields are bare names,
  matched case-insensitively. A name that is not an identifier is reached as
  `$row["key with spaces"]`.
- **Data blocks are new.** A ```` ```yaml:data ```` code block is structured
  data inside a note that can be queried without being a whole note. Nothing
  else in this study has it.
- **Inline fields are a plugin setting.** `indexInlineFields` defaults to on
  (`src/settings.ts:33`), and the comment says turning it on makes indexing
  "2-3x longer". `OBSIDIAN-DATAVIEW-BASES.md` §1.6's "inline fields become
  opt-in" is the roadmap's intent, not the shipped default.
- **Functions are values.** A lambda is a literal.

### 2.2 Index

- **Storage:** an in-memory `Datastore` (`src/index/datastore.ts:19-103`). It
  holds a map of id to object and a parent/child map. It also holds inverted
  indices for types, tags and links, a per-field `FieldIndex` and a folder
  index.
- **Per-field indices:** each field gets the index that fits it
  (`src/index/storage/fields.ts`):
  - one class for fields every object has;
  - one for id lookup;
  - one for presence;
  - a B-tree for ranges (`rating >= 8` became an index lookup in 0.1.15).
- **Execution:** the executor (`src/index/storage/query-executor.ts`) first
  flattens nesting and folds constant branches. It then answers the
  index-backed leaves (type, tag, path, link, indexed field) as sets of ids,
  intersects or unites them, and runs the expression evaluator only over the
  rows that survive.
- **Persistence:** IndexedDB through `localforage` (`src/index/persister.ts`),
  as in Dataview. `ROADMAP.md` ticks "file-based persistence" as done, but
  the shipped code still uses IndexedDB. Why is unknown.
- **Refresh:** a worker pool parses files off the main thread, throttled to
  2 threads at 75% use (`src/index/web-worker/importer.ts:18-180`). Each
  update bumps a revision and fires an `update` event at once; no debounce
  was found. Views re-render per component.

### 2.3 The query language

A query selects objects; it does not render anything
(`src/expression/parser.ts:500-636`, Parsimmon):

| Primitive | Example |
|---|---|
| type | `@section` |
| tag | `#game` |
| id | `id("Dark Souls")` |
| path | `path("Games")`; `epath("Games")` is exact and undocumented |
| field exists | `exists(rating)` |
| parent of / child of | `parentof(@codeblock)`, `childof(@page)`; `supertree` / `subtree` include the object itself |
| linked | `[[Note]]` (links to it), `linksto(q)`, `linkedfrom(q)`, `connected(q)` |
| expression | `rating >= 9`, or `expr(...)` |
| combinators | `and`, `or`, `!`, parentheses |

Datacore's documentation spells the incoming-link function `linkedto`, but
the parser accepts only `linksto`, `linkedfrom` and `connected`
(`parser.ts:579`). Fixtures should follow the parser.

**The expression language** (`parser.ts:379-463`):
- **Literals:** dates `date(2021-04-18)`, durations `dur(1 day)`, links,
  lists, objects and lambdas.
- **Access:** field access, indexing, and method calls (`a.f(b)` means
  `f(a, b)`, since 0.1.21).
- **Library:** about 70 functions (`src/expression/functions.ts`).

**Null rules** (`literal.ts:189-212`, `binaryop.ts:75-97`):
- Null sorts before everything, as in Dataview.
- Values of different types sort by the name of their type.
- Comparisons treat null specially; other operators on null were not
  traced.

### 2.4 Views

- **Every view is a script.** Views are ```` ```datacorejs ````,
  ```` ```datacorejsx ````, ```` ```datacorets ```` and
  ```` ```datacoretsx ```` blocks (`src/main.ts:26-50`). Sucrase compiles
  them, and `new Function(...)` runs them (`src/utils/javascript.ts:7-41`).
  This is the same trust model as `dataviewjs`, with no sandbox.
- **The `enableJs` setting** defaults to off (`src/settings.ts`).
- **The API:**
  - `dc.useQuery` (live) and `dc.query` (once);
  - `dc.useFile`, `dc.useCurrentFile`;
  - `dc.evaluate`;
  - `dc.require` for code blocks used as modules;
  - the components `Table`, `List`, `Card`, `Callout` and paging.
- **No declarative view exists.** A "YAML-based view format" is announced
  and not shipped. DQL does not run at all, and nothing converts it.

### 2.5 Status

- **Releases:** 0.1.29 is the latest (2026-03-23), cut by a collaborator.
  The last commit on master is from 2026-06-22. The author's own last commit
  there is from 2025-09-15, and in Dataview from 2024-06-20.
- **Activity:** 77 issues are open.
- **Bases:** neither the README, the roadmap nor the changelog mentions it.
  A Dataview discussion asking for a pointer to Bases
  ([#2655](https://github.com/blacksmithgu/obsidian-dataview/discussions/2655))
  has had no maintainer reply.

### 2.6 What carries over to the vault

- **Index first, then scan.** Answer the cheap leaves from an index as sets,
  and evaluate expressions only on the survivors. The vault's search already
  splits metadata from text this way (`search_filter/ast_split.lua`). The
  Bases engine can do the same for `inFolder`, `hasTag` and `hasLink`
  conjuncts. This is an optimisation for after phase 1, which scans.
- **Pick an index per field.** A plain table for equality, and a sorted
  array for the few fields queried by range (dates, priority).
- **A small query tree with two passes.** Flatten the nesting and fold
  constant branches before running; both are cheap rewrites of
  `BasesCondition`.
- **Do not copy** the script views or IndexedDB.

## 3. Obsidian Tasks

### 3.1 The query language

A ```` ```tasks ```` block is one instruction per line, and the lines are
ANDed (`src/Query/Query.ts:126-153`).

| Kind | Instructions |
|---|---|
| dates | `due`, `scheduled`, `start`, `created`, `done`, `cancelled` and `happens` (the earliest of due, scheduled and start). Operators: `on`, `before`, `after`, `on or before`, `on or after`, `in`. Values: absolute dates, natural language through `chrono`, ranges (`this week`, `next month`, `2026-W48`, `2026-Q4`) |
| status | `done`, `not done`, `status.name`, `status.type` |
| priority | `priority is high`, `priority above low`. **Words only** |
| text | `description`, `path`, `folder`, `root`, `filename`, `heading`, `tags`, `backlink`: `includes`, `does not include`, `regex matches` |
| dependencies | `is blocked`, `is blocking`, `id`, `dependsOn` |
| boolean | `(a) AND (b)`, `OR`, `NOT`, `XOR`, with one kind of delimiter throughout (`src/Query/Filter/BooleanField.ts`, the `boon-js` library) |
| sort, group, limit | `sort by due reverse`; `group by folder`; `limit 10`; `limit groups 3`. A fixed default sort is always appended: status type, urgency, due, priority, path |
| layout | `hide`/`show` for fields and controls; `short mode`; `show tree` |
| reuse | `preset name`; placeholders such as `{{query.file.path}}`; `explain` |
| scripts | `filter by function`, `sort by function`, `group by function`; off by default |

**The index:**
- It is built from Obsidian's metadata cache, with no cache of its own on
  disk (`src/Obsidian/Cache.ts`).
- At start it reads four files at a time. After that it re-indexes one file
  per change, and notifies listeners after 100 ms.

**Toggling a task** (`src/Task/Task.ts:353-520`):
- It sets or clears the done and cancelled dates.
- On a recurring task it creates the next occurrence with `rrule`.
- An `onCompletion` field can keep or delete the finished line.

### 3.2 The parser reads fields from the end of the line only

Tasks parses a task line from the right. It strips one recognised field at a
time from the END of the line until nothing more matches, and the rest is
the description.
- **The code:** `src/TaskSerializer/DefaultTaskSerializer.ts:300-306`, "Keep
  matching and removing special strings from the end of the description in
  any order". Every field pattern is anchored with `$` (`:65-76`;
  `DataviewTaskSerializer.ts:17-53`).
- **The docs:** "Tasks reads task lines backwards from the end of the line
  … As soon as it finds a value that it does not recognise, it stops
  reading" (`docs/Getting Started/Getting Started.md:242`).

In the Dataview format:
- **Field names:** the done date is `[completion:: ]`, and recurrence is
  `[repeat:: ]`. `( )` is read as well as `[ ]`, but `[ ]` is always
  written.
- **Priority** accepts only `highest`, `high`, `medium`, `low` and `lowest`
  (`DataviewTaskSerializer.ts:84`, `src/lib/PriorityTools.ts:48-64`).

### 3.3 The owner's tasks are not readable by Tasks

Checked by hand on 2026-11-28.

**The owner's Tasks settings** (`.obsidian/plugins/obsidian-tasks-plugin/data.json`):
- `taskFormat` is `dataview`, and there is no global filter, so every
  checkbox is a task.
- The done and cancelled dates are set automatically.
- Two custom statuses are defined, `/` (in progress) and `-` (cancelled).

**The vault's own convention puts the fields first.** It is
`- [ ] **[due:: YYYY-MM-DD]** : [priority:: N] : description`, from the
vault's `CLAUDE.md:71,143` and `README.md:84-87`. The Neovim templates
write the same:
- `lua/andrew/vault/templates/task.lua:52`;
- `templates/project_dashboard.lua:111-120`;
- `fragments.lua:53-55`.

**What the live vault holds:**

| Fact | Count |
|---|---|
| Task lines that start with `[due::` / `[priority::` / `[scheduled::` | 72 lines in 12 files |
| Task lines that end with a `[due:: ]` | 0 |
| `[priority:: 1]` … `[priority:: 5]` | 64, 41, 12, 7, 13 |
| `[priority:: N]` | 13, all in documentation (`CLAUDE.md`, examples, callouts); none on a task line |
| `[priority:: ]` (empty) | 19 |
| `[priority:: <a word>]` | 0 |
| `[completion:: ]` (the Tasks key) | 19 |
| `[completed:: ]` (a key nothing reads) | 4, in `Log/2026-02-27.md:66-69` |
| `- [/]` lines | 0, although the status is configured |
| ```` ```tasks ```` blocks | 0 |

So the installed Tasks plugin sees no due date and no priority on any of the
owner's tasks. Each line's description still contains the bracketed fields.
Only a trailing `[completion:: ]` parses.
- **Nothing breaks today:** no ```` ```tasks ```` block exists, and the
  dashboards read these fields through Dataview.
- **Dataview reads an inline field anywhere on the line.** That is why the
  owner's convention works there.
- **The Neovim vault reads them anywhere too** (`inline_fields.parse_line`).
- **What Tasks is used for:** toggling, where it appends
  `[completion:: date]`.

This corrects `BASES.md` B6, which called `[due:: ]` "what the owner's
Obsidian Tasks plugin writes". The convention is the vault's own, read with
Dataview's rule.

### 3.4 Relation to Bases

- **There is none.** Bases does not read note bodies, and no Tasks feature
  or issue connects the two. The only "Bases" mentions in the Tasks docs are
  incidental.
- **Not in the latest release:** the newest commits on `main` (30 after 8.7.0)
  add bulk "Change date" commands. They are not released yet and change no
  file format.

## 4. Obsidian core search and ```` ```query ```` blocks

### 4.1 Operators

From the help page `en/Plugins/Search.md`, confirmed in the bundle where
noted (STATIC, `app.js:263-264`):

| Operator | Meaning |
|---|---|
| `file:`, `path:`, `content:` | substring of the file name, of the path, of the body |
| `line:`, `block:`, `section:` | all terms within one line, one block, or one heading section. Block and section parse the note, and are slow |
| `task:`, `task-todo:`, `task-done:` | text within a task, any, open or done. **No date or priority filter** |
| `tag:` | the tag or a child of it: `^tag($\|/)`, case-insensitive |
| `match-case:`, `ignore-case:` | per-term case |
| `[prop]`, `[prop:value]`, `[prop:null]` | properties; the value part may use `OR`, parentheses, quotes and a regex. `[prop:>5]` style comparisons are documented, but the comparison code was not found in the bundle |
| terms | implicit AND, `OR` (upper case), `-` negation, parentheses, `"phrase"`, `/regex/` |

**Property search is a separate grammar.** The tokenizer branches on `[`
("Property cannot be nested within a property."). A property called `tag` is
therefore `[tag:x]`, and `tag:x` is the operator.

### 4.2 ```` ```query ```` blocks

- **The body is only a search string.** No per-block sort, collapse, context
  or explain option exists: the same matcher class is built from just the
  app, the string and the case flag at every call site (`app.js:264, 549,
  581, 603, 627`).
- **Results** use the Search pane's settings at render time. Forum requests
  for per-block sorting have been open since 2021.

### 4.3 Bases and search share no code

- **Separate code:** Search has its own matcher classes and operator table.
  Bases has its own function classes, and types values through a registry
  (`fromFrontMatter`) that only Bases calls (`app.js:508-509`).
- **No cross-use:** a Bases filter cannot contain a search string (forum
  request 106569, open), and a search cannot use a base.
- **The vault's design matches this.** It keeps search and bases apart, with
  a reserved `search` leaf for later (`BASES.md` §9).

### 4.4 Against the vault's own search language

`lua/andrew/vault/search_query.lua` and `search_filter/`:

| Capability | Obsidian | Vault |
|---|---|---|
| boolean logic, phrases, regex | yes | yes; regex flags `i`, `m`, `s` |
| `tag:` | the tag and its children | the same |
| `path:` | **substring** | **prefix** (case-sensitive) |
| `file:` | substring | substring of the base name |
| properties | `[prop:value]` | `prop:value`, with `> >= < <= ..` |
| `match-case:` / `ignore-case:` | yes | no |
| `line:` / `block:` / `section:` | yes | no; text matching is per file |
| tasks | text only | text, and `task-due:`, `task-priority:`, `task-state:` and more |
| `has:`, `graph:` | no | yes |
| index-only evaluation | no | yes: metadata leaves never touch ripgrep |

The vault's language already does more than Obsidian's for notes and tasks.
Two differences could surprise someone coming from Obsidian:
- `path:` is a prefix match in the vault and a substring match in Obsidian.
- The vault has no `match-case:` or `ignore-case:`.

## 5. Omnisearch

The owner has Omnisearch 1.31.0 installed.
- **How it works:** a fuzzy, ranked file finder built on MiniSearch (BM25),
  not a query language.
- **What it accepts:** `path:"…"`, `ext:`, quoted phrases and `-exclusions`.
  A `#tag` only lifts results that already match.
- **Ranking:**
  - fields are weighted (base name 10, directory 7, headings 6/5/4, tags 2);
  - fuzziness depends on term length (none up to 3 characters);
  - recency can be boosted;
  - folders can be ranked down.
- **The owner's settings:** the default weights, fuzziness `1`, no recency
  boost, diacritics folded, and no PDF, office or image indexing.

For the vault it is a model for a fuzzy "find my note" mode, which neither
`search_filter` nor the Bases engine is.

## 6. Where Bases is going

### 6.1 Timeline

1.15.1 (2026-11-12) is the newest release, and it is what the owner runs.
The expression language has been stable since 1.12: 1.14 and 1.15 changed
views and the user interface only.

| Release | Bases changes |
|---|---|
| 1.9.0–1.9.8 (2025-05 to 08, early access) | table view; camelCase methods and types (1.9.2 rewrote the language); cards; `duration`; `file.embeds`, `file.backlinks`, `file.hasProperty()`; list `+` |
| 1.9.10 (2025-08-18) | public |
| 1.9.14 | `hasTag` is case-insensitive; `contains` matches nested tags |
| 1.10 (2025-10/11) | Group by, summaries, the list view, the plugin view API, the official Maps plugin; `reduce`, `mean`, `median`, `stddev`, `html`, `random`; formula results refresh periodically |
| 1.10.1–1.10.2 | grouping by tags and by formula lists; `escapeHTML`; renaming a view updates embeds |
| 1.12 (2026-02-27) | a search box inside a base; the CLI with `bases`, `base:views`, `base:create`, `base:query` |
| 1.13 (2026-07-30) | the CLI works under Flatpak (from 1.13.0); drag a row to move its file |
| 1.14 (2026-10-05) | the kanban view; the Group menu, stored as `groupOrder`; collapsible groups |
| 1.15 (2026-11-02) | filters can be dragged and moved between "all views" and "this view"; search ignores accents |

**Announced and not shipped:**
- functions defined by plugins (the help contradicts itself on this,
  `Bases syntax.md:95` vs `:109`);
- Publish support;
- a calendar view (both still "Planned" on the roadmap).

Tasks and list items are not on the roadmap.

### 6.2 The plugin API

- **A plugin can register exactly one thing: a view type.** It uses
  `Plugin.registerBasesView` (`obsidian.d.ts:7289`, 1.10).
- **What a view receives:** the result rows, the groups, the properties, the
  summaries and the view's configuration. Rows are always vault files
  (`BasesEntry.file: TFile`).
- **What a plugin cannot do:** add functions, add row sources or properties,
  or run a base outside a view. Each has an open forum request.
- **About 265 community plugins** mention Bases:
  - map, calendar, kanban, chart and timeline views;
  - TaskNotes, with one note per task, whose views are `.base` files;
  - two that read task lines inside a base's notes: Tasklines and Bases Task
    Rows. Both read `[due:: ]` and write only that line. Tasklines also
    converts a ```` ```dataview TASK ```` block into a base.

### 6.3 Obsidian's position

- **Dataview and Datacore:** no statement in either direction. Obsidian's CEO
  moved his own vault from Dataview to Bases
  ([post](https://x.com/kepano/status/1927172924286374294)). Datacore's
  roadmap says Obsidian advised it to move away from inline fields.
- **Inline fields:** "no plans to support inline properties at the moment"
  (a moderator relaying the team,
  [forum 17092 #15](https://forum.obsidian.md/t/native-support-for-inline-intext-properties-key-value-a-la-dataview/17092)).
- **Tasks in Bases:** not planned. Licat (Obsidian team): the cache stores
  only that a task exists and where; "the actual task details are in the
  file contents, which aren't read by bases"
  ([forum 103074 #10](https://forum.obsidian.md/t/bases-support-for-tasks/103074),
  2025-06-28). That request has 121 likes and no commitment.

### 6.4 What Bases cannot express (1.15.1)

| Dataview feature | Bases |
|---|---|
| `TASK`, list items as rows | none; rows are files |
| inline fields | not read |
| `FLATTEN` | none (request 105425) |
| `GROUP BY` on a list | a list is one group key, not one group per item (request 107097, 203 likes) |
| multi-level grouping, `rows.*` | one property per view |
| inline `=` / `$=` | none |
| `dataviewjs` | no scripting |
| body or section queries | none |
| `CALENDAR` | planned; community plugins exist |
| nested objects | unsupported |

**Traps in migrating** (Toolarity, tested on 1.13.7):
- `file.*` filters also match attachments, so add `file.ext == "md"`.
- `contains` means three things depending on the type.
- Use `hasTag`, not `tags.contains`.

### 6.5 `base:query` differs from the views

STATIC reading of the CLI handler in 1.15.1. It:
1. accepts `.base` files only, so a ```` ```base ```` block cannot be
   queried;
2. iterates Markdown files only, while a view also lists attachments;
3. runs with `this` set to null;
4. silently drops a file whose evaluation throws;
5. returns flat rows keyed by display name, with values as text and no
   groups.

The CLI can therefore make reference results only for `.base` files that do
not use `this`, have no groups and match no attachments. Everything else
needs the debugging-port approach the lab used. `BASES.md` §6.4 and §12.9
already plan that; §6.4 now says why.

## 7. The Obsidian Projects plugin

- **It is dead.** The author discontinued it in May 2025, archived it on
  2025-07-18, and it was removed from the plugin directory. Its README
  recommends BRAT and does not mention Bases. The owner has 1.16.5; the last
  release is 1.17.4.
- **The owner's three projects** (Research, Personal, All Projects) all read
  `Projects/` recursively. They filter on frontmatter `category` and offer
  table, calendar and board views (`.obsidian/plugins/obsidian-projects/data.json`).
- **Bases covers what they do except the calendar.** One `Projects.base` with
  table and kanban views would replace them; a calendar needs a community
  view until core ships one.
- **The Neovim vault needs no support for its `data.json`.**

## 8. What ZenNotes does with all of this

Additions to `OBSIDIAN-DATAVIEW-BASES.md` §4 and `ZENNOTES-QUERIES.md`:

- **It ignores every query syntax.** Its editor gives a widget only to
  ```` ```mermaid ```` and ```` ```d2 ```` (`packages/app-core/src/lib/cm-mermaid-render.ts:86-88`).
  `dataview`, `dataviewjs`, `tasks`, `query`, `base` and Datacore blocks are
  highlighted code; `` `= …` `` is literal text. Nothing in either codebase
  mentions Datacore or the Projects plugin.
- **The Obsidian importer reads two files of `.obsidian/`**, `daily-notes.json`
  and `templates.json` (`apps/desktop/src/main/obsidian-import-run.ts:229-230`):
  - It never reads `types.json`, so typed properties become strings.
  - It counts `dataview` and `dataviewjs` blocks only
    (`obsidian-import/links.ts:294`).
  - It copies `.base` files as plain files and lists them in the report
    (`obsidian-import-run.ts:232-236, 254-258`).
  - It converts no query.
  - With tasks excluded, it writes `tasks: false` into every note with a
    checkbox (`:196-198`). The report says nothing about that.
- **An Obsidian `![[X.base#View]]` embed probably offers to create a note
  called `X.base`** [INFERENCE: from the link-following chain, not run]:
  - ZenNotes finds its own databases from the folder list
    (`database-links.ts:33`).
  - An Obsidian `.base` file is not in its attachment list.
  - The last fallback is "create the note" (`follow-link.ts` around
    `:249-283`).

  The live vault has 130 such embeds.
- **The fence name `query` is planned for two things.** ZenNotes' own
  live-queries design proposes ```` ```query ```` for its blocks, and lists
  the name as open question 1 (`docs/ideas/live-queries.md:81`). Obsidian
  already uses that name for search blocks.
- **The public record:**
  - One discussion asks for "SQL-like" queries "similar in spirit to
    Dataview" ([#517](https://github.com/ZenNotes/zennotes/discussions/517),
    2026-07-30). It has no reply.
  - No issue tracks live queries, and none proposes reading Obsidian `.base`
    files.
  - Open requests about ZenNotes' own databases: they do not appear in
    search (#857), and the MCP server cannot read or write them (#1073).
    "Bases" in ZenNotes' tracker means its CSV databases.
  - Already shipped: AND/OR across database filters (#394, v2.16.0), link
    discovery in cells (#500, v2.25.0), saved task filters (#731, v2.46.0).
- **No formulas, rollups or relations** exist in ZenNotes databases. `zn
  base rows` has no filter or sort flags; views exist only in the user
  interface.

## 9. The live vault's own queries

A census made on 2026-11-28 of the vault outside `.obsidian/` and `trash/`.
The counts include `Templates/`, which is shown separately where it matters.
Bases are counted in `BASES.md` §6.3.

### 9.1 `dataview`: 40 blocks in 36 notes

| Shape | Blocks | Where |
|---|---|---|
| `TASK FROM "Projects" WHERE !completed AND due = date("…") SORT priority ASC`, with the date written in | 29 | one per daily log; `Log/Daily Log.md` is a stray Templater copy |
| a weekly review's `TABLE` (progress bar), `TASK … GROUP BY file.link`, and a second `TASK` inside a callout (`:133`, found by `VAULT-FIT.md`) | 3 | `Log/Week 07 Review 2026.md` |
| `FLATTEN file.lists AS l` study-log tables | 7 | `Prototype - Study System/Study Dashboard.md` (3), course unit notes (4, using `this.file.link`) |
| another study-log table, inside a template | 1 | `Templates/Temporal/Study Prototype/Study Unit.md` |

- **Sources:** every block uses `FROM "folder"`, and every block has `WHERE`
  and `SORT`.
- **Other clauses:** 4 use `FLATTEN`, 2 `GROUP BY`, 4 `this.`, and none
  `LIMIT`.
- **Functions:** `date` 34, `contains` 4, `dur` 3, `length` 2, `filter` 2,
  `choice` 2, `round` 1, `default` 1.

### 9.2 `dataviewjs`: 73 blocks in 23 files

58 are in notes and 15 in templates. The earlier count of 45 matched only
fences at the start of a line, and missed the ones inside `> ` callouts.

| Family | Blocks | What it does |
|---|---|---|
| A–D, per project dashboard | 40 | "Recently completed", "Archived", "All open", "Unscheduled": checkbox tasks from `file.tasks`, plus task notes |
| E, home page | 5 | A–D over Projects and Areas, grouped by project |
| F, G | 3 | progress bars from `file.tasks`; one table of all projects |
| H, "Ghost Protocol" score | 4 | counts checkboxes under one heading |
| I, `dv.view(...)` | 4 | loads and runs a `.js` file from `Views/`: the vault's only use of external scripts |
| J, study analytics | 3 | pass history and calibration from `file.lists` |
| copies in templates | 15 | the same bodies with Templater placeholders |

None writes files, calls `app`, or fetches from the network. Family I is the
one that runs arbitrary code.

### 9.3 Inline queries

About 24 are in notes, and 5 more in templates:
- **`$=dv.pages(…).length` counts:** 4 on the home page and 2 on the health
  dashboard.
- **`$=` progress spans:** on 4 project dashboards. The other 5 dashboards
  have none.
- **`= this.x` echoes:** of a note's own frontmatter.

### 9.4 The Neovim project template is out of date

Checked by hand.
- **What new dashboards get:** `lua/andrew/vault/templates/project_dashboard.lua`
  writes nine `dataview` blocks. Eight are callouts (All Task Notes, Tools &
  Methodology, Related Literature, Simulations, Analysis, Meetings,
  Findings, Journal), and one is a `LIST` of backlinks (`:220-342`).
- **What existing dashboards have:** all nine project dashboards in the live
  vault have replaced those blocks with `![[Projects/Project.base#View]]`
  embeds, 2 to 9 per dashboard. `Project.base` defines exactly those nine
  views, each scoped with `this.file.folder`.

So a project made from Neovim today gets the queries every existing project
has dropped. This is bug B19 in `ARCHITECTURE.md`.

### 9.5 Inline fields

| Group | Keys | Where |
|---|---|---|
| task fields | `due`, `priority`, `completion` (`completed` 4 times) | task lines, mostly in `Log/` (§3.3) |
| study log | `mode`, `confidence`, `score`, `of`, `misses`, `type`, `logged` and others | plain list items in `Prototype - Study System/Log/`, read only through `FLATTEN file.lists` and `dataviewjs` |
| Zotero import | `Authors`, `DOI`, `Citekey`, `Related` and others | 2 literature notes from `Templates/mdnotes/Zotero Metadata Template.md` |

The Zotero template's own base block filters on `related`. But `Related::`
is only ever an inline field in the body, which Bases never reads, so that
view is always empty. Fixing it means writing `related` into the frontmatter
in that Obsidian template. It is not Neovim code.

### 9.6 What can move to a base

| Family | Blocks | To a base? | Why not |
|---|---|---|---|
| daily `TASK` | 29 | no | Bases has no task rows |
| weekly `TASK`, progress table | 2 | no | the same |
| study log, `FLATTEN` (DQL and JS) | 7 + 3 | no | list items as rows, and inline fields |
| dashboard trackers A–D | 40 | the task-note half is already in `Project.base` ("Task Notes"); the checkbox half cannot move | Bases cannot see checkboxes |
| home and weekly progress (E, F, G) | 8 | only a task-note version | the same |
| Ghost Protocol score (H) | 4 | no | checkboxes under a heading |
| `dv.view` (I) | 4 | no, and it should not be rebuilt | arbitrary scripts |
| project sub-note tables | 9 shapes | **already done** in `Project.base`; only the Neovim template lags (§9.4) | — |
| `= this.x` | ~10 | yes: a column, or just text | — |
| `$=dv.pages(…).length` | ~6 | yes, as a view's row count or a summary, but not as a number inside prose | — |

Every query left on Dataview is a query over task or list-item rows. That is
exactly the line `BASES.md` draws: note-level queries are bases;
task-level views stay with the vault's task tools (`task_filter.lua`,
kanban, timeline) and, in Obsidian, with Dataview. The vault's own
`Templates/CLAUDE.md:165` states the same rule.

## 10. Corrections made to the other documents

| Document | Was | Now |
|---|---|---|
| `OBSIDIAN-DATAVIEW-BASES.md` §0 | 45 `dataviewjs` | 73 (58 in notes, 15 in templates); 45 missed callouts |
| `OBSIDIAN-DATAVIEW-BASES.md` §1.6 | Datacore v0.1.28, 2025-09 | 0.1.29, 2026-03-23, by a collaborator; inline fields are a setting, on by default |
| `OBSIDIAN-DATAVIEW-BASES.md` §2.1 | "Obsidian staff" (forum 106720) | the quote is a moderator relaying a user; the staff source is Licat, forum 103074 #10 |
| `OBSIDIAN-DATAVIEW-BASES.md` §4.3 | Tasks reads `[due:: ] [priority:: high]` | only when the fields end the line and the priority is a word; the owner's lines meet neither |
| `OBSIDIAN-DATAVIEW-BASES.md` §5 | "Obsidian Tasks and ZenNotes have both refused scripts" | Tasks has `filter by function`, off by default |
| `BASES.md` B6 | "what the owner's Obsidian Tasks plugin writes" | the vault's own convention, read with Dataview's rule (anywhere on the line) |
| `BASES.md` §6.4 | `base:query` as the way to generate fixtures | it cannot cover `this`, blocks, groups or attachments, and drops failing rows |

## 11. What this means for the Neovim vault

1. **B1 stands, from every direction.**
   - Bases is the only declarative query system that is actively developed.
   - Dataview is frozen; Datacore is slow and script-only.
   - ZenNotes has no query feature scheduled.
2. **Task-level queries stay outside Bases.** Obsidian has said it will not
   read note bodies. Every Dataview query left in the vault is a task or
   list-item query. The vault's task filter, kanban and timeline are its
   task engine, and B6 is about reading `[due:: ]` anywhere on a line.
3. **Do not implement the Tasks query language or the Tasks parser.** The
   vault has no ```` ```tasks ```` block, and the Tasks parser cannot read the
   owner's tasks. If the owner ever wants Obsidian Tasks to read them, the
   fields must move to the end of each line and priorities must become
   words. That is a content migration, and the owner's call (question Q1
   below).
4. **Phase 1 needs no change.** Two notes go into later phases:
   - **phase 3:** add `mean`, `median` and `stddev` for summaries;
   - **phase 2:** a sidebar base whose `this` is the current buffer, as
     Obsidian's sidebar does.
5. **The codec must tolerate Obsidian rewriting `.base` files.** Since 1.15
   Obsidian moves filters between global and view level and writes
   `groupOrder`. Reading is unaffected, because the codec keeps unknown keys
   and never writes (B2).
6. **Fixtures:**
   - Use the debugging port for the bases that use `this`, groups or
     ```` ```base ```` blocks.
   - The CLI suffices for the rest.
   - Obsidian 1.15.1 is a good reference target, because the language has
     not changed since 1.12.
7. **Avoid the fence name `query`** for any future vault block: Obsidian
   uses it, and ZenNotes may.
8. **Fix the project template** (B19). It is a Neovim template, not a
   `.base` file, so B2 does not block it.
9. **Search:**
   - Note in the vault's search documentation that `path:` is a prefix match.
   - `match-case:` / `ignore-case:` would be cheap to add, if wanted.
   - Omnisearch is the model if a fuzzy note finder is ever wanted.

## 12. Open questions

| # | Question | Why it matters |
|---|---|---|
| Q1 | Should task lines ever be readable by the Obsidian Tasks plugin (fields at the end, word priorities)? | If not, Tasks is only a checkbox toggler, and Neovim's own toggling (`tasks.lua`) already writes `[completion:: ]` the same way. |
| Q2 | How should a view whose type Neovim does not know (`map`, a plugin's view) be shown: as a table with a notice, or as a diagnostic? | `BASES.md` §12.7 renders cards and board as a table until phase 3. A plugin view type needs the same rule, decided. |
| Q3 | Should the three Projects-plugin projects become one `Projects/Projects.base` now? | The plugin is dead; Bases lacks only the calendar view. |
| Q4 | Is the study-system prototype (`dv.view`, `FLATTEN` over list items) in scope for any Neovim view? | It is the vault's only script loader, and the only list-item rows. |
| Q5 | In 1.15.1, are summaries computed per group, and does grouping by a list key on the whole list? | It decides how phase 3 groups and summarises. To be checked with the debugging port. |
| Q6 | Will the owner open the live vault in the ZenNotes desktop app? | Its 130 base embeds may prompt to create notes (§8). |
