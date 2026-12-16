# The vault's implementation roadmap, from the biggest improvement to the smallest

Written 2026-11-28 from eight investigations, one per slice of the ideas
already written down:
- `ROADMAP.md` items 1–5, and items 6–12;
- `ARCHITECTURE.md`'s bugs and models, and its structure;
- performance (`ZED-IDEAS.md` and `ARCHITECTURE.md` §8);
- the Bases program with `VAULT-FIT.md`;
- a fresh maintainability audit;
- the owner's actual use.

**How every item was checked:**
- **Against today's code.** No vault code had changed since the review,
  apart from the two commits of 2026-11-28.
- **Run where cheap.** Most findings were confirmed by running the vault's
  code headless on a copy of the live vault.
- **Scored on one rubric** (§6): impact 1–10, reach, effort and risk.

**This document is the order of work.** The detailed plans stay where they
are:
- `ROADMAP.md` (items 1–13);
- `ARCHITECTURE.md` (B, M, D, A, X, T, P ids);
- `BASES.md` (phases, §12–13);
- `VAULT-FIT.md` (F ids);
- `ZED-IDEAS.md` (Z ids).

An id below always means the item of that name in those documents. Ids that
are new in this round:

| Prefix | Meaning |
|---|---|
| N1-rename, N1-tags, N2-autofile, N3-history | new bugs |
| U | usage findings |
| MA-R | refactors from the maintainability audit |
| PERF-N | new performance findings |

## 0. What the investigations found, in six facts

1. **The vault code is 69,360 lines in 230 files.**
   - **`query/`** (Dataview) is 8,429 of them. It holds 15% of all
     complexity and the three longest functions (1,235, 600 and 527 lines).
   - **Exact duplication outside `query/`** is small: 1,360 lines (2.2%).
   - **The real readability problems are:**
     - several definitions of the same concept that disagree;
     - registration boilerplate (2,371 lines in 51 files);
     - a few very long functions (`match_field`: 356 lines, complexity 150).
2. **Neovim has barely been used on the vault since September.**
   - **February to June** was heavy use: 382 recorded visits, mostly daily
     logs and dashboards.
   - **The last Neovim save** was 2026-09-04.
   - **From 9 October to this morning** the vault path pointed at an empty
     folder, then at a February snapshot, and nobody noticed.

   So "daily" below means "daily once you use it again".
3. **About 20,000 lines serve features with no sign of use:**
   - `query/`;
   - graph and connections;
   - the sidebar;
   - URL checking;
   - the debug commands;
   - much of the performance infrastructure;
   - review templates, statistics and block IDs.
4. **The concepts every feature shares are each defined several times, and
   the copies disagree:**
   - **Links:** 7 resolvers. 125 path-qualified links resolve to the wrong
     note, and the pick changes between runs.
   - **Task lines:** 3 grammars. 515 callout tasks are invisible.
   - **Frontmatter:** 2 live readers that disagree on 204 of 486 notes, and
     11 finders for its bounds. Adding a tag corrupts notes that use inline
     `tags: [a, b]` lists (N1-tags).
5. **Some writes are unsafe:**
   - **Rename:** a rename to `Sub/Name` rewrites every link and then fails
     to move the file, reporting success (N1-rename).
   - **`gf`:** following a real link in the vault opens a file in your home
     folder (R1-live).
   - **Kanban:** moving a recurring task leaves the new occurrence unsaved
     (F22).
   - **Every save runs prettier** on the note (PERF-N3). It takes 0.4–1.2 s,
     and it rewrites notes that Obsidian and ZenNotes also edit (174 lines of
     one note).
6. **At 491 notes the index, search, completion and boards are fast**
   (all under 100 ms).
   - **What you can feel:** saves (prettier, plus an autolink rescan of
     20–190 ms) and opening math-heavy notes (about 0.9 s, inside md-render).
   - **When it starts to matter:** loading the index passes 100 ms at about
     750 notes, and a three-term search passes 100 ms at about 2,500.

## 1. The cascade

Ranked by overall improvement: correctness and data safety, daily use, how
much easier the code becomes to read and change, and what each unlocks.
Effort did not affect the rank. "Start" says what must come first.

