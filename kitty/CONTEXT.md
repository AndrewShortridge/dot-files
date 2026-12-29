# kitty config

A keyboard-first kitty setup: a Leader chord with a which-key popup, Workspaces with a Sidebar and Drawers, marks and keys for the coding agents running in them, and a Command palette over everything kitty can do.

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

**Agent picker**:
The **Picker** whose rows are **Agents**, each with its **Agent state** and how long it has been in it, **Waiting agents** first; running a row goes to it.
_Avoid_: agent list, agents panel, Agents section (ZenTerm's sidebar list, which this config does not have)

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

### Agents

**Agent**:
A kitty window whose program reports its own state to kitty, or that runs a coding agent at rest. Any program that reports counts while it reports: a `terraform apply` at its approval prompt is an Agent, and stops being one when it ends. A coding agent, one of the agents among the **Resumable programs**, is an Agent for as long as it runs.
_Avoid_: reporting program, program status (kitty's name for the report, not for the window), AI window

**Agent state**:
What an **Agent** last reported about itself, in kitty's words: `working`; `blocked`, asking you for approval, a reply or a login; `done`, a turn finished; `error`, a turn failed; or `idle`. A coding agent that reports nothing is `idle`. An Agent that reports several things at once has the most urgent of them as its state, in the order blocked, error, done, working, idle.
_Avoid_: program status, attention, status; "finished", "failed" and "waiting" as names of a state (a **Waiting agent** may be in any of three)

**Waiting agent**:
An **Agent** whose **Agent state** is `blocked`, `error` or `done`: the next move is yours.
_Avoid_: unseen agent, agent needing attention, blocked agent (that is one of the three)

**Seen**:
A `done` or `error` **Agent** is seen once its window gains focus or takes a key press; from then on it is no longer a **Waiting agent** and its mark goes. A `blocked` Agent is never answered by being seen: it waits until the agent itself reports something else.
_Avoid_: read, acknowledged, visible, on screen (an Agent in a visible split that has not had focus is not seen)

**Next waiting agent**:
The **Command** that goes to a **Waiting agent** other than the one you are in: `blocked` ones first, then `error` and `done` ones, the longest wait first within each. Pressed again it moves on to the next, and with none left it opens the **Agent picker**.
_Avoid_: next agent, jump to agent, attention key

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
The `ctrl+space` key sequence, one key per level of the **Chord spec**.
_Avoid_: leader key, prefix chord

**Which-key popup**:
The box that lists the next keys of a **Leader chord** with their descriptions, shown as soon as the Leader key is pressed and kept until the chord ends; a chord whose keys all arrive at once ends before it shows.
_Avoid_: which-key kitten, which-key overlay, drawer (a Drawer is a summoned terminal), menu

## Example dialogue

> **Dev:** "Does `split vertical` show up in the Command palette even though kitty only knows it as `launch --location=vsplit`?"
> **Domain expert:** "Yes. It's a Command: the action with its arguments, the Leader chord that runs it, and the description from the Chord spec."
> **Dev:** "So the Window picker is a second binary?"
> **Domain expert:** "No. It's one Picker; the Window picker is just another Picker source feeding it rows."
> **Dev:** "kitty crashed with `scratch-api` open, and it has no recipe. Is it gone?"
> **Domain expert:** "No. It's an Ad-hoc Workspace, but the Main kitty kept its Workspace snapshot, so the restart resumes it with its tabs, its nvim (a Resumable program), and its Tab drawer, which follows the tab's Lasting tab id."
> **Dev:** "And if I `g o` `kitty-config` tomorrow after closing it?"
> **Domain expert:** "Closing it discarded its snapshot, so `g o` starts it fresh from its Workspace recipe. Snapshots resume; recipes start fresh."
> **Dev:** "A `terraform apply` is sitting at its approval prompt in `infra`. Is that an Agent?"
> **Domain expert:** "While it reports, yes. Its Agent state is `blocked`, so it is a Waiting agent: `infra`'s Sidebar row carries the mark, and Next waiting agent goes there before any `done` one."
> **Dev:** "And the omp that finished ten minutes ago, which I glanced at in a split?"
> **Domain expert:** "Still `done` until it is Seen: its window has to gain focus or take a key, and being on screen is not that. The Agent picker lists it as `done 10m`. The terraform is different: looking never answers a `blocked` Agent."
