# Code review: the order of implementation

The code review module is specified by 49 PRDs under `.scratch/review-NN-*/`. This document gives the order to build them in. The vocabulary is the "Code review" section of `CONTEXT.md`, and the decisions behind the PRDs are `docs/adr/0005` to `0009`.

The only fixed constraint is the `Depends on:` line at the top of each PRD. Everything in this document is worked out from those 49 lines: when one of them changes, this document must be brought in line with it.

## The rule

- A PRD can be started when every PRD on its `Depends on:` line is finished.
- PRD 01 depends on nothing and is first. PRD 49 depends on all others and is last.
- Between those two, the dependencies leave a lot of freedom. The order below is one valid order, chosen so that the parts that are costly to change come early and so that each milestone leaves something that can be used.
- codediff.nvim and the review.nvim trial stay installed until PRD 49, so there is a working review tool at every point.

## The order, one PRD at a time

Ten milestones, 49 steps. Inside a milestone the PRDs are in the order to build them. Tick a PRD when it is finished.

### Milestone 1: The first slice

- [ ] Step 1. PRD [01](../.scratch/review-01-first-slice-uncommitted-changes-one-comment-saved-in-git/PRD.md): First slice: a review of the uncommitted changes, one comment, saved in git (needs nothing)

After this milestone: `:CodeReview` opens the review of the current branch on its uncommitted changes, shows one file side by side, takes one comment and saves it in git, where `git show` reads the hand-off.

### Milestone 2: Foundations that are costly to change later

- [ ] Step 2. PRD [02](../.scratch/review-02-the-engine-is-an-owned-copy-without-openmp-and-utf8proc/PRD.md): The engine is an owned copy, without OpenMP and utf8proc (needs 01)
- [ ] Step 3. PRD [04](../.scratch/review-04-diff-requests-many-at-once-stale-results-dropped-one-second-limit/PRD.md): Diff requests: many at once, stale results dropped, a one-second limit (needs 01)
- [ ] Step 4. PRD [37](../.scratch/review-37-a-review-that-cannot-be-read-or-written-says-so/PRD.md): A review that cannot be read or written says so (needs 01)

After this milestone: The engine is this repository's own code with one one-second deadline, any number of diffs can be asked for at once, and a stored review carries a format version that is checked before it is opened. All three touch things every later PRD sits on: the C, the diff requests and the stored form.

### Milestone 3: A diff view worth reading

- [ ] Step 5. PRD [11](../.scratch/review-11-added-deleted-renamed-binary-and-untracked-files/PRD.md): Added, deleted, renamed, binary and untracked files (needs 01)
- [ ] Step 6. PRD [12](../.scratch/review-12-the-file-tree-directories-status-and-counts/PRD.md): The file tree: directories, status and counts (needs 11)
- [ ] Step 7. PRD [13](../.scratch/review-13-moving-between-files/PRD.md): Moving between files (needs 12)
- [ ] Step 8. PRD [07](../.scratch/review-07-unchanged-regions-are-folded/PRD.md): Unchanged regions are folded (needs 01)
- [ ] Step 9. PRD [09](../.scratch/review-09-stepping-through-hunks/PRD.md): Stepping through hunks (needs 07)
- [ ] Step 10. PRD [05](../.scratch/review-05-character-level-changes-inside-changed-lines/PRD.md): Character-level changes inside changed lines (needs 01)
- [ ] Step 11. PRD [06](../.scratch/review-06-moved-blocks-are-shown-as-moved/PRD.md): Moved blocks are shown as moved (needs 05)
- [ ] Step 12. PRD [08](../.scratch/review-08-syntax-colour-in-both-panes/PRD.md): Syntax colour in both panes (needs 01)
- [ ] Step 13. PRD [10](../.scratch/review-10-opening-the-real-file-at-the-cursor/PRD.md): Opening the real file at the cursor (needs 01)

After this milestone: Every kind of changed file has a view, the files are a tree with counts, unchanged regions are folded, hunks and files are stepped through, changed characters and moved blocks are marked, the code is coloured, and one key opens the real file. From here the module shows what codediff's review tab shows.

