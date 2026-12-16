# The review core uses the Lua standard library only, and every diff runs in a worker thread

The review module has five layers, each with one owner: the engine (C; lines in, line mappings, character ranges and moved blocks out), the core (the line map between two versions, moving an anchor through it, aligning two sides, the hunk list, the review's data and its operations, the hand-off writer), the git layer (the only code that runs `git`, and the only code that reads and writes the stored form), the front end (tabs, windows, buffers, highlights, keys, commands) and the config's own glue (keys, pickers, colours). The core follows the rule the JSON formatter already lives under: the Lua standard library only, no `vim` and no `require` of anything outside the core.

Every diff is computed in a worker thread (`vim.uv.new_work`), whatever its size. codediff computes on the main thread under a 5-second limit, and measured that way the engine froze the editor for 18 ms on a 7,000-line file with 43 changes, 137 ms on the same file against a much older version, 255 ms on 20,000 lines, and 5.4 s on two 5,000-line files with nothing in common. This module diffs more than codediff does: the view, every anchor at the start of a round, and the counts in the file tree.

## Considered Options

- **Diffs on the main thread with a much shorter limit.** Still tens to hundreds of milliseconds of frozen editor per file.
- **The main thread for small inputs and a worker for large ones.** A threshold to tune, and a second path that only large files exercise.
- **A core that may use what a worker thread has (`vim.json`, `vim.mpack`, `vim.uv`).** It needs a list of allowed names that someone has to keep; "no `vim`" is checked by loading the module with `vim` set to nil.
- **Layers by convention.** Nothing would stop the core from growing editor calls.

## Consequences

- A spec loads every core module without the `vim` global. The core does without `vim.split`, `vim.tbl_*` and the like, and a few small helpers exist twice in this repository.
- The core is functions from tables to tables: it is tested without an editor, a repository or a thread, and it runs inside the worker beside the engine.
- The git layer turns the stored form into plain tables and back; the core never sees JSON.
- Every caller of a diff is asynchronous. A request carries a serial number and a result that is no longer wanted is dropped. The view opens with the file text, and the highlights arrive when the diff returns.
- A worker has a Lua state of its own: the function it runs gets everything as arguments, loads the engine and the core by path, never raises, and returns packed strings, never a table.
- A running diff cannot be cancelled, so quitting waits for it. The engine's own time limit is therefore one second for the whole call; a diff that reaches it is shown as it is and marked as cut short. The copied engine does not behave that way yet: its limit starts again at each stage and is measured in processor time of the whole process, so diffs running side by side cut each other short. The owned engine changes both.
- Whatever needs a diff is asynchronous for its callers too. The list of a review's comments and the text of the hand-off are delivered through a callback, because where a comment is now is the result of a diff.
- Several diffs run at once in libuv's thread pool, which is where the time goes when a round starts. That replaces the parallelism OpenMP gave inside one file (ADR 0005).
