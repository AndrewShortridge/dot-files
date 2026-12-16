# A review is shown as a file tree beside one file, side by side, in read-only buffers of its own

The model for the review loop is tuicr, whose first selling point is one continuous diff of every changed file. This module does not copy that layout: a review is a tab with a file tree on the left and one file's diff on the right, old side beside new side. Both sides of every review target are buffers the module fills from a version of the file and keeps read-only, also when the new side is the working tree and the real file's buffer could have been shown instead.

## Considered Options

- **One continuous diff (tuicr).** A review reads a set of changes, not a file, and search, comment jumps and collapsing reviewed files are plain cursor motion in one buffer. Rejected by the owner, who reviews a commit or a branch file by file from the tree and wants the two versions of a file next to each other.
- **The real file's buffer as the new side of a working-tree target (codediff).** The language server works there and the file can be edited in place. Rejected for what the review.nvim trial showed it costs: a real buffer cannot have `c`, `i`, `dd` and `r` mean "comment", so the panes need a read-only mode, an edit mode and two sets of keys; buffer-local review keys follow the buffer into every other window that shows it; and the same review behaves differently on a commit than on the working tree.

## Consequences

- The view is a function of two versions of a file. It is the same for every review target and is tested without a working tree.
- There is one set of keys, bound on the module's buffers only: tuicr's (`c`, `C`, `i`, `dd`, `r`) where they only edit text, which a read-only buffer does not allow anyway.
- No language server is attached inside a review. One key opens the real file at the cursor's line in an ordinary window; hover and go-to-definition are used from there.
- Code is not edited in a review, and nothing in it stages, discards or moves hunks. gitsigns and mini.diff stay the tools for the file being edited.
- There is no single-buffer (inline) layout and no merge-conflict view.
- Syntax colour is not free: the module starts a treesitter parser on its buffers by file type.