| Rank | Program | Impact | What changes for you | Effort | Start |
|---|---|---|---|---|---|
| 1 | **Shrink the vault to what you use** | 10 | about 20k fewer lines (29%); 148 commands become about 90; the Dataview freeze is gone | M (≈ 1–2 weeks, mostly deletions) | now; each removal needs your yes |
| 2 | **One model per shared concept:** syntax, tasks, links, frontmatter | 9 | backlinks, the graph and `gf` agree; callout tasks everywhere; tag edits stop corrupting notes; priorities as words | L (≈ 3–4 weeks) | now |
| 3 | **Bases in Neovim:** engine, base buffer, embeds under md-render | 8 | dashboards render in Neovim; 130 base embeds and 41 blocks stop showing error boxes | L–XL (≈ 3–4 weeks) | after 2's link and frontmatter parts |
| 4 | **Fast saves that change nothing you did not write** | 8 | a save on a big note drops from up to 1.2 s to about 30 ms; no reformatting of shared notes | S–M (≈ 2 days) | now |
| 5 | **A readable composition root:** declarative features, engine split, picker adapter, no require cycles | 8 | for development: `init.lua` from 1,518 lines to a table; a feature is one declaration | L (≈ 2 weeks) | after 1 |
| 6 | **Safe writes** | 7 | no note created or moved outside the vault; renames that cannot half-happen; stores and pasted images that cannot overwrite | M (≈ 4 days) | now |
| 7 | **Task views on Bases, and the end of Dataview** | 7 | Tasklines task views in both apps; every Dataview block migrated; the kanban, timeline and calendar on one engine | XL (≈ 5–6 weeks with "later") | spike now; views after 3 |
| 8 | **Templates as data:** the note-type registry | 6 | new notes get base embeds, not dead Dataview; one list of note types; `autofile` works for every type | L (≈ 1–2 weeks) | after 2's frontmatter part |
| 9 | **The search language, correct and readable** | 6 | mixed text and metadata queries give the right answer; whole-word search and query history; help that describes what works | M (≈ 1 week) | now |
| 10 | **Index internals** | 6 | the index cannot go stale during a build; the 500-note code path is tested before you cross it; `vault_index.lua` split along its own banners | M (≈ 1 week) | after 2's link part |
| 11 | **Task surfaces that tell the truth** | 5 | toggling works on the rendered view; overdue tasks visible; no carry-forward duplicates | S–M (≈ 2–3 days) | now |
| 12 | **Shared plumbing:** events, ripgrep, infrastructure | 5 | scans respect exclusions; one cancel handle per search; one buffer-change listener; fewer hand-rolled timers and caches | M (≈ 1–2 weeks) | after 1 |
| 13 | **Large-module splits and naming** | 5 | the five hardest files become readable | L, done when each file is next touched | ongoing |
| 14 | **Markdown folds, redesigned** | 4 | heading and callout folds that persist, with about 150 lines deleted | S–M (≈ 2 days) | now |
| 15 | **Lazy vault startup** | 3 now; about 6 past 1,000 notes | sessions that never touch the vault skip a 73 ms stall and 6 MB | S–M (≈ 1–2 days) | after 10's 500-note spec |
| 16 | **ZenNotes databases** | 3 | `X.base/` folders open as views, then cell edits | M–L | after 3 |
| 17 | **Hygiene and polish** | 2–3 | footnote config honoured, highlight groups survive colour scheme changes, and more | S each | any time |
| 18 | **Small features** | 1–4 | completion ranked by visits, visual `J`/`K`, timestamped daily headings, and more | S each | any time |
| — | **Dropped** (§3) | — | 10 items closed without building | — | — |

```mermaid
flowchart TB
  P1["1 Shrink<br/>(R-early, prune)"] --> P5["5 Composition root"]
  P1 --> P12["12 Plumbing"]
  P2a["2a Syntax layer"] --> P2b["2b Task model<br/>(BASES phase 0)"]
  P2a --> P2d["2d Frontmatter model"]
  P2c["2c Link model"] --> P10["10 Index internals"]
  P2c & P2d --> P3["3 Bases engine + embeds"]
  P2b & P3 --> P7["7 Task views, migration, R"]
  P2d --> P8["8 Templates as data"]
  P8 -.-> P7
  P3 --> P16["16 ZenNotes"]
  P10 --> P15["15 Lazy startup"]
  Spike["Tasklines spike"] --> P7
  P4["4 Fast saves"]
  P6["6 Safe writes"]
  P9["9 Search"]
  P11["11 Task surfaces"]
  P14["14 Folds"]
  P13["13 Splits, naming"]
```

Programs with no arrow into them can start today:
- 1, 2a, 2c, 4, 6, 9, 11 and 14;
- the Tasklines spike.

The longest chain is 2 → 3 → 7.

## 2. The programs

### 2.1 Shrink the vault to what you use (impact 10)

**Why it ranks first:** nothing else improves as much for as little. Every
later program, rename and refactor has fewer files to touch once this lands.

`query/` alone holds:
- 12% of the lines and 15% of the complexity;
- a third of the exact clones;
- the deepest nesting;
- the only freeze (F1).

Deleting it closes about 20 tracked items:
- `ARCHITECTURE.md`: B4, B14, B18, D36–D42, D48, A6's two `query/` rows,
  T8, X11 and L17;
- `VAULT-FIT.md`: F1 and F5–F11.

**Part 1: R-early, delete `query/` now** — **done 2026-11-28.** (Planned at 1–1.5 days.) This relaxes the
removal gate of `BASES.md` §13.5 step 8. The reasons:
- under md-render, your default renderer, Dataview output is invisible in
  Neovim today;
- only 28 of 113 blocks gave Dataview's answer, and 27 of those were empty;
- `:VaultQuery*` never appears in your history.

What it deletes:
- `lua/andrew/vault/query/`;
- the six `:VaultQuery*` commands, their keys and their palette entries
  (`init.lua:746-777`);
- `config.query`;
- 16 specs, and the query cases in two more;
- `docs/rust-dataview-engine-plan.md`.

What changes for you:
- **You lose** Dataview tables in Neovim under render-markdown, which mostly
  failed anyway.
