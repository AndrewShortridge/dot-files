# Review comments are anchored to content, and the whole branch state is saved per round

The central case is: the reviewer comments on code, an agent or the reviewer rewrites it, and the review is opened again to check each comment against the fix. A comment on lines therefore carries an anchor: the version of the file it was made on, as a git blob id, and the text of its lines. When the file has changed, that version is diffed against the current one. A comment on untouched lines moves with them; a comment whose lines were changed or removed is an outdated comment, shown at the nearest surviving line and never dropped. A version git would lose, such as an unstaged file an agent then overwrites, is written as a git object and kept alive by the review's tree (ADR 0007).

A review is a sequence of rounds. Each time a review in which something was recorded is closed, the state of the whole branch is saved as a git tree, uncommitted and untracked files included and ignored files left out. When the review is next opened and the branch differs from that state, a new round begins; when it does not, the round continues. "Everything since round N" is a review target, and the first round opens on the whole branch while every later round opens on everything since the last one. A comment is open or resolved: resolving keeps it in the review and takes it out of the diff and the hand-off, and it records the version it was resolved on, so the fix can be shown later as it was.

The state is saved without touching the checkout: a copy of the index, `git add -A` into the copy, `git write-tree`. In a scratch repository this captured a modified file, a staged file and an untracked file, left out an ignored directory, and left the real index and `git status` unchanged.

## Considered Options

- **Comments keyed by path, side and line number (tuicr).** After a rewrite they sit on unrelated lines.
- **Comments cleared when they are handed over (review.nvim).** The second round starts empty, and no fix can be checked against the comment that asked for it.
- **Finding a comment again by searching for its text.** No saved versions, but repeated lines (`end`, `}`, `return nil`) are ambiguous. The text is still kept in the comment: an outdated comment must show what it was written about, and it is what is left if a saved version is missing.
- **Saved versions per commented file only.** Changes an agent made in files nobody commented on could not be shown as "what changed since I reviewed".
- **A round ended by an explicit hand-off.** The state would be missing whenever the key was not pressed: when the reviewer fixes the comments themselves, or an agent reads them from git.
- **Reviewed marks on hunks or on lines.** A hunk is not a stable thing (the same change is one hunk in one target and two in another), and marks on lines would be a second anchoring system. A reviewed mark is for one version of one file and lapses when the file changes; what is new since then is the since-a-round target.

## Consequences

- Moving an anchor is a second caller of the diff engine, not new machinery.
- A comment can be attached to any line of any file of the branch, changed or not, because an anchor never depended on the file being in a diff.
- "Outdated" is a fact about an anchor, not a state: open and resolved comments can both be outdated. Under a changed line it is the sign that the comment was probably addressed; an anchor nobody touched is the sign that it was not.
- Opening and closing a review each cost one `git add` pass over the changed files, the work `git status` does.
- Code changed while a review is open stays in the current round; the saved state is whatever the branch holds when the review is closed.
- The hand-off quotes each comment's lines, because line numbers go wrong while the comments are being addressed.
- Only a comment on the new side can be outdated, and it is judged against the file as it is now, not against the review target on screen. A comment on the old side is anchored to lines that were removed; it is drawn only where the old side still has them.
- An outdated comment is drawn only in a pane that shows the file's current version. A target on an older commit never had the code the comment ended up beside, so the comment is not drawn there; it stays in the comment list and in the hand-off.
- Lines that only moved carry their comment along, so the diffs made for anchors ask the engine for moved blocks.
- Quitting Neovim gives all open reviews two seconds in total to save their branch state. A state that could not be saved in that time is not saved, and the next open judges the round by the last state that was.