### Milestone 4: Comments

- [ ] Step 14. PRD [21](../.scratch/review-21-the-comment-box-and-the-three-comment-types/PRD.md): The comment box and the three comment types (needs 01)
- [ ] Step 15. PRD [25](../.scratch/review-25-comments-drawn-in-the-diff-and-stepped-through/PRD.md): Comments drawn in the diff and stepped through (needs 21)
- [ ] Step 16. PRD [22](../.scratch/review-22-editing-and-deleting-a-comment/PRD.md): Editing and deleting a comment (needs 21)
- [ ] Step 17. PRD [23](../.scratch/review-23-comments-on-a-range-of-lines-and-on-the-old-side/PRD.md): Comments on a range of lines and on the old side (needs 21)
- [ ] Step 18. PRD [24](../.scratch/review-24-comments-on-a-file-and-on-the-whole-review/PRD.md): Comments on a file and on the whole review (needs 21)
- [ ] Step 19. PRD [26](../.scratch/review-26-comments-follow-their-lines/PRD.md): Comments follow their lines (needs 04, 25)
- [ ] Step 20. PRD [27](../.scratch/review-27-outdated-comments/PRD.md): Outdated comments (needs 26)
- [ ] Step 21. PRD [28](../.scratch/review-28-resolving-and-reopening-comments/PRD.md): Resolving and reopening comments (needs 25)
- [ ] Step 22. PRD [29](../.scratch/review-29-comments-on-files-that-did-not-change/PRD.md): Comments on files that did not change (needs 26)

After this milestone: Comments have their three types and their finished look, can be edited and deleted, sit on ranges, on the old side, on a file or on the whole review, follow their lines when the code changes, become outdated when their lines change, can be resolved, and can sit on files that did not change.

### Milestone 5: Review targets

- [ ] Step 23. PRD [14](../.scratch/review-14-the-parent-branch-is-found-once-and-kept/PRD.md): The parent branch is found once and kept (needs 01)
- [ ] Step 24. PRD [15](../.scratch/review-15-the-whole-branch-as-a-review-target/PRD.md): The whole branch as a review target (needs 14)
- [ ] Step 25. PRD [16](../.scratch/review-16-one-commit-or-a-range-of-commits-as-a-review-target/PRD.md): One commit or a range of commits as a review target (needs 01)
- [ ] Step 26. PRD [20](../.scratch/review-20-checkouts-without-a-branch-and-branches-without-a-parent/PRD.md): Checkouts without a branch and branches without a parent (needs 14)
- [ ] Step 27. PRD [17](../.scratch/review-17-staged-and-unstaged-changes-shown-apart/PRD.md): Staged and unstaged changes shown apart (needs 12)
- [ ] Step 28. PRD [18](../.scratch/review-18-the-review-target-is-named-on-screen-and-stepped-with-one-key/PRD.md): The review target is named on screen and stepped with one key (needs 15, 16)
- [ ] Step 29. PRD [19](../.scratch/review-19-reviewing-another-branch-or-worktree-from-here/PRD.md): Reviewing another branch or worktree from here (needs 15)

After this milestone: The parent branch is found and kept, and a review can be opened on the whole branch, on one commit or a range, on staged and unstaged changes apart, and on another branch or worktree. The target is named on screen and stepped with one key.

### Milestone 6: Rounds

- [ ] Step 30. PRD [32](../.scratch/review-32-rounds-the-branch-state-is-saved-when-a-review-is-closed/PRD.md): Rounds: the branch state is saved when a review is closed (needs 01)
- [ ] Step 31. PRD [33](../.scratch/review-33-everything-since-a-round-and-what-a-review-opens-on/PRD.md): Everything since a round, and what a review opens on (needs 15, 18, 32)
- [ ] Step 32. PRD [34](../.scratch/review-34-a-comments-original-state-and-its-fix/PRD.md): A comment's original state and its fix (needs 28, 32)
- [ ] Step 33. PRD [35](../.scratch/review-35-reviewed-marks/PRD.md): Reviewed marks (needs 13)

