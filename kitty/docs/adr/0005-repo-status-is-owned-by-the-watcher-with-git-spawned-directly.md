# Repo status is owned by kitty's watcher, with git run as a directly spawned child

The Sidebar shows each Workspace's Repo status, and the tab bar and the Workspace picker are expected to show it later. kitty's Workspace watcher already owns every Workspace fact and pushes the Sidebar its rows, so it owns the Repo statuses too: one entry per git directory, kept only while a shown row uses it, and only in a kitty that shows a Sidebar. The branch, linked-worktree and operation facts are file reads (`HEAD`, `commondir`, the operation marker files) done inline on kitty's main thread. Dirty needs `git status`, which the watcher starts with `os.posix_spawn`, never kitty's fork (ADR-0003), at most one per repo at a time, and collects from kitty's main-loop timer without ever waiting on it.

The cost is a child-process lifecycle inside kitty's process. It is bounded: `git --no-optional-locks status` never takes the index lock, a check is killed after 2 s and the repo is then re-checked at most once per 30 s, a trigger during a running check reruns it once afterwards, and each child is owned by its Repo status entry, so dropping the entry or quitting kitty kills it. A slow or failing git shows as an unknown dirty state, never as a stalled kitty.

## Considered Options

- **The Sidebar computes the Repo status:** the Sidebar is already its own process, so git would never run inside kitty, but the value would live there, and the tab bar (which runs in kitty) and the Picker would each need it sent back. That is a second owner of Workspace facts.
- **A separate repo-status daemon shared by every reader:** one owner outside kitty, but one more process to start, supervise and restart, for a single reader today.