- **Obsidian keeps rendering Dataview** until program 7 migrates the blocks.
- **The Neovim templates keep writing Dataview blocks** until program 8.
  They are only text to Neovim, and Obsidian renders them.

**Part 2: prune features with no sign of use** (each S; about 1 week in
all). Each removal is its own commit, so it can be reverted alone.

| Candidate | Lines | Evidence | Recommendation |
|---|---|---|---|
| debug and profiling commands (`init.lua:1100-1516`, `memory_profiler.lua`) | 910 | 32 of 148 commands; only agent sessions ran them | one `:VaultDebug` command, or delete |
| graph, graph filter, connections, `bfs` | 3,498 | no graph preset was ever saved; no trace of use | delete, or keep only `:VaultConnections` |
| sidebar and its 3 panels | 1,267 | no trace | delete |
| URL checking and `rate_limiter` | 860 | its cache holds one test URL | delete |
| statistics | 469 | no trace | delete |
| monthly, quarterly and yearly review templates | 346 | 0 notes ever | delete |
| block IDs, `block_patterns` | 311 | 1 block ID in the vault, 0 block links | keep the parser, delete the commands |
| fragments | 295 | no trace | delete; useful snippets move to LuaSnip |
| saved searches | 280 | only the seeded defaults ever existed | delete; keep search history |
| inline recurrence (`[repeat:: ]`) | 178 | 0 fields in the vault | keep until Tasklines decides recurrence (program 7) |
| pins | 101 | one pin, ever | delete |
| extract | 57 | no trace | delete |
| the vault switcher's "Copy" entry | small | editing the February snapshot loses work (U2) | delete the entry; warn when the vault path is missing or empty |
| performance infrastructure (`slot_map`, `structural_sharing`, `render_arena`, `table_pool`, `string_intern`, `guard`, `bloom_filter`, `char_bag`, `frame_cache`, `memoize`, `batch_drain`, `event_coalescer`, `watch_channel`, `rate_limiter`, …) | up to 3,571 | sized for a far larger vault. `char_bag` does not run below 500 notes; the LRU hit is 5 µs | delete `batch_drain`, `guard`, `sort_utils`, `rate_limiter` now (about 540 lines). Judge each of the rest by what program 15 needs past 1,000 notes |

**Keep, despite little trace:**
- `export` and citation completion (your manuscript workflow);
- `autofile` and people (the Library structure);
- unlinked mentions and autolink (low confidence either way).

**Done when:**
- every removed feature's commands, keys, palette entries, config and specs
  are gone;
- `rg` finds no reference to the removed modules;
- `KEYMAPS.md`, the vault README and `AGENTS.md` are updated;
- the remaining specs pass.

### 2.2 One model per shared concept (impact 9)

**Why it ranks here:**
- **Most daily-use bugs come from copies that disagree,** not from bad
  logic in any one copy.
- **It is the foundation:**
  - Bases phase 1 needs one link resolver and one frontmatter reader;
  - phase 3 needs one task grammar;
  - the composition root moves settled code.
- **Each part has its own spec**, and each part bumps the index's
  `SCHEMA_VERSION` once.

**Program total:** about −800 to −1,200 lines, and four disagreements become
four modules. Every Bases prerequisite of `VAULT-FIT.md` §8 is inside it.

It has four parts, in this order.

**2a. The markdown syntax layer** (≈ 4 days). Ids: SYN (D1–D9), X6, X7, B1,
B2, T1.
- **Today:** one fence scanner exists in 7 copies, one frontmatter-bounds
  finder in 11, and one tag rule in 2.