After this milestone: Closing a review saves the branch state, a changed branch starts a new round that opens on everything since the last one, a comment's original state and its fix can be shown, and files carry reviewed marks.

### Milestone 7: Handing over and finding comments

- [ ] Step 34. PRD [36](../.scratch/review-36-the-hand-off/PRD.md): The hand-off (needs 23, 24, 27, 28)
- [ ] Step 35. PRD [31](../.scratch/review-31-comment-rows-and-jumping-to-a-comment/PRD.md): Comment rows and jumping to a comment (needs 27, 28)
- [ ] Step 36. PRD [30](../.scratch/review-30-comments-from-ordinary-buffers/PRD.md): Comments from ordinary buffers (needs 26)

After this milestone: The hand-off has its full form and is copied with one key, comments are listed as rows and jumped to, and comments can be written from ordinary buffers. From here the module does everything the review.nvim trial does.

### Milestone 8: A review's life, and staying current

- [ ] Step 37. PRD [38](../.scratch/review-38-listing-reviews-and-resuming-one/PRD.md): Listing reviews and resuming one (needs 19, 32)
- [ ] Step 38. PRD [39](../.scratch/review-39-finishing-a-review/PRD.md): Finishing a review (needs 38)
- [ ] Step 39. PRD [40](../.scratch/review-40-deleting-finished-reviews/PRD.md): Deleting finished reviews (needs 39)
- [ ] Step 40. PRD [41](../.scratch/review-41-an-open-review-refreshes-at-known-moments/PRD.md): An open review refreshes at known moments (needs 26, 35)
- [ ] Step 41. PRD [42](../.scratch/review-42-the-keys-of-a-review-on-one-key/PRD.md): The keys of a review on one key (needs 01)

After this milestone: Reviews are listed and resumed, finished and deleted; an open review refreshes at the four known moments; `g?` lists the keys.

### Milestone 9: The config's side

- [ ] Step 42. PRD [43](../.scratch/review-43-the-review-in-the-config-keys-group-colours-and-loading/PRD.md): The review in the config: keys group, colours and loading (needs 01)
- [ ] Step 43. PRD [44](../.scratch/review-44-picking-a-commit-or-a-range-of-commits/PRD.md): Picking a commit or a range of commits (needs 16, 43)
- [ ] Step 44. PRD [45](../.scratch/review-45-picking-from-a-files-history/PRD.md): Picking from a file's history (needs 44)
- [ ] Step 45. PRD [46](../.scratch/review-46-picking-a-branch-or-worktree-to-review/PRD.md): Picking a branch or worktree to review (needs 19, 43)
- [ ] Step 46. PRD [47](../.scratch/review-47-picking-a-review-live-or-finished/PRD.md): Picking a review, live or finished (needs 40, 43)
- [ ] Step 47. PRD [48](../.scratch/review-48-picking-a-comment/PRD.md): Picking a comment (needs 31, 43)
- [ ] Step 48. PRD [03](../.scratch/review-03-the-engine-is-compiled-for-the-container-and-reports-its-own-health/PRD.md): The engine is compiled for the container and reports its own health (needs 01)

After this milestone: The module loads on first use from the config's own keys under `<leader>gr`, wears the picker look, and has its five fzf-lua pickers. The container image carries a compiled engine and `:checkhealth` reports on it.

### Milestone 10: Cutover

- [ ] Step 49. PRD [49](../.scratch/review-49-codediff-nvim-and-the-trial-are-removed/PRD.md): codediff.nvim and the review.nvim trial are removed (needs all others)

After this milestone: codediff.nvim, its adapters and the review.nvim trial are removed, and `<leader>gv`, `<leader>gV`, `<leader>gw`, `<leader>gt` and `<leader>gT` open the module.

### Why this order

