# Neovim configuration

The language used when discussing this configuration's own features. Terms are added as they are settled.

## Language

### JSONL viewing

**Session transcript**:
A JSONL file an agent harness writes for one session: the conversation, the tool traffic and the harness's own bookkeeping, as one **Record** per event.
_Avoid_: Conversation history, chat log, session file

**Subagent transcript**:
The **Session transcript** of an agent that another session started to do part of its work. It names the session that started it, and its **Prompts** were written by that session's agent, not by the user.
_Avoid_: Child session, nested transcript, task log

**Record**:
One line of a JSONL file, holding one JSON value. A **Session transcript** has thousands.
_Avoid_: Line, row, entry

**Transcript format**:
The shape the agent harness gives the **Records** of a **Session transcript**. A **Session transcript** declares the version of its format, and one version is understood: a **Session transcript** of another version gets the **Record preview** only.
_Avoid_: Schema, session format, log format

**Conversation**:
What a **Session transcript** says: its **Turns**, in order. The **Session transcript** is the file, **Bookkeeping records** included; the conversation is the small part of it that is read.
_Avoid_: Chat, dialogue, history, thread

**Contribution**:
What one **Record** adds to the **Conversation**: the start of a **Turn**, text or **Steps** of a **Response**, the result of a **Step**, a **Notice**, a **Compaction**, a fact about the session such as its title, or nothing. It is stated in conversation terms, never in terms of the **Transcript format**.
_Avoid_: Event, fragment, entry, description

