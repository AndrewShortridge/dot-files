# kitty config

A keyboard-first kitty setup: a leader chord driven by the which-key kitten, Workspaces with a Sidebar and Drawers, and a Command palette over everything kitty can do.

## Language

### Pickers

**Picker**:
A floating overlay that filters a list of rows as you type and runs the one you pick. It knows rows, not what they stand for.
_Avoid_: fuzzy finder, fzf picker, launcher

**Picker source**:
What gives one kind of **Picker** its rows and decides what running a row does, and, where it allows it, what deleting one (`ctrl+d`) does.
_Avoid_: delegate, provider, backend

**Command palette**:
The **Picker** whose rows are **Commands**. It replaces kitty's built-in command palette, and has a "go to" **Command** for each other **Picker**.
_Avoid_: kitty command palette (that is kitty's built-in one, which this replaces)

**Window picker**, **Tab picker**, **Workspace picker**:
The **Pickers** whose rows are kitty windows, tabs, or **Workspaces**; running a row goes to it.
_Avoid_: tab/split picker (the fzf script the Window picker replaced)

**Session picker**:
The **Picker** whose rows are this kitty's OS windows, the ksession Sessions not open in it, ssh hosts and project folders; running a row focuses, restores or opens it. In load mode it loads a ksession Session into the current OS window instead.
_Avoid_: session-picker.sh, project loader (the fzf scripts it replaces); a ksession Session is not a **Workspace**

**Workspace**:
A kitty native session living as a named set of tabs in the main OS window (defined in full in `.scratch/workspaces-drawer/PRD.md`). Its name is its identity and is fixed while it is open: there is no rename.
_Avoid_: session, project

**Ad-hoc Workspace**:
A **Workspace** with no **Workspace recipe**. A crash does not lose it, because its **Workspace snapshot** brings it back, but closing it on purpose does, so closing one first offers to save a recipe. The **Sidebar** marks it with `+`.
_Avoid_: unsaved Workspace, temporary Workspace, provisional Workspace

**Workspace recipe**:
A `.kitty-session` file in the workspaces directory whose file stem is a **Workspace** name; opening it opens that **Workspace**.
_Avoid_: session file, saved session (those are ksession's)

**Workspace order**:
The order of the open **Workspaces** of an OS window: the order in which each Workspace's first tab appears in its tab list. It numbers the Workspaces for the jump-to-N keys and the **Sidebar**. Moving a tab with the keys never changes it, dragging one with the mouse may, and a restart brings it back from the **Workspace snapshots**.
_Avoid_: workspace index, workspace position

**Workspace snapshot**:
The automatically kept state of one open **Workspace**, kept apart from its **Workspace recipe** and never written into it. When kitty starts again after an exit, crash or logout, it resumes every Workspace that has a snapshot from that snapshot, even when a recipe exists, in the OS windows the Workspaces were in, with the **Sidebar** back where it was. Opening a Workspace that is not open always starts it fresh from its recipe, never from a snapshot. Closing a Workspace on purpose discards its snapshot, after offering to save a recipe when it has none.
_Avoid_: autosave, session restore, last session

**Main kitty**:
The one kitty process that owns the **Workspace snapshots**: it reopens the Workspaces from them when it starts and keeps them up to date. A Drawer, a kitty started with a session or a program, or a second kitty launched while one is running is not the main kitty, and its Workspaces get no snapshots.
_Avoid_: primary instance, owner kitty; not the main OS window, which is an OS window of a kitty

**Workspace recency**:
The order in which the **Workspaces** were last active, whichever way each switch was made (keys, **Sidebar**, **Workspace picker**), and kept across a restart. "Last Workspace" is the most recent one other than the active one, and the **Workspace picker** ranks Workspaces by it.
_Avoid_: MRU, session history, Workspace frecency (frecency is the **Command palette**'s ranking of **Commands**)

**Workspace repo**:
The git repository of a **Workspace**'s active window, the window kitty focuses on switching to that Workspace. It follows that window from directory to directory, so a Workspace spanning several repositories has one Workspace repo at a time, and a Workspace whose active window is outside any repository, or is running ssh to another host, has none.
_Avoid_: project, Workspace folder, root (a Workspace has no fixed folder)

**Repo status**:
What the **Sidebar** shows of a **Workspace repo**: its branch, or the commit when no branch is checked out; whether it is a linked worktree; any operation in progress (rebase, merge, cherry-pick, revert, bisect); and whether it has uncommitted changes. There is one per Workspace repo, shared by every Workspace whose active window is in that repository.
_Avoid_: git info, git state, VCS status, git glyphs (those are how the Sidebar draws it)

**Lasting tab id**:
The identity a tab of a **Workspace** in the **Main kitty** keeps across a restart, because its **Workspace snapshot** brings it back with the tab. A Tab drawer in the Main kitty belongs to it, not to the kitty process.
_Avoid_: tab id (kitty's own, which a restart changes), tab UUID

**Resumable program**:
A program that a **Workspace snapshot** or **Workspace recipe** starts again, with the same command line, when it reopens its window; a coding agent is started so it resumes its conversation. A window running anything else comes back as a shell in the same directory. The set is the one ksession uses, not a second list.
_Avoid_: allowlist, whitelist, restorable process

### Commands and keys

**Command**:
One thing kitty can be told to do: a kitty action with its arguments, shown with the keys bound to it and a human description.
_Avoid_: action (kitty's term for the bare name without arguments), entry, item

**Chord spec**:
The single source of truth for the **Leader chord**: each key with its kitty action, its human description, and for a prefix its group label.
_Avoid_: keymap, which-key config

**Target window**:
The kitty window a **Picker** was opened over; a picked **Command** runs against it, never against the **Picker** itself.
_Avoid_: active window (while a Picker is open, that is the Picker), parent window

**Leader chord**:
The `ctrl+space` key sequence the which-key kitten drives, one key per level of the **Chord spec**.
_Avoid_: leader key, prefix chord

## Example dialogue

> **Dev:** "Does `split vertical` show up in the Command palette even though kitty only knows it as `launch --location=vsplit`?"
> **Domain expert:** "Yes. It's a Command: the action with its arguments, the Leader chord that runs it, and the description from the Chord spec."
> **Dev:** "So the Window picker is a second binary?"
> **Domain expert:** "No. It's one Picker; the Window picker is just another Picker source feeding it rows."
> **Dev:** "kitty crashed with `scratch-api` open, and it has no recipe. Is it gone?"
> **Domain expert:** "No. It's an Ad-hoc Workspace, but the Main kitty kept its Workspace snapshot, so the restart resumes it with its tabs, its nvim (a Resumable program), and its Tab drawer, which follows the tab's Lasting tab id."
> **Dev:** "And if I `g o` `kitty-config` tomorrow after closing it?"
> **Domain expert:** "Closing it discarded its snapshot, so `g o` starts it fresh from its Workspace recipe. Snapshots resume; recipes start fresh."