- **Milestone 2 comes before anything is built on the first slice.** PRD 02 and PRD 04 change the engine's C and the way diffs are requested; PRD 37 fixes how a stored review is checked. Later PRDs write data and request diffs, so these are cheapest to change now.
- **The view comes before comments, and comments before review targets.** A comment is placed in the view, and what makes a comment show in several targets (PRD 26) needs the finished drawing of comments (PRD 25) and the diff requests (PRD 04).
- **Rounds come after targets** because the target a later round opens on (PRD 33) needs the whole-branch target (PRD 15) and the stepping of targets (PRD 18).
- **The config's side is late on purpose.** Until milestone 9 the module is used through `:CodeReview` and its own keys inside the review. PRD 43 (loading, the `<leader>gr` group, colours) needs only PRD 01 and blocks nothing before the pickers, so it can be pulled forward to any point when the keys are wanted sooner. PRD 03 (the container image and `:checkhealth`) is the same: it must be finished before the next container image is built from a config that uses the module.
- **PRD 42 (the key list) can be done at any time after PRD 01.** It reads whatever keys exist, so doing it late means writing its spec once.

## What can be built at the same time

When several PRDs are worked on at once, for example by agents in separate git worktrees, the dependencies give nine waves. Every PRD in a wave can start once the waves before it are finished.

| Wave | PRDs | Count |
|---|---|---|
| 1 | [01](../.scratch/review-01-first-slice-uncommitted-changes-one-comment-saved-in-git/PRD.md) | 1 |
| 2 | [02](../.scratch/review-02-the-engine-is-an-owned-copy-without-openmp-and-utf8proc/PRD.md), [03](../.scratch/review-03-the-engine-is-compiled-for-the-container-and-reports-its-own-health/PRD.md), [04](../.scratch/review-04-diff-requests-many-at-once-stale-results-dropped-one-second-limit/PRD.md), [05](../.scratch/review-05-character-level-changes-inside-changed-lines/PRD.md), [07](../.scratch/review-07-unchanged-regions-are-folded/PRD.md), [08](../.scratch/review-08-syntax-colour-in-both-panes/PRD.md), [10](../.scratch/review-10-opening-the-real-file-at-the-cursor/PRD.md), [11](../.scratch/review-11-added-deleted-renamed-binary-and-untracked-files/PRD.md), [14](../.scratch/review-14-the-parent-branch-is-found-once-and-kept/PRD.md), [16](../.scratch/review-16-one-commit-or-a-range-of-commits-as-a-review-target/PRD.md), [21](../.scratch/review-21-the-comment-box-and-the-three-comment-types/PRD.md), [32](../.scratch/review-32-rounds-the-branch-state-is-saved-when-a-review-is-closed/PRD.md), [37](../.scratch/review-37-a-review-that-cannot-be-read-or-written-says-so/PRD.md), [42](../.scratch/review-42-the-keys-of-a-review-on-one-key/PRD.md), [43](../.scratch/review-43-the-review-in-the-config-keys-group-colours-and-loading/PRD.md) | 15 |
| 3 | [06](../.scratch/review-06-moved-blocks-are-shown-as-moved/PRD.md), [09](../.scratch/review-09-stepping-through-hunks/PRD.md), [12](../.scratch/review-12-the-file-tree-directories-status-and-counts/PRD.md), [15](../.scratch/review-15-the-whole-branch-as-a-review-target/PRD.md), [20](../.scratch/review-20-checkouts-without-a-branch-and-branches-without-a-parent/PRD.md), [22](../.scratch/review-22-editing-and-deleting-a-comment/PRD.md), [23](../.scratch/review-23-comments-on-a-range-of-lines-and-on-the-old-side/PRD.md), [24](../.scratch/review-24-comments-on-a-file-and-on-the-whole-review/PRD.md), [25](../.scratch/review-25-comments-drawn-in-the-diff-and-stepped-through/PRD.md), [44](../.scratch/review-44-picking-a-commit-or-a-range-of-commits/PRD.md) | 10 |
| 4 | [13](../.scratch/review-13-moving-between-files/PRD.md), [17](../.scratch/review-17-staged-and-unstaged-changes-shown-apart/PRD.md), [18](../.scratch/review-18-the-review-target-is-named-on-screen-and-stepped-with-one-key/PRD.md), [19](../.scratch/review-19-reviewing-another-branch-or-worktree-from-here/PRD.md), [26](../.scratch/review-26-comments-follow-their-lines/PRD.md), [28](../.scratch/review-28-resolving-and-reopening-comments/PRD.md), [45](../.scratch/review-45-picking-from-a-files-history/PRD.md) | 7 |
| 5 | [27](../.scratch/review-27-outdated-comments/PRD.md), [29](../.scratch/review-29-comments-on-files-that-did-not-change/PRD.md), [30](../.scratch/review-30-comments-from-ordinary-buffers/PRD.md), [33](../.scratch/review-33-everything-since-a-round-and-what-a-review-opens-on/PRD.md), [34](../.scratch/review-34-a-comments-original-state-and-its-fix/PRD.md), [35](../.scratch/review-35-reviewed-marks/PRD.md), [38](../.scratch/review-38-listing-reviews-and-resuming-one/PRD.md), [46](../.scratch/review-46-picking-a-branch-or-worktree-to-review/PRD.md) | 8 |
| 6 | [31](../.scratch/review-31-comment-rows-and-jumping-to-a-comment/PRD.md), [36](../.scratch/review-36-the-hand-off/PRD.md), [39](../.scratch/review-39-finishing-a-review/PRD.md), [41](../.scratch/review-41-an-open-review-refreshes-at-known-moments/PRD.md) | 4 |
| 7 | [40](../.scratch/review-40-deleting-finished-reviews/PRD.md), [48](../.scratch/review-48-picking-a-comment/PRD.md) | 2 |
| 8 | [47](../.scratch/review-47-picking-a-review-live-or-finished/PRD.md) | 1 |
| 9 | [49](../.scratch/review-49-codediff-nvim-and-the-trial-are-removed/PRD.md) | 1 |