- **The copies disagree** (seen by running them):
  - after a `~~~` fence, the index drops real tasks;
  - no copy recognises `> ```` fences, of which the vault has 84;
  - the index finds tags that the highlighter does not.
- **Order:**
  1. Spec T1 pins the tokens.
  2. Delete the legacy tokenizer (X6, 185 lines) and the unused `task`
     token (X7).
  3. One `fence.scan`, with CommonMark rules, that understands `> `.
  4. One `frontmatter.bounds`.
  5. One tag rule (B1).
  6. Headings.

**2b. The task model** (≈ 5 days). This is `BASES.md` phase 0. Ids: M3,
F4/B9 (callout tasks, decided), F25, B2, B12, L3, B13, F22, ROADMAP 11's
`task_ops` (R11a), ZT2-extmark, R3, R3-a, R3-b, B10 (decided), R8-bug.
- **Today:**
  - three task grammars;
  - two state writers, one of which writes before it recurs;
  - nine hard-coded "done" checks;
  - priorities that silently vanish once they become words (R3-b).
- **Order:**
  1. `task_states` gains a category, plus `is_done` / `is_resolved` (B12).
  2. One task-line grammar, accepting the callout `>`, tabs, and `-`/`*`.
     The index, the toggle, recurrence and carry-forward use it (F4, F25).
  3. `task_ops.set_state`. It recurs, then writes (F22); it refuses a line
     that changed since it was read (Tasklines' rule); it keeps the `> `
     prefix. The contract picker PRD 27 waits for (decided 2026-11-28,
     `PICKER-UI-IDEAS.md` "Decided" 53): it takes the note's path, the
     line, the mark and text the caller read, the new mark, and optionally
     the window of the note being edited (the kanban passes none); it
     compares the line it finds with those, and when they differ it writes
     nothing and returns `stale`; it writes through the pickers' one writer
     (picker PRD 32), the next occurrence of a Repeat rule in the same
     change; otherwise it returns that writer's result. Picker PRD 39
     builds the kanban's move with this contract. Following a line that
     MOVED instead of refusing it (ZT2-extmark) is a later refinement.
     Done when the toggle and the kanban use it.
  4. One field scanner that understands `[[…]]` (R3, R3-a).
  5. The reader and writers accept priority words (R3-b); then the scripted
     vault rewrite runs on a branch (B10).
  6. One display helper that strips fields (B13). How a task is DRAWN (text
     first, state glyph, priority glyph, relative dates) was decided on
     2026-11-28 in `PICKER-UI-IDEAS.md`, "Decided" 11, and is built there.
  7. The month-end clamp in recurrence (R8-bug).
- **Done when:**
  - the index holds the callout tasks (about 687 → 1,200);
  - the kanban, timeline, overdue list, calendar and progress counts show
    them;
  - toggling and carry-forward keep the prefix;
  - `rg '\[priority:: [0-9]'` finds nothing in the vault.

**2c. The link model** (≈ 4 days). Ids: M2, F2, B5, B3, B6, L2, Z13,
ZT2-repairhint, and M1's inlink half.
- **Today:**
  - 7 resolver families;
  - 8 hand-rolled splits of a link target;
  - 3 spellings of "broken link";
  - 125 path-qualified links resolve wrong, and 120 links to ambiguous names
    resolve differently in `gf` and in backlinks.
- **Order:**
  1. One `idx:resolve_link(target, from)`: path suffix first, then name,
     then alias, with proximity breaking ties.
  2. Move the index graph, search filters, linkcheck, linkdiag,
     `link_repair`, stats and cache warming onto it.
  3. Inlinks carry `rel_path`, which deletes the 8 `".md"` appends.
  4. `parse_target` everywhere.
  5. `gf` asks when a name is ambiguous (Z13), and the diagnostic carries
     the repair suggestion (ZT2-repairhint).
  6. Merge `Broken links` with `Link repair`. The vault pair becomes one
     picker, `Broken vault links`, in the picker work (picker PRD 48,
     `PICKER-UI-IDEAS.md` "Decided" 24). Enter goes to the link, and `^r`
     repairs in Link repair and in Broken vault links ("Decided" 9 and
     24). Only the buffer pair is kept apart by two detectors
     (`linkcheck`'s resolver, `linkdiag`'s diagnostics).
- **Decided 2026-11-28 (D4):** which "Dashboard" an ambiguous link means
  changes: path first, then proximity, and `gf` asks.

**2d. The frontmatter model** (≈ 5 days). Ids: M4, N1-tags, F12, F13,
F14, F21, and the `BASES.md` `yaml.lua` reader.
- **Today:**
  - 2 live readers that disagree on 204 notes; the index drops 474 keys;
  - 2 list editors, one of which corrupts notes;
  - `format_value` written twice.
- **Order:**
  1. One reader, built as `BASES.md` `yaml.lua` (§12.5), that keeps empty
     keys and parses flow lists. The index adds interning on top.
     **Measure its cost over 491 notes first.**
  2. A leaf-tag list beside the expanded set (F12).
  3. One list editor on `string[]` that writes through loaded buffers. It
     replaces `tags.lua`'s file-text code, which fixes N1-tags.
  4. One `format_value`.

### 2.3 Bases in Neovim: engine, base buffer, embeds (impact 8)

**Why it ranks here:**
- Dashboards are where you start: 12% of recorded visits, and two of
  today's three opens.
- Every dashboard is now Bases embeds: 130 embeds and 41 ```` ```base ````
  blocks. Neovim shows them as error boxes or nothing.
- Bases is the one query method you chose.

**Contents:**
- `BASES.md` phase 1 (§12): the engine, the YAML reader, the codec,
  `source_notes`, the base buffer, and Obsidian reference fixtures;
- phase 2: embeds and blocks with `this`, plus the md-render splice;
- the index's public `generation()` and a `.base` change signal;
- the sidebar base whose `this` is the current note (QUERY-LANDSCAPE §11.4b,
  not yet in the phase table);
- F19's stop-gap until the embeds work.

**Performance is not a concern:** a full evaluation scan over the vault
takes 2 ms (21 ms at 4,910 notes).

**The risky part is the md-render splice.**
- `utils/md_render_math.lua` (3,123 lines) already wraps six md-render
  internals, pinned at v3.11.2 while v3.15 is installed.
- Build **one shared hook layer** that both math and bases use, not a second
  set of wrappers.
- At the same time, ask upstream for a supported render hook.

**Effort:** phase 1 takes 8–10 days and phase 2 takes 6–9.

**Done when:**
- the 7 real `.base` files open without a diagnostic;
- the parity spec matches Obsidian's results;
- a project dashboard shows its nine views under md-render and under
  render-markdown.

### 2.4 Fast saves that change nothing you did not write (impact 8)

