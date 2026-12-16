# Picker UI ideas for the vault

Written 2026-11-28 by eight read-only agents. Seven each took one family of
pickers or selection UIs (fzf itself, snacks.picker, telescope, other pickers,
non-fuzzy selection UIs, note-taking plugins, tools outside Neovim) and
reported what it draws that the vault's pickers do not; the eighth audited the
vault's own pickers. 132 ideas, each with a mockup on vault data.

Nothing here is on the roadmap. Implementation cost was deliberately NOT a
filter for the ideas: some are one fzf flag, some are a new UI. The
"Proposed implementation plan" after the summary is one selection from them,
eleven steps with a picture each; it is a proposal, not planned work. Items
that turn into work move to `ROADMAP.md`. Section 1 says where an idea
repeats something already on the roadmap.

## How to read this

- **IDs** are `<section>-<n>` (`fzf-3`, `beyond-7`). Inside a section the
  ideas are ordered most interesting first, by that section's author.
- **Routes** say how an idea would reach the vault:
  (a) fzf-lua with fzf 0.67 options, as the vault uses them now;
  (b) fzf-lua with extra work (a custom previewer, extra windows, Lua
  callbacks); (c) another backend, e.g. snacks.picker; (d) a UI of its own
  (floats, nui).
- **Each idea** has: its source (plugin or app, URL, file and line of the
  mechanism), a mockup applied to a vault picker, how the source does it, the
  vault fit and route, and risks.
- **`[INFERENCE]`** marks a claim that was reasoned and not read in source or
  run. The audit's findings come from reading the code; no picker was opened.
- **Mockups** of the ideas use `*` (or another ASCII stand-in) where a Nerd
  Font glyph would be. They show layout and content, not colour. The plan's
  mockups are PNG images in `picker-ui-mockups/`, with colour and the real
  glyphs.
- **Source paths** of plugins that are not installed are relative to shallow
  clones under `/tmp/picker-ui-research/<section>/`, which will not outlive
  a reboot; the repository URL is given with each idea. Installed plugins are
  cited under `~/.local/share/nvim/lazy/`.
- Screenshots were looked at where a README had them. Animated GIFs decoded
  to their first frame only, so some descriptions rest on source alone.

## Contents

1. Summary: what the sections agree on
   - Proposed implementation plan: eleven steps, a mockup of each
2. Index of all ideas
3. Audit of the vault's current pickers and selection UIs
4. fzf 0.67 and fzf-lua: what the current backend can already draw (19 ideas, `fzf-N`)
5. snacks.picker (19 ideas, `snacks-N`)
6. telescope.nvim, its extensions, and distribution stylings (18 ideas, `telescope-N`)
7. Other pickers (mini.pick, fff.nvim, nvim-deck, namu, television, ...) (19 ideas, `others-N`)
8. Selection UIs that are not fuzzy lists (18 ideas, `selection-N`)
9. Note-taking, PKM and task plugins (19 ideas, `notes-N`)
10. Outside Neovim (Emacs, Obsidian, editors, launchers, TUIs) (20 ideas, `beyond-N`)

## 1. Summary: what the sections agree on

### One picker with the convergent ideas applied

A composite, assembled from ideas that several sections reached without
seeing each other's work. It is not taken from any one section.

```
╭───────────────────── Backlinks ──────────────────────╮╭ Roadmap · active · 7 <- · 3 open · 3w ─╮
│ >  road                                  3/23 · 14ms ││ ## Q1                                  │
│──────────────────────────────────────────────────────││ - [[Alpha launch]] ships Feb 3         │
│▌Areas/Work/Roadmap    active  #roadmap      7 <-  3w ││ - Beta pilot                           │
│▌    31  Q1: [[Alpha launch]], Beta pilot             ││                                        │
│ Projects/Beta pilot   draft   #project/beta 2 <-  5d ││ ## Q2                                  │
│      5  after [[Alpha launch]] ships, start ...      ││ - Pricing model review                 │
│ Daily/2026-11-27              #daily        1 <-  1d ││ - [ ] hire a second analyst            │
│      4  - [ ] review [[Alpha launch]] budget         ││                                        │
│                                                      ││ ## Risks                               │
│──────────────────────────────────────────────────────││ - vendor SLA still unsigned            │
│ [Backlinks 23]  Forward 9  Unlinked 5  Related 0     ││                                        │
│ CR open  ^l link  ^y yank  ^o actions  tab next      ││                                        │
╰──────────────────────────────────────────────────────╯╰────────────────────────────────────────╯
```

| Part | Ideas |
|---|---|
| Fact line as the preview title (status, backlinks, open tasks, age) | `telescope-5`, `fzf-4` |
| Two-line rows: the note, then the linking line dimmed | `fzf-2`, `others-14` |
| Right-hand columns (status, tags, backlink count, age) | `telescope-3`, `beyond-7` |
| Tab strip across sibling sources, the query kept | `telescope-1`, `others-6` |
| Key hints generated from the action table | `fzf-12`, `beyond-2` |
| `^o actions`: a menu of what applies to this row | `beyond-1`, `others-4` |

The sections place every part within reach of fzf 0.67, some with extra Lua
work. The exception is columns that re-align when the window is resized.

### Ideas several sections reached independently

| Idea | What changes on screen | Read | Route |
|---|---|---|---|
| Keep ancestors while filtering | Outline, Tag tree and the command palette keep their structure; non-matches are dimmed in place | `fzf-1`, `others-1`, `beyond-9`, `snacks-3` | (a) `--raw` + `nomatch:dim:strip` |
| Key hints generated from the action table | A footer listing the keys, changing with the focused row and with marked rows | `fzf-12`, `beyond-2`, `others-7`, `telescope-14` | (a) `--footer` + `focus:transform-footer` |
| Action menu for the focused row | One key opens the actions that apply to this row's type (pin, rename, insert link, edit frontmatter) | `beyond-1`, `others-4`, `snacks-6` | (b) |
| Right-hand columns per row type | Status, tags, backlink count, age; a column that is empty in every row disappears | `telescope-3`, `beyond-7`, `notes-8`, `notes-15`, `snacks-1` | (a); a true right edge needs (c) |
| Sibling pickers as tabs, query kept | Backlinks / Forward links / Unlinked mentions in one window; also Tags / Tag tree, Broken links / Dead URLs | `telescope-1`, `others-5`, `others-6`, `beyond-10`, `beyond-11` | (a) via `reload` |
| Two-line rows | A title line plus a dimmed context line, with gaps between rows | `fzf-2`, `others-14`, `beyond-14`, `notes-9` | (a) |
| Live state in the frame | Facet counts of the current matches, filter chips in the title, the mode shown in the prompt | `fzf-3`, `fzf-7`, `fzf-10`, `telescope-8`, `snacks-5`, `beyond-17` | (a) / (b) |
| The query is an object too | "Create note `<query>`" on no match, insert or yank a link from the same picker, recents on empty input | `notes-1`, `notes-5`, `beyond-15`, `beyond-16`, `fzf-14` | (a) |
| Small menus at the cursor | 2 to 9 choices sized to content, picked with one labelled key instead of an 80% float | `selection-6`, `telescope-6`, `notes-18`, `fzf-15`, `others-3` | (a) jump labels, or (c) |
| Preview as a note card | Type, status, tags, dates, link counts and task progress above the rendered body | `snacks-2`, `beyond-8`, `notes-10`, `telescope-17` | (b) / (c) |
| Preview the effect, not the file | A diff of what Link repair, Rename tag or Auto-link will write | `snacks-8`, `selection-9`, `snacks-7` | (b) / (c) |
| Results become an editable buffer | Send the list to a persistent buffer, edit it, `:w` applies | `beyond-3`, `selection-11`, `others-12`, `snacks-19` | (d) |

### Larger additions that need a UI of their own

- **Transient search composer** (`selection-1`, `beyond-18`): a Neogit-style
  popup where `tag:` / `type:` / date switches are toggled in place, then
  run. Suits advanced search and the task filters.
- **In-buffer peek for backlinks** (`selection-2`): a Glance-style grouped
  list plus an editable preview, opened between the note's lines under the
  link.
- **Tabbed Vault home panel** (`selection-4`): lazy/mason-style tabs (Links,
  Tasks, Tags, Health, Reviews) with counted sections that expand.
- **Miller columns** (`selection-5`, `others-11`): for the tag hierarchy or
  folder > note > heading.
- **Dropdown breadcrumbs** (`selection-3`): folder > note > heading, each
  segment opening its siblings.
- **Block agenda** (`notes-12`) and **in-note viewports** (`notes-13`): typed
  sections with a time grid; a heading with a query that renders live results
  in the note.
- **Form buffer** (`selection-8`): for frontmatter, template parameters and
  advanced search.
- **Drill-down with a stack** (`beyond-4`, `beyond-5`, `telescope-7`,
  `notes-6`): chained stages such as `note @heading`, breadcrumb chips, a
  back key.

### What the audit found (section 3)

> **Overtaken in part.** The audit read the tree as it was at 13:34 on
> 2026-11-28. A parallel session then changed about 40 vault files
> (uncommitted): `picker_header.lua` gives every vault picker a two-line key
> header read from the keys it binds, `picker_jump.lua` gives the in-note
> pickers split / vsplit / tab, and the floats take their keys and hints
> from one table. The audit was run again at about 14:30; its result is the
> last part of section 3 ("Re-audit"). In short:
>
> - **No longer true:** pickers with no actions (`Vault tasks` and the graph
>   node search bind the file actions now); key hints in only 4 pickers (all
>   47 open calls go through `picker_header`); the unbound `Ctrl-g graph`
>   hint (it is bound).
> - **Still true:** every other bullet below. The destructive actions are
>   now drawn in the error colour, and still none of them asks.

These bear on unifying the look more than any outside idea does. The first
two are inferred from fzf-lua's source, not run.

- **Pickers with no actions.** `Vault tasks` (`tasks.lua:369`) and `Search in
  graph nodes` (`search/live.lua:222`) pass none, so `<CR>` probably only
  closes them.
- **A key that probably never arrives.** `ctrl-j` in the vault repair picker
  is likely swallowed by the preview-scroll `<C-j>`.
- **Two row styles for search.** Advanced search uses
  `picker_rows.file_row`; every plain vault grep shows fzf-lua's own rows.
- **One action, several keys.** Delete is `ctrl-x`, `ctrl-d`, a separate
  picker or `dd`, depending on the picker; `ctrl-d` pages the preview in 30+
  pickers and deletes in one.
- **Key hints.** Only 4 pickers show any, and the live advanced picker
  advertises a `Ctrl-g graph` key it does not bind.
- **Glyph and colour clashes.** "Due later" uses the calendar's *scheduled*
  glyph; priority is written three ways; overdue has four colours.
- **`Remove tag`** rewrites the whole vault on `<CR>` without asking; rename
  asks.
- **The floats share nothing with the pickers.** Sidebar, calendar, kanban,
  timeline, graph and the frontmatter editor each have their own glyphs and
  highlight groups.
- **Index data no row shows:** titles, aliases, a note's tags, dates, link
  counts, the frecency score.
- **Commands unreachable from a picker:** no picker inserts a `[[link]]` at
  the cursor; pin, rename and task toggle are missing too.

### What fzf 0.67 can and cannot draw (section 4)

Checked on the installed binary with `echo x | fzf --filter x <flags>`: the
parser accepts the flag; the result was not looked at on screen.

- fzf-lua passes `fzf_opts` and any `fzf_colors` key through untouched on
  0.67, but rebuilds `--bind` itself, so every bind or event goes through
  `keymap.fzf`.
- A value that starts with `-` breaks an optional-argument flag (`--gap-line
  -`), because fzf-lua sends flag and value as two words.
- fzf's own section borders would draw INSIDE the Neovim box. Use the `line`
  / `top` / `bottom` shapes, as `--input-border=bottom` already does.
- Not possible in fzf: rows that cannot be selected (group headers),
  reflowing columns on resize, background pills inside a row. Striped rows
  and full-width row bands are possible (`fzf-5`).
- Two ideas need a newer fzf: the density toggle (`fzf-19`, 0.70) and
  `result-final` (0.74).

### Overlap with the roadmap

- **Program 1 deletions** (`IMPLEMENTATION-ROADMAP.md`): the sidebar, graph,
  Related notes, pins, saved searches, Dead URLs and statistics are slated
  for removal, so ideas aimed at them are moot if that goes ahead.
- **Already planned:** the picker adapter (A5), alias and tag note rows
  (VF-picker, the same as `notes-2`), query history (Z7), Outline opening at
  the cursor's heading (Z9), and the excerpt buffer (ZT3-excerpt, the same as
  `beyond-3`). The full list is "Already planned" in section 3.

### A foundation three sections point at

The cross-cutting observations of `snacks`, `beyond` and `others` describe
the same three steps, and they fit inside the planned picker adapter (A5):

1. Give each picker row an explicit KIND and describe it as cells plus fields,
   rendered to ANSI today. The same description could later feed snacks, or
   an extmark renderer for the floats.
2. Keep one action registry per row kind. The footer hints, the action menu
   and the help view all read it, which also settles the key clashes above.
3. Treat the frame (title, footer, preview title) as live state, not as
   constants set when the picker opens.

With those three, most of the first table is the cheaper kind of work.

## Proposed implementation plan

One selection from the ideas, in the order it would be built. In short: stay
on fzf-lua, keep the current look (snacks' layout, Telescope's colours, the
two rounded boxes), fix what the audit found first, then add a small set of
ideas that all read one shared row and action model.

**The baseline moved after this plan was written** (see the note under
"What the audit found"). Steps 1 to 3 were rewritten on 2026-11-28 from the
re-audit and from "Decided" 4 and 5: the adapter is now step 1, the
baseline fixes step 2, and step 3 (key hints) is already built. Steps 4 to
11 are as first proposed; their pictures now show the hints where they
really are, under the prompt.

Nothing here is built or tested. Where a step is route (a), its fzf flags
were accepted by the 0.67 parser and not seen on screen.

| Step | What you would see | Ideas | Route |
|---|---|---|---|
| 1. The adapter, row kinds and the action registry | Nothing visible; every picker opens through one module, each picker row carries a kind, and actions are declared once per kind | A5; cross-cutting notes of `snacks`, `beyond`, `others` | (a) |
| 2. Baseline fixes | One key per action everywhere; destructive actions ask first; a task reads the same in the pickers, the kanban and the timeline; every note row has a preview | re-audit: D3, D5 to D7, D9, D10, D19 | (a) |
| 3. Key hints (built) | Two lines under the prompt, read from the keys the picker binds. Built by the parallel session; what is left is small | `fzf-12`, `beyond-2` | (a) |
| 4. Better note rows | The Note name first, then the folder; alias rows; Note type (with status), backlink count and age on the right | `notes-2`, `telescope-3` | (a) |
| 5. Trees that stay trees | Outline and Tag tree keep their structure while you type, non-matches dimmed | `fzf-1` | (a) |
| 6. Two-line rows where context matters | Backlinks, Heading backlinks and Unlinked mentions: the note, then the line that matters, dimmed | `fzf-2` | (a) |
| 7. Act from the picker | When nothing matches: a template, a capture or a search with the query; insert or yank a link; one key for a menu of everything else that applies | `notes-1`, `beyond-1` | (a) / (b) |
| 8. Sibling sources as tabs | Backlinks / Forward links / Unlinked mentions in one window, the query kept | `telescope-1` | (a) / (b) |
| 9. Preview that informs | The preview's title carries what the row has no room for (Note title, tags, open tasks) and its body starts below the frontmatter; a picker whose key edits shows what the key will change | `telescope-5`, `snacks-8` | (b) |
| 10. Small menus for small choices | Yes/no on one key; 2 to 9 options in a small menu picked by digit, at the cursor when it is about the text there; longer lists stay fuzzy | `selection-6` | (c), snacks per-kind config |
| 11. Search composer (**not planned**, "Decided" 21) | A popup where tag, type and date filters are toggled in place, then run | `selection-1`, `beyond-18` | (d) |

Why this order:

- **The adapter comes first** ("Decided" 4): the baseline fixes, the action
  menu and the tabs all read one action table. With it in place, a fix such
  as "one key for delete" is one declaration, not an edit in each picker.
- **Step 3 is built.** The parallel session's `picker_header` is the key
  hints; the adapter takes it in.
- **Steps 4 to 6 are the visible payoff** for the least work, and each
  answers a gap the audit found: index data no row shows, tree pickers that
  flatten, long one-line rows.
- **Step 5 depends on nothing** and could be done at any point.
- **Step 11 is left out** ("Decided" 21) until program 9 has made the
  search language give right answers. Steps 1 to 10 are the work.

### About the mockups

- **Drawings, not screenshots.** Nothing ran fzf. Each is a cell grid drawn
  in JetBrainsMono Nerd Font Mono with onedark's palette and the real `nf-md`
  glyphs of `picker_rows.lua`. `picker-ui-mockups/render.py` draws them
  (`python3 render.py <directory>`, needs Pillow).
- **The yellow marker** in the left margin points at the lines a step adds
  or changes; the list under each picture says what is new.
- **Colours are approximate.** The vault's roles were mapped to onedark's
  colours by hand, not read from the highlight groups.
- **Icons look smaller than in Kitty.** The Mono font variant fits each
  glyph into one cell.
- **Keys:** `^x`, `^l`, `^r`, `^o`, `^y`, `M-a` and `M-c` are decided
  ("Decided" 9). The other Alt keys in the pictures (`M-p` pin, `M-r`
  rename, `M-t` toggle done, `M-.` next source, ...) are placeholders taken
  from the letters tmux and Kitty leave free; each is settled with its step.
- **Some details are proposals of this plan, not findings:** the extra tab
  sets and the "Embeds" source of step 8, and the filters and switches of
  step 11.
- To view one outside Neovim: `kitten icat picker-ui-mockups/step-*.png`.
  Inside tmux that needs `allow-passthrough`, which is off.

### Step 1: The adapter, row kinds and the action registry

A5 of `ARCHITECTURE.md`; cross-cutting notes of `snacks`, `beyond`, `others` · route (a)

![Step 1: the adapter, row kinds and the action registry](picker-ui-mockups/step-01-adapter-and-row-kinds.png)

- **What exists:** five helper modules a picker combines by hand
  (`picker_rows`, `picker_header`, `picker_jump`, `picker_speed`,
  `search_group.file_actions`) and three functions in `engine.lua`
  (`vault_fzf_opts`, `vault_search_fzf_opts`, `vault_fzf_actions`). 26 files
  require fzf-lua. Actions carry a label (`header.action`), per picker.
- **How:** one module, `andrew.vault.picker`, takes those in and is the only
  vault file that requires fzf-lua ("Decided" 4). A picker row is described
  as cells (text, role, searched or not, when it drops out) plus hidden
  fields, with its row kind beside the key that `keyed()` already hides;
  today's ANSI strings are rendered from that. Actions are declared once per
  row kind, with their label and whether they are destructive.
- **Why it is first:** steps 2, 4, 7, 8 and 9 all read the kind, the cells
  or the action table. It is also where a snacks backend, or a renderer for
  the floats, would attach later.
- **Two builders become one:** `search_group.file_actions` skips group
  header rows and `engine.vault_fzf_actions` does not; 3 pickers use the
  first and about 15 the second (re-audit, "New divergences" 5).
- **Settled from the code:** a note's row can lead with something other
  than its path and still be opened and previewed by fzf-lua. Outline does
  it today (`outline.lua:76-83`): the row keeps `path:line:col:` as a field
  that `--with-nth` hides, and `entry_to_file` and the builtin previewer
  read it back. The adapter writes that hidden field itself, so a picker
  never hands it anything fzf-shaped. Only the fields shown are matched.

### Step 2: Baseline fixes

re-audit: D3, D5 to D7, D9, D10, D19 · route (a)

![Step 2: baseline fixes](picker-ui-mockups/step-02-baseline-fixes.png)

What is left after the parallel session's work, each as one rule:

- **Keys (D3, "Decided" 9):** delete moves to `^x` everywhere (today `^x`
  in the presets, `^d` in the search history, where it shadows preview
  paging, and Enter in a picker of its own for saved searches). Link is
  `^l`, not `^w`. Fix all / link all is `M-a`, not `^a`. In both link-repair
  pickers Enter goes to the link and `^r` repairs; `^j` goes. The Tag tree
  folds with `M-c`, not `^e`.
- **Not settled:** `^t` is "tab" in the vault's pickers and "send to
  Trouble" in fzf-lua's own providers (`plugins/fzf-lua.lua:345`).
- **Destructive actions ask (D10, "Decided" 10):** today `Remove tag`,
  `Add #tag to`, fix all and link all run at once. The ones that change
  more than one note or place ask, through the planned `engine.confirm`
  (D26), naming the count.
- **One task formatter (D6, D7, "Decided" 11):** three exist today: the
  pickers' (glyphs and roles of `picker_rows`), the timeline's
  (`task_utils.format_task_line`, `[ ]` and `(P1)` as text) and the kanban's
  own (`P1` as text, its own highlight groups). One replaces them: the
  Task's text first, a state glyph, priority as a shape glyph, relative
  dates. "Decided" 3 puts the kanban and timeline on it. It overlaps the
  "one display helper" of program 2b (B13).
- **Search rows (D1, D19, "Decided" 22):** the advanced and live searches
  use `file_row`; the plain greps, saved searches and `Tag #x` open
  fzf-lua's grep provider, which draws its own rows. They keep those rows
  until program 9 (D44). Here they only go through the adapter and get the
  decided keys. Two corrections from PRD 13's reading of the code: `Tag #x`
  already leaves `Templates/` out through ripgrep's own globs, so what is
  missing is only fzf-lua's ignore patterns and nothing visible changes
  (not run); and in these pickers the key header says `^t tab` while `^t`
  sends to Trouble, which is the visible defect.
- **Previews (D9):** `Related notes` and `Add #tag to` have none.
- **Counts in one place (D5):** a count appears in the title, the header,
  the info line or the row, depending on the picker.
- **`^t` follows from "Decided" 9:** it is "tab" in every vault picker,
  also those opened through fzf-lua's providers. The rest of the config's
  pickers keep "send to Trouble"; they are outside this work.

### Step 3: Key hints (built)

`fzf-12`, `beyond-2` · route (a) · built by the parallel session

![Step 3: key hints](picker-ui-mockups/step-03-key-hints.png)

- **What exists:** `picker_header.lua`. Line 1 is the picker's own keys
  (what Enter does, then the rest, destructive ones last in the error
  colour, then an optional note); line 2 the standard keys (split, vsplit,
  tab, preview paging, multi-select). The text is read from the picker's
  `actions`, and an action without a label raises.
- **Not a footer:** this plan first proposed fzf's `--footer`. The header
  is the same idea, built and tested; "Decided" 5 keeps it.
- **What is left:** the word for Enter on a place is "open" in some pickers
  and "jump" in others (re-audit, "New divergences" 3).
- **Possible extension:** line 1 following the focused picker row's kind,
  in a picker that mixes kinds. It needs step 1 and fzf's `focus` event,
  and was not measured. Not planned.

### Step 4: Better note rows

`notes-2`, `telescope-3` · route (a)

![Step 4: better note rows](picker-ui-mockups/step-04-note-rows.png)

- **How:** `columns()` gains right-justified columns and a maximum width
  per column. The Note name is cut with `…` past a maximum, the folder from
  the left so the nearest folder survives. `--nth` limits matching to the
  Note name, the folder, the alias and the Note type, so a count or an age
  is never matched by accident (which fields are matched is a proposal).
- **Columns ("Decided" 7):** Note type with status, backlink count, age.
  No tags.
- **Needs:** step 1. Overlaps the planned VF-picker item
  (`basename · aliases · #tags · path`); this is that item with columns.
- **Open:** widths are computed when the picker opens, so the right edge
  goes ragged after a resize or a layout flip (side by side to stacked).
  fzf does not reflow; only another backend would.

### Step 5: Trees that stay trees

`fzf-1`, `others-1`, `beyond-9` · route (a)

![Step 5: trees that stay trees](picker-ui-mockups/step-05-trees.png)

- **How:** fzf's raw mode (0.66): `--raw`, the `nomatch:dim:strip` colour
  through `fzf_colors`, `toggle-raw` on `M-r`, and `--gutter-raw` so the
  mode is visible (the look sets the gutter to a space).
- **Where ("Decided" 15):** on by default in Outline and Tag tree. The
  command palette stays a filter.
- **The cursor:** in raw mode it can rest on a dimmed row, so it is sent
  to the best match after each keystroke (fzf's `best` action; not tried).
  `^n` / `^p` become fzf's `down-match` / `up-match` for every picker; fzf
  documents them as plain down / up outside raw mode.
- **Needs:** nothing. It can be done before or after any other step.
- **Open:** raw mode keeps the input order, so a picker that sorts by score
  changes behaviour when it is toggled.

### Step 6: Two-line rows where context matters

`fzf-2`, `others-14` · route (a)

![Step 6: two-line rows](picker-ui-mockups/step-06-two-line-rows.png)

- **How:** multi-line items (`--read0`, or fzf-lua's `multiline`) with
  `--gap` between them, per section 4.
- **Needs:** step 1 for the note line's columns; otherwise independent.
- **Where ("Decided" 16):** Backlinks, Heading backlinks and both Unlinked
  mentions pickers. Search keeps its group headers; tasks stay one line.
- **Open:** about a third as many items fit on screen, which may hurt in
  the vault-wide Unlinked mentions picker. fzf-lua's own diagnostics picker
  opens files from multi-line rows; the vault's rows were not tried.
- **Detail:** `--gap-line` cannot take a value starting with `-` through
  fzf-lua (section 4).

### Step 7: Act from the picker

`notes-1`, `beyond-1`, `others-4` · route (a) / (b)

![Step 7: act from the picker](picker-ui-mockups/step-07-act-from-the-picker.png)

- **How, left ("Decided" 17):** three rows appear when nothing matches
  (fzf's `zero` event; not tried): a new note from a template with the
  query as its title, a capture of the query to `Inbox.md`, a vault search
  for it. No blank note.
- **How, right ("Decided" 18):** the menu is a second, small picker over
  the registry of step 1, filtered to the focused row's kind; choosing an
  action runs it and returns to the first picker. Its content is a short
  list declared per row kind, and an action is in it only once it can run
  on the row without opening the note.
- **Needs:** step 1, and the key map.
- **Open:** passing the query into a Template needs its first title prompt
  to take a default; 21 of the 25 templates start with a title or name
  prompt (counted by pattern, not read one by one).

### Step 8: Sibling sources as tabs

`telescope-1`, `others-6`, `beyond-10` · route (a) / (b)

![Step 8: sibling sources as tabs](picker-ui-mockups/step-08-tabs.png)

- **How:** `reload` swaps the list and keeps the query; the strip is a header
  line rewritten on each switch. The counts are known from the index before
  the picker opens.
- **Needs:** step 1, so that rows of different sources answer the same keys.
- **Sets and keys ("Decided" 13):** Links of the current note, Notes, Tags,
  Tasks; `M-.` / `M-,` switch.
- **Open:** rows marked in one source are lost on the switch. "Embeds" is an
  addition of this plan. Related notes would be a fourth tab only if
  Program 1 does not delete it.

### Step 9: Preview that informs

`telescope-5`, `fzf-4`, `snacks-8`, `selection-9` · route (b)

![Step 9: preview that informs](picker-ui-mockups/step-09-preview.png)

- **How, title:** a row can hand fzf-lua's builtin previewer its own title
  (`previewer/builtin.lua:1419-1433`: `entry.title`, else
  `title_fnamemodify`); the adapter fills it from the index.
- **How, body:** for a row that is a whole note, the first line shown is
  the one after the frontmatter (459 of 464 notes open with a YAML block).
- **How, edits:** a previewer of the vault's own that writes the changed
  lines, or the affected notes, into a scratch buffer.
- **Content ("Decided" 20):** see there.
- **Needs:** step 1 for the facts; the edit previews are independent.
- **Open:** the title is cut at the border; the Note title is cut before
  the tags are.

### Step 10: Small menus for small choices

`selection-6`, `telescope-6`, `notes-18` · route (c)

![Step 10: small menus for small choices](picker-ui-mockups/step-10-small-menus.png)

- **How:** these choices already go through `vim.ui.select`, which is the
  snacks picker; `selection-6` configures it per `kind` (anchored to the
  cursor, sized to the items). The shape is chosen where `engine.select`
  hands over to the UI, from the number and kind of options, so the 22
  call sites (re-audit, "Select menus") keep asking the way they do.
- **Rules ("Decided" 19):** yes/no is `engine.confirm`; 2 to 9 fixed
  options a small menu picked by digit; an open or longer list stays
  fuzzy; a choice among notes is the note finder.
- **Needs:** nothing from the fzf steps.
- **Open:** digit keys and a per-call position in a snacks select are that
  section's proposal and were not tried; the fallback is a float of the
  vault's own.

### Step 11: Search composer (not planned)

**Left out of this work on 2026-11-28 ("Decided" 21).** What follows is the
proposal as first written, kept for when program 9 is done.

`selection-1`, `beyond-18` · route (d)

![Step 11: search composer](picker-ui-mockups/step-11-search-composer.png)

- **How:** a float of the vault's own, modelled on Neogit's transient
  popups. A key toggles a switch or opens a step-10 menu for a value; the
  switches write the existing query language, which stays typeable.
- **Needs:** step 10 for the value menus, and the widened
  `ui.create_float_*` helpers (D23).
- **Open:** the filters and switches in the picture are illustrative. The
  real list should be read from the search grammar (`search_query.lua`,
  `search_filter.lua`), and the live count needs a query that is cheap
  enough to run on every toggle.

### Left out, and why

- **The search composer (step 11):** the advanced-search prompt already
  completes field names and values and shows the syntax under the input;
  program 9 is about to fix two silent wrong answers in mixed queries and
  to replace how searches are dispatched; and it is the one step with no
  existing code to extend. Decided again once program 9 is done.
- **Borderless block styling** (`telescope-2`): it replaces the rounded
  two-box look this plan keeps.
- **Moving pickers to snacks:** background pills and reflowing columns are
  not worth a second backend yet; the cell-based rows of step 1 keep that
  door open.
- **Miller columns, the home panel, dropdown breadcrumbs, the facet footer
  and striped rows:** interesting, but none fixes something the audit
  flagged.

### Decided

Decisions the owner made about this plan, in the order they were made.

1. **No picker is deleted for this work (2026-11-28).** Every picker that a
   command, key or palette entry reaches today is in scope, including those
   of features that program 1 lists for deletion (graph presets, Related
   notes, saved searches, pins, Dead URLs). Program 1's pruning stays a
   separate decision (D2 of `IMPLEMENTATION-ROADMAP.md`).
2. **The words (2026-11-28).** A selectable item of a picker is a **Picker
   row**; what it stands for (note, heading, task, tag, ...) is its **Row
   kind**, which decides the actions that apply. Both are in `CONTEXT.md`.
   Bare "row" stays the word for an item of a Base view, and "type" for a
   Note type.
3. **Which UIs (2026-11-28).** The fzf pickers and the select menus
   (`vim.ui.select`, `engine.select`) are fully in scope. The floats are
   not, with one exception: the kanban and the timeline draw a task through
   the same formatter as the pickers (glyph, colour, priority, date
   wording). Their layout, keys and help stay, because program 7 rebuilds
   them on the Bases engine. The sidebar, graph, calendar grid and
   frontmatter editor are untouched.
4. **The adapter comes first (2026-11-28).** `andrew.vault.picker` (item A5
   of `ARCHITECTURE.md`) is built before anything visible changes, and every
   vault picker is migrated onto it: 39 `fzf_exec` calls, 2 `fzf_live` calls
   and 7 uses of fzf-lua's own providers, in 26 files. It is the only vault
   file that requires fzf-lua, and a spec fails when another one does.
   `engine.vault_fzf_opts`, `vault_search_fzf_opts` and `vault_fzf_actions`
   move into it and leave `engine.lua`, with no shim. The item leaves
   program 5 of the roadmap.

   **Counts corrected by PRD 01, from the code:** 38 `fzf_exec` calls, 2
   `fzf_live` calls and 11 provider calls, 51 in 25 modules; 28 modules
   name fzf-lua (those 25, the engine, `picker_header` and
   `picker_speed_builtin`).
5. **The parallel session's work is the baseline (2026-11-28).** What the
   session "PICKER: Improve vault picker UI look and feel" built
   (`picker_header.lua`, `picker_jump.lua`, the floats' key tables, its bug
   fixes) is what this plan builds on, and it is committed before this work
   edits a vault file. The key hints stay a header at the top, read from the
   keys a picker binds; hints that change with the focused picker row are a
   possible later extension of `picker_header`, not a footer of their own.
   The adapter of decision 4 takes in `picker_header` and `picker_jump`.
   The audit is run again against that tree and steps 1 to 3 are rewritten
   from it.
6. **The Note name leads a note's picker row (2026-11-28).** Then its
   folder, dimmed, without `.md`. Not the Note title: in the vault the first
   Heading differs from the Note name in 164 of 391 notes, and the name is
   what a Wikilink names. The folder stays on every row because Note names
   repeat (ten notes are called `Dashboard`). The Note title may go in the
   preview's title line.
7. **A note's picker row carries three facts on the right (2026-11-28):**
   the Note type, with the frontmatter status attached when the note has one
   (`methodology · Validated`), the backlink count, and the age since it was
   last modified. No status column of its own (11% of notes have a status,
   95% a Note type) and no tags: the Note name and folder already overflow
   the list for one note in ten. Tags go in the preview's title line.
   Typing a tag in the note finder therefore matches nothing; the tag
   pickers and `tag:` search find by tag. This narrows the roadmap's
   VF-picker item (`basename · aliases · #tags · path`).
8. **An Alias gets a picker row of its own in the note finder
   (2026-11-28).** It reads `Alias  = Note name`, opens the same note, and a
   link inserted from it is `[[Note name|Alias]]`. Two notes have an Alias
   today, both citation keys on literature notes.
9. **The key rule and seven keys (2026-11-28).** A vault picker binds a key
   only if it reaches fzf inside tmux and Kitty, has no other meaning in
   that picker, and means the same in every vault picker that binds it.
   Not available: `C-a` (the tmux prefix), `M-h/j/k/l/w/x/z`, `M-[`, `M-]`,
   `M--`, `M-0…9` (tmux and Kitty), `^n ^p ^j ^k ^d ^u ^s ^v ^t ^q` and Tab
   (this config's pickers), `^e ^w`, `M-b M-f M-d` (fzf's query editing).

   | Action | Was | Is |
   |---|---|---|
   | Delete the entry (preset, history entry, saved search) | `^x`, `^d`, a picker of its own | `^x` |
   | Link an unlinked mention; later, insert a Wikilink from a note row | `^w` | `^l` |
   | Fix all / link all | `^a` | `M-a` |
   | Repair a link | Enter, buffer picker only | `^r` in both; Enter goes to the link |
   | Fold / unfold a tag | `^e` | `M-c` |
   | Action menu (step 7) | none | `^o` |
   | Yank a Wikilink (step 7) | none | `^y` |

   Keys for the other new actions are settled with their steps, from the
   free Alt letters (`a c e g i m n o p q r s t u v y`).
10. **What asks (2026-11-28).** An action asks before it runs when it
    changes more than one note, or more than one place in a note: Remove
    tag, fix all, link all, Add tag with more than one note marked. The
    question names the count ("Remove #project/alpha from 12 notes?") and
    takes one key (`y` / `n`, the small menu of step 10). Deleting a list
    entry, repairing one link, linking one mention and adding a tag to one
    note do not ask. Rename tag keeps its one prompt, with the count in it.
11. **How a Task reads (2026-11-28).** In every picker, and in the kanban
    and timeline: the Task's text first, then the Note name, dimmed (no
    `path:line:col:` before the text). Its state is the glyph `picker_rows`
    has per checkbox mark. Its priority is one glyph whose shape says the
    level (double chevron up for `highest`, chevron up for `high`, chevron
    down for `low`, double chevron down for `lowest`), coloured, and nothing
    for `medium`; never `P1` or a number, since priorities become words
    (`BASES.md` B10). Its due date is relative inside a week (`overdue 12d`,
    `today`, `tomorrow`, `Tue`), otherwise `1 Dec`, with the year only when
    it is not this year. Typing a date therefore matches nothing in a task
    picker; `due:` in the search language finds by date.
12. **Forward link is the screen word (2026-11-28).** A link from the
    current note to another is a **Forward link** on screen (the picker
    title, the command, the tab of step 8) and an **Outlink** in the index,
    as Backlink and Inlink already are. In `CONTEXT.md`. Nothing in the
    code is renamed.
13. **Four tab sets (2026-11-28).** Pickers form a set when they are about
    the same subject and Enter does the same thing in each. The sets:
    Links of the current note (Backlinks, Forward links, Unlinked mentions,
    Related notes), Notes (Vault files, Recent vault notes, Pinned notes),
    Tags (Tag tree, Vault tags), Tasks (Vault tasks, Overdue Tasks). Every
    existing command and key stays and opens the window on its own tab.
    `M-.` is the next tab and `M-,` the previous. Rows marked in one tab are
    lost on the switch. Reviews and Searches fit the rule and are left for
    later.
14. **The four broken-link pickers stay four for now (2026-11-28).**
    `Broken links` and `Link repair` (buffer), `Broken vault links` and
    `Vault repair` (vault) get one row shape and the keys of "Decided" 9 in
    step 2. They are not tabs. Each pair is merged into one picker when
    program 2c gives one definition of a broken link: today the first of
    each pair uses `linkcheck`'s resolver and the second `linkdiag`'s
    diagnostics, and a merged list would be one detector's opinion. The
    merge is step 6 of program 2c in the roadmap.

    **Correction, found while the PRDs were written:** the reason holds for
    the buffer pair only. Vault repair runs the same scan as Broken vault
    links (`link_repair.lua:429` says so; it calls the link diagnostics
    only for repair candidates) and drops block breaks. So the vault pair
    is not kept apart by two detectors and could be merged without waiting
    for program 2c. The decision stands as made (four pickers, PRD 14)
    until it is asked again.
15. **Where rows stay in place (2026-11-28).** Outline and Tag tree keep
    every row where it is while a query is typed, non-matches dimmed, by
    default. The cursor goes to the best match as you type, `^n` / `^p` step
    between matches, and `M-r` switches to plain filtering and back (the
    key fzf's own shell integration uses for it). The command palette stays
    a filter: its categories are labels, not a tree. `^n` / `^p` are rebound
    to fzf's match-aware actions in every picker, which changes nothing
    outside raw mode. "Rename" needs another key than `M-r`.
16. **Which pickers get two-line rows (2026-11-28).** Backlinks, Heading
    backlinks and both Unlinked mentions pickers: the note on the first
    line, the line that holds the link or the mention on the second,
    dimmed, a blank line between items. The rule: a picker's items are
    places inside other notes, usually one per note. Search keeps a header
    row per note with its matches under it, because one note holds many
    there. Tasks stay one line ("Decided" 11).
17. **What the note finder offers when nothing matches (2026-11-28).**
    Three rows, shown only on zero matches: "New note «query» from a
    template…" (the template menu, then the chosen Template with the query
    as its title), "Capture «query» to Inbox" (a bullet in `Inbox.md`), and
    "Search the vault for «query»". `^l` on the first creates the note and
    inserts a Wikilink to it. No blank, untyped note: every note in the
    vault is made by a Template, which also files it.
18. **The action menu (2026-11-28).** `^o` lists a short, declared set of
    actions per row kind, made only of things the vault already does, each
    with its direct key when it has one. An action enters the menu once it
    can run on the row without opening it; most commands act on the current
    buffer today, so the first lists may be shorter than this.

    | Row kind | Menu |
    |---|---|
    | note | Open, split, vsplit, tab · Insert Wikilink `^l` · Yank Wikilink `^y` · Backlinks of this note · Forward links of this note · Pin / Unpin · Rename · Add tag · Edit frontmatter |
    | heading | Jump · Insert a `[[note#heading]]` link `^l` · Yank it `^y` · Heading backlinks |
    | task | Open at the task · Set its state · Insert a link to its note `^l` |
    | tag | Notes with this tag · Rename tag · Remove tag · Add this tag to notes · Fold `M-c` |
    | broken link | Open · Repair `^r` · Repair all `M-a` |
    | unlinked mention | Open · Link `^l` · Link all `M-a` |
    | search-history entry, saved search, preset | Run or load · Delete `^x` |
    | command | Run |

    Not in it: Export, AutoFile, Outline, Link check and Link repair of a
    row's note. The list lives in the action registry; it is not derived
    from the command palette.
19. **The shape of a select menu (2026-11-28).** It follows what is asked:

    | Asked | Shape | Picked with |
    |---|---|---|
    | Yes or no (6 call sites) | the one-key question of "Decided" 10 (`engine.confirm`, D26) | `y` / `n` |
    | 2 to 9 fixed options (8) | a small menu sized to its content, no filter line | the digit beside each option, or Enter |
    | An open list, or more than 9 (7) | a fuzzy list, as today | typing, Enter |
    | A note (1: "Insert block reference in") | the note finder | as in every note picker |

    The menu opens at the cursor when the question is about the text under
    it, centred otherwise. Callers do not change how they ask, apart from
    the six confirms and the block-reference one.
20. **What the preview shows (2026-11-28).**

    | Part | Shows |
    |---|---|
    | Title line | the Note title when it differs from the Note name, then tags, then the number of open tasks when there are any; nothing already on the row |
    | Body, row is a note | from the first line after the frontmatter |
    | Body, row is a place | scrolled to that line, as today |
    | Link repair, Unlinked mentions | the line as it is and as the key would leave it, with a few lines around it |
    | Rename tag, Remove tag, Add tag | the notes that carry the tag |

    When the title line is too long, the Note title is cut, not the tags.

    **Correction, found while the PRDs were written:** Add tag has no list
    of tags to preview. It asks for the tag in a prompt and then lists
    notes to mark ("Add #tag to"). So the last row applies to Rename tag
    and Remove tag only; the Add tag picker's rows are notes and get the
    ordinary note preview (PRD 12).
21. **The search composer is not built in this work (2026-11-28).** Step 11
    waits for program 9 ("The search language, correct and readable"): the
    composer assembles queries that mix text and metadata, and two shapes
    of those give silent wrong answers today (F15, PERF-N2). The prompt's
    Tab completion and its syntax examples cover remembering the syntax in
    the meantime. Search still gets the adapter, the decided keys and the
    small menus of steps 1, 2 and 10.
22. **The plain greps keep fzf-lua's rows until program 9 (2026-11-28).**
    Vault notes, scoped search, search by Note type, saved searches and
    `Tag #x` open fzf-lua's `grep` / `live_grep` and show its rows. One row
    style for every search needs the single search dispatch (D44), which
    program 9 owns, and would move five everyday searches onto the query
    engine before it is fixed. In this work those seven calls go through
    the adapter, get the decided keys, and `Tag #x` honours the search
    exclusions (D19).
23. **When a step is done (2026-11-28).** Five conditions:
    1. Its decisions are pinned by specs. Three rules get a spec of their
       own because they erode silently: no vault file but the adapter
       requires fzf-lua ("Decided" 4); no action is bound to a forbidden
       key, and no key has two meanings ("Decided" 9); an action that
       changes more than one note or place has a confirmation
       ("Decided" 10). Row shapes go in the `vault_picker_rows_*` specs.
    2. It was seen working in a real Neovim, in tmux, on a scratch copy of
       the vault (`vim.g.vault_path`), never on the live vault.
    3. The fzf behaviour the step assumes and nobody has run (raw mode with
       `best`, the `zero` event, multi-line file rows, digit keys in a
       snacks select) is tried in a short spike first. If it does not
       behave as assumed, the step stops and comes back for a decision.
    4. lua_ls is clean and the vault's existing specs pass.
    5. `KEYMAPS.md`, `AGENTS.md` and this plan match the code, and the
       step's drawing is replaced by the text of the real picker, captured
       from the tmux pane (layout and content, not colour).

Items 24 to 37 were decided on 2026-11-28 after the code was run ("What
running the code showed", below). Each either amends an earlier item, on
evidence, or settles a choice the investigation raised. Where one amends
an earlier item, this one is the rule.

24. **The two vault broken-link pickers become one (amends 14).** Broken
    vault links and Vault repair list the same links from one scan
    (`links.md` L1, L3: 491 and 491, none in only one), so they are one
    picker: Enter goes to the link, `^r` repairs it, `M-a` repairs all,
    and it opens as fast as Broken vault links does today. Both commands
    and both keys open it. The buffer pair, Broken links and Link repair,
    stays two: their detectors disagree on 142 links, and that is
    program 2c's to settle. Three pickers, not four (PRD 14).
25. **`Tag #x` asks the Vault index, not ripgrep (amends 22).** As a
    grep it misses every Tag written in an inline Frontmatter list (68
    notes; `Tag #book` lists 0 where Vault tags counts 66) and lists
    heading links as Tags (`search.md` new finding 1). It now lists the
    notes the index says carry the Tag, as the advanced searches' `tag:`
    already does. The other plain greps keep fzf-lua's rows until
    program 9 (PRD 13).
26. **A tab set that mixes two-line and one-line lists (amends 13, 16).**
    fzf cannot change the gap per tab, so in such a set the blank line
    is the third line of each two-line item, and the focus band covers
    three lines. A two-line picker outside a set uses the gap (PRDs 21,
    28).
27. **The action menu is a small menu over the open picker (amends 18).**
    A digit menu in a float; the picker stays open under it with its
    query, cursor and marks. Returning through fzf-lua's resume loses the
    cursor and the marks (`fzfframe.md` F7). Rename tag, Remove tag and
    "Add this tag to notes" join it only after PRD 33 (PRD 25).
28. **Keys (amends 9).** Syntax help moves from `^/` to `M-s`: where a
    preview is shown, `^/` never reached it. "Graph" moves from `^g` to
    `M-g`: `^g` is fzf-lua's own key in the grep pickers. Neither `^/`
    nor `^g` is bound by a vault picker. `^q` (select all and accept)
    stays; item 10's question covers it and names the number of notes
    (PRDs 07, 08; ADR 0004).
29. **One way for a picker action to change a note.** A note that is not
    open is changed in its file. An open note without unsaved changes is
    changed in its buffer and saved at once without the save hooks, so
    the formatter does not rewrite its other lines. An open note with
    unsaved changes is changed in its buffer and left unsaved. Never
    `edit!`. A change that finds another line than it expects writes
    nothing. The note's `modified:` stamp is not updated by such a change
    (PRD 32).
30. **The rendered view.** A vault picker or command run from a note's
    rendered view is about the note (PRD 31). A command that changes the
    current note at the cursor behaves like typing, from the view as from
    the source: the buffer changes, stays unsaved, and autosave does the
    rest; item 29 is for notes other than the one being edited. A command
    that cannot act from a view says so and never reports success
    (PRD 34).
31. **What Remove tag and Rename tag change.** Only the Tag. Remove tag
    keeps child Tags whole; Rename tag takes the child Tags along; case
    does not distinguish Tags, so `Study` and `study` are one (PRD 33).
32. **Excluded directories.** `trash` becomes one (PRD 13). A note under
    an Excluded directory gets no alias rows (PRD 16).
33. **The calendar's day list shows every dated Task.** Today it keeps
    one per note, date and kind and so drops 52 of 127 (PRD 45, split
    from PRD 09 after the review; item F23 leaves roadmap 2.11).
34. **Rename from a picker row** refuses a name holding `/` and a note
    with unsaved changes, and checks that the file moved before it
    rewrites a link (PRD 26).
35. **Menus by count (amends 19).** A list of nine or fewer options is a
    digit menu even where the list is open-ended (Switch vault, project,
    area, domain, Search history). There are eight yes/no questions, not
    six (PRDs 04, 05).
36. **"Best match" in the Tag tree (amends 15)** is the first match in
    tree order. The tree keeps its order in both modes; `--no-sort` goes
    only if the tree order is seen to hold without it (PRD 22).
37. **Prettier stops formatting vault notes on save** (the roadmap's
    decision D3, answered yes). It is program 2.4's to build. Until it is
    built, item 29's "without the save hooks" stands as written.

Items 38 to 56 were proposed on 2026-11-28 by the review of the PRDs
(`.scratch/picker-review/`) and decided the same day: the owner took the
recommendation on each. The PRDs are written to them.

38. **One rule for what a Tag is, before anything else reads Tags.** The
    index reads anchor links (`[x](#tag)`), heading links (`[[#x]]`),
    Templater output and colour codes as Tags: 212 note-Tag pairs in 16
    notes come only from those (`search-trees-tabs.md` 13.1). So moving
    `Tag #x` to the index (item 25) fixed `#book` and still listed 8
    false notes of 9 for `#journal`; the claim under item 25 that the
    index "gives the right answer" was wrong for them. One exported
    function says what a Tag is, and the index, the tag search and the
    tag rewrite call it (PRD 35; PRDs 17, 33, 36 and 40 build on it).
39. **`trash` as an Excluded directory (item 32) reaches further than
    the vault's searches:** the same list feeds the config's general file
    finder and greps inside a vault, so a trashed note is no longer found
    there either. Accepted (PRD 13).
40. **Widths of a note row.** Note type cell at most 14 columns, count 3,
    age 4; folder at most 16; the Note name gets the rest, at least 20;
    two columns between cells. When the name would get fewer than 20,
    the row gives way for the whole list in this order: the folder
    shrinks to 8; then cells drop: age, the picker's own cells, Backlink
    count, Note type; then the name is cut. A folder is cut from the
    left by whole path parts. Worked out for a list window, with three
    columns taken by fzf's pointer, gutter and scrollbar: the Note type
    shows from 52 columns, the count from 57, the age from 63, and the
    folder is back at 16 from 71. The list beside the preview is 46 to
    68, so a 46-column list shows none of the three facts. With the
    first numbers a row needed about 94 columns. The first version of
    this item dropped facts before it shrank the folder, which showed
    all three only from 68 (PRD 15).
41. **The key rule covers the pickers the vault builds.** In fzf-lua's
    own grep and file pickers `^q` stays quickfix and `^g` the grep
    switch; `^t` there opens a tab. The guard spec lists the keys a
    vault picker MAY bind, since a list of forbidden ones proved
    incomplete (ADR 0004, PRDs 03, 07).
42. **A task row leads with its state glyph, then its priority glyph,
    then the text.** Item 11's "text first" meant before the Note name
    (PRD 09).
43. **The kanban's move is fixed in this work.** It writes through item
    29's one writer: no formatter over the note, the user's unsaved
    edits not saved, the line checked before it changes (PRD 39).
44. **"Task row" and "note row"** are allowed words; a bare "row" stays
    a **Row** of a Base view (`CONTEXT.md`).
45. **When an action asks (amends 10).** Before every action that
    changes more than one note or more than one place, counted first;
    exactly one change does not ask. Rename keeps its one confirmation
    after the new name is typed, with the number of links and notes;
    Rename tag's prompt for the new name carries the count and nothing
    follows it. No action gets a second question. The bang commands ask
    too. Fix all keeps today's question until PRD 08 rewords it (PRDs 08,
    41, 47).
46. **"Links of" for a picker row's note has four live tabs.** Related
    notes and Unlinked mentions already take a note in the code (PRD 30).
47. **The Alt keys.** Pin `M-p`, Rename `M-n`, Add tag `M-t`, Edit
    frontmatter `M-e`, set a Task's state `M-m`, Backlinks of this note
    `M-i`, Forward links of this note `M-o`, Heading backlinks `M-u`;
    beside `M-a`, `M-c`, `M-g`, `M-r`, `M-s`, `M-.`, `M-,`.
48. **`:VaultRename` keeps saving the note first**, as today. Only
    Rename from a picker row refuses a note with unsaved changes (PRD 41).
49. **AutoFile asks only while the note's own window is current**, so a
    one-key answer cannot be typed into a picker's query (PRD 04).
50. **`^l` is "link", resolved by the row kind.** On a mention row it
    links that mention; on any other row for a note, heading or task it
    puts a Wikilink to it at the cursor (PRDs 23, 46).
51. **`M-r` is declared in the registry** as Outline's and Tag tree's own
    action, so the guard and a tab switch see it (PRD 22).
52. **"The same Enter on every tab"** means the same registry action
    after the row kind is resolved (PRDs 03, 28, 29).
53. **PRD 27 is blocked** until roadmap program 2b states
    `task_ops.set_state` as PRD 27 needs it: the Task's path, line, mark
    and text, the new mark, and optionally the window of the note being
    edited; written through item 29's writer. PRD 39 builds the kanban's
    move with that contract, so 2b can take it over as it is.
54. **Rename to a name another note already has is allowed.** The one
    confirmation names the notes that already have the name and says
    that bare links to it will be ambiguous. Only a note with that name
    in the same folder refuses the rename, because the file would
    collide. The vault's own Templates name every dashboard `Dashboard`
    (PRD 41).
55. **A linked mention keeps the text as written.** A mention whose text
    is the Note name in another case is written `[[Note name|text]]`;
    today it is written `[[text]]`. On a table row the `|` is written
    `\|`, or the link would split the cell (PRD 46).
56. **Where a capture goes.** Under `# Inbox` in the Inbox, under
    `## Scratchpad` in a Daily log, at the end of that list; blank lines
    inside a capture are dropped. Today a capture to a Daily log lands
    under whatever heading is last (PRD 43).

Items 57 to 59 came out of the check of the last fixes, on the same day,
and were settled by the plan's writer under the owner's "go with your
recommendations". They are the three the owner has not seen.

57. **A Picker row is matched on the whole text of its matched cells,**
    also where the list cuts or drops a cell. fzf matches only the text
    of the line, so a cut Note name or folder would be matched only up to
    the cut: 199 of the 491 Note names are cut at a 60-column list, and
    typing `library` would stop finding the notes under `Library/Books`.
    The renderer appends the uncut text after the visible cells, beyond
    the window's edge, and the adapter turns off fzf's sideways scroll
    and its cut marker. Run in fzf 0.67 inside tmux: the row matches, the
    visible cells do not move, and widening the window shows nothing
    more. A match in text that is cut away has no highlight (PRD 02;
    PRDs 15 and 16 rely on it).
58. **AutoFile's question is never asked over a Rendered view (amends
    49).** It is asked only while a window whose buffer is the note's own
    is current, in Normal mode, and never on md-render's swap to the
    source on `i`, `a` or `o`, where the next keys are text. With
    md-render in auto mode that leaves the question to `:MdRender toggle`
    and to `:VaultAutoFile` run by hand from the source (PRD 04).
59. **`:VaultTagRename old new` asks (applies 45).** With both names
    given there is no prompt to carry the count, so it asks "Rename #old
    to #new in N notes (K places)?" when more than one place would
    change (PRDs 08 and 33).

### The work as PRDs

Written on 2026-11-28 from the "Decided" list, one directory each under
`.scratch/picker-NN-*/`, in the house format of the JSONL PRDs. Each is
meant to be built and shipped alone once the PRDs it depends on are done.
The key rule is also recorded as `docs/adr/0004`.

They were written three times. The first 30 came from the decisions and
from reading the code. Ten investigators then RAN the code on a copy of
the vault ("What running the code showed", below) and every PRD was
revised from what they observed. Eleven reviewers then read every PRD in
full against the code, the evidence and each other
(`.scratch/picker-review/`; "What the review found", below): 15 of the 34
there were by then were judged not ready, and the set was restructured to
48. Most of the 14 new ones are fixes for defects in today's code that had
been bundled inside a feature and so waited for foundation work they did
not need.

"Step" is the step of this plan a PRD comes from; "-" means it comes from
the investigation or the review, not from a step.

| PRD | Title | Step | Depends on |
|---|---|---|---|
| 01 | One adapter opens every vault picker | 1 | 31, 38, and the parallel session's work committed |
| 02 | Picker rows as cells with a row kind | 1 | 01, 31 |
| 03 | Actions declared once per row kind | 1 | 02, 31 |
| 04 | Yes/no questions on one key | 10 | 31 |
| 05 | Small menus picked by digit | 10 | nothing |
| 06 | Choosing a block-reference target in the note finder | 10 | 01, 03, 31, 32, 34, 37, 38 |
| 07 | The decided keys in every picker | 2 | 03, 31, 38 |
| 08 | Actions that change many places ask first | 2 | 03, 04, 07, 31, 33, 37, 40, 46, 47 |
| 09 | How a Task reads in a picker | 2 | 02, 45 |
| 10 | The kanban and the timeline draw a Task the same way | 2 | 09 |
| 11 | Counts in one place: the info line | 2 | 01, 31 |
| 12 | Previews for Related notes and Add tag | 2 | 01, 07, 31 |
| 13 | The vault's grep pickers follow the vault's rules | 2 | 01 |
| 14 | One row for the broken-link pickers, and a scan that tells the truth | 2 | 02, 31 |
| 15 | Note rows lead with the Note name | 4 | 02, 31 |
| 16 | Alias rows in the note finder | 4 | 15 |
| 17 | The preview's title line | 9 | 01, 02, 31, 35 |
| 18 | A note's preview starts below the frontmatter | 9 | 02, 31 |
| 19 | Previewing what a repair or a link will write | 9 | 01, 02, 21, 46, 47, 48 |
| 20 | Tag pickers preview the notes affected | 9 | 01, 02, 33 |
| 21 | Two-line rows for Backlinks and Unlinked mentions | 6 | 07, 15, 31, 44, 46 |
| 22 | Outline and Tag tree keep their shape while you type | 5 | 01, 03, 31 |
| 23 | Insert or yank a Wikilink from a picker row | 7 | 03, 07, 16, 31, 34, 38, 46 |
| 24 | When the note finder matches nothing | 7 | 01, 23, 43 |
| 25 | The action menu | 7 | 03, 05, 08, 23, 33, 40, 46 |
| 26 | Note actions that run on a picker row | 7 | 25, 40, 41, 42 |
| 27 | Set a Task's state from a picker row | 7 | 09, 25, 32, and roadmap program 2b's `task_ops.set_state` (blocked) |
| 28 | Tabs: the links of the current note | 8 | 03, 07, 21, 23, 31, 34, 44 |
| 29 | Tabs: notes, tags, tasks | 8 | 22, 24, 28, 36 |
| 30 | Backlinks and Forward links of a picker row's note | 7 | 25, 28 |
| 31 | Vault pickers and commands read the note when its Rendered view is current | - | nothing |
| 32 | One way for a picker action to change a note | - | 31, 37 |
| 33 | Remove tag and Rename tag change only the Tag | - | 32, 35 |
| 34 | Keys and cursor writes in a Rendered view | - | 31, 37, 38 |
| 35 | One rule for what a Tag is | - | nothing |
| 36 | `Tag #x` asks the Vault index | - | 01, 12, 35 |
| 37 | A Rendered view follows its note | - | 31 |
| 38 | The place under the cursor in a Rendered view | - | 31 |
| 39 | The kanban's move writes through the one writer | - | 32 |
| 40 | Add tag writes valid Frontmatter | - | 32, 35, 37 |
| 41 | Rename is safe | - | 04, 31, 32, 34, 37 |
| 42 | Frontmatter edits keep the YAML valid | - | 05, 31, 32, 34 |
| 43 | Capture to the Inbox never loses a capture | - | 32 |
| 44 | Backlinks lists each link once | - | 31 |
| 45 | The calendar's day list shows every dated Task | - | nothing |
| 46 | Linking a mention links the mention shown | - | 02, 32 |
| 47 | One repair writer for the repair pickers | - | 07, 14, 32 |
| 48 | Broken vault links and Vault repair become one picker | - | 01, 11, 47 |

Step 3 (key hints) has no PRD: it is built. Step 11 (the search composer)
has none: it is not planned ("Decided" 21). PRD 27 is marked blocked: it
waits for the roadmap's task function ("Decided" 53).

**The order the dependencies allow.** PRDs on one line can be built in
any order or side by side; each line needs lines above it. Generated from
the `Depends on:` line of each PRD; there is no cycle. To build them one
at a time, `PICKER-IMPLEMENTATION-ORDER.md` puts all 48 in one order, in
seven stages, and says what each stage gives.

1. 05, 31, 35, 45
2. 04, 37, 38, 44
3. 01, 32, 34
4. 02, 11, 13, 33, 39, 40, 41, 42, 43
5. 03, 09, 14, 15, 17, 18, 20, 46
6. 06, 07, 10, 16, 22
7. 12, 21, 23, 47
8. 08, 24, 28, 36, 48
9. 19, 25, 29
10. 26, 27, 30

What is on the first four lines is mostly what the user can feel first:
the Rendered view (31, 37, 38, 34), the tag rule and the tag commands (35,
33, 40), Rename (41), frontmatter edits (42), capture (43), the kanban's
move (39), Backlinks (44), the calendar (45), and `^t` in the grep
pickers (13). The question "in what order are the steps
built" was asked and not answered; this is what the dependencies leave.

### What the review found

On 2026-11-28 eleven reviewers, none of whom had written a PRD, read all
34 in full: ten took three or four PRDs each and checked every statement
against the code, its cited evidence, the decisions and the house format;
one read the whole set for dependencies, ownership and keys. Their files
are in `.scratch/picker-review/`. What changed because of it:

- **The foundation could not carry what was built on it.** The adapter's
  description could not say which buffer a buffer picker jumps in; the row
  model could not draw three pickers as they are; the key rule, read
  literally, dropped every picker-level action; and the key guard could
  not see the keys it exists to catch. PRDs 01 to 03 were rewritten.
- **Things with several owners or none.** The previewer class had four
  builders (now PRD 01's, with slots others fill); Add tag's writer had
  two (now PRD 40); the note of a buffer picker three (now PRD 31, the
  jump PRD 38). AutoFile from a Rendered view and the tag entries of the
  action menu had none (PRDs 34 and 25).
- **A chain nobody intended.** The keys (PRD 07) waited for the
  broken-link merge, and nine PRDs waited for the keys. PRD 07 now moves
  today's keys, PRD 47 makes the repair keys run its writer.
- **Two claims of the plan's own were wrong.** That the index's tag search
  "gives the right answer": it listed 8 false notes of 9 for `#journal`,
  because the index reads anchor links as Tags ("Decided" 38, PRD 35).
  And that a save without the save hooks is harmless: it also skips the
  hook that redraws a Rendered view (PRD 37, which PRD 32 now depends on).
- **Defects found in this round that no report had** (by the reviewers,
  and by the writers of the new PRDs when they read the code): editing a
  Wikilink value in the frontmatter editor strips its brackets (101 fields
  and 171 list items on the copy; PRD 42); a note that links to itself is
  left with a broken link by Rename, and folder-qualified links are never
  rewritten (PRD 41); captures to a Daily log land under the wrong heading
  (PRD 43); fix all would have lost one of two repairs on one line
  (PRD 47).
- **Nineteen choices** ("Decided" 38 to 56), decided as recommended.
- **A closing check.** Each reviewer then re-read the fixed text and
  reviewed the fourteen new PRDs in full (section "After the fixes" of
  each review file). Every blocker of the first review is closed. The
  closing check raised no blocker and 26 new majors, mostly in
  the new PRDs and in what the fixes themselves had introduced; each was
  fixed by its author.
- **A last check.** Eleven reviewers who had seen none of it read those
  fixes (section "Last check" of each review file). Of the closing check's
  findings, 17 were not closed, most of them minors. They raised two
  blockers and 19
  majors of their own: a linked mention would have split a table cell
  (PRD 46); the sidebar would have merged a list's items into one
  (PRD 42); a cut Note name or folder would no longer have been matched
  ("Decided" 57); the note finder's new rows gave Enter three labels
  (PRD 24); `^s` from a Rendered view still left the new window
  unrendered (PRD 38). Each was fixed by its author, and items 57 to 59
  were decided on the way. The fixes of this last round have not been
  read by a reviewer.
- **One defect has no PRD.** `:VaultAutoFileMove` moves a note whose
  buffer has unsaved changes and loses them (read in the code by the
  review of PRD 13, not run). PRD 13 makes AutoFile ask less often and
  does not touch the move.

### What running the code showed

On 2026-11-28 ten investigators each took a share of what the PRDs
claimed and ran it: the real commands on a private copy of the vault, the
real pickers in Neovim inside tmux. Their reports, with what was run and
what was seen, are `.scratch/picker-investigation/<slice>.md` (adapter,
fzfframe, fzfrows, keys, links, notesindex, search, select, tags, tasks);
their scripts are `scripts.tar.gz` beside them. `CROSS-REFERENCE.md` in
the same directory lists the 89 defects they found, most harmful first,
each checked against the roadmap and the older reviews: 15 were known,
25 known in part, 49 new.

**The finding that reorders the work.** The default markdown renderer
shows a note, outside Insert mode, as a separate read-only buffer named
`<file> [render]`, and no vault code maps that buffer back to its note.
Every command that reads the current buffer therefore reads the view:
Outline says "no headings found" on a note with 93 headings, Broken links
says "all 0 links OK" on a note with 10 broken links, Backlinks says
"index not ready", Related notes finds none, Rename says "renamed" and
renames nothing, Pin stores a path ending in `[render]`. All ten reports
confirm it. The older documents knew it for the task toggle only
(`VAULT-FIT.md` F26). PRD 31 fixes reading and PRD 34 writing.

**What it settled about fzf and snacks** ("Decided" 23, condition 3: the
things nobody had run):

| Behaviour | Result | PRD |
|---|---|---|
| Rows staying in place, non-matches dimmed (`--raw`) | works | 22 |
| Cursor to the best match | works; in an unsorted tree it is the first match in tree order, and it needs a guard after a fold | 22 |
| Two-line rows opening, splitting and previewing at the right place | works; the gap needs `--no-gap-line`, and the second line needs its own field to stay out of matching | 21 |
| Rows offered when nothing matches (`zero`) | works | 24 |
| A preview title of the vault's own | works with a previewer subclass; an over-wide title is cut at its START, so it is shortened first | 17 |
| Preview starting below the Frontmatter | works; the reset key must be overridden too | 18 |
| A computed before-and-after preview | works, 1 to 6 ms a row; long lines must be cut around the change | 19 |
| Tabs: swap the list in place, keep the query, change the keys | works, 44 to 80 ms | 28 |
| A gap that differs per tab | does not exist in fzf 0.67 | 21, 28 |
| Returning from the action menu through fzf-lua's resume | refuted: the cursor and the marks are lost. A small float over the open picker keeps them | 25 |
| Hidden location field with tab-delimited cells | works; a row without a line is written `path:0:0:` | 02 |
| Digit menu and one-key yes/no through snacks | work; stray keys must be mapped to nothing | 04, 05 |
| A question asked from an action that keeps the picker open | leaves the picker in Normal mode; pickers ask only from actions that close | 04, 08 |
| The decided keys arriving through tmux | all arrive | 07 |
| The record of every picker before the adapter migration | feasible: 49 of 51 call sites, stable only with unique Note names, a fixed clock and seeded stores | 01 |

**What the evidence changed in the decisions.** Five earlier decisions
did not survive the runs as made, and eleven choices came up while the
PRDs were reconciled. All were settled on 2026-11-28 and are items 24 to
37 of "Decided" above; the PRDs follow them.

| Earlier decision | What the run showed | Now |
|---|---|---|
| 14: four broken-link pickers | the vault pair lists the same 491 links (`links.md` L1, L3) | item 24 |
| 22: `Tag #x` stays a grep | it misses the Tags of 68 notes (`search.md` new finding 1) | item 25 |
| 15: cursor to the best match | in an unsorted tree that is the first match in tree order (`fzfrows.md` R2) | item 36 |
| 19: six yes/no questions; open lists are fuzzy | eight questions; six open lists have nine or fewer options (`select.md` S1) | item 35 |
| 20: Add tag previews the notes that carry the tag | Add tag has no list of tags (`tags.md` T9) | corrected under item 20 |
| 13 with 16: tabs, and two-line rows | fzf has one gap for the whole window (`fzfframe.md` F6) | item 26 |
| 18: the action menu returns to its picker | not through resume (`fzfframe.md` F7) | item 27 |
| 9: `^/` and `^g` stay | `^/` never arrives where a preview is shown; `^g` has two meanings (`keys.md`) | item 28 |

**Defects that are not picker UI.** `CROSS-REFERENCE.md` has all 89 and
says, per defect, which PRD fixes it and which only records it. The ones
that change or lose the text of notes today:

- The tag commands. Remove tag strips text that is not the tag (child
  tags, heading links, URL fragments, colour codes); Rename tag rewrites
  inside other words and links; Add tag breaks inline-list Frontmatter
  (67 notes use it); all three reload open notes with `edit!`
  (`tags.md`). PRD 33 replaces the first two rewrites and PRD 26 Add tag's
  writer.
- `^q` in "Add #tag to" tags every listed note at once: 495 files in the
  test (`tags.md` T8). PRD 08 asks first.
- One kanban move saves the note through the formatter, which rewrote 52
  lines of a note that was not on screen, and it saves the user's
  unsaved edits in that note (`tasks.md` new findings 1, 2). No PRD
  fixes the kanban's writer; it waits for roadmap programs 2b and 2.4.
- Vault repair's fix-all reloads with `edit!`, can edit the valid link
  when a valid and a broken one share a line, and both repair builders
  split table cells (`links.md` L4, new findings 2 to 4). PRD 14 fixes
  these.
- Rename reloads linking notes with `edit!`, and a new name holding `/`
  rewrites the links while the move fails (`notesindex.md` new findings
  2, 3). PRD 26 fixes both for Rename from a row.
- A cancelled block reference still leaves its Block id in the note
  (`select.md` S4). PRD 06 reorders the flow.

## 2. Index of all ideas

**Section 4: fzf 0.67 and fzf-lua: what the current backend can already draw**

| ID | Idea |
|---|---|
| `fzf-1` | Raw mode for tree pickers: matches lit, the rest of the tree dimmed in place |
| `fzf-2` | Two-line rows: a title line and a dimmed context line, with gaps |
| `fzf-3` | A live facet footer: counts of what the CURRENT matches contain |
| `fzf-4` | Focus inspector: a strip that describes the focused note |
| `fzf-5` | Striped rows and full-width row bands (section headers, overdue tint) |
| `fzf-6` | Search scope rotation, with the un-searched fields dimmed |
| `fzf-7` | Mode switches shown in the prompt glyph and the title, with per-mode hint lines |
| `fzf-8` | Neovim-side row decorations on the fzf terminal buffer (extmarks over fzf's output) |
| `fzf-9` | Sticky column titles that never filter away |
| `fzf-10` | Clickable and keyable filter chips in the header/footer |
| `fzf-11` | Act in place: remove handled rows, show a transient footer toast |
| `fzf-12` | Generated key-hint line from the action table (and moved to a footer) |
| `fzf-13` | Ghost text carrying the query language |
| `fzf-14` | Designed empty and zero-match states |
| `fzf-15` | Jump labels for two-keystroke picks |
| `fzf-16` | Frozen columns: status and due stay visible while long text scrolls to the match |
| `fzf-17` | Markdown syntax colour on the matched text in the list |
| `fzf-18` | Visible multi-selection: tinted selected rows and a running selection summary |
| `fzf-19` | Density toggle: collapse/expand multi-line rows in place (needs fzf 0.70) |

**Section 5: snacks.picker**

| ID | Idea |
|---|---|
| `snacks-1` | Structured rows with a flex path, right-edge columns and tag pills |
| `snacks-2` | A note "card" in the preview: metadata header, rendered body, inline images |
| `snacks-3` | Tag tree as a real tree: guides, open/close in place, search keeps ancestors |
| `snacks-4` | Outline in an ivy strip, previewing in the real note window, rows keeping the note's own decorations |
| `snacks-5` | Toggle pills in the title, field filters in the query, sort by fields |
| `snacks-6` | An actions menu on Enter (picker on top of the picker) |
| `snacks-7` | Checkboxes that show the pending result (batch edits) |
| `snacks-8` | Preview the edit as a diff before applying it |
| `snacks-9` | One "open note" picker over several sources, frecency-ranked, de-duplicated |
| `snacks-10` | Two-stage query shown in the prompt; status on the right of the input |
| `snacks-11` | A layout per picker family, and the box DSL for a vault-specific one |
| `snacks-12` | Apply on cursor move, restore on cancel |
| `snacks-13` | Rows drawn as markdown (concealed wikilinks, bold, code) with treesitter |
| `snacks-14` | A picker that stays open as a working panel |
| `snacks-15` | Help overlay, key pills in a footer, flash labels on rows |
| `snacks-16` | Upgrades already reachable through `vim.ui.select` and `vim.ui.input` |
| `snacks-17` | Timeline rows (undo-style) for reviews and note history |
| `snacks-18` | Resume, query history, picker of pickers, pivot chains, scope toggle |
| `snacks-19` | Send the result set to a grouped, persistent list (trouble) |

**Section 6: telescope.nvim, its extensions, and distribution stylings**

| ID | Idea |
|---|---|
| `telescope-1` | Tab strip across sibling pickers (one window, one query, several sources) |
| `telescope-2` | Block ("borderless") styling: coloured title pills, prompt on its own background |
| `telescope-3` | Right-hand meta columns sized from the result set, auto-hidden when empty |
| `telescope-4` | Results grouped under file title rows with a full-width rule |
| `telescope-5` | Preview title as a fact line about the current row |
| `telescope-6` | Cursor-anchored mini picker for "insert something here" flows |
| `telescope-7` | Drill-down with a breadcrumb prompt and a "back" key |
| `telescope-8` | Active filters as pills in the title, plus an in-picker toggle menu |
| `telescope-9` | Picker history: resume any recent vault picker with its query |
| `telescope-10` | "Why is this here" score column |
| `telescope-11` | Filter tokens in the prompt with Tab completion |
| `telescope-12` | Several "insert" verbs per row, not only "open" |
| `telescope-13` | Tree connectors drawn in the rows |
| `telescope-14` | Keymap strip on demand inside the picker |
| `telescope-15` | "Add" pickers ranked by vault usage, already-present items marked |
| `telescope-16` | Mark open, alternate and current notes; dim instead of hide |
| `telescope-17` | Preview as a report card, not only the file |
| `telescope-18` | Layout presets per picker kind and a key that cycles them |

**Section 7: Other pickers (mini.pick, fff.nvim, nvim-deck, namu, television, ...)**

| ID | Idea |
|---|---|
| `others-1` | Keep the ancestors while you filter (hierarchical results) |
| `others-2` | Kind-prefix filters with a live count in the prompt |
| `others-3` | Single-keystroke labels, stable across openings |
| `others-4` | The action menu is itself a picker, filtered by what applies to this row |
| `others-5` | Channel switching inside one picker ("remote control") |
| `others-6` | Variant cycling with the inactive variants advertised in the header |
| `others-7` | A status strip: mode, counts, staleness, contextual key hints |
| `others-8` | In-place Info/Help view instead of a separate cheat sheet |
| `others-9` | Show why a row ranks where it does (score columns + breakdown panel) |
| `others-10` | Rank-based frecency, learned query->note pairs, and showing that it learned |
| `others-11` | Miller columns for hierarchies (tags, folders, MOCs) |
| `others-12` | Edit the result list as a buffer, confirm the plan, apply |
| `others-13` | Preview in the source window; a slim list beside the code |
| `others-14` | Multi-line rows (context lines under the row) |
| `others-15` | Commands with argument slots, filled in the same picker |
| `others-16` | Refine: freeze the matches, start a new query, show the stack |
| `others-17` | Empty results that suggest the other mode, or create the note |
| `others-18` | Declarative columns per picker (row grammar as components) |
| `others-19` | Selection you can see and count (ordered multi-select) |

**Section 8: Selection UIs that are not fuzzy lists**

| ID | Idea |
|---|---|
| `selection-1` | Transient "search composer" (Neogit / magit popup) |
| `selection-2` | In-buffer peek for backlinks (Glance / VS Code peek) |
| `selection-3` | Dropdown breadcrumbs (folder > note > heading) with pick labels |
| `selection-4` | Tabbed "Vault" home panel with counted sections (lazy.nvim / mason.nvim) |
| `selection-5` | Miller columns for the tag hierarchy and folder > note > heading |
| `selection-6` | Labelled, cursor-anchored micro-menus for 2 to 9 choices |
| `selection-7` | Persistent task layer (Hydra / which-key loop) |
| `selection-8` | Form buffer for frontmatter, template parameters and advanced search |
| `selection-9` | Fix menu with a diff preview of the effect (lspsaga code action) |
| `selection-10` | Grouped "Connections" tree with sections and counts (trouble.nvim v3) |
| `selection-11` | Edit-in-place result lists (quicker.nvim / grapple / mini.files) |
| `selection-12` | Context menu with nested submenus and mouse (nvzone/menu + volt) |
| `selection-13` | Calendar date picker with a key grammar, typed dates and a heatmap |
| `selection-14` | Numbered launcher groups that expand at show time (which-key `expand`) |
| `selection-15` | Labels on what is already on screen (flash.nvim matcher + window big letters) |
| `selection-16` | Command palette with visible key and command columns and frecency |
| `selection-17` | A vault-flavoured command line with completion as the chooser (noice + blink) |
| `selection-18` | Sortable table view for tasks and reviews (nui.table / volt table) |

**Section 9: Note-taking, PKM and task plugins**

| ID | Idea |
|---|---|
| `notes-1` | Act on the query as well as the row (create, insert link, yank, pin) with the keys shown |
| `notes-2` | Title-first note rows, with one extra row per alias (the alias row links `[[note/alias]]`) |
| `notes-3` | Backlinks with their surrounding paragraph, expandable, keys listed in the panel |
| `notes-4` | Tasks grouped by status: section rules with counts, a priority stripe, due chips, a progress bar in the title |
| `notes-5` | Rows for things that do not exist yet, named by relative date |
| `notes-6` | Facet drill-down with counts at each step: property → value → notes; tag → hits and back; AND/OR |
| `notes-7` | One list of every link target (note, heading, block), with the current note's targets bare |
| `notes-8` | Counts as columns: link/backlink counts on note rows, count-first tag rows, a sort toggle |
| `notes-9` | A dimmed, searchable tail: body excerpt and frontmatter after the title |
| `notes-10` | A metadata card in the preview, not the raw top of the file |
| `notes-11` | Scope toggles inside the picker (note↔heading, this file↔vault, link depth, links↔mentions) |
| `notes-12` | A block agenda: typed sections in one view, a time grid with a "now" line, humanized deadlines |
| `notes-13` | In-note viewports: a heading with a query renders its live, editable results |
| `notes-14` | One-key menus: press a letter, no fuzzy matching |
| `notes-15` | Auto-hiding columns sized from the result set |
| `notes-16` | Note statistics in rows and footers: words, backlinks, task progress |
| `notes-17` | A calendar that marks days with notes, previews a day and accepts typed dates |
| `notes-18` | A small picker at the cursor, sized to its content, for insert flows |
| `notes-19` | Choose the target window when opening |

**Section 10: Outside Neovim (Emacs, Obsidian, editors, launchers, TUIs)**

| ID | Idea |
|---|---|
| `beyond-1` | Action panel for the focused row, chosen by row type |
| `beyond-2` | Footer key-hint bar that changes with the focused row and the mode |
| `beyond-3` | Export the result list to a persistent, editable, type-aware buffer |
| `beyond-4` | Drill into the HIGHLIGHTED row with a chained query stage |
| `beyond-5` | Navigation stack with breadcrumb chips (and breadcrumb pickers) |
| `beyond-6` | One omnipicker: sources as sections, narrowed by a prefix key |
| `beyond-7` | Annotation columns per row type, right-aligned, with cycling detail levels |
| `beyond-8` | Detail pane as a metadata sheet (and an inspector with stats) |
| `beyond-9` | Search without filtering: keep the structure, dim the misses |
| `beyond-10` | Scope tabs shown in the frame, cycled with one key |
| `beyond-11` | "Become": switch to another picker keeping what was typed |
| `beyond-12` | Field filters inside the query: `%column`, `@key:value`, style dispatch |
| `beyond-13` | Grouped sections with counted headings |
| `beyond-14` | Row density modes: compact, two-line cards, grid |
| `beyond-15` | Empty states that offer to create, and an always-present "create" row |
| `beyond-16` | Recents and pinned above results on empty input; resume past sessions |
| `beyond-17` | Frequency tables / facets with histogram bars |
| `beyond-18` | A switch panel for filters (transient-style infix arguments) |
| `beyond-19` | Parsed tokens highlighted in the input (natural-language dates, tags, priority) |
| `beyond-20` | Quick-select labels and numbers instead of a pointer |

## 3. Audit of the vault's current pickers and selection UIs

Baseline for mapping outside ideas. Read-only survey of `/home/andrew/.config/nvim` on 2026-11-28.

Notation in example rows:
- `{name}` is the Nerd Font glyph `nf-md-name` from `picker_rows.ICONS` / `TASK_ICONS` / `HEADING_ICONS` / `CATEGORY_ICONS`, painted in the role given after a slash where it matters (`{calendar_alert/error}`).
- `SEP` is the U+2002 separator before a file row's location (`picker_rows.SEPARATOR`, picker_rows.lua:30).
- `dim/` means the directory part painted in the `dir` role (`FzfLuaDirPart`, falling back to `Comment`).
- `‹key›TAB` is the hidden key field of a keyed row (hidden by `--with-nth 2..`, picker_rows.lua:446-451). It is not on screen.

Shared chrome of every fzf picker below unless stated (fzf_look.lua:57-62, 69-231):
- an 80% x 80% centred float (fzf_look.lua:170-176);
- two rounded boxes at 120+ editor columns, one fused box below that (`flip_columns = 91`, fzf_look.lua:186-197);
- the picker NAME as the centred box title, a bare `{chevron_right}`-style snacks icon (U+F105, a BMP glyph, fzf_look.lua:21) as the prompt;
- `--input-border=bottom`, no pointer or gutter, info line `matched/total`, `<C-d>`/`<C-u>` page the preview, `<C-j>`/`<C-k>` scroll it a line (plugins/fzf-lua.lua:320-334);
- `ctrl-q = select-all+accept` in every picker (plugins/fzf-lua.lua:332).

`engine.vault_fzf_opts(label, extra)` (engine.lua:661-675) adds `cwd = vault`, `file_icons = true`, `git_icons = false` and runs `fzf_look.titled`. `engine.vault_fzf_actions()` (engine.lua:709-717) is `<CR>` edit, `ctrl-s` split, `ctrl-v` vsplit, `ctrl-t` TAB EDIT.

### Inventory

#### A. fzf-lua pickers built by the vault (`fzf_exec` / `fzf_live`)

"titled" = goes through `fzf_look.titled` (directly or via `vault_fzf_opts`). "speed" = `picker_speed` on the info line. Every row in this section is titled = yes and speed = yes unless the cell says otherwise.

| # | Title | Call (file:line) | Backend | Row kind | Example row, in on-screen order | Preview | Header / key hints | Actions (keys) | Multi | Info-line summary |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `Vault Command` | command_palette.lua:325 | fzf_exec | keyed + `columns()` | `{magnify/accent} Search  Live grep across the vault  <leader>vfs  :VaultSearch` (category glyph+name, desc, keymap in `keymap` role, `:Command` muted when a keymap is shown) | hidden (`preview.hidden`) | `--header "Vault Command Palette  \|  <CR> to execute"` | `<CR>` run | `--no-multi` | `in 14 categories`. Own size 70% x 60%, `row = 0.3` (config.lua:946-949) |
| 2 | `Backlinks to <note>` | backlinks.lua:198 (fallback without lines :188) | fzf_exec | `file_row` | `{arrow_left_bold} SEP dim/Projects/Alpha/Notes.md:12:1: see [[Groove]] for the plan`; `--delimiter : --nth 4..` matches the text only (backlinks.lua:136) | builtin | none | `vault_fzf_actions` | no | `in 3 notes` |
| 3 | `Heading backlinks to <note>#<heading>` | backlinks.lua:244 | fzf_exec | `file_row` | same as 2 | builtin | none | `vault_fzf_actions` | no | `in 2 notes` |
| 4 | `Forward links` | backlinks.lua:325 | fzf_exec | `file_row` + badge | `{arrow_right_bold} {file_question_outline/link_broken} SEP Groove.md:1:1: - see [[Groove]]` (badge = target kind: note/attachment/image/missing) | builtin | none | `vault_fzf_actions` | no | none |
| 5 | `<YYYY-MM-DD>` (calendar day items) | calendar.lua:631 | fzf_exec | `file_row` | `{calendar_alert/error} SEP dim/Log/2026-11-20.md:14:1: Call the bank` | builtin | none | `<CR>` edit, `ctrl-s`, `ctrl-v` (own `open_with`, no `ctrl-t`) | no | `in 2 notes` |
| 6 | `Related notes` | connections.lua:897 | fzf_exec | `file_row` + score badge | `{file_document_outline} 12.4 SEP dim/Projects/Alpha/Spec.md:1:1: shared tag project/alpha \| co-linked` (reasons muted, cut at 80 cols) | NONE | none | `vault_fzf_actions` | no | none (`--no-sort`) |
| 7 | `Footnotes` | footnotes.lua:381 | fzf_exec | keyed + `columns()` | `{comment_quote_outline}  12  [^3]  {check_circle_outline/ok}  2 refs  Smith 2021, p. 4` | none | none | `<CR>` jump to line | no | `1 orphan, 2 missing` (painted warn/error) |
| 8 | `Vault files` | frecency.lua:180 | fzf_exec | `file_row` | `{history} SEP dim/Log/2026-11-27.md` (in frecency DB) / `{file_document_outline} SEP dim/Areas/Health/Sleep.md` | builtin | none | `vault_fzf_actions` | no | `42 in history` |
| 9 | `Recent vault notes` | frecency.lua:200 | fzf_exec | `file_row` | `{fire} SEP dim/Projects/Alpha/Notes.md` | builtin | none | `vault_fzf_actions` | no | none |
| 10 | `Load preset` (graph filter) | graph_filter/presets.lua:95 | fzf_exec | keyed, hand-joined string | `{filter_variant} work-only` | none | none | `<CR>` load, `ctrl-x` delete (no confirm, no hint) | no | none |
| 11 | `Tags include` / `Tags exclude` / `Note types` / `Exclude paths` | graph_filter/sub_filters.lua:33 (via `fzf_multi_select`) | fzf_exec | keyed, hand-joined | `{pound/tag} project/alpha`, `{filter_outline} meeting`, `{folder_outline/dir} Projects` | none | none | `<CR>` returns selection | `--multi` | none |
| 12 | `Link repair (N broken)` | link_repair.lua:286 | fzf_exec | keyed + `columns()` | `{link_off}  12:5  [[Grove]]  {auto_fix} auto-fixable  {lightbulb_outline} Groove, Grove Notes` | none | none | `<CR>` pick a fix (opens `vim.ui.select`) or jump; `ctrl-a` fix all; `ctrl-j` jump | no | `3 auto-fixable` |
| 13 | `Vault repair (N broken, M auto-fixable)` | link_repair.lua:606 | fzf_exec | `file_row` + badge | `{link_off} {auto_fix} auto-fixable SEP dim/Log/2026-11-20.md:8:1: [[Grove]]  {lightbulb_outline} Groove` | builtin | none | `<CR>` open + `zz`; `ctrl-a` auto-fix all (Yes/No `vim.ui.select`); `ctrl-j` open without `zz` | no | `in 5 notes` |
| 14 | `Broken links` (buffer) | linkcheck.lua:289 | fzf_exec | keyed + `columns()` (`buffer_line_rows`, linkcheck.lua:25-43) | `{link_off}  42  [[Grove#Plan]]  heading` | none | none | `<CR>` jump | no | `of 37 links` |
| 15 | `Broken vault links` | linkcheck.lua:475 | fzf_exec | `file_row` | `{link_off} SEP dim/Log/2026-11-20.md:8:1: [[Grove]]  note` | builtin | none | `vault_fzf_actions` | no | `in 5 notes` (plus a `notify` "found N broken link(s) out of M" first) |
| 16 | `Orphan notes` | linkcheck.lua:516 | fzf_exec | `file_row` | `{file_document_outline} SEP dim/Inbox/Untitled.md` | builtin | none | `vault_fzf_actions` | no | `of 205 notes` |
| 17 | `Dead URLs` (buffer) | linkcheck.lua:559 | fzf_exec | keyed + `columns()` | `{link_off}  17  https://example.org/x  HTTP 404` | none | none | `<CR>` jump | no | `of 12 URLs` |
| 18 | `Dead URLs` (vault; same title as 17) | linkcheck.lua:638 | fzf_exec | `file_row` | `{link_off} SEP dim/Library/Paper.md:3:1: https://example.org/x  HTTP 404` | builtin | none | `vault_fzf_actions` | no | `in 2 notes` |
| 19 | `Daily logs` | navigate.lua:266 | fzf_exec | `file_row` + `columns()` badge | `{calendar_outline} 2026-11-28  Sat SEP dim/Log/2026-11-28.md` | builtin | none | `vault_fzf_actions` | no | none |
| 20 | `Weekly reviews` | navigate.lua:302 | fzf_exec | `file_row` + badge | `{calendar_week} 2026-11-23 SEP dim/Log/2026-11-23 Weekly Review.md` [INFERENCE: file name] | builtin | none | `<CR>`, `ctrl-s`, `ctrl-v` (fzf-lua file actions, no `ctrl-t`) | no | none |
| 21 | `All reviews` | navigate.lua:483 | fzf_exec | hand-built group header rows + `file_row` | header `{calendar_month} Monthly review` (title role, selectable, opens nothing); row `{calendar_month/muted} 2026-11-01 SEP dim/Log/2026-11 Review.md` | builtin | none | `<CR>`, `ctrl-s`, `ctrl-v` via `path_map` (navigate.lua:21-37) | no | `3 weekly · 1 monthly` |
| 22 | `Outline` | outline.lua:74 | fzf_exec | `file_row` with the location hidden (`--with-nth 1,5..`) | `  {format_header_2/heading2} Plan                14` (indent 2 per level, heading in level colour, line number right-aligned muted) | builtin | none | `<CR>` jump + `zz` | `--no-multi` | none |
| 23 | `Projects` | pickers.lua:257 | fzf_exec | `file_row` + name badge | `{briefcase_outline} Alpha SEP dim/Projects/Alpha/Dashboard.md` | builtin | none | `vault_fzf_actions` | no | none |
| 24 | `Pinned notes` | pins.lua:97 | fzf_exec | `file_row` | `{pin} SEP dim/Areas/Health/Sleep.md` | builtin | none | `vault_fzf_actions` (no unpin) | no | none |
| 25 | `Rename tag` | rename.lua:561 | fzf_exec | keyed via `tags.tag_rows` | `{pound/tag} project/alpha   12` | none | none | `<CR>` then `engine.input` "Rename #x to: #" | no | none |
| 26 | `Saved searches` | saved_searches.lua:193 | fzf_exec | keyed, glyph + `columns()` | `{content_save_outline} Open tasks   All   - \[ \]` / `{text_search} Overdue tasks  All  task-todo:"" task-due:<today` | none | none | `<CR>` run | no | none |
| 27 | `Delete saved search` | saved_searches.lua:244 | fzf_exec | same as 26 | `{delete_outline/error} Open tasks   All   - \[ \]` | none | none | `<CR>` delete (no confirm) | no | none |
| 28 | `Search history` | search_history.lua:131 | fzf_exec | keyed, hand-joined | `{text_search} task-due:<7d tag:project` / `{magnify} Groove` | none | none | `<CR>` re-run; `ctrl-d` delete (no confirm, no hint) | no | none (`--no-sort`, frecency order) |
| 29 | `Advanced live search` | search/live.lua:85 | fzf_live | `file_row` via `advanced.display_rows` (advanced.lua:65-87); group headers from `search_group.header_row` | `{magnify} SEP dim/Projects/Alpha/Notes.md:12:3: Groove plan`; metadata hit `{file_document_outline} SEP dim/People/Heuze.md`; header `{icon} Projects  (12)` | builtin | `--header` = `SEARCH_HEADER`, 2 lines, ends "Ctrl-/ full help  Ctrl-g graph" (advanced.lua:54-57) | `<CR>` open (skips headers), `ctrl-s`, `ctrl-v`, `ctrl-t` tab, `ctrl-/` help. NO `ctrl-g` | no | `23 matches in 9 files` from `stats.summary`, live record; `{alert_outline/warn} results truncated` |
| 30 | `Search in graph nodes` | search/live.lua:222 | fzf_live | same as 29 | same as 29 | builtin | none | NONE passed (see Divergences D2) | no | stats summary |
| 31 | `Vault: advanced search` | search/advanced.lua:527 | fzf_exec | same as 29 | same as 29 | builtin only when `needs_previewer` | `SEARCH_HEADER` | `vault_fzf_actions` + `ctrl-/` help + `ctrl-g` graph (when `config.graph.search_to_graph`) | no | stats summary; empty result notifies `no matches (14ms)` |
| 32 | `Tag tree` | tags.lua:164 | fzf_exec | keyed (key = full tag) via `tag_tree.flatten` (tag_tree.lua:90-147) | `{chevron_down/muted} project  (3/12)` then `  {pound/tag} alpha  (5)` | none | `--header "  {chevron_down}/{chevron_right} = has children  (direct/total)  Enter = search tag"` | `<CR>` search tag (no collapse key) | no | `12 top-level` (`--no-sort`) |
| 33 | `Vault tags` | tags.lua:197 | fzf_exec | keyed via `tag_rows` (tags.lua:82-104) | `{pound/<category colour>} project/alpha   12` | none | none | `<CR>` search tag | no | none |
| 34 | `Add #<tag> to` | tags.lua:249 | fzf_exec | `file_row` | `{file_document_outline} SEP dim/Areas/Health/Sleep.md` | NONE | none | `<CR>` writes the tag into every selected note | `--multi` | `4 already tagged` |
| 35 | `Remove tag` | tags.lua:400 | fzf_exec | keyed via `tag_rows` | `{delete_outline/error} project/alpha   12` | none | none | `<CR>` removes the tag vault-wide, no confirm | no | none |
| 36 | `Overdue Tasks` | task_notify.lua:168 | fzf_exec | `file_row` via `tasks.file_rows` | `{checkbox_blank_outline} {calendar_alert/error} 12d {flag/error} 1 SEP dim/Projects/Alpha/Notes.md:14:1: Call the bank` | builtin | `--header "3 overdue tasks"` | `<CR>` open at line only | no | `oldest 12d` (`--no-sort`) |
| 37 | `Vault tasks [ ]` / `[/]` / ... / `Vault tasks (all)` | tasks.lua:369 | fzf_exec | `file_row` via `tasks.file_rows` (tasks.lua:229-256) | `{checkbox_blank_outline} {flag/error} 1 {calendar_clock/info} 2026-12-01 SEP dim/Projects/Alpha/Notes.md:14:1: Call the bank` (finished tasks' text muted) | builtin | none | NONE passed (see D2) | no | `in 7 notes` or, for all, `in 7 notes  {checkbox_blank_outline} 12  {progress_clock} 3` |
| 38 | `Auto-link vault (N mentions)` / `Unlinked mentions (<name>)` / `Vault unlinked mentions (N)` | unlinked/ui.lua:156 (labels unlinked.lua:138,174,189) | fzf_exec | `file_row` | `{link_variant_off} SEP dim/Log/2026-11-20.md:8:14: met with Groove about the plan` (mention in accent) | builtin | none | `<CR>` open at line:col; `ctrl-w` wrap selected in `[[ ]]`; `ctrl-a` wrap all (when `all_results`) | only Auto-link vault | `in 9 notes` (`--no-sort`, `--nth 4..`) |
| 39 | `Auto-link buffer (N mentions)` | unlinked/ui.lua:209 | fzf_exec | keyed + `columns()` | `{link_variant_off}  12  met with Groove about  {link_variant} [[Groove]]` (target muted) | none | none | `<CR>` jump; `ctrl-w` wrap selected; `ctrl-a` wrap all | `--multi` | none |

#### B. fzf-lua BUILT-IN pickers the vault opens (fzf-lua's own row format)

Rows are fzf-lua's grep/files rows: a devicon for `.md` (`file_icons = true`), `path:line:col: text` coloured by fzf-lua, not `picker_rows`. Actions are the global `actions.files`: `ctrl-t` sends to Trouble, `ctrl-q` to quickfix (plugins/fzf-lua.lua:341-347). Preview: fzf-lua's builtin.

| Title | Call | Backend | titled | speed |
|---|---|---|---|---|
| `Vault search` | search.lua:33; again search_history.lua:162 | `live_grep` | yes | yes (`picker_speed_builtin.timed`) |
| `Vault notes` | search.lua:38 | `live_grep` | yes | yes |
| `Vault [<scope>]` | search.lua:66 | `live_grep` | yes | yes |
| `Vault type [<type>]` | search.lua:80 | `grep` | yes | yes |
| `Saved [<name>]` / `Saved [<name> \| <scope>]` | saved_searches.lua:114,121,126 | `grep` / `live_grep` | yes | yes |
| `Vault advanced` (index-not-ready fallback) | search/advanced.lua:431 | `grep` | yes | yes |
| `Tag #<tag>` | tags.lua:131 | `grep` | yes (but `vault_fzf_opts`, so search exclusions are NOT applied) | NO |
| folder from a breadcrumb | breadcrumbs.lua:55 | `files({cwd})` | NO (fzf-lua's own `Files` title [INFERENCE: default-title profile]) | NO |

#### C. `vim.ui.select` menus (snacks `select` source)

Look (snacks/picker/config/layouts.lua:144-161, snacks/picker/select.lua:18-46, format.lua:338-366): a centred box 50% wide (min 80, max 100 columns), list height fitted to the items, input line with a bottom rule, no preview, the prompt as title with trailing spaces and colons stripped, each item prefixed by its index (`1.`, `2.` in `SnacksPickerIdx`). A `format_item` string is drawn in one colour, so glyphs in it are NOT painted. One `<Esc>` cancels (plugins/snacks.lua:176-185). Colours from `snacks_look.apply_colours` (Telescope groups).

| Title (prompt) | Call | Items as shown |
|---|---|---|
| `New vault note` (the template picker) | init.lua:47 | `3. Meeting  --  Meeting note with attendees` (plus a `--- User Templates ---` separator item, config.lua:164) |
| `Edit template` | init.lua:432 | bare names |
| `Switch vault` | engine.lua:380 | bare names |
| `Select project` | pickers.lua:83, 132 | `{briefcase_outline} Alpha {history}` (sticky project first); `{circle_small} None (General Meeting)` |
| `Select area` / `Select domain` | pickers.lua:174, 201 | `{folder_outline} Health` / `{sitemap_outline} Research` |
| `Sticky project` | pickers.lua:299 | `Keep`, `Pick new`, `Clear` |
| `Search scope` / `Note type` | search.lua:42, 70 | bare labels |
| `Search history` (`<C-r>` in the advanced prompt) | search/prompt.lua:96 | `{text_search} task-due:<7d` |
| `Date field` / `Link depth` (graph filter) | graph_filter/sub_filters.lua:174, 209 | `{calendar_outline} modified`, `{link_variant} 2` |
| `Choose fix for Broken link: [[x]]` / `Choose heading fix` | link_repair.lua:306, 326 | `{lightbulb_outline} [[Groove]] (moved)`, `{lightbulb_outline} #Plan (dist=2)` |
| `Auto-fix N broken link(s) across M file(s)? (not undoable)` | link_repair.lua:500 | `Yes`, `No` |
| `Fix broken link` | linkdiag.lua:568 | action titles, no glyph |
| `'<name>' does not exist` | graph.lua:138 | `Create note`, `Cancel` |
| `<date>` (calendar day) | calendar.lua:683, 699 | `Show items (due: 2, scheduled: 1)`, `Create daily log` / `Open daily log` |
| `No daily log for <date>` | navigate.lua:84 | `Create daily log`, `Cancel` |
| `<rel>.md already exists` | engine_file_io.lua:177 | `Open existing`, `Overwrite`, `Cancel` |
| `Insert block reference in` | blockid.lua:140 | every note's relative stem, no glyph, no preview |
| `Insert fragment` | fragments.lua:258 | `name  —  desc` (em dash, unlike the template picker's `--`) |
| `Export format` | export.lua:396 | bare formats |
| user-template option prompts | user_templates.lua:397 | bare options |
| frontmatter editor: cycle values / list actions / remove item / delete confirm / create frontmatter | frontmatter_editor/editors.lua:46, 129, 147, 290; frontmatter_editor.lua:240 | `Add item`, `Remove item`, `Replace all`, `Clear`, `Cancel`; `Yes`/`No` |
| sidebar meta delete confirm | sidebar_meta.lua:330 | `Yes`, `No` |
| rename confirm | rename.lua:362 | `Yes`, `No` |

#### D. Text inputs

| Kind | Where |
|---|---|
| snacks `input` (`vim.ui.input`, directly or via `engine.input`) | tags.lua:215 `Tag to add: `; graph_filter/presets.lua:123 `Preset name: `; task_filter_keymaps.lua:23 filter clauses; init.lua:587-626 meta field/value, :595-613 `VaultMeta*`; rename.lua:321, 418, 546, 568; saved_searches.lua:264; extract.lua:27; autofile.lua:114 (`Move to x? (y/n): ` typed as text); frontmatter_editor/editors.lua:68, 136, 157, 196, 236, 255; user_templates.lua:406 |
| vault float `ui.create_float_input` (rounded, centred, 60 wide, title only, `<CR>` submit, `q`/`<Esc>` cancel in Normal mode) | capture.lua:12 (3 lines, markdown), quicktask.lua:54 `Quick Task`, graph_filter/sub_filters.lua:157 (date range, search expression) |
| own float with footer key hints | search/prompt.lua:30 ` Advanced Search `, footer `field:value ... │ Ctrl-/ help │ Ctrl-r history`, `<Tab>` completion |

### Divergences

Each entry: what differs, both sides with file:line. The most consequential first.

**D1. Two file-row grammars for search results.** Advanced search rows go through `picker_rows.file_row` with `{magnify}`/`{file_document_outline}` and the dimmed directory (advanced.lua:65-87). Every plain grep the vault opens (Vault search, Vault notes, scoped, type, Saved [...], Tag #...) uses fzf-lua's own row with a devicon (search.lua:33-80, saved_searches.lua:114-126, tags.lua:131). The user's default search key `<leader>vfs` lands on the first kind, `:VaultSearchNotes`/history replay on the second.

**D2. Pickers with no actions at all.** `tasks.lua:369-377` (`Vault tasks ...`) and `search/live.lua:222-238` (`Search in graph nodes`) pass no `actions`. `fzf_exec`/`fzf_live` normalise against `setup_opts.defaults` only (fzf-lua config.lua:211-220), which here holds just `prompt`/`cwd_prompt` (fzf_look.lua:136-139); the provider `actions.files` reach only built-in providers through `_actions` (fzf-lua defaults.lua:558). fzf-lua then fills `enter` with `dummy_abort` (fzf-lua core.lua:339-345). [INFERENCE from the source, not run: `<CR>` closes these pickers without opening the task or note.] The tags/tasks spec checks only row parsing for this picker (tests/vault_picker_rows_tags_tasks_spec.lua:156-174), while the overdue picker's action is exercised (:176-183).

**D3. The same action on different keys.**
- Open in a tab: `ctrl-t` = tab edit in `vault_fzf_actions` (engine.lua:715) and the advanced live picker (search/live.lua:158); `ctrl-t` = send to Trouble in every built-in grep (plugins/fzf-lua.lua:345); absent in the calendar picker (calendar.lua:635-639), Weekly reviews (navigate.lua:305-309), All reviews (navigate.lua:32-36), Overdue (task_notify.lua:170-182), unlinked (unlinked/ui.lua:133-155).
- Delete an entry: `ctrl-x` in Load preset (presets.lua:108); `ctrl-d` in Search history (search_history.lua:155); a separate `Delete saved search` picker on `<CR>` (saved_searches.lua:244); `dd` with a Yes/No confirm in the sidebar meta panel (sidebar_meta.lua:322-333) and the frontmatter editor (frontmatter_editor.lua:360, editors.lua:290).
- Jump without centring: `ctrl-j` in both link repair pickers (link_repair.lua:360, :618). In the vault repair picker the builtin previewer is on, and the global `<C-j>` is a Neovim-window mapping to `preview-down` (plugins/fzf-lua.lua:324). fzf_look.lua's own comment says such a mapping "swallows the key before fzf sees it" for `<C-d>`. [INFERENCE: `ctrl-j` never reaches the vault repair action.]
- Apply to all: `ctrl-a` in link repair (link_repair.lua:342, :615) and auto-link (unlinked/ui.lua:150, :224); elsewhere `ctrl-q` = `select-all+accept` runs the DEFAULT action on every row (plugins/fzf-lua.lua:332). `ctrl-a`/`ctrl-w` also take fzf's line-editing keys (beginning-of-line, backward-kill-word) in those pickers.
- `ctrl-d`: Search history's delete wins over the global `ctrl-d:preview-page-down`, because action binds are appended after keymap binds (fzf-lua core.lua:637, 649-651). So `ctrl-d` means "page the preview" in 30+ pickers and "delete" in one.
- Insert a link: no picker inserts `[[note]]` at the cursor. The only link-writing keys are `ctrl-w`/`ctrl-a` (wrap a mention) in the unlinked pickers.
- Split keys: `ctrl-s`/`ctrl-v` in pickers vs `o`/`v` in the sidebar backlinks panel (sidebar_backlinks.lua:189, :206).

**D4. Key hints: shown in four pickers, and once wrong.**
- Shown: the command palette (only `<CR> to execute`, command_palette.lua:334), Tag tree (glyph legend and `Enter = search tag`, tags.lua:167-172), Overdue (a count, not keys, task_notify.lua:164), and the advanced pickers (`SEARCH_HEADER`, advanced.lua:54-57).
- Not shown: every extra key: `ctrl-x` (presets), `ctrl-d` (history), `ctrl-a`/`ctrl-j` (repair), `ctrl-w`/`ctrl-a` (unlinked), `ctrl-s`/`ctrl-v`/`ctrl-t` everywhere.
- Wrong: `SEARCH_HEADER` advertises `Ctrl-g graph` in the live picker, which binds no `ctrl-g` (search/live.lua:145-159; only advanced.lua:471 binds it).
- The non-picker UIs each have their own scheme: a hint line in the buffer (graph.lua:94, frontmatter_editor.lua:83, sidebar_meta.lua:248, graph_filter.lua:378, stats.lua:451), a `?` that prints help through `notify.info_lines` (sidebar.lua:293-311) or a help float (graph.lua:261), a legend (calendar.lua:400-407), which-key only (kanban/timeline `f` group, task_filter_keymaps.lua:41-44), or a float footer (search/prompt.lua:40-48). The calendar's keys have no `desc` at all (calendar.lua:714-739), so which-key cannot name them either.

**D5. Counts in four places and five formats.**
- In the TITLE: `Link repair (N broken)` (link_repair.lua:286), `Vault repair (N broken, M auto-fixable)` (:607), `Auto-link buffer (N mentions)` (unlinked/ui.lua:209), `Auto-link vault (N mentions)` and `Vault unlinked mentions (N)` (unlinked.lua:138, :189). This repeats fzf's own `matched/total`, and goes stale once the user filters.
- In the HEADER: `3 overdue tasks` (task_notify.lua:164), again a copy of the total.
- On the INFO line: `in N notes`. The same expression is written six times: backlinks.lua:141-144, linkcheck.lua:300-303, calendar.lua:630, link_repair.lua:608, unlinked/ui.lua:161, tasks.lua:308.
- In ROWS: `2 refs` (footnotes.lua:357), `(3/12)` (tag_tree.lua:122-127), a bare right-aligned `12` for the same tag count (tags.lua:97), group headers `(12)` (search_group.lua:195), kanban `TODO (5)` (task_kanban.lua:115), sidebar `3 backlinks to "X"` (sidebar_backlinks.lua:93-96), graph `4 backlinks (1 unresolved)` (graph/render.lua:282-291), stats with thousands separators (stats.lua:207-220).
- Separators: All reviews joins with `" · "` (navigate.lua:487) inside picker_speed's `"  ·  "` (picker_speed.lua:26). Timings: `14ms` / `1.2s` (picker_speed.lua:46-51) vs `Computed in 12.3ms` (stats.lua:451) vs `no matches (14ms)` in a notification (advanced.lua:463).

**D6. Date formats.**
- ISO `2026-11-28` plus weekday `Sat` in Daily logs (navigate.lua:252-255).
- ISO alone: Weekly reviews (navigate.lua:289), task due badges (tasks.lua:216), kanban cards (task_kanban.lua:180), and the calendar picker's TITLE (calendar.lua:631).
- `12d` (days overdue) in Overdue (task_notify.lua:152).
- `Nov 28` (`%b %d`, date_utils.lua:330-335) and `[OVERDUE 3d]` / `[TODAY]` in the timeline (task_timeline.lua:145-195).
- The date FILTER of the graph is typed as text (`7d`, `this-week`, `YYYY-MM-DD..YYYY-MM-DD`; graph_filter/sub_filters.lua:183) while the task filter takes clauses through `vim.ui.input`.

**D7. One meaning, several glyphs and colours.**
- "Due later": `{calendar_clock}` in `info` in the task picker (tasks.lua:204-218), which is the glyph the calendar picker gives to SCHEDULED items (calendar.lua:604). The calendar picker draws a FUTURE due date with `{calendar_today}` in `warn`, "due today" (calendar.lua:598-602).
- Recent: Vault files marks frecency-tracked notes `{history}` (frecency.lua:175); Recent vault notes marks the same notes `{fire}` (frecency.lua:197).
- Expand/collapse: nf-md chevrons in the fzf tag tree (tag_tree.lua:116), `▸`/`▾` (U+25B8/25BE) in the sidebar tag panel (sidebar_tags.lua:45), `▶`/`▼` in the task hierarchy (task_hierarchy.lua:251).
- Task state: `TASK_ICONS` glyphs in pickers (picker_rows.lua:106-113) vs `[x]` text in the timeline and hierarchy (task_utils.lua:72-78).
- Priority: `{flag} 1` in pickers (tasks.lua:190-201), `P1` in kanban (task_kanban.lua:177), `(P1)` in the timeline (task_utils.lua:111).
- Overdue colour: role `error` = `DiagnosticError` in pickers (picker_rows.lua:181) vs `VaultKanbanOverdue`, `VaultTimelineOverdue`, `VaultCalendarDeadline`, each with its own palette entry (colors.lua:456, 465, 473).
- Tag colour: category highlight or `VaultTag` in pickers (tag_tree.lua:20-23) vs `VaultSidebarTag` in the sidebar (sidebar_tags.lua:69) vs `VaultSidebarTag` again in sidebar meta.

**D8. `vim.ui.select` where a sibling uses fzf, or the reverse.**
- Search history: fzf picker with re-run and delete (search_history.lua:131) vs `vim.ui.select` on `<C-r>` in the advanced prompt (search/prompt.lua:96).
- Projects: fzf `Projects` with preview (pickers.lua:257) vs `vim.ui.select` `Select project` (pickers.lua:83, 132).
- Graph filter: tags, note types and paths in fzf multi-select (sub_filters.lua:33), date field and depth in `vim.ui.select` (:174, :209), toggles in a numbered float (:259), the menu itself in a numbered float (graph_filter.lua:383).
- Note type: an fzf multi-select in the graph filter (sub_filters.lua:145) vs `vim.ui.select` in `search_by_type` (search.lua:70).
- A note list: fzf with preview everywhere else, but `Insert block reference in` lists EVERY note in `vim.ui.select` with no glyph and no preview (blockid.lua:140).
- Templates: the template picker is `vim.ui.select` with `name  --  desc` (init.lua:47-55); fragments use `name  —  desc` (fragments.lua:262-264).
- Link repair opens a `vim.ui.select` from inside an fzf action (link_repair.lua:306, 326).
- Glyphs in `format_item` (pickers.lua:24-41, sub_filters.lua:176, 211, link_repair.lua:308, 328, prompt.lua:100) come out uncoloured and after snacks' `1.` index, whereas in fzf rows they are painted by role.

**D9. Previews present or missing for the same kind of row.**
- File rows WITHOUT a preview: `Related notes` (connections.lua:897-903) and `Add #tag to` (tags.lua:249-252).
- Buffer-line pickers all lack a preview: Footnotes, Broken links, Dead URLs (buffer), Link repair, Auto-link buffer (keyed rows; footnotes.lua:381, linkcheck.lua:289, :559, link_repair.lua:286, unlinked/ui.lua:209). Outline proves a buffer row can be a `file_row` on `bufname` with a preview (outline.lua:60-76).
- Tag pickers (Vault tags, Tag tree, Rename/Remove tag) show no preview of which notes carry the tag.
- Advanced search shows a preview only when `needs_previewer` (advanced.lua:523-525).

**D10. Destructive actions: confirm or not.**
- Confirmed: rename (rename.lua:362), vault auto-fix (link_repair.lua:500), frontmatter field delete (editors.lua:290, sidebar_meta.lua:330).
- Not confirmed: `Remove tag` (vault-wide file writes on `<CR>`, tags.lua:400-420), `Add #tag to` (writes to every selected note), preset delete `ctrl-x`, history delete `ctrl-d`, saved-search delete, buffer `ctrl-a` fix-all and wrap-all.
- Confirm UI varies: `Yes`/`No` in `vim.ui.select` vs `engine.select`, `(y/n)` typed into an input (autofile.lua:114), `Create note`/`Cancel` (graph.lua:138), `Create daily log`/`Cancel` (navigate.lua:84). ARCHITECTURE D26 counts five Yes/No copies.

**D11. Row order inside the row grammar.** All rows start with a glyph, but what follows differs:
- file rows: `glyph [badges] SEP path[:l:c:] text`;
- Outline: `indent glyph heading … lnum`, line number at the END (outline.lua:68-69);
- keyed buffer rows: `glyph lnum label status…`, line number SECOND (linkcheck.lua:32-35, footnotes.lua:352-360, link_repair.lua:262-268 as `12:5`, unlinked/ui.lua:184-188);
- the sidebar: `L12: ctx` (sidebar_backlinks.lua:120);
- Projects and Daily logs repeat the name or date as a badge BEFORE the path that already contains it (pickers.lua:252, navigate.lua:261);
- Related notes puts the score before the path and the reasons after it (connections.lua:858-868);
- the command palette has no lone glyph cell: glyph and category name share column 1 (command_palette.lua:242-248).

**D12. Hand-joined rows next to `columns()`.** Presets (presets.lua:84), graph sub-filters (sub_filters.lua:31), search history (search_history.lua:121), the tag tree (tag_tree.lua:129-130, its own two-space joins and `string.rep("  ", depth)`), All reviews headers (navigate.lua:467-470) and `search_group.header_row` (search_group.lua:37-39) build strings by hand; everything else aligns through `rows.columns`. All still paint through `picker_rows.paint`; none emits raw ANSI.

**D13. Two group-header conventions inside fzf lists.** `search_group.header_row`: a `\x01\x01` prefix that actions recognise and skip, the bucket in `title` and a muted `(N)` (search_group.lua:17, 37, 195, 214-221). All reviews: no prefix, no count, the header in `title` after the glyph, skipped only because `path_map` lacks it (navigate.lua:457-470). In both, headers are matched, counted in `matched/total` and selectable.

**D14. Truncation.**
- `rows.truncate` (display width, `…`) at 80 (connections.lua:867), 60 (footnotes.lua:351; link_repair.lua:206) and 80 (task_notify.lua:148).
- Task picker text is never cut (tasks.lua:361). Backlink line text is never cut (backlinks.lua:126).
- The sidebar cuts by BYTES with `sub()` and `#` (sidebar_backlinks.lua:117-118, sidebar_meta.lua:115-116, 221-222), which can split a UTF-8 character.
- Kanban, timeline and graph use their own truncators (task_kanban.lua:171, task_utils.lua:122-123, graph/render.lua:170).

**D15. Titles.**
- Case: Title Case `Vault Command`, `Overdue Tasks` vs sentence case everywhere else. Floats are Title Case (`Vault Calendar`, `Task Timeline`, `Graph Filters`, `Toggle Filters`, `Vault Statistics`).
- Prefixes: `Vault: advanced search` (advanced.lua:513) vs `Advanced live search` (live.lua:143) vs `Vault advanced` (advanced.lua:430) for the same feature.
- Brackets: `Vault [scope]`, `Vault type [x]`, `Saved [name | scope]`, `Vault tasks [ ]`. That last one is the checkbox mark itself, and the glossary avoids "status" for it (CONTEXT.md:183-185).
- The calendar picker's title is a bare date (calendar.lua:631). Two pickers share `Dead URLs` (linkcheck.lua:559, :638).
- Title colour: pickers use the telescope profile's title groups; vault floats leave `title` unhighlighted (ui.lua:133-143) [INFERENCE: `FloatTitle`], except the edit float (`Function`, preview/edit_float.lua:59), the footnote float (`VaultFootnoteRef`, footnotes.lua:693) and the preview float (breadcrumb chunks, preview.lua:375-419).

**D16. Sizes of small choices.**
- 80% x 80% for the 2-to-10-row fzf pickers: Load preset (presets.lua:95), Note types (sub_filters.lua:145), Exclude paths (sub_filters.lua:228), Saved searches (5 seeded entries, saved_searches.lua:20-54), Pinned notes ("one pin, ever", IMPLEMENTATION-ROADMAP.md:199), Projects.
- The palette alone has its own size, 70% x 60% (config.lua:946-949).
- `vim.ui.select` menus are fitted to their items (snacks select.lua:42-46), so a 2-item `Yes`/`No` is small but a 5-item preset list is a full-screen fzf.

**D17. Empty state.**
- Every vault fzf picker refuses to open on zero rows and sends a notification instead, worded each time: `no pinned notes`, `no saved searches`, `no recent notes in frecency database`, `no files found`, `no matching tasks found`, `all 37 links OK`, `no matches (14ms)`.
- Exceptions: live pickers open empty (search/live.lua:86-88). The graph draws `(no connections)` inside its float (graph/render.lua:265-271). The sidebar draws `(no backlinks found)` (sidebar_backlinks.lua:101-104). The kanban refuses with `no tasks found` (task_kanban.lua:571-573).
- Some pickers first send an extra "scanning…" and a "found N …" notification and then open (linkcheck.lua:440, 473, 509, 573; unlinked.lua:134, 161, 185).

**D18. "Create new" offers.**
- Only outside pickers: graph unresolved link (graph.lua:138), missing daily log (navigate.lua:84), the calendar day menu (calendar.lua:683), `write_note` on an existing file (engine_file_io.lua:177), missing frontmatter (frontmatter_editor.lua:240).
- No fzf picker offers "create a note named <query>" when nothing matches, nor a "new" row.

**D19. Search exclusions and timing.** `Tag #x` uses `vault_fzf_opts` (no `file_ignore_patterns` from search_exclude) and is not timed (tags.lua:131), unlike every other search-like grep (search.lua, saved_searches.lua).

**D20. Three text-input UIs and three prompt glyph habits.**
- The input UIs: snacks `input`, `ui.create_float_input`, and the advanced prompt's own float (section D of the Inventory).
- Prompt text: fzf pickers show the shared icon; snacks select shows the prompt as a title; snacks input shows prompts that end in `: ` or `: #` (`Rename #x to: #`).

### Non-picker UIs

| UI | Window | Border / title | How keys are discovered | Highlight groups | Shares with `picker_rows`? |
|---|---|---|---|---|---|
| Sidebar (backlinks / tags / meta panels) | `topleft`/`botright vsplit`, width 40, `winfixwidth` (sidebar.lua:101-111, config.lua:741) | no border, no title; an in-buffer tab bar ` Backlinks \| Tags \| Meta ` over a `─` rule (sidebar.lua:165-196) | `?` prints a key list through `notify.info_lines` (sidebar.lua:293-311); the meta panel has a hint line `[Enter] edit  [a] add field  [dd] delete` (sidebar_meta.lua:248); keys carry `desc` | own `VaultSidebar*` set with palette entries (colors.lua:497-509) | Nothing. Own glyphs `▸`/`▾`, `L12:` line prefixes, byte-based truncation. Open keys `<CR>`/`o`/`v`. Slated for deletion (IMPLEMENTATION-ROADMAP.md:191) |
| Calendar | `ui.create_float_display`, 34 x 18, centred (calendar.lua:488-494) | rounded, ` Vault Calendar ` | legend line ` *today  *log  *due  *sched  *log+due` (calendar.lua:400-407); keys `h/l` month, `H/L` year, `j/k` week, `<CR>` day, no `desc` (calendar.lua:714-739) | `VaultCalendar*` (colors.lua:453-461) | Only its day picker (Inventory 5) uses `file_row` and `ICONS.overdue/due_today/scheduled/day` |
| Task kanban | `ui.create_float_display`, width `min(columns - 4, 160)`, height fits (task_kanban.lua:577-591) | rounded, `Kanban` or `Kanban · <filter>` (task_filter.lua:228-231) | which-key only: `h/j/k/l`, `<CR>`, `m`/`M` move, `q`, `f…` filter group (task_kanban.lua:628-756; task_filter_keymaps.lua:20-45) | `VaultKanban*` (colors.lua:464-470) | Nothing. Cards are 3 lines: text / `P1 │ 2026-12-01` / blank (task_kanban.lua:170-186) |
| Task timeline | `ui.create_float_display`, height fits (task_timeline.lua:467-473) | rounded, `Task Timeline · <filter>`, plus an in-buffer header `  Task Timeline  [Nov 14 .. Dec 12]` | which-key: `h/l`, `H/L`, `w/W`, `d`, `t`, `<CR>`, `f…` (task_timeline.lua:348-395) | `VaultTimeline*` (colors.lua:473-481) | Nothing. Rows are `    [ ] text  (P1)` from `task_utils.format_task_line` |
| Task hierarchy | `ui.create_float_display` (task_hierarchy.lua:436-440) | rounded, `Task Hierarchy` | none shown; `<CR>`, `<Tab>`, `zo/zc/zR/zM` (task_hierarchy.lua:499-545) | `VaultHierarchy*` (colors.lua:484-487) | Nothing. `▶`/`▼`, `[3/5 60%]` |
| Local graph | `ui.create_float_display`, 80% wide, height fits up to 80% (graph.lua:67-106) | rounded, `Local Graph: <note>` | in-buffer hint line `[f] filter  [u] unresolved  [+/-] depth  [r] reset  [p] presets  [s] search  [?] help` (graph.lua:94); `?` opens a 50-wide `Graph Help` float (graph_filter/help.lua:40-46) | `VaultGraph*`; the divider links `FloatBorder` (colors.lua:490-494) | Nothing. Two columns `Backlinks │ Forward Links`, unresolved names prefixed `? ` (graph/render.lua:116-139). Slated for deletion (roadmap :190) |
| Graph filter menu / toggles | `ui.create_float_display`, 60 x n and 45 x 4 (graph_filter.lua:383-389, sub_filters.lua:259-265) | rounded, `Graph Filters` / `Toggle Filters` | numbered rows `[1] Tags include: …` and `[r] Reset all  [a] Apply & close  [q] Cancel` in the buffer | none (plain text) | Its sub-pickers are fzf (Inventory 10, 11) |
| Frontmatter editor | own `nvim_open_win`, width ≥ 46 fitted to content (frontmatter_editor.lua:142-170, 308-318) | rounded, ` Frontmatter ` | in-buffer hint `[Enter/l]edit  [a]dd  [dd]elete  [Tab]next  [q]uit` (frontmatter_editor.lua:83); current field marked by a `>` virtual text (:113) | `VaultFmEditor*` defined IN the module, not re-applied on ColorScheme (frontmatter_editor.lua:402-416; ARCHITECTURE D34) | Nothing |
| Hover preview float | own `nvim_open_win`, cursor-relative, width fitted to content in [20, 80] (preview.lua:70-75, 410-420) | rounded; title = breadcrumb chunks (`VaultPreviewBreadcrumb*`, preview.lua:375-376) | scroll keys on the parent buffer; none shown | render-markdown + `VaultPreview*` | Nothing |
| Edit float | own `nvim_open_win`, centred 80% x 60% (preview/edit_float.lua:39, 52-60) | rounded, title chunk in `Function` | none shown; `q` / `<Esc><Esc>` save and close | `Normal`/`FloatBorder` forced | Nothing |
| Footnote preview | `ui.create_float_display`, cursor-relative, not entered (footnotes.lua:692-700) | rounded, title in `VaultFootnoteRef` | none | `VaultFootnote*` | Its picker (Inventory 7) uses `picker_rows` |
| Statistics | `ui.create_float_display`, default 80% wide (stats.lua:456-460) | rounded, `Vault Statistics` | last line `Computed in 12.3ms \| Press q or <Esc> to close` (stats.lua:451) | ad hoc | Nothing. Slated for deletion (roadmap :193) |
| Advanced search prompt | own `nvim_open_win`, 72 x 1 (search/prompt.lua:30-49, config.lua:534) | rounded, ` Advanced Search `, footer with key hints | footer (`Ctrl-/`, `Ctrl-r`) | `Comment`/`Special` chunks | `<C-r>` uses `search_history.type_icon` |
| Search help | `ui.create_float_display`, 55 wide (search/help.lua:103-108) | rounded, `Search Help` | none | ad hoc | Nothing |
| Index collisions | own `nvim_open_win` + `create_float_display` (vault_index_collisions.lua:188, 278) | rounded, `Vault Index Collisions` | none | ad hoc | Nothing |

Shared by all floats: a rounded border, a centred title padded with spaces, and `q`/`<Esc>` close (ui.lua:95-171). They share nothing with the picker look: no Telescope colours, no `picker_rows` icons or roles, and each UI has its own palette entries in colors.lua.

### Already planned

From `improvements/IMPLEMENTATION-ROADMAP.md` (roadmap), `ARCHITECTURE.md` (arch), `ZED-IDEAS.md` (zed). An outside idea that matches one of these is a duplicate.

- **A5, picker adapter** (arch :461-471; roadmap 2.5 :400, :410): one `andrew.vault.picker` module owning the fzf-lua option shape, the installed check and the shared actions; "where a snacks.picker backend would go"; document the coroutine-vs-`vim.ui.*` prompt rule.
- **D26** (arch :350): one `engine.confirm(prompt)` for the five Yes/No confirms.
- **D27** (arch :351): drop the `pcall(require, "fzf-lua")` guards into A5.
- **D31** (arch :355): one helper for link repair's two candidate selects.
- **D44 / M6** (arch :373, :285-291; roadmap 2.9 :522): a `SearchSpec` and one `search_dispatch.run(spec)` for the seven search entry points that build fzf-lua options by hand.
- **N3-history** (roadmap :522-523): replaying a search from history drops its scope.
- **Z7** (zed #7, roadmap :526): fzf `--history` file so `Up`/`Down` recall queries in live search, the advanced prompt and the palette.
- **Z8** (zed #8, roadmap :526): whole-word search.
- **Z3** (zed #3, roadmap :527): kill a superseded ripgrep.
- **Z9** (zed #9, roadmap :713): Outline picker opens at the current heading.
- **VF-picker** (roadmap :708; VAULT-FIT.md:34): note finder rows `basename · aliases · #tags · path`.
- **ZT2-pathline** (roadmap :712; zed Tier 2): typing or selecting `Note.md:42` opens line 42. Its "works only in outline.lua" claim (zed) is out of date: every `file_row` now carries `:line:col:`; what is still missing is parsing a typed `:42` in the query.
- **ZT2-bookmarks** (roadmap :710; zed Tier 2): line bookmarks with labels, listed by an fzf picker.
- **Zed #13**: ask which note an ambiguous link means, through `engine.select()`.
- **Repair suggestion in the diagnostic** (zed Tier 2): show link_repair's best candidate in the virtual text, so the common case needs no picker.
- **ZT3-excerpt** (zed Tier 3, roadmap :717): a results buffer of excerpts for search hits, broken links and backlinks with context. Unplanned, L.
- **ZT3-outline** (zed Tier 3): an outline panel in the sidebar. Unplanned, L.
- **Zed #12**: double-click a link in the preview float. **Zed Tier 2**: tick a task in the preview float.
- **D22** (arch :346): one hover markdown float helper (preview + footnotes).
- **D23** (arch :347): widen `ui.create_float_*` (footer, relative, row/col, enter, reuse_buf) and stop the 7 direct `nvim_open_win` sites.
- **D24 / D25 / D28 / D29 / D33** (arch :348-357): WinClosed cleanup, one highlight-apply loop, one buffer-keymap helper, one `open_backlink(command)` in the sidebar, the graph keymap table. Roadmap places D22-D25, D29 and D33 under 2.17 hygiene (:697).
- **D34** (arch :358; roadmap :686): highlight groups move into colors.lua. **D35** (arch :359; roadmap :688): tag-category colours derived from colors.lua (a 5th category gets no colour in the fzf tree).
- **D30 / D32** (arch :354, :356): one projects-directory scan; template lookup by name.
- **A4** (roadmap :616-618): split `tags`, `task_hierarchy`, `autofile`, `vault_index_collisions` into domain + `_ui` modules.
- **A6** (arch :477): `connections/picker.lua` split out (if connections is kept).
- **Program 1, part 2 deletions** (roadmap :184-202). Proposed, still present in the code. Graph, graph filter and connections: `Related notes`, `Load preset`, the graph floats. The sidebar. URL checking: both `Dead URLs`. Statistics. Monthly, quarterly and yearly review templates: most of `All reviews`' groups. The block-ID commands: `Insert block reference in`. Fragments. Saved searches: both saved-search pickers. Pins: `Pinned notes`. Extract. Kept on purpose: unlinked mentions and autolink, export (roadmap :204-207).
- **Program 7** (roadmap 2.7 :446-466): kanban, timeline and calendar become task views (list, board, calendar layouts) over a built-in base; the agenda becomes a task list grouped by due date.
- **2.11** (roadmap :562-572): F24 (the timeline shows 0 of 118 overdue tasks), F23 (the calendar drops 52 of 127 dated tasks).
- **2.13 tests** (roadmap :626-633): specs for `calendar`, `navigate`, `link_repair`, `tags`, `preview` before they change.

Not planned anywhere I found: a shared key map for in-picker actions, key hints in pickers, confirm before vault-wide tag writes, previews for buffer-line and tag pickers, the D2 no-action pickers, the D7 glyph/colour clashes, sharing `picker_rows` roles with the floats.

### Gaps

#### Index data no row shows

What an index entry holds: `rel_path`, `mtime`, `size`, `ctime`, `frontmatter`, `aliases`, `tags`, `headings`, `block_ids`, `outlinks`, `tasks`, `inline_fields`, `day`, `created_ts`, `modified_ts`, `day_ts` (vault_index_parser.lua:628-649). Inlinks are a separate map (`get_inlinks`, backlinks.lua:162).

| Data | Where it is | Shown in a row? |
|---|---|---|
| Aliases | `entry.aliases` | Nowhere. Not in note rows, not used for matching note pickers (planned: VF-picker) |
| Note title (frontmatter `title` / first heading) | `entry.frontmatter`, `entry.headings` | Nowhere; every note row shows the path only |
| Note type, status, priority (task notes), maturity, draft | `entry.frontmatter` | Nowhere in note rows (only as search filters and in the sidebar meta panel) |
| A note's tags | `entry.tags` | Not on note rows. Tag pickers show tags without their notes |
| Created / modified dates | `created_ts`, `modified_ts`, `mtime` | Nowhere; Vault files is sorted by frecency with no date or score shown |
| Frecency score | frecency.lua `scored_entries` | Not shown, only a glyph for "tracked" |
| Inlink / outlink counts | `get_inlinks`, `entry.outlinks` | Not on note rows. Orphans are the 0-inlink case, with no counts. Backlinks rows show linking lines, not how many links each source has |
| Size / word count | `entry.size` (bytes); no word count in the index | Never shown. A word count would need computing |
| Headings count / open tasks per note | `entry.headings`, `entry.tasks` | Not on note rows (zed Tier 2 proposes counts after headings in the buffer, not in pickers) |
| Task `scheduled`, `repeat`, `completion`, task tags | task fields (vault_index_parser.lua:453-469) | Task rows badge only `priority` and `due` (tasks.lua:165, 364); the rest stays as raw inline-field text in the row |
| Task's note title / heading context | `entry.headings` + task line | Not shown; only the path |
| Unresolved / ambiguous link targets | linkdiag, `link_utils.pick_closest` | Only in repair pickers; Forward links marks missing targets but not ambiguous ones |
| Daily-log presence for a date | calendar `has_log` | Only in the calendar grid; Daily logs lists files and shows no gaps or missing days |
| Last search time / use count | `search_history` timestamps | Not shown; rows are bare queries in frecency order |
| Saved search's type (grep vs advanced vs type) | entry `type` | Glyph only for advanced; `type` searches look like greps |

#### Commands that exist but cannot be reached from inside a picker

| Command / function | Where | Missing from |
|---|---|---|
| `VaultPin` / `VaultUnpin` | init.lua:523-526, pins.lua:22-75 | every note picker; `Pinned notes` has no unpin key |
| `VaultRename` (note) | init.lua:502 | every note picker |
| `VaultTagAdd` / remove a tag from ONE note | tags.lua:582 (vault-wide add flow), remove is vault-wide only | note pickers; tag pickers have no "notes with this tag" step other than a grep |
| Insert `[[link]]` to the selected note | completion only | no picker inserts a link at the cursor |
| `VaultTaskToggle` / set task state | init.lua:381 | the task and overdue pickers (they cannot even open the task, D2) |
| Snooze overdue notifications | task_notify.lua `snooze` | the Overdue picker |
| `VaultPreview` (hover preview) / `VaultGraph` / `VaultRelated` from a row | preview.lua:504, init.lua:653, :661 | every note picker |
| `VaultFrontmatterEdit` for a row's note | init.lua:678 | every note picker |
| Save the current query as a saved search | saved_searches.lua `save_last` (after the fact, via `engine.input`) | the live and advanced search pickers |
| Delete a saved search | saved_searches.lua:244 (separate picker) | `Saved searches` itself |
| Collapse / expand a tag subtree | `tag_tree.flatten(root, collapsed)` supports it (tag_tree.lua:90); the sidebar binds it (sidebar_tags.lua:194-249) | the fzf `Tag tree` (draws the chevrons, binds no key) |
| Send rows to the quickfix list | built-in pickers' `ctrl-q` (plugins/fzf-lua.lua:346) | every vault `fzf_exec` picker, where `ctrl-q` is `select-all+accept` |
| Open in a tab | `vault_fzf_actions` `ctrl-t` | calendar day items, Weekly reviews, All reviews, Overdue, unlinked mentions, Outline |
| Create the note named by the query | `engine.write_note`, templates | every note picker (D18) |
| Open the graph of the results (`ctrl-g`) | advanced.lua:471 | the live advanced picker, although its header advertises it |
| Run auto-link (`ctrl-a`) on the selected subset only | `ctrl-w` covers it | (no gap; noted for consistency with link repair, where `ctrl-a` = all) |

### Re-audit against the tree of 2026-11-28, about 14:30

The audit above read the tree at 13:34. This one was made after a parallel
session changed about 40 vault files, by a read-only agent that ran
nothing. Where the two disagree, this one is the newer. `D1` to `D20` are
the divergences numbered above.

> **Corrections by the session that asked for it** (checked in the tree, 14:35):
>
> - `breadcrumbs.lua` does go through `picker_header` (`breadcrumbs.lua:57`,
>   `require("andrew.vault.picker_header").apply({ cwd = target }, { builtin = "files" })`).
>   So all 47 open calls do, and "New divergences" 2 is wrong.
> - "Decided 3" never said the kanban and timeline already share the pickers'
>   task formatter; it says they will. Divergence D7 and "New divergences" 6
>   describe the work to do, not an error in the decision.
> - Not every difference in Enter's label is a divergence ("New divergences"
>   3): "search tag", "run" and "fix" are different actions. "open" against
>   "jump" for going to a place is the real one.

#### Shared modules now

**`picker_header.lua`** — `M.action(fn, label, opts)` wraps an fzf-lua action function, setting fzf-lua's own `header` field to `label` (picker_header.lua:60-72); `opts.destructive` marks it for the error-coloured, last-sorted slot. `M.key_notation(key)` (76-103) renders a key (`ctrl-s`, `<C-s>`) as a glyph (`⏎`,`⇥`,`^s`,`M-d`). `M.hints_from_actions(actions)` (195-224) builds the hint list from an `actions` table: label precedence is `header` string → known fzf-lua action (`known_action_labels()`, 116-137) → `STANDARD_LABEL` (37-43: ctrl-s/split, ctrl-v/vsplit, ctrl-t/tab, alt-q/quickfix, alt-Q/loclist) → **raises** `"the action on '<key>' has no label; wrap it with picker_header.action()"` (219). `M.text(opts, spec)` (230-287) builds the two header lines (own keys, then standard/preview/multi-select); `spec.builtin` pulls in a built-in provider's default actions/options. `M.apply(opts, spec)` sets fzf-lua's `header` option from `M.text`; **raises** if `opts.fzf_opts["--header"]` is already set (contract: put that text in `spec.note` instead). Contract: every action in `actions` must be plain `fn`, `{fn=...}`/`{[1]=...}`, or go through `M.action`; `header=false` hides a key from the hint line without unbinding it; a builtin provider is declared via `spec.builtin = "grep"`/`"files"`.

**`picker_jump.lua`** — `M.actions(bufnr, locate, options)` (picker_jump.lua:27-58) returns `default`/`ctrl-s`/`ctrl-v`/`ctrl-t` actions that call a caller-supplied `locate(selected, picker_opts) -> line, column` and jump inside `bufnr`, opening a split/vsplit/tab first per `OPEN_COMMANDS` (17-22); `options.center` adds `zz`. `default` is already wrapped in `header.action(..., "jump")`.

**`picker_rows.lua`** — `M.paint(role, text)` (255-ish) colours `text` via a highlight-group chain in `M.ROLES` (table, picker_rows.lua:160-186), resolved live and cached per-colourscheme. `M.file_row(row)` (picker_rows.lua:~420-440) builds `icon [badges] SEPARATOR dir/file[:line:col:] [text]`, openable by fzf-lua's own file actions/previewer. `M.keyed(key, display)` / `M.key_of(line)` / `M.keyed_fzf_opts(extra)` (picker_rows.lua:~450-476) hide a non-file row's key in a tab-delimited first field via `--with-nth 2..`. `M.columns(rows, gap)` (picker_rows.lua:~345-375) aligns `{text, role}` cell rows into padded ANSI columns. `M.truncate(text, max_width)` cuts by display width with `…`. `M.location`, `M.relative`, `M.width/pad/pad_left` are layout helpers. Icon/role tables: `ICONS`, `HEADING_ICONS`, `TASK_ICONS`, `TASK_ROLES`, `CATEGORY_ICONS`.

**`picker_speed.lua`** — `M.start()`/`M.since(started)` time a picker's row-build. `M.suffix(elapsed_ms, summary)` and `M.fzf_opts(elapsed_ms, summary, fzf_opts)` set `--info-command` to show `summary · duration` after fzf's `matched/total`, for a one-shot picker. `M.live()` returns a `Live` object (`:record(elapsed_ms, summary)`, `:fzf_opts(fzf_opts)`) whose info-command re-reads a tempfile on every refresh, for `fzf_live`.

**`picker_speed_builtin.lua`** — `M.timed(opts)` returns `opts` (copied) with `fn_preprocess`/`fn_postprocess` source-strings injected (run in fzf-lua's headless child) that time fzf-lua's own built-in command and write the result to a `picker_speed.live()` record; for `fzf.grep`/`fzf.live_grep`/`fzf.files` calls. Asserts `opts.fn_preprocess`/`fn_postprocess` are not already set. Limitation noted in the file: `file_icons = "mini"` makes fzf-lua install its own `fn_postprocess`, silently dropping the timing (no raise).

**`search/syntax.lua`** — pure data: `M.SECTIONS` (query-language sections/entries, each entry `{example, description, short?}`), `M.short_examples()`, `M.short_hint()`, `M.short_hint_lines(width)`, `M.reference_lines()`. Single source for the advanced-search header, the prompt hint and the help float.

**`search_group.lua`** — `M.header_row(icon, body)` builds a group-header fzf row prefixed `\x01\x01` (`M.HEADER_PREFIX`). `M.group_entries(entries, mode, idx, spec)` buckets/sorts/interleaves headers. `M.is_header(line)`, `M.filter_selected(selected)`, `M.skip_header_rows(action)`. **`M.file_actions(before_open)`** (search_group.lua:~225-240) — the contract for a grouped search picker: wraps every key of `engine.vault_fzf_actions()` in `skip_header_rows`, and re-wraps `default` through `header.action(..., "open")` so headers are inert but still labelled. Both `search/live.lua` (:advanced live search and :search_in_files) and `search/advanced.lua` now build their `actions` from this, which is the fix for the old no-action gap (see D2).

**`fzf_look.lua`** — `M.titled(label, opts)` sets `prompt` to the shared glyph and `winopts.title` to `" <label> "`, centred; a trailing `>`/`:`/`❯` on a hand-written label is NOT stripped here (that happens in `engine.vault_fzf_opts`). `M.info_command(suffix, suffix_file)` builds the `--info-command` shell snippet. `M.setup_opts()` is the one global overlay (sizes, colours, keymap, git/tmux/dap profile titles) applied once in `plugins/fzf-lua.lua`.

**`engine.lua:640-720`** — `M.vault_fzf_opts(prompt, extra)` (646-662): `cwd=vault, file_icons=true, git_icons=false`, strips a trailing `>`/`:`/`❯` from `prompt`, then `fzf_look.titled`. `M.vault_search_fzf_opts(prompt, extra)` (672-686): the same plus `search_exclude.fzf_patterns()` appended to `file_ignore_patterns` (appends, not replaces — the documented reason the two functions are kept separate). `M.vault_fzf_actions()` (692-699): `default=file_edit, ctrl-s=file_split, ctrl-v=file_vsplit, ctrl-t=file_tabedit` — bare fzf-lua action functions, which `picker_header.hints_from_actions` labels via `known_action_labels()`, so no picker using it needs its own label.

#### Inventory

All 48 open calls now route through `picker_header.apply` (confirmed by grep: every `fzf_exec`/`fzf_live`/built-in call in `lua/andrew/vault` is wrapped `header.apply(fzf_look.titled(...))` or `header.apply(engine.vault_fzf_opts(...))`, with one exception: `breadcrumbs.lua:56`, fzf-lua's bare `fzf.files(picker_speed_builtin.timed(...))` with no `header.apply` and fzf-lua's own default title/actions).

| # | Title | file:line | Open | Row builder | Row kind | Example row | Preview | Keys (label) | Multi | Destructive on Enter | Info-line |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Vault Command | command_palette.lua:326 | fzf_exec | keyed+columns | command | `{magnify} Search  Live grep…  <leader>vfs` | none | ⏎(run) | no | no | `in 14 categories` |
| 2 | Backlinks to \<note\> | backlinks.lua:189,199 | fzf_exec | file_row | backlink | `{arrow_left_bold} ‧ dim/Notes.md:12:1: …` | builtin | ⏎(open) ^s ^v ^t | no | no | `in N notes` |
| 3 | Heading backlinks to \<note\>#\<h\> | backlinks.lua:245 | fzf_exec | file_row | backlink | same | builtin | same | no | no | `in N notes` |
| 4 | Forward links | backlinks.lua:326 | fzf_exec | file_row+badge | link | `{arrow_right_bold} {missing} ‧ …` | builtin | same | no | no | none |
| 5 | \<YYYY-MM-DD\> | calendar.lua:518 | fzf_exec | file_row | task/due | `{overdue/error} ‧ dim/Log/…:14:1: text` | builtin | ⏎ ^s ^v ^t (vault_fzf_actions) | no | no | `in N notes` |
| 6 | Related notes | connections.lua:898 | fzf_exec | file_row+badge | note | `{note} 12.4 ‧ …` | NONE | vault_fzf_actions | no | no | none (`--no-sort`) |
| 7 | Footnotes | footnotes.lua:383 | fzf_exec | keyed+columns | footnote | `{footnote}  12  [^3] …` | none | ⏎(jump) | no | no | `N orphan, M missing` |
| 8 | Vault files | frecency.lua:181 | fzf_exec | file_row | note | `{recent} ‧ dim/Log/…` | builtin | vault_fzf_actions | no | no | `N in history` |
| 9 | Recent vault notes | frecency.lua:201 | fzf_exec | file_row | note | `{frequent} ‧ …` | builtin | vault_fzf_actions | no | no | none |
| 10 | Load preset | graph_filter/presets.lua:96 | fzf_exec | keyed | preset | `{preset} work-only` | none | ⏎(load) ^x(delete, destructive) | no | ctrl-x only | none |
| 11 | Tags include/exclude/Note types/Exclude paths | graph_filter/sub_filters.lua:34 | fzf_exec | keyed | tag/filter | `{tag} project/alpha` | none | ⏎(returns selection) | yes | no | none |
| 12 | Link repair (N broken) | link_repair.lua:298 | fzf_exec | keyed+columns | link_broken | `{link_off}  12:5  [[Grove]] …` | none | ⏎(fix, opens `vim.ui.select`) ^a(fix all, destructive) ^j(jump) | no | ctrl-a only | `N auto-fixable` |
| 13 | Vault repair (N broken, M auto-fixable) | link_repair.lua:618 | fzf_exec | file_row+badge | link_broken | `{link_off}{fix} ‧ …` | builtin | ⏎(open) ^s ^v ^t ^a(fix all, destructive) ^j(open uncentered) | no | ctrl-a only | `in N notes` |
| 14 | Broken links (buffer) | linkcheck.lua:289 | fzf_exec | keyed+columns | link_broken | `{link_off}  42  [[Grove#Plan]]  heading` | none | ⏎(jump) | no | no | `of N links` |
| 15 | Broken vault links | linkcheck.lua:473 | fzf_exec | file_row | link_broken | `{link_off} ‧ …` | builtin | vault_fzf_actions | no | no | `in N notes` |
| 16 | Orphan notes | linkcheck.lua:514 | fzf_exec | file_row | note | `{note} ‧ …` | builtin | vault_fzf_actions | no | no | `of N notes` |
| 17 | Dead URLs (buffer) | linkcheck.lua:557 | fzf_exec | keyed+columns | url | `{link_off}  17  https://… HTTP 404` | none | ⏎(jump) | no | no | `of N URLs` |
| 18 | Dead URLs (vault) | linkcheck.lua:634 | fzf_exec | file_row | url | `{link_off} ‧ …` | builtin | vault_fzf_actions | no | no | `in N notes` |
| 19 | Daily logs | navigate.lua:269 | fzf_exec | file_row+badge | note | `{day} 2026-11-28  Sat ‧ …` | builtin | vault_fzf_actions | no | no | none |
| 20 | Weekly reviews | navigate.lua:304 | fzf_exec | file_row+badge | note | `{week} <week_of> ‧ …` | builtin | vault_fzf_actions | no | no | none |
| 21 | All reviews | navigate.lua:480 | fzf_exec | hand rows+file_row | note/group | header+`{month/muted} … ‧ …` | builtin | ⏎ ^s ^v ^t via `path_map` | no | no | `N weekly · M monthly` |
| 22 | Outline | outline.lua:76 | fzf_exec | file_row (loc hidden) | heading | `  {heading2} Plan   14` | builtin | ⏎(jump) | --no-multi | no | none |
| 23 | Projects | pickers.lua:258 | fzf_exec | file_row+badge | project | `{project} Alpha ‧ …` | builtin | vault_fzf_actions | no | no | none |
| 24 | Pinned notes | pins.lua:98 | fzf_exec | file_row | note | `{pin} ‧ …` | builtin | vault_fzf_actions (no unpin) | no | no | none |
| 25 | Rename tag | rename.lua:562 | fzf_exec | keyed | tag | `{tag} project/alpha  12` | none | ⏎(→`engine.input`) | no | no | none |
| 26 | Saved searches | saved_searches.lua:197 | fzf_exec | keyed | saved_search | `{saved_search} Open tasks …` | none | ⏎(run) | no | no | none |
| 27 | Delete saved search | saved_searches.lua:249 | fzf_exec | keyed | saved_search | `{delete/error} Open tasks …` | none | ⏎(delete, destructive) | no | **yes, Enter itself** | none |
| 28 | Search history | search_history.lua:156 | fzf_exec | keyed | query | `{search_advanced} task-due:<7d …` | none | ⏎(run) ^d(delete, destructive) | no | ctrl-d only | none (`--no-sort`) |
| 29 | Advanced live search | search/live.lua:93 | fzf_live | file_row+search_group headers | note/match/group | `{search} ‧ …:12:3: …` | builtin | search_group.file_actions + `^/`(help) | no | no | stats summary |
| 30 | Search in graph nodes | search/live.lua:215 | fzf_live | same as 29 | same | same | builtin | search_group.file_actions **(now has actions, see D2)** | no | no | stats summary |
| 31 | Vault: advanced search | search/advanced.lua:522 | fzf_exec | same as 29 | same | same | builtin when `needs_previewer` | search_group.file_actions + help + (`ctrl-g` graph, conditional) | no | no | stats summary |
| 32 | Tag tree | tags.lua:177 | fzf_exec | keyed | tag | `{expanded/muted} project (3/12)` | none | ⏎(search tag) **^e(fold/unfold) — new** | no | no | `N top-level` |
| 33 | Vault tags | tags.lua:213 | fzf_exec | keyed | tag | `{tag} project/alpha  12` | none | ⏎(search tag) | no | no | none |
| 34 | Add #\<tag\> to | tags.lua:265 | fzf_exec | file_row | note | `{note} ‧ …` | NONE | ⏎(add tag) | --multi | **yes, Enter itself** | `N already tagged` |
| 35 | Remove tag | tags.lua:416 | fzf_exec | keyed | tag | `{delete/error} project/alpha  12` | none | ⏎(remove tag, destructive) | no | **yes, Enter itself** | none |
| 36 | Overdue Tasks | task_notify.lua:162 | fzf_exec | file_row via `tasks.file_rows` | task | `{task_open}{overdue/error} 12d {priority} 1 ‧ …` | builtin | vault_fzf_actions | no | no | note from header text |
| 37 | Vault tasks \[…\] | tasks.lua:370 | fzf_exec | file_row via `tasks.file_rows` | task | `{task_open}{priority}1{due} 2026-12-01 ‧ …` | builtin | `engine.vault_fzf_actions()` **(now has actions, fixes D2)** | no | no | `in N notes` or per-state breakdown |
| 38 | Auto-link vault (N mentions) / Unlinked mentions (\<name\>) / Vault unlinked mentions (N) | unlinked/ui.lua:158 | fzf_exec | file_row | mention | `{mention} ‧ …` | builtin | ⏎(open) ^w(link) ^a(link all, destructive, only when `all_results`) | only "Auto-link vault" | ctrl-a only | `in N notes` |
| 39 | Auto-link buffer (N mentions) | unlinked/ui.lua:221 | fzf_exec | keyed+columns | mention | `{mention}  12  met with … {link} [[Groove]]` | none | ⏎(jump) ^w(link) ^a(link all, destructive) | --multi | ctrl-a only | none |

**B. fzf-lua built-in providers** (title + timing confirmed; no example-row re-inspection beyond the 2026-11-28 audit, which still matches the call sites found): `Vault search`/`Vault notes` (search.lua:33,38, `live_grep`), `Vault [scope]` (search.lua:66), `Vault type [type]` (search.lua:80, `grep`), `Saved […]` (saved_searches.lua:117,124,129), `Vault advanced` fallback (search/advanced.lua:441, `grep`), `Tag #tag` (tags.lua:132, `grep`, still `vault_fzf_opts` not `vault_search_fzf_opts` — D19 still true), folder from breadcrumb (breadcrumbs.lua:56, `fzf.files`, the one call NOT wrapped in `header.apply`).

**C. `vim.ui.select` menus** — see §6.

Count: **39 `fzf_exec`/`fzf_live` calls + 8 built-in-provider calls = 47 open calls** found by the grep used for this audit (the plan's decision 4 says "39 fzf_exec, 2 fzf_live and 7 provider calls" = 48; the one-off difference is `breadcrumbs.lua`'s `fzf.files`, counted as a provider call here and in the plan). **46 of 47 go through `picker_header`** (all but `breadcrumbs.lua:56`).

#### Key map as bound today

| Key | Label(s) seen | Pickers |
|---|---|---|
| default/⏎ | open / jump / run / search tag / fix / add tag / remove tag / load / delete | nearly every picker (varies by row kind — this itself is correct per decision 2, "row kind decides the actions") |
| ctrl-s | split | every `vault_fzf_actions`/`jump.actions` picker |
| ctrl-v | vsplit | same set |
| ctrl-t | tab | same set — **and** fzf-lua's own built-in grep/files pickers bind `ctrl-t` to send-to-Trouble (plugins/fzf-lua.lua, unchanged from old audit) |
| ctrl-q | select-all+accept | global (plugins/fzf-lua.lua), every picker; runs the default action on every row |
| ctrl-a | fix all / link all (both destructive) | link_repair.lua:12,618; unlinked/ui.lua:150,224 — **also** fzf's own line-editing "beginning-of-line" in every other picker (shadowed only in these two) |
| ctrl-x | delete preset (destructive) | graph_filter/presets.lua:108 only |
| ctrl-d | delete search history (destructive) | search_history.lua only — **shadows** the global `ctrl-d: preview-page-down` (fzf_look.setup_opts keymap) in that one picker |
| ctrl-e | fold/unfold | tags.lua Tag tree only — new since the 2026-11-28 audit (not in old inventory) |
| ctrl-w | link (wrap one mention) | unlinked/ui.lua (both buffer and vault pickers) |
| ctrl-j | jump / open uncentered | link_repair.lua:618 (vault repair), link_repair.lua (buffer repair) |
| ctrl-/ | help | advanced/live search pickers |
| ctrl-g | graph | search/advanced.lua only (conditional on config) |
| alt-q / alt-Q | quickfix / loclist | `STANDARD_KEYS` in picker_header — now advertised as standard labels everywhere a picker's `actions` binds them, but **grep found no vault picker actually binding `alt-q`/`alt-Q`**; they exist only as labels fzf-lua's own built-in providers' default actions use (`file_sel_to_qf`/`file_sel_to_ll`), so the header shows them only for built-ins, not for `vault_fzf_actions()` callers. [INFERENCE: not run]
| ctrl-d / ctrl-u (global) | preview page down/up | every picker with a preview (`fzf_look.setup_opts` keymap) |
| tab | select (multi) | every `--multi` picker |

Clashes still present: **`ctrl-d`** means "page the preview" globally but "delete" in Search history (the old D3's third bullet — still true, unchanged). **`ctrl-a`** means fzf's own line-editing in most pickers but "apply to all" (destructive) in link repair and unlinked. **`ctrl-j`** is still bound in link repair despite the old audit's inference that a buffer-local `<C-j>`-as-preview-scroll mapping may swallow it before fzf sees it when a builtin previewer is on; that inference was not re-run, so it is unchanged, not re-verified. No clash found between the **same meaning on different keys** beyond what D3 already listed; see §4.

#### Earlier divergences, re-checked

- **D1** (two file-row grammars for search): **still true.** `search/live.lua`/`search/advanced.lua` build rows through `advanced.display_rows`/`picker_rows.file_row` (search/live.lua:93-ish calling `advanced.display_rows`), while `search.lua`/`saved_searches.lua`/`tags.lua:132` still open fzf-lua's own `grep`/`live_grep` providers whose rows are fzf-lua's devicon rows, not `picker_rows`.
- **D2** (pickers with no actions): **fixed.** `tasks.lua:370` now passes `actions = engine.vault_fzf_actions()`; `search/live.lua:215` (`Search in graph nodes`) now passes `actions = require("andrew.vault.search_group").file_actions()`. Both confirmed read at the current line numbers above.
- **D3** (same action, different keys): **still true**, line numbers shifted but the pattern is unchanged — `ctrl-t` (tab vs Trouble), `ctrl-x`/`ctrl-d`/separate-picker-delete/`dd` for "delete an entry", `ctrl-j` for "jump without centring" in both link-repair pickers (now link_repair.lua:~355 and :618), `ctrl-a` for "apply to all" vs `ctrl-q` select-all+accept running the default action, split keys `ctrl-s`/`ctrl-v` vs sidebar's `o`/`v` (sidebar untouched per decision 3).
- **D4** (key hints shown in four pickers, once wrong): **changed, substantially fixed.** `picker_header.apply` now generates a two-line hint header for **every** picker that calls it (46 of 47), derived from the real `actions` table, so hints can no longer silently drift (`picker_header.lua:219` raises rather than omit a label). The old "wrong" case (`SEARCH_HEADER` advertising `Ctrl-g graph` where the live picker bound no `ctrl-g`) is now moot because `search/advanced.lua`'s own header spec is generated the same way as the live picker's, through the shared `search_group`/`picker_header` path — `ctrl-g` only appears in the header of the picker that actually binds it (search/advanced.lua, conditional). The non-picker UIs (sidebar, calendar, kanban, timeline, graph, frontmatter editor) are explicitly out of scope per Decided-3 and were not touched.
- **D5** (counts in four places/five formats): **still true**, unchanged — titles still carry counts (`Link repair (N broken)`, `Vault repair (N broken, M auto-fixable)`, `Auto-link buffer (N mentions)`), headers still carry counts (task_notify), info lines still say `in N notes` at the same six-plus call sites (now also tasks.lua:370's `speed_summary`), rows still carry their own counts (tag tree `(3/12)`, footnotes `2 refs`).
- **D6** (date formats): **still true**, unchanged formats observed: ISO+weekday in Daily logs (navigate.lua:261ish), bare ISO in tasks/kanban, `12d` in Overdue, `%b %d` in timeline (task_utils unchanged).
- **D7** (one meaning, several glyphs/colours): **still true, confirmed directly.** `task_kanban.lua:177` writes `"P" .. task.priority` as plain text (not `picker_rows.ICONS.priority`); `task_timeline.lua:85-86,163-174` calls `task_utils.format_task_line` which uses `task_utils.checkbox(status)` → `"[x]"`/`"[ ]"` text, not `picker_rows.TASK_ICONS`. So pickers' glyph-based task state/priority and kanban/timeline's text-based versions are still two different vocabularies, **despite Decided-3 saying kanban and timeline should share "the same formatter as the pickers (glyph, colour, priority, date wording)"** — this has not actually been done yet; see §8 step 1 and §7.
- **D8** (`vim.ui.select` where a sibling uses fzf): **still true**, unchanged pairs confirmed present (Search history fzf vs `search/prompt.lua:77` `vim.ui.select` on `<C-r>`; Projects fzf vs `pickers.lua` `vim.ui.select`; graph filter tags/types in fzf-multi vs date-field/depth in `vim.ui.select`).
- **D9** (previews present/missing for the same row kind): **still true.** `Related notes` (connections.lua:898, no previewer key) and `Add #tag to` (tags.lua:265, no previewer key) still lack previews while every other `file_row` picker has `previewer = "builtin"`.
- **D10** (destructive actions confirmed or not): **changed, not fixed.** `picker_header.action(..., {destructive = true})` now exists and is used on every destructive action found (link_repair ctrl-a, unlinked ctrl-a, Remove tag default, Delete saved search default, preset ctrl-x, search-history ctrl-d) — this **colours the hint and sorts it last**, but it does **not** interpose a confirm. `Remove tag` (tags.lua:416), `Add #tag to` (tags.lua:265), `Delete saved search` (saved_searches.lua:249), preset `ctrl-x` (presets.lua:108), history `ctrl-d` — none of these call `engine.select`/`engine.confirm` before running. The planned `engine.confirm` (D26 in the roadmap) is still not built.
- **D11** (row order inside the row grammar): **still true**; `picker_rows.file_row` is now the single function behind every file row, but it still composes `icon [badges] SEP location [text]` while Outline (`--with-nth 1,5..`), keyed buffer rows (`glyph lnum label…`) and hand-joined rows (presets, tag tree, search history, All reviews headers, `search_group.header_row`) keep their own orders — this is architecturally identical to the old audit, just now funnelled through fewer helper functions.
- **D12** (hand-joined rows next to `columns()`): **still true**, same call sites (presets.lua:90ish, sub_filters.lua, search_history.lua, tag_tree.lua, navigate.lua All-reviews headers, `search_group.header_row`).
- **D13** (two group-header conventions): **still true**, unchanged — `search_group.header_row` uses the `\x01\x01` prefix; `navigate.lua`'s All-reviews headers still have no prefix, relying on `path_map` lacking an entry.
- **D14** (truncation): **still true**, unchanged truncators (`picker_rows.truncate`, task picker untruncated, sidebar byte-based `sub()`, kanban/timeline/graph each with their own).
- **D15** (titles: case, prefixes, brackets): **still true**, same examples (`Vault Command`, `Vault: advanced search` vs `Advanced live search` vs `Vault advanced`, `Dead URLs` shared by two pickers at linkcheck.lua:557/634).
- **D16** (sizes of small choices): **still true**, unchanged (palette's own 70%x60% vs the shared 80%x80%).
- **D17** (empty state): **still true**, unchanged wording per call site (e.g. `notify.info("no matching tasks found")` in tasks.lua, `notify.info("no saved searches")` in saved_searches.lua).
- **D18** ("create new" only outside pickers): **still true**; no `fzf_exec` call inspected offers a create-row on zero matches.
- **D19** (search exclusions/timing gap for `Tag #x`): **still true, confirmed directly** — `tags.lua:132` still calls `M.vault_fzf_opts` (not `vault_search_fzf_opts`), so `search_exclude` patterns are not applied there, unlike `search.lua`/`saved_searches.lua`.
- **D20** (three text-input UIs, three prompt habits): **still true**, unchanged set of UIs.

#### New divergences

1. **`picker_header.action`'s `destructive` flag is cosmetic, not protective** — it colours and reorders the hint (picker_header.lua:60-72, `destructive_actions` weak table) but adds no runtime confirm; five destructive actions (§4 D10) run straight off Enter/a single ctrl-key with only a colour change as warning, which could read as "this has been fixed" at a glance when it has not.
2. **One picker bypasses `picker_header` entirely while still using fzf-lua**: `breadcrumbs.lua:56` calls `fzf.files(picker_speed_builtin.timed(...))` with no `header.apply` wrapper, so it alone has no generated hint line, unlike every other fzf-lua call site in the vault.
3. **Enter's label differs for the same underlying action across the newly-labelled pickers**: `header.action(..., "open")` (link repair's vault variant, link_repair.lua:618; unlinked/ui.lua:143), `header.action(..., "jump")` (picker_jump.lua's default, used by outline/footnotes/linkcheck/buffer repair), `header.action(..., "search tag")` (tags.lua:177,213), `header.action(..., "run")` (saved_searches.lua, search_history.lua), `header.action(..., "fix")` (link_repair.lua buffer variant) — all are "go to this row", but the registry now making every label explicit has made the inconsistency easier to see rather than fixing it: step 1 of the plan ("one glyph and colour per meaning… one key per action everywhere") has not normalised these labels yet.
4. **`tag_tree` gained a key (`ctrl-e` fold/unfold, tags.lua:189-195) that no other tree-shaped picker (Outline, command palette) has**, and it reloads the whole list (`{reload = true}`) rather than editing rows in place — a new divergence in how "collapse a branch" is implemented, not present in the earlier audit because the key did not exist then.
5. **`search_group.file_actions` is now the de-facto second action-builder alongside `engine.vault_fzf_actions()`**, and it is used by only 3 of the ~15 pickers that have "open a note at a line" semantics (search/live.lua ×2, search/advanced.lua); the rest (backlinks, calendar day picker, tasks, overdue, daily logs, etc.) still build `engine.vault_fzf_actions()` directly. Since `file_actions` adds header-skipping that plain `vault_fzf_actions()` does not, any future picker that gains group headers but forgets to switch helpers will silently let Enter open a header row — the registry in decision 2/step 2 of the plan would need to unify these two, which it has not yet.
6. **Decided-3's promise that "kanban and the timeline draw a task through the same formatter as the pickers" is not true of the current tree** (see D7 above in detail) — this is the most consequential correction a plan built on the earlier audit needs, because step 1 of the plan assumes a shared task formatter already exists as a target, when in fact neither kanban nor timeline calls `picker_rows.TASK_ICONS`/`task_icon` at all.

#### Select menus

| file:line | Function | Prompt | Options | Options count [INFERENCE] | Multi-prompt step? |
|---|---|---|---|---|---|
| blockid.lua:140 | `engine.select` | `Insert block reference in` | every note's relative stem, no glyph | 50-300 (every vault note) | single |
| calendar.lua:650,666 | `engine.select` | `<date>` | `Show items (due: N, scheduled: M)`; `Create daily log`/`Open daily log` | 1-2 | step 1 of a day-click flow |
| export.lua:396 | `engine.select` | `Export format` | bare format names | 2-4 | single |
| fragments.lua:258 | `engine.select` | `Insert fragment` | `name — desc` | 5-20 | single |
| frontmatter_editor.lua:240 | `engine.select` | (create frontmatter) | `Yes`/`No` | 2 | single |
| graph.lua:136 | `vim.ui.select` | `'<name>' does not exist` | `Create note`/`Cancel` | 2 | single |
| init.lua:47 | `engine.select` | `New vault note` (template picker) | `name -- desc` + a `--- User Templates ---` separator row | 5-20 | single |
| init.lua:432 | `vim.ui.select` | `Edit template` | bare names | 5-20 | single |
| link_repair.lua:318,338 | `vim.ui.select` (nested inside an fzf action) | `Choose fix for Broken link: [[x]]` / `Choose heading fix` | candidate note/heading names with glyph | 1-5 | step 2 after an fzf picker |
| link_repair.lua:512 | `vim.ui.select` | `Auto-fix N broken link(s) across M file(s)? (not undoable)` | `Yes`/`No` | 2 | confirm step |
| linkdiag.lua:568 | `vim.ui.select` | `Fix broken link` | action titles, no glyph | 1-4 | single |
| navigate.lua:87 | `engine.select` | `No daily log for <date>` | `Create daily log`/`Cancel` | 2 | single |
| pickers.lua:83,132 | `vim.ui.select` | `Select project` | glyph + name (sticky first) | 3-30 | single |
| pickers.lua:174,201 | `vim.ui.select` | `Select area`/`Select domain` | glyph + name | 3-20 | single |
| pickers.lua:300 | `vim.ui.select` | `Sticky project` | `Keep`/`Pick new`/`Clear` | 3 | single |
| rename.lua:362 | `engine.select` | (rename confirm) | `Yes`/`No` | 2 | confirm step |
| search.lua:56 | `vim.ui.select` | `Search scope:` | bare labels | 2-5 | single |
| search.lua:84 | `vim.ui.select` | `Note type:` | bare labels | 3-10 | single |
| search/prompt.lua:77 | `vim.ui.select` | `<C-r>` history inside the advanced prompt | query + glyph | 5-30 | step inside a float, not a top-level flow |
| sidebar_meta.lua:330 | `vim.ui.select` | (delete confirm) | `Yes`/`No` | 2 | confirm step |
| sub_filters.lua:175,210 | `vim.ui.select` | `Date field`/`Link depth` | glyph + value | 2-5 | step inside a numbered float flow |
| user_templates.lua:397 | `engine.select` | per-template custom prompt | caller-supplied `p.options` | varies [INFERENCE] | step of a multi-field template flow |

(engine.lua:428-432 confirms `engine.select`/`engine.input` are coroutine-wrapped `vim.ui.select`/`vim.ui.input`, callable only inside `engine.run()`.)

#### Task drawing

| file:line | Function | Formatter | Example (priority 1, due 2026-12-01, overdue) | Shares with others? |
|---|---|---|---|---|
| tasks.lua / task_notify.lua (`tasks.file_rows`, called from tasks.lua:364/task_notify.lua) | `picker_rows.file_row` + priority/due badges | `{task_open}{priority/error}1{overdue/error}2026-12-01 ‧ path:line: text` | Pickers 36/37 in §2 share this; glyph/colour based, via `picker_rows.ICONS`/`ROLES` |
| task_kanban.lua:176-177,203-205 | hand-built card text | `"P" .. task.priority` as plain text, `elseif task.priority == 1` branches to pick a highlight group | `text` / `P1  2026-12-01` (own highlight group, not `picker_rows.ROLES`) | Own formatter; does NOT call `picker_rows` or `task_utils.format_task_line` |
| task_timeline.lua:85-86,163-174 | `task_utils.format_task_line` (task_utils.lua:93-130) via local wrapper `format_task_line(task, width)` | `"    [ ] text  (P1)"` — checkbox is bracket-text (`task_utils.checkbox`), priority is `"  (PN)"` suffix, separately highlighted at timeline.lua:173-174 | Shared with… nothing else; `format_task_line` is called only from `task_timeline.lua` in this grep |
| calendar.lua:496-513 (`show_deadline_tasks`) | `picker_rows.file_row` with `ICONS.overdue`/`due_today`/`scheduled` chosen by date comparison | `{overdue/error} ‧ path:line: text` (no priority shown at all) | Shares `picker_rows` glyphs/roles with the main pickers, but shows no priority badge, unlike tasks.lua |
| task_notify.lua (overdue picker header, task_notify.lua:162) | same `tasks.file_rows` as tasks.lua | same as tasks.lua row | same as above |

**Conclusion for §7**: there are three distinct task-to-text formatters in the current tree — `picker_rows`-based (pickers + calendar's day list, glyphs/colour), `task_utils.format_task_line` (timeline, bracket text), and kanban's own inline string-building (its own `"PN"` text and its own highlight dispatch). No single formatter draws a task everywhere; **Decided-3's premise that kanban/timeline already share the pickers' formatter does not hold**, confirming new-divergence #6.

#### The 11 plan steps against this tree

1. **Baseline fixes (D1-D10)** — Partially already true: D2 is fixed (§4); D4's hint generation exists as a mechanism (`picker_header`) though labels are still inconsistent (new divergence #3); D10's confirm is still missing (only cosmetic colouring exists, new divergence #1); "every search row uses `file_row`" (D1) is still false. **What the step's text gets wrong now**: it was written when D2 and D4 were still open; both now have real (if partial) solutions in the tree, so the step should be rewritten to say "finish D4's label consistency" and "add the actual confirm (D26)" rather than "build the header" and "make tasks openable", which already exist.
2. **Row kind and action registry (A5)** — Not built. `picker_header`/`picker_jump`/`picker_rows`/`search_group` exist as separate helper modules (per Decided-5, "the adapter takes in `picker_header` and `picker_jump`"), but there is no single `andrew.vault.picker` module and no explicit row-kind/cell data structure; every picker still hand-builds a string. **What's missing**: the adapter module itself, and moving `vault_fzf_opts`/`vault_search_fzf_opts`/`vault_fzf_actions` out of `engine.lua` (still at engine.lua:646-699, not moved, confirming Decided-4's "leave `engine.lua`, with no shim" has not happened yet).
3. **Key-hint footer** — Already exists as a **header** (two lines at the top, via `picker_header.text`/`apply`), matching Decided-5 exactly ("The key hints stay a header at the top… not a footer of their own"). The step's text ("fzf's `--footer`, rewritten by `transform-footer`") is now wrong — that approach was abandoned in favour of a static header built from the `actions` table once, at open time, not dynamically per focused row.
4. **Better note rows** — Not built; `picker_rows.columns()` exists (right-justified columns are present per its `pad_left`, but no "drop empty columns" logic was found) but no picker uses title/alias-first note rows. Still needed as described, modulo building it on `picker_rows.columns`/`file_row` rather than from scratch.
5. **Trees that stay trees** — Not built (no `--raw`/`toggle-raw`/`fzf_colors` nomatch-dim found in `tags.lua`/`outline.lua`/`command_palette.lua`). Tag tree's new `ctrl-e` fold/unfold (new divergence #4) is a different, reload-based mechanism, not raw mode; the step's "no key to collapse a branch" gap it cites is **now fixed, just not the way the step proposed**.
6. **Two-line rows** — Not built.
7. **Act from the picker** — Not built; still no create-on-query row, no action-menu-over-registry (depends on step 2, which doesn't exist).
8. **Sibling sources as tabs** — Not built.
9. **Preview that informs** — Not built; `Related notes`/`Add #tag to` still have no preview at all (§4 D9 still true), let alone a fact-line title.
10. **Small menus for small choices** — Partially exists as a baseline: snacks' `vim.ui.select` already sizes to content (confirmed unchanged in §6); the proposed per-kind cursor-anchoring configuration is not built.
11. **Search composer** — Not built; `search/syntax.lua` (read in full, §1) is exactly the "search grammar" data source the step says the real filter list "should be read from" — it already exists and is a ready input for this step, which the step's text (written before `syntax.lua` existed as a shared module) does not mention by name.

#### Index data for a note row

| Field | Function / file:line | Shown by a picker today? |
|---|---|---|
| `rel_path` | `vault_index_parser.lua:629` (`pick("rel_path")`) | Yes — every `file_row`'s path |
| `mtime` | `vault_index_parser.lua:632` | No note-picker row shows it; `search_group.resolve_group_key` (search_group.lua, mode `date`/`month`) uses it only for grouping, not per-row |
| `frontmatter` (title/type/status/…) | `vault_index_parser.lua:635` | No; note type/status appear only in search filters (`search/syntax.lua`'s `field:value`) and the (untouched) sidebar meta panel |
| `aliases` | `vault_index_parser.lua:636` (`extract_aliases`, also :660) | No; `search/syntax.lua`'s `alias:CFD` filter reads it but no row displays it |
| `tags` | `vault_index_parser.lua:637` | Not on note rows; tag pickers (32/33/35 in §2) show tags without their notes, the reverse gap |
| `headings` | `vault_index_parser.lua:638` | Only consumed as Outline's own row source (outline.lua), not shown alongside a note row elsewhere |
| `block_ids` | `vault_index_parser.lua:639` | No row shows them; only used by `blockid.lua`'s `vim.ui.select` (§6), which shows the note stem, not the block ids |
| `outlinks` | `vault_index_parser.lua:640` | No row shows a count; Forward links (picker 4) lists them individually, not as a count on a note row |
| `tasks` | `vault_index_parser.lua:641` | Consumed by `task_utils.iterate_tasks`/`get_raw_tasks` for the task pickers; no note row shows "N open tasks" |
| `inline_fields` | `vault_index_parser.lua:642` | Read by `search_group.resolve_group_key`'s `status` mode (search_group.lua, inline_fields.status fallback) and search filters; not shown on a row |
| `created_ts`/`modified_ts` | `vault_index_parser.lua:644-645` | Used only for grouping (§search_group) and date filters; no row shows a date |
| Inlink count | `idx:get_inlinks(rel_path)` (backlinks.lua:162-ish, used by `backlinks.lua:171`) | Used to build the Backlinks picker's row list, but the COUNT itself is not shown per-note anywhere else (e.g. not on a note picker row as "3 backlinks") |
| Frecency score | `frecency.lua` scoring (not individually re-read this session; unchanged per the 2026-11-28 audit's finding) | Not shown; only a tracked/not-tracked glyph `{recent}`/`{frequent}` (pickers 8/9) |

All of the above match the 2026-11-28 audit's "Gaps → Index data no row shows" table; nothing in the ~40-file session that changed the vault added any of these fields to a note row. The one exception worth flagging: `search_group.resolve_group_key` now gives **group headers** derived from several of these fields (folder, type, tag, date, month, created, status — search_group.lua:60-ish), so the *grouped* search pickers (29/30/31 in §2) surface frontmatter type/status/tags/dates at the group level even though individual note rows still don't carry them — a partial, header-level answer to this gap that the 2026-11-28 audit predates.

## 4. fzf 0.67 and fzf-lua: what the current backend can already draw

Scope: fzf itself (installed `fzf 0.67 (conda-forge)`, `~/.local/bin/fzf`) and fzf-lua (installed at
`~/.local/share/nvim/lazy/fzf-lua`, commit `a3b5e6b`, 2026-11-24). Sources were read in:

- fzf CHANGELOG/ADVANCED.md: shallow clone `/tmp/picker-ui-research/fzf/fzf` (commit `ed173e7`; upstream is now at
  **0.75.1**, so some ideas are marked "needs upgrade"). Cited as `CHANGELOG.md:<line>` / `ADVANCED.md:<line>`.
- `man fzf` of the installed binary, dumped with `fzf --man | col -b` to `/tmp/picker-ui-research/fzf/man.txt`
  (cited `man:<line>`).
- junegunn's own fzf scripts: `/tmp/picker-ui-research/fzf/fzf-git.sh/fzf-git.sh`,
  `/tmp/picker-ui-research/fzf/everything.fzf/*.fzf` (jira, kube, pr, claude, rg..).
- Release pages with screenshots: https://junegunn.github.io/fzf/releases/0.63.0/ and /0.72.0/.

Every flag below was **checked against the installed 0.67 binary** with `echo x | fzf --filter x <flags>`.
Accepted: `--footer/--footer-border/--footer-label`, `change-/transform-/bg-transform-footer`, `--ghost`,
`--freeze-left/right`, `--raw/--gutter-raw`, `--color alt-bg,nth,nomatch:strip,selected-bg,ghost,footer`,
`toggle-raw, change-nth, transform-nth, exclude, search, trigger`, `--list-border/--list-label`,
`--header-lines-border`, `--header-label`, `--gap`, `--gap-line`, `--multi-line`, `--marker-multi-line`,
`--wrap/--wrap-sign`, `--with-nth '{2} {1}'` templates, `--accept-nth`, `--style full:rounded`,
`click-footer/multi/result/jump` events, `--jump-labels`, `--header-border line`, `--input-border line`.
**Rejected by 0.67** (newer releases): `change-with-nth` (0.70), `--id-nth` (0.71), `--header-border inline` and
`--border dashed` (0.72), `--wrap=word` (0.68), `--color alt-gutter` (0.68).

### How fzf-lua treats these flags (applies to every idea)

- `fzf_opts` are passed through **untouched**: `build_fzf_cli` loops over every key and appends `k` then the
  shell-escaped value (`lua/fzf-lua/core.lua:675-740`); `false` removes a flag (`core.lua:678-679`); a table value
  repeats the flag (`core.lua:676`). Docs: `doc/fzf-lua-opts.txt:303-310` ("passed to fzf binary as key-value pairs").
- The only filtering is a version gate that drops a flag when the detected fzf is OLDER than the version listed
  (`lua/fzf-lua/config.lua:771-919`): `--raw/--gutter/--gutter-raw` < 0.66, `--footer` < 0.63, `--gap` < 0.56,
  `--wrap/--wrap-sign/--highlight-line` < 0.54 (`config.lua:832-846`). With 0.67 nothing is dropped.
- **`--bind` is NOT a pass-through**: `core.lua:637` overwrites `fzf_opts["--bind"]` with `create_fzf_binds(opts)`,
  built from `keymap.fzf`. So every bind/event in this document goes into `keymap.fzf` (keys can be events:
  `focus`, `result`, `zero`, `load`, `start`, `multi`, `click-header`, ...; `core.lua:611-615` splits
  `transform/execute/reload/start/load/zero/resize` binds into their own `--bind` argument), or into
  `opts._fzf_cli_args` the way fzf-lua itself does (`config.lua:1036-1048`, `win.lua:1314-1330`).
- `fzf_colors` keys are passed through as `--color name:...` for ANY name (`core.lua:544-571`): a table
  `{ "fg"|"bg", group_or_groups, attr... }` reads the colour from a highlight group and appends raw attributes
  from slot 3 on (`core.lua:557-564`); a string is passed verbatim. So `alt-bg`, `nth`, `nomatch`, `ghost`,
  `footer`, `selected-bg`, `header-label` are all reachable and can follow the colorscheme like the rest of
  the look.
- Lua can answer fzf `transform` actions: `FzfLua.shell.stringify_data(fn, opts, "{q}")` turns a Lua function
  into a shell command whose output fzf executes as actions; fzf-lua uses it for `line_query`
  (`config.lua:1062-1081`), `locate` (`config.lua:1036-1048`), resize handling (`win.lua:1308-1332`) and the
  `global` picker's prefix switch (`providers/meta.lua:239-287`). Lua actions can also stay open and chain fzf
  actions: `{ fn = f, exec_silent = true, prefix = "...", postfix = "..." }` and `{ fn = f, reload = true }`
  (`core.lua:1086-1163`).
- Gotcha: `fzf_opts` values go out as a SEPARATE argv word (`core.lua:733-737`), so an optional-argument flag
  whose value starts with `-` is misread by fzf (`--gap-line -` fails with "unknown option: -" on 0.67; the
  `--gap-line=-` form works but fzf-lua does not produce it). Use non-dash characters.
- The frame: fzf runs inside a Neovim terminal float, the look draws the rounded boxes and the title with
  Neovim (`fzf_look.lua:167-200`), and fzf itself gets `--border none` (fzf-lua default `defaults.lua:284-291`).
  So fzf's own `--list-border`, `--header-border`, `--footer-border` would draw INSIDE the Neovim box: use the
  `line`/`top`/`bottom` shapes (rules), not full boxes, to keep the snacks look. `--input-border=bottom` is
  already this pattern (`fzf_look.lua:207`).

---

### fzf-1: Raw mode for tree pickers: matches lit, the rest of the tree dimmed in place

**Source**: fzf 0.66.0 "raw mode" (`CHANGELOG.md:440-560`): `--raw`, `toggle-raw`/`enable-raw`/`disable-raw`,
`up-match`/`down-match` (now on CTRL-N/CTRL-P and ALT-DOWN/ALT-UP), `best`, `--gutter-raw CHAR`,
`--color nomatch:...` with the new `strip` attribute, `$FZF_RAW`, `$FZF_DIRECTION`. man: `--raw` `man:530`,
`--gutter-raw` `man:587`, `nomatch` colour `man:270`, `strip` `man:293`. fzf-git.sh binds `alt-r:toggle-raw` on its
tags and hashes pickers (`fzf-git.sh:285,291`).

**On screen** (Outline of `projects/alpha.md`, query `risk`, raw mode on):

```
+--------------------------- Outline ----------------------------+
| *  risk                                                  3/17   |
|----------------------------------------------------------------|
|  # Project Alpha                                            1   |   <- dim (no match)
|    ## Goals                                                 5   |   <- dim
|    ## Risks                                                12   |   <- bright, "Risk" highlighted
|      ### Vendor risk                                       14   |   <- bright (current row)
|      ### Timeline                                          21   |   <- dim
|    ## Decisions                                            30   |   <- dim
|      ### 2026-11-02 risk review                            33   |   <- bright
|    ## Notes                                                41   |   <- dim
+----------------------------------------------------------------+
  left gutter on every row: raw-mode gutter char (default U+2596), so the mode is visible
```

**Mechanism**: in raw mode fzf stops removing non-matching items; it keeps the input order and paints
non-matches with `nomatch` (default `dim`). The cursor can rest on any row; `down-match`/`up-match` skip to the
next match, `best` jumps to the best-scoring one (`CHANGELOG.md:468-515`). For coloured input `dim` alone may
not be enough, hence `--color nomatch:dim:strip` (drops the item's own ANSI colours, `CHANGELOG.md:540-560`).
`result:best` moves to the best match after each keystroke (`CHANGELOG.md:519-521`).

**Vault fit**: Outline (headings keep their hierarchy while you search), Tag tree (a match on `#work/alpha`
keeps `#work` visible as context), Vault Command (categories stay visible around matching commands), Footnotes,
Weekly reviews (a matching week stays among its neighbours). Route **(a)**: `fzf_opts = { ["--raw"] = true }` or
`keymap.fzf = { ["alt-r"] = "toggle-raw", result = "best" }`, `fzf_colors = { nomatch = "dim:strip" }` (string
form, `core.lua:569-570`), optional `["--gutter-raw"] = "<char>"` (the look sets `--gutter " "`,
`fzf_look.lua:213`, so raw mode would otherwise be invisible except for the dimming). `picker_rows.lua` needs
nothing; the painted heading colours are exactly why `strip` is wanted.

**Risks**: the Tag tree passes `--no-sort` already, Outline does not: in raw mode order is the input order
regardless, so a sorted picker changes behaviour when toggled. `nomatch:strip` also strips the glyph colour of
non-matching rows (intended). Count in the info line stays `matched/total`.

---

### fzf-2: Two-line rows: a title line and a dimmed context line, with gaps

**Source**: multi-line items, fzf 0.53.0 (`CHANGELOG.md:1374-1395`): `--read0` items containing `\n` are drawn on
several lines, `--marker-multi-line` (`man:599`), `--no-multi-line`; `--gap[=N]` 0.56.0 (`CHANGELOG.md:1228-1243`)
and its dashed rule `--gap-line[=STR]` 0.58.0 (`CHANGELOG.md:1155-1163`, `man:549-554`); `--highlight-line`
0.52.0 paints the whole multi-line item (`CHANGELOG.md:1451-1457`); `toggle-multi-line` 0.58.0. Real use:
`everything.fzf/jira.fzf:148-151` (`--read0 --gap --highlight-line --wrap`), screenshot
https://junegunn.github.io/fzf/images/fzf-0.63.0-jira.png shows each issue as: bold red key + green status + bold
summary on line 1, magenta dates / blue authors on line 2, dimmed description lines below, a dotted rule between
items, and the current item's whole block on a lighter background with a red bar in the gutter. fzf-lua wraps
this as the generic `multiline` option: `multiline = N` sets `--read0`, `--print0` and `--gap N-1`
(`config.lua:742-754`); its grep rows put `\n    ` after `path:line:col:` (`make_entry.lua:700-709`), and
`diagnostics` defaults to `multiline = 2` (`defaults.lua:1835`).

**On screen** (Tasks, side-by-side layout, list box ~70 columns):

```
+------------------------------ Tasks --------------------------------+
| *  |                                                 12/48  ·  9ms   |
|---------------------------------------------------------------------|
|  [ ] Send revised budget to Dana                          !! due 11-29 |
|      projects/alpha > Decisions   #work/alpha  #finance              |  <- muted
|  - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -  |  <- gap-line
|  [/] Draft Q1 OKRs                                            due 12-03 |
|      areas/planning > 2026 Q1     #okr       recurs every quarter     |
|  - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -  |
|  [ ] Reply to vendor about SLA                     overdue 2d  !!!     |
|      daily/2026-11-26             #work/alpha                         |
+---------------------------------------------------------------------+
```

The same shape fits Backlinks (line 1: source note title; line 2: the sentence that contains the link), live
search (line 1: note title + heading; line 2: the matching line), Broken links (line 1: `[[Target]]`; line 2:
where it is used), Dead URLs (line 1: URL; line 2: note + HTTP status).

**Mechanism**: items are NUL-terminated so they may contain newlines; fzf matches against the whole item and
draws every line, `--highlight-line` paints the whole block, `--gap` inserts N empty lines drawn with the gap
line. fzf-lua's content writer switches its EOL to `\0` when `fzf_opts["--read0"]` is set
(`shell.lua:263,330`) and splits the result on the print EOL (`fzf.lua:70,265`), so a TABLE given to `fzf_exec`
works with no extra code.

**Vault fit**: Tasks, Task notifications, Backlinks, Related notes, live/advanced search, Broken links,
Dead URLs, Saved searches (query on line 1, its description/last-run on line 2), Search history. Route **(a)**:
pass `multiline = 2` (or `fzf_opts = { ["--read0"]=true, ["--print0"]=true, ["--gap"]=1 }`), plus
`["--gap-line"] = "<char>"`. `picker_rows.lua` gains a `detail` field on `file_row` (and a keyed variant) that
appends `"\n" .. indent .. paint("muted", detail)` AFTER the location and text, the same place fzf-lua's
grep multiline puts its break, so `path.entry_to_file` still sees `dir/file:line:col:` on line 1. The
`U+2002` separator stays on line 1.

**Risks**: list capacity halves (the 80% float shows ~half as many items); `--with-nth`/`--nth` field math
spans the newline (field indices run across both lines); outline/task code that uses `--delimiter` with
`--with-nth` must be re-checked. fzf-lua's `actions` receive the full multi-line string (`--print0`), so
`key_of()`/`entry_to_file` must only read line 1. The preview offset (`+{2}`) is unaffected.

---

### fzf-3: A live facet footer: counts of what the CURRENT matches contain

**Source**: footer section, fzf 0.63.0 (`CHANGELOG.md:806-835`): `--footer`, `--footer-border` (default `line`),
`--footer-label`, `--footer-label-pos`, colours `footer`, `footer-bg`, `footer-border`, `footer-label`, actions
`change-footer`, `transform-footer`, `bg-transform-footer`. Asynchronous `bg-transform-*` and `bg-cancel`,
0.63.0 (`CHANGELOG.md:841-865`). `{*}` "all matched items" placeholder with `f` (temp file) and field index,
0.63.0 (`CHANGELOG.md:836-840`, `man:734` "placeholder expression starting with * flag"). `result` event 0.46.0
(`CHANGELOG.md:1668-1672`). Real use: `everything.fzf/jira.fzf:166`
`--bind 'result:bg-transform-footer:[[ $FZF_MATCH_COUNT -gt 0 ]] && sort {*f2} | uniq -c | sort -nrk2'`;
the 0.63 screenshot (jira) shows under the list a block `27 (RESOLVED) / 7 (CLOSED) / 6 (IN_PROGRESS) / 4 (OPEN)`
recounted for whatever the query currently matches.

**On screen** (Tasks, query `alpha`):

```
| *  alpha                                                   9/48  ·  11ms |
|---------------------------------------------------------------------------|
|  [ ] Send revised budget to Dana        projects/alpha.md:44:     due 11-29 |
|  [ ] Reply to vendor about SLA          daily/2026-11-26.md:12:   overdue   |
|  [x] Book kickoff room                  projects/alpha.md:51:     done      |
|  ...                                                                       |
|---------------------------------------------------------------------------|
|  open 6   overdue 2   today 1   done 3     #work/alpha 7   #finance 2       |  <- footer
```

**Mechanism**: on every `result`, fzf runs the bound command in the background with `{*f2}` expanded to a temp
file holding field 2 of every match, and replaces the footer with its output; the UI never blocks.

**Vault fit**: Tasks (status/due buckets), Broken links (by source note), Dead URLs (by HTTP status/host), live
search (matches per top folder; today the info line has a STATIC "23 matches in 9 files" computed at build
time, `picker_speed.lua:6`), Vault tags (notes per top-level tag among matches), Backlinks (by note type).
Route **(a)** if the facet is precomputed into a hidden field: rows get a trailing tab field
`open|overdue|#work/alpha` hidden by `--with-nth`, and `keymap.fzf = { result = "bg-transform-footer:..."}`
runs a POSIX `cut | sort | uniq -c` over `{*f3}`. Route **(b)** to do it in Lua: the footer command is
`FzfLua.shell.stringify_data(fn, opts, "{*f}")` (RPC back into Neovim; `shell.lua:483-496`), letting the vault
format it with `picker_rows.paint`. `picker_rows.lua` gains a "facet" hidden field convention next to
`keyed()`'s key field.

**Risks**: `{*}` on thousands of matches costs a temp-file write per keystroke (fzf warns, `CHANGELOG.md:840`);
RPC latency per keystroke for route (b) `[INFERENCE]`. The footer adds 2 rows (rule + text). `result-final`
(only after the input stream closes, 0.74.0, `CHANGELOG.md:172-181`) would avoid recounting while a live
ripgrep stream is still loading: needs upgrade.

---

### fzf-4: Focus inspector: a strip that describes the focused note

**Source**: `focus` event 0.37.0 (`CHANGELOG.md:1992-2003`), `transform-header` 0.40.0 (`CHANGELOG.md:1919-1920`),
`change-/transform-list-label`, `-input-label`, `-header-label` 0.58.0 (`CHANGELOG.md:1113-1159`),
`bg-transform-*` 0.63.0. The 0.63 release demo binds on `focus` `bg-transform-preview-label`, `bg-transform-header`
(`file --brief {}`) and `bg-transform-footer` (md5/sha hashes) at once (release page "Screenshot" block); the
screenshot shows a "File Type" header box reading `ASCII text` and a list label `46 matches for [rego]`
(https://raw.githubusercontent.com/junegunn/i/master/fzf-4-borders.png).

**On screen** (Recent vault notes; the footer follows the cursor):

```
|  *  projects/alpha                                                       |
|  *  areas/health/sleep-log                                               |
| >*  meetings/2026-11-24 vendor sync                                      |  <- focused
|  *  daily/2026-11-27                                                     |
|---------------------------------------------------------------------------|
|  meeting · active · #work/alpha #vendor · 4 backlinks · 2 open tasks · 4d |
```

**Mechanism**: `focus:transform-footer:<cmd>` (or `bg-` variant) runs per cursor move; `{}`/`{N}` expand to the
focused item. Cheapest form: put the inspector text in a hidden field, then `focus:transform-footer:printf %s {3}`
(no Lua round trip). Richer form: Lua via `stringify_data` (route b).

**Vault fit**: Recent/frecency, pins, Related notes (why related: shared tags, link distance), Backlinks
(source note's type/status), Vault tags (tag description from a tag note, note count, last used), Templates
(target folder, fields it asks for), Saved searches (last run, result count). Route **(a)** with the hidden-field
form; `picker_rows.lua` needs a "meta" field slot after the key (keyed rows: `key \t display \t meta`, hide with
`--with-nth 2` instead of `2..`) and, for file rows, the vault's existing `--delimiter`/`--with-nth` trick from
Outline (`outline.lua:77-80`). This is the cheap cousin of the preview: useful when the preview is hidden (the
command palette hides it, `command_palette.lua:330`) or in the stacked layout where the preview is small.

**Risks**: fzf-lua's builtin previewer already redraws on focus; another per-focus job adds work. Synchronous
`transform-*` blocks the UI (0.63.0 release page, section "Asynchronous transformation"); use `bg-`. Hidden fields
must not contain the delimiter.

---

### fzf-5: Striped rows and full-width row bands (section headers, overdue tint)

**Source**: `alt-bg` "Alternate background color to create striped lines", 0.62.0 (`CHANGELOG.md:892-899`,
`man:226`); full-line background in the LIST via `\e[48;...m` + `\e[0K` (erase-to-end-of-line), 0.63.0
(`CHANGELOG.md:867-872`; release page "Full-line background colors in the list section", screenshot
`fzf-0.63.0-hello.png`); `selected-bg/-fg/-hl` 0.52.0 (`CHANGELOG.md:1452-1457`). Implementation:
`IsFullBgMarker` in `src/terminal.go:4402-4420` carries the item's trailing background to the end of the row.

**On screen** (advanced search grouped by folder; group header rows as bands, data rows striped):

```
|  ######################## projects (5) ################################# |  <- band: header bg
|  *  projects/alpha.md:12:    budget review with Dana                      |
|  *  projects/alpha.md:44:    send revised budget            (alt-bg)      |
|  *  projects/beta.md:3:      budget owner: Sam                            |
|  ######################## daily (3) #################################### |  <- band
|  *  daily/2026-11-26.md:8:   budget call notes              (alt-bg)      |
```
(`#` marks a full-width tinted background, `(alt-bg)` a row on the alternate background.)

**Mechanism**: `alt-bg` is a pure `--color` entry; every other visible row gets it. Bands: the row string itself
ends with a background SGR followed by `ESC[0K`, and fzf extends that background to the right edge.

**Vault fit**: stripes for column tables: Dead URLs, Broken links, Vault tags, Tasks, Link repair, Rename/Remove
tag (row-to-column tracking on wide rows). Bands for the existing group header rows of advanced search
(`search_group.lua:15-40`, today a glyph + painted text with a sentinel prefix), command palette categories, week
separators in All reviews, an "overdue" tint on task rows. Route **(a)**: `fzf_colors["alt-bg"] = { "bg", "<group>" }`
in `fzf_look.setup_opts()`; `picker_rows.lua` gains a `band(role, text)` helper that emits a BACKGROUND from the
role's group and `\27[0K`; `paint()` intentionally never emits a background today because it "would draw a
block behind the text" (`picker_rows.lua:12-13`): the EL marker is what turns that block into a full row.

**Risks**: light `soft-paper` scheme needs a visible-but-quiet alt colour (pick a group, e.g. a `CursorColumn`-like
one, per scheme); `current-bg` (cursorline) must still win (fzf draws current line over it); a band row is still a
selectable item unless the picker uses `--header-lines` for it (only possible for a FIRST row) or skips it in
actions as advanced search does now. Interplay of `alt-bg` with `--gap`: gaps count as rows `[INFERENCE]`.

---

### fzf-6: Search scope rotation, with the un-searched fields dimmed

**Source**: `--color nth:<attrs>` styles the `--nth` part of each line, `fg:dim` dims the rest; `change-nth`
rotates scopes; `$FZF_NTH` exports the current scope; all 0.58.0 (`CHANGELOG.md:1174-1190`). `transform-nth`
0.59.0; `click-header` sets `$FZF_CLICK_HEADER_NTH` 0.59.0 (`CHANGELOG.md:1014-1027`). Fix for `fg:dim,nth:regular`
over ANSI-coloured items 0.65.1 (`CHANGELOG.md:742-744`). Real use: `everything.fzf/kube.fzf:27-36`
(`--color nth:regular,fg:dim` and click on a column title -> `change-nth:$FZF_CLICK_HEADER_NTH`).

**On screen** (Tasks; `ctrl-s` cycles task text -> note -> tags -> all; prompt glyph follows):

```
| [tag-icon]  alpha                                             7/48       |
|---------------------------------------------------------------------------|
|  [ ] Send revised budget to Dana      projects/alpha     #work/alpha     |
|      ^^^^^^^^^^^^^^^^^^^^^^^^^^^^      ^^^^^^^^^^^^^^     ===========     |
|      dim (not searched)                dim                normal          |
```

**Mechanism**: `--nth` limits matching to fields; `--color nth:regular,fg:dim` makes non-scope text dim so the
user SEES the scope; `keymap.fzf = { ["ctrl-s"] = "change-nth(3|4|5|)", result = "transform-prompt:..." }`
(the empty last value restores the default, `CHANGELOG.md:1169-1172`).

**Vault fit**: Tasks (text/note/tag/due), Backlinks (it already sets `--delimiter : --nth 4..`,
`backlinks.lua:136`, so the location is unsearchable but not visibly so), Vault tags (name vs. description),
Command palette (command name vs. category vs. keymap), Saved searches (name vs. query). Route **(a)**.
`picker_rows.columns()` should join columns with a DELIMITER fzf can split on (today it pads with spaces,
`picker_rows.lua:335-364`), e.g. a tab plus fzf-lua's own `--tabstop=1` trick (its `filename_first` formatter
uses `\t` as an "invisible space", `defaults.lua:404-407`).

**Risks**: with ANSI rows, `fg:dim` vs. the row's own colours: verify on 0.67 (the 0.65.1 fix suggests it
works); `change-nth` with `--with-nth` indexes the TRANSFORMED line (`man:75-82`).

---

### fzf-7: Mode switches shown in the prompt glyph and the title, with per-mode hint lines

**Source**: `change-prompt` 0.24.4; `transform` + `$FZF_PROMPT` state machine 0.45.0/0.46.0
(`CHANGELOG.md:1708-1730`; ADVANCED.md "Toggling with a single key binding" `ADVANCED.md:213-238`, screenshots
`ADVANCED.md:209-211` show the prompt text switching between `All>`, `Directories>` and `Files>` with the header
`CTRL-D: Directories / CTRL-F: Files`). fzf-git.sh emits each mode's key hints as the FIRST LINES of the list
it reloads, consumed by `--header-lines 2` (`fzf-git.sh:72-90` and `263-271`), and renames the border label on
the switch: `alt-a:change-border-label(All branches)+reload:...` (`fzf-git.sh:271,297,364`). fzf-lua shows
toggle state as chips appended to the Neovim float title: `set_title_flags` adds `{ " h ", hls.title_flags }`
chunks (`core.lua:822-866`, group `FzfLuaTitleFlags`, `defaults.lua:2368`).

**On screen** (one Links picker, `alt-l` cycles backlinks -> unlinked -> outgoing):

```
+------------------ Links  [ backlinks ]  unlinked  outgoing ------------------+
| [backlink-icon]                                                  12/12       |
|------------------------------------------------------------------------------|
|  alt-l next mode   ctrl-v vsplit   ctrl-x link here                          |  <- header-lines from reload
|  *  meetings/2026-11-24 vendor sync                                          |
```
After `alt-l`: title chip moves to `[ unlinked ]`, prompt glyph becomes the link icon, hint lines become
`alt-l next mode   enter link it   ctrl-a link all`.

**Mechanism**: one `transform` reads `$FZF_PROMPT` (or a Lua-held mode) and prints
`change-prompt(<icon> )+reload(<cmd>)`; the reload output's first N lines are the new hints.

**Vault fit**: Backlinks + Unlinked mentions (Auto-link) + forward links; Tasks open/all/done; Vault tags flat
vs. tree; Weekly reviews vs. All reviews; Search history vs. Saved searches; live search fuzzy vs. regex (the
fzf-lua `ctrl-g` grep/lgrep switch is the same idea, header text `Fuzzy Search`/`Regex Search`, `core.lua:48-55`).
Route **(a)** for prompt + header-lines (`reload` with a Lua source via `{ fn = ..., reload = true }`,
`core.lua:1086-1113`); **(b)** for title chips: the title is a chunk list the vault can rebuild, but updating it
while open goes through fzf-lua internals (`core.lua:861-866` pokes `win.__SELF()`).

**Risks**: the shared look's prompt is one fixed icon (`fzf_look.lua:21`): per-mode glyphs make the prompt a
mode indicator, which is a change of convention. `--track` (0.39) keeps the cursor on the item across a reload
only by index on 0.67; identity tracking (`--id-nth`, 0.71.0, `CHANGELOG.md:270-280`) needs upgrade.

---

### fzf-8: Neovim-side row decorations on the fzf terminal buffer (extmarks over fzf's output)

**Source**: fzf-lua `winopts.path_shorten` (`doc/fzf-lua-opts.txt:546-556`): a decoration provider registered with
`nvim_set_decoration_provider` that, for every visible line of the fzf TERMINAL buffer, finds the path after the
last `U+2002` and sets ephemeral `conceal` extmarks on directory components (`win.lua:19-140`). fzf-lua's
`winopts.treesitter` uses the same hook to run a treesitter highlighter over the terminal buffer
(`win/tsinjector.lua:21-60,136-144`).

**On screen** (Backlinks; counts and dates drawn by Neovim, right-aligned to the window edge, not by fzf):

```
|  *  meetings/2026-11-24 vendor sync                         3 links   4d   |
|  *  projects/alpha                                          1 link    2h   |
|  *  daily/2026-11-27                                        1 link    1d   |
                                                              \_____________/
                                                              virt_text, right_align,
                                                              any hl group, any bg
```

**Mechanism**: `on_win` filters to the fzf window, `on_line(row)` reads the rendered line text, parses the row
identity, and places `ephemeral = true` extmarks: `conceal`, `virt_text` with `virt_text_pos = "right_align"`,
`hl_group` spans with real backgrounds, even `sign_text`.

**Vault fit**: lifts the "ANSI strings only: no extmarks, no virtual text, no per-row background" constraint of
`picker_rows.lua` for any picker: right-aligned metadata that never shifts fzf's match columns, colour straight
from highlight groups (no escape cache), concealing the hidden key instead of `--with-nth`. Route **(b)**: a
small vault module attached in `winopts.on_create` (`doc/fzf-lua-opts.txt:538-543`) with a row parser keyed on
the `U+2002` separator `picker_rows.lua` already guarantees.

**Risks**: the terminal buffer line contains fzf's pointer/gutter/marker and is truncated/hscrolled by fzf, so
the parser sees what fzf drew, not the item; jump labels, multi-line items and raw mode change the prefix;
`virt_text` can cover list text in a narrow box; does not work in the `fzf-tmux` route (fzf-lua notes the same
for path_shorten). Per-line cost runs on every redraw (ephemeral marks).

---

### fzf-9: Sticky column titles that never filter away

**Source**: `--header-lines N` (old) + `--header-lines-border[=STYLE]` 0.59.0 (`CHANGELOG.md:1007-1012`,
`man:964-970`), `--header-label` 0.58.0, `--header-first` 0.28. Real use: `kube.fzf:61-64`, `fzf-git.sh:264`.
Screenshot of the 0.72 inline form (https://junegunn.github.io/fzf/images/fzf-0.72.0-inline-border.png): column
titles `UID PID PPID C STIME TTY TIME CMD` in their own band at the top of the list frame, separated by a rule,
and a footer band `716 processes` at the bottom.

**On screen** (Dead URLs):

```
| *                                                              14/14  · 2.1s |
|-------------------------------------------------------------------------------|
|  STATUS  HOST                 NOTE                        CHECKED              |  <- header line
|-------------------------------------------------------------------------------|  <- header-lines-border bottom
|  404     docs.vendor.com      projects/alpha              2026-11-27           |
|  timeout intranet.local       areas/it/vpn                2026-11-27           |
```

**Mechanism**: the first N input lines become header lines: they go through `--with-nth` like items, are never
matched, never selected, and with `--header-lines-border bottom` get their own rule.

**Vault fit**: every picker built with `picker_rows.columns()`: Dead URLs, Broken links, Vault tags (count
columns), Tag tree (the "(direct/total)" legend now in `--header`, `tags.lua:164-170`), Tasks, Link repair.
Route **(a)**: `columns()` returns its header row first (same widths, `paint("title", ...)`), the picker passes
`["--header-lines"] = 1, ["--header-lines-border"] = "bottom"`. Keyed rows need a dummy key field on the
header line so `--with-nth 2..` lines up. Combine with fzf-6: clicking a column title can `change-nth` to it
(`kube.fzf:29-35`).

**Risks**: `inline` T-junction bands need 0.72 (rejected by 0.67); on 0.67 the rule is a plain line inside the
Neovim box (fine for this look).

---

### fzf-10: Clickable and keyable filter chips in the header/footer

**Source**: `click-header` event 0.52.0 (`CHANGELOG.md:1458-1466`), `$FZF_CLICK_HEADER_WORD/_NTH` 0.59.0;
`click-footer` + `trigger(...)` 0.65.0 (`CHANGELOG.md:746-776`): click a key name in the footer to fire that key's
binding. Real use: `jira.fzf:153,163-165` (header `/ CTRL-Y: Copy / CTRL-V: View / ...`, click ->
`trigger(${FZF_CLICK_HEADER_WORD%:})`), `pr.fzf:88-90` footer hints. Neovim forwards mouse events to a terminal
program that enabled mouse tracking (`$VIMRUNTIME/doc/terminal.txt:101-104`), and fzf enables it unless
`--no-mouse`.

**On screen** (Tasks):

```
|  [open]  today   overdue   done   #work/alpha x                            |  <- header chips
|---------------------------------------------------------------------------|
|  [ ] Send revised budget to Dana              projects/alpha    due 11-29  |
```
Active chip painted with `accent` + bold, inactive `muted`; `alt-1..alt-4` do the same as clicking.

**Mechanism**: `click-header:transform:` maps the clicked word to `trigger(alt-2)`; each `alt-N` is a fzf-lua
action `{ fn = set_filter, reload = true }` (`core.lua:1086-1113`) whose Lua side also returns a repainted
header via `change-header(...)` in `postfix`.

**Vault fit**: Tasks, Task notifications, Broken links (internal/external), All reviews (week/month/year),
graph filter presets, live search filters (today expressed only in the query language). Route **(a)+(b)**.
`picker_rows.lua` gains a `chips(list, active)` builder using existing roles.

**Risks**: mouse is secondary in a keyboard workflow; the chip line costs a row; header must be re-sent on
every filter change.

---

### fzf-11: Act in place: remove handled rows, show a transient footer toast

**Source**: `exclude` / `exclude-multi` 0.60.0 (`CHANGELOG.md:984-991`); the 0.63.0 "popup that disappears after
1 second" recipe: `transform-footer(echo Copied ...)` then `bg-cancel+bg-transform-footer(sleep 1)`
(`CHANGELOG.md:855-863`); `bell` 0.59.0. fzf-lua: `{ fn = f, exec_silent = true, postfix = "exclude+..." }` runs
the Lua action without closing and then the fzf actions (`core.lua:1128-1163`).

**On screen** (Auto-link buffer: unlinked mentions):

```
|  *  "Project Alpha"   daily/2026-11-28.md:14:  ...talked to Dana about Project Alpha... |
|  *  "Dana"            daily/2026-11-28.md:15:  ...Dana will send...                     |
|---------------------------------------------------------------------------------------|
|  linked [[Project Alpha]] at line 14                                                  |  <- toast, 1s
```
The accepted row disappears; the cursor moves to the next mention.

**Vault fit**: Auto-link (link one mention at a time), Link repair (each fixed row vanishes), Task notifications
(dismiss/snooze), Tasks (toggle done: `exclude` in an open-only view), Broken links (ignore), Remove tag. Route
**(a)** through fzf-lua action tables. `picker_rows.lua`: nothing; a `toast(text, role)` helper beside it.

**Risks**: `exclude` hides the row only on fzf's side; a later `reload` must not bring it back (source of
truth must be updated by the Lua action). Multi-selection lost with `exclude` was fixed in 0.64.0
(`CHANGELOG.md:804`): fine on 0.67.

---

### fzf-12: Generated key-hint line from the action table (and moved to a footer)

**Source**: fzf-lua builds `<key> to <label>` hints from the actions table: an action may carry
`header = "text" | function(opts)`, keys are painted with `hls.header_bind`, labels with `hls.header_text`,
prefixed by `header_prefix` (default `":: "`) and joined by `header_separator` (default `"|"`)
(`core.lua:966-1009`); built-in toggles show the NEXT state (`"Respect .gitignore"` / `"Disable .gitignore"`,
`core.lua:18-47`). It runs for `fzf_exec` too (`fzf_wrap` -> `set_header`, `core.lua:267-271`) unless
`opts.header` is set. `F1` opens a help float listing every bind (`win/help.lua:17-40`). fzf-git.sh and
everything.fzf place hints as `KEY (verb) / KEY (verb)` (`fzf-git.sh:73-90`) or in a `--footer`
(`pr.fzf:88-90`).

**On screen** (Vault tags):

```
|  #work                                                         42   12       |
|  #work/alpha                                                   18    3       |
|---------------------------------------------------------------------------|
|  <ctrl-r> rename  <ctrl-x> remove  <alt-t> show as tree  <F1> all keys      |  <- footer
```

**Mechanism**: hints derived from the same table that binds the keys, so they cannot drift.

**Vault fit**: every vault picker; today hints are hand-written strings in `--header`
(`command_palette.lua:334`, `tags.lua:167-170`, `search/advanced.lua:54-57`). Route **(a)**: add `header` to the
vault's action entries and let fzf-lua build it; to put it at the bottom, move the generated string from
`fzf_opts["--header"]` to `fzf_opts["--footer"]` in a shared helper (fzf-lua writes `--header` only,
`core.lua:1034-1036`).

**Risks**: long hint lines truncate in the narrow side-by-side list (~half of 80% width); fzf-lua's
default hint style (`<ctrl-g> to X|...`) differs from the vault's grammar: the helper should re-render with
`picker_rows` roles (`keymap`, `muted`).

---

### fzf-13: Ghost text carrying the query language

**Source**: `--ghost=TEXT` (shown while the input is empty), `change-ghost`, `transform-ghost`, 0.61.0
(`CHANGELOG.md:924-933`; `man:680`); colour `ghost` (dim by default, `man:229`); `--color ghost:red:italic`
example 0.66.0 (`CHANGELOG.md:720`). The 0.63 demo uses `--ghost 'Type in your query'`.

**On screen** (advanced search, empty query):

```
| *  tag:x  task-due:<7d  has:tags  group:folder   (ctrl-/ syntax)    0/0  |
|---------------------------------------------------------------------------|
```
(the ghost is dim italic and vanishes on the first keystroke; the 2-line `--header` it replaces stays free
for results-related hints.)

**Vault fit**: advanced search (`SEARCH_HEADER`, `search/advanced.lua:54-57`), live search ("words, or
`/regex/`"), Saved searches ("name or query"), Rename tag ("new name for #work/alpha"), templates ("note title").
Per mode via `transform-ghost` (fzf-7). Route **(a)**: `fzf_opts["--ghost"]`, `fzf_colors.ghost`.

**Risks**: gone as soon as the user types, so it complements a cheat sheet (ctrl-/), it does not replace one.

---

### fzf-14: Designed empty and zero-match states

**Source**: `zero` event 0.40.0 (`CHANGELOG.md:1897-1901`), `load` + `$FZF_TOTAL_COUNT` (0.46.0 env vars,
`CHANGELOG.md:1673-1685`); `pr.fzf:80-83`: on `load` with zero items it sets
`change-list-label: No open pull requests. Press ALT-A to include closed ones.`; `accept-or-print-query` 0.45.0
(`CHANGELOG.md:1741-1750`).

**On screen** (Backlinks to a new note):

```
| [backlink-icon]                                                    0/0     |
|---------------------------------------------------------------------------|
|                                                                           |
|      No note links to [[Vendor SLA]] yet.                                 |
|      alt-u  show 3 unlinked mentions      esc  close                      |
```
and in a note picker, zero matches for `vendor sla v2`: `enter  create note "vendor sla v2"`.

**Mechanism**: `zero:change-header(...)` / `zero:change-footer(...)`; `load:transform:` checks
`$FZF_TOTAL_COUNT`. Enter on zero matches -> `accept-or-print-query`, the action reads the query.

**Vault fit**: Backlinks, Footnotes, Outline (today `notify.info("no headings found")` and no picker,
`outline.lua:50-53`), Broken links ("all links resolve"), Tasks, recent notes, any search -> "create note".
Route **(a)**.

**Risks**: opening a picker just to say "nothing here" may be worse than a notification for some flows.

---

### fzf-15: Jump labels for two-keystroke picks

**Source**: `jump` / `jump-accept` actions 0.12.2 (`CHANGELOG.md:3130`, "implement EasyMotion-like"),
`--jump-labels=CHARS` (`man:580`), `jump` / `jump-cancel` events 0.50.0
(`CHANGELOG.md:1525-1540`: `--bind space:jump,jump:accept,jump-cancel:abort`); the label is drawn in the pointer
column; jump with an empty pointer was fixed in 0.60.2.

**On screen** (Pins):

```
| *                                                                  6/6     |
|---------------------------------------------------------------------------|
| a  *  projects/alpha                                                       |
| s  *  areas/health/sleep-log                                               |
| d  *  meetings/2026-11-24 vendor sync                                      |
| f  *  inbox                                                                |
```

**Vault fit**: Pins, Recent notes, Saved searches, Templates, Weekly reviews, command palette favourites.
Route **(a)**: `keymap.fzf = { ["ctrl-space"] = "jump", jump = "accept" }`, `["--jump-labels"] = "asdfghjkl"`.
The look's pointer is one space (`fzf_look.lua:212`): a one-character label fits.

**Risks**: through fzf-lua, `accept` goes through its `print(...)+accept` rewrite (`core.lua:603-606`) and
reaches the `default` action [INFERENCE: should behave like enter].

---

### fzf-16: Frozen columns: status and due stay visible while long text scrolls to the match

**Source**: `--freeze-left=N`, `--freeze-right=N` 0.67.0 (`CHANGELOG.md:408-432`, `man:556-566`), with
`--keep-right`. Implementation splits the transformed item by `--delimiter` and keeps the first N / last N
tokens fixed during horizontal scroll, only when not wrapping (`src/terminal.go:4336-4364`). Real use:
`everything.fzf/rg..fzf:39-40` (`--delimiter : --freeze-left 1`).

**On screen** (Tasks, query `sla`, a long task text):

```
|  [ ] due 11-29  !!  | ..asked again whether the vendor SLA covers weekend outages and..|
|                      ^ frozen part        ^ scrolled so the match is visible          |
```

**Vault fit**: Tasks, Search history (long queries), Dead URLs (`--freeze-right 1` keeps the note name when the
URL is long), live search in a narrow list. Route **(a)**, needs a delimiter between columns (see fzf-6:
`columns()` joining with a tab or `U+2002`). Available on exactly the installed version.

**Risks**: only applies when hscroll happens (long line + match beyond the edge); with `--wrap` it is ignored.

---

### fzf-17: Markdown syntax colour on the matched text in the list

**Source**: fzf-lua `winopts.treesitter` (`doc/fzf-lua-opts.txt:817-826`), default
`{ enabled = true, fzf_colors = { hl = "-1:reverse", ["hl+"] = "-1:reverse" } }` (`defaults.lua:161-164`),
enabled only for pickers that set `_treesitter` (`config.lua:686-688`); the default line parser
`(.-):?(%d+)[: ](.+)$` finds file, line and text (`win/tsinjector.lua:142-144`) and highlights the text with the
file's language.

**On screen** (live search, matched lines from markdown notes):

```
|  *  projects/alpha.md:12:  ## Budget review with [[Dana]]  #finance       |
|                            ^^ heading colour  ^^^^^^ link   ^^^^^^^^ tag  |
|  *  daily/2026-11-26.md:8:  - [ ] call **vendor** about budget            |
```
(fzf's own match highlight becomes reverse video so it reads over the syntax colours.)

**Vault fit**: live search, advanced search text matches, Backlinks context lines, Footnotes, unlinked mentions.
Route **(b)**: pass the private `_treesitter = true` option to `fzf_exec`; vault rows already match the
parser (`icon U+2002 dir/file:line:col: text`).

**Risks**: `_treesitter` is an underscore (internal) option; the vault's text is already ANSI-painted (would
need to be plain); markdown inline parser needed for links/emphasis.

---

### fzf-18: Visible multi-selection: tinted selected rows and a running selection summary

**Source**: `selected-bg`, `selected-fg`, `selected-hl` 0.52.0 (`CHANGELOG.md:1452-1457`), fixed for coloured
items in 0.62.0 (`CHANGELOG.md:906`); `--marker` (0.21) / `--marker-multi-line` (0.53); `multi` event 0.64.0:
`multi:transform-footer:(( FZF_SELECT_COUNT )) && echo "Selected $FZF_SELECT_COUNT item(s)"`
(`CHANGELOG.md:788-795`).

**On screen** (Remove tag, three notes selected):

```
| + *  projects/alpha                              #work/alpha               |  <- selected-bg tint
|   *  projects/beta                               #work/alpha               |
| + *  meetings/2026-11-24 vendor sync             #work/alpha               |  <- selected-bg tint
|---------------------------------------------------------------------------|
|  2 selected  ·  enter removes #work/alpha from 2 notes                      |
```

**Vault fit**: Rename tag, Remove tag, Tasks (bulk complete/reschedule), Link repair, Auto-link (link all
selected), Broken links. Route **(a)**: `fzf_colors["selected-bg"]`, `keymap.fzf = { multi = "transform-footer:..." }`.
The look hides the marker gutter today (`--gutter " "`), so `selected-bg` is the only cue unless `--marker` is set.

**Risks**: telescope profile sets `--marker "+"` (`profiles/telescope.lua:12-17`); a tinted row vs. the
cursorline colour must stay distinguishable in both schemes.

---

### fzf-19: Density toggle: collapse/expand multi-line rows in place (needs fzf 0.70)

**Source**: `change-with-nth` 0.70.0 (`CHANGELOG.md:318-326`), cycling through `|`-separated values (reworked in
0.75.0, `CHANGELOG.md:14-40`). Real use: `jira.fzf:149,158`: fields separated by ZERO WIDTH SPACE,
`--with-nth ..4`, `ctrl-o:change-with-nth:..5|..|..3|` cycles "title only" / "title + 1 line" / "everything".
fzf-lua already uses it for the `global` picker when fzf is new enough (comment says ">= 0.69",
`providers/meta.lua:261-268`; the CHANGELOG puts it in 0.70.0, and 0.67 rejects it).

**On screen** (Backlinks, `ctrl-o` toggles):

```
compact:                                      expanded:
|  *  meetings/vendor sync       |            |  *  meetings/vendor sync                       |
|  *  projects/alpha             |            |     "...agreed with [[Vendor SLA]] that..."    |
|  *  daily/2026-11-27           |            |  - - - - - - - - - - - - - - - - - - - - - -  |
                                              |  *  projects/alpha                             |
                                              |     "...see [[Vendor SLA]] for terms"          |
```

**Vault fit**: every fzf-2 picker; route **(a)** after an fzf upgrade, else **(b)** by `reload` with
different rows (loses cursor without `--id-nth`, also 0.71). Other post-0.67 frame features worth an upgrade:
`--header/--header-lines/--footer-border inline` sections joined to the list frame with T-junctions and the
`dashed` style (0.72.0, `CHANGELOG.md:241-262`), `--wrap=word` (0.68.0), `--id-nth` cursor identity across
reloads (0.71.0), `every(N)` timer event (0.73.0, e.g. a live countdown in task notifications),
`result-final` (0.74.0), `change-info-command` to show a mode in the info line (0.75.0).

---

### Cross-cutting observations (`fzf`)

- **The sources treat every frame region as live state; the vault treats them as constants.** fzf since 0.58 has
  a label, a border and a `change-*/transform-*/bg-transform-*` action for each of border, list, input, header,
  footer, preview, prompt, pointer, ghost and nth; junegunn's own scripts (fzf-git.sh, jira/kube/pr.fzf) rewrite
  them on `focus`, `result`, `load`, `zero` and mode keys. In the vault, title, prompt and `--header` are fixed at
  open time; only the info line is dynamic (`picker_speed.lua`), and its summary is computed at build time.
- **Mode lives in the UI.** fzf's idiom stores the mode in the prompt (`$FZF_PROMPT`, ADVANCED.md:213-238) or
  the border label and shows it there; fzf-lua shows toggle state as title chips and next-state hint text. The
  vault's one-icon prompt and fixed title leave modes invisible.
- **Hints come from bindings.** fzf-lua derives hint text from the action table; fzf-git derives it from the
  same script that reloads the list. The vault hand-writes hint strings per picker.
- **Rows are documents, not lines.** fzf grew multi-line items, gaps with rules, wrap signs, multi-line markers,
  whole-block highlight and (0.70) visible-field cycling specifically so a row can carry title + context; the
  vault's grammar is strictly one line.
- **Background is a first-class channel in fzf now** (`alt-bg`, full-line ANSI background, `selected-bg`,
  per-section `*-bg` colours), whereas `picker_rows.paint()` deliberately never emits one; the EL-marker
  (`ESC[0K`) is what makes per-row backgrounds safe.
- **Show the search scope.** `--nth` + `nth`/`fg:dim` colours and raw mode both make "what is being matched"
  visible; the vault restricts scope (`--nth 4..` in Backlinks, `--with-nth` in Outline) without showing it.
- **What the vault has that the sources lack:** colours resolved live from highlight groups per role
  (fzf scripts hard-code `#rrggbb`/ANSI names; fzf-lua only maps fzf's own colour slots to groups), a single
  row grammar with display-width alignment across all pickers, and a timing readout. These carry over to every
  idea above: new fzf colour slots (`alt-bg`, `nomatch`, `ghost`, `footer`, `selected-bg`) should be fed through
  `fzf_colors` from groups/roles the same way, not as literals.
- **Version hygiene:** fzf-lua drops new flags only for OLDER fzf binaries (`config.lua:771-919`); nothing is
  stripped on 0.67, but `--bind` must go through `keymap.fzf`, and dash-leading values of optional-argument
  flags break because fzf-lua sends `--flag value` as two words.

## 5. snacks.picker

Sources read: snacks.nvim installed at `~/.local/share/nvim/lazy/snacks.nvim` (commit `882c996`,
2026-05-25). Paths below without a prefix are relative to that directory. LazyVim was shallow-cloned
to `/tmp/picker-ui-research/snacks/LazyVim`. trouble.nvim is the installed copy. Screenshots looked
at: the six images at the top of `docs/picker.md` (Files, Grep, Explorer, LSP Symbols, Git Log,
Lines) and the four in `docs/gh.md` (PR list, PR actions menu, PR diff, scratch editor).

Mockup conventions: Nerd Font glyphs are written as ASCII stand-ins (`*` note, `<` backlink,
`#` tag, `v`/`>` expanded/collapsed, `[ ]`/`[x]` checkbox, `!` overdue). `(word)` is a **pill**:
the word on a background-coloured badge with rounded caps (`Snacks.picker.highlight.badge`).
Text after `<-` to the right of a frame is commentary, not on screen.

### How a snacks row is built (background for every idea below)

A snacks formatter returns a list of chunks, not a string (`lua/snacks/picker/config/defaults.lua:3-8`):

- `{ text, hl_group }`: a highlighted piece of the line. `hl_group` may be a list of groups.
- `{ text, hl, virtual = true }`: drawn as an overlay extmark; the buffer holds spaces, so it is
  never matched or match-highlighted (`lua/snacks/picker/util/highlight.lua:411-418`).
- `{ text, hl, inline = true }`: inline virtual text that takes no buffer columns (`:419-426`);
  the rounded pill caps use this.
- `{ "", resolve = function(max_width) ... end }`: a FLEX chunk. After the rest of the row is
  laid out, it is called with the width that is left and returns its own chunks
  (`highlight.lua:319-350`, called from `lua/snacks/picker/core/list.lua:484` with the list
  window's width). The file formatter uses it to truncate a path in the middle
  (`lua/snacks/picker/format.lua:94-118`, `lua/snacks/picker/util/init.lua:22-77`).
- `{ text, hl, field = "file" }`: tags the chunk with the item field it shows; when the query
  uses `file:...`, only that chunk gets the match highlight (`list.lua:493-509`).
- A raw extmark table (`col`, `virt_text`, `virt_text_pos = "right_align"`, `line_hl_group`,
  `conceal`, ...), placed as is (`list.lua:523-537`). `format.file_git_status` and
  `format.severity` with `pos = "right"` put their glyph at the window's right edge this way
  (`format.lua:18-27`, `:599-632`).
- Helpers: `Snacks.picker.util.align(text, width, {align, truncate})` (`util/init.lua:157-175`),
  `truncate` (`:178-187`), `reltime` ("2 days ago", `:414-433`), `highlight.badge`
  (`highlight.lua:551-617`), `highlight.format` (treesitter-highlight a snippet into the row,
  `:229-247`), `highlight.highlight(line, {pattern = hl})` (`:251-278`), `highlight.markdown`
  (`:281-293`), `highlight.rule` (a full-width rule, `:198-208`), `highlight.add_eol` (fill to
  the row end with a background, `:382-392`).
- What is SEARCHED is `item.text`, independent of what is drawn; `Snacks.picker.util.text(item,
  {"title","tags"})` builds it from fields (`util/init.lua:137-152`). The list window runs with
  `conceallevel=2` (`defaults.lua:330-333`), so treesitter conceal applies in rows.
- Rows are one buffer line each; the current row is the window's `cursorline`
  (`list.lua:539-548`), so badge backgrounds survive on the selected row.

Mapping of `picker_rows.lua` onto that format (used by several ideas):

| picker_rows today | snacks equivalent |
| --- | --- |
| `paint(role, text)` -> ANSI | `{ text, group_of(role) }` where `group_of` picks the first defined group of `ROLES[role]` (the same lookup `paint` does) |
| `VaultPickerCell = {text, role}` in `columns()` | same shape: a chunk `{text, group}`; column width -> `util.align(text, width)` |
| `pad` / `pad_left` / `truncate` | `util.align(..., {align="right"})` / `util.truncate` |
| `file_row{icon, badges, path, line, col, text}` | item `{file, pos={line,col}, line=text, label=...}` + `format.file`; no SEPARATOR, the path is a field |
| `keyed(key, display)` + `--with-nth 2..` | any field on the item table; nothing hidden in the text |
| `picker_speed` info string | right-aligned virtual text in the input line, where snacks puts `count/total` (`lua/snacks/picker/core/input.lua:144-177`) |

So one backend-neutral row description is within reach: a list of cells `{text, role, opts}` where
`opts` may say `virtual`, `field`, `width`/`align`, `flex = "path"`, `right = true`, `pill = true`.
One renderer folds it into today's ANSI string (pills degrade to coloured text, `right` cells to a
padded last column, `flex` to `truncate`); a second renderer maps it to snacks chunks. The cell
shape already exists: `columns()` takes `{text, role}` cells.

---

### snacks-1: Structured rows with a flex path, right-edge columns and tag pills

**Source:** snacks.picker formatters. `lua/snacks/picker/format.lua:42-141` (`filename`: flex path
via `resolve`, `filename_first`, truncation `left|center|right` from `formatters.file.truncate`,
`defaults.lua:155-166`); `format.lua:599-632` (git status glyph as `right_align` virtual text);
`lua/snacks/picker/source/gh.lua:272-318` (`gh_format`: state icon, `#number`, title, `@author`,
labels as `highlight.badge` pills); `highlight.lua:551-617` (`badge`). Seen in the
`docs/gh.md` screenshot: a PR list where each row ends in GitHub-coloured label pills (`core`,
`size/s`, `picker`) and the title's `` `code` `` spans are drawn as shaded chips.

**What is on screen** (Backlinks, default layout, list half):

```text
╭──────────────────────── Backlinks · Vault Search ─────────────────────────╮
│ >                                                             7/7 · 4ms   │
│───────────────────────────────────────────────────────────────────────────│
│ <  q4-roadmap  projects/…/2026  ship Vault Search beta  (project)  2d ago │
│ <  2026-11-27  daily            paired on ranking                   1d ago │
│ <  search-ideas  areas/…/ideas  see Vault Search for…  (idea)      Nov 02 │
│ <  index       .                Search · Graph · Tasks  (moc)      Oct 14 │
╰───────────────────────────────────────────────────────────────────────────╯
  note name first (filename_first), its folder dimmed and middle-truncated (flex);
  pills = tags; last column = right_align virtual text, glued to the border
```

Narrow the picker and only the folder chunk shrinks (`projects/…/2026` -> `p/…/2026` ->
`…`), the tag pills and the date stay put, because the flex chunk is resolved last with whatever
width is left.

**How the source does it:** the formatter returns chunks; the path is a `resolve` chunk that
calls `truncpath(path, max_width, {kind = "center"})`; right-edge data is a raw extmark with
`virt_text_pos = "right_align"`; a pill is `{cap, hl.."Inv", inline=true}, {text, hl}, {cap,
hl.."Inv", inline=true}` with `hl` a generated group whose bg is the given colour and whose fg is
picked by YIQ brightness (`highlight.lua:572-593`); groups are rebuilt on `ColorScheme`
(`:619-628`). `filename_first` swaps name and folder (`format.lua:105-108`).

**Vault fit:** Backlinks, Related notes, frecency/recent, pins, Broken links, Dead URLs,
Weekly/All reviews, live search results. Route **(c)** snacks.picker for the full effect.
Partial **(a)**: fzf can paint ANSI backgrounds and fzf 0.67 has `--freeze-right=N` to keep the
last field visible (`fzf --man`, lines 556-565) [INFERENCE: whether that combines well with
fzf-lua's file parsing is the FzfNative slice's call]; there is no per-row width callback, so no
middle truncation that adapts to the window. `picker_rows` would gain: a cell list with `pill`,
`right`, `flex` flags, a `group_of(role)` export, and a tag-colour role per top-level tag (the
vault already has `tag_role`, `tag_tree.lua:112`).

**Risks:** pill caps are U+E0B6 / U+E0B4 (Powerline extra, BMP private use) and
`picker_rows.lua:6-9` notes that BMP glyphs get stripped by some tools; written as `\u{E0B6}`
escapes they are safe. A pill per tag can overflow rows with many tags (gh rows simply run past the
edge in the screenshot). Right-aligned virtual text overlays the row text when the row is long
[INFERENCE from extmark semantics; the gh screenshot shows labels cut at the edge, not overlaid].

### snacks-2: A note "card" in the preview: metadata header, rendered body, inline images

**Source:** `lua/snacks/gh/render/init.lua:33-240` (`M.props`: Status, Repo, Author, Created,
Updated, Closed, Merged, Reactions, Labels, Assignees, Milestone, Merge Status, Checks, Mergeable,
Changes) and `:247-323` (`render`: title line, one `Name: value` line per prop, `---`, body,
comments; `Snacks.picker.highlight.render(buf, ns, lines)` writes chunk lines into a buffer,
`highlight.lua:499-549`; then `Markdown.render`). `lua/snacks/picker/util/markdown.lua:20-67`:
sets the buffer to markdown, starts treesitter, attaches `Snacks.image.doc` (inline images and
LaTeX) and runs render-markdown.nvim or markview when loaded. `lua/snacks/picker/core/preview.lua:
290-310`: ANY previewed file whose language is markdown goes through that renderer. Screenshot
(`docs/gh.md`, first image): the preview shows `Status: (Merged) main <- querytweaks`, an author
pill, relative dates, label pills, `Checks: (v 7) (o 5) ########----` as a coloured block bar,
`Changes: (4) +9 -16 ###--`, a rule, then the body with `## Description` rendered and a LaTeX
formula drawn as an image.

**What is on screen** (Related notes):

```text
╭──── Related notes ────╮╭───────────────────── * Vault Search ─────────────────────╮
│ >                 9/9 ││ Vault Search                              projects/2026 │
│───────────────────────││                                                         │
│ * Vault Search   0.92 ││ Type:      (project)   Status: (active)                 │
│ * Ranking ideas  0.81 ││ Tags:      (search) (vault) (q4)                        │
│ * Bloom filters  0.64 ││ Modified:  2 days ago     Created: Oct 02               │
│ * fzf notes      0.51 ││ Links:     < 7 in   > 12 out   x 1 broken               │
│                       ││ Tasks:     (v 5) (o 3) (! 1)   #####===--               │
│                       ││ ─────────────────────────────────────────────────────── │
│                       ││ Goal                                  <- H2, rendered   │
│                       ││ Rank notes by frecency and link distance.               │
│                       ││ [ranking-sketch.png drawn inline, Kitty graphics]       │
╰───────────────────────╯╰─────────────────────────────────────────────────────────╯
```

**How the source does it:** the previewer (`gh.lua:334-345`) points the preview at a `gh://` URI
buffer which `Snacks.gh` renders; the header is a list of chunk lines (badges included) written by
`highlight.render`, the progress bars are `string.rep(block, n)` in status colours
(`render/init.lua:178-184`, `:226-235`); the window gets the gh `wo`/`bo` (folds, wrap).

**Vault fit:** every picker whose rows are notes (Related, Backlinks, frecency, pins, tags ->
notes, search). Route **(c)** gives it nearly free: a snacks previewer that writes the header
with `highlight.render` and then the body, then calls `require("snacks.picker.util.markdown")
.render(buf)` (which already runs the installed render-markdown and `snacks.image`). Route **(b)**
is also possible: fzf-lua's builtin previewer is a Neovim buffer, so a custom previewer can write
the same lines and extmarks [INFERENCE: fzf-lua previewer API not read here]. `picker_rows`
would gain a "props" renderer (name + chunk value per line) and a `bar(done, total, width)`
helper; the data is all in the vault index (type, status, tags, dates, link counts, task counts).

**Risks:** image placement in a preview float inside tmux needs `allow-passthrough`
(`docs/image.md:21-23`; the config already works around a tmux query issue,
`lua/andrew/plugins/snacks.lua:443-449`). Rendering markdown on every cursor move costs time on
big notes; snacks throttles the preview (`core/picker.lua:464-475`) but render-markdown still runs
per buffer.

### snacks-3: Tag tree as a real tree: guides, open/close in place, search keeps ancestors

**Source:** `format.lua:263-280` (`format.tree`: walks `item.parent`, draws `│ `, `├╴`, `└╴`
from `icons.tree`, `defaults.lua:357-361`, using `item.last`); the explorer finder emits items
with `parent`, `last`, `open` (`lua/snacks/picker/source/explorer.lua:229-262`) and, while a
query is typed, re-emits matches with their missing parent folders (`:268-373`); the matcher's
`keep_parents` adds every ancestor of a match back into the list (`core/matcher.lua:87-110`)
and puts the cursor on the first real match (`:113-128`). `lsp_symbols` uses the same tree with
`keep_parents` for symbols (`source/lsp/init.lua:399-400`). Explorer keys: `l` open, `h` close,
`Z` close all, `<BS>` up (`config/sources.lua:77-108`). Screenshot (Explorer): a left sidebar,
folder icons, tree guides, the input box on top with `64/64`.

**What is on screen** (Tag tree, query `beta`):

```text
╭──────────────── Tag tree ─────────────────╮
│ > beta                              2/41  │
│───────────────────────────────────────────│
│ v # project                          31   │ <- kept as ancestor of a match
│ ├╴v # project/alpha                  14   │ <- kept as ancestor
│ │ └╴# project/alpha/beta-test         3   │ <- match, cursor lands here
│ └╴# project/beta                      9   │ <- match
╰───────────────────────────────────────────╯
  empty query: full tree; l / h open and close a branch without reopening the picker;
  counts are right_align virtual text (not searchable)
```

**How the source does it:** the tree is data, not text: each item knows its parent and whether it
is the last child, and the formatter draws the guides at render time. Toggling a node flips
`open` in the explorer's state and calls `picker:find()` again (same picker, same window).

**Vault fit:** Tag tree, Vault tags, folder views, task hierarchy (`task_hierarchy.lua`), the
sidebar's tag section. Today the vault's tag tree is a flat keyed list indented with two spaces per
depth and a collapsed-set (`tag_tree.lua:100-135`). Route **(c)**. `picker_rows` would gain:
`parent`/`last` in the row description and a `tree_prefix(row)` that draws guides from it (the
ANSI renderer can use it too, so the fzf version gains guides as well).

**Risks:** `keep_parents` is a matcher option that sources set internally
(`explorer.lua:195-197`); a vault source sets it the same way, not via public config
[INFERENCE: no documented config key]. Re-running `find()` per toggle on thousands of tags is
fine for snacks' async matcher, but the vault would rebuild items each time unless it keeps them.

### snacks-4: Outline in an ivy strip, previewing in the real note window, rows keeping the note's own decorations

**Source:** `config/sources.lua:619-637` (`lines`: `layout = {preview = "main", preset = "ivy"}`,
`jump = {match = true}`, `on_show` puts the list on the cursor line); `layouts.lua:67-84` (ivy:
full-width bottom panel, 40% high, title left-aligned in the top border); `core/preview.lua:
134-155` (with `preview = "main"` the preview takes over the main window); `format.lua:370-392`
(`lines`: right-aligned line number as virtual `LineNr`, then the text plus extmarks);
`highlight.lua:86-106` (`get_highlights{buf, extmarks = true}` copies every extmark of the buffer
line into the row, inlay hints included). `format.lua:313-334` (`lsp_symbol`: tree + kind icon).
Screenshots: "Lines" shows the editor above, the strip below with `func` typed, `18/509`, and
rows that carry the buffer's dimmed inlay hints (`picker: snacks.Picker`); "LSP Symbols" shows a
symbol tree with guides.

**What is on screen** (Outline of the current note):

```text
  31 │ ## Ranking                                   <- the note itself, scrolled to the
  32 │ Score = fuzzy match * frecency * distance       heading under the picker cursor
  33 │ ...
─ Outline ──────────────────────────────────────────────────────────────────────────────
 > rank                                                                          3/18
────────────────────────────────────────────────────────────────────────────────────────
  12  H1 Vault Search
  14  ├╴H2 Goal
  31  ├╴H2 Ranking                                              <- cursor row
  40  │ └╴H3 Frecency decay  #search                             <- tag kept its colour
  58  └╴H2 Open questions
```

**How the source does it:** preview into the main window means no second copy of the file;
`get_highlights` reads `nvim_buf_get_extmarks(buf, -1, ...)` (all namespaces), so whatever the
vault drew in the buffer (tag colours, wikilink highlights, render-markdown heading styles, task
checkboxes) is re-applied to the row.

**Vault fit:** Outline, Footnotes, Auto-link buffer (unlinked mentions in the current note),
task list of the current note, block ids. Route **(c)**. `picker_rows` would gain a per-row
"extmarks from buffer line" passthrough, which has no ANSI equivalent (fzf rows would need the
vault to re-derive colours itself).

**Risks:** copied extmarks with `conceal` or `virt_text_pos = "inline"` shift columns, so match
highlights can land on the wrong characters [INFERENCE]. Preview-in-main changes the user's
window view; snacks restores it on cancel (`core/preview.lua:317-340` handles the split layout)
[INFERENCE: restore logic only partly read].

### snacks-5: Toggle pills in the title, field filters in the query, sort by fields

**Source:** `defaults.lua:99`, `:212-218` (`toggles = {follow = "f", hidden = "h", ignored = "i",
modified = "m", regex = {icon = "R", value = false}}`); `core/picker.lua:384-446`
(`update_titles`: for every toggle whose `opts[name]` equals its wanted value, append
` icon ` in `SnacksPickerToggle<Name>` to any title containing `{flags}`); `config/init.lua:93-105`
(each toggle gets a `toggle_<name>` action that flips `picker.opts[name]` and re-runs the
finder, and its own highlight group linked to `SnacksPickerToggle` =
`DiagnosticVirtualTextInfo`, `config/highlights.lua:19`). Field queries: `core/matcher.lua:
295-334` (`name:pattern` matches `tostring(item[name])`, then `!`, `'`, `^`, `$` apply to the
pattern); README feature line `docs/picker.md:15-17` ("field searches like `file:lua$ 'function`").
Sorting: `lua/snacks/picker/sort.lua:10-51` (`fields = {"score:desc", "#text", "idx"}`: any item
field, `:desc`, `#` = by length). Screenshot (Files): the query `file:lua$ sou` in the prompt.

**What is on screen** (Tasks):

```text
╭───────────────── Tasks  [ o ] [ b ] ─────────────────╮   o = overdue only, b = this note only
│ > tag:^work status:!x call                    3/52   │
│──────────────────────────────────────────────────────│
│ [ ] call Alice about budget   (work)  !1  ! Nov 25   │
│ [/] call bank re: card        (work)      ! Nov 27   │
│ [ ] call printer vendor       (work)  !3    Dec 03   │
╰──────────────────────────────────────────────────────╯
  Alt-o / Alt-b flip the pills; tag:, status:, due:, prio: match item fields, not the row text
```

**How the source does it:** toggles are plain options read by the finder; the title is a
template; field filters are part of the matcher, so they work on every source whose items carry
the field.

**Vault fit:** Tasks (done/cancelled/overdue/scheduled/this-note), live and advanced search
(case, regex, include archived), Broken links (current note / whole vault), Saved searches.
Route **(c)**. Partial **(a)**: fzf 0.67 can relabel borders (`change-list-label(...)`,
`fzf --man` line 1632) to show flags [INFERENCE: exact wiring belongs to FzfNative].
`picker_rows` would gain nothing for the pills; the row description should carry the raw fields
(`tag`, `status`, `due`, `prio`) next to the cells so either backend can filter on them.

**Risks:** snacks' `field:` syntax overlaps the vault's own query language (advanced search has
filters); one of the two must own the parse. Field values are strings compared by match, not by
order: `due:<2026-12` is not supported, only `due:2026-11` style prefixes.

### snacks-6: An actions menu on Enter (picker on top of the picker)

**Source:** `config/sources.lua:224-246` (`gh_issue`: `confirm = "gh_actions"`) and `:325-332`
(`gh_actions`: `layout = {preset = "select", layout = {max_width = 50}}`, finder
`gh_get_actions`, format `gh_format_action`); `source/gh.lua:114-137` (actions sorted by
`priority` then description, numbered `"%d. %s"`), `:364-386` (row: icon, right-aligned index,
description with `#123` highlighted as Number). Screenshot (`docs/gh.md`, second image): over the
PR list a centred box "Actions for pr #2402" with 17 numbered rows, each with its own icon
("1. Open PR #2402 in buffer", "2. View diff ...", "4. Add/Remove labels", ...), the number
in an accent colour.

**What is on screen** (a note row in Backlinks, Enter):

```text
     ╭──────────── Actions · q4-roadmap ─────────────╮
     │ >                                       10/10 │
     │───────────────────────────────────────────────│
     │ *   1. Open                                   │
     │ |   2. Open in split                          │
     │ [   3. Insert [[q4-roadmap]] at cursor        │
     │ #   4. Add / remove tags...                   │
     │ ^   5. Pin                                    │
     │ <   6. Show its backlinks                     │
     │ ~   7. Rename / move...                       │
     │ ?   8. Show unlinked mentions                 │
     │ x   9. Archive                                │
     │ y  10. Yank link                              │
     ╰───────────────────────────────────────────────╯
```

**How the source does it:** confirm opens another picker with the current item; the action
list is built from the item (open PR vs closed issue get different actions); the select layout
fits its height to the item count (`picker/select.lua:42-49` for `vim.ui.select`).

**Vault fit:** every picker of notes and every task picker (toggle, reschedule, set priority,
move to note, open in kanban/timeline), tags (rename, merge, show notes), saved searches
(run, edit, delete). Route **(a)** already: `vim.ui.select` is snacks in this config
(`plugins/snacks.lua:159-161`), so an fzf-lua action can call `vim.ui.select` with the actions
and get this look; route (c) for numbering + per-action icons + priority via chunks
(idea snacks-16). The command palette already has CATEGORY_ICONS; the same icon table serves here.

**Risks:** the fzf-lua picker closes before `vim.ui.select` opens unless the action is
non-closing [INFERENCE: fzf-lua action semantics not read]; returning to the list after the
action needs `resume`.

### snacks-7: Checkboxes that show the pending result (batch edits)

**Source:** `source/gh.lua:348-360` (`format_label`: each label row starts with a checked or
unchecked box; when the row is multi-selected the box is INVERTED, "reflect the change that will
happen on action", then the label as a pill) and `:389-402` (same for reactions);
`config/sources.lua:311-318` (`gh_labels` in the select layout); `format.lua:675-689`
(`selected` column `● `/`○ `, shown only once something is selected, `defaults.lua:167-170`);
`core/input.lua:158-162` (`(N)` selected count before `count/total`).

**What is on screen** (Remove tag, with two rows toggled by Tab):

```text
╭──────────── Tags on q4-roadmap ─────────────╮
│ >                                (2) 5/5    │
│─────────────────────────────────────────────│
│ [x]  (project)                              │
│ [ ]  (q4)              <- was [x]: will be removed
│ [x]  (search)                               │
│ [x]  (vault)          <- was [ ]: will be added
│ [ ]  (draft)                                │
╰─────────────────────────────────────────────╯
  Enter applies: -q4, +vault
```

**How the source does it:** the formatter reads `picker.list:is_selected(item)` and flips the
displayed state; Tab is `select_and_next` (`defaults.lua:235-236`); the list re-renders on
selection.

**Vault fit:** Remove tag / Rename tag (multi), add tags to a note, Auto-link buffer (choose
which mentions to link), Link repair (choose fixes), task bulk status change, batch frontmatter.
Route **(c)**. `picker_rows` would gain a `checked` state in the row description, rendered by the
backend from "initial state XOR selected".

**Risks:** with fzf-lua, rows are static text, so the flip cannot be drawn on select
[INFERENCE: fzf has no per-row re-render on toggle that I verified].

### snacks-8: Preview the edit as a diff before applying it

**Source:** `preview.lua:294-311` (`diff` previewer: `style = "fancy" | "syntax" | "terminal"`,
`defaults.lua:180-193`; fancy renders `item.diff` through `lua/snacks/picker/util/diff.lua`
with headers, rules and line-number columns, `:85-160`); `config/sources.lua:1054-1079` (`undo`:
`preview = "diff"`, items carry a diff built with `vim.text.diff`, `ctxlen = 4`). Screenshots: Git
Log and PR Diff show the fancy diff: file header, `@@` hunk header, old/new line numbers in two
columns, added lines on a green band, removed on red.

**What is on screen** (Rename tag `#proj` -> `#project`):

```text
╭──── Rename tag: proj -> project ───╮╭──────────── q4-roadmap.md ─────────────╮
│ >                         14/14    ││ projects/2026/q4-roadmap.md             │
│────────────────────────────────────││ ─────────────────────────────────────── │
│ *  q4-roadmap   2 changes          ││  3  3 │ tags: [search, q4]              │
│ *  2026-11-27   1 change           ││  4    │-  - proj                        │
│ *  index        1 change           ││     4 │+  - project                     │
│                                    ││ 17 17 │ Ship beta to #proj/alpha users  │
│                                    ││ ...   │-#proj/alpha                     │
│                                    ││       │+#project/alpha                  │
╰────────────────────────────────────╯╰─────────────────────────────────────────╯
```

**How the source does it:** each item carries a unified diff string; the previewer renders it.
The vault already computes the edits; producing `vim.text.diff(old, new)` per note is cheap.

**Vault fit:** Rename tag, Remove tag, Link repair, Broken links (suggested fix), Auto-link
buffer, Dead URLs (replace/remove), templates (what will be inserted), frontmatter batch edits.
Route **(c)**, or **(b)**: fzf-lua can show `delta`/`git diff --no-index` output for a temp file
pair [INFERENCE: fzf-lua previewer command support not read here]. `picker_rows` gains nothing;
the items need a `diff` field.

**Risks:** diffs for many notes are built up front or lazily per preview; lazily is better.

### snacks-9: One "open note" picker over several sources, frecency-ranked, de-duplicated

**Source:** `config/sources.lua:1000-1009` (`smart`: `multi = {"buffers", "recent", "files"}`,
`format = "file"`, `matcher = {cwd_bonus = true, frecency = true, sort_empty = true}`,
`transform = "unique_file"`); `config/init.lua:118-176` (multi: every item gets `source_id`,
and format, preview and confirm are dispatched per source); `core/frecency.lua:11-15`
(exponential decay, 30-day half-life, stored in sqlite or a kv file);
`config/sources.lua:888-923` (`projects`: frecency + `sort_empty`).

**What is on screen** (open a note, empty query):

```text
╭──────────────────────── Open note ─────────────────────────╮
│ >                                              2310/2310   │
│────────────────────────────────────────────────────────────│
│ ^  Vault Search            projects/2026        (pin)      │
│ *  2026-11-28              daily                (today)    │
│ *  Ranking ideas           areas/search         2h ago     │
│ =  Alpha  -> Project Alpha projects             (alias)    │
│ H  Vault Search > Ranking  projects/2026        (heading)  │
│ *  Bloom filters           areas/datastructures 3d ago     │
╰────────────────────────────────────────────────────────────╯
  pins, today's daily, frecent notes, then every note; aliases and headings
  as their own sources, each with its own row format; one row per target
```

**How the source does it:** `multi` merges finders; the matcher adds a frecency bonus at match
time (`matcher.frecency`), so typing reorders by both fuzzy score and use.

**Vault fit:** frecency/recent notes, pins, "find note", the dashboard. Route **(c)**. With
fzf-lua (a) the vault builds one combined list itself (it already has frecency); the new parts
are per-source formats and score-time frecency. `picker_rows` would gain a `source` field and
one format per source.

**Risks:** two frecency stores (vault's and snacks') would disagree; feed snacks the vault's
score as `score_add`/`score_mul` (fields exist on items, `defaults.lua:36-37`) instead
[INFERENCE: not tried].

### snacks-10: Two-stage query shown in the prompt; status on the right of the input

**Source:** `core/input.lua:126-142` (the input window's `statuscolumn` shows the OTHER half of
the query, live search vs filter, truncated to 20 chars, in `SnacksPickerInputSearch`, before the
prompt icon); `actions.lua:745-753` (`toggle_live`, `<c-g>`, `defaults.lua:250`; only for
sources with `supports_live`); `core/input.lua:144-177` (right-aligned virtual text: spinner while
the finder runs, `(N)` selected, `count/total`). `core/picker.lua:388`: `{live}` in the title shows
an icon while live. Screenshot (Grep): the prompt reads `function > file:lua$` with `function` in
italic accent colour before the chevron, `1335/2148` on the right.

**What is on screen** (live search):

```text
╭───────────────────────── Vault search  (live) ─────────────────────────╮
│ meeting > tag:work 'budget          *  23 in 9 notes · 14ms  23/412    │
│────────────────────────────────────────────────────────────────────────│
```

`meeting` is the ripgrep query, frozen after `<c-g>`; the rest fuzzy-filters its results.
`*` is the spinner, present only while rg runs.

**Vault fit:** live search, advanced search, Dead URLs (slow checks), unlinked mentions over the
vault. Route **(c)**; fzf-lua already has live grep -> fuzzy refine [INFERENCE: FzfNative slice],
so the new part is SHOWING the frozen search term beside the prompt and the running spinner.
`picker_speed` would move from fzf's info line to this right-aligned slot.

**Risks:** the right-aligned slot is written by snacks' own `input:update()`; adding the vault's
summary there needs an extmark of its own [INFERENCE: no public hook].

### snacks-11: A layout per picker family, and the box DSL for a vault-specific one

**Source:** `lua/snacks/picker/config/layouts.lua:1-184`. The presets:

- `default` (`:5-20`): horizontal box, 80% x 80%, `min_width = 120`; left a bordered vertical
  box titled `{title} {live} {flags}` with input (height 1, `border = "bottom"`) over list; right
  the preview, bordered, 50%, titled `{preview}`. The vault's look copies this.
- `vertical` (`:127-142`): one bordered column 50% x 80%: input, list, preview (40%) under a
  top rule. Default falls back to it under 120 columns (`defaults.lua:127-129`).
- `telescope` (`:44-65`): `reverse = true` (list grows bottom-up), separate boxes " Results "
  above the input box, preview 45% at the right.
- `ivy` (`:67-84`): full-width float at the bottom (`row = -1`), 40% high, only a top border
  with the title at the left; input with a rule; list and preview (60%, left border) side by
  side. `ivy_split` (`:86-104`): same but a real split (`position = "bottom"`), preview in main.
- `dropdown` (`:106-125`): 40% wide at the top (`row = 1`), preview box ABOVE the input+list box.
- `select` (`:144-161`): 50% wide (80-100 cols), 40% high, preview hidden; used by
  `vim.ui.select` with the list height fitted to the item count.
- `vscode` (`:163-177`): 40% wide at the top, a bordered input with the title, list with
  `border = "hpad"` (padding, no line), preview hidden. Used by `command_history`,
  `search_history`, `icons`, `spelling` (`config/sources.lua:139-150`, `:976-985`).
- `sidebar` (`:22-42`) = `left`: a 40-column split, input boxed, list, preview 40% under a top
  rule, `preview = "main"`. `right` = sidebar on the right; `top`/`bottom` = ivy as splits
  (`:179-182`).

The DSL (`lua/snacks/layout.lua:17-26`, `lua/snacks/win.lua:57-72`): a tree of boxes
`{box = "horizontal"|"vertical", ...children}` and leaves `{win = "input"|"list"|"preview"}`;
any node takes `width`/`height` (`<1` = fraction, `0` = full, else cells), `min_*`/`max_*`,
`row`/`col` (negative = from the bottom/right), `border` (`true`, `"none"`, `"top"`, `"bottom"`,
`"left"`, `"right"`, `"top_bottom"`, `"hpad"`, `"vpad"`, `"rounded"`, ...), `title`,
`title_pos`, `position` (`"float"` or a split side), `backdrop`. A bordered box becomes its own
float (`layout.lua:71-100`); a split layout is wrapped in a vertical box because a split cannot
carry a border (`:54-69`). Runtime: `<c-w>H/J/K/L` move the picker to a side
(`actions.lua:211-230`), `<a-p>` hides/shows the preview, `<a-m>` maximizes, `<a-w>` cycles focus
between input/list/preview (`defaults.lua:243-245`, `actions.lua:763-782`); the
`picker_layouts` source previews each preset live as you move over it (`config/sources.lua:
866-874`). `layout.hidden` / `layout.auto_hide` hide windows at start or when unfocused
(`defaults.lua:60-61`).

**What is on screen** (three vault uses):

```text
 Saved searches (vscode, top of screen, no preview)
            ╭───────────────── Saved searches ─────────────────╮
            │ >                                           6/6  │
            ╰──────────────────────────────────────────────────╯
              Q  overdue work       status:open due:<today #work
              Q  reading queue      #to-read -#done
              Q  this week          modified:7d
```

```text
 Related notes (dropdown: preview above, list below)
            ╭──────────────── * Vault Search ──────────────────╮
            │ (note card, idea snacks-2)                       │
            ╰──────────────────────────────────────────────────╯
            ╭──────────────── Related notes ───────────────────╮
            │ >                                           9/9  │
            │──────────────────────────────────────────────────│
            │ *  Ranking ideas                          0.81   │
            ╰──────────────────────────────────────────────────╯
```

```text
 A vault box: list | (preview over a metadata strip)       built from the same DSL
╭──────── Backlinks ────────╮╭──────────────── q4-roadmap ─────────────────╮
│ >                    7/7  ││ ## Goals                                   │
│───────────────────────────││ ship [[Vault Search]] beta                 │
│ <  q4-roadmap             ││                                            │
│ <  2026-11-27             │╰────────────────────────────────────────────╯
│ <  search-ideas           │╭──────────────── Context ───────────────────╮
│                           ││ line 14 · in "## Goals" · 3 other links    │
╰───────────────────────────╯╰────────────────────────────────────────────╯
```

**How the source does it:** a layout is data; a source can name a preset or give a full tree,
and `layout.preset` may be a function of the source name.

**Vault fit:** menus and histories (Saved searches, Search history, Templates, Command palette,
graph presets) -> `vscode`/`select`; buffer-local lists (Outline, Footnotes, Auto-link) -> `ivy`
with preview in main; note lists -> `default`/`dropdown`; long-lived lists (Backlinks, Broken
links) -> `sidebar`. Route **(a)** for most of the geometry: fzf-lua's `winopts` can place and
size the float, and fzf 0.67 has list/input/preview labels and a footer (`fzf --man` lines
622-625, 972-985) [INFERENCE: exact fzf-lua mapping is FzfNative's]; **(c)** for the
preview-in-main, split positions and runtime `<c-w>HJKL`. The third mockup's extra
"Context" window is NOT a picker window: snacks' picker layout only knows input, list and
preview (`core/picker.lua:242-246`), so the strip would be drawn into the preview buffer
(route c) or be a separate `Snacks.layout` the vault manages (route **d**).

**Risks:** a different layout per picker fights the "one look" goal; the presets share borders,
title template and colours, so the families still read as one set.

### snacks-12: Apply on cursor move, restore on cancel

**Source:** `config/sources.lua:866-874` (`picker_layouts`: `on_change` calls
`picker:set_layout(item.text)` for the row under the cursor); `preview.lua:347-365`
(`colorscheme` previewer: remembers the scheme, applies the hovered one, restores it on
`WinClosed` unless confirmed); `defaults.lua:110` (`on_change(picker, item)` for any source).

**What is on screen** (graph filter presets; the graph window behind the picker redraws as the
cursor moves):

```text
 ┌ graph window (live) ───────────────────────┐
 │   (Vault Search)───(Ranking ideas)         │   <- filtered by the hovered preset
 │        │                                   │
 │   (Bloom filters)                          │
 └────────────────────────────────────────────┘
            ╭────────── Graph presets ──────────╮
            │ >                            5/5  │
            │ *  Projects only                  │
            │ *  Orphans                    <-- │
            │ *  Last 30 days                   │
            ╰───────────────────────────────────╯
  Esc restores the filter the graph had when the picker opened
```

**Vault fit:** graph filter presets, calendar (jump the calendar to the hovered week), the
sidebar (filter it by the hovered saved search), task kanban/timeline filters, heading levels of
the outline. Route **(c)** via `on_change`; route (a)/(b) with fzf's `focus` event
[INFERENCE: fzf event names belong to FzfNative].

**Risks:** expensive redraws per keystroke; debounce in the vault.

### snacks-13: Rows drawn as markdown (concealed wikilinks, bold, code) with treesitter

**Source:** `highlight.lua:229-247` (`format(item, text, line, {lang})`: treesitter-highlights a
snippet into the row, cached per item) and `:26-84` (`get_highlights` keeps `conceal` from the
query metadata); `defaults.lua:330-333` (list window `conceallevel = 2`, `concealcursor = "nvc"`);
`format.lua:171-178` (`file` formats `item.line` this way, so grep rows are syntax-coloured;
visible in the Grep screenshot); `highlight.lua:281-293` (`markdown`: a cheap pattern version
used for commit messages and notifications); `format.lua:182-211` (`commit_message`:
conventional-commit type bold, scope, `#123` as issue colour; Git Log screenshot shows
`` `code` `` spans as shaded chips).

**What is on screen** (Backlinks context lines and task text):

```text
│ <  q4-roadmap   ship Vault Search beta to the team        <- [[Vault Search]] concealed
│ <  2026-11-27   paired with Alice on ranking (rank.lua)   <- `rank.lua` as a code chip
│ [ ]  call Alice about **budget** -> call Alice about budget  (bold, markup hidden)
```

**Vault fit:** Backlinks context, unlinked mentions, live search results, Tasks, Footnotes,
Outline headings with inline markup. Route **(c)**. With ANSI (a) the vault would have to parse
markdown itself; `picker_rows` would gain a `markdown = true` cell flag.

**Risks:** concealed characters still exist in the buffer line, so the fuzzy match positions
count them; the visible highlight can drift by the concealed width [INFERENCE]. Treesitter on
each row costs time; snacks caches per item (`item._.ts`).

### snacks-14: A picker that stays open as a working panel

**Source:** `config/sources.lua:50-111` (`explorer`: `focus = "list"`, `auto_close = false`,
`jump = {close = false}`, `layout = {preset = "sidebar", preview = false}`, `P` toggles
preview, `]d`/`[d` jump between rows with diagnostics, `]g`/`[g` between git changes);
`defaults.lua:204-211` (`jump.close`, `jump.reuse_win`, `jump.match`); `actions.lua:218-224` (moving
any picker to a split side turns off auto-close and jump-close, focuses the list);
`format.lua:7-27` (severity glyph at the right edge with `pos = "right"`).

**What is on screen** (Broken links as a work queue, left split, the note open on the right):

```text
╭── Broken links (12) ──╮ │ 14  See [[Vault Serch]] for details.      <- jumped here,
│ >                     │ │ 15                                           list stays open
╰───────────────────────╯ │
 v * q4-roadmap      2  x │
 │ ├╴[[Vault Serch]]   14 │
 │ └╴[[Q4 plan]]       31 │
 > * 2026-11-27      1  x │
 > * index           3  ! │
```

`x`/`!` = error/warn glyphs right-aligned; `]e`/`[e` style keys walk the queue; fixing a link
refreshes the panel.

**Vault fit:** Broken links, Dead URLs, Link repair, Auto-link buffer, task notifications, the
existing sidebar's lists. Route **(c)**; the vault's sidebar (route d) already covers part of
this. New: one picker that behaves both as a transient finder and, after `<c-w>H`, as a panel.

**Risks:** a non-closing picker shares focus with the editor; key overlap with buffer maps.

### snacks-15: Help overlay, key pills in a footer, flash labels on rows

**Source:** `defaults.lua:271`, `:319` (`?` -> `toggle_help_input` / `toggle_help_list`);
`lua/snacks/win.lua:378-461` (`toggle_help`: reads the window's ACTUAL buffer keymaps, normal and
insert, sorts by description, lays them out in 30-column cells as `key ➜ desc`) and `:114-121`
(style `help`: full-width float at the bottom, 30% high, top border only); `win.lua:843-860`
(`footer_keys`: key pills `SnacksFooterKey` + description in the window footer, optionally only
the listed keys); `docs/picker.md:460-504` and LazyVim
`lua/lazyvim/plugins/extras/editor/snacks_picker.lua:224-262` (`flash` action: flash.nvim
labels every list row start, `s` in the list or `<a-s>` in the input, then moves the cursor).

**What is on screen** (Tag tree after `?`, plus flash labels):

```text
│ a v # area                                   │   <- flash labels a s d f at row starts
│ s ├╴# area/health                         4  │
│ d └╴# area/finance                        7  │
╰──────────────────────────────────────────────╯
──────────────────────────────────────────────────────────────────────────────────────────
     <CR> ➜ notes with tag          <C-r> ➜ rename tag            l ➜ open branch
    <Tab> ➜ select                  <C-x> ➜ remove from notes     h ➜ close branch
  <Alt-p> ➜ toggle preview          <C-y> ➜ yank #tag             Z ➜ close all
```

**Vault fit:** every vault picker; it replaces fzf-lua headers listing binds (the `keymap` role).
Route **(c)**; route (d) for a help float over fzf-lua (the vault knows its own action table).
fzf has `jump` (EasyMotion-like labels, `fzf --man` line 1555) [INFERENCE: whether the vault
binds it is FzfNative's]. `footer_keys` works on any `Snacks.win`, so vault floats (calendar,
kanban, frontmatter editor) can use it too (route d).

**Risks:** the help lists every buffer map, including generic ones; the vault would want only
its actions (`footer_keys` accepts a list).

### snacks-16: Upgrades already reachable through `vim.ui.select` and `vim.ui.input`

**Source:** `lua/snacks/picker/select.lua:14-87` (`Snacks.picker.select`): `format_item(item,
true)` may return a chunk list instead of a string (`format.lua:356-362`, second argument
`supports_chunks`); `opts.snacks` merges any picker config into that one call (`select.lua:
73-75`); `opts.kind` picks `kinds[kind]` overrides (`:81-84`, `config/sources.lua:987-995`);
items that are tables are wrapped with `__index` (`select.lua:31`), so fields such as `file` or
`preview` reach the previewer. `lua/snacks/input.lua:19-28` (`icon`, `icon_pos`, `prompt_pos =
"title"`, `expand`), `:39-62` (style: rounded, 60 wide, row 2, centred title), `:83-84`
(`completion` = a Vim completion spec, `highlight(text)` = live highlights of the typed text).
This config routes both to snacks (`lua/andrew/plugins/snacks.lua:133-161`) and colours them via
`lua/andrew/utils/snacks_look.lua:42-127`.

**What is on screen** (Templates through `vim.ui.select` with a preview, `kind = "vault_template"`):

```text
╭──────────── Insert template ─────────────╮╭────────── meeting.md ───────────╮
│ >                                   4/4  ││ ---                              │
│──────────────────────────────────────────││ type: meeting                    │
│ 1. T  meeting      (frontmatter) 12 ln   ││ date: {{date}}                   │
│ 2. T  daily        (frontmatter) 30 ln   ││ ---                              │
│ 3. T  project      (frontmatter) 22 ln   ││ ## Attendees                     │
│ 4. T  book-note                  9 ln    ││ ## Notes                         │
╰──────────────────────────────────────────╯╰──────────────────────────────────╯
╭──────── Rename tag ────────╮
│ #  project/alpha-beta      │   <- input `highlight`: `/` segments in the tag colour,
╰────────────────────────────╯      invalid characters in the error colour; `completion`
                                    offers existing tags
```

**Vault fit:** the project picker (`pickers.lua:21-32` formats `icon .. name` as a string),
templates, any `vim.ui.select` menu, every vault prompt (rename tag, new note, capture). Route
**(a)** in the current setup: no new backend, only richer arguments. `picker_rows` would gain a
`to_chunks(cells)` for `format_item`.

**Risks:** chunk returns and `opts.snacks` are snacks extensions; under another
`vim.ui.select` backend they would print tables (the second argument tells the formatter whether
chunks are accepted). The config's fzf-lua `<leader>ca` installs its own temporary ui_select
(`plugins/snacks.lua:460-467`), so menus opened from inside fzf-lua actions may not get this look.

### snacks-17: Timeline rows (undo-style) for reviews and note history

**Source:** `format.lua:282-311` (`undo`: a current-marker column, tree guides drawn UPSIDE DOWN
via `icons = {tree = {last = "┌╴"}}`, `config/sources.lua:1072`, the sequence number, `reltime`
aligned to 15, `+N` / `-N` in added/removed colours, a saved glyph); `config/sources.lua:
1054-1079` (diff preview, `<c-y>` yanks added lines, `<c-s-y>` removed); `format.lua:213-232`
(`git_log`: hash, date aligned to 16, message).

**What is on screen** (All reviews):

```text
╭──────────────────────── All reviews ─────────────────────────╮
│ >                                                    14/14   │
│──────────────────────────────────────────────────────────────│
│ > ┌╴W48  this week      +12 done  -3 open   (focus)  (q4)    │
│   ├╴W47  a week ago      +9 done  -5 open   (q4)             │
│   ├╴W46  2 weeks ago     +4 done  -1 open                    │
│   └╴W45  3 weeks ago     +7 done            (health)         │
╰──────────────────────────────────────────────────────────────╯
  preview: the review note, or a diff of the task list against the week before
```

**Vault fit:** Weekly reviews, All reviews, daily notes, calendar list view, a note's own
history (if snapshots exist). Route **(a)** for the columns (the vault's `columns()` already
aligns), **(c)** for the diff preview and the in-colour counts as chunks.

**Risks:** none specific beyond data cost.

### snacks-18: Resume, query history, picker of pickers, pivot chains, scope toggle

**Source:** `docs/picker.md:797-805` (`Snacks.picker.resume()`), `config/sources.lua:957`
(`resume` source), `defaults.lua:227-228` (`<C-Up>`/`<C-Down>`: previous/next query of this
picker); `config/sources.lua:845-856` (`pickers`: every source as a row, confirm opens it);
`:888-923` (`projects`: keys run action CHAINS, e.g. `["<c-f>"] = {{"tcd", "picker_files"}}`,
`["<c-g>"] = {{"tcd", "picker_grep"}}`: switch scope then open another picker on the row);
LazyVim `snacks_picker.lua:45-53` (`toggle_cwd`: `<a-c>` flips the picker between project root
and cwd with `p:set_cwd()` + `p:find()`).

**What is on screen** (Vault tags, `<c-f>` on a row opens notes with that tag; `<a-c>` toggles
scope):

```text
╭──── Vault tags  [ all vault ] ────╮     <a-c> ->  ╭──── Vault tags  [ projects/ ] ────╮
│ >                         41/41   │               │ >                         12/12   │
│ #  project                  31    │               │ #  project                  17    │
│ #  search                   12    │  <c-f> on     │ #  q4                        6    │
╰───────────────────────────────────╯  "search" ->  ╰───────────────────────────────────╯
            ╭──── Notes · #search ────╮
            │ *  Vault Search         │   <- <C-o> returns to Vault tags as it was (resume)
```

**Vault fit:** Tags -> notes -> backlinks -> outline as a chain; scope toggles for search, tags,
tasks (vault / folder / project / this note); resume the last vault picker with its query and
toggles. Route **(a)** partly (fzf-lua has resume and can open a picker from an action
[INFERENCE]); **(c)** for action chains as config and per-picker query history.

**Risks:** pivot chains need a "back" stack the user can see (e.g. a breadcrumb in the title);
snacks has none built in [INFERENCE].

### snacks-19: Send the result set to a grouped, persistent list (trouble)

**Source:** `~/.local/share/nvim/lazy/trouble.nvim/lua/trouble/sources/snacks.lua:12-34` (modes
`snacks` and `snacks_files`: grouped by command, then by file with `{count}`, items formatted
`{text:ts} {pos}`) and `:67-115` (`open`: selected items or all, `add` to append; actions
`trouble_open`, `trouble_add`, ...); `docs/picker.md:597-624` (binding `<c-t>`); LazyVim
`snacks_picker.lua:114-139` (`<a-t>`). trouble also ships `sources/fzf.lua` for fzf-lua.

**What is on screen** (Backlinks + live search results sent to trouble):

```text
 Snacks  backlinks: Vault Search  (7)
 ├╴ * q4-roadmap.md  (2)
 │   ├╴ ship [[Vault Search]] beta                 14:3
 │   └╴ see also [[Vault Search#Ranking]]          31:9
 ├╴ * 2026-11-27.md  (1)
 │   └╴ paired on [[Vault Search]] ranking          8:12
 Snacks  search: budget tag:work  (5)                      <- added with trouble_add
```

**Vault fit:** Backlinks, live search, Broken links, tasks: keep a result set beside the code
while working through it, grouped by note. Route **(a)** already for fzf-lua via trouble's fzf
source [INFERENCE: not read], **(c)** for snacks. Rows must carry `file` + `pos`, which file rows
do.

**Risks:** two panels (vault sidebar and trouble) with overlapping roles.

### Cross-cutting observations (`snacks`)

- **Data first, text second.** Every snacks source emits items with fields (`file`, `pos`,
  `parent`, `status`, `tags`...) and formats them at render time; the searched text is built
  separately (`util.text`). The vault encodes data into the row string (`SEPARATOR`, hidden
  keyed field, ANSI) and parses it back (`key_of`, fzf-lua's `entry_to_file`). Moving the row
  description to cells + fields is the step that lets the same picker run on either backend and
  enables trees, field filters, checkbox state, multi-source dispatch.
- **Decoration is not searchable by construction.** snacks marks icons, counts, dates and
  pills `virtual`, so typing never matches them and match highlights never land on them. In the
  vault's ANSI rows, badges sit in the matched text unless fzf's `--nth` excludes them.
- **Width is resolved per window, not per list.** Flex chunks and right-aligned virtual text
  react to the window width at render time; the vault computes widths once (`columns()`) when
  it builds rows.
- **Backgrounds are allowed, deliberately.** snacks uses background pills for labels, state and
  checks, and keeps the cursor row as `cursorline`, so pills stay readable when selected. The
  vault's rule "never a background" (`picker_rows.lua:11-13`) exists because of fzf's list;
  under snacks that constraint goes away.
- **The preview is a document, not a file view.** gh's preview is a composed buffer (header of
  props, rule, rendered body, comments), and any markdown preview goes through render-markdown
  and `snacks.image`. The vault already has preview floats and a frontmatter editor that could
  supply the same header.
- **State lives in the title.** Toggles show as pills in the title template; the count, the
  selection count and a spinner sit at the right of the input. The vault already puts counts and
  timing in fzf's info line; flags have no fixed place yet.
- **One picker, several shapes.** The same source can be a float, an ivy strip, a sidebar or
  preview-in-main, switched at runtime (`<c-w>HJKL`); behaviour (auto-close, jump-close, focus)
  follows the shape. The vault has one shape for pickers and separate UIs (sidebar) for the
  persistent case.
- **What the vault has that snacks lacks:** a timing figure on every picker (`picker_speed`), one
  icon grammar enforced across all pickers (snacks mixes kind icons, file icons, gh icons per
  source), Plane-15-only glyphs for robustness, and a role layer that reads colours live from
  the scheme. Those carry over unchanged if the row description becomes cell-based: roles map 1:1
  to snacks' `hl_group` slot.

## 6. telescope.nvim, its extensions, and distribution stylings

Slice: `telescope`. Sources were shallow-cloned under `/tmp/picker-ui-research/telescope/`
(telescope.nvim, 24 extensions, base46, catppuccin, tokyonight, kanagawa, onedarkpro, kickstart,
LazyVim, AstroNvim, craftzdog/dotfiles-public, octo, yanky, telescope-luasnip). Paths below are
relative to each repo's root. "fzf 0.67" judgements come from `fzf --help` / `fzf --man` on this
machine and fzf-lua's installed source (`~/.local/share/nvim/lazy/fzf-lua`). Routes: (a) fzf-lua +
fzf 0.67 options as the vault uses them now, (b) fzf-lua with extra work, (c) another backend,
(d) a UI of its own. Icons in mockups are ASCII stand-ins: `*` for a glyph, `#` for a tag.

What I looked at on screen: egrepify's README screenshot (file title row + rule, NvChad-style
coloured title pills), telescope-frecency's score column, telescope-undo's tree rows, search.nvim's
tab strip, neoclip's dynamic preview title, dressing's telescope `vim.ui.select` (dropdown),
live-grep-args, and NvChad's bordered vs borderless telescope (nvchad.com/features/telescope.webp).
GIFs hosted on imgur/user-images only decoded to a first frame (blank) and told me nothing.

**Cross-checks, added when the sections were merged.** "The fzf-flags agent" below is
section 4. What this section left for it was tried on the installed fzf 0.67
(`echo x | fzf --filter x <flags>`: accepted by the parser, not looked at on screen):
`transform-footer` and `change-footer` (`telescope-1`); the colour names `input-bg`,
`list-bg`, `preview-bg`, `header-bg` and `footer-bg` (`telescope-2`); `--ellipsis ''` and a
`transform` bind on `up` (`telescope-4`); `transform-preview-label` on `focus`
(`telescope-5`).

---

### telescope-1: Tab strip across sibling pickers (one window, one query, several sources)

**Source.** FabianWirth/search.nvim, https://github.com/FabianWirth/search.nvim
- `lua/search/tab_bar.lua:7-79`: the strip is a separate non-focusable float (`style = 'minimal'`,
  `focusable = false`) under the prompt; each tab is ` name ` + `|`, wrapping to a new row when
  the width runs out; four states get their own group: `ActiveSearchTab` (linked from `IncSearch`),
  `InactiveSearchTab` (`Conceal`, the tab's `available()` returned false), `WaitingSearchTab`,
  `FailedSearchTab` (`tab_bar.lua:33-46, 64-67`).
- `lua/search/init.lua:135-175`: `<Tab>`/`<S-Tab>` remember the prompt text, close the picker,
  open the next tab's picker, and feed the old prompt back in (`remember_prompt`, `feedkeys`).
- README: `available` per tab (line 62), named `collections` of tabs opened by key (115-127).
- Screenshot (README `example.gif`, first frame): `Files | [Git files] | Grep | Symbols | Buffers |
  Commits |` under the prompt box, the active tab on a solid accent background.

**On screen (Backlinks collection).**
```
╭──────────────────────────── Backlinks ─────────────────────────────╮╭── Alpha launch ──────────╮
│ *  alph                                                    4/23     ││ # Alpha launch           │
│────────────────────────────────────────────────────────────────────││ status: active           │
│ *  Projects/Alpha launch:12:  see [[Alpha launch]] for scope       ││ ...                      │
│ *  Daily/2026-11-27:4:  - [ ] review [[Alpha launch]] budget       ││                          │
│ *  Areas/Work/Roadmap:31:  Q1: [[Alpha launch]], Beta pilot        ││                          │
│ *  Meetings/2026-11-20 sync:8:  owner of [[Alpha launch]] is ...   ││                          │
│                                                                    ││                          │
│  [Backlinks 23]   Forward links 9   Unlinked mentions 5   Related  ││                          │
╰────────────────────────────────────────────────────────────────────╯╰──────────────────────────╯
```
Other natural collections: `Vault tags | Tag tree`, `Broken links | Dead URLs | Link repair`,
`Weekly reviews | All reviews`, `Saved searches | Search history`, `Tasks | Task notifications`.
A dimmed tab (search.nvim's "inactive") = a source with no rows for this note (e.g. `Unlinked
mentions 0`), a spinner/"waiting" tab = a source still loading (Dead URLs does network checks).

**How the source does it.** It does not keep one picker alive: every tab switch tears the
telescope picker down and opens another, with the prompt carried over; the tab bar is redrawn by
`tab_bar.create` each time. Counts are not shown (my addition; the vault knows them cheaply).

**Vault fit / route.** (a)/(b). fzf 0.67 can draw it: put the strip in `--footer` (or `--header`)
as one ANSI-painted line, bind `tab`/`shift-tab` to `reload(...)` of the next source plus
`transform-footer`/`change-header` for the strip and `change-list-label`/`change-prompt` for the
title; the query survives a `reload` natively, so nothing needs re-feeding (better than
search.nvim). [INFERENCE: exact action names `change-footer`/`transform-footer` to be confirmed by
the fzf-flags agent; `transform-footer` appears in `fzf --man` example text, `change-header`,
`change-list-label`, `change-prompt` are listed actions.] The rows of the sibling sources differ
(file rows vs keyed rows) so each source must emit rows that the same action set understands, or
the bound action must switch the accept handler with the tab (fzf-lua `actions` keyed on the
current tab held in a Lua upvalue). `picker_rows.lua` gains: a `tab_strip(tabs, active)` painter
using roles `accent` (active, needs a background: see telescope-2), `muted` (empty source).

**Risks.** fzf-lua's builtin previewer and actions are set per picker call; reloading a different
row kind in place may need a "union" row grammar. Multi-select across tabs is lost on reload.

---

### telescope-2: Block ("borderless") styling: coloured title pills, prompt on its own background

**Source.**
- NvChad base46, `lua/base46/integrations/telescope.lua:5-54`
  (https://github.com/NvChad/base46): `TelescopePromptTitle = {fg=black, bg=red}`,
  `TelescopePreviewTitle = {fg=black, bg=green}`; style `borderless`: every `*Border` group gets
  `fg == bg` (lines vanish), `TelescopePromptNormal`/`PromptBorder`/`PromptPrefix` on `black2`
  (a lighter panel), results on `darker_black`, `TelescopeResultsTitle` fg == bg (hidden);
  style `bordered` keeps thin `one_bg3` lines but adds a green results pill and blue preview pill.
- Screenshot https://nvchad.com/features/telescope.webp: top half borderless (prompt panel a shade
  lighter, red `Oldfiles` pill over the prompt, green `File Preview` pill, no lines anywhere), bottom
  half bordered (thin dim lines, red/green/blue pills `Oldfiles`/`Results`/`File Preview`). The
  egrepify README screenshot shows the same pills (`Live Grep`, `Results`, `README.md`).
- kanagawa README "Borderless Telescope" (README.md:238-254): prompt `bg_p1`, results `bg_m1`, preview
  `bg_dim`, each border `fg == bg` of its panel: three tonal blocks, no pills.
- catppuccin `lua/catppuccin/groups/integrations/telescope.lua:23-36`: with `float.solid = true`
  (README.md:124) prompt/results/preview titles become red/lavender/green blocks.
- AstroNvim v4 recipe "NvChad Telescope Theme" (https://docs.astronvim.com/v4/recipes/telescope_theme):
  derives the same from `Normal`, `Visual`, `String`, `Error` at runtime, so it works for any scheme.
- tokyonight `lua/tokyonight/groups/telescope.lua:9-13`: the opposite school: keep borders but give
  only the prompt an accent (`TelescopePromptBorder`/`PromptTitle` orange).

**On screen (Vault tags, onedark).** `[ ]` = a background block.
```
            [ Vault tags ]                                     [ #project/alpha ]
  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓
  ▓ #  proj                              7/142 ▓   Alpha launch.md
  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓   Roadmap.md
   #  project                      31 notes        Meetings/2026-11-20 sync.md
   #  project/alpha                12 notes        Daily/2026-11-27.md
   #  project/beta                  9 notes        ...
   #  project/archive               6 notes
```
(prompt panel on a lighter bg (▓), list on the float bg, preview on a slightly darker bg; the only
"lines" are the edges between tones.)

**How the source does it.** Pure highlight groups: border characters are still drawn, but painted
`fg = bg` of their own panel, and titles get a background. Telescope has separate `Prompt*`,
`Results*`, `Preview*` Normal/Border/Title groups, which is what makes three tones possible.

**Vault fit / route.** (a) for the pills: fzf-lua's `winopts.title` accepts a chunk list
`{ {text, hl} }` (fzf-lua `lua/fzf-lua/core.lua:850-858` builds one for `title_flags`) and the
preview title has its own `hls.preview_title` (`FzfLuaPreviewTitle`, defaults.lua:2374), so
`" Vault tags "` on an accent background is a highlight change in `fzf_look.lua`. The input panel on
its own background: fzf 0.67 has `--input-border` (already used) and `fzf_colors` per section
[INFERENCE: whether fzf 0.67 colours the input section's background separately from the list
(`input-bg`/`list-bg` colour names) is for the fzf-flags agent]. The "lines vanish" half is (a):
border hl with fg == bg. Must work in `soft-paper` too: derive from groups at runtime like the
AstroNvim recipe, never hard-code. `picker_rows.lua` itself is unaffected (rows never carry a bg);
`fzf_look.lua` gains a `style = "bordered" | "block"` switch.

**Risks.** The vault currently colours from fzf-lua's `telescope` profile; NvChad-style pills need
`TelescopePromptTitle`/`TelescopePreviewTitle` to HAVE a background, which onedarkpro does not set
(`highlights/plugins/telescope.lua:10-33` sets selection/normal/border/prefix/matching only), so the
vault would define its own `VaultPickerTitle*` groups.

---

### telescope-3: Right-hand meta columns sized from the result set, auto-hidden when empty

**Source.**
- telescope `lua/telescope/pickers/entry_display.lua:66-145`: `entry_display.create{separator,
  items = { {width=N}, {width=N, right_justify=true}, {remaining=true} }}` then
  `displayer{ {text, hl}, ... }`; width may be a fraction of the results window (resolved at
  first draw from `nvim_win_get_width(results.winid)`, lines 72-78); `separator_hl` paints the
  separators, `hl_chars` paints single characters (frecency paints every `/` with
  `TelescopePathSeparator`, `lua/frecency/entry_maker.lua:38`).
- telescope-orgmode `lua/telescope-orgmode/entry_maker/headlines.lua:26-72, 93-180`: widths of
  location, property, tags, TODO and priority columns are the MAX over the current results;
  a column whose max is 0 is not inserted at all ("auto-hide: 0 width = column hidden", line 58);
  `show_properties` adds user-chosen property columns with `max_width`, `highlight`; the headline
  itself is painted `@org.headline.level<N>`. `lib/ordinal.lua:3-5`: the order of fields in the
  SEARCH string is configurable, separate from the display order.
- telescope-file-browser `make_entry.lua:44-78, 167-186`: `display_stat = {mode, size, date}` as
  right-justified columns whose widths are subtracted from the window width before the path is
  truncated; a `VimResized` autocmd recomputes (`make_entry.lua:99`); doc
  `doc/telescope-file-browser.txt:116-125` (per-stat `{width, display, hl}`).
- octo.nvim `lua/octo/pickers/telescope/entry_maker.lua:54-101`: `#number` (TelescopeResultsNumber)
  | state icon | title | trailing greyed "stack" column.

**On screen (Related notes).**
```
╭──────────────────────────────── Related notes ─────────────────────────────────╮
│ *  relat                                                              8/41      │
│────────────────────────────────────────────────────────────────────────────────│
│ *  Projects/Alpha launch      active   #project/alpha #q1        12 <-   2d     │
│ *  Areas/Work/Roadmap                  #roadmap                   7 <-   3w     │
│ *  Meetings/2026-11-20 sync   done     #meeting #project/alpha    3 <-  8d     │
│ *  Daily/2026-11-27                    #daily                     1 <-   1d     │
│    Resources/Pricing model    draft                               0 <-   5mo    │
╰─────────────────────────────────────────────────────────────────────────────────╯
     title column             status   tags (max 26, cut "…")  backlinks  age
                              (hidden when no row has a status)
```
For Outline the right column is "words under this heading" or "open tasks"; for Tasks: due date
right-justified, priority, project; for Saved searches: hit count and last run.

**How the source does it.** Two passes: compute widths over the list, then format each entry.
Highlights are extmarks over byte ranges returned by the displayer, never ANSI.

**Vault fit / route.** (a). fzf 0.67 can draw it: ANSI-padded fixed-width cells are just text;
`picker_rows.columns()` already pads to the widest cell. What it gains: (1) `right_justify` per
column (`pad_left` exists, `columns()` does not use it), (2) a `max` per column with `truncate()`,
(3) auto-drop of a column that is empty in every row, (4) a target width so the last column ends
at the list's right edge: the vault knows the float size (80% x 50%) before opening, so it can
compute it; on resize fzf will not reflow (telescope re-runs its displayer; file-browser even has a
`VimResized` hook). Matching: meta columns become searchable unless excluded; keep `--nth` on the
title field (orgmode's lesson: display order != search fields).

**Risks.** Width depends on layout (side-by-side vs stacked under ~120 cols) and the preview toggle;
a stale width leaves a ragged right edge. Tag pills with backgrounds are not possible under the
"never a background" rule; the tag column stays coloured text.

---

### telescope-4: Results grouped under file title rows with a full-width rule

**Source.** fdschmidt93/telescope-egrepify.nvim, https://github.com/fdschmidt93/telescope-egrepify.nvim
- README.md:9 ("separate filenames as 'section titles' (inspired by consult.el)"), screenshot
  README.md:16: `README.md ─────────────` title row (icon + name in `Title` colour + a rule to the
  right edge), then `50: require(...)` rows indented, line numbers in `Constant` colour.
- `lua/telescope/_extensions/egrepify/entry_maker.lua:207-230` `title_display`: devicon + path +
  `title_suffix`; `config.lua:8`: `title_suffix = " " .. string.rep("─", 1000)` (the rule is just
  1000 box characters cut by the window), painted `EgrepifySuffix`.
- `config.lua:60-73`: `move_selection_next/previous/better/worse` are enhanced so that landing on a
  `kind == "begin"` entry moves once more: the cursor never rests on a title.
- `picker.lua:28-36`: an "empty" sorter that keeps rg's order (titles stay above their matches).

**On screen (live search, query `budget`).**
```
╭───────────────────────────────── Live search ──────────────────────────────────╮
│ *  budget                                          23 matches in 9 files  14ms  │
│────────────────────────────────────────────────────────────────────────────────│
│ *  Projects/Alpha launch  3 ───────────────────────────────────────────────────  │
│      12  Total budget is 40k, split across [[Q1 plan]]                          │
│      48  - [ ] confirm budget with finance  #task                               │
│      77  > [!warning] budget overrun risk                                       │
│ *  Daily/2026-11-27  1 ────────────────────────────────────────────────────────  │
│       4  - [ ] review [[Alpha launch]] budget                                   │
│ *  Areas/Work/Roadmap  2 ──────────────────────────────────────────────────────  │
╰─────────────────────────────────────────────────────────────────────────────────╯
```
Also Backlinks (title = linking note, children = each context line), Footnotes (title = note,
children = definitions), Broken links (title = source note), Tasks (title = note or project).

**How the source does it.** rg `--json` gives `begin` and `match` events; `begin` becomes a title
entry with `ordinal = filename`; matches are ordinary entries. The sorter does not reorder.

**Vault fit / route.** (a)/(b). The vault already has group header rows in advanced search
(`search_group.lua:37`, `HEADER_PREFIX`), so what is new: the rule suffix and match count on the
title, children indented with a right-aligned line number column instead of `file:line:` on every
row, and the same grouping in live search and Backlinks. fzf 0.67 can draw the rows (a long `─`
run with `--ellipsis ''` [INFERENCE: flag exists, `fzf --man` line 604; behaviour with ANSI to be
checked]); skipping titles on up/down needs a `transform` bind on `up`/`down` that re-issues the move
when `{}` starts with the header marker (b) [INFERENCE]. Fuzzy filtering in fzf drops titles whose
text does not match (telescope avoids this with its no-op sorter; in fzf the vault would use
`--disabled` + rg-side filtering, which live search already does). Child rows must remain
openable: hide `path:line:` in a hidden field (`--with-nth`) like `outline.lua:79-80` does.
`picker_rows.lua` gains `group_title(icon, text, count)` (with rule) and an "indented child" row.

**Risks.** With fuzzy filtering over static lists (Backlinks), a title row vanishes when only its
children match; need `--nth` matching that includes the title text in every child, or a non-fuzzy
mode. Selection-to-file parsing must ignore title rows (search_group already does `is_header`).

---

### telescope-5: Preview title as a fact line about the current row

**Source.**
- nvim-neoclip `lua/neoclip/telescope.lua:170-183, 268-270`: the previewer's `dyn_title` returns
  `linewise (4 lines)` / `charwise` / `blockwise` for the selected yank; the README screenshot shows
  the preview box titled ` linewise (4 lines) ` while the results box is ` Results ` and the
  prompt box is ` Pick new entry for register '"' `.
- telescope `lua/telescope/previewers/buffer_previewer.lua:1094-1099` (picker-of-pickers):
  `dyn_title = "<picker title> ─ <its query>"`.
- telescope `lua/telescope/config.lua:464-472` `dynamic_preview_title` (full filename);
  `pickers.lua:1215-1218` calls `preview.border:change_title(new_title)` on every selection change.

**On screen (Backlinks, preview of the selected linking note).**
```
╭──── Backlinks ───────────────────────╮╭─ Roadmap  ·  active  ·  7 <-  ·  3 open tasks  ·  3w ─╮
│ *  road                       3/23   ││ ## Q1                                                 │
│──────────────────────────────────────││ - [[Alpha launch]] ships Feb 3                        │
│ *  Areas/Work/Roadmap:31: Q1: [[A... ││ - Beta pilot                                          │
│ *  Projects/Beta pilot:5: after [[...││                                                       │
╰──────────────────────────────────────╯╰───────────────────────────────────────────────────────╯
```
For a task row: `due Fri 28 Nov · overdue 2d · every week`; for a tag: `#project/alpha · 12 notes
· 3 children`; for a heading in Outline: `h2 · 340 words · 2 open tasks`.

**How the source does it.** A previewer method returning a string; telescope re-titles the
preview border on each move.

**Vault fit / route.** (a)-(b). fzf-lua's builtin previewer computes its title through
`previewers.builtin.title_fnamemodify` (fzf-lua `lua/fzf-lua/defaults.lua:364`, default
`path.tail(s)`); a vault function there can look the path up in the vault index and return the
fact line, so file-row pickers get it with one option. For keyed rows, fzf 0.67's
`--preview-label` plus a `transform-preview-label` bind on `focus` can do it (fzf draws it;
fzf-flags agent to confirm). `picker_rows.lua` gains a `facts(note)` formatter shared by titles and
columns (so telescope-3 and this read the same data).

**Risks.** The title is plain text in nvim's float title (chunks can be coloured, but long lines get
cut by the border width); keep facts ordered by importance.

---

### telescope-6: Cursor-anchored mini picker for "insert something here" flows

**Source.**
- telescope `lua/telescope/themes.lua:72-93` `get_cursor`: `layout_strategy = "cursor"`, 80 x 9,
  `results_title = false`, prompt and results fused (prompt borderchars with an open bottom, results
  starting with `├`/`┤`); `layout_strategies.lua:565-` (`cursor` strategy, optional preview to the
  right when there is room).
- dressing.nvim README.md:324-345 `select.get_config(opts)`: per `opts.kind` choose backend and
  `relative = 'cursor'`; `lua/dressing/select/telescope.lua:7-60` a kind-specific displayer
  (codeaction: index | title | client columns).
- kickstart.nvim `init.lua:604-607`: `current_buffer_fuzzy_find(get_dropdown{winblend=10,
  previewer=false})`: small, previewless dropdown for in-buffer jumps.

**On screen (insert link after typing `[[`).**
```
  The launch depends on [[|
                          ╭─ Link ──────────────────────────────────────╮
                          │ *  alp                               4/612   │
                          │──────────────────────────────────────────────│
                          │ *  Alpha launch            #project/alpha     │
                          │ *  Alpha launch#Budget     heading            │
                          │ *  Alpaca notes            alias: llamas      │
                          │ +  Create "alp"                               │
                          ╰──────────────────────────────────────────────╯
```
Also: pick a tag at cursor, insert template, choose callout type, pick a date for `due:`.

**How the source does it.** A layout strategy that positions the floats relative to the cursor
cell, flipping above the line when there is no room below.

**Vault fit / route.** (a). fzf-lua supports `winopts.relative = "cursor"` with `row`/`col`
(it ships `spell_suggest` that way, fzf-lua `defaults.lua:2091-2097`), so a vault "insert" picker
can open as a 50 x 10 float under the cursor with `previewer = false`. Needs no new row grammar;
gains a compact variant of `fzf_look` (no preview, title-only, smaller). The `+ Create "alp"` row
borrows telescope-file-browser's `create_from_prompt` (README.md:202).

**Risks.** blink.cmp may already offer `[[` completion; the picker is for richer choices (headings,
aliases, create). Near the bottom of the screen the float must flip above.

---

### telescope-7: Drill-down with a breadcrumb prompt and a "back" key

**Source.**
- telescope-file-browser: `prompt_path = true` shows the current relative path AS the prompt
  prefix (`lua/telescope/_extensions/file_browser/picker.lua:136, 189`, `utils.lua:133`);
  `<C-g>` goto_parent_dir, `<C-w>` goto_cwd, `<C-f>` toggle file/folder browser (README.md:199-215).
- telescope-orgmode README.md:27-29 "Tag Search: pick a tag, then browse the headlines that carry
  it. `<C-t>` returns to the tag list"; `adapters/telescope.lua:66-90` swaps finder and calls
  `prompt_border:change_title(title)` in place.
- telescope-lazy README.md:198-206: `<C-f>`/`<C-g>` pivot from a plugin to find-files/live-grep
  scoped to it; `<C-b>` "open lazy plugins picker" returns to the list.

**On screen (Tag tree as drill-down).**
```
╭───────────────────────────────── Tag tree ─────────────────────────────────────╮
│ #project/alpha/ >                                                     4/4      │
│────────────────────────────────────────────────────────────────────────────────│
│ ..   up to #project                                                            │
│ #    design            5 notes                                                 │
│ #    budget            3 notes                                                 │
│ *    Alpha launch      (tagged #project/alpha)                                 │
│ *    Kickoff notes     (tagged #project/alpha)                                 │
│  <CR> enter / open   <BS> on empty prompt: up   <C-t> back to tag list          │
╰─────────────────────────────────────────────────────────────────────────────────╯
```
Same pattern: Saved search -> its results -> back; Weekly review -> its days -> back; Vault
Command category -> commands -> back.

**How the source does it.** One picker whose finder is replaced (`picker:refresh(new_finder)`)
while the prompt prefix/title is rewritten; parent state is remembered in Lua.

**Vault fit / route.** (a)/(b). fzf 0.67: `reload` + `change-prompt` (the breadcrumb is the
prompt) + `change-list-label`; `<BS>` on an empty query going up needs a `transform` that checks
`$FZF_QUERY` [INFERENCE]. Or (b): fzf-lua re-opens the picker with the new level and
`query = last_query` for "back". `picker_rows.lua` gains a `parent_row()` (`..`) and children
counts; Tag tree is today a flat tree list, this makes it navigable.

**Risks.** Fuzzy search inside a level only sees that level; users may expect "search the whole
tree" (offer a key to flatten, like file-browser's `auto_depth`).

---

### telescope-8: Active filters as pills in the title, plus an in-picker toggle menu

**Source.**
- telescope-menufacture `lua/telescope/_extensions/menufacture.lua:133-162`: each toggle's
  `state_short(opts)` (an acronym, `snake_to_acronym`, lines 288-300) is appended to the prompt
  title as `Find Files [h ni]`; `<C-^>` opens a second picker listing the toggles (README "Menus
  available by default": toggle hidden, change glob, search in directory...). Picking one relaunches
  the original picker with the prompt preserved (`default_text = opts.prompt_value`, line 259).
- telescope-orgmode `lib/state.lua:51-87`: title context `Headlines [tag:work] [file:inbox.org]`.
- fzf-lua itself (installed): `core.lua:822-865` `set_title_flags` appends ` h `/` i `/` f `
  chunks painted `FzfLuaTitleFlags` (link `CursorLine`) to the title for `--hidden`, `--no-ignore`,
  `-L`.
- LazyVim `lua/lazyvim/plugins/extras/editor/telescope.lua:167-176, 213-214`: `<a-i>`/`<a-h>`
  relaunch find_files with `no_ignore`/`hidden` and `default_text = current line`.

**On screen (Live search with filters).**
```
╭──── Live search [ archived ] [ in:Projects ] [ by:tag ] [ regex ] ────╮
│ *  budget                                   23 matches in 9 files     │
│───────────────────────────────────────────────────────────────────────│
│   ...                                                                 │
╰───────────────────────────────────────────────────────────────────────╯
  <C-o> filter menu:
  ╭─ Live search filters ─────────────────────────╮
  │ [x] include archived            <A-a>         │
  │ [ ] only current folder         <A-f>         │
  │ [x] regex                       <A-r>         │
  │     group by: none tag folder type   <A-g>    │
  │     folder: Projects             (pick...)    │
  ╰───────────────────────────────────────────────╯
```

**How the source does it.** State lives in the picker opts; a toggle reopens the picker with the
changed opts and the old prompt; the title is recomputed from state.

**Vault fit / route.** (a) for pills (fzf-lua title chunks, same mechanism as its own
`title_flags`), (a)/(b) for the menu: a second fzf-lua picker (keyed rows with `[x]` cells) that
reopens the first with `query`. The vault's advanced search already has filters and a query
language; the new part is making the active state visible in the title and offering a menu instead
of syntax. `picker_rows.lua` gains `pill(text, role)` for titles (title chunks can have
backgrounds, rows cannot).

**Risks.** Filters expressed both as query tokens (telescope-11) and as menu state can disagree;
pick one source of truth (menufacture keeps state outside the prompt).

---

### telescope-9: Picker history: resume any recent vault picker with its query

**Source.**
- telescope `lua/telescope/config.lua:565-594` `cache_picker = {num_pickers, limit_entries,
  ignore_empty_prompt}`; `builtin.pickers` (`lua/telescope/builtin/init.lua:295-303`) lists cached
  pickers; rows `prompt_title │ query` (`make_entry.lua:908-931`, separator ` │ `, title column
  0.5 wide); its previewer shows the cached RESULT LIST of that picker, with multi-selections
  re-marked (`buffer_previewer.lua:1083-1110`), titled `title ─ query`.
- `builtin.resume` (`builtin/init.lua:283-292`); craftzdog's current config binds `;;` to
  `Snacks.picker.resume` (`dot_config/nvim/lua/craftzdog/plugins/keymaps.lua:118`).

**On screen.**
```
╭──────── Vault pickers ────────╮╭──────── Live search ─ budget ────────────────╮
│ *  bud                  3/9   ││ *  Projects/Alpha launch:12: Total budget... │
│───────────────────────────────││ *  Daily/2026-11-27:4: - [ ] review ...      │
│ *  Live search    │ budget  2m││+*  Areas/Work/Roadmap:31: Q1 budget ...      │
│ #  Vault tags     │ proj   14m││                                              │
│ *  Backlinks      │ (Alpha) 1h││                                              │
│ !  Broken links   │         1h││                                              │
╰───────────────────────────────╯╰──────────────────────────────────────────────╯
```

**How the source does it.** On close, the picker object (finder results, prompt, multi-selection)
is pushed to a bounded list; resuming re-creates windows from it.

**Vault fit / route.** (b). fzf-lua has a single `resume`; a vault history needs its own store of
`{picker name, opts, query, selected key, time}` and re-invokes the picker with `query` (results
re-computed, not cached, which is fresher). The preview pane can show a text snapshot of the top
rows saved at close. Rows: keyed rows with columns (picker | query | age). `picker_rows` gains
nothing new beyond telescope-3's columns.

**Risks.** Re-running is not identical to telescope's cache (data may have changed); context
pickers (Backlinks of WHICH note) must store their subject.

---

### telescope-10: "Why is this here" score column

**Source.**
- smart-open.nvim `lua/telescope/_extensions/smart_open/display/make_display.lua:29-44`: with
  `show_scores = true` (README.md:184-186) each row starts with a breakdown
  `total:M<match> N<name> F<frecency> R<recency> O<open> P<proximity>/<project>`.
- telescope-frecency `lua/frecency/entry_maker.lua:79-120`: `show_scores` adds right-aligned score
  (and index, fuzzy score) columns painted `TelescopeFrecencyScores`; README screenshot: a teal
  number column (29900, 21600, 14696 ...) left of the path.

**On screen (Related notes, explain mode toggled with `<A-s>`).**
```
│ 92  L3 T2 B1 M0   *  Projects/Alpha launch      shares [[Q1 plan]] [[Budget]], #project/alpha │
│ 71  L1 T2 B2 M0   *  Areas/Work/Roadmap         links here twice, #roadmap #q1               │
│ 40  L0 T1 B0 M2   *  Meetings/2026-11-20 sync   mentions "alpha launch" (unlinked) x2        │
   L = shared links, T = shared tags, B = backlinks, M = unlinked mentions
```
Frecency/recent notes: `visits 14 · last 2h · score 310`.

**How the source does it.** Score components are computed for ranking anyway; display is a
formatting switch.

**Vault fit / route.** (a). fzf 0.67 draws it as a leading padded column; keep it out of matching
via `--nth`. Toggling it live means rebuilding rows (`reload`). `picker_rows` gains a numeric
right-justified cell style (`line_nr`/`muted` roles exist).

**Risks.** Noise by default; it belongs behind a toggle (both sources default to off).

---

### telescope-11: Filter tokens in the prompt with Tab completion

**Source.**
- telescope-frecency doc `doc/telescope-frecency.txt:84-100`: `:workspace_tag:` anywhere in the
  query filters to that workspace; with `enable_prompt_mappings` (562-570) `<Tab>`/`<S-Tab>` after
  `:` cycles tag names; `show_filter_column` (746-757) prints the active workspace before paths.
- telescope-egrepify README.md:21-60: prefixes `#lua,md` (extension glob), `>conf` (folder glob),
  `&egrep` (file-name glob), toggled with `<C-z>`; `<C-a>` AND, `<C-r>` permutations (162-164).
- telescope-live-grep-args README.md:20, 154-159, 192-194: `<C-k>` `quote_prompt()` turns `foo`
  into `"foo" `, `<C-i>` into `"foo" --iglob `.

**On screen (Recent notes with a token).**
```
│ *  :pinned: alp|                                              2/58                │
│   completion:  :pinned:  :today:  :project/alpha:  :daily:                         │
│ *  Projects/Alpha launch        pinned                                             │
│ *  Projects/Alpha/Design        pinned                                             │
```
Live search: `budget #project/alpha >Projects` with `<Tab>` after `#` completing tags and after `>`
completing folders; `<C-k>` quotes the term and appends ` tag:`.

**How the source does it.** The prompt is parsed on every keystroke; tokens are removed from the
fuzzy query and turned into finder arguments; Tab is remapped in insert mode only while the cursor
sits in a token.

**Vault fit / route.** (b). The vault already has a search query language with filters; new is
(1) token completion inside the prompt (fzf has no completion popup; a `tab` bind with
`transform-query` can cycle candidates [INFERENCE]), (2) tokens in non-search pickers (recent,
tasks, tags), (3) an echo of active tokens in a column (frecency's filter column) or in the title
(telescope-8).

**Risks.** Tab is fzf's multi-select key; rebinding conflicts with multi-select pickers.

---

### telescope-12: Several "insert" verbs per row, not only "open"

**Source.**
- telescope-bibtex README.md:55-56, 99-104: `<CR>` inserts the citation key, `<C-e>` the full
  entry, `<C-c>` a formatted citation from `citation_format = '{{author}} ({{year}}), {{title}}.'`;
  `<C-f>` asks which field to insert.
- telescope-orgmode README.md:33 "Insert Link: search a headline or file and insert an org link at
  the cursor"; telescope `builtin.symbols` inserts the chosen symbol (`builtin/init.lua:325`).

**On screen (Notes picker footer).**
```
│ *  Alpha launch                #project/alpha                                     │
│ *  Alpha launch#Budget         heading                                            │
│────────────────────────────────────────────────────────────────────────────────── │
│ <CR> open  <C-l> [[link]]  <C-y> [[link|alias]]  <C-e> ![[embed]]  <C-r> > quote  │
```

**How the source does it.** Extra mappings on the same picker, each a different action on the
selected entry; formats are templates.

**Vault fit / route.** (a). fzf-lua `actions` table per picker; the footer line is fzf 0.67
`--footer` or the existing `--header` (command palette already has `--header` text,
`command_palette.lua:334`). `picker_rows` gains a `keyhints({ {key, label}, ... })` painter (roles
`keymap` and `muted` exist).

**Risks.** Key budget inside fzf (many Ctrl keys already bound by fzf-lua).

---

### telescope-13: Tree connectors drawn in the rows

**Source.** debugloop/telescope-undo.nvim `lua/telescope-undo/init.lua:139-155`: rows prefixed with
`├╴`, `└─`, `┆` to show undo branches; `entry_format = "state #$ID, $STAT, $TIME"` (README.md:124,
`$STAT` = `+1 -1`, `$TIME` = "4 days ago"). Screenshot: left list with branch glyphs, right preview a
delta-rendered diff.

**On screen (Outline).**
```
│ 1  Alpha launch                                                    │
│ ├─ 2  Scope                                         3 tasks        │
│ │  ├─ 3  In scope                                                  │
│ │  └─ 3  Out of scope                                              │
│ ├─ 2  Budget                                        1 overdue      │
│ └─ 2  Timeline                                                     │
```
Also Tag tree (hierarchical tags), Weekly reviews -> days, task subtasks, footnote refs.

**How the source does it.** Prefix strings computed from the tree before entries are made; the
picker sorts ascending and the search string excludes the glyphs.

**Vault fit / route.** (a). Plain text; fzf draws it. With a non-empty query the connectors of
filtered-out siblings are wrong (telescope-undo has the same flaw); either dim connectors while
filtering or switch to indentation only when the query is non-empty (reload on `change`).
`picker_rows` gains `tree_prefix(depth, is_last, ancestors_last)` painted `muted`.

**Risks.** Box characters width-1 in every font? (they are BMP, not Nerd Font; safe).

---

### telescope-14: Keymap strip on demand inside the picker

**Source.** telescope `lua/telescope/actions/init.lua:1256-1400` `actions.which_key`, bound to
`<C-/>` in insert and `?` in normal (`lua/telescope/mappings.lua:172-173`): a full-width float placed
at the screen edge AWAY from the prompt, columns `mode key -> action name` (widths `keybind_width
= 7`, `name_width = 30`, separator ` -> `), title `Insert Mode Keymaps`; pressing the key again
closes it. telescope-file-browser README.md:191-193 relies on it for discoverability.

**On screen.**
```
╰──────────────────────────────── Backlinks ─────────────────────────────────╯
─────────────────────────── Insert Mode Keymaps ───────────────────────────────
  <CR>   -> open                <C-v>  -> open in vsplit     <C-l> -> insert [[link]]
  <C-q>  -> send to sidebar     <Tab>  -> next source tab   <A-s> -> explain scores
  <C-d>  -> preview down        <C-u>  -> preview up        <C-/> -> close this help
```

**How the source does it.** Collects the picker's attached mappings with their `desc` and lays them
out in N columns.

**Vault fit / route.** (a)/(b). fzf 0.67: a multi-line painted `--header` hidden by default and
`toggle-header` on `ctrl-/` [INFERENCE: hide-header/toggle-header exist in `fzf --man`]; the vault
already writes header text in the palette and search. Or (b) a float like telescope's. Rows come
from the same table that defines the actions (one source of truth).

**Risks.** Header height steals list rows; fine when toggled.

---

### telescope-15: "Add" pickers ranked by vault usage, already-present items marked

**Source.**
- piersolenski/import.nvim (formerly telescope-import) README.md:27, 30: candidates are the imports
  already used in the project, "sorted by frequency of use", and imports already present in the
  current file are excluded.
- prochri/telescope-all-recent.nvim README.md:3-7, 140-160, 185-186: frecency/recency sorting for ANY
  picker, including `vim.ui.select` keyed by `kind` or prompt, by wrapping the sorter and recording
  the confirmed entry.

**On screen (Add tag to current note).**
```
╭─────────────── Add tag  ·  Alpha launch ───────────────╮
│ #  pro                                         5/142   │
│────────────────────────────────────────────────────────│
│ #  project/alpha        on this note   41 uses         │   (dimmed, not pickable)
│ #  project              recent         88 uses         │
│ #  project/beta                        19 uses         │
│ #  process                              6 uses         │
│ +  Create #pro                                         │
╰────────────────────────────────────────────────────────╯
```

**How the source does it.** Counts come from a scan; recency from a small DB of picks per picker.

**Vault fit / route.** (a). Rows are data choices; fzf keeps input order with `--tiebreak=index`
(or `--no-sort` before typing) so usage ordering survives. The vault already has frecency data for
notes; extend it to "picks per picker". `picker_rows` gains a `disabled` row style (`muted` role) and
the actions must refuse it.

**Risks.** fzf cannot make a row unselectable; the action must no-op with a message.

---

### telescope-16: Mark open, alternate and current notes; dim instead of hide

**Source.**
- smart-open `make_display.lua:15-27`: `open_buffer_indicators = {previous = "•", others = "∘"}`
  (README.md:202) before the icon; `:93-94` the current file's row is painted `Comment` (kept but
  dimmed).
- telescope-frecency: `hide_current_buffer` (doc 580-586) and loaded buffers painted
  `TelescopeBufferLoaded` (`entry_maker.lua:145`).

**On screen (Recent notes).**
```
│ o  *  Daily/2026-11-28            open, current  (dimmed)             │
│ .  *  Projects/Alpha launch       alternate (<C-^>)                    │
│ o  *  Areas/Work/Roadmap          open                                 │
│    *  Meetings/2026-11-20 sync                                         │
```

**Vault fit / route.** (a). Two-char gutter cell computed from `nvim_list_bufs()` at build time;
`picker_rows.file_row` takes it as a badge. Note: the vault has no pointer gutter, so this column
also gives the list a stable left edge.

**Risks.** Badges must not look like `[digits]` (fzf-lua buffer parsing, `picker_rows.lua:403`).

---

### telescope-17: Preview as a report card, not only the file

**Source.**
- octo.nvim `lua/octo/ui/writers.lua:960-` `write_details`: the issue/PR preview starts with
  label/value lines (`Repo:`, `Created by:` with an author "bubble", state, labels as bubbles) painted
  `OctoDetailsLabel`/`OctoDetailsValue`, then the body.
- telescope-lazy `lua/telescope/_extensions/lazy/picker.lua:48-63`: the preview of a plugin is its
  README with `wrap` on; results titled `Installed plugins`.

**On screen (Broken links preview).**
```
╭─ Roadmap ─────────────────────────────────────────────╮
│ type     project        status  active                │
│ tags     #roadmap #q1                                  │
│ links    14 out  ·  7 in  ·  2 broken                  │
│ tasks    3 open  ·  1 overdue (Budget review, 26 Nov)  │
│ ──────────────────────────────────────────────────────│
│ 31  Q1: [[Alpha launch]], [[Beta pilto]]   <- broken   │
│     did you mean: Beta pilot (0.91), Beta plan (0.72)  │
╰───────────────────────────────────────────────────────╯
```

**How the source does it.** A buffer previewer that writes lines and extmark highlights instead of
reading a file.

**Vault fit / route.** (b). fzf-lua custom previewer class (extends builtin) that prepends a card
to the buffer; render-markdown/md-render are installed and could render the body. The vault already
has preview floats and a frontmatter editor; the card is the same data in the picker.

**Risks.** The card pushes the matched line down; jump-to-line in preview must offset it.

---

### telescope-18: Layout presets per picker kind and a key that cycles them

**Source.**
- telescope `themes.lua:104-133` `get_ivy`: `bottom_pane`, height 25, only a rule above the prompt
  (`prompt = {"─"," "," "," ","─","─"," "," "}`), results borderless, preview boxed on the right;
  `layout_strategies.lua:865-` (`bottom_pane`).
- `config.lua:203-217` `cycle_layout_list` (strings or `{layout_strategy, layout_config,
  previewer}` tables), `actions/layout.lua:108-145` `cycle_layout_next/prev`, `:21` `toggle_preview`;
  `layout_strategies.lua:780-800` `flex` flips at `flip_columns`/`flip_lines`; `layout_config.mirror`
  and `anchor` (`layout_strategies.lua:190-195`).

**On screen (Tasks in ivy).**
```
 (editor content above, still visible)
──────────────────────────────────── Tasks ─────────────────────────────────────────────────
 *  over|                                                                          3/57
 !  [ ] Budget review            due 26 Nov  overdue 2d   Projects/Alpha launch:48
 !  [ ] Send invoices            due 27 Nov  overdue 1d   Areas/Finance:12
 o  [/] Draft Q1 OKRs            due 30 Nov               Areas/Work/Roadmap:60
                                                     ╭───── preview ─────────────────╮
```
Cycle: centred side-by-side -> stacked -> ivy -> no preview, `<A-p>`, remembered per picker.

**How the source does it.** Layouts are named strategies with config; the picker re-lays its windows
on `cycle_layout_next` without closing.

**Vault fit / route.** (a). fzf-lua ships an `ivy` profile (fzf-lua `profiles/ivy.lua:57` uses a
`botright new` split); fzf 0.67's `change-preview-window(right|down|hidden)` rotation cycles the
preview position without reopening. Wide-row pickers (Tasks, live search, Dead URLs) gain the most
from full-width ivy; small selections from telescope-6.

**Risks.** Two looks to keep unified; the ivy split shifts the editor layout.

---

### Cross-cutting observations (`telescope`)

1. **Display text and search text are separate.** Every telescope entry has `display` and
   `ordinal`; orgmode makes the ordinal field order configurable (`lib/ordinal.lua:3-5`). The vault
   has this only for hidden keys (`--with-nth`); once rows gain meta columns (telescope-3, 10, 16)
   each picker should state which fields `--nth` matches.
2. **Widths come from the data, not from constants.** orgmode/frecency/file-browser compute column
   widths over the current results and drop empty columns. `picker_rows.columns()` already pads to
   the widest cell; right-justification and auto-hide are the missing half.
3. **State is visible.** Title flags (menufacture, fzf-lua's own `title_flags`), title context
   (orgmode), dynamic preview titles (neoclip), tab states (search.nvim). The vault shows counts and
   timing in the info line but not which filters/mode are on.
4. **Pickers chain and come back.** orgmode tags -> headlines -> `<C-t>`, telescope-lazy `<C-b>`,
   file-browser parent dir, search.nvim tabs, `builtin.pickers`. Vault pickers are mostly one-shot;
   its data is a graph (tags, links, backlinks) that invites drilling and returning.
5. **Prompt text survives a mode switch.** search.nvim re-feeds it, LazyVim passes `default_text`,
   menufacture `prompt_value`. In fzf, `reload` keeps the query for free; the vault should prefer
   in-place reload over reopen.
6. **Colour lives in highlight groups, with backgrounds.** Distributions style telescope only through
   groups (Prompt/Results/Preview x Normal/Border/Title). The vault's rule "rows never carry a
   background" is right for fzf rows, but titles and tab strips are nvim float chunks and CAN carry
   backgrounds; that is where block styling (telescope-2) and pills belong. Derive colours from
   existing groups at runtime (AstroNvim recipe) so `soft-paper` keeps working.
7. **The vault already has what telescope extensions lack:** a timing/summary info line
   (`picker_speed.lua`), one row grammar for ~25 pickers (telescope extensions each invent their own
   displayer, which is why they look different from each other), live colour lookup for both
   schemes, and group header rows in advanced search. Images in the preview are likely already
   available: fzf-lua's builtin previewer has `snacks_image = { enabled = true }`
   (fzf-lua `defaults.lua:366`) [INFERENCE: not tested in the vault's attachment pickers].
8. **What needs telescope-like extmark rendering and fzf cannot do:** per-row background blocks
   (tag pills with bg), unselectable rows, and reflowing columns on resize. Everything else above is
   reachable with ANSI rows, fzf labels/header/footer and fzf-lua window titles.

## 7. Other pickers (mini.pick, fff.nvim, nvim-deck, namu, television, ...)

Covers: mini.pick / mini.extra / mini.visits / mini.files, fff.nvim, nvim-deck, namu.nvim,
television + tv.nvim, vim-clap, LeaderF, ddu.vim (+ ddu-ui-ff / ddu-ui-filer), fzfx.nvim,
smart-open.nvim, arrow.nvim, snipe.nvim, blink.cmp menu `draw`, blink.pick, wilder.nvim, navi,
zk, nb, oil.nvim, fyler.nvim, neo-tree fuzzy finder, yazi.nvim, gum, peco, fzy, snap, pickme.

Sources were shallow-cloned to `/tmp/picker-ui-research/others/<repo>/`, so file paths below are
relative to that directory unless they start with `~/.local/share/nvim/lazy/` (installed plugins).
`fzf(1)` line numbers are from `fzf --man` of the installed fzf 0.67, saved as
`/tmp/picker-ui-research/others/fzf-man.txt`.

Route letters: (a) fzf-lua + fzf 0.67 options as the vault uses them now,
(b) fzf-lua with extra work, (c) another backend, (d) a UI of its own.

---

### others-1: Keep the ancestors while you filter (hierarchical results)

**Source**
- namu.nvim, https://github.com/bassamsdata/namu.nvim: `lua/namu/selecta/selecta.lua:95-133`
  (after matching, walk `opts.parent_key(item)` upward and add every ancestor to the include set),
  `:146-170` (rows are emitted in ORIGINAL order, and each is tagged with
  `item.is_direct_match`), `lua/namu/selecta/ui.lua:780-800` (the cursor goes to the best
  *direct* match, not to row 1), `lua/namu/core/symbol_utils.lua:412-470` (the same for kind
  filters, which also counts `parent_count`), `doc/Namu_config.md:179,183,192`
  (`preserve_hierarchy = true` is the default for symbols, watchtower, diagnostics and calls).
  Screenshot (README:179, tree guides): a narrow float beside the code shows the symbol tree with
  dotted tree guides, the current row has a background and a small triangle marker, and the
  count `29/29` sits in the bottom border.
- neo-tree.nvim `doc/neo-tree.txt:440-451`: `/` = `fuzzy_finder` "filter the tree recursively";
  up/down move in the filtered tree, Enter opens and clears the filter.
- fzf 0.67 itself: `--raw` "non-matching items are also displayed in a dimmed color"
  (fzf-man:530), colour slot `nomatch` (fzf-man:270), `down-match` / `up-match` jump between
  matches only (fzf-man:1663, 1790), `best` (fzf-man:1616), `toggle-raw` (fzf-man:1744),
  `--gutter-raw` (fzf-man:587).

**On screen** (Tag tree, query `meet`)
```
+- Tag tree --------------------------------------------------------------------+
| #  meet                                                       4 tags  9 notes |
|-------------------------------------------------------------------------------|
|  [-] work                                                    (0/31)           |
|   |  [-] work/meetings                                        (6/9)           |
| > |   |   *  work/meetings/standup                            (2/2)           |
|   |   `-  *  work/meetings/retro                              (1/1)           |
|  [-] people                                                  (0/12)           |
|   `-  *  people/meeting-notes                                 (3/3)           |
|  [-] areas/health                                            (0/4)            |
|   `-  *  areas/health/meetup-running                          (1/1)           |
+-------------------------------------------------------------------------------+
   ancestors (work, people, areas/health) are muted; matches are plain + match colour
```
Same thing in Outline: typing `risk` keeps `# Project Alpha > ## Q3 plan` visible above
`### Risks`, so you can see which `Risks` heading you are about to jump to.

**How the sources do it**
- namu: matcher runs on every item; then an ancestor pass adds parents; then the list is rebuilt in
  document order; rows carry `is_direct_match` so the renderer can tell context from hits; the cursor
  lands on the highest-scoring direct match.
- neo-tree: the filter runs on the tree model and the tree renderer draws only matched nodes and
  the folders on their path.
- fzf `--raw`: no ancestor logic, it simply keeps every row visible and dims non-matches; with
  `--no-sort` the tree order stays, and `ctrl-n`/`ctrl-p` (`down-match`/`up-match`) hop between hits.

**Vault fit**
- Pickers: Tag tree, Outline, Footnotes (nested), folder-scoped Saved searches, the graph filter
  presets if they are grouped, Weekly reviews (year > month > week).
- Route (a), cheap version: add `--raw` + `--no-sort` to Tag tree / Outline and colour `nomatch`
  from a `muted` role. You get the whole tree with hits lit; not namu's "only ancestors" pruning.
- Route (b), namu version: `fzf_live` (the vault already uses it for live search) with a Lua
  filter that matches titles, adds ancestors, and returns rows in tree order, painting ancestors with
  `paint("muted", ...)` and direct hits normally; follow with a `best` or `pos(N)` bind so the
  cursor lands on the first hit.
- `picker_rows.lua` would need a `tree_prefix(depth, is_last, ancestors_last)` helper (guides such
  as `|`, `` `- ``) and a `context` flag on a row that selects the muted paint for the label, so
  the row grammar knows "this row is here as context, not as a result".

**Risks**: with `--raw`, fzf's match highlight still applies only to hits, which is good, but the
info count counts hits only. With `fzf_live`, every keystroke rebuilds rows in Lua; Tag tree size
(hundreds of rows) makes that cheap, but the Outline of a very long note should be measured.
Tree guides in fzf need care when the filter removes siblings (namu recomputes guides after
filtering: `[INFERENCE]` from the screenshot, which shows correct `` `- `` endings while filtered).

---

### others-2: Kind-prefix filters with a live count in the prompt

**Source**
- namu.nvim `lua/namu/core/symbol_utils.lua:222-233`: a query starting with `/` + two letters
  (`/fn`, `/cl`, `/mo`) maps through `opts.filter_symbol_types[code]` to a set of kinds; the
  remaining text keeps fuzzy-matching inside that kind (`/fnrender`, `doc/recipes.md:37`).
  `lua/namu/selecta/ui.lua:258-290`: while only the prefix is typed, a right-aligned virtual text in
  the prompt shows `"14 fn"` (direct-match count + filter type).
  `README.md:84`: `:Namu symbols function` opens pre-filtered.
- fff.nvim `README.md:562-574`: constraint tokens mixed into the query: `git:modified`, `test/`,
  `!something`, globs, `*.md`; `README.md:537`: `<S-Tab>` cycles grep modes and shows a label.
- vim-clap `docs/src/providers/search_syntax.md:7-24`: fzf syntax plus `"word` word-match.

**On screen** (Vault Command, then Live search)
```
+- Vault Command ---------------------------------------------------------------+
| >  /ta rev                                                      7 tasks cmds |
|-------------------------------------------------------------------------------|
| > [task]   Review overdue tasks                      Tasks          <leader>vto |
|   [task]   Weekly review: open tasks                 Reviews        <leader>vwr |
|   [task]   Reschedule task under cursor              Tasks          <leader>vts |
+-------------------------------------------------------------------------------+
  /ta tasks  /li links  /ta tags  /se search  /re reviews     (ghost text when empty)

+- Live search -----------------------------------------------------------------+
| >  #project/alpha status:open  risk                    23 matches in 9 files  |
```

**How the sources do it**: namu parses the prefix before matching and hands the rest to the
matcher; the count is an extmark in the prompt buffer. fff parses tokens out of the query on the
Rust side. Both treat the prefix as part of the query string, so history/resume keeps it.

**Vault fit**
- Pickers: Vault Command (`/ta` tasks, `/li` links, `/re` reviews: the CATEGORY_ICONS already
  name these categories), Outline (`/h2`), Backlinks (`/em` embeds vs links), Broken links
  (`/at` attachments vs notes), live/advanced search (it already has a query language; this idea is
  about echoing the parsed filters).
- Route (a): put the category in a hidden field and use fzf's exact-match term against it
  (`--nth` / `change-nth`, fzf-man:1638), e.g. key the row as `cat:task<TAB>display`; the prefix
  then becomes `'cat:task`. `--ghost` (fzf-man:680) can show the prefix legend while the query is
  empty. Route (b) for namu's exact behaviour: `fzf_live` + Lua prefix parsing, and the count shown
  through `--info-command` (the vault already uses it: extend `picker_speed` with "7 tasks cmds").
- `picker_rows.lua` would need a `kind` field per keyed row (hidden column) and a table of
  prefix -> kind, maybe derived from `CATEGORY_ICONS`.

**Risks**: two-letter codes collide (`/ta` tasks vs tags in the mockup); namu solves this with a
config table, so the vault would need one too. With route (a), the hidden kind column must not be
matched by normal fuzzy terms (needs `--nth` to exclude it except for the prefix: `[INFERENCE]`
that this takes a `transform` bind keyed on the query).

---

### others-3: Single-keystroke labels, stable across openings

**Source**
- snipe.nvim `README.md:56-112`: a small float (`position = "topleft" | ... | "cursor"`), each row
  prefixed with a hint letter from `hints.dictionary = "sadflewcmpghio"`; `persist_tags = true`
  "remember mappings from bufnr -> tag" so a buffer keeps its letter; `text_align = "file-first"`.
  `README.md:113-128`: `navigate.leader = ","` + `leader_map` ("select, then verb": `,ad` closes the
  buffer tagged `a`). Screenshot (README:7): a yellow-bordered "Code actions:" box, each row starts
  with one letter (`s`, `a`, `d`, `f`), the first letter on a red background.
- arrow.nvim `README.md:112`: `index_keys = "123456789zxcbnm..."` (1st bookmark = `1`, 12th = `c`);
  `lua/arrow/ui.lua:14-50`: the same float lists the bookmark rows AND, under them, an action legend
  (`s Save Current File`, `d Delete Mode`, `v Open Vertical`, ...); "Delete Mode" changes what a
  label press does.
- namu.nvim `README.md:20,75`: `;` shows labels on visible rows; `lua/namu/selecta/jump.lua:60-100`:
  overlay extmark per visible row + a buffer-local keymap per label.
- fzf: `jump` action "EasyMotion-like 2-keystroke movement" (fzf-man:1682), `--jump-labels`
  (fzf-man:580), events `jump` / `jump-cancel` (fzf-man:1555-1566, example
  `--bind space:jump,jump:accept`).
- blink.cmp `doc/blink-cmp.txt:525-545`: an `item_idx` column showing 1..9,0 next to `<A-1>`..`<A-0>`
  accept keys.
- nb `README.md:5426-5460` and listings such as `[1] Demo Title`: notes have stable numeric ids
  shown in every list.

**On screen** (Pins / Recent, opened with one key)
```
+- Pins ------------------------------------------+
|  a  * Project Alpha            projects/         |
|  s  * Weekly 2026-W48          reviews/          |
|  d  * Reading list             lists/            |
|  f  * Health log               areas/health/     |
|  g    Meeting notes (recent)   people/           |
|-------------------------------------------------|
|  ,x unpin   ,v vsplit   ,l insert link   esc    |
+-------------------------------------------------+
   `a` opens Project Alpha; `,la` inserts [[Project Alpha]] at the cursor
```

**How the sources do it**: a plain scratch buffer in a float, normal mode, one `vim.keymap.set` per
label; stability comes from storing `id -> label` (snipe) or from position in a user-ordered list
(arrow). fzf's `jump` is positional (labels go to visible rows, so they change as the list scrolls).

**Vault fit**
- Pickers: pins (stable letters = muscle memory), recent/frecency (top 9 as `1`-`9`), task
  notifications, Vault Command "favourites", templates, the weekly-review shortlist.
- Route (a): `--bind ';:jump,jump:accept'` + `--jump-labels` on any vault picker today; positional
  labels only. Route (d) for stable letters and verb-then-label: a snipe/arrow-like float (it is
  ~150 lines in arrow's `ui.lua`). A hybrid: a `label` column in the row (pins store their letter in
  vault state) plus an fzf `--bind` per letter that only fires on an empty query via `transform`
  (`[INFERENCE]`, untested).
- `picker_rows.lua` would need a `label` role/column at the very left, before the icon, and the
  pins store would need a `label` field.

**Risks**: label keys collide with typing in an fzf query (that is why fzf and namu make it a
mode). Stable labels need a policy when pins are removed (snipe keeps the old letter; arrow
re-numbers).

---

### others-4: The action menu is itself a picker, filtered by what applies to this row

**Source**
- nvim-deck `lua/deck/builtin/action/init.lua:449-471` (`choose_action` starts a new deck with
  source `deck.actions`), `lua/deck/builtin/source/deck/actions.lua:22-47`: it lists
  `context.get_actions()`, drops `hidden` ones and those whose `resolve(ctx)` returns false, and
  renders `name` plus `desc` in `Comment`, aligned with `x.create_aligned_display_texts`.
  `README.md:274-352`: actions come from four levels (start config, the item itself, the source,
  global `register_action`), resolved in that order. `README.md:103`: bound to `<Tab>`.
- ddu-ui-ff `doc/ddu-ui-ff.txt:45-51` (`chooseAction`, needs `ddu-source-action`); ddu's model:
  items have a `kind`, kinds own actions (`ddu.vim/doc/ddu.txt:1614-1618, 1653-1655`).
- television `docs/reference/02-actions.md:74` (`toggle_action_picker`, `Ctrl+x`),
  `docs/advanced/02-tips-and-tricks.md:160-166`: "shows all available actions for the current
  channel"; the status bar names the mode `actions` (`television/screen/status_bar.rs:20-28`).

**On screen** (Backlinks, `<Tab>` on a row)
```
+- Backlinks -------------------------------+  +- Actions: Meeting 2026-11-20 ---------------+
|   * Meeting 2026-11-20   people/  L14     |  | >  ins                                      |
| > * Project Alpha        projects/ L3     |  |---------------------------------------------|
|   * Weekly 2026-W47      reviews/  L22    |  | > insert link         [[Meeting 2026-11-20]]|
+-------------------------------------------+  |   insert embed        ![[...#Decisions]]    |
                                               |   insert block ref    ^ needs a block id    |
                                               +---------------------------------------------+
     unfiltered menu: open / split / vsplit / insert link / insert embed / rename / move / pin /
     add tag / copy wikilink / show its backlinks / open in graph   (only those that resolve)
```

**How the sources do it**: action = `{ name, desc, resolve(ctx), execute(ctx) }`; the menu source
evaluates `resolve` against the cursor/selected items, so "insert block ref" appears only for a
heading/block row, "unpin" only for pinned notes.

**Vault fit**
- Pickers: every FILE-row picker (Backlinks, Related, search, recent, pins, broken links),
  Tag tree (search tag / rename / remove / show in graph), tasks (toggle / reschedule /
  set priority / open source).
- Route (b): an fzf-lua action on `<Tab>`/`ctrl-x` that captures `selected`, opens a second
  `fzf_exec` titled `Actions: <note>` with keyed action rows, runs the chosen action, and (for
  non-closing actions) reopens the first picker with fzf-lua's `resume` (`:FzfLua resume` /
  `resume = true`, fzf-lua `README.md:145-161`; `[INFERENCE]` that it restores query and cursor
  after a second picker ran in between). Route (c): snacks.picker has a built-in actions
  picker (the SnacksPicker peer covers it).
- `picker_rows.lua` gets an action row shape: `name` (command role), `desc` (muted), right-aligned
  `key` (keymap role); a vault action registry with `resolve(row)` keyed by row kind (file, task,
  tag, heading) is the real work, and it could also feed Vault Command.

**Risks**: two stacked floats need the same look (titles, sizes) or it feels like a different
tool; one global registry vs per-picker actions needs a clear precedence (deck's 4 levels show it
gets complicated).

---

### others-5: Channel switching inside one picker ("remote control")

**Source**
- television: screenshot `assets/tv-files-remote.png` (and the README hero image): over the running
  `files` channel, a centred overlay with three boxes: `Channels` (a list: `alias`, `dirs F2`,
  `env F3`, `files F1`, `git-repos`, ...), `Description` (a paragraph about the highlighted
  channel), `Requirements [OK]` (`fd git`, green), plus a `Search` input. The status bar at the
  bottom shows a `REMOTE` badge and `[Hint] Back to Channel: Ctrl-t  Help: Ctrl-h`.
  Config: `docs/reference/03-channel-spec.md:37-53` (`metadata.description`, `requirements`
  "checked at runtime"), `:301-314` (`[ui.remote_control]` `show_channel_descriptions`,
  `sort_alphabetically`), `:316-328` (`shortcut = "f1"` per channel, shown next to its name);
  `docs/user-guide/03-keybindings.md:18` (`Ctrl+t` toggles remote control).
- nvim-deck `README.md:94-102`: `<Leader>;` cycles through `deck.get_history()` (previous pickers,
  each with its own state); `deck.history` source lists them.
- mini.pick `doc/mini-pick.txt:1251-1270`: `MiniPick.registry` + the documented recipe of a
  `registry` picker that picks a picker.

**On screen** (inside Backlinks, `ctrl-t`)
```
+- Backlinks --------------------------------------------------------------------------+
|  +- Vault pickers ---------------+ +- About ------------------------------------+    |
|  |   Backlinks          F2       | | Notes whose links point at the current     |    |
|  | > Related notes      F3       | | note, scored by shared links, tags and     |    |
|  |   Unlinked mentions           | | co-citation. Query is kept: "alpha".       |    |
|  |   Outline            F4       | +--------------------------------------------+    |
|  |   Tag tree                    | +- Needs ------------------------------------+    |
|  |   Tasks              F5       | | index ready   current buffer is a note OK  |    |
|  +-------------------------------+ +--------------------------------------------+    |
|  > rel                                                                               |
+--------------------------------------------------------------------------------------+
  * remote   back ctrl-t   help ?
```

**How the source does it**: one process holds all channels; switching swaps source, preview and
keybindings but keeps the input bar; requirements are evaluated before listing.

**Vault fit**
- All vault pickers. "Needs" maps to real vault preconditions: index ready, current buffer is a vault
  note (Backlinks/Outline/Related), ripgrep present (search), a selection (Auto-link).
- Route (b): bind `ctrl-t` in the shared `fzf_look` options to an action that records the query
  and opens a "Vault pickers" `fzf_exec` whose preview function prints description + needs; choosing
  calls the picker's open function with `query = <recorded>` (fzf-lua pickers accept `query`).
  Function keys (`F2`...) can be global `--bind`s in `fzf_look` that jump straight to a picker.
  Route (d) for tv's exact overlay-over-live-picker look.
- `picker_rows.lua`: none for the rows; the vault needs a picker registry
  (`name, title, desc, needs(), open(opts)`), which Vault Command could also consume.

**Risks**: fzf-lua closes one fzf and opens another, so "overlay" is visual only; carrying
selections across is not possible without vault-side state.

---

### others-6: Variant cycling with the inactive variants advertised in the header

**Source**
- fzfx.nvim `lua/fzfx/cfg/files.lua:137-150`: providers `restricted_mode` (`key = "ctrl-r"`) and
  `unrestricted_mode` (`key = "ctrl-u"`); `lua/fzfx/detail/general.lua:775-779`: header text
  `CTRL-U to unrestricted mode` (key in magenta); `:818-835`: for each variant the header lists only
  the OTHER variants; `:1067-1085`: the bind is
  `key:unbind(key)+execute-silent(rpc)+change-header(...)+reload(...)` plus `rebind` of the others,
  so the active variant's key is disabled.
- television `docs/reference/03-channel-spec.md:81-104`: `source.command` may be a list of
  `{ name, run }`; `Ctrl+s` cycles; the name "replaces the generic Results label in the results
  panel header". `status_bar.rs:66-77`: the `source` hint appears only when there is more than one
  source.
- LeaderF `doc/leaderf.txt:1393-1394`: `<C-R>` fuzzy/regex, `<C-F>` full path/name only;
  `autoload/leaderf/python/leaderf/cli.py:198-210`: the prompt itself encodes the mode
  (` >F> ` fuzzy+full path, ` >>> ` name only / live, ` R>> ` regex).
- peco `README.md:81-91, 376-382`: `C-r` rotates filters (IgnoreCase, CaseSensitive, SmartCase,
  IRegexp, Regexp, Fuzzy), `--filter` limits the rotation.
- fff.nvim `README.md:447, 537`: `<S-Tab>` cycles `plain`/`regex`/`fuzzy`/`definition_only`,
  "single-mode setups hide the indicator entirely".

**On screen** (Backlinks with three variants)
```
+------------------------------- Backlinks: linked -------------------------------+
| >                                                                    14/14       |
| CTRL-U unlinked mentions   CTRL-E embeds only                                    |
|----------------------------------------------------------------------------------|
| > * Project Alpha         projects/       L3   see [[Meeting 2026-11-20]]        |
|   * Weekly 2026-W47       reviews/        L22  - [[Meeting 2026-11-20]] notes    |
```
After `ctrl-u`: the title becomes `Backlinks: unlinked`, the header becomes
`CTRL-L linked   CTRL-E embeds only`, the list reloads, the query stays.

**Vault fit**
- Backlinks (linked / unlinked mentions / embeds), Tasks (open / due this week / all / done),
  live search (content / titles+aliases / tags), Related notes (score / recency), Broken links
  (notes / attachments / URLs, today split over Broken links and Dead URLs), recent
  (frecency / recency / frequency, cf. mini.visits `recency_weight`, others-10).
- Route (a): exactly fzfx's composite bind: `reload(<vault cmd> variant=X)` +
  `change-header(...)` + `change-list-label(...)` (fzf-man:1626, 1632) + `unbind`/`rebind`.
  fzf-lua runs Lua for `reload` via its shell helpers, which the vault's `fzf_live` already relies on.
- `picker_rows.lua`/`fzf_look.lua` would need a `variants` helper that builds the header text in
  one style (key in the `keymap` role, label muted) and puts the active variant's name in the title
  (`Name: variant`), so all vault pickers advertise variants the same way.

**Risks**: header space; fzfx and tv both hide hints that do not apply, the vault should too.

---

### others-7: A status strip: mode, counts, staleness, contextual key hints

**Source**
- LeaderF `autoload/leaderf/python/leaderf/instance.py:296-311`: the popup's statusline is
  `LeaderF | <Category> | <Mode> | <cwd> ... <spinner> | <line>/<results> | Total: <n>` with
  powerline separators and one highlight group per segment (`stlName`, `stlCategory`,
  `stlNameOnlyMode`/`stlFullPathMode`, `stlFuzzyMode`/`stlRegexMode`, `stlCwd`, `stlLineInfo`,
  `stlTotal`; `doc/leaderf.txt:249-300`). GIF (README:353): the strip reads
  `INPUT > File > FullPath > /Users/yggdroot/home/linux-4.4` with `1/52018  52018` at the right
  end of the prompt line.
- television `television/screen/status_bar.rs:19-120`: left = coloured dot + mode label (channel
  name / `channels` / `actions`) + ` . <selected count>`; right = hints built ONLY for what applies
  (`source` if >1 source, `actions` if the channel has actions, `remote`/`back`, `help`), and when the
  width is short it falls back to just `help`, then nothing.
- vim-clap `doc/clap.txt:202-211, 403-416`: prompt format `%spinner%%forerunner_status%%provider_id%:`;
  the forerunner sign is `!` running, `*` "using cache ... could be outdated", and `+no-cache`
  rebuilds. Screenshot (`docs/src/providers/theme.md:9`): `:.*grep: function! s:j` with `[292]`
  at the right of the input.
- mini.pick `doc/mini-pick.txt:179-187`: bottom border = picker name (left) and
  `<current>|<matches>|<marked>/<total>` (right); `lua/mini/pick.lua:2670-2687`.

**On screen** (Tasks, using fzf's footer)
```
+- Tasks -------------------------------------------------------------------------+
| >  #alpha                                                                       |
|---------------------------------------------------------------------------------|
| > [ ] Draft Q3 risks            projects/alpha   due 2026-11-30   !high          |
|   [ ] Book venue                projects/alpha   due 2026-12-02                  |
|---------------------------------------------------------------------------------|
|  * open . 2 sel   index 3s old *   12/340 . 14ms   variant ctrl-u  act tab  ? help|
+---------------------------------------------------------------------------------+
```

**Vault fit**
- All pickers. The vault already prints `12/340 . 23 matches in 9 files . 14ms`; the new parts are
  the mode/variant label, the selection count, an index-staleness sign (clap's `*`), and hints that
  depend on the picker (only show `variant` where others-6 exists, `act` where others-4 exists).
- Route (a): fzf 0.67 `--footer` (fzf-man:972) with `--footer-border`, updated by
  `transform-footer` / `change-footer` (example at fzf-man:1928-1929) on `focus`, `multi` and
  `change` events. `picker_speed.lua` becomes the footer builder; the `--info-command` count
  can stay on the input line.
- `picker_rows.lua`: a `segments()` helper (dot + label + muted separators + bold keys), using the
  existing roles; width-aware degradation like tv.

**Risks**: each `transform-footer` forks a command (fzf runs it through the shell); use
`bg-transform-footer` (fzf-man:1796) or keep the footer static per picker plus `change-footer` from
Lua-built strings.

---

### others-8: In-place Info/Help view instead of a separate cheat sheet

**Source**
- mini.pick `doc/mini-pick.txt:171-174`: ONE window with three views: Main, Preview (`<Tab>`),
  Info (`<S-Tab>`), defaults at `:762-763`. `lua/mini/pick.lua:2949-3001`: Info shows a
  `General` table (`Source name`, `Source cwd`, `Total items`, `Matched items`, `Marked items`,
  `Current index`) then `Mappings (custom)` and `Mappings (built-in)`, each `Description | key`,
  headers highlighted with `MiniPickHeader`; the window title becomes ` Info ` (`:2650-2652`).
- television `docs/reference/03-channel-spec.md:286-299`: `[ui.help_panel]` with
  `show_categories`; `Ctrl-h` toggles.
- gum `choose/command.go:114-120`: the short help only lists bindings that are enabled for this
  invocation (`Toggle` only when `--limit > 1`), `choose/choose.go:86-96`.

**On screen** (Advanced search, `?` swaps the preview pane)
```
+- Advanced search ---------------------------+ +- Info ---------------------------------+
| >  tag:project status:open "risk"           | | General                                |
|---------------------------------------------| |   picker     Advanced search           |
| > * Project Alpha     projects/  L41 ...    | |   vault      ~/notes   index 3s old    |
|   * Q3 plan           projects/  L12 ...    | |   matched    23 in 9 files (of 1,204)  |
|                                             | |   filters    tag=project status=open   |
|                                             | | Query syntax                           |
|                                             | |   tag:x  status:x  path:x  "exact"  -x |
|                                             | | Keys (this picker)                     |
|                                             | |   ctrl-s  save search   ctrl-y yank    |
+---------------------------------------------+ +----------------------------------------+
```

**Vault fit**
- All pickers; most useful in advanced search (query language), Vault Command, Tag tree
  (today it spends its `--header` on a legend: "has children (direct/total) Enter = search tag").
- Route (a)/(b): bind `?` to `change-preview(...)` / `transform` so the preview shows info, and
  bind it again to restore (fzf-man:1641); the info text is built in Lua from the same opts the
  picker was built with (keys from `actions`, filters from the parsed query). In the stacked
  (<120 columns) layout the preview is the bottom half, which still works.
- `picker_rows.lua`: a `kv_table(rows)` helper (aligned `label | value`, label muted) to render
  the info view in the same grammar.

**Risks**: fzf-lua previewers are per picker; a generic "info" previewer needs a way to get at
the picker's opts (`[INFERENCE]`: possible through a custom previewer class created in `fzf_look`).

---

### others-9: Show why a row ranks where it does (score columns + breakdown panel)

**Source**
- fff.nvim `README.md:508-522, 625-648`: `debug.show_scores` puts scores inline in the list;
  `debug.enabled` adds a "file info panel" above the preview with sections File info / Score /
  Timings / full path; it lays out as a stacked list when narrow and a two-column grid when wide.
  `lua/fff/file_picker/file_info.lua:245-254`: the score row is
  `base N  +name N  +special N  +frec N  +recent N  +combo N  penalty N`, positive parts in
  `DiagnosticOk`, negative in `DiagnosticError`; `toggle_debug = '<F2>'` (README:446).
- smart-open.nvim `lua/telescope/_extensions/smart_open/display/make_display.lua:29-44`
  (`show_scores`): `total:M<match> N<name> F<frecency> R<recency> O<open> P<proximity>/<project>`
  before the icon; README:21-30 lists the factors.
- fzy `fzy.1:28-29`: `-s, --show-scores`.

**On screen** (Related notes, `F2`)
```
+- Related notes ----------------------------------+ +- Why: Project Alpha --------------------+
|  8.4 * Project Alpha      projects/  shared tags | | Score 8.4                               |
| >6.1 * Meeting 2026-11-20 people/    co-cited    | |  +links   3.0  (2 out, 1 in)            |
|  5.9 * Q3 plan            projects/  links       | |  +tags    2.5  #project #alpha          |
|  4.2 * Risk register      areas/     tags        | |  +cocite  1.6  both cited by W47 review |
|                                                  | |  +recent  0.6  edited 2 days ago        |
|                                                  | |  -hub    -0.3  (index note)             |
|                                                  | |-----------------------------------------|
|                                                  | | # Meeting 2026-11-20                    |
|                                                  | | Decisions: ship alpha behind a flag ... |
+--------------------------------------------------+ +-----------------------------------------+
```

**Vault fit**
- Related notes already computes a score and reasons (`connections.lua:854-872`) and has a debug
  score breakdown function (`connections.lua:908-913`); this moves that into the picker. Also
  frecency/recent (frequency vs recency parts), Auto-link (match confidence), Link repair
  (candidate similarity), search (rg match count per file).
- Route (b): a custom fzf-lua previewer that renders the breakdown block above the note body
  (or route (a): a preview command that prints breakdown then `cat`). `F2` toggles between
  "breakdown above preview" and plain preview via `change-preview`.
- `picker_rows.lua`: `signed(n)` formatting with `ok`/`error` roles (positive/negative, as fff) and
  a fixed-width numeric badge; Related notes already pads the score.

**Risks**: none technical; the design risk is noise, which fff answers by keeping it behind a key.

---

### others-10: Rank-based frecency, learned query->note pairs, and showing that it learned

**Source**
- fff.nvim `README.md:469-474`: `history.min_combo_count = 3`, `combo_boost_score_multiplier = 100`
  (a query that repeatedly led to a file boosts it); `lua/fff/picker_ui/combo_renderer.lua:8-46`:
  when the top (or bottom) item carries the boost, a divider labelled `Last Match (xN combo)` is
  drawn at it.
- smart-open.nvim `README.md:32` + `lua/telescope/_extensions/smart_open/weights.lua:3-50`:
  self-tuning weights; choosing a row that was not first adjusts the factor weights against the
  higher-ranked rows that were skipped (`ADJUSTMENT_POINTS = 0.6`).
- mini.visits `doc/mini-visits.txt:851-875`: "robust frecency": rank by count, rank by recency,
  `score = (1 - w) * rank_frequency + w * rank_recency`; one very frequent file cannot dominate;
  `w = 1` is pure recency, `w = 0` pure frequency. mini.extra `visit_paths`/`visit_labels`
  (`doc/mini-extra.txt:786-831`): labels are user tags on visits; `visit_labels` previews the paths
  that carry the highlighted label.
- television `docs/reference/03-channel-spec.md:66-67`: `frecency` on by default per channel.

**On screen** (Quick open, query `alp`)
```
+- Recent notes -----------------------------------------------------------------+
| >  alp                                                                 3/212   |
|--------------------------------------------------------------------------------|
| -- last pick for "alp" (x4) -------------------------------------------------- |
| > * Project Alpha           projects/          visited 2h ago   18x            |
|------------------------------------------------------------------------------- |
|   * Alpha release checklist projects/alpha/    visited 3d ago    4x            |
|   * Alpine trip 2025        personal/          visited 41d ago   2x            |
+--------------------------------------------------------------------------------+
```

**Vault fit**
- Recent/frecency, pins, quick switch, search history, saved searches (pick the saved search
  usually used for a query), Vault Command (commands chosen for a query).
- Route (a) for display: the combo row is a keyed non-file row that maps to the same note (or to
  nothing). `--gap-line` (fzf-man:552) draws rules but between every item, so a single divider is a
  row. Route (b) for the data: a `query -> path -> count` store next to `frecency.lua`, and
  mini.visits' rank formula as an alternative sort with `recency_weight` as a variant (others-6).
- `picker_rows.lua`: a `divider(label)` row type (muted rule with a label) and two right-aligned
  columns (`ago`, `count`).

**Risks**: learned boosts are invisible magic unless shown; fff and smart-open both expose them
(divider, `show_scores`). A divider row is selectable in fzf unless skipped (`[INFERENCE]`: a
`focus` transform that moves past it).

---

### others-11: Miller columns for hierarchies (tags, folders, MOCs)

**Source**
- mini.files `doc/mini-files.txt:7-15`: Miller columns, opt-in preview, file operations by editing
  buffers; `:626-634`: `windows.max_number`, `width_focus = 50`, `width_nofocus = 15`,
  `width_preview = 25` (non-focused columns shrink).
- yazi (embedded via yazi.nvim, installed): three panes parent / current / preview, image previews
  via the terminal graphics protocol; yazi.nvim `README.md:227-232, 311-312`: while yazi is open,
  Neovim windows showing the hovered file (and files in the same directory) are highlighted.
- ddu-ui-filer (tree as a picker, `doc/ddu-ui-filer.txt:107, 138` collapse/expand,
  `:583` `sortTreesFirst`); mini.extra `explorer` (`doc/mini-extra.txt:313-322`): a picker whose
  Enter on a directory replaces the items with its children.

**On screen** (Tag browser)
```
+- Tags ----------+ +- #work -------------+ +- #work/meetings ---------+ +- Preview -----------+
|   areas      12 | |   clients        8 | | > Standup 2026-11-27     | | # Standup 11-27     |
|   people     21 | | > meetings       9 | |   Standup 2026-11-26     | | - Alpha: flag ready |
| > work       31 | |   planning       6 | |   Retro 2026-W47         | | - Blocker: venue    |
|   reading     7 | |   (notes only)   8 | |   Meeting 2026-11-20     | | #work/meetings      |
+-----------------+ +--------------------+ +--------------------------+ +---------------------+
   h/l move between columns; the focused column is wide, others shrink (mini.files widths)
```

**Vault fit**
- Tag tree (hierarchical tags), folders, MOC/index notes (a MOC's links as the next column),
  calendar (year > month > day notes), frontmatter `type`/`status` facets.
- Route (d): floats per column (mini.files does it with plain buffers/windows). Route (a) for the
  mini.extra variant: one fzf column with `reload` on Enter/`ctrl-h`, the path as breadcrumb in
  `--list-label` (fzf-man:622): no side-by-side columns, but drill-down works today.
  Route (c): yazi with a vault plugin is possible but leaves the vault's index behind.
- `picker_rows.lua`: a column-width-aware `truncate` already exists; needs a "count badge right
  aligned" form and a `has_children` marker (Tag tree already has expanded/collapsed icons).

**Risks**: a large own UI; keeping it visually consistent with the fzf look (titles, rounded
borders, Telescope* colours) is the bulk of the work.

---

### others-12: Edit the result list as a buffer, confirm the plan, apply

**Source**
- mini.files `doc/mini-files.txt:13-15, 235-255`: create/delete/rename/copy/move by editing the
  listing; `=` synchronizes, after a confirmation.
- oil.nvim (columns, editable buffer; `doc/oil.txt:452-455` `permissions` is "Editable: this
  column is read/write").
- fyler.nvim `lua/fyler/config.lua:244-246` (`auto_confirm_simple_mutation`, "simple" =
  copy <= 1, create <= 5, delete <= 0, move <= 1), `lua/fyler/finder.lua:111, 865-870`
  (`build_action_confirmation_ui` lists the operations before running them).
- nvim-deck `lua/deck/builtin/action/init.lua:473-510` (`substitute`: open a buffer of the
  selected `filename:lnum` lines, edit, write back).
- blink.pick `README.md:13` (design goal, not released: list "Items (can have actions, editable
  where possible)").

**On screen** (Rename tag, as a buffer)
```
+- Vault tags (edit, :w to apply) ---------------------------------------------+
| #project/alpha            12 notes                                           |
| #project/beta              4 notes                                           |
| #projects/gamma            2 notes        <- edited from #project/gamma      |
| #meeting                  31 notes                                           |
+------------------------------------------------------------------------------+
+- Apply? -----------------------------------------+
|  rename  #project/gamma -> #projects/gamma        |
|          2 notes, 3 occurrences, 1 frontmatter    |
|  delete  (none)                                   |
|  [y] apply   [n] cancel   [d] show diff           |
+---------------------------------------------------+
```

**Vault fit**
- Rename tag / Remove tag (delete a line = remove the tag everywhere), Link repair and Broken
  links (edit the target on each line), Auto-link buffer (delete lines you do not want linked),
  task lists (edit due dates), frontmatter fields across notes.
- Route (d): a scratch buffer with concealed ids (extmarks), a `BufWriteCmd` that diffs and opens a
  confirm float listing the operations, then the vault's existing rename/repair functions.
  grug-far (installed) is a precedent for "edit then apply" in this config.
- `picker_rows.lua`: not used for the editable text (it must be plain), but the count column and the
  confirm summary reuse its roles.

**Risks**: identity of a line after edits (ids in extmarks, as oil/mini.files do with path indexes);
partial failures need reporting.

---

### others-13: Preview in the source window; a slim list beside the code

**Source**
- namu.nvim `doc/Namu_config.md:147,165`: `row_position` (`"top10"`, `"top10_right"`,
  `"center"`, ...), `preview.highlight_on_move = true` ("Preview the selected symbol's body in
  code", `:228`), highlight `NamuPreview` (`:248`). Screenshot (README:179): no preview pane; the
  picker floats over the right half, and the real buffer behind it scrolls to the symbol with the
  body range highlighted.
- yazi.nvim `README.md:227-232, 311-312`: `hovered_buffer` / `hovered_buffer_in_same_directory`
  highlight groups mark Neovim windows that show the hovered file.
- mini.pick `doc/mini-pick.txt:171-174`: the preview is not a side pane but a view swapped into the
  same single window (a related way to save room).

**On screen** (Outline of the current note)
```
 note window (real buffer, scrolled + range highlighted)            Outline (float, top-right)
 ------------------------------------------------------------  +------------------------------+
  ## Q3 plan                                                   | >  risk                1/14  |
  ...                                                          |------------------------------|
 >### Risks                                    (highlighted)   |  # Project Alpha             |
 >- vendor lock-in on the auth provider        (highlighted)   |   ## Q3 plan                 |
 >- venue not booked                           (highlighted)   | >  ### Risks                 |
  ### Owners                                                   |   ## Retro                   |
                                                               +------------------------------+
```

**Vault fit**
- Outline, Footnotes, Auto-link buffer (unlinked mentions in THIS buffer: hover highlights the
  mention in place), Backlinks of a heading/block, Broken links in the current note, task list of
  the current note.
- Route (b): fzf-lua with the preview hidden and a previewer whose job is to move the source
  window and set a highlight (`[INFERENCE]`: fzf-lua previewers are classes with hooks run on
  focus; a custom class can act on another window), restoring the view on abort. Placement:
  `winopts.row/col/width/height` for a narrow float at the top-right.
- `picker_rows.lua`: nothing new; `fzf_look` needs a second layout ("slim, no preview, anchored").

**Risks**: restoring cursor/scroll on cancel; the float must not cover the highlighted range
(namu's `row_position` choices exist for that).

---

### others-14: Multi-line rows (context lines under the row)

**Source**
- ddu.vim `doc/ddu.txt:1640-1651`: item `info` = list of `{ text, hl_group }` "useful to display
  multilines information"; ddu-ui-ff `autoload/ddu/ui/ff.vim:62-75` draws them as `virt_lines`
  under the row.
- fzf 0.67: `--read0` (fzf-man:159) makes items multi-line (disable with `--no-multi-line`,
  fzf-man:527); `--gap`/`--gap-line` (fzf-man:549-553) separate items.
- fzf-lua `README.md:1065-1068`: grep `multiline = 1|2` ("PATH:LINE:COL\nTEXT"), requires fzf
  >= 0.53, implemented in `lua/fzf-lua/make_entry.lua:700-702`.

**On screen** (Backlinks, two lines per hit)
```
+- Backlinks ---------------------------------------------------------------------+
| > * Weekly 2026-W47                         reviews/                       L22  |
|     - Shipped alpha flag; see [[Meeting 2026-11-20]] for the decision          |
| ................................................................................ |
|   * Project Alpha                           projects/                       L3   |
|     Status: active. Kick-off was [[Meeting 2026-11-20]].                         |
| ................................................................................ |
|   [ ] Book venue                            projects/alpha        due 2026-12-02 |
|     #alpha #events   scheduled 2026-11-29   every month                          |
+---------------------------------------------------------------------------------+
```

**Vault fit**
- Backlinks (context), search results on narrow screens, tasks (second line: tags, schedule,
  recurrence), Search history (query line + filters line), Dead URLs (link text + URL).
- Route (a) for file rows: fzf-lua's `multiline` grep option already does `PATH:LINE:COL\nTEXT`.
  For keyed non-file rows: NUL-delimited input + `--read0` (fzf-lua `fzf_exec` with a function
  content writer: `[INFERENCE]` that the vault can emit NUL separators through it).
- `picker_rows.lua`: `file_row`/`keyed` gain an optional `detail` line (indented, muted) and the
  callers that parse rows back (`key_of`) must handle "\n" inside an item.

**Risks**: fzf-lua's stock file actions parse `path:line:col:` from the first line only (that is
how its own multiline grep works, `[INFERENCE]`); vertical space halves the visible count.

---

### others-15: Commands with argument slots, filled in the same picker

**Source**
- navi `docs/cheatsheet/syntax/README.md:22-40` (cheatsheet: `% tags`, `# description`, command with
  `<placeholders>`, `$ var: command` suggestions), `:63-88` (`--- --column 3 --header-lines 1`,
  `--map`, `--prevent-extra` "limit the user to select one of the suggestions"); dependent
  variables (TOC, `:8-10`). Columns: `docs/configuration/README.md:105-152` (tag / comment /
  snippet columns with `width_percentage` and `min_width`); screenshot (`:135`): three aligned
  columns, tags in blue, descriptions in white, the command in red, `11/11` under the list.
- snipe.nvim `README.md:113-128`: "select a buffer but defer the action" with a leader then a verb.
- television `docs/reference/03-channel-spec.md:338-375`: actions with `fork`/`execute` modes.

**On screen** (Vault Command: "Move note to folder")
```
+- Vault Command ----------------------------------------------------------------+
|  Move  [[Meeting 2026-11-20]]  to  <folder>                                    |
| >  peo                                                                  3/41   |
|--------------------------------------------------------------------------------|
| > people/                      21 notes                                         |
|   people/clients/               6 notes                                         |
|   projects/people-ops/          2 notes                                         |
+--------------------------------------------------------------------------------+
   step 2 of 2 . esc = back to commands . the filled slot is shown in the accent role
```

**Vault fit**
- Vault Command entries that take arguments: move note, add tag to note(s), new note from
  template in folder, link to heading in note, set task priority/due date, open daily note for
  date (calendar as the slot picker).
- Route (a): one fzf process: on Enter for a command with slots, `reload` the slot's candidates
  + `change-header` (the command with filled slots) + `change-prompt`, keeping a step stack in Lua;
  Esc on an empty query reloads the previous step. Route (b) simpler: chained `fzf_exec` calls
  with the header carrying the partial command.
- `picker_rows.lua`: a `template` renderer for headers (`Move [[x]] to <folder>` with filled slots
  in `accent`, open slots in `muted`) and per-slot row builders (folders, tags, notes exist already).

**Risks**: free-text slots (a new tag name) vs pick-only slots (navi's `--prevent-extra`) need a
per-slot flag; fzf returns the query when nothing matches only with `--print-query`.

---

### others-16: Refine: freeze the matches, start a new query, show the stack

**Source**
- mini.pick `doc/mini-pick.txt:563-580`: `refine` (`<C-Space>`) makes the current matches the
  new item set and resets the query; `refine_marked` (`<M-Space>`) does it with marked items;
  "perform consecutive narrowing queries"; `:521-528`: marks persist across queries, so you can
  collect items from several queries.
- peco `README.md:41` (multiple query terms) and `:77` (`ToggleRangeMode` selects a range of lines).

**On screen** (Live search)
```
+- Live search ---------------------------- "meeting" > #alpha > status:open -----+
| >  venue                                                      2/5  (of 1,204)  |
|--------------------------------------------------------------------------------|
| > * Meeting 2026-11-20      people/     L18   venue not booked                  |
|   * Retro 2026-W47          reviews/    L9    venue: move to Q1                 |
+--------------------------------------------------------------------------------+
   ctrl-space = refine (push)   bs on empty query = pop   marks survive refines
```

**Vault fit**
- Live/advanced search (refine the rg result set with a fuzzy query, then with a tag), Vault tags
  (refine to notes, then filter by status), Backlinks, Broken links.
- Route (b): keep the stack in Lua; `ctrl-space` triggers `reload` of the current result set
  (fzf-lua can feed the selected/matched lines back; the vault already re-runs searches) and
  `change-list-label` (fzf-man:1632) to show the breadcrumb; fzf's `exclude` (fzf-man:1670) is a
  cheaper "remove these" step.
- `picker_rows.lua`: a `breadcrumb(parts)` helper painted with `muted` separators.

**Risks**: "current matches" in fzf are not exposed to the caller directly (fzf-lua gets selected
items, not all matches; `[INFERENCE]` a `select-all+accept` bind can hand them over, as
mini.pick's `<C-a>` + `refine_marked` pattern does).

---

### others-17: Empty results that suggest the other mode, or create the note

**Source**
- fff.nvim `README.md:504-507`: `suggestions.enabled`: "when a query has no results, look them up
  in the other mode (files <-> grep) and show as a hint"; `lua/fff/picker_ui/list_renderer.lua:54-71`:
  banner `No results found. Suggested content matches:` or `No results, try <key> to fuzzy search`,
  highlighted `WarningMsg` (`lua/fff/conf.lua:398`).
- zk `docs/config/tool-fzf.md:99-104` and `docs/notes/note-creation.md:23-24`: in
  `zk edit --interactive`, `Ctrl-E` creates a new note from the query.
- mini.pick `doc/mini-pick.txt:185-187`: border turns `MiniPickBorderBusy` while busy (no false
  "0 results" during loading).

**On screen** (quick open by title, no title matches)
```
+- Notes ------------------------------------------------------------------------+
| >  vendor lock                                                          0/1204 |
|--------------------------------------------------------------------------------|
|   No note titled "vendor lock". Content matches:                               |
| > * Q3 plan                 projects/   L33  ...risk: vendor lock-in on auth... |
|   * Risk register           areas/      L7   ...vendor lock-in (auth, email)... |
|                                                                                |
|   ctrl-e  create note "Vendor lock"   in inbox/                                 |
+--------------------------------------------------------------------------------+
```

**Vault fit**
- Quick open / recent (fall back to content search), Vault tags (suggest near tags or "create
  tag"), templates, Link repair (no candidate: offer to create the target note), saved searches.
- Route (b): fzf's `zero` event ("Triggered when there's no match", fzf-man:1537-1541) can trigger
  a `reload` into a fallback source with a banner row;
  `ctrl-e` = an fzf-lua action reading the query (`--print-query`).
- `picker_rows.lua`: a `banner(text)` row (warn role, not selectable or keyed to nothing).

**Risks**: suggestion rows must be visually distinct from real results, which fff does with the
banner and colour.

---

### others-18: Declarative columns per picker (row grammar as components)

**Source**
- blink.cmp (installed) `~/.local/share/nvim/lazy/blink.cmp/doc/configuration/reference.md:213-289`:
  `draw.columns = { { 'kind_icon' }, { 'label', 'label_description', gap = 1 } }`; each component has
  `text(ctx)`, `highlight(ctx)`, `width = { min, max, fill }`, `ellipsis`;
  `doc/configuration/completion.md:260-262`: "`highlight` will be called only when the item appears
  on screen"; `fill = true` right-aligns what follows.
- oil.nvim `doc/oil.txt:412-488`: columns as strings or tables with `highlight`
  (string or function of value), `align = left|center|right`, `format` (strftime) for times.
- navi `docs/configuration/README.md:105-152` (per-column colour + `width_percentage`/`min_width`);
  zk `docs/config/tool-fzf.md:35-75` (`fzf-line` handlebars template with `title`, `tags`,
  `metadata`, `word-count`, `modified`, ...); television `docs/reference/03-channel-spec.md:115-121`
  (`display` and `output` templates).
- ddu.vim `doc/ddu.txt:1196-1241`: columns are plugins, applied before converters, aligned by
  `getLength`, "useful for tree items".

**On screen** (one row spec, three pickers)
```
spec  = { {icon}, {title, aliases, gap=1, fill}, {tags, max=24}, {modified, align=right} }

 Recent   * Project Alpha  (alpha, pa)       #project #alpha         2h
 Search   * Q3 plan                          #project                3d
 Tasks   [ ] Draft Q3 risks                  #alpha           due 11-30
```

**Vault fit**
- Every picker; this is the next step for `picker_rows.lua` (which already has `columns()`,
  `pad()`, `truncate()` and roles). A per-picker spec, possibly user-overridable in `config.lua`,
  would replace hand-built rows (Related notes, command palette).
- Route (a): output is still an ANSI string; blink's lazy `highlight` does not translate (fzf gets
  the whole line at once).
- What the grammar gains: component registry (`title`, `aliases`, `tags`, `modified`, `score`,
  `due`, `count`, `path`), width policy (`min`/`max`/`fill`), alignment, ellipsis, and per-component
  role.

**Risks**: file rows must still start with `dir/file:line:col:` for fzf-lua's stock actions; the
spec must keep that prefix fixed.

---

### others-19: Selection you can see and count (ordered multi-select)

**Source**
- gum `choose/options.go:12-23`: `--limit`, `--no-limit`, `--ordered` ("maintain the order of
  the selected options"), `--selected` (preselect); `filter/options.go:22-24`: selected and
  unselected prefix styles (`[x]` / `[ ]` look).
- mini.pick `doc/mini-pick.txt:183`: `<current>|<matched>|<marked>/<total>` in the border;
  `:521-528` marks persist across queries.
- fff.nvim `README.md:592`: `<Tab>` toggles selection, shown as a thick bar in the sign column;
  namu `lua/namu/selecta/common.lua:155-166`: filled/empty circle indicators as overlays;
  nvim-deck `lua/deck/builtin/decorator/init.lua:47-62`: sign-column marks for cursor vs selected.

**On screen** (Insert links to notes)
```
+- Insert links ------------------------------------------------- 3 selected ---+
| >  meet                                                                        |
| 1 [x] Meeting 2026-11-20       people/                                         |
|   [ ] Meeting 2026-11-13       people/                                         |
| 2 [x] Meetup running club      areas/health/                                   |
| 3 [x] Meeting notes index      people/                                         |
+--------------------------------------------------------------------------------+
   enter inserts [[Meeting 2026-11-20]], [[Meetup running club]], [[Meeting notes index]]
```

**Vault fit**: insert links / embeds, batch tag add/remove, move notes, build a MOC from a selection,
task bulk reschedule.
Route (a): fzf `--multi` (and `change-multi(...)` "enable multi-select mode with a limit",
fzf-man:1636), the mark via fzf's `--marker` / `--marker-multi-line` (fzf-man:595-602); the vault
turned the pointer/gutter off, so check the marker still shows. The ORDER numbers need (b): the
vault would track toggles itself (`[INFERENCE]`: whether fzf hands back `selected` in selection
order was not verified).
`picker_rows.lua`: a `selection` slot at the left of the row grammar.

**Risks**: the vault deliberately hid fzf's gutter; reintroducing a mark column must not break the
"current row = cursorline colour only" rule.

---

### Cross-cutting observations (`others`)

1. **Context vs result is a first-class row state elsewhere.** namu (`is_direct_match`), fzf `--raw`
   (`nomatch` colour), fff's banners and dividers, mini.pick's Info header rows: rows that are not
   results are drawn differently and the cursor skips or lands correctly. The vault's row grammar has
   roles for text but no notion of "this row is context / divider / banner". Adding a row *kind*
   (result, context, divider, banner) would unlock others-1, -10, -17.
2. **Modes are named on screen.** LeaderF (prompt glyph + statusline segment), tv (dot + mode label),
   fzfx (title/header per variant), fff (grep mode label), clap (provider id + cache sign). The
   vault's titles name the picker but never a variant or a state such as "index stale".
3. **Hints are contextual and degrade with width.** tv only lists hints that apply and falls back to
   `help`; gum only shows enabled keys; fzfx only lists the other variants. The vault uses static
   `--header` strings ("Vault Command Palette | <CR> to execute").
4. **One window, several views.** mini.pick (Main/Preview/Info in one float), tv (remote control and
   action picker as overlays with a status-bar mode), deck (actions as another deck). The vault
   opens a new picker for each step; a shared "back" (Esc on empty query returns to the previous
   picker with its query) would make chains (tags -> notes, command -> argument) feel like one UI.
5. **Actions are data with applicability.** deck's `resolve(ctx)`, ddu's kinds, tv's per-channel
   actions: the list of what you can do with a row is computed from the row's kind. The vault has
   per-picker `actions` tables; a registry by row kind would serve others-4, Vault Command and
   the help view (others-8) from one source.
6. **Ranking is explainable.** fff, smart-open and fzy all have a switch to show scores; Related notes
   already has reasons, which is more than most; the rest (frecency, search) does not.
7. **Stable identities.** snipe `persist_tags`, arrow `index_keys`, nb `[1]` ids: things you open
   often get a fixed key. The vault has pins but no keys.
8. **What the vault has that most of these lack.** A single row grammar across ~25 pickers with
   live colour roles (only blink's `draw` and navi/zk templates come close, and they cover one
   picker each); timing in the info line (only clap's spinner/forerunner sign is comparable); a
   unified title/prompt/border look. Most sources here are internally consistent but either have one
   picker (namu, snipe, arrow) or leave per-picker looks to users (ddu, deck).
9. **Others.** wilder.nvim (`README.md:577-621`, `popupmenu_palette_theme`, plus
   `left`/`right` component lists such as `wildmenu_spinner`, `wildmenu_index`, devicons and
   scrollbar, `:300-321, 541-571`) shows that a `:Vault <sub>` cmdline completion could look like a
   palette; with noice's float cmdline already in place this would be a second entry point to Vault
   Command. pickme.nvim (`README.md:35-43`) abstracts telescope/fzf-lua/snacks behind one API, a
   design worth considering if any idea above ends up on route (c). snap (`README.md:169-185`)
   offered `prompt`, `suffix`, `reverse`, `layout` per picker, nothing beyond what the vault already
   has. skim and fzy add nothing new for UI beyond fzy's `--show-scores` (others-9).

## 8. Selection UIs that are not fuzzy lists

These are selection shapes for the vault that are not the 80% x 80% fzf float. Each idea comes
from a plugin's source, doc or README screenshot, and is shown as a mockup of a real vault moment.
Source repos were shallow-cloned under `/tmp/picker-ui-research/selection/` (GitHub URLs below).
Installed plugins are cited by their path under `~/.local/share/nvim/lazy/`.

Notation in mockups: `*` stands in for a Nerd Font icon. `[x]`/`[ ]` and `+` mark a state that
the real UI would show by colour.

Vault facts these ideas build on (read in this config):
- The small "choose 1 of N" moments go through `vim.ui.select`, which is the snacks picker
  (`lua/andrew/plugins/snacks.lua:159-185`, no `kinds` set). The callers include
  `link_repair.lua:307` ("Choose fix for ..."), `:327` ("Choose heading fix"), `:500` (Yes/No),
  `linkdiag.lua:569` ("Fix broken link"), `pickers.lua:299` ("Sticky project"
  Keep/Pick new/Clear), `search.lua:51` ("Search scope"), `search.lua:79` ("Note type"),
  `sidebar_meta.lua:331` (delete confirm) and `init.lua:432` ("Edit template").
- The sidebar already has a text tab bar `Backlinks | Tags | Meta`, with no counts and no key
  hints (`sidebar.lua:157-196`).
- A winbar breadcrumb of vault folders already exists. Mouse clicks open the folder's
  `Dashboard.md` or an fzf file list (`breadcrumbs.lua:44-81`). It has no headings, no dropdowns
  and no keyboard picking.
- The frontmatter editor is a read-only float list. Each edit opens its own prompt, and a help
  line at the bottom reads `[Enter/l]edit [a]dd [dd]elete [Tab]next [q]uit`
  (`frontmatter_editor.lua:55-83`).

---

### selection-1: Transient "search composer" (Neogit / magit popup)

**Source:** NeogitOrg/neogit (https://github.com/NeogitOrg/neogit)
- `lua/neogit/lib/popup/builder.lua:201-274` defines `switch(key, cli, description, opts)`.
  Options include `enabled`, `incompatible`, `dependent`, `key_prefix` (default `"-"`),
  `cli_prefix` (default `"--"`) and `persisted` (default `true`, line 232). Its siblings are
  `option()` (`:298`, key prefix `"="`), `config()` (`:395`), `action(keys, description,
  callback)` (`:449`) and `new_action_group(heading)` (`:158`).
- `lua/neogit/lib/popup/ui.lua`:
  - `:96-117` renders a switch as `-k description (--flag)`, with the flag in
    `NeogitPopupSwitchEnabled` or `...Disabled`.
  - `:218-234` lays the actions out as a `Grid` with `gap = 3`, giving one column per action
    group.
  - `:236-272` builds the layout: Variables, then Arguments sections, then the action grid.
- `lua/neogit/lib/popup/init.lua:108-150` (`toggle_switch`) stores state with
  `state.set({popup, cli}, enabled)` and disables `incompatible` switches.
- Screenshot (README asset `d964cbb4…`): the git status buffer fills the top. Under it, a
  bottom pane shows "Variables" (`d branch.master.description unset`, a cycling value
  `[true|false|pull.rebase:false]` with the active value bright), "Arguments"
  (`-r Recurse submodules ... (--recurse-submodules)`), and then four action columns:
  Checkout / Create / (unnamed) / Do. Each action is a coloured single key and a label.
  Unavailable actions are dimmed and italic.

**On screen (Advanced search, query `deploy`):**
```
 Vault search                                                        query: deploy
 Filters
  =t tag            (tag:project/alpha,-archived)
  =y type           (type:)
  =f folder         (folder:Projects/)
  =m modified       [today|this-week|+last-7d|this-month]
  =p priority       (priority:1..3)
 Switches
  -o Open tasks only            (task-todo:"")        +
  -d Due this week              (task-due:this-week)
  -c Case sensitive             (/i off)
  -s Search inside code blocks  (off)
 Run                   Save                     Show
  s search              S save as...             h history
  l live search         P save as graph preset   g graph of results
  q to quickfix         E export results         ? syntax help
```
Each filter row shows the query fragment it adds. The composed query is shown at the top right,
so the user learns the query language while toggling. `-o` is on (`+`, bright). `=m` cycles
through its values, as the `pull.rebase` row does in the screenshot.

**How the source does it:** the popup is a declarative builder: switches, options and actions,
each with a single key. A toggle re-renders the popup in place and nothing runs until an action
key is pressed. The state is persisted per popup name (`persisted = true` by default). When a
switch is enabled, `incompatible` switches are switched off automatically
(`init.lua:149-150`).

**Vault fit:**
- Advanced search (filters and the query language), graph-filter presets, task filter, export,
  and the "Search scope" / "Note type" `vim.ui.select` prompts (`search.lua:51,79`), which are
  really filter toggles.
- Routes:
  - (d), a bottom split or float of its own. This is closest to the screenshot.
  - (b), fzf-lua with the switch block rendered as fzf's `--header` or `--footer`, a
    `transform-header` bind per key, and fzf's `click-header` event. fzf 0.67's man page:
    "Triggered when a mouse click occurs within the header. Sets FZF_CLICK_HEADER_LINE ...
    FZF_CLICK_HEADER_WORD"; `click-footer` exists too. This lets the user toggle filters while
    the result list stays live.
- `picker_rows.lua` would need: a "switch row" (key, label, fragment, on/off state painted
  through a role), a "cycle value" renderer `[a|+b|c]`, and a grid layout for action columns.
  `columns()` already aligns by display width.

**Risks:** single-letter keys clash with typing a query in fzf, so the fzf route needs a modifier
(`alt-`) or a separate mode. Persisted toggles can silently narrow later searches, so the
composed query should always be on screen.

---

### selection-2: In-buffer peek for backlinks (Glance / VS Code peek)

**Source:** DNLHC/glance.nvim (https://github.com/DNLHC/glance.nvim)
- `lua/glance/init.lua:87-136` builds two floats, list and preview, at the cursor row.
  - Placement: `relative = 'win'`, or `'editor'` when "detached".
  - `list.position` is `'right'` and `list.width` is `0.33` (`config.lua:83-84`).
  - `height = 18` (`config.lua:66`).
  - `detached` is true when the window is narrower than 100 columns (`config.lua:69-70`).
- `init.lua:138-186` (`append_virtual_lines`) inserts blank `virt_lines` under the cursor line
  through the window-local namespace (`nvim__ns_set`). The buffer text below the cursor moves
  down, so the peek sits *between* lines of the note instead of covering them.
- The list has foldable groups (`folds.fold_closed`, `folded = true`, `config.lua:121-124`) and
  a winbar title (`list.lua:79-81`). The README says it offers "Full editing capabilities within
  the preview window".

**On screen (cursor on `[[Deploy pipeline]]` in a weekly review):**
```
## Wins
Shipped the [[Deploy pipeline]] migration and paired on [[Release checklist]].
+- Deploy pipeline.md ------------------------------+- Backlinks 7 --------------------+
| 12  ## Rollout                                     | v Projects/Alpha            3   |
| 13  - [ ] Canary in eu-west  #deploy               |     Dashboard           :14      |
| 14  - [/] Blue/green switch  due 2026-12-01        |   > Retro 2026-11       :8       |
| 15                                                 |     Risks               :22      |
| 16  See [[Release checklist]] and [[Runbook]].     | > Daily                     4   |
| 17                                                 | v Weekly                    1   |
|                                         (editable) |     2026-W46            :5       |
+----------------------------------------------------+---------------------------------+
## Next week
- [ ] Follow up on flaky tests with Dana
```
Moving in the list changes the left side, which is a real buffer and can be edited. Two keys
could switch the list between *backlinks of the target* and *the target's outgoing links*.

**Vault fit:**
- Suits: Backlinks, forward links, unlinked mentions, footnotes (peek the definition in place),
  task notifications, and the targets of a broken link.
- Route (d): two floats plus a `virt_lines` spacer. The vault already has preview floats
  (`preview.lua`) and owns `vault_index` backlink data.
- The row grammar would need non-selectable group rows (`v Projects/Alpha 3`) with fold state.
  Group headers do not exist today; every row is selectable.

**Risks:** `nvim__ns_set` is an experimental API (glance's own comment, `init.lua:138-140`).
render-markdown / md-render conceal and virtual lines may interact with the spacer.
`[INFERENCE]` The preview being a real buffer means `autosave` and `watch_channel` fire while
peeking.

---

### selection-3: Dropdown breadcrumbs (folder > note > heading) with pick labels

**Source:** Bekaboo/dropbar.nvim (https://github.com/Bekaboo/dropbar.nvim)
- `lua/dropbar/configs.lua:347-354`: for `ft == 'markdown'` the winbar sources are
  `{ sources.path, sources.markdown }`. The heading symbols come from
  `lua/dropbar/sources/markdown.lua:8-30` (`name`, `level`, `lnum`).
- `configs.lua:372-374` sets `bar.pick.pivots = 'abcdefghijklmnopqrstuvwxyz'`.
- `bar.lua:599-640` is `dropbar_t:pick()`. With one clickable segment it is chosen directly.
  Otherwise each segment gets a label of `ceil(log(n, #pivots))` chars and the bar waits for
  the key.
- `configs.lua:382-388`: `menu.preview = true` ("preview the symbol under the cursor on
  CursorMoved"), `hover = true`, `quick_navigation = true`.
- `menu.lua:956` is `fuzzy_find_open()`, which filters inside a dropdown. A one-line input is
  anchored to the menu (`configs.lua:525-540`, `fzf.win_configs.relative = 'win'`).
- Nested menus open to the right of the previous one (`configs.lua:460-520`, which places a
  menu from `menu.prev_menu._win_configs`).

**On screen (pick mode in a project note):**
```
 Projects > Alpha > Deploy pipeline > Rollout > Canary checks
   [a]      [b]         [c]            [d]         [e]
                         +---------------------------+
                         | # Deploy pipeline         |
                         |   ## Context              |
                         | > ## Rollout            > +--+----------------------+
                         |   ## Risks                |  | ### Canary checks    |
                         |   ## Open questions       |  | ### Blue/green       |
                         +---------------------------+  | ### Rollback plan    |
                                                        +----------------------+
```
Pressing `c` opens the note's H2 list, and the cursor's preview scrolls the note. `/` inside a
dropdown fuzzy-filters it. Pressing `b` lists the sibling notes in `Alpha/`.

**Vault fit:**
- Suits: Outline (as a winbar instead of a picker), folder navigation, sibling notes, and
  "jump to heading".
- What is new against `breadcrumbs.lua`: heading segments, a dropdown per segment, keyboard
  pick labels, preview on cursor move, and filtering inside a menu. Today a click on a folder
  opens `Dashboard.md` or fzf files (`breadcrumbs.lua:47-56`).
- Routes:
  - (c), install dropbar and give it a vault path source. Its markdown source already covers
    headings.
  - (d), extend `breadcrumbs.lua` with its own dropdown floats.
- Rows: the dropdown is a non-fzf list. `picker_rows` HEADING_ICONS and roles `heading1..6`
  apply directly.

**Risks:** two winbar owners (vault breadcrumbs and dropbar) would conflict. dropbar is a large
dependency. Labels on the winbar are small targets for the eye.

---

### selection-4: Tabbed "Vault" home panel with counted sections (lazy.nvim / mason.nvim)

**Source:** lazy.nvim (installed), mason.nvim (installed)
- lazy `lua/lazy/view/render.lua:134-160` draws the tab "pills". Each tab is
  ` Name (K) ` in `LazyButton`, with the active one in `LazyButtonActive` and the `(K)` part
  re-highlighted `LazySpecial` (`:155`). The keys are `H I U S X C L R P D ?`
  (`view/config.lua:47-129`).
- lazy `lua/lazy/view/sections.lua:13-24` is a list of `{title, filter}`.
  `render.lua:265-288` puts each item into the *first* section whose filter matches, and prints
  `Title (count)` only when count > 0.
- Row keys: `<cr>` expands a row's details, `K` hovers, `d` diffs (`view/config.lua:30-33`).
- mason `lua/mason/ui/components/tabs.lua:9-37` draws numbered tabs `(1) All (2) LSP (3) DAP`
  as highlighted blocks. Expansion is `toggle_package_expand = "<CR>"` and help is
  `toggle_help = "g?"` (`lua/mason/settings.lua:151-183`).
- lazy screenshot (README): a row of pill tabs `lazy.nvim | Install (I) | Update (U) | ...`, then
  `Total: 93 plugins`, then sections `Log (6)` and `Loaded (30)` with dimmed counts. Each
  plugin row is followed by an indented detail line (commit hash, conventional-commit type
  coloured, relative time in italics).

**On screen (Health tab):**
```
  Vault (H)   Links (L)   Tasks (T)   Tags (G)  [Health (X)]  Reviews (R)   Help (?)

  1 284 notes   312 open tasks   96 tags                        indexed 2m ago  14ms

  Broken links (12)
    * Projects/Alpha/Deploy pipeline   [[Runbok]]          did you mean Runbook?
    * Daily/2026-11-27                 [[Q4 OKRs#Hiring]]  heading missing
        16  Ask about [[Q4 OKRs#Hiring]] in 1:1                    <- <CR> expanded
  Dead URLs (3)
  Unresolved embeds (2)
  Orphans (41)

  r repair   R repair all   K peek   <CR> details   o open   gx open URL
```
The Tasks tab would bucket by first match: `Overdue (4)`, `Today (6)`, `This week (11)`,
`Waiting (3)`, `Someday (288)`.

**Vault fit:**
- One home for Broken links, Dead URLs, Link repair, Tasks / Task notifications, Vault tags,
  Weekly/All reviews and Saved searches. Each of these is a separate fzf picker today.
- This extends the existing sidebar tab bar (`sidebar.lua:157-196`) with single-key tabs,
  counts, sections, and expandable rows.
- Route (d): a buffer UI like lazy's `float.lua` / `render.lua`.
- Rows need a "section header with count" row and an expandable detail line under a row. Both
  would be extmark/text-buffer rendering, not ANSI strings.

**Risks:** it duplicates data shown by the pickers, so they must share one row builder to stay
consistent. Counts need cheap incremental index queries (`vault_index`).

---

### selection-5: Miller columns for the tag hierarchy and folder > note > heading

**Source:**
- SmiteshP/nvim-navbuddy (https://github.com/SmiteshP/nvim-navbuddy):
  - `lua/nvim-navbuddy/init.lua:11-24`: `window.sections = { left = {size="20%"},
    mid = {size="40%"}, right = {preview="leaf"} }`.
  - Actions `parent`, `children`, `rename`, `delete`, `move_up`/`move_down`, `toggle_preview`,
    `telescope` (`actions.lua:68-110,342-354,520-554,599`).
- stevearc/aerial.nvim `lua/aerial/nav_view.lua:44-110` creates three floats (left, main,
  right). The left column holds the siblings of the parent (`:247`) and the right one the
  children (`:248`). When there are no children it previews code instead (`:258-262`,
  `config.nav.preview`, `config.lua:304-305`).
- echasnovski/mini.nvim `doc/mini-files.txt:8-11` ("column view (Miller columns)", opt-in
  preview). Editing the column buffer and running `synchronize` (default `=`, `:235,608`)
  applies the renames and moves.

**On screen (Tag tree):**
```
+- tags ---------------+- #project ------------+- #project/alpha ----------------------+
|   area            12 | > alpha            12 |   Deploy pipeline        project active|
| > project          34 |   beta              8 |   Release checklist      project active|
|   reading           9 |   archive          14 |   Risks                  note          |
|   review           52 |   -----------------   |   Retro 2026-11          meeting       |
|   person           18 |   Roadmap 2026        |   (sub) #project/alpha/infra       4   |
|                       |   Project template    |                                        |
+-----------------------+-----------------------+----------------------------------------+
 h parent  l child/open  r rename tag  m move  a add tag to note  / filter column  ? help
```
The middle column lists subtags above a rule and notes tagged exactly `#project` below it.
With the cursor on a note, the right column becomes a preview.

**Vault fit:**
- Suits: Tag tree / Vault tags / Rename tag (rename where the tag sits, mini.files-style edit
  then `=` to sync), folder > note > heading navigation, and the command palette by category
  (category > command > description).
- Route (d): three floats like aerial. fzf-lua cannot show three linked lists `[INFERENCE]`.
- The row grammar's `columns()` / `truncate()` fit each column. Rows would need a count badge
  aligned right, which `pad()` already supports.

**Risks:** deep tag trees on narrow screens (the vault's ~120-column stacking rule applies).
Edit-to-rename across hundreds of notes needs a confirm step with a preview (see selection-9).

---

### selection-6: Labelled, cursor-anchored micro-menus for 2 to 9 choices

**Source:**
- leath-dub/snipe.nvim (https://github.com/leath-dub/snipe.nvim):
  - README `:106-109` sets `hints.dictionary = "sadflewcmpghio"`, and `:60-62` allows
    `position = "cursor"` ("sets under the current cursor pos").
  - README `:180-194` replaces `vim.ui.select` with `snipe.ui_select`.
  - Screenshot (README asset `48757fd7…`): a small boxed menu titled `Code actions:` sits over
    the code. Each row starts with one red letter (`s`, `a`, `d`, `f`) followed by the action
    text. There is no prompt and no filter line.
- nvim-orgmode `lua/orgmode/ui/menu.lua:4-26`: menu items carry `label`, `key`, `action`, `hl`,
  with separators and a `prompt`. Fast TODO-state keys are written `TODO(t)` and default to the
  first letter (`docs/configuration.org:50-60`).
- nvimdev/lspsaga.nvim: `code_action.num_shortcut = true` (`lua/lspsaga/init.lua:46-47`),
  implemented as `act:num_shortcut` (`codeaction/init.lua:303`).
- snacks (installed) `lua/snacks/picker/select.lua`:
  - `:42-47` already fits the list height to the item count.
  - `:80-84` merges `kinds[opts.kind]`, so each `vim.ui.select` *kind* can get its own layout.
  - Presets `select` and `vscode` are in `config/layouts.lua:144-177`.
- dressing.nvim's per-kind `get_config` (README `:320-350`) was the old route. The plugin is
  archived and points to snacks (README `:3-4`).

**On screen (link-target disambiguation and link repair):**
```
 ...we agreed in [[Index]] that the rollout waits for QA.
                 +- 3 notes named "Index" -----------------+
                 | a  Projects/Alpha/Index     14 backlinks|
                 | s  Reading/Index             2 backlinks|
                 | d  Archive/2023/Index        archived   |
                 +-----------------------------------------+

 See [[Runbok]] before the window.
     +- Fix [[Runbok]] ---------------------+
     | 1  -> [[Runbook]]           0.92     |
     | 2  -> [[Runbooks/Deploy]]   0.81     |
     | 3  create note "Runbok"              |
     | 4  unlink, keep text                 |
     +--------------------------------------+
```
One keypress chooses. There is no input line and no 80% float. The box opens at the link.

**Vault fit:**
- Suits:
  - Link-target disambiguation.
  - `link_repair` "Choose fix" / "Choose heading fix" (`link_repair.lua:307,327`).
  - "Fix broken link" (`linkdiag.lua:569`).
  - Yes/No confirms (`link_repair.lua:500`, `sidebar_meta.lua:331`).
  - "Sticky project" Keep/Pick new/Clear (`pickers.lua:299`).
  - Search scope and note type (`search.lua:51,79`).
  - Template choice when there are few templates.
- Routes:
  - (c), pass `kind = "vault_link"` etc. and set snacks `picker.sources.select.kinds` with a
    small layout relative to the cursor `[INFERENCE: snacks layout supports relative="cursor"]`.
  - (a), inside fzf use `--jump-labels` and the `jump` action, bound `jump:accept`
    (fzf 0.67 man: "jump (EasyMotion-like 2-keystroke movement)"; example
    `fzf --bind space:jump,jump:accept`).
  - (d), a borderless float of its own.
- `picker_rows.keyed(key, display)` already hides a key. It would need a *visible* label column,
  meaning a `label` role and a fixed width of 1 to 2 chars.

**Risks:** for longer lists the labels stop being memorable, so fall back to a filter above ~9
items. In fzf, mixing labels with the query needs the explicit `jump` trigger.

---

### selection-7: Persistent task layer (Hydra / which-key loop)

**Source:**
- nvimtools/hydra.nvim (https://github.com/nvimtools/hydra.nvim):
  - Hint syntax (README `:184-216`): `_x_` marks a head (coloured by head colour), `^` is an
    alignment spacer, and `%{fn}` inserts a live value that refreshes after every head.
  - Hint `type` is `"window" | "cmdline" | "statusline"`, `position` is one of nine anchors,
    `float_opts` applies (`:223-272`).
  - Colours (`:332-346`): `pink` lets foreign keys run, `amaranth` warns, and `blue`/`teal`
    exit after a head.
- which-key.nvim v3 (installed):
  - `require("which-key").show({ keys = "<c-w>", loop = true })` keeps the popup open until
    `<esc>` (README `:398-408`).
  - The `helix` preset is a small bottom-right box (`lua/which-key/presets.lua:3-17`: `col = -1`,
    `row = -1`, `width {30..60}`).
- mini.clue submodes via `postkeys` (`doc/mini-clue.txt:346-359`).

**On screen (cursor on a task, `<leader>vt`):**
```
 - [/] Canary in eu-west  #deploy  due 2026-12-01  prio 2
                                                +- Task: Canary in eu-west ------------+
                                                |  status  [/]  x done   space open   |
                                                |               / doing  - cancel     |
                                                |               > defer               |
                                                |  due  2026-12-01                    |
                                                |         d +1d  D -1d  w next Mon    |
                                                |         c clear                     |
                                                |  prio 2   p up   P down            |
                                                |  j/k next/prev task      <esc> done |
                                                +-------------------------------------+
```
`[/]`, `2026-12-01` and `2` are `%{status}` / `%{due}` / `%{prio}` live values, redrawn after
each key. The layer stays open while you walk tasks with `j`/`k`.

**Vault fit:**
- Suits: task status changes (the TASK_ICONS marks ` x / - >`, `picker_rows.lua:102-118`),
  due/scheduled nudging, priority, kanban card moves, and calendar day stepping.
- Routes:
  - (c), which-key is installed: `wk.show({keys="<leader>vt", loop=true})` plus mapped heads.
    It cannot show live values in a drawn layout `[INFERENCE: which-key draws its own list
    layout]`.
  - (d), a small hint float of its own with `%{}`-style refresh, the closest to hydra.
- Rows: the hint is a short drawn layout, not rows. It would reuse `paint()` roles for the
  status glyphs.

**Risks:** foreign-key behaviour (pink vs amaranth) decides whether normal motions still work.
It conflicts with insert-mode habits. Live values need a cheap re-parse of the task line.

---

### selection-8: Form buffer for frontmatter, template parameters and advanced search

**Source:**
- stevearc/overseer.nvim (https://github.com/stevearc/overseer.nvim):
  - `lua/overseer/form/init.lua:170-234`: one buffer line per field holds the *value*. The
    label is inline virtual text `*name: ` (`virt_text_pos = "inline"`, `*` = required,
    `:182,195-196`).
  - `:185-190`: once a field has been focused or a submit attempted, an invalid label turns
    `DiagnosticError`.
  - `:255-280`: the focused line shows `schema.desc` (and a `namedEnum` value) as dim
    virtual text, and the field's `choices` are put in `b:overseer_choices` for completion.
  - `:121-124`: `:w` submits ("Submit on buffer write").
  - `doc/reference.md:854-910` lists the schema types `string|boolean|number|integer|list|enum`
    with `name`, `desc`, `order`, `validate`, `optional`, `default`.
- grug-far.nvim (installed):
  - `lua/grug-far/render/input.lua:84-101` writes the input labels as `virt_lines_above` and
    `:120-127` writes placeholder text.
  - Screenshot (README asset `4d0dae67…`): a full-height buffer. Labelled inputs
    `Search: / Replace: / Files Filter: / Flags: / Paths:` sit at the top with italic
    placeholder examples (`e.g. *.lua *.{css,js} **/docs/*.md`). Below are a `ripgrep` rule,
    `1467 matches in 104 files`, and results grouped by file with line numbers, highlighted
    matches and `[n]` indices on the right.

**On screen (frontmatter editor as a form):**
```
+------------------------ Frontmatter: Deploy pipeline.md ------------------------+
| *title:    Deploy pipeline                                                      |
| *type:     project                    one of: project meeting person reading    |
|  status:   activ                      <- label red: not in active|paused|done   |
|  tags:     project/alpha, deploy                                                |
|  due:      2026-12-15                                                           |
|  priority: 2                                                                    |
|  aliases:  Pipeline, CI/CD                                                      |
+--------------------------------------------------- :w apply   q cancel   ? help-+
```
**On screen (advanced search as a grug-far form):**
```
 * Text:      deploy
 * Tag:       project/alpha, -archived
 * Type:      e.g. meeting  project  person
 * Modified:  last-7d
 * Tasks:     e.g. task-todo:""  task-due:<today
 --------------------------- 23 matches in 9 files . 14ms ----------------------------
 * Projects/Alpha/Deploy pipeline.md
     14  - [ ] Canary in eu-west  #deploy                                          [1]
     16  See [[Release checklist]] and the deploy runbook.                         [2]
```

**Vault fit:**
- Suits:
  - The frontmatter editor: one prompt per field today (`frontmatter_editor.lua:55-83`). The
    form lets the user edit every field with normal motions and validate before writing.
  - Templates: pick a template, then a form of its variables (title, project, date), the
    overseer "template then params" flow.
  - Advanced search, with one labelled line per filter family.
  - Capture.
- Route (d): an editable buffer with extmark labels. The vault's
  `completion_frontmatter.lua` / `completion_tags.lua` can complete inside value lines.
- Rows: not picker rows. The form needs a field schema (the vault already infers field types in
  `frontmatter_editor/type_utils.lua`).

**Risks:** list-valued YAML (multi-line lists, nested maps) does not fit "one line per field".
The `:w` semantics must not write the note itself.

---

### selection-9: Fix menu with a diff preview of the effect (lspsaga code action)

**Source:** nvimdev/lspsaga.nvim
- `lua/lspsaga/codeaction/preview.lua:6-85` (`get_action_diff`) applies the action's edit to a
  copy of the lines and runs `vim.diff(...)`.
- The result is shown in a float with `filetype = 'diff'` (`:175`) beside the action list.
- Number keys choose an action (`init.lua:46-47`, `num_shortcut = true`).

**On screen (Link repair):**
```
+- Fix [[Runbok]] (4 notes) ------------+- Daily/2026-11-27.md ----------------------+
| 1  -> [[Runbook]]            0.92     | @@ -16 +16 @@                              |
| 2  -> [[Runbooks/Deploy]]    0.81     | -See [[Runbok]] before the window.         |
| 3  create note "Runbok"               | +See [[Runbook]] before the window.        |
| 4  unlink, keep text                  |                                            |
| 5  ignore in this note                |  same fix also applies in:                 |
|                                       |    Projects/Alpha/Risks.md:22              |
|                                       |    Weekly/2026-W47.md:9                    |
+---------------------------------------+--------------------------------------------+
```

**Vault fit:**
- Suits: Link repair, Broken links, Rename tag / Remove tag (preview each affected line), and
  Auto-link buffer (preview the line after wrapping a mention in `[[ ]]`).
- Route (b): fzf-lua with a custom previewer that returns a `vim.diff` string for the focused
  fix. The row stays a `keyed()` non-file row. Number keys can come from fzf `--bind 1:pos(1)+accept`
  `[INFERENCE: fzf pos() action]`.
- Rows would need the role pair `ok`/`error` for `+`/`-` lines in the preview. Those roles
  exist.

**Risks:** computing every fix's diff up front is wasted work, so compute it when focused.
Multi-note fixes need a summary as well as the diff.

---

### selection-10: Grouped "Connections" tree with sections and counts (trouble.nvim v3)

**Source:** trouble.nvim (installed)
- `lua/trouble/sources/lsp.lua:64-70`: `groups = {{ "filename", format = "{file_icon}
  {filename} {count}" }}`, row `format = "{kind_icon} {symbol.name} {text:Comment} {pos}"`.
  `:83-91` makes one view out of several `sections` (definitions, references, ...).
- `lua/trouble/format.lua:65-170` defines the named formatters (`pos`, `count`, `filename`,
  `dirname`, `kind_icon`, `directory`, ...).
- `lua/trouble/config/init.lua`: `zo/zc/zM/zR/...` fold keys (`:78-92`), `P` toggle_preview
  (`:77`), example filter toggles `gb`/`s` (`:93-105`), `preview.type = "main"` (`:35-36`),
  `follow = true` (`:23`).
- `lua/trouble/sources/init.lua:21` (`M.register(name, source)`) registers a custom source.
- Screenshot (README asset `481bc1f7…`): a right sidebar with stacked titled sections,
  "Document Symbols 18", "Definitions 1", "References 3", "Type Definitions 1". Counts sit in
  small badges, the tree has indent guides, and a bottom panel shows a folder > file > item tree
  with per-node counts.

**On screen (right sidebar for the current note):**
```
 Connections: Deploy pipeline
 v Backlinks  7
   v Projects/Alpha/  3
     v Dashboard.md  1
         14  - Pipeline: [[Deploy pipeline]] owner @dana
     > Retro 2026-11.md  1
     > Risks.md  1
   > Daily/  4
 v Outgoing  5
     Runbook   Release checklist   Q4 OKRs   Dana   CI
 > Unlinked mentions  3
 v Broken  1
     16  [[Runbok]]
```

**Vault fit:**
- Suits: Backlinks, Related notes, Broken links, Tasks (group by note or by due bucket), Tag
  tree, Footnotes.
- Route (c): a trouble custom source using its `{field}` formatter templates, sections and
  folds.
- Rows: the vault's row grammar would gain a *template* layer:
  `"{icon} {title} {count:muted}"` mapped onto `paint()` roles, the way trouble maps
  `{text:Comment}`.

**Risks:** trouble brings its own highlight groups and icons, so they must be mapped onto the
vault's roles. Trouble's sidebar would overlap the vault sidebar's role.

---

### selection-11: Edit-in-place result lists (quicker.nvim / grapple / mini.files)

**Source:**
- stevearc/quicker.nvim (https://github.com/stevearc/quicker.nvim): README `:25-26` ("Editable
  buffer - make changes across your whole project by editing the quickfix buffer and `:w`").
  `expand({ before = 2, after = 2 })` shows context lines (`:152,267-276`), with
  `QuickFixHeaderHard/Soft` dividers (`:255-256`).
  - Screenshot (README asset `90cf87dd…`): aligned columns `file | lnum | text` separated by
    thin vertical bars. The text is syntax-highlighted.
- cbochs/grapple.nvim README `:823`: the tags popup "can be modified like a regular buffer;
  meaning items can be selected, modified, reordered, or deleted with well-known vim motions".
  - Screenshot (`1b350ddf…`): a numbered list `1 README.md / 2 lua/grapple.lua / 3 oil://...`
    in a titled float.
- mini.files `synchronize` (`doc/mini-files.txt:235-255`).

**On screen (Auto-link buffer / unlinked mentions):**
```
 Unlinked mentions of "Deploy pipeline"  6 in 4 notes           edit, then :w to apply
 Daily/2026-11-25.md    |   8 | Talked to Dana about the [[Deploy pipeline]] cutover.
 Daily/2026-11-26.md    |   3 | deploy pipeline is green again
 Projects/Beta/Plan.md  |  41 | Reuse the Alpha [[Deploy pipeline|deploy pipeline]] stages.
 Projects/Beta/Plan.md  |  57 | ...after the deploy pipeline freeze lifts.
 ------------------------------ 2 changed lines -------------------------------------
```
**On screen (Pins as an editable list):** `1 Deploy pipeline / 2 Q4 OKRs / 3 Reading list`.
Reorder with `ddp`, delete with `dd`, then `:w`.

**Vault fit:**
- Suits: Auto-link buffer, Rename tag, Remove tag, search results for batch edits, pins (order
  them), saved searches (rename or delete), and search history pruning.
- Routes:
  - (c), send results to quickfix and install quicker.
  - (d), a buffer of the vault's own that keeps `file:line:col:` like the FILE row grammar, so
    the same rows serve fzf and the editable list.

**Risks:** concurrent edits to the target notes. Large edits need an undo or summary. The
vault's `autosave` / watcher must not race with the batch write.

---

### selection-12: Context menu with nested submenus and mouse (nvzone/menu + volt)

**Source:**
- nvzone/menu (https://github.com/nvzone/menu):
  - Items `{ name, cmd, rtxt, hl, items }`, with `{ name = "separator" }`
    (`lua/menus/default.lua:1-40`).
  - The `rtxt` string is *mapped as a key inside the menu* (`lua/menu/mappings.lua:7-23`).
  - An `items` entry opens a nested menu (`mappings.lua:26-35`, `ui.lua:39-49`, where a `>` is
    appended to `rtxt`).
  - The window is `relative = config.mouse and "mouse" or "cursor"` (`init.lua:41`), and
    `<LeftMouse>` is handled (`mappings.lua:54`).
  - Hover is rendered by nvzone/volt (`lua/volt/events.lua:59-80`).
- Screenshot (README asset `c8402279…`): a dark borderless panel. The rows are "Format Buffer
  <leader>fm", "Code Actions <leader>ca", then a rule, then a highlighted "Lsp Actions >" row
  with its submenu open to the right (Goto Definition gd, ...). Dimmed right-aligned keys,
  coloured items ("Open in terminal" in red), and thin separators between groups.

**On screen (right-click or `<leader>.` on a wikilink):**
```
 ...paired on [[Release checklist]] after standup.
              +-----------------------------------+
              | Open                        <CR>  |
              | Open in split                s    |
              | Peek                         K    |
              |-----------------------------------|
              | * Backlinks (4)              >    +--+---------------------------+
              | Rename target...             r    |  | Projects/Alpha/Dashboard  |
              | Copy as markdown link        y    |  | Retro 2026-11             |
              |-----------------------------------|  | Weekly/2026-W47           |
              | Tags  #release #process      >    |  | Daily/2026-11-20          |
              +-----------------------------------+  +---------------------------+
```

**Vault fit:**
- Suits: actions on the thing under the cursor (wikilink, tag, task, heading, embed). Also a
  second-level "actions for the selected row" menu inside any picker, replacing fzf-lua's
  hidden `ctrl-*` actions.
- Routes:
  - (c), nvzone/menu with vault item tables.
  - (d), a float of its own.
- Rows: the `CATEGORY_ICONS` / `keymap` roles fit directly. Rows need a right-aligned key column
  (`pad()`).

**Risks:** mouse-first design. Submenus need predictable placement near the right edge. The key
mapped from `rtxt` must not shadow motions.

---

### selection-13: Calendar date picker with a key grammar, typed dates and a heatmap

**Source:**
- nvim-neorg/neorg `lua/neorg/modules/core/ui/calendar/module.lua:124-140` has modes
  `standalone`, `select_date`, `select_range` (via `add_mode`, `:91-92`).
- `views/monthly/module.lua`:
  - `:285-316,521-523` renders as many months as fit the width.
  - Keys:
    - `h/l` day, `j/k` week, `H/L` month, `m/M`, `y/Y` year, `t` today
      (`:589-740,891-901`).
    - `w/W` week starts, and `d<n>` for weekday n (1 = Monday) (`:891-901`).
    - `f<char>` jumps to the next month starting with char, repeatable with `;` / `,`
      (`:795-840`).
    - `?` opens help (`:903-1017`).
    - `i` opens a one-line input titled "Date (`?` for help)" whose text is parsed by
      `core.tempus.parse_date` (`:1019-1140`).
- nvzone/volt typr stats screenshot (README asset `b1653de3…`): an "Activity" panel with a
  GitHub-style heatmap of rows Sun..Sat by month columns Jan..Jul. A `TAB Toggle Months` key
  hint and a `Less . . . More` legend sit beside it, alongside bar charts and tables. Volt ships
  `ui/graphs/bar.lua`, `dot.lua`, `table.lua`, `tabs.lua`, `slider.lua`.

**On screen (choose a due date for the task under the cursor):**
```
 Due date for "Canary in eu-west"                         i type a date   ? help   q quit
       November 2026               December 2026                 January 2027
  Mo Tu We Th Fr Sa Su        Mo Tu We Th Fr Sa Su         Mo Tu We Th Fr Sa Su
                     1            1  2  3 [4] 5  6                    1  2  3
   2  3  4  5  6  7  8         7  8  9 10 11 12 13          4  5  6  7  8  9 10
   9 10 11 12 13 14 15        14 15 16 17 18 19 20         11 12 13 14 15 16 17
  16 17 18 19 20 21 22        21 22 23 24 25 26 27         18 19 20 21 22 23 24
  23 24 25 26 27(28)29        28 29 30 31                  25 26 27 28 29 30 31
  30                           . 3 due   : 5 due   ! overdue
 +- Date (? for help) -----------------------------------------------------------+
 | next fri                                                                       |
 +--------------------------------------------------------------------------------+
```
**On screen (daily notes heatmap, a "Calendar" picker variant):**
```
 Daily notes 2026                       Less  . : * #  More             TAB months/weeks
        Jan      Feb      Mar      Apr      May      Jun      Jul      Aug ...
  Mon   . : * .  # : . *  . . : *  ...
  Tue   : * # .  . : * #  * . . :  ...
```

**Vault fit:**
- Suits:
  - Task due/scheduled date selection, which today goes through a prompt or a picker.
  - A date-range filter for search (`modified:`, `created:` ranges via `select_range`).
  - Weekly reviews (pick a week).
  - Daily note navigation.
- Route (d): the vault already has a calendar UI (`calendar.lua`, with indicators per day,
  `:82,103,215`). What is new is the select-date/range *mode*, the multi-month span, the
  `f<char>` / `d<n>` grammar, the typed-date line, and the heatmap.
- The vault's `date_utils` can parse the typed line `[INFERENCE: natural-language coverage
  unknown]`.

**Risks:** typed-date parsing scope. Heatmap glyph density on light `soft-paper` needs
role-based colours, not fixed ones.

---

### selection-14: Numbered launcher groups that expand at show time (which-key `expand`)

**Source:**
- which-key.nvim (installed):
  - README `:264-299`: mapping fields include `expand` ("`fun():wk.Spec` nested mappings")
    and `desc`/`group`/`icon` as functions "evaluated every time the popup is shown" (`:278-279`).
  - Built-in example: `require("which-key.extras").expand.buf` ("creates numerical key to
    buffer mappings").
  - Icon rules with colours (`lua/which-key/config.lua:122-135`).
- Screenshot (README asset `89277334…`): a three-column grid under the dashboard. Each row is
  `key -> icon label`, groups are prefixed `+`, and `<esc> close <bs> go up a level` is centred
  at the bottom.
- otavioschwanck/arrow.nvim README `:112`: `index_keys = "123456789zxcbnm..."` ("1st bookmark
  will be accessible by 1, and 12th - by c").

**On screen (`<leader>vp`, helix preset bottom-right):**
```
                                              +- Pins -------------------------------+
                                              | 1 -> * Deploy pipeline               |
                                              | 2 -> * Q4 OKRs                       |
                                              | 3 -> * Reading list                  |
                                              | 4 -> * Daily 2026-11-28              |
                                              | 5 -> * Weekly 2026-W48               |
                                              | a -> + pin current note              |
                                              | e -> + edit pins (selection-11)      |
                                              |       <esc> close  <bs> up a level   |
                                              +--------------------------------------+
```

**Vault fit:**
- Suits: pins, frecency/recent (`<leader>vr1..9`), saved searches, graph presets, templates
  (when there are few), and the "jump to today/this week" daily notes.
- Route (c): which-key, with `expand` returning vault items. Two keys reach a note with no
  fuzzy step.
- Rows: which-key draws its own rows, so the vault would supply `icon = {icon=..., hl=...}`
  from `picker_rows.ICONS` and roles.

**Risks:** expansion runs on every popup open, so it must be cached. Numeric keys are stable only
if the order is (pins yes, frecency no).

---

### selection-15: Labels on what is already on screen (flash.nvim matcher + window big letters)

**Source:**
- flash.nvim (installed):
  - `require("flash").jump({ matcher = function(win) ... return {{pos=..., end_pos=...}} end,
    action = function(match, state) ... state:restore() end })` (README `:471-502`; the
    example labels diagnostics and opens a float without moving the cursor).
  - Label options are `label.style = "overlay"|"eol"|"right_align"|"inline"`,
    `before`/`after`, `uppercase`, `rainbow` (README `:161-185`).
- s1n7ax/nvim-window-picker README `:60-69,96`: `hint = 'floating-big-letter'` (with `font =
  'ansi-shadow'`) or `'statusline-winbar'`, and `selection_chars = 'FJDKSLA;CMRUEIWOQP'`.

**On screen (follow or peek a link without moving the cursor):**
```
 Shipped the [[Deploy pipeline]]a migration, paired on [[Release checklist]]s
 and logged it under #deployd. See [[Runbook]]f.
 - [ ] Canary in eu-westg   - [/] Blue/green switchh
```
`a`/`s`/`f` follow (or peek, selection-2) a link, `d` opens the `#deploy` tag view, and `g`/`h`
open the task layer (selection-7) on that task. Then:
```
 Open [[Runbook]] in which window?
  +------------------+  +------------------+  +------------------+
  |   ___            |  |  _____           |  |   ____           |
  |  | __|           |  | |_   _|          |  |  |  _ \          |
  |  | _|            |  |   | |   (J)      |  |  | |_) |  (D)    |
  |  |_|    (F)      |  |   |_|            |  |  |____/          |
  +------------------+  +------------------+  +------------------+
```

**Vault fit:**
- Suits: "follow link", "peek link", "toggle this task" and "open tag", all without a picker.
  For notes with many links this beats a Forward-links picker. It also chooses the target
  window for open-in-split.
- Route (c): flash with a vault matcher returning wikilink, tag and task ranges, which the vault
  already parses (`link_scan.lua`, `patterns.lua`). The window step uses nvim-window-picker or
  a floating letter of the vault's own (d).
- Rows: none. The label colour should come from a role (`accent`).

**Risks:** label clutter in dense notes. Conceal from render-markdown changes the visual column
of links `[INFERENCE]`.

---

### selection-16: Command palette with visible key and command columns and frecency

**Source:**
- FeiyouG/commander.nvim README `:103-122`: `components = { "DESC", "KEYS", "CMD", "CAT" }`
  ("Order matters, and components may repeat"), with matching `sort_by` and a `separator`.
- mrjones2014/legendary.nvim:
  - README `:46` ("Sort by frecency ... how frequently and how recently you've used an item").
  - Frecency settings `db_root`, `max_timestamps` (`:405-410`).
  - `col_separator_char = '│'` (`:345`).
- blink.cmp (installed) `lua/blink/cmp/config/completion/menu.lua:59-79`: the menu `draw.columns =
  {{'kind_icon'},{'label','label_description', gap = 1}}` composes named components into
  columns.

**On screen (Vault Command):**
```
 Vault Command                                                               9/96
 * ren
   * Edit   Rename note              <leader>vR   :VaultRename           used 2h ago
   * Tags   Rename tag               <leader>vtr  :VaultTagRename        used 3d ago
   * Links  Repair links in note     <leader>vlr  :VaultLinkRepair
   * Tags   Remove tag               <leader>vtx  :VaultTagRemove
```

**Vault fit:**
- The command palette already has categories (`CATEGORY_ICONS`). What is new: a key column
  (teaching the keymap, which pairs with selection-14), a `:Command` column, and frecency
  ordering. The vault already has `frecency.lua` for notes.
- Route (a): `picker_rows.columns()` with the `keymap` and `command` roles, which exist, plus
  frecency sort.

**Risks:** wide rows on narrow screens, so drop the command column under ~120 columns, the same
breakpoint as the layout.

---

### selection-17: A vault-flavoured command line with completion as the chooser (noice + blink)

**Source:**
- noice.nvim (installed) `lua/noice/config/init.lua:18-32`: `cmdline.format` entries
  `{ pattern = ..., icon = ..., lang = ..., title = ..., view = ... }`. Examples are `lua`
  (`"^:%s*lua%s+"`), `help`, `filter`, `calculator`. The user config uses
  `view = "cmdline_popup"` (`lua/andrew/plugins/noice.lua:63-65`).
- blink.cmp (installed) has cmdline completion config (`lua/blink/cmp/config/init.lua:47`,
  `config/sources.lua:73`).

**On screen (`:VaultSearch tag:pro`):**
```
              +- Vault search -------------------------------------------+
              | *  tag:project/al|                                        |
              +----------------------------------------------------------+
                 # project/alpha            34 notes
                 # project/alpha/infra       4 notes
                 # project/archive          12 notes
```

**Vault fit:**
- Suits: power users of the query language (search, saved searches, graph filter). The
  completion popup is the selection UI and the line is the query.
- Route (c): a noice format pattern `^:%s*Vault%w*%s+` with its own icon, title and `lang`. The
  vault's `search/completion.lua` supplies the items.

**Risks:** cmdline completion of user-command args depends on the command's `complete`
function. `[INFERENCE]` It is unknown whether the vault commands define one.

---

### selection-18: Sortable table view for tasks and reviews (nui.table / volt table)

**Source:**
- nui.nvim (installed) `lua/nui/table/README.md:12-33`: `columns` with `accessor_key` or
  `accessor_fn`, `header`, `cell = function(cell) return Text(..., "DiagnosticInfo") end`, and
  grouped header columns (a `header` with child `columns`).
- nvzone/volt `lua/volt/ui/table.lua`. The typr screenshot shows boxed tables with icon headers
  ("Total time", "Tests", "Lowest", ...).

**On screen (Tasks):**
```
 Tasks  open 312 . grouped by project                     sort: due ^    s sort  g group
+-----------------------------+------------+------+---------+--------------------------+
| Task                        | Due        | Prio | State   | Note                     |
+-----------------------------+------------+------+---------+--------------------------+
| Canary in eu-west           | 2026-12-01 |   2  | doing   | Deploy pipeline          |
| Write rollback plan         | 2026-12-03 |   1  | open    | Deploy pipeline          |
| Review hiring loop          | 2026-11-20 |   2  | overdue | Q4 OKRs                  |
+-----------------------------+------------+------+---------+--------------------------+
```

**Vault fit:**
- Suits: tasks, All reviews / Weekly reviews (week, notes written, tasks closed), Dead URLs
  (URL, status, last checked), and frontmatter "dataview"-style listings by `type`.
- Route (d): nui.table in a float or split. A fuzzy filter could be layered by re-rendering on
  input.
- Rows: the column model mirrors `columns()`. Cells would use roles (`task_open`, `warn`,
  `error`).

**Risks:** a table is weak for long free text. It overlaps with the existing kanban and timeline
views.

---

### Cross-cutting observations (`selection`)

1. **Keys are part of the row.**
   - Neogit, lazy, mason, which-key, hydra, the orgmode menu, snipe, nvzone/menu and the neorg
     help all *print* the key that selects or acts on a row (`(I)`, `-o`, `1 ->`, red `s`).
   - The vault's rows hide keys (`keyed()` + `--with-nth 2..`) and teach nothing about actions.
     fzf-lua's `ctrl-*` actions are invisible.
   - A visible "key" column, or a footer listing actions (fzf `--footer`), is the most common
     pattern the vault lacks.
2. **State is shown in place before acting.**
   - Neogit switches, grug-far inputs, the overseer form and hydra `%{}` values all show the
     *current* parameters and let you change them without leaving.
   - Vault pickers mostly encode parameters in the query or in separate prompts (`search.lua:51,79`).
3. **Anchor to context.**
   - Glance (inside the buffer at the cursor), snipe and nvzone/menu (at the cursor or mouse),
     dropbar (on the winbar) and flash (on the text itself) put the choice where the user is
     looking.
   - Every vault chooser opens the same centred 80% float, even for a Yes/No.
4. **Size to content.**
   - snacks select fits its height to the item count (`select.lua:42-47`), nvzone/menu takes
     its width from the items (`init.lua:37`), and glance has a fixed 18 rows.
   - A 2-item choice in an 80% x 80% box is the biggest mismatch in the vault today.
5. **Group, count, fold.**
   - Lazy sections with `(count)` and first-match bucketing, trouble groups with count badges
     and fold keys, and mason tabs.
   - The vault's rows are flat, and the only count is the `matched/total` info line. Headers that
     cannot be selected do not exist in fzf `[INFERENCE]`, which is why these views tend to be
     buffers, not fzf.
6. **Edit to select, `:w` to commit.**
   - grapple, quicker, mini.files and the overseer form treat the list as a buffer. Vim
     motions *are* the selection UI and saving confirms.
   - This suits the vault's batch operations (auto-link, rename tag, pins) better than
     multi-select in fzf.
7. **Preview the effect, not the file.**
   - lspsaga's diff of the code action and grug-far's live results under the inputs.
   - Vault previews show the note. For repair, rename and auto-link, the useful preview is the
     changed line.
8. **`?` everywhere.**
   - lazy `?`, mason `g?`, trouble `?`, neorg `?` inside the calendar *and* inside the date
     input, and which-key's `<bs> go up a level`.
   - Vault help is a separate float (`search/help.lua`) or a static help line.
9. **What the vault has that these lack.**
   - One row grammar and one role-based colour source (`paint()` reads live highlight groups)
     shared by every picker. Each plugin above instead ships its own highlight namespace
     (`NeogitPopup*`, `Lazy*`, `Trouble*`, `ExBlack*`) and looks different from the others.
   - The vault also measures itself (the `14ms` info line), which none of these show except
     lazy's profile view.
   - The way forward these sources suggest: keep `picker_rows` roles and icons as the single
     vocabulary. Grow non-fzf *renderers* that speak it: an extmark or virtual-text renderer for
     headers, counts, labels and fold markers, a form renderer and a menu renderer. Do not grow
     more fzf options.

## 9. Note-taking, PKM and task plugins

Sources are shallow clones (HEAD as of 2026-11-28) under `/tmp/picker-ui-research/notes/<repo>/`.
Source paths below are relative to that clone. Vault paths are relative to `~/.config/nvim/`.
In mockups `*` stands for an `nf-md-*` icon. Other symbols (`▎ ■ □ ▶ ▼ › ─`) are plain Unicode
and not private-use code points.

What the vault does today (checked): note pickers list files path-first through `file_row`,
open/split/vsplit/tab are the only actions on file pickers (`lua/andrew/vault/engine.lua:709-717`),
no picker reads the typed query in an action, and the only `--header` lines are in Tag tree, Command
palette, search and task notifications (`tags.lua:167`, `command_palette.lua:334`,
`search/advanced.lua:502`, `task_notify.lua:164`).

---

### notes-1: Act on the query as well as the row (create, insert link, yank, pin) with the keys shown

**Source**
- obsidian.nvim: `lua/obsidian/config/default.lua:161-172` sets `picker.note_mappings`
  (`new = "<C-x>"`, `insert_link = "<C-l>"`, `bookmark = "<C-b>"`) and `picker.tag_mappings`
  (`tag_note = "<C-x>"`, `insert_tag = "<C-l>"`). In `lua/obsidian/picker/init.lua:288-355` the
  *query* mappings (work on the typed text) are kept apart from the *selection* mappings (work on
  the picked rows). `tag_note` carries `fallback_to_query`, `keep_open` and `allow_multiple`.
  `lua/obsidian/picker/fzf.lua:109-116` hands `fzf_opts.query` to query mappings.
  `lua/obsidian/picker/util.lua:37-67` builds the prompt as
  `Title | <CR> confirm | <C-x> new | <C-l> insert link | <C-b> bookmark`.
  `lua/obsidian/picker/mappings.lua:9-76` has the callbacks: insert a link with `note:format_link()`,
  add tags to the calling buffer's frontmatter, create a note from the query.
- zk-nvim: `lua/zk/pickers/fzf_lua.lua:43` uses `--header` "CTRL-E: create a note with the query as
  title". In `:72-76`, `ctrl-e` reads `require("fzf-lua").config.__resume_data.last_query`.
  zk core `internal/adapter/fzf/note_filter.go:93-107` writes the destination directory into the
  binding's description ("… with the query as title in journal/") and runs
  `become("zk" new <dir> --title {q})`.
- telekasten.nvim: `doc/telekasten.txt:203-211` (`keybinds.picker`: `yank_link = "<c-y>"`,
  `paste_link = "<c-i>"`). `lua/telekasten.lua:962-1000` adds these keys to *every* picker.
  `close_after_yanking` and `insert_after_inserting` (`lua/telekasten.lua:1215-1235`) decide
  whether the picker stays open and whether insert mode comes back.
- wiki.vim: `lua/wiki/fzf_lua.lua:6-26`. When nothing matches, `<CR>` opens or creates the page
  named by `last_query`. Links in visual mode use the selection as the link text (`:74-108`).

**On screen** (vault "Find note", query matches nothing):
```
╭────────────────────────────────── Find note ──────────────────────────────────╮
│ *  weekly retro                                                               │
│ ───────────────────────────────────────────────────────────────────────────── │
│  enter open · ctrl-l insert [[link]] · ctrl-y yank link · alt-p pin           │
│  ctrl-x new "weekly retro" in Inbox/  (template: note)                        │
│                                                                               │
│                                                                               │
│                                              0/2,412  ·  no match  ·  4ms     │
╰───────────────────────────────────────────────────────────────────────────────╯
```
With the input empty, fzf's ghost text explains the same thing: `type a title; ctrl-x creates it`.

**How the source does it.** Every action is a key in the picker's action table. A query action
ignores the selection and reads the last query. A selection action gets the picked entries; when
the action allows it, that is several entries, and otherwise the plugin refuses (obsidian
`fzf.lua:100-103`). The keys are listed in the picker's own chrome: the prompt for obsidian, the
fzf header for zk.

**Vault fit.** Find note, frecency/recent, pins, Related notes, Backlinks, live search, Vault tags
(insert `#tag` or add it to the current note's frontmatter, picker stays open), Templates. Route
**(a)**: fzf-lua `actions` take `function(selected, opts)`, and the query is
`fzf-lua.config.__resume_data.last_query`, the same thing zk and wiki.vim read. fzf 0.67 adds
`--ghost=TEXT` for an empty input, and a `zero` event (`fzf --man`: "Triggered when there's no
match") that can `change-header(...)` to "ctrl-x creates '…'". `picker_rows.lua` would need:
- one *action legend* helper (key and verb painted with the `keymap` role, `·` between them) so
  every picker's header reads the same;
- a `link_text(row)` that formats `[[title]]` / `[[path|alias]]` from a row's key.

**Risks.** In terminals `<C-i>` is `<Tab>`; telekasten's doc warns about this (`doc/telekasten.txt:200-202`).
The vault already uses `ctrl-x` for "delete preset" (`graph_filter/presets.lua:108`) and `ctrl-a`
for "accept all" in two pickers, so it needs one key table for all pickers. "Create from query"
needs a folder and template choice, which is why zk prints the folder in the label.

---

### notes-2: Title-first note rows, with one extra row per alias (the alias row links `[[note|alias]]`)

**Source**
- org-roam.nvim: `lua/org-roam/config.lua:207-232`. `ui.select.node_to_items(node)` returns the
  title *and each alias* as separate items. An item can be `{label, value}`: the label is shown and
  the value is what gets inserted as the link description. `lua/org-roam/ui/select-node.lua:36-55`
  keeps the node id on every item, so an alias row resolves to the same node.
- zk-nvim: `lua/zk/pickers/fzf_lua.lua:80-87` emits rows as `absPath \x01 title` with
  `--with-nth 2`, so only the title shows. The custom previewer recovers the path
  (`fzf_lua_previewer:parse_entry`, `:19-23`). zk core's default line starts with
  `title-or-path` (`internal/adapter/fzf/note_filter.go:171`).
- The counterexample is obsidian.nvim: quick switch shows `icon relative/path`
  (`lua/obsidian/picker/init.lua:190-192`), and only the tag and property pickers use
  `note:display_name()` (`actions.lua:1456`).

**On screen** (vault "Find note", query `k8s`):
```
╭─────────────────────────────── Find note ───────────────────────────────╮
│ *  k8s                                                                  │
│ ─────────────────────────────────────────────────────────────────────── │
│ *  Kubernetes networking                    areas/infra/k8s-networking  │
│ *  ↳ k8s net                      alias     areas/infra/k8s-networking  │
│ *  ↳ CNI notes                    alias     areas/infra/k8s-networking  │
│ *  K8s upgrade checklist                    projects/homelab/k8s-upgrade│
│ *  Incident 2026-10-03: k8s DNS             logs/incidents/2026-10-03   │
╰─────────────────────────────────────────────────────────────────────────╯
```

**How.** Items come from the note index, not from the filesystem. The display text (title or alias)
and the identity (id/path) are different fields. Choosing an alias row inserts the alias as the
link label.

**Vault fit.** Find note, frecency/recent, pins, Related notes, insert-link flows. Route **(a)**:
use keyed rows (title shown, path in the hidden key). The cost is the builtin file previewer:
fzf-lua's `entry_to_file` parses the display, so the vault needs either a previewer `parse_entry`
override (as zk does) or the path kept as a dim trailing field. `picker_rows.lua` would gain:
- a `note_row{title, alias_of, path}` variant: key = path, display = title first, dimmed `dir/file`
  on the right;
- an `alias` role (muted italic);
- an `↳` marker.

**Risks.** Alias rows inflate the count, so the info line should count notes rather than rows.
To keep a note's title above its aliases, use `--tiebreak index` and emit rows in title→alias order.
File actions (split, tab) need the key, not the display.

---

### notes-3: Backlinks with their surrounding paragraph, expandable, keys listed in the panel

**Source**
- org-roam.nvim node buffer, `lua/org-roam/ui/node-buffer/buffer.lua`:
  - `:11-32` key table (`<Enter>` open in another window, `<Tab>` expand/collapse, `<S-Tab>`
    expand all, `<C-r>` refresh), printed at the top as "Press <Enter> to open a link in another
    window" (`:213-231`, toggled by `ui.node_buffer.show_keybindings`);
  - `:49-55` the `▶`/`▼` markers;
  - `:386-405` rows as `▶ Title @ row,col`;
  - `:418-422` the section label `Backlinks (N)`;
  - `:83-185` `load_lines_at_cursor`, which expands a link into the *whole element that contains it*
    (directive, the entire list, heading text, paragraph, drawer, property drawer, table) and
    highlights it lazily as org (`:71-76`);
  - "Fixed Node:" freezes the panel instead of following the cursor (`:235`,
    `doc/org-roam.txt:1861-1895`);
  - `unique` keeps one link per node (`doc/org-roam.txt:1067-1080`).
- markdown-oxide hover, `src/ui.rs:8-49`: the hover is "File/Heading/Block Preview" text, then
  `# Backlinks` with up to 20 lines of `- path: line`. The docs say this is because "I write most
  of the content for a note … in backlinks to the note" (`docs/Markdown Oxide Docs/Features Index.md:146-155`).

**On screen** (vault Backlinks picker; the preview pane shows the enclosing list or paragraph):
```
╭──────── Backlinks · Kubernetes networking ────────╮╭───────────── context ──────────────────╮
│ *  cluster-runbook        @ 42,7     3 links      ││ cluster-runbook › ## Networking        │
│ *  homelab                @ 17,12                 ││                                        │
│ *  daily/2026-11-21       @ 8,10                  ││ - Pods get IPs from the Calico pool    │
│ *  reading/k8s-in-action  @ 120,3                 ││ - Service CIDR 10.96.0.0/12, see       │
│                                                   ││   [[Kubernetes networking]] for the    │
│                                                   ││   CNI comparison table                 │
│                                                   ││ - kube-proxy runs in IPVS mode         │
╰─ enter open · tab expand all · alt-f fix note ────╯╰────────────────────────────────────────╯
```
Sidebar version (route d), org-roam style:
```
 Backlinks (4)
 ▼ cluster-runbook @ 42,7
     - Service CIDR 10.96.0.0/12, see [[Kubernetes networking]] for the CNI comparison table
 ▶ homelab @ 17,12
 ▶ daily/2026-11-21 @ 8,10
```

**How.** The context unit comes from the syntax tree, not from ±N lines. Expanding is state kept in
the panel and re-rendered on a shared event.

**Vault fit.** Backlinks, Auto-link (unlinked mentions), Related notes (why is it related),
Footnotes, Broken links. The vault sidebar already collects backlink lines
(`sidebar_backlinks.lua:17-40`), so the new parts are the semantic unit, the per-row expand state
and the key legend. Routes:
- **(b)** for the picker: a custom fzf-lua previewer that writes a scratch `markdown` buffer with
  the enclosing `list_item` / `paragraph` / `pipe_table` node from the treesitter markdown parser,
  plus an extmark on the link (`obsidian picker/util.lua:72-103` uses the same pattern: scratch
  buffer, `zt`, `Visual` extmark on the range);
- **(d)** for the sidebar.

`picker_rows` would gain a breadcrumb cell (`note › ## heading`).

**Risks.** Parsing every previewed file with treesitter is slow; cache by file mtime.

---

### notes-4: Tasks grouped by status: section rules with counts, a priority stripe, due chips, a progress bar in the title

**Source**
dooing (modern style). The README lists the design ("What changes", `README.md:270-290`). The
screenshot `doc/Modern.png` shows:
- a central float titled `Global to-dos  3/14 ■■□□□□□`;
- sections `IN PROGRESS ──── 2`, `PENDING ──── 5`, `DONE ── 2`;
- a coloured `▎` at the left edge of each row;
- `#tags` inline;
- right-aligned dim `≈2w  in 5d  1w`, due chips `due today` (amber) and `overdue 3d` (red, with an
  icon);
- an italic note line under the task, tree connectors for subtasks;
- footer `[?] for help · 3 overdue` and a key line;
- satellite floats: "Tags" with counts, a month calendar (`hjkl move · <CR> select`), and an input
  `New to-do` (`<CR> confirm · <Esc> cancel · #tag to categorise`).

Code in `lua/dooing/ui/modern.lua`:

| Lines | What it does |
|---|---|
| `:94-116` | due label and highlight: `overdue Nd`, `due today`, `due tomorrow`, `in Nd` |
| `:240-270` | groups rows into sections; subtasks stay with their parent |
| `:414` | priority column |
| `:455-470` | metadata right-aligned, or moved to a dimmed continuation line "when the text would otherwise be squeezed" |
| `:532` | note preview line |
| `:584-600` | section header: title, a rule filling the width, then the count |
| `:775-820` | stats and a progress bar as title chunks |

`lua/dooing/ui/window.lua:410-413,515-530` builds the title and footer, adding `· N overdue`.

**On screen** (vault Tasks picker):
```
╭──────────────── Tasks  12/40 ■■■□□□□□□□ ─────────────────╮╭────────── preview ──────────╮
│ *  filter                                                ││ ## DNS                      │
│ IN PROGRESS ──────────────────────────────────────── 3   ││ - [/] Migrate DNS to        │
│▎/ Migrate DNS to CoreDNS  #homelab     due today    2d   ││   CoreDNS due:2026-11-28    │
│▎/ Draft Q4 review  #review             in 3d        1w   ││   - [x] export zones        │
│ OPEN ─────────────────────────────────────────────── 31  ││   - [ ] cut over resolvers  │
│▎  Renew TLS certs  #ops                overdue 2d   3w   ││                             │
│     cert-manager staging issuer first                    ││                             │
│▎  Read DDIA ch.5  #reading             Dec 12       5d   ││                             │
│ DONE ─────────────────────────────────────────────── 6   ││                             │
╰──────────── ? help · 4 overdue · ctrl-x done ────────────╯╰─────────────────────────────╯
```
The `▎` takes the priority colour, red for overdue.

**How.** dooing renders its own buffer: the lines are made of highlight chunks, the sections are
real lines, and the title and footer are nvim window title/footer chunks.

**Vault fit.** Tasks, Task notifications, the Calendar day picker, Weekly reviews (progress). The
vault's kanban/timeline are separate UIs. Routes:
- **(a)** partly: the `▎` stripe is a coloured glyph, which suits `paint()` (no background needed).
  The due chips map to roles (overdue→`error`, today→`warn`, soon→`info`, far→`muted`). Title and
  footer: fzf-lua `winopts.title` (`fzf_look.titled`) and fzf 0.67 `--footer` / `transform-footer`.
- **(b)/(d)** for real sections: fzf has no non-selectable rows. Section rows that actions ignore
  vanish when filtering [INFERENCE]; `--no-sort` plus `--tiebreak index` keeps grouping order.

`picker_rows` would gain `due_chip(date)` (text plus role), `stripe(priority)`,
`section_rule(title, count, width)` and `bar(done, total, width)`.

**Risks.** Right-aligned columns depend on the list width at build time. dooing's fallback is the
continuation line, which fzf can do with `--read0` multi-line items.

---

### notes-5: Rows for things that do not exist yet, named by relative date

**Source**
- obsidian.nvim, `lua/obsidian/resolvers.lua:100-160`. The Dailies picker lists every offset in a
  range:
  - the label is the formatted date plus ` @today` / ` @yesterday` / ` @tomorrow`;
  - a missing file gets ` ➡️ create`;
  - the preview of a missing entry is a scratch buffer reading "Select to create this daily note.";
  - choosing it creates the note.
- markdown-oxide:
  - `src/completion/link_completer.rs:115-121` adds the daily notes for −7…+7 days to link
    completions *whether or not they exist*;
  - `:903-916` names them `today`, `tomorrow`, `next Monday` (2–7 days ahead), `yesterday`,
    `last Friday`. The match text is `"next Tuesday: 2026-12-01"`, so typing `tue` finds the right
    day.
- org-roam `allow_select_missing` (`lua/org-roam/core/ui/select.lua:105,148-160`) accepts the typed
  text when no item matches.

**On screen** (vault daily-log / frecency picker):
```
╭──────────────────────── Daily notes ─────────────────────────╮
│ *                                                            │
│ ──────────────────────────────────────────────────────────── │
│ *  today          Sat 2026-11-28   1 task · 88 words         │
│ *  yesterday      Fri 2026-11-27   3 tasks · 412 words       │
│ +  tomorrow       Sun 2026-11-29   missing · enter creates   │
│ +  next Monday    Mon 2026-11-30   missing                   │
│ *  last Thursday  Thu 2026-11-26   5 tasks                   │
│                                       15/15 · 9 exist · 2ms  │
╰──────────────────────────────────────────────────────────────╯
```
The preview of a `+` row is the `daily_log` template rendered for that date.

**Vault fit.**
- Daily-log picker (`navigate.lua`), the calendar's fzf day picker (`calendar.lua:631`).
- Weekly reviews (next week's review as a ghost row).
- Broken links and Link repair (the unresolved target shown as a ghost note that can be created).
- The search pickers (a ghost row "create note '<query>'", tied to notes-1).

Route **(a)** for the rows. Previewing a missing note needs **(b)**: a previewer override, as
obsidian does (`picker/fzf.lua:277-293`). `picker_rows` has `ICONS.missing` already; it would gain
a *ghost* variant (muted, with a verb) and a `relative_day(date)` label helper.

**Risks.** Relative names must refresh at midnight. Ghost rows must not count as notes in the
info line.

---

### notes-6: Facet drill-down with counts at each step: property → value → notes; tag → hits and back; AND/OR

**Source**
- obsidian.nvim, `lua/obsidian/actions.lua`:
  - `collect_property_keys` (`:1702-1711`) counts notes per frontmatter key;
  - `search_properties` (`:1740-1760`) opens "Properties" with rows `key (N)` (`format_count`,
    `:1556-1558`);
  - picking a key shows its values `value (N)` (`pick_property_value`, `:1646-1659`), then the notes
    under the title `key: value` (`:1612-1642`);
  - tags: `pick_tags` is multi-select (`:1502-1514`), then hit rows `Title [line] text` titled
    `#a, #b`, matching subtags (`:1450-1489`).
- telescope-orgmode, `DOCS.org:90-127`: `<C-t>` opens the tag list and returns to it from the hits;
  `<C-s>` toggles frequency↔alphabetical; `<C-Space>` switches between headline and file mode;
  `<C-f>` toggles current-file only.
- zk-nvim: `ZkTags` multi-select joins tags with `AND` or `OR` (`multi_select_strategy`,
  `lua/zk/config.lua:16-18`). The result title states the query: "Zk Notes for tag(s) {…} using AND"
  (`lua/zk/commands/builtin.lua:147-172`).

**On screen** (three stages of one picker, breadcrumb in the title):
```
╭─ Properties ─────────╮ ╭─ Properties › status ─╮ ╭─ status: active ─────────────╮
│  212  type           │ │   41  active          │ │ *  Homelab                   │
│  140  status         │ │   19  someday         │ │ *  Q4 OKRs                   │
│   98  due            │ │   12  done            │ │ *  Kubernetes networking     │
│   31  people         │ │    3  blocked         │ │ *  Reading: DDIA             │
╰─ enter values ───────╯ ╰─ ctrl-t back · tab+ ──╯ ╰─ ctrl-t back · AND ──────────╯
```

**Vault fit.**
- Vault tags (already two-step, `tags.lua:183-200`) and Tag tree.
- Graph filter presets.
- A point-and-click builder for the advanced-search query language: each stage appends a filter
  term, and the final title shows the query string it built.

Route **(a)**: chained `fzf_exec` calls with breadcrumb titles. "Back" re-opens the previous stage
with its query and cursor restored (fzf `pos(N)`, `--query`). `picker_rows` would gain a breadcrumb
title helper (`A › B › C`) and a count cell (see notes-8).

**Risks.** Back-navigation state. Multi-select AND/OR must be visible (title or ghost text), or
users misread the results.

---

### notes-7: One list of every link target (note, heading, block), with the current note's targets bare

**Source**
- neorg-telescope, `lua/telescope/_extensions/neorg/insert_link.lua:104-185`:
  - the items are the headings and markers of every file;
  - entries from the current file show only the heading, with its raw `***` level prefix; others
    show a 55-column file field and then the heading;
  - `results_title = "Linkables"`;
  - insert mode resumes after insertion.

  The README screenshot (`README.md:21`) shows other files' names dim on the left and the headings
  as underlined link-coloured text; this file's headings start at column 0.
- markdown-oxide block completions, `Features Index.md:25-29`: typing `[[` then a space fuzzy-matches
  *every block in the vault*; choosing one inserts the link and appends `^id` to that block in its
  file.

**On screen** (vault "Insert link", query `cni`):
```
╭──────────────── Insert link ───────────── note · heading · block ─────────────╮
│ *  cni                                                                        │
│ ───────────────────────────────────────────────────────────────────────────── │
│ ## CNI comparison                                         (this note)         │
│ k8s-networking    › ## CNI comparison › ### Calico                            │
│ cluster-runbook   › ## Networking                                             │
│ cluster-runbook   ¶  "Calico IPAM pool exhausted at 250 pods"   ^a3f9         │
│ homelab           *  note                                                     │
╰── enter [[target]] · alt-enter [[target|label]] · ctrl-y yank ────────────────╯
```

**Vault fit.** Insert-link flows, a vault-wide Outline, Footnotes, Related notes. Route **(a)**:
keyed rows, heading paths from the vault index, block rows from the `^id`s that `blockid.lua`
already manages. `picker_rows` has `HEADING_ICONS`; it would gain the `›` breadcrumb cell and a
quoted, dim block-text cell.

**Risks.** Row count (every heading in the vault): build them lazily or stream them. Unindexed
blocks need the `^id` written on accept, which is a buffer edit made from a picker.

---

### notes-8: Counts as columns: link/backlink counts on note rows, count-first tag rows, a sort toggle

**Source**
- telekasten:
  - `lua/telekasten.lua:1085-1131`: telescope `entry_display` with columns of width 4, 4 and the
    rest; `"L"..nlinks` (hl `tkTag`) and `"B"..nbacks` (hl `DevIconMd`); option `show_link_counts`.
    The screenshot `img/tags-linkcounts.png` shows "Notes referencing `#blog`" with rows
    `L3 B2  blog/P - How a CPU wor…`.
  - Tags: `"%<maxlen>s ... (%3d matches)"`, i.e. a right-aligned tag, a dotted leader and the count
    (`:3319-3324`).
- zk-nvim, `lua/zk/pickers/fzf_lua.lua:96-127`: tag rows are `count \x01 name`, the count bold
  magenta and `%-4d` left-aligned; `--nth 2` keeps the count out of matching; `--exact`.
- telescope-orgmode: tag picker sorted by frequency by default, `<C-s>` for alphabetical
  (`lua/telescope-orgmode/tag_collection.lua:52-55`, `DOCS.org:90-99`).

**On screen**:
```
╭───────────────── Backlinks · Kubernetes networking ─────────────────╮
│  L 4  B 9  *  areas/infra/cluster-runbook:42  …see [[Kubernetes n…  │
│  L12  B 3  *  projects/homelab:17             …migrated to [[Kube…  │
│  L 0  B 0  *  daily/2026-11-21:8              …read about [[Kuber…  │
╰─────────────────────────────────────────────────────────────────────╯
╭──────────── Vault tags ────────────╮
│  128  #project                     │
│   64  #project/homelab             │
│   41  #reading                     │
│    9  #oncall                      │
╰── ctrl-s sort: count ▾ ────────────╯
```
Zero counts are dimmed.

**Vault fit.** Backlinks, Related notes, Broken links (count per source note), frecency, Vault tags,
Rename/Remove tag (usage count before you act). Tag tree already shows `(direct/total)`
(`tags.lua:167`). Route **(a)**: counts from `vault_index` in/out links. Keep the count out of
matching with `--nth`. The sort toggle is an fzf-lua action with `reload = true` (fzf-lua README
shows `{ fn = …, reload = true }`). `picker_rows` would gain a right-aligned `count` cell
(`pad_left` exists) with a zero→`muted` rule.

**Risks.** Noise. Counts help when they tell rows apart; for 3 backlinks they are filler.

---

### notes-9: A dimmed, searchable tail: body excerpt and frontmatter after the title

**Source**
- zk core default line template
  `{{style "title" title-or-path}} {{style "understate" body}} {{style "understate" (json metadata)}}`
  (`internal/adapter/fzf/note_filter.go:171`). `docs/config/tool-fzf.md` ("Line format"): include
  `{{body}}` to fuzzy-search the full content.
- Defaults: `--tiebreak begin`, `--exact`, `--no-hscroll`, and `--color hl:-1,hl+:-1` ("Don't
  highlight search terms") (`note_filter.go:190-199`).
- `zk list` formats such as `oneline` = `title path (created, elapsed)` (`internal/cli/cmd/list.go:86`).

**On screen** (vault "Find note", query `vacuum`):
```
╭──────────────────────────────── Find note ────────────────────────────────╮
│ *  Database maintenance   active  #db/postgres   Autovacuum thresholds ne…│
│ *  Incident 2026-10-03    incident  #oncall      A long VACUUM FULL locke…│
│ *  Reading: DDIA ch.3     book  #reading         B-trees vs LSM trees; com│
╰───────────────────────────────────────────────────────────────────────────╯
```
Everything after the title is in the `muted` role and cut at the edge.

**Vault fit.** Find note, Related notes, frecency, Saved searches (show the query as the tail).
Route **(a)**. fzf 0.67 `change-nth` rotates the matched fields, so one key flips between "title
only" and "title + body". `picker_rows` would gain a tail cell that `columns()` does not pad (last
column, truncated to width).

**Risks.** Building excerpts for thousands of notes; take the first paragraph from the index.
Highlighted matches inside prose are noisy, which is why zk turns highlighting off.

---

### notes-10: A metadata card in the preview, not the raw top of the file

**Source**
papis.nvim, `lua/papis/config.lua:221-240`:
- `search_keys = { "author", "editor", "year", "title", "tags" }` decides what is matched;
- `results_format` starts with *presence slots*: a files icon and a notes icon, both with
  `force_space`, so the slot keeps its width when the item is absent; then `author (year) title`;
- `preview_format` renders a card: author / year / title, a blank line, then `icon key: value` rows
  (journal, related_to, type, ref, tags, abstract), each with a key icon fallback.

The `at-cursor` `popup_format` (`:188-199`) shows the same card on hover.

**On screen** (vault "Find note" preview pane):
```
╭────────────────── Kubernetes networking ──────────────────╮
│ areas/infra/k8s-networking.md                             │
│ aka     k8s net · CNI notes                               │
│ type    project      status  active     due  2026-12-15   │
│ tags    #infra/k8s  #homelab                              │
│ links   12 out · 9 in · 2 broken                          │
│ tasks   3 open of 8 · modified 2d ago                     │
│ ───────────────────────────────────────────────────────── │
│ # Kubernetes networking                                   │
│ Pods get their IPs from the Calico pool …                 │
╰───────────────────────────────────────────────────────────╯
```

**Vault fit.** Every note picker (Find, Related, Backlinks, pins, frecency, Saved-search hits).
Route **(b)**: a previewer that writes the card lines with extmark colours from the same roles,
then the body. Presence slots fit the existing `[badges]` position in `file_row`: a slot keeps its
width when empty, so rows line up.

**Risks.** Building the preview per row; the index holds the data, so the cost is a buffer write.
Frontmatter already shown by md-render in the body would appear twice; strip it.

---

### notes-11: Scope toggles inside the picker (note↔heading, this file↔vault, link depth, links↔mentions)

**Source**
- neorg-telescope "header backlinks": backlinks to the current file *and* the heading above the
  cursor, titled `Header Backlinks (** Heading)`
  (`lua/telescope/_extensions/neorg/backlinks/header_backlinks.lua:11-37`, `README.md:46`).
- telescope-orgmode: `<C-Space>` headline↔file mode, `<C-f>` current-file filter
  (`DOCS.org:120-127`).
- zk filters (`internal/cli/filtering.go:17-37`): `--link-to`, `--linked-by`, `--mention`,
  `--mentioned-by`, `--related`, `--recursive` with `--max-distance`, `--orphan`, `--tagless`,
  `--missing-backlink`, `--broken-links`.

**On screen**:
```
╭─────────────── Backlinks · Kubernetes networking › ## CNI comparison ───────────────╮
│ scope [note] [heading]   depth [1] 2 3   kind [links] [mentions]   alt-s alt-d alt-k│
│ ─────────────────────────────────────────────────────────────────────────────────── │
│ *  areas/infra/cluster-runbook:42   see [[Kubernetes networking#CNI comparison]]    │
│ *  projects/homelab:17              [[Kubernetes networking#CNI comparison|CNI tab… │
╰─────────────────────────────────────────────────────────────────────────────────────╯
```
Active chips use the `accent` role, inactive ones `muted`.

**Vault fit.** Backlinks (heading scope, depth), Related notes (depth via `bfs.lua`), Auto-link
(links vs mentions), Outline (this note vs vault), Tasks (this note vs vault). Route **(a)**:
fzf-lua actions with `reload`. The chips row is the header, rewritten with `change-header` or
`transform-header` (fzf 0.67). `picker_rows` would gain `chip(label, on)`.

**Risks.** Too many toggles turn the header into a control panel. Keep it to 2–3 per picker.

---

### notes-12: A block agenda: typed sections in one view, a time grid with a "now" line, humanized deadlines

**Source** (nvim-orgmode)

| Where | What |
|---|---|
| `docs/configuration.org:664-735` | `org_agenda_custom_commands`: one key opens a view made of several blocks (`tags_todo` "High priority todos", `agenda` day, `tags` "My work todos", `agenda` week), each with `org_agenda_overriding_header`, its own filter preset and sorting |
| `lua/orgmode/agenda/types/agenda.lua:500-548` | line = `category:` padded, label, TODO keyword in its colour, `[#A]`, title, tags as right-aligned virtual text |
| `lua/orgmode/agenda/agenda_item.lua:156-192` | labels `Deadline:`, `Scheduled:`, `In 3 d.:`, `2 d. ago:`, `Sched. 2x:`, `(2/5):` |
| `lua/orgmode/objects/date.lua:963-973` | `humanize` |
| `agenda_item.lua:217-243` | deadline colours: done→ok, within half the warning days→upcoming, else deadline; scheduled in the past and not done→warning |
| `lua/orgmode/config/defaults.lua:37-44`, `agenda.lua:333-360,434-470` | time grid: `08:00 ┄┄┄┄┄` slots and `<- now -----` |
| `agenda.lua:254-268` | day headers coloured for today and weekends |
| `agenda.lua:270-310` | clock report table appended |
| `docs/configuration.org:1591-1607` | `/` filter prompt `todos+mytag/check/` with `<TAB>` completion of categories and tags |

**On screen** (vault Tasks / Weekly review):
```
 Week 48 overview                                       / filter: +homelab-reading
 HIGH PRIORITY ──────────────────────────────────────────────────────────────────
   homelab:   In 2 d.:    [/] [#A] Migrate DNS to CoreDNS              :homelab:infra:
   work:      2 d. ago:   [ ] [#A] Send Q4 numbers to Maria                    :work:
 Saturday 28 November 2026 ──────────────────────────────────────────────────────
   homelab:   10:00 ┄┄┄┄┄ ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
   reading:   Scheduled:  [ ]      Read DDIA ch.5                           :reading:
              12:31 <- now ─────────────────────────────────
   work:      14:00-15:00 [ ]      1:1 with Maria                           :people:
 Sunday 29 November 2026
   ops:       Deadline:   [ ]      Renew TLS certs                              :ops:
```

**Vault fit.** Tasks, Task notifications, Calendar, Weekly reviews. Route **(d)**: an own buffer,
like `task_timeline.lua`. A flatter **(b)** version would be a picker whose sections are the saved
searches or task filters, one after another. `picker_rows` would gain `humanize(date)` and a
category column; `TASK_ROLES` already colours task states.

**Risks.** Overlap with timeline and kanban. Its value is the *combined* view defined in config.

---

### notes-13: In-note viewports: a heading with a query renders its live, editable results

**Source**
- taskwiki, `README.md:114-170`. `## Home tasks | project:Home` generates the matching task list
  under the heading. Tasks written there inherit the filter's defaults. Preset headers
  (`## Home || project:Home`) set filters for a whole section and chain down levels. `<CR>` on a
  viewport inspects it.
- checkmate.nvim: a todo count `[2/3]` or a progress bar after a parent task, `eol` or `inline`
  (`README.md:576-640`; screenshot of `Parent A ■■■□□□□□□`).

The vault's templates write ```` ```dataview ```` blocks for the Obsidian app
(`templates/project_dashboard.lua:124-281`, `fragments.lua:61-78`). No vault module outside the
templates and `fragments.lua` mentions `dataview` (grep), so Neovim shows them as code [INFERENCE].

**On screen** (inside `projects/homelab.md`):
```
## Open tasks | #homelab status:open due<2026-12-31            14 · refreshed 12:31
- [/] Migrate DNS to CoreDNS          homelab.md:12        due 2026-11-30
- [ ] Renew TLS certs                 ops/certs.md:4       overdue 2d
- [ ] Flash OpenWrt 24.10             router.md:9
```
The result lines are virtual lines (or a managed region); the heading line is real text.

**Vault fit.** Saved searches, Tasks, dashboard templates. Route **(d)**: virt_lines from the
search engine, keyed to the heading or the dataview block, so the file stays Obsidian-compatible.

**Risks.** Editing results in place means sync logic; read-only virtual lines are much simpler.
Rendering cost on large vaults.

---

### notes-14: One-key menus: press a letter, no fuzzy matching

**Source**
- nvim-orgmode `lua/orgmode/ui/menu.lua:126-152` prints a title, a rule, `key label` lines and a
  prompt, then reads one `getchar()`. `config.ui.menu.handler` (`:169-185`) lets a UI plugin draw
  it. Options can be grouped (`:103-116`), e.g. one group per TODO sequence
  (`lua/orgmode/objects/todo_state.lua:28-60`). The agenda dispatcher "Press key for an agenda
  command" is at `lua/orgmode/agenda/init.lua:188-230`.
- org-modern.nvim: such a handler. The README screenshot is a full-width bordered float, title on
  the border, rows `a ➜ Agenda for current week or day`.
- neorg `core.ui.selection_popup`: `flag` (key + description, `module.lua:234`), `rflag` (a nested
  page shown as `+description`, `:298-330`), `push_page`/`pop_page` (`:354-371`), `prompt`
  (`:410`).

**On screen** (vault "New note"):
```
╭───────────────────── New note ─────────────────────╮
│  d ➜ Daily log (today)                             │
│  w ➜ Weekly review 2026-W48                        │
│  p ➜ +Project…                                     │
│  m ➜ Meeting with…                                 │
│  t ➜ Task to Inbox                                 │
│  ───────────────────────────────────────────────── │
│  / ➜ fuzzy: all 23 templates                       │
╰──────────────────────── esc cancel ────────────────╯
```

**Vault fit.**
- Templates and capture (`capture.lua`).
- Task state change: one group per checkbox sequence, using `TASK_ICONS` and `TASK_ROLES`.
- Link repair: choose an action per broken link.
- The Command palette's categories, as `+` pages.

Route **(d)**: a float plus `getchar`. `/` falls through to the fzf picker.

**Risks.** It competes with which-key, which already shows keyed menus. Its advantage is that it
needs no mapping: the menu exists only while it is open.

---

### notes-15: Auto-hiding columns sized from the result set

**Source**
telescope-orgmode, `lua/telescope-orgmode/entry_maker/headlines.lua:26-74`:
- the widths of location, tags, todo and priority come from the *current result set*;
- `show_properties = {{ name = …, max_width = … }}` adds property columns, each as wide as its
  widest value, capped at `max_width` (default 15);
- a column with no values gets width 0 and is hidden;
- `location_preference` (category, then filename) picks the location text.

Display order (`make_entry`, `:90-130`): location | properties | tags | todo | priority | title.

**On screen** (vault Tasks filtered to `#homelab`; no row has a due date, so there is no due column):
```
╭──────────────────── Tasks · #homelab ────────────────────╮
│  homelab:12   [/]  A  Migrate DNS to CoreDNS             │
│  homelab:30   [ ]     Renew TLS certs                    │
│  router:4     [ ]  B  Flash OpenWrt 24.10                │
╰──────────────────────────────────────────────────────────╯
```

**Vault fit.** Every column picker: Tasks, Outline, Broken links, Dead URLs, Search history.
`picker_rows.columns()` already aligns by display width. Route **(a)**: it would gain "drop a
column that is empty in every row" and a per-column `max` cap that truncates.

**Risks.** The layout shifts between invocations, which works against muscle memory. The hide rule
could stay opt-in per column.

---

### notes-16: Note statistics in rows and footers: words, backlinks, task progress

**Source**
- obsidian.nvim footer (`lua/obsidian/footer/init.lua:68-110`, `lua/obsidian/config/default.lua:397-408`):
  virtual lines at the end of the buffer, a rule of 80 `-` and
  `{{backlinks}} backlinks  {{properties}} properties  {{words}} words  {{chars}} chars` in
  `Comment`. The same string goes to `b:obsidian_status` for the statusline.
- checkmate.nvim: `[2/3]` counts or a progress bar on parent tasks (`README.md:576-640`).
- zk template variables `word-count` and `format-date created "elapsed"` (`docs/config/tool-fzf.md`,
  `internal/cli/cmd/list.go:86`).

**On screen** (vault "Weekly reviews"):
```
╭────────────────────────── Weekly reviews ──────────────────────────╮
│ *  2026-W48   ■■■■■□□□  5/8 tasks   1.2k words   ← 4   edited 2h   │
│ *  2026-W47   ■■■■■■■■  8/8 tasks     980 words  ← 2   edited 6d   │
│ +  2026-W49   missing · enter creates from weekly_review           │
╰────────────────────────────────────────────────────────────────────╯
```

**Vault fit.** Weekly reviews, All reviews, project and dashboard notes in Find note, Related
notes. Route **(a)**: `picker_rows` would gain `bar(done, total, width)`, reused from notes-4.

**Risks.** Counting words per row at picker open: cache it in the index.

---

### notes-17: A calendar that marks days with notes, previews a day and accepts typed dates

**Source**
- telekasten:
  - calendar-vim marks days that have a daily note (`CalendarSignDay`,
    `lua/telekasten.lua:3124-3134`, `g:calendar_sign` at `:3187`);
  - on a day, it previews the note "in telescope, stay in calendar on cancel, open note in other
    window on accept" (`:3136-3145`);
  - the screenshots show `+8 +9 … *9` day marks and a `KW44…` week-number column.
- neorg `core.ui.calendar` monthly view (`lua/neorg/modules/core/ui/calendar/views/monthly/module.lua`):
  - a strip of as many months as fit the width (`:285-316`, `:521-530`);
  - `? - help    i - custom input` bottom left and `[MONTHLY]` bottom right (`:343-375`);
  - `i` opens a one-line input titled "Date (`?` for help)", parsed by `core.tempus` (`:1019-1145`);
  - the help says "All movements accept counts".
- dooing: a due-date calendar float with the footer `hjkl move · <CR> select` (`doc/Modern.png`).

**On screen**:
```
        October 2026               November 2026               December 2026
  Mo Tu We Th Fr Sa Su       Mo Tu We Th Fr Sa Su        Mo Tu We Th Fr Sa Su   KW
            1+ 2+ 3  4                           1        1  2  3  4  5  6     49
   5+ 6+ 7  8  9 10 11       2+ 3+ 4+ 5  6+ 7  8        7  8  9 10 11 12 13     50
  ...                       23+24+25 26+27+[28] 29      ...
 ? help   i type a date ("next fri", "dec 12")   space preview · enter open   [3 MONTHS]
```

**Vault fit.** The vault calendar already has indicators (`calendar.lua:31-37`) and an fzf day
picker (`calendar.lua:631`). New would be the multi-month strip, the typed natural-language jump,
and "preview without leaving the calendar". Route **(d)**.

**Risks.** It overlaps the existing calendar. The typed-date parser is the reusable piece; Tasks and
frontmatter `due` fields could use it too.

---

### notes-18: A small picker at the cursor, sized to its content, for insert flows

**Source**
- telekasten `show_tags`: theme `get_cursor` (a dropdown at the cursor), `ivy` or dropdown, with
  `height = min(80% of lines, #taglist)` (`lua/telekasten.lua:3287-3305`).
- fzf-lua documents `winopts = { height=0.33, width=0.33, relative="cursor" }`
  (`~/.local/share/nvim/lazy/fzf-lua/doc/fzf-lua.txt:1389-1395`).
- org-roam's selector puts the prompt inline as virtual text, `{sel}/{cnt} node> `
  (`lua/org-roam/ui/select-node.lua:59-64`, `lua/org-roam/core/ui/select.lua:749-775`).

**On screen** (typing in a note, then "insert tag"):
```
Talked to Maria about the cluster #|
                                  ╭──────────────────────╮
                                  │ 3/41 tag> proj       │
                                  │  128  #project       │
                                  │   64  #project/homel…│
                                  │   12  #projects-old  │
                                  ╰──────────────────────╯
```

**Vault fit.** Insert tag, insert link, the Rename/Remove-tag value step, frontmatter value
choices. Route **(a)**: a second fzf-lua window preset next to `fzf_look`, without preview.

**Risks.** It breaks "one global look", but on purpose: it is the insert-mode layout. Completion
(blink) already covers part of this.

---

### notes-19: Choose the target window when opening

**Source**
org-roam.nvim opens backlinks from the node buffer through its built-in window picker:
- `lua/org-roam/core/ui/window-picker.lua`, modelled on nvim-window-picker; letter hints are drawn
  in a large font (`window-picker/font.lua`, `hint.lua`);
- `autoselect = true` skips the prompt when only one window qualifies;
- the call sites are `node-buffer/buffer.lua:243-261,362-384`.

**On screen**:
```
┌──────────── A ────────────┐┌──────────── B ────────────┐
│   ███                     ││  ████                     │
│  █   █   homelab.md       ││  █   █  cluster-runbook   │
│  █████                    ││  ████                     │
└───────────────────────────┘└───────────────────────────┘
 open "Kubernetes networking" in which window? (esc cancels)
```

**Vault fit.** Every file picker (an `alt-w` "open in…" action), the sidebar, the graph's open
action. Route **(b)**: the action runs after fzf closes; the hints are floats per window.

**Risks.** It is only useful with 3+ windows, so `autoselect` matters.

---

### Cross-cutting observations (`notes`)

**What the peers share and the vault lacks**
1. **The typed query is input, not only a filter.** obsidian keeps `query_mappings` apart from
   `selection_mappings`. zk, wiki.vim and org-roam (`allow_select_missing`) turn a query with no
   match into a new note. In vault pickers the query only filters.
2. **The keys are on screen.** obsidian prints them in the prompt, zk in the fzf header, org-roam in
   "Press <Enter> to …" lines, dooing in its footer (`[?] for help · …`), neorg as `? - help` in its
   corner. In the vault only a few pickers carry a header, and none lists actions per key.
3. **Titles and aliases come before paths.** zk, org-roam and neorg show titles; obsidian and
   telekasten show paths. The vault is path-first because `file_row` stays compatible with
   fzf-lua's file actions and previewer. The peers that show titles put the path in a hidden field
   and override the previewer's `parse_entry` (zk-nvim `fzf_lua.lua:19-23`).
4. **Missing things are rows.** obsidian (dailies with "create"), markdown-oxide (−7…+7 daily
   notes; completion, references and code actions for unresolved targets, `Features Index.md:49-55`)
   and org-roam (`allow_select_missing`) all list things that do not exist yet.
5. **Context is a syntax unit, not a line.** org-roam expands a backlink into its paragraph, list,
   table or drawer. markdown-oxide's hover combines the note's text with its backlinks.
6. **Time is relative.** orgmode `In 3 d.` / `2 d. ago`, dooing `overdue 3d` / `due today`,
   markdown-oxide `next Monday`, zk `elapsed`. Vault rows show ISO dates or nothing.
7. **Counts are part of the row.** zk shows the tag count first, telekasten `L`/`B` columns,
   obsidian `name (N)` at each drill-down stage, dooing a count on each section rule plus a
   progress bar in the title.
8. **Drill-down with a way back.** telescope-orgmode's `<C-t>` returns to the tag list; obsidian
   goes property → value → notes; the zk title states the AND/OR it applied.

**What the vault has and the peers lack**
- **Colour from highlight groups, read live.** zk-nvim hard-codes ANSI magenta and blue
  (`fzf_lua.lua:43,122`). telekasten and neorg-telescope use their own static groups. org-roam
  comes closest: it derives `RoamCoreUiMatched` from `WarningMsg`/`PmenuSel` and redefines it on
  `ColorScheme` (`core/ui/select.lua:46-80`).
- **Alignment by display width across glyphs.** telescope-orgmode is the only peer that measures
  widths from the result set (`strdisplaywidth`), and it uses telescope's displayer to do so.
- **Timing and match summary in the info line.** No peer reports how long a picker took to build or
  "N matches in M files".
- **One look across every picker.** obsidian, zk and telescope-orgmode abstract over 3–4 backends,
  so they use only the lowest common features (the prompt string carries their help). The vault
  has a single backend and can use what fzf 0.67 offers: `--ghost`, `--footer`/`transform-footer`,
  `change-header`, `change-nth`, the `zero` event, `pos()`, `--read0` multi-line, `--gap`.

**A deliberate choice worth copying.** For prose, zk's native fzf defaults are `--exact`,
`--tiebreak begin` and no match highlighting (`--color hl:-1,hl+:-1`). Fuzzy matching and match
colour help on paths and code, and get in the way in sentences. Pickers whose rows carry body text
(notes-9, live search) could use a different matching profile from file pickers.

## 10. Outside Neovim (Emacs, Obsidian, editors, launchers, TUIs)

Scope: selection UIs outside Neovim (Emacs completion stack, Obsidian and its plugins, IDEs, launchers,
TUIs), turned into ideas for the vault's fzf-lua pickers. Every mockup uses vault data. Nerd Font
glyphs are written as names (`nf-md-note`) or as ASCII stand-ins (`*`, `#`, `[ ]`).

Sources were read under `/tmp/picker-ui-research/beyond/` (shallow clones of vertico, marginalia,
embark, consult, orderless, transient, helix, television, atuin, lazygit, k9s, obsidian-switcher-plus,
obsidian-another-quick-switcher (AQS), cmdk, raycast/extensions docs, obsidian-help, the VS Code
`vscode.d.ts`) and the installed fzf 0.67 man page (saved as `/tmp/picker-ui-research/beyond/fzf.man`).
Paths below are relative to that directory unless they are URLs.

What the vault does NOT use yet (checked with `rg` over `lua/andrew/vault` and `fzf_look.lua`): fzf's
`--footer`, `transform-footer`, the `zero` event, `--raw`, `change-nth`, `--gap`/`--gap-line`, `--read0`
multi-line rows, `jump`, `--freeze-right`. The command palette uses only a static `--header`
(`command_palette.lua:334`). Send-to-quickfix exists only through fzf-lua's stock `alt-q`
(`~/.local/share/nvim/lazy/fzf-lua/lua/fzf-lua/defaults.lua:275`).

Route letters: (a) fzf-lua + fzf 0.67 options as the vault uses them now; (b) fzf-lua plus extra work
(custom previewer, extra windows, chained `fzf_exec` calls); (c) another backend (snacks.picker, ...);
(d) a UI of its own (floats, nui).

---

### beyond-1: Action panel for the focused row, chosen by row type

**Source**
- Emacs embark: `embark-act` (`embark/embark.el:2353`) prompts for an action on the target; the keymap
  comes from the target's TYPE through `embark-keymap-alist` (`embark.el:130-160`: `file`, `buffer`,
  `heading`, `url`, `bookmark`, ... with `t` as the fallback). `embark-mixed-indicator`
  (`embark.el:1840`) shows the key menu only if no key is pressed within `embark-mixed-indicator-delay`
  (0.5 s, `embark.el:1829`), so experts never see it. `embark-act-all` (`embark.el:2483`) runs one
  action on every candidate. `embark-dwim` (`embark.el:2606`) runs the default action.
- Raycast `ActionPanel` (`extensions/docs/api-reference/user-interface/action-panel.md:3-16`): the first
  two actions are primary (Enter) and secondary (Cmd+Enter) and get those keys automatically;
  `ActionPanel.Section` (`:48`) groups actions under titles ("Copy", "Danger zone" in the example, `:68-78`);
  `ActionPanel.Submenu` (`:91`) nests. Screenshot (`.gitbook/assets/action-panel.webp`): a small
  floating card titled with the item ID ("RAY-4389"), rows "Show Details [Enter]", "Open Issue in
  Linear [Cmd][Enter]", a rule, "Set Status...", "Set Priority...", and a "Search for actions..."
  input at the BOTTOM of the card.
- AQS documents every dialog command with a column "MC" saying whether it applies to all checked items
  or only the current one (`obsidian-another-quick-switcher/README.md:433-470`).

**On screen** (Backlinks picker, `<C-k>` on a row; a small card floats over the right half of the list)
```
╭──────────────────────── Backlinks ─────────────────────────╮
│ *  projects/ kanban-retro.md:14  "see [[Weekly review]]"   │
│ *  daily/ 2026-11-24.md:3        "moved to [[Weekly rev... │
│ *  areas/ reading-list.md:41  ╭─ kanban-retro.md (note) ───────────╮
│ *  daily/ 2026-11-21.md:8     │ Open                        <CR>   │
│                               │ Open in split               <C-s>  │
│                               │ ── Link ───────────────────────────│
│                               │ Insert [[link]] here        <M-CR> │
│                               │ Show its backlinks          b      │
│                               │ Show its outgoing links     o      │
│                               │ ── Note ───────────────────────────│
│                               │ Add tag...                  t      │
│                               │ Rename...                   r      │
│                               │ Pin / unpin                 p      │
│                               │ Move to folder...           m      │
│                               │ > search actions_                  │
│                               ╰────────────────────────────────────╯
```
A task row gets a different card: Toggle done, Set due..., Set priority..., Reschedule to tomorrow,
Open note at line. A tag row: Rename tag, Remove from notes, Show notes, Show tag tree.

**How the source does it.** Embark asks a list of "target finders" for the thing at point (in a
minibuffer: the current candidate plus its completion category) and looks the type up in
`embark-keymap-alist`. The menu is the keymap rendered as a table; pressing a key runs that command
with the target injected. Raycast declares actions per item; the panel is a mini-picker over them.

**Vault fit.** Every picker whose rows have a type: Backlinks, Related notes, Outline, Tasks, Vault
tags, Tag tree, Broken links, Search results, Pins, Recent. Route (b): bind one key in `fzf_look`
that reads the focused row's hidden key, resolves its type and opens a second, small `fzf_exec` (or a
nui menu, route (d)) with that type's actions; the action list doubles as documentation. Row grammar
needs a TYPE in the hidden key: `keyed()` today hides an opaque key; it would become
`type:id` (`note:path`, `task:path:line`, `tag:name`, `heading:path:line`), and FILE rows (which
have no hidden key) need their type inferred from the picker. A per-type action registry
(`actions.note`, `actions.task`, ...) shared by all pickers replaces per-picker `actions = {}` tables.
The embark trick of showing the menu only after a delay maps to: bind direct keys (`<C-k>t` tag) and
pop the card only when the user hesitates.

**Risks.** Nested fzf processes: the second picker must return to the first with its query and
cursor (fzf-lua `resume` exists, but restoring across a nested call is [INFERENCE] unverified).
Multi-select semantics (AQS "MC" column) must be decided per action.

---

### beyond-2: Footer key-hint bar that changes with the focused row and the mode

**Source**
- lazygit `renderContextOptionsMap` (`lazygit/pkg/gui/options_map.go:37-110`): the bottom bar lists
  the bindings of the CURRENT context with `DisplayOnScreen` set, drops disabled ones
  (`!binding.IsDisabled()`, `:56`), then PREPENDS mode-specific entries in their own colour
  (cherry-picking cyan, bisect green, rebase/patch-building yellow, `:73-109`).
  `formatBindingInfos` (`:112-141`) packs "description: key" items separated by ` | ` and cuts with
  `…` when the width runs out. Option `gui.showBottomLine` (`docs/Config.md:291`).
- Raycast list footer (screenshots `list-item-accessories.webp`, `list-detail-metadata-split.webp`):
  left side shows the command name with its icon ("Typeahead Search"), right side shows the PRIMARY
  action and its key ("Open in Browser [Enter]").
- zellij status bar shows the keys of the current input mode
  (https://zellij.dev/documentation/status-bar-alias.html; plugins get `ModeUpdate` events,
  https://zellij.dev/documentation/plugin-api-events.html).
- fzf 0.67 has what is needed: `--footer=STR` (`fzf.man:972`, ANSI processed even without `--ansi`),
  `--footer-border`, the `focus` event (`fzf.man:1505`) and `transform-footer` (example at
  `fzf.man:1928`), plus `multi` and `zero` events.

**On screen** (Tasks picker; the footer follows the focused row and the selection state)
```
╭──────────────────────────────── Tasks ─────────────────────────────────╮
│ [ ] Draft Q4 review outline              due tomorrow   projects/q4.md │
│ [!] Renew passport                       overdue 3d     areas/admin.md │
│ [/] Port kanban to new board             started        projects/kb.md │
├────────────────────────────────────────────────────────────────────────┤
│ toggle: <C-x> | due: <C-d> | prio: <C-p> | open: <CR> | more: <C-k>  …  │
╰────────────────────────────────────────────────────────────────────────╯
 after <Tab> marks 3 rows, a coloured entry is prepended:
│ 3 marked: <C-x> done all | <C-d> due all | <C-t> tag all | <CR> open  … │
 on a recurring task the row-specific key appears:
│ toggle: <C-x> | skip: <C-r> recurrence | due: <C-d> | open: <CR>     …  │
```

**How the source does it.** Bindings are data (key, short description, enabled predicate, display
flag, style); the bar is recomputed on every context or mode change and truncated to the width.

**Vault fit.** All pickers; it replaces the static `--header` of the command palette and the
calendar's hand-written footer line (`calendar.lua:438`). Route (a): `--footer` with the base hints,
`focus:transform-footer(...)` calling a Lua-side formatter (fzf-lua can expose a Lua callback as a
shell command; the vault already computes `--info-command` text in Lua) that reads the row type from
the hidden key, and `multi:transform-footer(...)` for the marked-rows variant. Row grammar: the same
TYPE-in-key as beyond-1; a binding table per picker with `{ key, desc, when = fn(row) }` replaces the
bare `actions` maps, so the footer, the action panel (beyond-1) and which-key style help come from
one table. `paint()` roles `keymap` and `muted` already exist for the colours.

**Risks.** A Lua round-trip per focus change; must stay under a frame (cache by row type). Footer
height steals one list row on short floats; hide it under N rows (atuin does exactly this with
`auto_hide_height`, `atuin/docs/docs/configuration/config.md`, "auto_hide_height", default 8).

---

### beyond-3: Export the result list to a persistent, editable, type-aware buffer

**Source**
- embark: `embark-export` (`embark/embark.el:3363`) builds a buffer of the RIGHT MODE for the candidate
  type through `embark-exporters-alist` (`embark.el:2732-2750`: files to Dired, buffers to Ibuffer,
  packages to the package list, anything else to `embark-collect`). Reverting the exported buffer
  re-runs the original command with the original input (docstring, `embark.el:3366-3377`).
  `embark-collect` (`embark.el:3273`) is a frozen list; `embark-live` (`embark.el:3295`) keeps it
  updating while you type. Grep and line results export to a grep/occur buffer that `wgrep` makes
  editable (`embark/embark-consult.el:86-177`, `wgrep-setup` at `:238`).
- Zed: project search opens a MULTIBUFFER, "one excerpt for each matching line across the whole
  project", editable like a normal file, saved with `workspace: save` into every source file
  (https://zed.dev/docs/multibuffers, sections "Editing in a multibuffer" and "Project search").
- JetBrains Search Everywhere: "Open in Find Tool Window" button turns the popup results into a
  persistent panel (https://www.jetbrains.com/help/idea/searching-everywhere.html).

**On screen** (live search for `kanban` exported with `<C-e>`; a normal buffer, editable)
```
 vault://search kanban   23 matches in 9 files            [g] rerun  [w] write back  [q] close
 ── projects/kanban-retro.md ───────────────────────────────────────────── 4 matches ──
  12 │ ## What the kanban taught us
  13 │ The kanban board made WIP limits visible; we kept 3 columns.
  31 │ - [ ] Port kanban to new board due:2026-12-02
 ── daily/2026-11-24.md ────────────────────────────────────────────────── 1 match ───
   3 │ Talked about [[kanban-retro]] with Sam; moved the board.
 ── areas/process.md ───────────────────────────────────────────────────── 2 matches ──
   7 │ Kanban vs scrum: see [[kanban-retro#What the kanban taught us]]
```
Exporting the Tasks picker opens the existing task kanban filtered to the same rows; exporting Vault
tags opens the Tag tree; exporting notes opens a list buffer with the annotation columns of beyond-7.

**How the source does it.** Candidates carry their category; the exporter for that category builds a
real buffer in a mode that already knows how to act on those objects. The buffer remembers the
command and input so refreshing re-runs the search.

**Vault fit.** Live search, Advanced search, Backlinks, Unlinked mentions (Auto-link buffer), Broken
links, Link repair, Tasks, Saved searches. Route (d) for the excerpt buffer (scratch buffer with
extmark headers per file, write-back on `:w` by applying per-line edits; `grug-far.nvim` is installed
and already does editable search results, so one variant is to hand the query to grug-far). Route (b)
for routing per type to vault UIs that exist (kanban, tag tree, sidebar). Row grammar: rows must be
re-buildable from the hidden key alone (path, line, type) so an exporter can map rows to objects.

**Risks.** Write-back conflicts if the file changed after export (Zed handles it because the excerpt is
a live view of the open buffer; a vault scratch buffer would need a staleness check). Quickfix already
covers the plain "list of locations" case; the gain is the type-aware destinations and the editable
excerpts.

---

### beyond-4: Drill into the HIGHLIGHTED row with a chained query stage

**Source**
- Quick Switcher++ "Embedded Symbol mode": typing `@` lists the symbols (headings, tags, links,
  embeds) of the file that is HIGHLIGHTED in the switcher, not the active file
  (`obsidian-switcher-plus/README.md:75-81`); `~` does the same for "Related items" (backlinks,
  outgoing links, same folder) of the highlighted file (`README.md:162-189`); `#` searches headings
  across the vault (`README.md:45-56`). Screenshot `demo/symbol-outline.png`: input `@`, the list is
  an indented outline with H1/H3 badges, link and tag rows nested under their heading.
- Sublime Goto Anything: `models:100` "first search for a file whose path matches models, and then go
  to line 100", `@symbol`, `#term`, all usable after the file term, with a TRANSIENT preview of the best
  match (https://docs.sublimetext.io/guide/usage/file-management/navigation.html, "Goto Anything
  Operators").
- consult-ripgrep's two-stage input `#regexps#filter-string`: the first part goes to the search
  program, the part after the second `#` filters the returned lines in-process
  (`consult/README.org:255-262`; split styles in `consult/consult.el:128-141`).

**On screen** (note switcher: arrow to `kanban-retro`, type `@`; the prompt shows the stage)
```
╭─────────────────────────────── Notes ────────────────────────────────╮
│ kanban-retro @ wip_                                         4/19     │
├──────────────────────────────────────────────────────────────────────┤
│ H2  What the kanban taught us                                  :12   │
│       ^ WIP limits                                    (block)  :13   │
│ H3    WIP limit per column                                     :18   │
│ #     #process/wip                                     (tag)   :20   │
╰──────────────────────────────────────────────────────────────────────╯
 other stages: `kanban-retro ~` related notes, `kanban-retro :31` line 31,
               `kanban-retro ^` blocks,  live search: `#kanban#retro` (rg, then fzf filter)
```

**How the source does it.** The input is parsed into stages; the first stage selects a source item, a
trigger character switches the candidate list to items derived from it, and the stage text stays in
the input so Backspace goes back.

**Vault fit.** Notes/frecency switcher, Pins, Related notes, Backlinks, Outline (cross-note), live
search (`#rg-pattern#fzf-filter`, which maps exactly onto `fzf_live`: the first part reloads rg, the
second is fzf's own filter). Route (a) for the `#a#b` split (fzf-lua live pickers support a query
split, [INFERENCE] check `fzf_live` options) and (b) for `@`/`~`/`^`/`:` drill: a `change` event
(`fzf.man:1498`) runs a transform that, when the query ends in a trigger, `reload`s with the focused
key's derived list and rewrites the prompt; fzf's `{}` gives the focused row at that moment. Row
grammar: needs heading rows (`HEADING_ICONS` exist), block rows (`^id`) and a "parent" field in the
key so the stage can be undone.

**Risks.** Ambiguity: `#` already means tag in note text; pick triggers that cannot start a note title
or require a leading space as QS++ does for `edt ` and `$ ` (`README.md:88,112`).

---

### beyond-5: Navigation stack with breadcrumb chips (and breadcrumb pickers)

**Source**
- cmdk "pages": selecting an item pushes a page, Backspace on empty input pops
  (`cmdk/README.md:291-316`).
- k9s `Crumbs.refresh` (`k9s/internal/ui/crumbs.go:62-73`): each stack entry is drawn as a chip
  `<name>` with a background colour, the last one in `ActiveColor`.
- AQS link navigation without leaving the dialog: "show links", "show backlinks", "navigate forward",
  "navigate back" (`obsidian-another-quick-switcher/README.md:320-324`); the header above the input is
  `N < CurrentFile > M` (back and forward counts) (`src/ui/AnotherQuickSwitcherModal.ts:694-708`;
  history push at `:287`, back/forward at `:1430-1463`).
- Raycast: a back arrow left of the search field in every pushed view (screenshots).
- VS Code breadcrumbs: each crumb opens a dropdown picker of that level's SIBLINGS (folders, files,
  symbols), screenshot `breadcrumb-symbol-dropdown.png` shows a tree of sibling symbols under the
  crumb (https://code.visualstudio.com/docs/editing/editingevolved, "Breadcrumbs").

**On screen** (Backlinks -> pick a note with `b` -> its backlinks -> its outgoing links)
```
╭─ 2 < [Weekly review] > [kanban-retro] > [Outgoing] ──────────────────╮
│ >  _                                                       6/6       │
├──────────────────────────────────────────────────────────────────────┤
│ *  areas/ process.md              "Kanban vs scrum"                  │
│ *  projects/ q4.md                "Q4 board"                         │
│ !  missing-note                   (broken link)                      │
╰──────────────────────────────────────────────────────────────────────╯
 <BS> on empty input pops one level; <C-o>/<C-i> walk the stack like the jumplist
```
Breadcrumb-picker variant: the vault's winbar breadcrumbs (`breadcrumbs.lua`) open a picker of the
sibling headings of the clicked crumb, as VS Code's dropdown does.

**How the source does it.** A stack of (source, query, cursor) frames; the title shows the stack;
each push records the frame to restore on pop.

**Vault fit.** Backlinks, Related notes, Outgoing, Tag tree (tag -> notes -> note's tags), graph
filter presets, Saved searches. Route (a)/(b): the crumbs go in the box title
(`change-list-label`/`change-input-label`, `fzf.man:1630-1632`); push/pop are actions that reopen
`fzf_exec` with a new source and the saved query (route (b): one stack table in Lua). Row grammar:
the key must say which "neighbourhood" verbs a row supports (note rows: b/o/~; tag rows: notes).

**Risks.** Title width: crumbs must collapse (`2 < ... >` as AQS does) rather than truncate the picker
name. The picker NAME in the title (current design rule) becomes the LAST crumb.

---

### beyond-6: One omnipicker: sources as sections, narrowed by a prefix key

**Source**
- consult `consult--multi` (`consult/consult.el:3222-3275`): each source has `:name` (group title),
  `:narrow` (a char), `:hidden` (shown only when narrowed), `:category`, `:annotate`, `:action`,
  `:new` (create when nothing matches), `:state` (preview). `consult-buffer` combines buffers, recent
  files, bookmarks, project sources (`consult.el:239-252`); the project ones are `:hidden t`
  (`consult.el:4975-4985`). Typing `f SPC` narrows to recent files (`consult/README.org:92`);
  `consult-narrow-help` lists the keys (`consult.el:1981`).
- VS Code Quick Open prefixes `>` commands, `@` symbols (`@:` grouped by kind), `#` workspace symbols,
  `:` line (https://code.visualstudio.com/docs/editing/editingevolved, "Go to Symbol"); items of kind
  `QuickPickItemKind.Separator` draw labelled separators (`vscode/vscode.d.ts:1877-1890`).
- Quick Switcher++ mode triggers: `>` commands, `#` headings, `@` symbols, `'` bookmarks, `+`
  workspaces, `edt ` editors (`obsidian-switcher-plus/README.md:56,87,112,126,138,150`); Obsidian's
  heading search result rows show an H-level badge, the heading, and the note path on a second line
  (screenshot `demo/headings-command.png`).
- JetBrains Search Everywhere puts text-search results at the bottom of "All" "when there are few or
  no other search results" (https://www.jetbrains.com/help/idea/searching-everywhere.html).

**On screen** (empty prefix = all sources; `t SPC` would narrow to tags)
```
╭──────────────────────────── Vault ─────────────────────────────╮
│ * kanban_                         n notes  h headings  t tags  │
├────────────────────────────────────────────────────────────────┤
│ ── Notes ─────────────────────────────────────────────── 3 ──  │
│ *  projects/ kanban-retro.md                     edited 2h ago │
│ *  areas/ kanban-method.md                      edited 14d ago │
│ ── Headings ──────────────────────────────────────────── 2 ──  │
│ H2 What the kanban taught us             kanban-retro.md:12    │
│ ── Tags ──────────────────────────────────────────────── 1 ──  │
│ #  #method/kanban                                     7 notes  │
│ ── Commands ──────────────────────────────────────────── 1 ──  │
│ >  Open task kanban                                   <ldr>vk  │
│ ── Text (rg) ──────────────────────────────── shown last ──    │
│ ... 23 matches in 9 files                                      │
╰────────────────────────────────────────────────────────────────╯
```

**How the source does it.** Sources are concatenated; each candidate carries its source index; the
group function renders a title when the source changes; a narrow key filters to one source and
unhides hidden ones.

**Vault fit.** A new "Vault anything" entry that subsumes Notes/frecency, Outline-across-vault, Vault
tags, Command palette, Saved searches, Pins. Route (b) with fzf: separators are rows with a `sep:`
key; fzf cannot make a row unselectable, so a `focus` transform that skips `sep:` rows is needed
([INFERENCE]: workable with `transform` printing `down`/`up`, not tried). Narrowing by prefix is a
`change` transform that `reload`s one source. Route (c) is cleaner: snacks.picker has multi-source
and grouped lists ([INFERENCE] here; covered by the snacks slice). Row grammar: a `source` field and a
separator row builder (`picker_rows.separator(title, count)` drawn to the window width).

**Risks.** fzf ranks across all sources, so a group's rows can interleave with another group when
sorting is on; consult keeps groups contiguous by grouping after sorting. In fzf that needs
`--no-sort` with pre-ranked input, or per-group tiebreak via `--tiebreak=index` plus a group field
([INFERENCE]).

---

### beyond-7: Annotation columns per row type, right-aligned, with cycling detail levels

**Source**
- marginalia: annotators registered per completion CATEGORY (`marginalia/marginalia.el:91`
  `marginalia-annotators`); `marginalia--fields` (`:429-441`) joins fields with a separator, each with
  its face, truncation and format; `marginalia-align` left/center/right (`:65-69`); relative ages up to
  `marginalia-max-relative-age` (two weeks), absolute dates beyond (`:75-80`, `:1053-1075`);
  `marginalia-cycle` (`:1402`) rotates through the annotators registered for the category (e.g.
  none, light, heavy) live. Screenshot in `marginalia/README.org:30`.
- Raycast `List.Item.Accessory` (`extensions/docs/api-reference/user-interface/list.md:976-1005`): text,
  coloured text, icon, `date` (rendered relative), `tag` (a pill with colour). Screenshot
  `list-item-accessories.webp`: title, dimmed subtitle, and a right-aligned "person icon + author".
- JetBrains Search Everywhere screenshot (`search_all_window.png`): the module name and a folder icon
  right-aligned on every row.
- AQS: per search command, "Relative updated period display" from mtime, ctime or a front-matter key,
  and a choice of front-matter keys to show (`obsidian-another-quick-switcher/README.md:106-126`).

**On screen** (Related notes, level 2 of 3; `<M-a>` cycles 0 none / 1 date / 2 full)
```
╭──────────────────────────────── Related notes ─────────────────────────────────╮
│ *  projects/ kanban-retro.md        draft   #process #kanban   12<-  3d ago    │
│ *  areas/ kanban-method.md          evergr  #method/kanban      4<-  Nov 02    │
│ *  daily/ 2026-11-24.md                     #daily              1<-  4d ago    │
│ *  refs/ anderson-2010.md           source  #book               9<-  2025 Mar  │
╰────────────────────────────────────────────────────────────────────────────────╯
  columns: status (frontmatter)  tags (first two, tag colour)  backlinks  modified
```
Per type: tasks -> due (red when overdue), priority, recurrence; tags -> note count, last used;
commands -> keymap; headings -> level, word count of the section.

**How the source does it.** The completion category picks an annotator; the annotator returns a
string of fields; the UI aligns it to the right edge; cycling re-annotates without re-filtering.

**Vault fit.** All note pickers. Route (a): rows are already built in Lua, so annotations are more
fields; `--freeze-right=1` (`fzf.man:559`) keeps the last field visible when the title is long, and
the hidden key stays first. A cycle key reloads rows at another level. Route (b) for true right
alignment: fzf has no right-align, so `columns()`/`pad()` must pad to the list width, which the vault
knows from the float size (80% of `vim.o.columns`, minus borders and the split). Row grammar gains:
`annotate(type, level)` registry, a relative-time formatter with the two-week cutoff, a `pill` role
(foreground-only today, so pills would be `[tag]` or coloured text, not filled), and a width budget so
the title truncates before the annotations.

**Risks.** Right alignment breaks when the window is resized mid-session (fzf `resize` event can
reload, `fzf.man` "resize"); searching matches annotation text unless `--nth` excludes those fields
(which is also what orderless `&` makes explicit, beyond-12).

---

### beyond-8: Detail pane as a metadata sheet (and an inspector with stats)

**Source**
- Raycast `List.Item.Detail` and `List.Item.Detail.Metadata` (`list.md:653-700`): a side pane with
  optional markdown on top and a key-value list at the bottom (`Metadata.Label` title+text+icon,
  `Metadata.TagList`, `Metadata.Link`, `Metadata.Separator`); when the detail is shown, "it is
  recommended not to show any accessories on the List.Item" (`list.md:657`). Screenshot
  `list-detail-metadata-split.webp`: list on the left with name and dimmed number, right pane with an
  image above and rows "Types / Grass (icon) / Poison (icon) / Characteristics / Height 70 cm" with
  labels left and values right-aligned, separators between.
- atuin inspector (`atuin/docs/docs/configuration/key-binding.md:300,355-372`, `Ctrl+o`): tabs Runs,
  Session, Stats; Stats draws key-value metrics and bar charts (exit codes, weekday, monthly duration)
  with ratatui `BarChart` (`atuin/crates/atuin/src/command/client/search/inspector.rs:15,70-79,149-240`).
- television preview header/footer templates (`television/docs/reference/03-channel-spec.md:190-199`)
  and cycling preview commands with `Ctrl+F` (`:165-170`).

**On screen** (Vault tags or Related notes; preview cycles `<C-f>`: sheet / file / stats)
```
╭──────────── Related notes ────────────╮╭──────── kanban-retro ── sheet 1/3 ────────╮
│ *  projects/ kanban-retro.md          ││ type          retro                       │
│ *  areas/ kanban-method.md            ││ status        draft                       │
│ *  daily/ 2026-11-24.md               ││ tags          #process  #kanban           │
│ *  refs/ anderson-2010.md             ││ created       2026-10-30                  │
│                                       ││ modified      3 days ago                  │
│                                       ││ ───────────────────────────────────────── │
│                                       ││ backlinks     12   outgoing 7   broken 1  │
│                                       ││ tasks         2 open  5 done  1 overdue   │
│                                       ││ words         1 840                       │
│                                       ││ ───────────────────────────────────────── │
│                                       ││ edits/month   ▁▂▅█▃▁  (Jun-Nov)           │
│                                       ││ "The kanban board made WIP limits..."     │
╰───────────────────────────────────────╯╰───────────────────────────────────────────╯
```

**How the source does it.** The detail is a separate component fed by the item, not a file view; the
layout is label/value pairs, tag lists and separators; images and charts are just more blocks.

**Vault fit.** Related notes, Backlinks, Pins, Recent, Weekly reviews, Vault tags (sheet: note count,
children, notes per month), Tasks (sheet: due, scheduled, recurrence, note, heading path), Saved
searches (sheet: the query explained, beyond-12). Route (b): a custom fzf-lua previewer (Lua-side
builtin previewer subclass writing to a scratch buffer, so it can use real highlights and extmarks,
unlike row strings) or a shell preview printing ANSI; Kitty images (a cover image or the first embed)
via the vault's existing image path (`images.lua`, `embed_images.lua`) in the preview buffer; fzf
itself has Kitty/Sixel support in previews (`fzf.man:790`). Row grammar unaffected; a
`picker_sheet.lua` (label/value/tags/sparkline builders) would be the sheet counterpart of
`picker_rows`.

**Risks.** Kitty graphics inside tmux need passthrough; image placement in a float that moves
(resize, stacked layout) is fragile. Preview cost: compute the sheet from the vault index, not by
reading the file.

---

### beyond-9: Search without filtering: keep the structure, dim the misses

**Source**
- lazygit distinguishes FILTER (lines that do not match disappear) and SEARCH (nothing disappears,
  matches are highlighted, `n`/`N` iterate); the commits view deliberately searches "because you
  typically care about the commits that come before/after a matching commit"
  (`lazygit/docs/Searching.md:5-9`).
- fzf 0.67 `--raw`: "non-matching items are also displayed in a dimmed color" (`fzf.man:530`), and
  `toggle-raw` (`fzf.man:1744`). Obsidian Tags view toggles nested vs flat (`obsidian-help/en/Plugins/
  Tags view.md:15-18`).

**On screen** (Outline picker, query `wip`, raw mode: hierarchy stays, misses are dimmed `.`)
```
╭──────────────────────────── Outline ─────────────────────────────╮
│ > wip                                          2/14  raw         │
├──────────────────────────────────────────────────────────────────┤
│ . H1 Kanban retro                                                │
│ .   H2 Context                                                   │
│ .   H2 What the kanban taught us                                 │
│       H3 WIP limit per column                         <- match   │
│ .     H3 Swimlanes                                               │
│ .   H2 Actions                                                   │
│       - [ ] Lower WIP to 2 in review                  <- match   │
│ .   H2 Links                                                     │
╰──────────────────────────────────────────────────────────────────╯
 <C-r> toggles raw (filter <-> search); <C-n>/<C-p> jump between matches
```

**How the source does it.** The list is not re-filtered; match state becomes styling and navigation.

**Vault fit.** Outline, Tag tree, Footnotes, Weekly reviews / All reviews (chronological), Calendar
lists, Task timeline. Route (a): `--raw` plus a `toggle-raw` key in `fzf_look`, with `--no-sort` so
order is the document's. Row grammar: nothing new; the tree indentation that Outline/Tag tree already
draw is what makes this worth it.

**Risks.** Raw mode with sorting on makes no sense; pickers must opt in. Whether fzf-lua's previewer
and `--info-command` behave the same in raw mode is untested.

---

### beyond-10: Scope tabs shown in the frame, cycled with one key

**Source**
- JetBrains Search Everywhere: tabs "All | Classes | Files | Symbols | Actions | Text", `Tab` switches
  the scope, plus a filter funnel and "Include non-project items" toggle in the same bar
  (screenshot `search_all_window.png`; https://www.jetbrains.com/help/idea/searching-everywhere.html).
- atuin `filter_mode`: global, host, session, directory, workspace; `ctrl-r` cycles them in the open
  search (`atuin/docs/docs/configuration/config.md:224-235`), list configurable via `[search] filters`
  (`config.md:715-728`); `show_tabs` (`config.md:396-403`).
- television named source commands cycled with `Ctrl+S`; "the name replaces the generic Results label
  in the results panel header" (`television/docs/reference/03-channel-spec.md:81-104`).

**On screen** (Backlinks with scopes; label in the list border)
```
╭─ [Linked 12]  Unlinked 4   Outgoing 7   2-hop 31 ───────────── Backlinks ─╮
│ *  projects/ kanban-retro.md:14   "see [[Weekly review]]"                 │
│ *  daily/ 2026-11-24.md:3         "moved to [[Weekly review]]"            │
╰───────────────────────────────────────────────────────────────── <Tab> ───╯
 Tasks:  [Overdue 3]  Today 5  Upcoming 12  No date 40  Done
 Search: [Vault]  This folder  This note  Daily notes  Since last review
```

**How the source does it.** Same picker, several source commands; one key rotates; the active one is
named in the frame; counts are cheap because each scope is a precomputed query.

**Vault fit.** Backlinks (merges Backlinks, Unlinked mentions and outgoing into one picker), Tasks,
live/advanced search scopes, Weekly reviews vs All reviews, frecency vs pins vs recent. Route (a):
`--list-label` (`fzf.man:622`) for the tab strip, a key bound to `reload(...)+change-list-label(...)`.
Counts per tab need a precount (cheap from the vault index). Row grammar: unchanged; the tab strip is
a new `picker_rows.tabs(items, active)` that paints active/inactive through existing roles.

**Risks.** The box title currently carries the picker name; tabs go in the other border
(`--list-label-pos`, `fzf.man:625`) or the input label.

---

### beyond-11: "Become": switch to another picker keeping what was typed

**Source**
- embark `embark-become` (`embark/embark.el:2658-2680`): "Make current command become a different
  command. Take the current minibuffer input as initial input for new command"; groups of related
  commands are declared in `embark-become-keymaps` (`embark.el:219`) so the switch is one key.
- consult `:new` source field: a function called with the input when nothing matched
  (`consult/consult.el:3264`), the same idea applied to creation.

**On screen** (typed `wip limit` in Notes; nothing useful; `<C-b>` then a key)
```
╭───────────── Notes ─────────────╮
│ > wip limit             0/412   │
│                                 │
│  become:  s live search         │
│           h headings            │
│           t tasks               │
│           g tags                │
╰─────────────────────────────────╯
 -> `s`: Live search opens with query "wip limit" and 6 matches in 3 files
```

**How the source does it.** The current input is read, the minibuffer is exited, and the chosen
command is started with that input as its initial contents.

**Vault fit.** Every picker pair that shares a query language: Notes <-> Live search <-> Headings <->
Tasks <-> Tags <-> Saved searches. Route (a): an fzf-lua action that closes and opens the target
picker with `query = <current query>` (fzf-lua passes the query to actions,
[INFERENCE] via `opts.last_query`/`{q}`). Row grammar: nothing; a "become group" table per picker.

**Risks.** Query syntax differs between pickers (fuzzy vs ripgrep regex vs advanced query); the
become step may need a translation (strip `#` stages, quote).

---

### beyond-12: Field filters inside the query: `%column`, `@key:value`, style dispatch

**Source**
- Helix: in multi-column pickers, prefix a term with `%column` (any prefix of the name) to filter that
  column, e.g. `helix %p .toml !lang` (`helix/book/src/pickers.md:9`). The column header row
  highlights the column the cursor's query segment targets (`helix-term/src/ui/picker.rs:845-868`,
  `ui.picker.header.column.active`; parser `picker/query.rs:5-33`).
- orderless affix dispatch (`orderless/orderless.el:137-144`): `!` not, `&` match the ANNOTATION,
  `,` initialism, `=` literal, `^` literal prefix, `~` flex, `%` ignore diacritics; dispatch on the
  first or last char of each term (`:166-183`); `orderless-annotation` matches the marginalia text
  (`:330-342`). `orderless-kwd` adds `:key:value` keywords (`:dif` modified, `:mod:org`, ...)
  (`orderless/orderless-kwd.el:56-75`).
- AQS front matter search `@status:done`, `@status:` (has any value), `-@status:done`
  (`obsidian-another-quick-switcher/README.md:180-188`).
- Obsidian Search "Explain search term" explains the query in plain text
  (`obsidian-help/en/Plugins/Search.md:60-61,155`).
- fzf `change-nth(...)` rotates the searched fields (`fzf.man:1638`).

**On screen** (Tasks picker; header shows columns, active one in accent)
```
╭─────────────────────────────────── Tasks ───────────────────────────────────╮
│ > review %due <fri %pri high !#someday                         4/57         │
│   STATUS  TASK                                [DUE]   PRI   NOTE            │
├─────────────────────────────────────────────────────────────────────────────┤
│   [ ]     Draft Q4 review outline              Thu    high  projects/q4.md  │
│   [!]     Weekly review: inbox zero            Mon    high  daily/11-24.md  │
│ explain: text has "review" AND due before Friday AND priority high          │
│          AND NOT tagged #someday                                            │
╰─────────────────────────────────────────────────────────────────────────────╯
```

**How the source does it.** Terms are tokenised; a dispatcher decides per term which field and which
match style applies; the UI reflects the active field.

**Vault fit.** Tasks, Related notes, Vault tags, Search results, Saved searches (store and explain
the parsed query), graph filter presets. The advanced search already has a query language; this
brings a light version of it to the fuzzy pickers. Route (a) for the cheap half: rows with a fixed
delimiter (U+2002 already separates icon/badges from the path) and `change-nth` on a key to rotate the
searched field, announced in the header. Route (b) for `%col`/`@key:` parsing: a `change` transform
that rewrites the fzf query and `--nth`, or Lua-side filtering with `fzf_live`. Row grammar: named,
delimited fields (`columns()` with names) and an optional header row built from the same names.

**Risks.** fzf's extended syntax already uses `!`, `^`, `'`, `$`, `|`; new prefixes must avoid them.
Annotation fields must be searchable only on request, or `kanban` matches every note tagged
`#kanban`.

---

### beyond-13: Grouped sections with counted headings

**Source**
- org-super-agenda: groups by selectors (`:deadline past`, `:priority`, `:tag`, `:auto-planning`,
  `:auto-tags`, `:auto-property`, ...), empty groups hidden, `:order` for placement, unmatched items
  go to "Other items" (`https://raw.githubusercontent.com/alphapapa/org-super-agenda/master/README.org`,
  "Group selectors"). Screenshot `images/screenshots/screenshot-after.png`: each group is a heading
  with an underline rule ("Today", "Important", "Priority <= B items", "Personal", "WAITING items",
  "Other items"), rows below keep their agenda columns.
- vertico `vertico-group-format` (`vertico/vertico.el:56-60`): a short rule, the title, then a rule
  to the right edge; `vertico--format-group-title` (`:410-418`).
- VS Code `QuickPickItemKind.Separator` with a label (`vscode/vscode.d.ts:1877-1890`); Raycast
  `List.Section` with title and subtitle (`list.md:944`).
- Obsidian Backlinks: "Linked mentions" and "Unlinked mentions" as collapsible sections, with
  "Collapse results", "Show more context", "Change sort order"
  (`obsidian-help/en/Plugins/Backlinks.md:26-35`).

**On screen** (Tasks picker, grouped; counts in the rule)
```
╭───────────────────────────────── Tasks ──────────────────────────────────╮
│ ── Overdue ─────────────────────────────────────────────────── 2 ──      │
│ [!] Renew passport                       3d late    areas/admin.md       │
│ [ ] Send Sam the retro notes             1d late    projects/kb.md       │
│ ── Today ───────────────────────────────────────────────────── 3 ──      │
│ [ ] Draft Q4 review outline                         projects/q4.md       │
│ [/] Port kanban to new board                        projects/kb.md       │
│ [ ] Water plants                         daily      areas/home.md        │
│ ── This week ───────────────────────────────────────────────── 5 ──      │
│ ── #someday (folded) ───────────────────────────────────────── 40 ─      │
╰──────────────────────────────────────────────────────────────────────────╯
```

**How the source does it.** Items are partitioned by ordered predicates (first match wins); each
non-empty partition gets a heading; order is per group, not per item.

**Vault fit.** Tasks (by due bucket, by note, by tag), Search results (by folder or note), Backlinks
(linked vs unlinked, by note), Broken links (by target), Weekly reviews (by month), Tag tree. Route (b)
in fzf: separator rows (same issue as beyond-6: unselectable rows need a focus-skip transform, and
sorting must be off or group-stable); folding a group is a `reload` without its rows. Route (c)/(d)
gets real section headers. Row grammar: `separator(title, count, width)` and a group field so the
order survives filtering.

**Risks.** Fuzzy ranking and grouping compete: when the user types, groups either dissolve (VS Code
does that) or stay with rows ranked inside them (consult). Decide per picker.

---

### beyond-14: Row density modes: compact, two-line cards, grid

**Source**
- VS Code `QuickPickItem.description` (same line, dimmer) and `detail` (a separate second line)
  (`vscode/vscode.d.ts:1929-1939`).
- Obsidian/Quick Switcher++ heading results: title line with highlighted match, path on a dimmed
  second line (screenshot `demo/headings-command.png`). Omnisearch result cards with excerpts
  (`https://raw.githubusercontent.com/scambier/obsidian-omnisearch/master/README.md`, GIF).
- atuin `style = auto | full | compact`: `auto` uses full and switches to compact "when the terminal
  window is too short" (`atuin/docs/docs/configuration/config.md:320-334`); screenshots show compact
  rows "duration, relative time, command" with a number column 1-9 (beyond-20).
- vertico-multiform: per-command or per-category display (`vertico/extensions/vertico-multiform.el:40-75`,
  e.g. files in `grid`), toggled live with M-B/M-F/M-G/M-R/M-U/M-V (`:51-56`); `vertico-grid`
  columns 2-8 (`vertico-grid.el:40-61`). Raycast `Grid` with columns, inset, aspect ratio per section
  (`extensions/docs/api-reference/user-interface/grid.md:46,585-628`).
- fzf 0.67: `--read0` multi-line items (`fzf.man:159`, `--no-multi-line` at `:527`), `--gap` and
  `--gap-line` (`fzf.man:549-555`).

**On screen** (Live search in card mode; `<M-v>` cycles compact / cards)
```
╭─────────────────────────────── Live search ────────────────────────────────╮
│ > wip limit                                    6 matches in 3 files  9ms   │
├────────────────────────────────────────────────────────────────────────────┤
│ *  kanban-retro                       projects/          H3 WIP limit:18   │
│    "The kanban board made WIP limits visible; we kept 3 columns."          │
│ ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈ │
│ *  process                            areas/              H2 Flow:7        │
│    "Kanban vs scrum: lower the WIP limit before adding people."            │
╰────────────────────────────────────────────────────────────────────────────╯
 grid mode for attachments / tag cloud (Kitty thumbnails in a nui grid):
 [img] board.png   [img] wip.png   [img] lanes.png   [pdf] anderson.pdf
```

**How the source does it.** The same candidates, rendered by a different "display mode" chosen per
command/category and switchable live; multi-line items are first-class in the list widget.

**Vault fit.** Cards: Live search, Advanced search, Backlinks (context excerpt as line 2, Obsidian's
"Show more context"), Unlinked mentions, Saved searches (query on line 2). Compact: Pins, Recent,
Command palette. Grid: attachments, a tag cloud. Route (a) for cards: `--read0` input with a newline
inside each item and `--gap-line`; FILE rows keep `path:line:` on line 1 so fzf-lua's file actions
still parse (line 2 is display only) [INFERENCE: fzf-lua's path parser reads the first line; untested].
Route (d) for grid with images. Row grammar: a `detail` second line (`picker_rows.card(row, detail)`)
and a display-mode switch per picker in `fzf_look`.

**Risks.** Half as many results per screen; fzf-lua's file-entry parsing with multi-line items; `--read0`
changes how fzf-lua feeds lines (it writes newline-separated today, [INFERENCE]).

---

### beyond-15: Empty states that offer to create, and an always-present "create" row

**Source**
- Raycast `List.EmptyView` (`list.md:585-594`), shown when nothing matches; screenshot
  `list-empty-view.webp`; never shown while loading with an empty query.
- cmdk `Command.Empty` "No results found for "{search}"" (`cmdk/README.md:260-282`) and
  `Command.Loading` (`:264-271`).
- VS Code `QuickPickItem.alwaysShow`: "always shown, even when filtered out by the user's input"
  (`vscode/vscode.d.ts:1966-1974`).
- AQS main dialog: `create` on Shift+Enter, `create in new tab` etc. (`README.md:452-457`); consult
  `:new` (`consult.el:3264`); Obsidian Quick switcher shows recent notes on empty input
  (`obsidian-help/en/Plugins/Quick switcher.md:29`).
- fzf `zero` event (`fzf.man:1537`): "Triggered when there's no match".

**On screen** (Notes picker, query `kanban retro 2027`)
```
╭────────────────────────────── Notes ──────────────────────────────╮
│ > kanban retro 2027                                0/412          │
├───────────────────────────────────────────────────────────────────┤
│                                                                   │
│     No note matches "kanban retro 2027".                          │
│                                                                   │
│     <S-CR>  create  projects/kanban-retro-2027.md                 │
│     <M-CR>  create from template...   (retro, meeting, review)    │
│     <C-b>s  search note text for it   (beyond-11)                 │
│                                                                   │
╰───────────────────────────────────────────────────────────────────╯
 Tags picker: "No tag #method/wip. <S-CR> create it under #method"
```

**How the source does it.** The list component has a slot for "no results" content and an item flag
that bypasses the filter.

**Vault fit.** Notes/frecency, Pins, Vault tags, Rename tag (target), Templates, Saved searches,
Link repair (no candidate -> create the missing note). Route (a): `zero:transform-header(...)` or
`transform-footer` shows the offer (`--header` is above the list; the list itself cannot be filled
with non-items), `one`/`result` restore it; `<S-CR>` action creates from `{q}`. Route (b)/(c) for a
real always-shown row. Row grammar: none; a shared `create_from_query(kind, q)`.

**Risks.** fzf has no real empty-list slot; the hint lives in the header/footer.

---

### beyond-16: Recents and pinned above results on empty input; resume past sessions

**Source**
- Obsidian Command palette: recently used commands at the top (still subject to fuzzy matching once
  typing) and user-pinned commands (`obsidian-help/en/Plugins/Command palette.md:16-37`).
- JetBrains Search Everywhere shows recent files by default
  (https://www.jetbrains.com/help/idea/searching-everywhere.html).
- vertico-repeat: `vertico-repeat-select` offers previous sessions (command + input) as candidates
  (`vertico/extensions/vertico-repeat.el:26-38,194`), `vertico-repeat-previous`/`-next` (`:164-172`).
- television `global_history` vs per-channel history and `frecency_max_entries` per channel
  (`television/docs/user-guide/02-configuration.md:34-35`).
- transient: values saved per menu and a per-menu value history (`transient/docs/transient.org:246-340`).

**On screen** (Vault Command palette on empty input)
```
╭───────────────────────── Vault Command ─────────────────────────╮
│ >  _                                                            │
├─────────────────────────────────────────────────────────────────┤
│ ── Pinned ──────────────────────────────────────────────────────│
│ *  Daily note: today                            <ldr>vd         │
│ *  Task kanban                                  <ldr>vk         │
│ ── Recent ──────────────────────────────────────────────────────│
│ @  Rename tag                       2h ago      <ldr>vtr        │
│ @  Broken links                     yesterday   <ldr>vlb        │
│ ── Resume ──────────────────────────────────────────────────────│
│ <- Live search "wip limit"  (row 3 of 6)        10m ago         │
│ <- Tasks "%due <fri"        (row 1 of 4)        1h ago          │
│ ── All (by category) ───────────────────────────────────────────│
╰─────────────────────────────────────────────────────────────────╯
```

**How the source does it.** Empty input shows a curated list; typing switches to the ranked list;
sessions store (command, input, selection) and replay them.

**Vault fit.** Command palette (has categories; pins and frecency exist in the vault for notes, not for
commands), Notes switcher, Saved searches + Search history (resume = history with cursor position).
Route (a)/(b): `start`/`change` transforms reload "curated" vs "all" depending on whether `{q}` is
empty; a session log written by every vault picker on exit (picker name, query, focused key). Row
grammar: separator rows (beyond-13) and `ICONS.pin`/`ICONS.recent`, which already exist.

**Risks.** Duplicates (a pinned command also appears in All); hide them from All when pinned.

---

### beyond-17: Frequency tables / facets with histogram bars

**Source**
- VisiData Frequency Table (Shift+F): "groups rows by one or more columns, and includes summary
  columns"; Enter opens the source rows of that group; `s/t/u` select them in the source sheet
  (https://www.visidata.org/man/, "DERIVED SHEETS / Frequency Table"); histogram glyph option
  `disp_histogram` default `■` (same page, options table).
- Obsidian Tags view shows counts and nested/flat toggle (`Tags view.md:15-18`).
- Raycast search-bar dropdown as a "second filtering dimension" (`list.md:102-106`).

**On screen** (frontmatter `status` facet over the current search result, or over the vault)
```
╭──────────────────────── Property: status ────────────────────────╮
│ VALUE        COUNT   %     HISTOGRAM                             │
│ draft          58   31%   ■■■■■■■■■■■■■■■■■■                     │
│ evergreen      44   24%   ■■■■■■■■■■■■■■                         │
│ seed           39   21%   ■■■■■■■■■■■■                           │
│ (none)         31   17%   ■■■■■■■■■■                             │
│ archived       13    7%   ■■■■                                   │
╰──────────────────────────────────────────────────────────────────╯
 <CR> notes with that value   <Tab> mark several   <C-e> export (beyond-3)
```
Same for tags (per subtree), task status, note type, folder, link targets.

**How the source does it.** Group-by over a column of the current sheet, count, render a bar scaled
to the max; the frequency sheet is itself a sheet you can act on and drill from.

**Vault fit.** Vault tags (counts exist; bars and percentages are new), a new "Properties" picker over
frontmatter keys and values, Search results (facet by folder/tag, then drill), Tasks (by status,
priority). Route (a): rows are strings; the bar is a painted run of `■` scaled to the column width.
Row grammar: `bar(value, max, width, role)` helper; numeric right-aligned columns (`pad_left` exists).

**Risks.** Bars need a known width (see beyond-7); counts over a live search result must be
recomputed per query (fast from the index, slow from rg).

---

### beyond-18: A switch panel for filters (transient-style infix arguments)

**Source**
- Magit transient: groups of infix ARGUMENTS shown with their current value (on = highlighted, off =
  dimmed), then SUFFIX actions in columns (screenshot `http://readme.emacsair.me/transient.png`:
  "Limit arguments -- Limit to files (--)", "-i Ignore submodules", ... "Tune arguments -A Diff algorithm
  (--diff-algorithm=patience)" highlighted, then "Actions d Dwim  u Diff unstaged  c Show commit ...").
  Values can be set for the session or saved (`C-x s`, `C-x C-s`) and have a history
  (`transient/docs/transient.org:246-340`); "levels" 1-7 hide advanced items per user
  (`transient.org:368-400`).
- JetBrains filter funnel in the Search Everywhere bar (`search_all_window.png`), Raycast search-bar
  dropdown (`list.md:102-106`), AQS per-command "Search by Tag/Header/Link/Property" toggle buttons
  (screenshot `demo/2-hop-link-search-setting.webp`).

**On screen** (Advanced search, `<C-g>` opens the panel; values feed the query)
```
╭──────────────────────────── Advanced search: filters ────────────────────────────╮
│ Scope                         Notes                        Sort                  │
│  -f folder   (projects/)       -t tag      (#process)       -s by  (modified)    │
│  -d daily notes  off           -S status   (draft,seed)     -r reverse  off      │
│  -x exclude archive  ON        -T type     ( )              -n limit  (200)      │
│                                -H has tasks  off                                 │
│ Actions                                                                          │
│  <CR> run   s save as search...   C-x C-s make default   M-p/M-n history         │
╰──────────────────────────────────────────────────────────────────────────────────╯
```

**How the source does it.** Each infix is a command that toggles or reads a value; the panel is
redrawn after each; suffix commands receive the collected arguments.

**Vault fit.** Advanced search (it has a query language and filters already), graph filter presets,
Tasks filters, Saved searches (saving = transient-save). Route (d): a nui float or a which-key-style
panel; or route (b) by showing the active filters as a chip line in the fzf header and editing them in
the float. Row grammar: none; this is a separate surface.

**Risks.** Two ways to say the same thing (query text vs switches); keep them in sync by making the
panel edit the query text.

---

### beyond-19: Parsed tokens highlighted in the input (natural-language dates, tags, priority)

**Source**
- Todoist smart date recognition: dates and deadlines typed in the task name are recognised and
  HIGHLIGHTED; Backspace or a click on the highlight turns it back into plain text ("Create a monthly
  report": `monthly` would otherwise become a recurrence)
  (https://www.todoist.com/help/todoist/features/turn-smart-date-recognition-on-or-off-63WfIr).
  Screenshot: input "Send flyer [mon at 2pm]" with the date on a pink background, below it chips
  "Today (recurring icon)" in green and "# Client - Website".

**On screen** (task capture / quick-add float; parsed parts shown inline and as chips)
```
╭────────────────────────────── New task ──────────────────────────────╮
│ Lower WIP limit {next fri} {#process} {!high} {every 2 weeks}        │
│ ──────────────────────────────────────────────────────────────────── │
│ due 2026-12-04   repeats every 2 weeks   #process   priority high    │
│ -> projects/kanban-retro.md  under "## Actions"            <BS> undo │
╰──────────────────────────────────────────────────────────────────────╯
```
The same parser powers the Tasks picker query (`due:fri`, beyond-12) and shows its reading in the
header.

**How the source does it.** A tokenizer runs on every keystroke; recognised spans are styled in the
input and summarised as chips; the user can veto a span.

**Vault fit.** Task capture (`capture.lua`), task quick-add, the Tasks picker filter, calendar "go to
date". Route (d): a nui/scratch input buffer with extmarks (fzf's input line cannot be styled per span;
`--ghost` only shows placeholder text, `fzf.man:680`). The vault already parses task dates
(`date_utils.lua`).

**Risks.** False positives (Todoist's own example); needs the veto gesture.

---

### beyond-20: Quick-select labels and numbers instead of a pointer

**Source**
- vertico-quick: one or two label keys from `vertico-quick1` "asdfgh" / `vertico-quick2` "jkluionm"
  drawn over each visible candidate with two faces (`vertico/extensions/vertico-quick.el:40-75`).
- atuin: a number 1-9 next to the rows above the selection, `Alt+1..9` picks that row
  (`atuin/docs/docs/configuration/key-binding.md:285`; screenshots show the numbers counting up from
  the selected row).
- VisiData command palette: `0-9` executes the numbered command (https://www.visidata.org/man/,
  "Command Palette").
- fzf: `jump` action with `--jump-labels=CHARS` (`fzf.man:580`) and a `jump` event (`fzf.man:1555`).

**On screen** (Pins picker in jump mode; labels appear only while jumping)
```
╭─────────────── Pins ───────────────╮
│ a *  projects/ kanban-retro.md      │
│ s *  areas/ reading-list.md         │
│ d *  daily/ 2026-11-28.md           │
│ f *  projects/ q4.md                │
╰─────────────────────────────────────╯
 <C-j> then a letter opens it (bind jump:accept)
```

**How the source does it.** Labels are computed for the visible window and consumed as the next key.

**Vault fit.** Short lists: Pins, Recent, Saved searches, Templates, Weekly reviews, Footnotes. Route
(a): `jump` plus `jump:accept` in `fzf_look`; the vault's "no pointer/gutter" rule holds because
labels only exist in jump mode (fzf draws them in the gutter, `--gutter` at `fzf.man:583`).
Row grammar: none.

**Risks.** Collides with any `<C-j>` binding in fzf-lua's defaults; labels live in the gutter column
that the look hides, so check that hiding the pointer does not hide the labels.

---

### Cross-cutting observations (`beyond`)

1. **Rows have a TYPE, and type drives everything.** Emacs (completion category: marginalia picks the
   annotator, embark the action map and the exporter, orderless the matching), Raycast (item ->
   accessories, detail, action panel) and lazygit (context -> footer) all key their UI off the kind of
   object. The vault's row grammar has kinds implicitly (icon tables, FILE vs keyed rows) but no
   explicit type field. Adding `type` to the hidden key unlocks beyond-1, 2, 3, 7, 8 at once.
2. **Actions are data, displayed in more than one place.** lazygit's binding table feeds the footer,
   the `?` menu and the handlers; embark's keymaps feed the menu, `embark-act-all` and become; AQS
   documents per-command multi-select support. Vault pickers define `actions` per picker; a shared
   per-type registry would give footer, action panel and help from one source.
3. **The input is a small language with visible stages.** consult `#a#b`, Sublime `file@sym:line`,
   QS++ trigger characters, Helix `%col`, orderless affixes, Todoist highlights: every source shows
   what the input is doing (prompt stage, header column highlight, explanation). The vault's advanced
   search has a query language but the fuzzy pickers do not show how input is read; a header that
   "explains" (Obsidian) is cheap.
4. **The result list is not a dead end.** embark-export/collect/live, Zed multibuffers, JetBrains'
   tool-window button, VisiData's derived sheets, AQS's link navigation and k9s's stack all let the
   list become something persistent or navigable. The vault already has the destinations (kanban,
   tag tree, sidebar, calendar, graph); the missing piece is the bridge from a picker to them, and a
   stack inside pickers.
5. **Density adapts to space and to the task.** atuin switches compact/full by height, lazygit has a
   portrait mode, vertico-multiform picks grid/flat/buffer per command, Raycast drops accessories when
   the detail pane is open. The vault adapts the layout (side by side vs stacked) but not the ROW
   (annotation level, cards vs compact).
6. **Empty input and empty results are designed states.** Recents/pinned on empty input (Obsidian,
   JetBrains), "create X" on no match (Raycast, cmdk, consult `:new`, AQS). Vault pickers show an
   empty list in both cases.
7. **What the vault has that the sources often lack:** one consistent row grammar across ~25 pickers
   with live-themed colour roles, a timing readout in the info line (`picker_speed`), and fzf's speed
   on large vaults. Most sources are per-feature UIs (each Obsidian plugin draws its own list); the
   vault's unification is the base the ideas above can build on without fragmenting the look.
8. **Limits of the fzf canvas.** No unselectable rows (group headers, separators, empty-state
   slots), no right alignment, no per-span styling of the input, rows are strings without
   backgrounds. fzf 0.67 closes some gaps (`--footer`, `transform-*`, `--raw`, `change-nth`,
   `--read0` multi-line, `--gap-line`, `zero`/`focus` events, `jump`); the rest (beyond-6, 13, 18, 19
   in full) points to route (c) or (d).