Two PRDs of one wave do not depend on each other, but they can still change the same module. The PRDs fall into seven tracks by the modules they mostly change. This grouping is a judgement from the PRDs' scopes, not something the dependency lines state. Inside a track, build one PRD at a time; across tracks, work can run side by side where the waves allow it.

| Track | PRDs | Mostly changes |
|---|---|---|
| Engine and diff requests | 02, 03, 04 | the C sources, `engine_library`, `diff_request` |
| Diff view | 05, 06, 07, 08, 09, 10, 11 | `diff_view`, `alignment`, `hunks` |
| File tree and marks | 12, 13, 17, 35 | `file_tree` |
| Review targets | 14, 15, 16, 18, 19, 20, 33 | `targets`, `git`, `review_tab` |
| Comments | 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 34, 36 | `comment_box`, `comment_marks`, `anchor`, `review_data`, `handoff` |
| Stored reviews and their life | 32, 37, 38, 39, 40, 41, 42 | `store`, `review_data`, `review_tab`, `keys` |
| The config's side | 43, 44, 45, 46, 47, 48 | the review pickers, keys and colours, outside the module |

## The longest chain

The longest chain of dependencies before the cutover has 8 PRDs: 01 → 14 → 15 → 19 → 38 → 39 → 40 → 47. However many PRDs are built at once, the work cannot finish in fewer steps than this chain has, plus PRD 49.

That chain runs through the review targets and a review's life: the parent branch, the whole branch, another branch's review, the list of reviews, finishing, deleting, and the reviews picker. When the aim is the shortest route to the end with several PRDs in work at once, PRD 14 is the one to start right after PRD 01.

The chain through the comments is one PRD shorter: 01 → 21 → 25 → 26 → 27 → 31 → 48. PRD 26 (comments follow their lines) sits in the middle of it and also needs PRD 04, which is not on it, so PRD 21, PRD 25 and PRD 04 are the ones to finish early on that side.