**Why it ranks here:** every save and every autosave pays for it (on
FocusLost, BufLeave and WinLeave). It is the largest cost a user can feel,
and the fix is small.

| Save of a note of | With prettier | Without prettier |
|---|---|---|
| 22 lines | 410 ms | 18 ms |
| 959 lines | 985 ms | 131 ms |
| 610 lines (math-heavy) | 1,166 ms | 220 ms |

**Contents:**
1. **PERF-N3, prettier on vault notes.**
   - `plugins/formatting/conform.lua:86-97` formats every markdown buffer on
     save.
   - In the vault it rewrites notes that Obsidian and ZenNotes edit, which
     changed 174 lines of one note.
   - The fix: skip formatting for buffers inside the vault, in one line
     (`format_on_save` returns nil when `is_vault_buf`).
   - Needs your yes.
2. **PERF-N1, the autolink rescan.**
   - Every cache invalidation runs a full rescan, which forces a whole-buffer
     treesitter parse with all injections (20–190 ms), to draw hints that
     md-render hides anyway.
   - The fix: subscribe only to name and alias changes; scan the visible
     range (`autolink.lua:109` already supports it); skip while md-render's
     view is on screen.
3. **P8 with M7.** The duplicate invalidation listeners (6 files) move to
   `subscribe`.
4. **ZT2-embedskip.** Embed sync skips edits that cannot affect an embed.

**Done when:** saving the 610-line note takes under 50 ms with the real
config, and saving leaves the note's bytes unchanged apart from your edit
and the `modified:` stamp.

### 2.5 A readable composition root (impact 8)

**Why it ranks here:**
- `init.lua` is 1,518 lines. Two thirds of it registers commands, keys and
  palette entries by hand.
- The same registration block appears 57 times in 51 files, 2,371 lines in
  all.
- `engine.lua` mixes ten concerns, and 69 files require it.
- Nine back-edges, mostly from `engine`, tie 36 modules into one require
  cycle.
- To understand any feature you read three places, and the descriptions
  drift apart (B17).

**Contents:**
- A3, with D21, D28, D32, D55, B17 and X9;
- A2: split `engine` into vault identity, cache registry, prompts and dates;
- A5, with D26, D27 and D31: one picker adapter (26 files require fzf-lua
  directly). **Moved out of this program on 2026-11-28:** it is built first
  by the picker UI work (`PICKER-UI-IDEAS.md`, "Decided" 4, 10 and 19),
  which no longer waits for program 1. D44 is not taken by that work
  ("Decided" 22) and stays with program 9;
- A7: break the cycles, including the two found in this round;
- D11 and D19;
- the debug panel from program 1;
- MA-R5: `lua_dirname` leaves the vault (three non-vault plugin specs
  import it).

**Order:**
1. The engine split, with shims.
2. The picker adapter, unless the picker UI work has already built it.
3. `feature.declare` and its spec.
4. Migrate `init.lua` one section at a time, then each feature's `setup()`.
5. Delete the palette proxy and `lazy_mod`.
6. Add a spec that fails on any vault require cycle.

**Why after program 1:** about a third of the features to migrate may be
gone by then.

**Done when:**
- `init.lua` is a list of feature declarations;
- `command_palette._infer_category` (complexity 73) is deleted;
- the cycle spec passes.

### 2.6 Safe writes (impact 7)

**Why it ranks here:** these bugs change your files without telling you,
and each fix is small.

**Contents:**
- **R1:** path validation in `write_note`. It covers about 20 template
  writers, `gf`, `autofile`, `extract`, `calendar` and `quicktask`.
- **R1-live:** two real links that escape the vault.
- **N1-rename:** move the file, check that it moved, then rewrite links.
- **F19:** `gf` on `[[X.base]]` no longer creates `X.base.md`.
- **R4 with D14 and D15:** JSON stores write atomically (a temporary file,
  then rename), warn on corrupt JSON, and reject a JSON array.
- **Z4:** pasted images get unique names; today two pastes in one second
  overwrite each other.
- **U2:** warn at start when the vault path is missing or empty.

N1-tags and the task writer's stale-line guard are done in 2d and 2b.

**Done when:** one spec file covers each escape and failure case, on
temporary vaults.

### 2.7 Task views on Bases, and the end of Dataview (impact 7)

**Contents:**
- the Tasklines spike (`BASES.md` §13.5 step 1). Start it now: it gates the
  rest;
- `BASES.md` phase 3:
  - `source_tasks` and `codec_tasklines`;
  - the list, board and calendar layouts, writing back through 2b's
    `task_ops`;
  - cards, kanban, summaries and `groupOrder`;
- the `mean`, `median` and `stddev` summaries (QUERY-LANDSCAPE §11.4a);
- the content migration M (`BASES.md` §13.4–13.5), in the vault's git
  repository;
- "later": the kanban, timeline and calendar become task views over a
  built-in base, so every task surface runs on one engine.

**What it absorbs:**
- ROADMAP 12: the agenda is a task list grouped by due date, and the week is
  a mode of the calendar layout;
- what is left of ROADMAP 11;
- ZT2-previewtick.

**Effort:** 11–15 days for phase 3, 5–7 for the migration, 8–10 for
"later".

