# Code review is one module with no plugin dependencies and one native library, the diff engine

Code review in this config ran on three plugins: review.nvim (3,732 lines) on top of codediff.nvim (23,235 lines of Lua, 7,894 of C) and nui.nvim, with two binaries downloaded from GitHub releases (the diff library and a 3 MB file watcher). review.nvim reached into codediff's internals through version shims, and the config carried about 950 lines of adapters around both. Code review is now the config's own module. It requires no plugin, and its only native artifact is the diff engine: a copy of codediff's C port of VSCode's diff computer, owned and edited here, which gives character-level ranges and moved blocks.

The engine is compiled on the machine, on first use, by one `cc` call, into Neovim's data directory under a file name that carries a hash of its C sources. OpenMP and utf8proc are removed from it: OpenMP made `libgomp` a second native dependency and bought 16 to 30 ms on real inputs (18 ms against 34 ms on a 7,000-line file, 255 against 276 on 20,000 lines), and utf8proc's 18,700 vendored lines were used through one function that decodes a UTF-8 character.

## Considered Options

- **A better review plugin on top of codediff.nvim.** Rejected: it keeps 23,000 lines that are not owned and are reached through internals that change between releases.
- **Neovim's built-in diff (`vim.text.diff`) and no native library.** Rejected: it gives line hunks only, with no character-level ranges and no moved blocks.
- **The module in a repository of its own.** It would make the boundary checkable by running its specs with nothing else on the runtime path. Rejected by the owner: the code is to end up in this repository, so it starts here.
- **A build script run by hand, or the compiled library committed.** Both allow a library that does not match its sources; a hash in the file name does not.

## Consequences

- A spec fails when anything in the module requires a plugin or another module of this config. The pickers that list commits, branches, reviews and comments are fzf-lua code outside the module, which hands them plain rows and takes actions.
- A C compiler must exist where the engine is first built, and the container image, which is read-only at run time, compiles it while it is baked. When the compile fails the review does not open and the compiler's message is shown; there is no fallback engine.
- A git worktree whose C sources differ gets its own library, and one whose sources are the same shares the existing one.
- The watcher binary has no successor. An open review refreshes when its tab is entered, when Neovim regains focus, after Neovim writes a file, and on a key.
- codediff.nvim, the review.nvim trial and their adapters are removed once the module covers what is used of them: the review tab, the file tree and the commit lists. Merge conflicts are left to lazygit; the three-pane conflict view is not rebuilt.
- The engine's sources keep the attribution to codediff.nvim and to VSCode, both MIT. A fix made upstream is ported by hand.