## Every PRD: what it needs and what it unblocks

"Unblocks" lists the PRDs that name this one on their `Depends on:` line. PRD 49 needs all others and is left out of that column.

| PRD | Title | Needs | Unblocks |
|---|---|---|---|
| [01](../.scratch/review-01-first-slice-uncommitted-changes-one-comment-saved-in-git/PRD.md) | First slice: a review of the uncommitted changes, one comment, saved in git | none | 02, 03, 04, 05, 07, 08, 10, 11, 14, 16, 21, 32, 37, 42, 43 |
| [02](../.scratch/review-02-the-engine-is-an-owned-copy-without-openmp-and-utf8proc/PRD.md) | The engine is an owned copy, without OpenMP and utf8proc | 01 | none |
| [03](../.scratch/review-03-the-engine-is-compiled-for-the-container-and-reports-its-own-health/PRD.md) | The engine is compiled for the container and reports its own health | 01 | none |
| [04](../.scratch/review-04-diff-requests-many-at-once-stale-results-dropped-one-second-limit/PRD.md) | Diff requests: many at once, stale results dropped, a one-second limit | 01 | 26 |
| [05](../.scratch/review-05-character-level-changes-inside-changed-lines/PRD.md) | Character-level changes inside changed lines | 01 | 06 |
| [06](../.scratch/review-06-moved-blocks-are-shown-as-moved/PRD.md) | Moved blocks are shown as moved | 05 | none |
| [07](../.scratch/review-07-unchanged-regions-are-folded/PRD.md) | Unchanged regions are folded | 01 | 09 |
| [08](../.scratch/review-08-syntax-colour-in-both-panes/PRD.md) | Syntax colour in both panes | 01 | none |
| [09](../.scratch/review-09-stepping-through-hunks/PRD.md) | Stepping through hunks | 07 | none |
| [10](../.scratch/review-10-opening-the-real-file-at-the-cursor/PRD.md) | Opening the real file at the cursor | 01 | none |
| [11](../.scratch/review-11-added-deleted-renamed-binary-and-untracked-files/PRD.md) | Added, deleted, renamed, binary and untracked files | 01 | 12 |
| [12](../.scratch/review-12-the-file-tree-directories-status-and-counts/PRD.md) | The file tree: directories, status and counts | 11 | 13, 17 |
| [13](../.scratch/review-13-moving-between-files/PRD.md) | Moving between files | 12 | 35 |
| [14](../.scratch/review-14-the-parent-branch-is-found-once-and-kept/PRD.md) | The parent branch is found once and kept | 01 | 15, 20 |
| [15](../.scratch/review-15-the-whole-branch-as-a-review-target/PRD.md) | The whole branch as a review target | 14 | 18, 19, 33 |
| [16](../.scratch/review-16-one-commit-or-a-range-of-commits-as-a-review-target/PRD.md) | One commit or a range of commits as a review target | 01 | 18, 44 |
| [17](../.scratch/review-17-staged-and-unstaged-changes-shown-apart/PRD.md) | Staged and unstaged changes shown apart | 12 | none |
| [18](../.scratch/review-18-the-review-target-is-named-on-screen-and-stepped-with-one-key/PRD.md) | The review target is named on screen and stepped with one key | 15, 16 | 33 |
| [19](../.scratch/review-19-reviewing-another-branch-or-worktree-from-here/PRD.md) | Reviewing another branch or worktree from here | 15 | 38, 46 |
| [20](../.scratch/review-20-checkouts-without-a-branch-and-branches-without-a-parent/PRD.md) | Checkouts without a branch and branches without a parent | 14 | none |
| [21](../.scratch/review-21-the-comment-box-and-the-three-comment-types/PRD.md) | The comment box and the three comment types | 01 | 22, 23, 24, 25 |
| [22](../.scratch/review-22-editing-and-deleting-a-comment/PRD.md) | Editing and deleting a comment | 21 | none |
| [23](../.scratch/review-23-comments-on-a-range-of-lines-and-on-the-old-side/PRD.md) | Comments on a range of lines and on the old side | 21 | 36 |
| [24](../.scratch/review-24-comments-on-a-file-and-on-the-whole-review/PRD.md) | Comments on a file and on the whole review | 21 | 36 |
| [25](../.scratch/review-25-comments-drawn-in-the-diff-and-stepped-through/PRD.md) | Comments drawn in the diff and stepped through | 21 | 26, 28 |
| [26](../.scratch/review-26-comments-follow-their-lines/PRD.md) | Comments follow their lines | 04, 25 | 27, 29, 30, 41 |
| [27](../.scratch/review-27-outdated-comments/PRD.md) | Outdated comments | 26 | 31, 36 |
| [28](../.scratch/review-28-resolving-and-reopening-comments/PRD.md) | Resolving and reopening comments | 25 | 31, 34, 36 |
| [29](../.scratch/review-29-comments-on-files-that-did-not-change/PRD.md) | Comments on files that did not change | 26 | none |
| [30](../.scratch/review-30-comments-from-ordinary-buffers/PRD.md) | Comments from ordinary buffers | 26 | none |
| [31](../.scratch/review-31-comment-rows-and-jumping-to-a-comment/PRD.md) | Comment rows and jumping to a comment | 27, 28 | 48 |
| [32](../.scratch/review-32-rounds-the-branch-state-is-saved-when-a-review-is-closed/PRD.md) | Rounds: the branch state is saved when a review is closed | 01 | 33, 34, 38 |
| [33](../.scratch/review-33-everything-since-a-round-and-what-a-review-opens-on/PRD.md) | Everything since a round, and what a review opens on | 15, 18, 32 | none |
| [34](../.scratch/review-34-a-comments-original-state-and-its-fix/PRD.md) | A comment's original state and its fix | 28, 32 | none |
| [35](../.scratch/review-35-reviewed-marks/PRD.md) | Reviewed marks | 13 | 41 |
| [36](../.scratch/review-36-the-hand-off/PRD.md) | The hand-off | 23, 24, 27, 28 | none |
| [37](../.scratch/review-37-a-review-that-cannot-be-read-or-written-says-so/PRD.md) | A review that cannot be read or written says so | 01 | none |
| [38](../.scratch/review-38-listing-reviews-and-resuming-one/PRD.md) | Listing reviews and resuming one | 19, 32 | 39 |
| [39](../.scratch/review-39-finishing-a-review/PRD.md) | Finishing a review | 38 | 40 |
| [40](../.scratch/review-40-deleting-finished-reviews/PRD.md) | Deleting finished reviews | 39 | 47 |
| [41](../.scratch/review-41-an-open-review-refreshes-at-known-moments/PRD.md) | An open review refreshes at known moments | 26, 35 | none |
| [42](../.scratch/review-42-the-keys-of-a-review-on-one-key/PRD.md) | The keys of a review on one key | 01 | none |
| [43](../.scratch/review-43-the-review-in-the-config-keys-group-colours-and-loading/PRD.md) | The review in the config: keys group, colours and loading | 01 | 44, 46, 47, 48 |
| [44](../.scratch/review-44-picking-a-commit-or-a-range-of-commits/PRD.md) | Picking a commit or a range of commits | 16, 43 | 45 |
| [45](../.scratch/review-45-picking-from-a-files-history/PRD.md) | Picking from a file's history | 44 | none |
| [46](../.scratch/review-46-picking-a-branch-or-worktree-to-review/PRD.md) | Picking a branch or worktree to review | 19, 43 | none |
| [47](../.scratch/review-47-picking-a-review-live-or-finished/PRD.md) | Picking a review, live or finished | 40, 43 | none |
| [48](../.scratch/review-48-picking-a-comment/PRD.md) | Picking a comment | 31, 43 | none |
| [49](../.scratch/review-49-codediff-nvim-and-the-trial-are-removed/PRD.md) | codediff.nvim and the review.nvim trial are removed | all others | none |