**Done when:** the census of `BASES.md` §13.5 step 8 finds no Dataview
anywhere, and you uninstall Dataview in Obsidian.

### 2.8 Templates as data: the note-type registry (impact 6)

**Why it ranks here:**
- **The templates are code.** 25 modules and 3,299 lines: 24 hand-written
  `run()` functions and 72 prompt sites. `project_dashboard.run` alone is
  356 lines.
- **The type lists disagree.** Templates write 20 type names,
  `config.note_types` knows 9, and the vault uses 33.
- **They write Dataview** (B19), and program 7 has to rewrite them for the
  migration anyway.
- **`autofile` does nothing for domain notes** (N2-autofile).

**Contents:**
- M5, D46 and D47;
- B11, N2-autofile, F28, L4 and L13;
- B19: templates write base embeds instead of Dataview;
- D18: three disagreeing safe-filename helpers;
- ZT2-sourcevars;
- ROADMAP 10, as M5's schema field, with diagnostics off by default;
- the registry, seeded from `.obsidian/types.json` and the vault's real
  types.

**Effort:** about −800 to −1,200 lines.

**Done when:**
- each note type is one registry entry: folder, frontmatter fields, sections
  and embeds;
- `config.note_types`, `autofile`'s map and the enums are derived from the
  registry;
- new notes contain no Dataview.

### 2.9 The search language, correct and readable (impact 6)

**The search language stays.** It is the vault's condition language, and the
Bases `Search` leaf will use it.

**Contents:**
- **Two silent wrong answers** in queries that mix text and metadata. Both
  get one fix: text conditions become file sets, then the whole query is
  evaluated per note.
  - **F15:** under parentheses the query gives too much
    (`(tag:project Groove) OR (type:person Heuze)` returns 153 notes; the
    answer is 3).
  - **PERF-N2:** under a bare OR it gives nothing (`tag:person OR entropy`
    returns 0).
- **F16, F17 and F18.**
- **D43:** one continuation core instead of sync/async twins; F15's fix
  lands there.
- **D44, D45, M6 and N3-history** (replaying a search from history drops
  its scope).
- **MA-R1:** `match_field` becomes a table of field handlers. It has the
  highest complexity outside `query/`, and 117 specs already pin it.
- **Z8 and Z7:** whole-word search, and fzf query history.
- **Z3:** kill a superseded ripgrep.
- **The slow-search log:** log searches over 150 ms, which is the SQLite
  trigger.
- **Help and docs:**
  - F29;
  - ROADMAP 7's real gaps;
  - a warning on Obsidian search syntax;
  - help text for word priorities.

**Done when:** the help, `KEYMAPS.md` and the code agree, and a spec pins
both mixed-query shapes.

**Then decide:** whether to build the search composer, a popup of filter
switches that writes the query (`PICKER-UI-IDEAS.md`, step 11). It was left
out of the picker UI work on 2026-11-28 until this program is done.

### 2.10 Index internals (impact 6)

**Contents:**
- **R2 and R2-a:** a save during a build is no longer lost, and a rebuild
  requested during a build runs.
- **PERF-N6:** above 500 notes, `load()` switches to a coroutine path that
  no spec covers. The vault is at 491, so a spec at 501 or more notes comes
  first.
- **A1:** split `vault_index.lua` (2,154 lines) along its own banners into
  `_schema`, `_subscribers`, `_persist`, `_scan` and `_names`.
- **D20 and IDX-gen.**
- **PERF-N5:** cold-build batches overshoot (stalls of 140–206 ms).
- **The filesystem edge, in one schema bump:** Z2 (nanosecond mtime) and
  ZT2-inode (detect renames made outside Neovim).
- **A read-only facade for Bases' `source_notes`.**

**Order:** the 500-note spec, then R2, then 2c's resolver in place, then the
pure move.

**Why it ranks here:** `vault_index.lua` is the largest file and the most
changed one since the import. Every index prerequisite edits it, so the
split is easier after 2c than before.

### 2.11 Task surfaces that tell the truth (impact 5)

In order of value:
1. **F26:** on md-render's rendered view the task toggle finds no checkbox.
   md-render is your default backend, so the toggle should either act on the
   source buffer or say why it cannot. Confirmed by a run on 2026-11-28,
   and not only for the toggle: every vault command that reads the current
   buffer reads the view (`.scratch/picker-investigation/CROSS-REFERENCE.md`,
   row 17). Picker PRDs 31 (reading) and 34 (writing) cover it.
2. **F24:** the timeline shows 0 of 118 overdue tasks.
3. **F27:** carry-forward marks the source `[>]` instead of copying. It
   needs your yes, because it writes into old logs.
4. **F23:** the calendar drops 52 of 127 dated tasks. Picker PRD 45 fixes
   the day list's key and depends on nothing, so this item leaves the
   program when that PRD is built.
5. **`[cancelled:: date]` on `-`,** as Tasklines writes it.

**Why it ranks here:** each fix is S, and these are what you see when you
use the task tools. They live in modules that program 7 eventually replaces,
so keep the fixes small.

### 2.12 Shared plumbing (impact 5)

