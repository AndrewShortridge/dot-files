# Picker PRDs: implementation order

The order in which to build the 48 picker PRDs under
`.scratch/picker-NN-*/PRD.md`, one at a time, from first to last. The
decisions behind the PRDs are in `PICKER-UI-IDEAS.md` ("Decided" 1 to 59),
the key rule in `docs/adr/0004`, the evidence in
`.scratch/picker-investigation/` and the reviews in `.scratch/picker-review/`.

Written on 2026-11-28 from the `Depends on:` line of each PRD. When a PRD's
dependencies change, this order has to be checked again (see "Keeping this
document true").

## How to read it

- **One PRD is one step.** A step is built alone, by an agent given that PRD
  and the PRDs it depends on. It ends when the PRD's Testing Decisions pass:
  its spec, the check in a real Neovim inside tmux on a scratch copy of the
  vault, lua_ls clean, the documents it names updated ("Decided" 23). Then
  it is committed, and the next step starts.
- **No step depends on a later one.** Every PRD comes after all the PRDs on
  its `Depends on:` line.
- **The steps are grouped in seven stages.** Each stage ends with something
  you can use, and the tree is left working after every step.
- **"Needed by"** counts the later PRDs that cannot be built without this
  one, directly or through another PRD. It says how much waits when a step
  stops.
- **Many PRDs open with a spike that has a stop condition.** It is named in
  the PRD's Testing Decisions. When a spike stops the work for a decision,
  the steps that need that PRD wait; the others can go on.
- **The "Built" column is empty.** Fill in the date or the commit as each
  step lands.

## Before the first step

- **The other session's vault work must be committed.** A session titled
  "PICKER: Improve vault picker UI look and feel" has uncommitted changes
  in about fifty files under `lua/andrew/vault/`. The PRDs were written
  against that tree. Nothing here is built until it is committed.
- **Never build or test against the live vault** (`~/Documents/Obsidian-Vault`).
  Every PRD's check runs on a scratch copy.

## Why this order

1. **What damages notes today comes first.** The Rendered view and the
   commands that write into notes are fixed in stages A and B, before any
   picker changes its look. Those fixes need no picker code.
2. **Then the foundation every picker change stands on** (stage C), which is
   three refactors that keep behaviour, and the keys.
3. **Then what you see** (rows, previews), **then what you can do from a
   row, then tabs**, each in the order its dependencies allow.
4. **Inside a stage, the PRD that most others wait for goes first.**

The order is one of many the dependencies allow. The loosest form, ten
lines of PRDs that can be built side by side, is in `PICKER-UI-IDEAS.md`
under "The order the dependencies allow". Use that one to build several
PRDs at once. Whether two PRDs on one line edit the same file was not
checked.

## The order

### Stage A: the Rendered view, and the facts everything reads (steps 1 to 9)

Today every vault command that reads the current buffer fails from a
note's Rendered view, which is what a note's window shows outside Insert
mode. After this stage the vault's commands, keys and pickers work from a
view. The index also stops reading anchor links and colour codes as Tags
(423 distinct Tags become 242), the calendar lists all 127 dated Tasks
(it drops 52 today), and Backlinks lists each link once. Yes/no questions
and small menus take one key.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 1 | 31 | Vault pickers and commands read the note when its Rendered view is current | nothing | 44 | |
| 2 | 35 | One rule for what a Tag is | nothing | 11 | |
| 3 | 45 | The calendar's day list shows every dated Task | nothing | 3 | |
| 4 | 44 | Backlinks lists each link once | 31 | 5 | |
| 5 | 38 | The place under the cursor in a Rendered view | 31 | 35 | |
| 6 | 37 | A Rendered view follows its note | 31 | 24 | |
| 7 | 34 | Keys and cursor writes in a Rendered view | 31, 37, 38 | 11 | |
| 8 | 05 | Small menus picked by digit | nothing | 5 | |
| 9 | 04 | Yes/no questions on one key | 31 | 6 | |

### Stage B: commands stop damaging notes (steps 10 to 16)

One function writes into a note for every command and picker action
(PRD 32), and the commands that damage notes today move onto it. After
this stage: Remove tag and Rename tag change only the Tag; Add tag writes
valid Frontmatter (today it breaks an inline list, the form 67 notes
use); a capture is never lost behind an open note; the kanban's move no
longer reformats the note or saves your unsaved edits; a Frontmatter edit
keeps a Wikilink's brackets; Rename rewrites every link that names the
note unambiguously and asks once.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 10 | 32 | One way for a picker action to change a note | 31, 37 | 22 | |
| 11 | 33 | Remove tag and Rename tag change only the Tag | 32, 35 | 6 | |
| 12 | 40 | Add tag writes valid Frontmatter | 32, 35, 37 | 5 | |
| 13 | 43 | Capture to the Inbox never loses a capture | 32 | 2 | |
| 14 | 39 | The kanban's move writes through the one writer | 32 | 0 | |
| 15 | 42 | Frontmatter edits keep the YAML valid | 05, 31, 32, 34 | 1 | |
| 16 | 41 | Rename is safe | 04, 31, 32, 34, 37 | 1 | |

### Stage C: the picker foundation (steps 17 to 22)

PRDs 01, 02 and 03 are refactors: every vault picker opens through one
adapter, a Picker row becomes data with a Row kind, and actions are
declared once per Row kind. They keep behaviour apart from the fixes
each one names, and each checks that against a record taken before the
change. What you can see after this stage:
`^t` works in the vault's grep pickers, counts are on the info line and
stay right while you type, a Picker row is matched on its whole text
even where the list cuts it ("Decided" 57), and the decided keys mean
the same in every picker.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 17 | 01 | One adapter opens every vault picker | 31, 38 | 31 | |
| 18 | 13 | The vault's grep pickers follow the vault's rules | 01 | 0 | |
| 19 | 11 | Counts in one place: the info line | 01, 31 | 2 | |
| 20 | 02 | Picker rows as cells with a row kind | 01, 31 | 28 | |
| 21 | 03 | Actions declared once per row kind | 02, 31 | 18 | |
| 22 | 07 | The decided keys in every picker | 03, 31, 38 | 15 | |

### Stage D: rows (steps 23 to 32)

Every picker draws a note, a Task, a broken link and a mention one way.
The link pickers stop writing the wrong thing: linking a mention links
the mention shown, and the two repair pickers share one writer. The two
vault broken-link pickers become one.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 23 | 15 | Note rows lead with the Note name | 02, 31 | 11 | |
| 24 | 16 | Alias rows in the note finder | 15 | 8 | |
| 25 | 09 | How a Task reads in a picker | 02, 45 | 2 | |
| 26 | 10 | The kanban and the timeline draw a Task the same way | 09 | 0 | |
| 27 | 14 | One row for the broken-link pickers, and a scan that tells the truth | 02, 31 | 8 | |
| 28 | 46 | Linking a mention links the mention shown | 02, 32 | 11 | |
| 29 | 47 | One repair writer for the repair pickers | 07, 14, 32 | 7 | |
| 30 | 48 | Broken vault links and Vault repair become one picker | 01, 11, 47 | 1 | |
| 31 | 21 | Two-line rows for Backlinks and Unlinked mentions | 07, 15, 31, 44, 46 | 4 | |
| 32 | 22 | Outline and Tag tree keep their shape while you type | 01, 03, 31 | 1 | |

### Stage E: previews and questions (steps 33 to 40)

The preview says what the Picker row does not, and shows what a key
would write before you press it. An action that changes more than one
place asks first, with the count.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 33 | 18 | A note's preview starts below the frontmatter | 02, 31 | 0 | |
| 34 | 17 | The preview's title line | 01, 02, 31, 35 | 0 | |
| 35 | 12 | Previews for Related notes and Add tag | 01, 07, 31 | 2 | |
| 36 | 20 | Tag pickers preview the notes affected | 01, 02, 33 | 0 | |
| 37 | 19 | Previewing what a repair or a link will write | 01, 02, 21, 46, 47, 48 | 0 | |
| 38 | 08 | Actions that change many places ask first | 03, 04, 07, 31, 33, 37, 40, 46, 47 | 4 | |
| 39 | 36 | `Tag #x` asks the Vault index | 01, 12, 35 | 1 | |
| 40 | 06 | Choosing a block-reference target in the note finder | 01, 03, 31, 32, 34, 37, 38 | 0 | |

### Stage F: acting from a Picker row (steps 41 to 44)

From a Picker row you can insert or yank a Wikilink, open the action
menu (`^o`), and pin, rename, tag or edit the Frontmatter of the row's
note. A query that matches nothing offers to create the note or capture
the text.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 41 | 23 | Insert or yank a Wikilink from a picker row | 03, 07, 16, 31, 34, 38, 46 | 7 | |
| 42 | 24 | When the note finder matches nothing | 01, 23, 43 | 1 | |
| 43 | 25 | The action menu | 03, 05, 08, 23, 33, 40, 46 | 3 | |
| 44 | 26 | Note actions that run on a picker row | 25, 40, 41, 42 | 0 | |

### Stage G: tabs (steps 45 to 47)

Related pickers become tabs of one window: the links of a note; then
notes, tags and tasks.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 45 | 28 | Tabs: the links of the current note | 03, 07, 21, 23, 31, 34, 44 | 2 | |
| 46 | 29 | Tabs: notes, tags, tasks | 22, 24, 28, 36 | 0 | |
| 47 | 30 | Backlinks and Forward links of a picker row's note | 25, 28 | 0 | |

### Blocked (step 48)

PRD 27 waits for something outside this work: roadmap program 2b,
step 3 (`task_ops.set_state`, `IMPLEMENTATION-ROADMAP.md`), which is done
when the toggle and the kanban use that function ("Decided" 53). Its
picker dependencies are met after step 43. Nothing else waits for it.

| Step | PRD | Title | Depends on | Needed by | Built |
|---|---|---|---|---|---|
| 48 | 27 | Set a Task's state from a picker row | 09, 25, 32, and roadmap 2b step 3 | 0 | |

## What this order settles

Several PRDs share a piece and say "whichever of the two is built first
adds it". In this order:

| Shared piece | Built by | Then used by |
|---|---|---|
| The folder cutter in `picker_rows` | PRD 15 (step 23) | PRD 14 (step 27) |
| The note rows' spec file | PRD 15 (step 23) | PRDs 18 and 17 (steps 33, 34) |
| The Pinned notes producer | PRD 26 (step 44) | PRD 29 (step 46), which also adds the spec that Pin and Unpin show on the Pinned tab |
| The rename module's reload helper | PRD 33 (step 11) stops Rename tag calling it | PRD 41 (step 16) stops Rename calling it and deletes it |
| Story 18 of PRD 16 (alias rows in the block-reference chooser) | PRD 16 (step 24) builds the rows | PRD 06 (step 40) checks it |
| The Wikilink-text builder in `link_utils` | PRD 46 (step 28) | PRD 23 (step 41) adds the Heading |
| The `set_state` contract | PRD 39 (step 14) builds the kanban's move to it | roadmap 2b takes it over; PRD 27 uses it |

Other choices the PRDs leave to the order:

- PRD 40 (step 12) is built before PRDs 12 and 15, so Add tag already
  lists the Index entries outside the Excluded directories when they
  touch it.
- PRD 45 (step 3) is built before PRD 02 (step 20), so PRD 02's record
  takes the calendar's day list with every dated Task in it.
- PRD 05 (step 8) is built before PRD 47 (step 29), so the menu of repair
  candidates goes through the vault's own select wrapper from the start.
- PRD 20 (step 36) is built before PRD 08 (step 38), so PRD 20's spec
  answers no question.

## What is unfinished between steps

Each step leaves the tree working, but three behaviours are only
complete once a later step lands:

- **Steps 11 to 37: the tag actions do not ask.** Remove tag,
  `:VaultTagRename old new` and Add tag with `^q` write correctly from
  step 11 and step 12 on, but run without a question, as today, until
  PRD 08 (step 38) adds it.
- **Between steps 21 and 22: a second key list.** PRD 03 keeps a named
  list of the keys bound today that ADR 0004 does not allow. PRD 07, the
  next step, moves those keys and deletes the list.
- **Until steps 28 and 29: the link and repair pickers write as today.**
  Their writers move onto PRD 32, and so get its three rules for a note
  that is open or has unsaved changes, only in PRD 46 (step 28) and
  PRD 47 (step 29).

## Not in any step

- `:VaultAutoFileMove` moves a note whose buffer has unsaved changes and
  loses them. It was read in the code, not run, and no PRD fixes it.
- The config looks for user Templates in `templates`, and the vault's
  folder is `Templates`, so no user Template loads today
  (`.scratch/picker-investigation/notesindex.md`, new finding 6). It is
  a code change and was left alone.

## Keeping this document true

The order was checked by a script: every PRD appears once, and every
PRD comes after each PRD on its `Depends on:` line. It was not built, so
nothing here says how long a step takes.

When a PRD's `Depends on:` line changes, three places must change with
it: that PRD's row here (and its place, if it now needs a later step),
the table and the ten order lines in `PICKER-UI-IDEAS.md` under "The work
as PRDs". The PRD headers are the source; the other three are copies.