**Transcript view**:
The whole conversation of one **Session transcript** as a single continuous, read-only text: what was said and the tool traffic, in order. It exists only for a **Session transcript** whose version is understood.
_Avoid_: Rendered view (that is the markdown renderer's view of a **Note**), chat view, conversation buffer

**Record preview**:
One **Record** shown by itself as formatted JSON, beside the file it came from. It works on any JSONL file, and is all a file gets when it is not a **Session transcript**.
_Avoid_: Pretty view, JSON view, detail pane

**Turn**:
One exchange in a **Session transcript**: a **Prompt** and the **Response** to it. A turn spans many **Records**; the **Transcript view** is a sequence of turns.
_Avoid_: Exchange, round, message pair

**Prompt**:
What starts a **Turn**: text given to the assistant by the user or, in a **Subagent transcript**, by the agent that started it.
_Avoid_: User message, question, request

**Response**:
Everything the assistant produced in one **Turn**, in order: its thinking, its tool calls with their results, and its text.
_Avoid_: Assistant turn, reply, assistant message, output

**Step**:
One thing the assistant did in a **Response** other than speak: a thought, or a tool call, with its **Label** and **Arguments**, together with its result. A **Response** is a sequence of steps and text.
_Avoid_: Action, tool use, operation, event

**Piece**:
One part of what a **Prompt**, a **Response** or a tool's result holds, in order: text or an image. An image is reported by its type and, when its **Record** holds it, its size, and is never shown; the **Steps** of a **Response** are not pieces.
_Avoid_: Block, content block, part, chunk

**Label**:
The one line the harness stored to say what a tool call is for, shown on its **Step**'s line. A tool call may have none.
_Avoid_: Intent, description, title

**Argument**:
One named value a tool call was given, such as the command a shell tool runs. The **Label** is never one of them.
_Avoid_: Parameter, input, field

**Notice**:
Something the harness itself put into the conversation and showed the user, such as a background job's result or a message from another agent. It sits inside a **Turn** but belongs to neither the **Prompt** nor the **Response**.
_Avoid_: System message, injected message, custom message

**Compaction**:
A point in a **Conversation** where the harness replaced what the assistant remembers of the earlier **Turns** with a summary. The earlier **Turns** are still in the **Session transcript**.
_Avoid_: Summary, context reset, truncation

**Bookkeeping record**:
A **Record** the harness keeps for itself and never shows. The **Transcript view** counts it and does not draw it.
_Avoid_: Metadata, internal record, noise

**Unrecognised record**:
A **Record**, or a piece of one, of a kind the reader does not know. The **Transcript view** always says so, by name; it is never silently left out.
_Avoid_: Unknown record, unsupported record, skipped record

**Transcript link**:
A line in the **Transcript view** that points at another **Session transcript**: from a **Step** to the **Subagent transcript** it started, or from a **Subagent transcript** back to the session that started it. Opening it goes to that transcript's view.
_Avoid_: Reference, jump, following a subagent

**Live transcript**:
A **Session transcript** whose session is still running, so **Records** are still being appended to it.
_Avoid_: Active session, open transcript

**Following**:
The **Transcript view** growing as its **Live transcript** grows. It happens only while the view is on screen.
_Avoid_: Tailing, watching, live reload, auto-refresh

### Vault

**Vault**:
The directory of notes the vault features manage (`engine.vault_path`, an absolute path). One is active at a time.
_Avoid_: Vault root, workspace, notes folder

**Note**:
A markdown file inside the **Vault**. The word every command, picker and message uses.
_Avoid_: File, page, document, entry

**Relative path**:
A **Note**'s path under the **Vault**, with its `.md` extension: `Projects/Alpha/Notes.md`. The key of every per-note table, written `rel_path`.
_Avoid_: Rel, relpath, path, file

**Absolute path**:
A **Note**'s full filesystem path, written `abs_path`. A path read off a buffer is a `bufname`, which may not be saved yet.
_Avoid_: Full path, filepath, fname, bufpath

**Note name**:
A **Note**'s file name without its directory or extension: `Notes`. What a **Wikilink** usually names.
_Avoid_: Basename, stem, title

**Note title**:
A display title taken from frontmatter or the first **Heading**. Not the **Note name**.
_Avoid_: Name

**Vault index**:
The in-memory map from **Relative path** to **Index entry**, kept on disk in `.vault-index/`. The source of truth for resolving links, not a cache.
_Avoid_: Idx, cache, database

**Index entry**:
What the **Vault index** knows about one **Note**: its **Frontmatter**, **Headings**, **Block ids**, **Outlinks**, **Tasks** and **Tags**.
_Avoid_: Page, note data, record

**Wikilink**:
The `[[target]]` syntax, with an optional `#heading`, `^block-id` and `|display text`.
_Avoid_: Reference, link (when the syntax is meant)

**Link**:
The parts of one **Wikilink** or **Embed**: the **Note name**, heading, **Block id** and display text. It is resolved once the note it names is found.
_Avoid_: Target, details

**Embed**:
The `![[target]]` syntax, which shows another note's content, or an image, inline.
_Avoid_: Transclusion

**Outlink**:
A **Link** as the **Vault index** records it on the note it leaves. A word of the index, not of the screen.
_Avoid_: Forward link (inside the index)

**Inlink**:
A **Link** as the **Vault index** records it on the note it arrives at. A word of the index, not of the screen.
_Avoid_: Backlink (inside the index)

**Backlink**:
A **Note** that links to the current one, as the user sees it in `:VaultBacklinks` and the sidebar. Made from **Inlinks**.
_Avoid_: Inlink (on screen)

**Forward link**:
A **Link** from the current note to another, as the user sees it in `:VaultForwardlinks`. Made from **Outlinks**.
_Avoid_: Outlink (on screen), outgoing link

**Unlinked mention**:
Text that matches a **Note name** or **Alias** but is not inside a **Wikilink**. An autolink hint is an unlinked mention shown live in the buffer.
_Avoid_: Match, suggestion

**Alias**:
Another **Note name** a note answers to, listed in its frontmatter `aliases:`.
_Avoid_: Alias, when a **Temporal alias** is meant

**Temporal alias**:
A **Wikilink** such as `[[today]]` or `[[yesterday]]` that names a **Daily log** by its date.
_Avoid_: Alias

**Heading**:
A line starting with `#`. A `[[note#heading]]` link names it by its slug.
_Avoid_: Section (a section is the heading and the text under it)

**Block id**:
A `^blk-xxxxxx` anchor at the end of a line, which `[[note^blk-xxxxxx]]` links to.
_Avoid_: Bid, blockid

**Tag**:
A `#name` or `#parent/child` in a note's text, or an item of its frontmatter `tags:`. In the text it follows a space, punctuation or the start of the line, never a letter, digit, `_`, `]`, `-`, `.` or `/`; it is not all digits, and not a CSS colour such as `#fff`. The **Vault index** and the highlighter use this one rule.
_Avoid_: Label, category

**Tag category**:
A prefix of a **Tag**, such as `project/` or `person/`, which decides its colour.
_Avoid_: Person (a **Person note** is something else)

**Frontmatter**:
The YAML block between two `---` lines at the top of a **Note**. Its keys are frontmatter fields.
_Avoid_: Properties (a **Property** is broader: any value a **Base view** reads), metadata, meta

**Inline field**:
A `key:: value` in a note's text, bare or inside `[ ]` or `( )`.
_Avoid_: Field (on its own), attribute

**Task**:
A checkbox list item such as `- [ ] Call the bank [due:: 2026-12-01]`, with optional **Inline fields** (`due`, `scheduled`, `priority`, `repeat`).
_Avoid_: Todo, checkbox (the checkbox is only the `[ ]`)

**Task state**:
What a **Task**'s checkbox mark means: open, in progress, done, cancelled or deferred, as `config.task_states` lists them. A task is done when its state is done, and resolved when it is done or cancelled.
_Avoid_: Status, completed

**Repeat rule**:
A **Task**'s `[repeat:: every week]`, from which the next occurrence of the task is made when it is done.
_Avoid_: Recurrence, frequency

**Note type**:
A note's frontmatter `type:` value, such as `task`, `meeting` or `project-dashboard`. It decides which **Template** made the note, where it is filed and which fields it has.
_Avoid_: Kind, template type

**Task note**:
A **Note** whose **Note type** is `task`, with frontmatter `status` and `priority`. Not a **Task**.
_Avoid_: Task

**Recurring task note**:
A **Note** whose **Note type** is `recurring-task`, with frontmatter `frequency` and `next_due`. It has nothing to do with a **Repeat rule**.
_Avoid_: Recurring task

**Template**:
What creates a new **Note** of one **Note type**: either built in (written in Lua) or a user template (a markdown file in the vault's `Templates/`).
_Avoid_: Skeleton, scaffold

**Daily log**:
The **Note** for one date, which `:VaultDaily` opens.
_Avoid_: Daily note, journal

**Journal entry**:
A **Note** inside a project whose **Note type** is `journal-entry`. Not a **Daily log**.
_Avoid_: Journal

**Person note**:
A **Note** whose **Note type** is `person`, kept under `People/`.
_Avoid_: Person

**Callout**:
A `> [!type]` block. With a `-` after the type it starts folded, with a `+` open; this holds in every markdown file, not only in vault notes.
_Avoid_: Admonition

**Footnote**:
A `[^id]` reference and the `[^id]: text` definition it points to.
_Avoid_: Note (a **Note** is a file)

**Query**:
A `dataview` or `dataviewjs` code block, or an inline `` `= …` `` / `` `$= …` `` expression, in a note. Obsidian's Dataview plugin evaluates it; Neovim leaves it as text. Each is being migrated to a **Base view** (`improvements/BASES.md` §13).
_Avoid_: Search, base view (a **Base view** is saved data, not code)

**Base**:
A set of named **Base views** over **Rows**, in one of two formats: an **Obsidian base** or a **ZenNotes database**.
_Avoid_: Database (on its own), table

**Obsidian base**:
A `Name.base` YAML file, or a ` ```base ` block in a note, whose **Rows** are **Notes** and whose data is their **Frontmatter**. Obsidian owns the file; Neovim only reads it.
_Avoid_: Bases file

**ZenNotes database**:
A `Name.base/` folder holding `data.csv` (its **Database rows**), `schema.json` (field types and views) and optionally `pages/`. Told apart from an **Obsidian base** by what is on disk, never by the name.
_Avoid_: Base (on its own), CSV database

**Base view**:
One named view of a **Base**: its filter, sort, grouping, limit, columns and layout (table, list, cards or board). A **Task view** is the kind whose rows are tasks.
_Avoid_: Query, view (on its own)

**Task view**:
A **Base view** whose rows are the checkbox tasks of the **Notes** the base's filters select, each carrying its note's properties (Tasklines' `tasklines`, `tasklines-board` and `tasklines-calendar` layouts). Tasks inside callouts are included.
_Avoid_: Task query, Dataview TASK

**Row**:
One item a **Base view** lists: a **Note** in an **Obsidian base**, a **Database row** in a **ZenNotes database**.
_Avoid_: Record, entry

**Database row**:
One row of a **ZenNotes database**'s `data.csv`, identified by its `id` column. ZenNotes calls it a record; here a **Record** is a line of a JSONL file.
_Avoid_: Record

**Row page**:
The optional **Note** under a **ZenNotes database**'s `pages/` that belongs to one **Database row**. ZenNotes calls it a record page.
_Avoid_: Record page

**Property**:
A value a **Row** can be asked for by name: `note.x` (a **Frontmatter** field, or a **Database row**'s field), `file.x` (facts about the file) or `formula.x`. A name without a prefix means `note.x`.
_Avoid_: Field (on its own), column (a column is where a **Base view** shows a property)

**Formula**:
A named **Base expression** whose value a **Base view** can show as a column, as `formula.x`.
_Avoid_: Computed field

**Base expression**:
Obsidian Bases' expression language, used by filters and **Formulas**: `file.inFolder("Projects") && status != "done"`.
_Avoid_: Query, DQL

**Search**:
A picker over **Notes**, driven by the search language (`field:value`, `has:`, `task-*:`, `graph:`).
_Avoid_: Query, filter (a filter is one condition of a search)

**Excluded directory**:
A directory of the **Vault** that searches and vault-wide checks skip (`.obsidian`, `Templates`, `.zennotes`), though its notes are still in the **Vault index**. (`.zennotes` holds no notes of the owner's; `VAULT-FIT.md` F20 proposes leaving it out of the index altogether.)
_Avoid_: Ignored directory, skip dir (skipped directories are left out of the index too)

**Saved search**:
A **Search** stored under a name, to be run again.
_Avoid_: Favourite

**Pin**:
A **Note** the user bookmarked.
_Avoid_: Bookmark, favourite

**Recent**:
The notes opened most recently.
_Avoid_: History (that is the list of past searches)

**Picker row**:
One selectable item of a picker: a **Note**, a **Heading**, a **Task**, a **Tag**, a command and so on. It may take more than one line of the screen. A picker row of one **Row kind** may be named by it: a note row, a task row, a tag row.
_Avoid_: Row (on its own; a **Row** is an item of a **Base view**), line, entry, item, result

**Row kind**:
What a **Picker row** stands for, one of a fixed list such as note, heading, task or tag. Every picker row has exactly one, and it decides which actions apply to the row.
_Avoid_: Row type, type (a **Note type** is a frontmatter value), category (a **Tag category** is a tag prefix)

**Rendered view**:
A read-only picture of a **Note** that the markdown renderer shows in place of the note's text while it is not being edited. It is not the note: a picker or command run from it is about the note it pictures.
_Avoid_: Preview (that is a picker's preview of the focused **Picker row**), render buffer, `[render]`

**Renderer backend**:
The plugin that draws markdown: md-render, which shows a separate rendered buffer outside Insert mode, or render-markdown, which decorates the buffer being edited.
_Avoid_: Renderer

**Decoration**:
A highlight, virtual text or image the vault draws on a **Note**'s own buffer. Seen only while that buffer is on screen, which under md-render means in Insert mode.
_Avoid_: Render, rendering

**Invalidation**:
The signal that notes changed on disk or in a buffer, naming the changed and deleted **Relative paths**. Its opposite is warming, which fills caches while Neovim is idle.
_Avoid_: Refresh

### Code review

**Review**:
Everything the reviewer has recorded about one branch of a repository, kept across restarts and across every round of looking at it. A branch has one review.
_Avoid_: Session (a **Session transcript** is a JSONL file), review session, comment store

**Finished review**:
A **Review** whose work is over: its branch was deleted, or the reviewer finished it, which is offered once the **Parent branch** contains the branch. It is kept, read-only and apart from the reviews of live branches, until the reviewer deletes it; a new branch of the same name starts a new **Review**.
_Avoid_: Archived review, closed review (closing a review only ends a visit)

**Review target**:
What a **Review** is opened on: the changes between two versions of the branch's files, such as its uncommitted changes, one commit, the whole branch since its **Fork point**, or everything since a **Round**. One **Review** is opened on many targets, and a **Review comment** shows in every target that contains its **Anchor** lines.
_Avoid_: Diff, changeset, scope

**Parent branch**:
The branch a reviewed branch was started from. It is found once, when the **Review** is first opened, and kept in the review; the reviewer can change it.
_Avoid_: Base branch (a **Base** is a set of views over notes), upstream, target branch

**Fork point**:
The last commit a branch shares with its **Parent branch**: where it left it, or where it was last rebased onto it. The repository's main branch has neither.
_Avoid_: Base (a **Base** is a set of views over notes), merge base, branch point

**Review comment**:
Text the reviewer attaches to a **Review**: to the whole review, to a file, or to a line or range of lines on either side of a file. The file may be any file of the branch, changed or not, and the comment may be written in the review or in an ordinary buffer.
_Avoid_: Note (a **Note** is a vault file), annotation

**Comment type**:
What a **Review comment** asks of whoever changes the code, one of a fixed three: an issue (this must change), a suggestion (change it if you agree, say so if not) or a question (answer, and change nothing). Every comment has exactly one.
_Avoid_: Kind (a **Row kind** belongs to a picker row), category, label, note (not a type; a **Note** is a vault file)

**Anchor**:
What ties a **Review comment** on lines to code: the lines it was made on, as text, in one version of one file. It follows those lines when the file changes around them. A comment on a file or on the whole review has none.
_Avoid_: Position, location, line number

**Outdated comment**:
A **Review comment** on the new side of a file whose **Anchor** lines were changed or removed in the file as it is now. It is shown at the nearest surviving line wherever the file's current version is on screen, and never dropped. A comment on the old side is never outdated: it is shown only where the old side still has its lines.
_Avoid_: Stale comment, orphaned comment

**Resolved comment**:
A **Review comment** the reviewer has marked as dealt with. It is no longer shown or handed over unless asked for, but it stays in the **Review** and can be reopened. A comment that is not resolved is open; either kind can also be an **Outdated comment**.
_Avoid_: Closed comment, done, deleted (a deleted comment is gone)

**Round**:
One pass over a **Review**'s branch: the **Review comments** written in it, and the state of the whole branch, uncommitted files included, saved each time the review is closed. A new round begins when the branch has changed since the review was last closed; reopening it unchanged continues the round. A **Review** is a sequence of rounds, and every **Review comment** belongs to the round it was written in.
_Avoid_: Iteration, pass, patch set

**Reviewed mark**:
The reviewer's record of having read one version of one file. It shows in every **Review target** whose new side is that version and lapses when the file changes.
_Avoid_: Viewed, checked, done

**Hand-off**:
The open **Review comments** of a **Review** written out for whoever will change the code, an agent or the reviewer: each with its **Comment type**, its file and lines, and the lines themselves quoted. The same text is copied by hand and kept with the review for an agent to read.
_Avoid_: Export, feedback, report

## Flagged ambiguities

- "Line" was used for both a **Record** and a line of text inside a message. A **Record** is always called a record; "line" means a line of text as shown on screen.
- "Assistant turn" was used for the assistant's half of a **Turn**. A **Turn** includes the **Prompt**; the assistant's half is the **Response**.
- "Follow" was used for going from a session to a **Subagent transcript** and back. **Following** means only the view growing with a **Live transcript**; going to another transcript is opening a **Transcript link**.
- "Task" was used for a checkbox item, for a note of type `task` and for a note of type `recurring-task`. A **Task** is always the checkbox item; the notes are a **Task note** and a **Recurring task note**.
- "Status" was used for a **Task**'s checkbox mark and for a **Task note**'s frontmatter field. The mark's meaning is its **Task state**; "status" is only the frontmatter field.
- "Basename" was used for a name with the extension removed. That is a **Note name**; a basename keeps its extension.
- "Journal" was used for a folder of **Daily logs** and for the **Journal entry** note type. The two are always named in full.
- "Backlink" and "inlink" were used for the same thing. **Inlink** is the index's word and **Backlink** the screen's.
- "Properties" was Obsidian's name for **Frontmatter** and also for any value a base reads. **Frontmatter** is the YAML block; a **Property** is any value a **Base view** can read, frontmatter fields among them.
- "Record" is ZenNotes' word for a row of its database and this glossary's word for a line of a JSONL file. A ZenNotes row is a **Database row**, and its note a **Row page**.
- "Row" was used for an item of a **Base view** and for a line of a picker. A **Row** is always the base view's item; the picker's is a **Picker row**.
- "Type" and "kind" were used for what a picker row stands for and for a note's frontmatter `type:`. The first is the **Row kind**, the second the **Note type**. A picker row of kind note says the row is a **Note** and nothing about its **Note type**: a **Task note** listed among **Backlinks** is a row of kind note, not of kind task.
- "Forward link" and "outlink" were used for the same thing. **Outlink** is the index's word and **Forward link** the screen's, as **Inlink** and **Backlink** are.
- "Session" was tuicr's word for a saved review and is this glossary's word in **Session transcript**. A saved review is a **Review**; "session" is only an agent's session.
- "Base" was used for the branch a reviewed branch was started from and is this glossary's word for a set of views over notes. The branch is the **Parent branch**, and the commit it shares with the reviewed branch is the **Fork point**.
- "Note" was review.nvim's word for a comment made outside a diff and for one of its comment types. A **Note** is always a vault file; a comment written anywhere is a **Review comment**, and its **Comment type** is an issue, a suggestion or a question.
- "Export" was used for copying a review's comments out. What is copied is the **Hand-off**, and it is also kept with the **Review**.

## Example dialogue

> **Dev:** How long is this session transcript?
> **Expert:** About 2,300 records, but the conversation is 45 turns. Most records are bookkeeping, or the results of steps.
> **Dev:** So one record is not one turn.
> **Expert:** No. A record makes a contribution: my prompt starts a turn, an assistant record adds text and steps to the response, a tool-result record finishes a step. A bookkeeping record contributes nothing and is only counted.
> **Dev:** And if the harness starts writing a kind of record we have never seen?
> **Expert:** Then it is an unrecognised record, and the transcript view says so where it happened. If the transcript format's version changes, the file is still a session transcript, but of a version that is not understood: there is no transcript view for it, and I get the record preview.
> **Dev:** This step started three subagents. Where is their work?
> **Expert:** In three subagent transcripts. The step has a transcript link to each, and each of them has one back.
> **Dev:** The session is still running. Will I see the next turn?
> **Expert:** It is a live transcript, so the view is following it while it is on screen.

> **Dev:** The agent finished on `feat`. What do I see when I open its review?
> **Expert:** It is the first round, so the review target is the whole branch since its fork point, uncommitted changes included.
> **Dev:** I wrote five review comments, closed it, and the agent has changed the code since.
> **Expert:** Then opening it starts round two, on everything since round one. Each comment followed its anchor: where the lines under it changed it is an outdated comment, which is the agent's answer to check, and where nobody touched them it sits where you left it.
> **Dev:** One fix is right. Do I delete the comment?
> **Expert:** Resolve it. A resolved comment leaves the hand-off and stays in the review; a deleted one is gone.
> **Dev:** And the files I had marked?
> **Expert:** A reviewed mark is for one version of a file, so it lapsed on every file the agent changed and still holds on the rest.
> **Dev:** The branch is merged and deleted. Where did all of this go?
> **Expert:** It is a finished review now: still readable, apart from the live ones, until you delete it.