**RG: one ripgrep runner and directory walker.**
- It closes B10: 90 template links leak into linkcheck.
- Each search gets a cancel handle.
- It covers D10, D13 and D30.

**EVT: events.**
- D49–D54 and X10.
- One buffer-change listener instead of three (ZT2-onelistener).
- The edit-path consolidation: ZT2-compose and P5. Its gain is readability;
  the measured speed gain is near zero.

**INFRA: infrastructure.**
- The §7 rows.
- Merge `memoize` and `gen_cache`.
- One hit/miss counter.
- Z1 (an O(1) LRU) and Z10 (a per-entry size cap), only if the LRU survives
  program 1.
- X5, B9, and X-cfg (validate `config.lua` at start).

**Why after program 1:** half of the infrastructure callers may be gone.

### 2.13 Large-module splits and naming (impact 5)

**The rule:** do it when the module is next touched, with a spec first
where none exists.

**The five hardest files:**
- **`link_scan.lua`:** split code exclusion out of it (L11).
  `build_code_exclusion` is 370 lines with complexity 77.
- **`embed.lua`:** 1,355 lines, 12 names for one state (L14), and a
  200-line `debug_info`.
- **`completion_base.create_source`:** a 432-line closure (MA-R2).
- **The callback pyramids** in `tags`, `rename` and `link_repair`, nested 9–10
  deep. They become coroutine flows over `engine.select` / `input` (MA-R3).
- **A6:** `connections` (if kept), `footnotes` and `search_query`.

**A4**, narrowed to the five modules that really mix domain logic and UI:
`task_hierarchy`, `tags`, `inline_fields`, `autofile` and
`vault_index_collisions`.

**Renames:**
- Worth doing: L2, L3 (inside 2b), L5, L6, L7, L9, L10, L12, L14, L15 and
  L16.
- The wide mechanical renames (`idx`, `cfg`, `buf`) only in lines already
  being changed.

**Tests:** 95 modules (18,366 lines) are required by no spec. Before a
program changes one of them, it gets a spec:
- `calendar`;
- `navigate`;
- `link_repair`;
- `tags`;
- `preview`;
- `search_filter/ripgrep`.

T2–T7, T9 and T10 come with them.

### 2.14 Markdown folds, redesigned (impact 4)

**A smaller design replaces ROADMAP item 5's plan.** The treesitter fold
query already folds callouts.
- Keep `foldmethod=expr` everywhere.
- When folds are applied, close each `-` callout and replay the saved
  toggles.
- The toggle becomes native `za` plus the recorder.
- Fold text that describes the fold (Z11), and frontmatter folding
  (ZT2-fmfold).

**What it deletes:** the manual-fold builder, the `zE` call, both toggle
copies and the Insert-mode guard (about 150 lines). It also moves the vault
logic out of `plugins/render-markdown.lua` (A8).

**Under md-render** the vault's fold pass never runs; md-render folds
callouts in its own view.

**Needs your answer:** do you use render-markdown at all? If not, this
shrinks to deleting the dead pass.

### 2.15 Lazy vault startup (impact 3 now; about 6 past 1,000 notes)

**Contents:** ZT2-lazyload, P1, PERF-N6 and Z14.
- Start the index and the watcher on first vault use, not on every Neovim
  start.
- Today every start pays a 73 ms stall about 100 ms in, plus 6.3 MB of
  heap and 152 directory watches, even in sessions that never open a note.

**Why it ranks here:**
- **It grows with the vault.** Loading passes 100 ms at about 750 notes and
  300 ms at about 2,800.
- **It is the only index-scale cost close to being felt.** Parsing on worker
  threads (ZT3-workers) matters at about 2,000 notes; the SQLite index at
  about 4,000.

### 2.16 ZenNotes databases (impact 3)

**Contents:** `BASES.md` phases 4 and 5, F3, F20, and the `autofile` guard.

**Why it ranks here:** the vault holds one empty database.

**Done when:** a `X.base/` folder opens in the base buffer. Cell edits
(phase 5) need 2d's writer and program 6's atomic writer.

### 2.17 Hygiene and polish (impact 2–3 each)

**Correctness:**
- B8 and X2: honour `config.footnotes.render`;
- D34: highlight groups in `colors.lua`, so they survive a colour scheme
  change;
- D35: tag-tree colours from `colors.lua`;
- B7 (LSP completion kinds), B6 (autolink spelling), B15, B16;
- MA-R8: the one lua_ls hint;
- MA-R9: route the nine raw `vim.notify` calls through `notify`;
- Z5: after a paste, the cursor lands in the alt text.

**Readability:**
- MA-R10: annotations for `notify`, `cache_weighers` and `frame_cache`;
- MA-R7: one diagnostic constructor in `linkdiag`;
- UI helpers: D22–D25, D29 and D33;
- the dead sweep: X1, X4, X8 and D16. X3 is your call: the file asks to keep
  its inert callout variants.

### 2.18 Small features (impact 1–4 each)

