# Agent state is derived from kitty's program status records, never owned by the watcher

The tab bar, the Sidebar, the Agent picker and "next waiting agent" all show whether an agent is working, waiting or finished. kitty 0.51.1 already keeps that per window: it parses each program's OSC 7501 report into program status records, ranks them, and clears them itself (transient states at a prompt or a process exit; a finished or failed turn once the window gains focus or takes a key press). It draws its own tab symbol from those records and calls the global watcher on every change, its own clears included. So kitty's records are the only owner. The Workspace watcher keeps one derived table, the most urgent state per window and the time the window entered it, rebuilt from each `on_program_status_change` call. It never holds a state kitty has dropped and never invents one kitty lacks.

## Considered Options

- **A watcher-owned state fed by agent hooks or a user var** (the plan in `docs/reference/zenterm-features-for-kitty.md` section 16, written when kitty was believed to ignore OSC 7501): full control over clearing, but a second owner that can disagree with kitty's own tab symbol, a hook to install per agent, and a parser and clearing rules to keep in step with kitty's.
- **kitty's records plus a watcher-owned overlay for single cases** (a crash shown as a failure, a mark that outlives its window): each overlay is a state kitty does not have, so each brings the two-owner disagreement back for that case.

## Consequences

Accepted as the price of one owner:

- "Seen" is kitty's rule, focus gained or a key pressed in the window, not "on screen". A turn that ends in a visible but unfocused split stays marked until the split is focused.
- An agent that dies mid-turn leaves no mark: kitty drops its `working` record and nothing turns that into a failure.
- Closing a window with an unseen finished turn loses the mark; the tab keeps no residue.
- Nothing is kept across a restart. A Workspace snapshot never stores agent state, and a resumed agent reports again on its next turn.
