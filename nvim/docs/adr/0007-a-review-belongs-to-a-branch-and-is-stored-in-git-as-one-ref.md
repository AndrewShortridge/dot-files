# A review belongs to a branch and is stored in git as one ref pointing at a tree

The owner works in many local branches and git worktrees, reviews each over several rounds, and merges it afterwards. A review is therefore everything recorded about one branch of a repository, and a review target (the uncommitted changes, one commit, the whole branch since its fork point, everything since a round) is only what the review is opened on. A review comment shows in every target that contains its lines.

The review is stored in the repository itself: `refs/review/heads/<branch>` points at a git tree that holds the review's data, the hand-off, the file versions git would otherwise lose, and the branch state saved at each round. Saving writes a new tree and moves the ref. The branch a reviewed branch was started from, its parent branch, is found once (the branch's first reflog entry, then its upstream, then the local branch it has diverged from least, then a prompt) and kept in the review, because git does not record it.

Checked in a scratch repository: a ref that points at a tree does not appear in `git log --all`, `git branch -a` or `git tag`; `git gc --prune=now` keeps everything the tree references; a default `git push` does not send it; `git update-ref <ref> <new> <old>` refuses to move it when `<old>` is stale; and after the ref is deleted `git gc` reclaims the objects.

## Considered Options

- **One saved review per review target (tuicr).** Comments written on an agent's uncommitted work are not in the review of the commit that work became.
- **One store per repository in Neovim's data directory (review.nvim).** Comments from every branch and worktree show in every review.
- **A plain file in the git directory.** Shared by worktrees, but the saved versions and states would still need refs to survive `git gc`, which makes two stores to keep in step.
- **A ref that points at a commit.** It would give the data a history and show in `git log --all`.

## Consequences

- The module writes objects and refs into the repository. `git for-each-ref` lists the refs and `git push --mirror` would send them. They are never pushed or fetched unless named.
- All worktrees of a repository share its reviews, and two worktrees never share one, because a branch is checked out in at most one of them.
- An agent reads a review with plain git from any worktree, for example `git show refs/review/heads/<branch>:handoff.md`. No separate tool or polling is needed.
- A write names the tree it replaces. A refused write is read again and reported, never forced.
- The data has no history: an earlier wording of a comment, or a deleted comment, is gone.
- The stored data carries a format version, and a review with a version the module does not know is not opened.
- A review whose branch was deleted, or that the reviewer finished, is moved under `refs/review/finished/` and kept until it is deleted by hand, so a new branch of the same name starts a new review. The module never infers "merged" by itself: it only offers to finish a review once the parent branch contains the branch, because a squash merge or a rebase cannot be seen.
- A checkout with no branch is reviewed under the commit it sits on. The repository's main branch has no parent branch and no fork point, so its review opens on the uncommitted changes.
- A broken review cannot be repaired in an editor; it is git objects.
- The tree keeps every file version a comment names, committed or not. A commit can be amended or rebased away, so its versions are among those git would lose.