| Id | Feature | Impact |
|---|---|---|
| Z6 | wikilink completion ranked by your visits and the current folder | 4 |
| Z16 | `daily_now`: a timestamped heading in today's log | 3 |
| ROADMAP 6b | visual `J`/`K` to move lines, count-aware | 2 |
| VF-picker | note finder lines of `basename · aliases · #tags · path`. Decided 2026-11-28 (`PICKER-UI-IDEAS.md`, "Decided" 6 to 8): Note name, folder, Note type with status, backlink count, age; an Alias on a row of its own; no tags | 3 |
| ZT2-urlpaste | paste a URL as a titled link | 3 |
| ZT2-bookmarks | line bookmarks | 3 |
| Z15 | reopen the last closed note | 2 |
| ZT2-pathline | `path:line` in pickers | 2 |
| Z9 | outline opens at the current heading | 2 |
| R8-alt | completing a recurring-task note advances its `next_due`. Only if those four notes are still used | 2 |
| QL11.9b | `match-case:` / `ignore-case:` in search | 2 |

The rest of `ZED-IDEAS.md` Tier 2/3 stays unplanned. ZT3-excerpt and
ZT3-outline are L features. Grug-far already covers most of ZT3-replace.

## 3. Dropped: closed without building

| Item | Why |
|---|---|
| ROADMAP 6a, `]q`/`[q` | Neovim 0.11 maps them itself |
| ROADMAP 7's help float rewrite | one search in your history; the real gaps are in program 9 |
| ROADMAP 8, recurrence patterns | 0 `[repeat:: ]` fields; your recurrence lives in notes and a base. The month-end bug is fixed in 2b |
| ROADMAP 9, per-tag colours | the default categories match none of your 229 tags; D35 and B1 cover what matters |
| ROADMAP 10 standalone | becomes M5's schema field (program 8) |
| ROADMAP 11b, bulk operations | no recorded use of the task views; phase 3 replaces the kanban |
| ROADMAP 12 standalone | phase 3's calendar and a grouped task list cover it |
| SQLite index | stays deferred: search takes 15–40 ms here and passes 150 ms only at about 4,000 notes. Program 9's slow-search log is the trigger |
| Z9's performance half, ZR1–ZR9 | Neovim memoizes query parsing; the rejections still hold. ZR5's stated reason is wrong (`vim.json` does exist in worker threads), but tables cannot cross the thread boundary, so the rejection stands |
| everything inside `query/` | deleted by program 1 |

**Design documents of dropped items** are to be deleted along with their
`ROADMAP.md` sections, as `ROADMAP.md` already requires: `38-…`, `39-…`,
`40-…` and `52-…`.
- Doc `36-…` stays, with its status corrected to "deferred".
- Docs 35, 37-calendar and 55 stay until programs 7 and 8 absorb them.

## 4. Decisions needed from you

| # | Question | Recommendation | Blocks |
|---|---|---|---|
| D1 | Delete `query/` now (R-early), before the content migration? | **Decided yes; done 2026-11-28** | program 1 |
| D2 | Which unused features go (the table in §2.1)? | All marked "delete" | program 1 |
| D3 | Stop prettier formatting vault notes on save? | **Decided yes, 2026-11-28** (`PICKER-UI-IDEAS.md`, "Decided" 37) | program 4 |
| D4 | How should an ambiguous link (a name several notes share) be resolved? | **Decided 2026-11-28: path first, then proximity, and `gf` asks** | 2c |
| D5 | Carry-forward marks the old task `[>]`, writing into old logs? | Yes | program 11 |
| D6 | A rename to `Sub/Name`: move the note into the subfolder, or refuse? | Move it, creating the folder | program 6 |
| D7 | Do you use render-markdown, or only md-render? | Decides program 14's size | program 14 |
| D8 | Should study checklists (91% of the callout tasks) appear in task views? | Yes in the index; task views filter them out by folder | 2b, 7 |
| D9 | Should agent Neovim sessions run with `-i NONE`, so they stop writing your shada, oldfiles and sessions? | Yes | — |
| D10 | Opening math-heavy notes takes about 0.9 s inside md-render (`process_paired_markers`). It is not vault code. Report it upstream? | Yes, with the profile | — |

## 5. Rules for every program

- **Specs first:** a module about to change that has no spec gets one
  before the change.
- **Schema bumps:** one `SCHEMA_VERSION` bump per program part, not one per
  fix.
- **Vault content changes** (B10, the migration) run on a branch of the
  vault's git repository, one commit per family.
- **After each program:**
  - update `KEYMAPS.md`, the vault README, `AGENTS.md` and the item's own
    document;
  - delete what was merged;
  - correct any number in this document that the work changed.

## 6. The rubric

**Impact**, scored 1–10:

| Score | Meaning |
|---|---|
| 9–10 | Removes a class of bugs or thousands of lines; changes every vault interaction; or unlocks many items |
| 7–8 | Fixes data loss or silent wrong answers in a daily feature; or makes a major subsystem far simpler |
| 4–6 | Visibly improves a regular feature; or cleans up one module |
| 1–3 | Polish, a rare feature, or cosmetic |

**The other columns:**
- **Reach:** daily, weekly, rare, or developer-only.
- **Effort:** S (under half a day), M (1–3 days), L (1–2 weeks), XL (more).
- **Risk:** low, medium or high.

A program's impact is that of what it fixes and removes together, not the
sum of its items.
