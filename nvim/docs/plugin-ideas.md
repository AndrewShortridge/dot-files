# Plugin ideas

A running list of Neovim plugins that could be worth building. Add new ideas at
the bottom. When one is picked up, it gets a PRD under `.scratch/<slug>/` and
its entry here links to it.

Status values: `idea`, `exploring`, `in-progress` (link the PRD), `built`,
`dropped` (say why).

---

## Kitty command output to quickfix

- **Status:** idea
- **Added:** 2026-11-24

**Pitch:** From Neovim, take the last command's output from a neighbouring kitty
window, parse it with `errorformat`, and put the errors in the quickfix list or
trouble. Builds keep running in a real terminal, and their errors still end up
in the editor.

**Why it's worth it:**

- Fortran builds (`fortran-build`, Makefiles) and `cargo` print errors in the
  terminal. Today they have to be found by eye.
- kitty already tracks where each command's output begins and ends:
  `shell_integration enabled` (kitty.conf:2381) gives it the OSC 133 prompt
  marks. Copy mode (`kitty/scripts/copy-mode.lua`) uses the same marks for
  `[[` and `]]`.
- Remote control is already on: `allow_remote_control socket-only` and
  `listen_on unix:/tmp/kitty`.

**Prior art:** kitty-scrollback.nvim opens the last command's output in a
buffer but doesn't parse it. No known plugin turns it into quickfix entries.

**Sketch:**

- Get the text with
  `kitty @ get-text --match <window> --extent last_non_empty_output`.
  - Other `--extent` values: `last_cmd_output`, `last_visited_cmd_output`
    (the output at the last `scroll_to_prompt` position) and
    `first_cmd_output_on_screen`.
  - kitty 0.51.1 accepts these `--match` fields: `neighbor:left|right|top|bottom`,
    `recent:1` (the previously active window), `id:N`, `cwd:`, `cmdline:`,
    `var:`.
- Pass the text to `vim.fn.setqflist({}, " ", { lines = ..., efm = ... })`.
- Choose the `errorformat` from the window's `last_reported_cmdline` (a field
  of `kitty @ ls`, e.g. `make` or `cargo build`), or from the project type
  (gfortran/ifx, cargo/rustc, gcc, pytest, luacheck).
- Commands and keymaps:
  - `:KittyQf [neighbor|recent|pick]` to choose the window;
  - a variant that adds to the existing list (`setqflist` with action `a`);
  - an optional watch mode that refreshes the list when the window's command
    finishes.

**Open questions:**

- Finding the socket: `listen_on unix:/tmp/kitty` really creates
  `/tmp/kitty-<pid>`. Inside kitty, `$KITTY_LISTEN_ON` gives the path. Inside
  tmux that variable may be stale or missing, so the plugin needs a fallback.
- tmux panes: kitty sees the whole tmux client as one window, so the OSC 133
  extents don't cover a single pane. tmux needs
  `tmux capture-pane -p -S - -t <pane>` plus its own way to find the start of
  the last command.
- Watch mode: the plugin needs to know when a command finishes. Options are a
  kitty watcher (ksession already installs one), or polling `kitty @ ls` for
  the `last_cmd_exit_status` field.
- gfortran writes the location and the message on separate lines, with a
  caret line between them. Its `errorformat` will need `%A`/`%C`/`%Z`
  continuation patterns and fixture tests.

## gprof + MPI call-site profile in the gutter, per rank

- **Status:** idea
- **Added:** 2026-11-24

**Pitch:** Build with `-pg`, run under a PMPI interposer, and show where the
time went inside the source buffers. Computation comes from gprof: a
percentage and seconds per line as virtual text, a coloured sign column, and
the top functions in quickfix. Waiting comes from the interposer: each
`CALL MPI_*` line shows per-rank wait time and bytes moved. A rank table shows
compute + MPI ≈ wall, so idle or overloaded ranks stand out.

**Why it's worth it:**

- On clusters `perf` is often restricted. gprof works without privileges and
  ships with the gfortran/binutils already in conda.
- QCGD measurement on 2026-11-24 (method and full results in
  `~/Desktop/QCGD-Code/profiling/README.md`; gfortran -O2
  `-pg`, 110,592-atom Cu slab, piston shock as in the production `md.input`,
  4 ranks, 500 steps):
  - `nblist_mpi_` took 50.5% of the time, `f_eam_` 39.6% and `eam_density_`
    7.6%. Everything else was under 1%.
  - The call graph shows `Nord5` calling `NbList_MPI` every step (2,000 calls
    for 2,000 rank-steps). `RLIST = RM` (`SetInit.f90:138`) has no skin, so
    the list has to be rebuilt every step.
  - The hottest lines were `NbList-MPI.f90:106` (`IF (ABS(DX).LT.Rij)`, 9.8%),
    `f-eam.f90:66` (the pair-energy table lookup, 9.1%) and
    `NbList-MPI.f90:128` (`j = link(j)`, 7.8%).
  - All 4 ranks were within 1% of each other.
  - The production `log.out` shows 100 of the 200 ranks starting with 0 atoms
    (`nznodes = 2`, and the slab sits in one half of z). Per-rank view would
    make that visible immediately.
- Combined gprof + MPI measurement, same day (interposer source
  `~/Desktop/QCGD-Code/profiling/mpiprof.c`, LD_PRELOADed; second case
  with `nxnodes=2, nynodes=1, nznodes=2` and the slab in the lower z half, so
  ranks 2 and 3 hold 0 atoms, like production):
  - Balanced case: wall 92.7 s per rank, gprof about 87 s, MPI 2.3–4.8 s.
  - Empty ranks: wall 155 s, 1.7× slower on the same 4 cores.
    - The busy ranks show gprof 150 s and MPI 0.9–3.9 s.
    - The empty ranks show gprof 0.7 s and MPI 153.8 s:
      `MPI_Recv` at `Share-EAM.f90:75` (90 s each, the electron-density halo
      exchange inside `F_EAM`) and `MPI_Barrier` at `Main.f90:263` (60 s
      each, after `Nord5`).
  - gprof alone shows the empty ranks as nearly empty files; the interposer
    shows them waiting. Together, compute + MPI comes to 97–100% of wall on
    every rank.

**Prior art:**

- `perfanno.nvim` annotates from `perf` and LuaJIT profiles. It doesn't read
  gprof, knows nothing of Fortran, and doesn't merge ranks.
- Other tools for the MPI side:
  - mpiP (LLNL, BSD, 3.6 released 2026-10): the MPI layer of choice; see the
    sketch.
  - Score-P with Cube/Scalasca: full call-path profiles that include MPI, plus
    traces for Vampir. It replaces gprof rather than adding to it.
  - HPCToolkit: sampling, no recompilation needed.
  - Intel APS/VTune: in the cluster's oneAPI 2024.2.1. It is aimed at Intel
    MPI, and the build uses `openmpi/5.0.5-ics`.
  - Intel Trace Analyzer and Collector: discontinued after 2022.3.

**Sketch:**

- Build: add `-pg` to compile and link flags (and `-g` for line data).
- Run with `GMON_OUT_PREFIX=gmon.out` so each rank writes `gmon.out.<pid>`.
- `gprof -s exe gmon.out.*` merges the ranks into `gmon.sum`.
- Read three outputs:
  - `gprof -b -p` for the flat profile;
  - `gprof -b -q` for the call graph;
  - `gprof -b -l -p` for per-line data. Several addresses map to one line,
    so sum them per `file:line`.
- MPI side: use mpiP, not a hand-written interposer. It covers every MPI
  call, including nonblocking ones and `MPI_Wait`. It records call paths
  (`-k`) and per-rank Count/Max/Mean/Min, COV across ranks, sent bytes and
  histograms, and `MPI_Pcontrol` can limit profiling to part of the run.
  The plugin parses three sections of the text report: `MPI Time` (per-rank
  AppTime/MPITime), `Callsites` and `Callsite Time statistics`.
- mpiP setup, as tested on 2026-11-24 with Open MPI 5.0.10 and gfortran 14:
  - `--disable-mpi-partitioned`: its `MPI_Pready_list` prototype conflicts
    with Open MPI 5's `mpi.h`.
  - configure silently built without source lookup (`bfd_openr in -lbfd...
    no`): the static `libbfd.a` needs `-lsframe -liberty -lz -lzstd` after
    `-lbfd`. The generated link line puts them before it, so the library had
    to be relinked by hand. Without BFD every call site is `[unknown]`.
  - Run each rank as `setarch x86_64 -R ./exe` (ASLR off). Otherwise the same
    call site gets a different address on each rank, and mpiP reports it once
    per rank with COV 0.00, which breaks its cross-rank view.
  - `MPIP="-k 3"` gives `share_eam_ (Share-EAM.f90:75) ← f_eam_ (f-eam.f90:9)
    ← forces_ (Forces.f90:33)`, with ranks 2 and 3 at 43.5% of run time in
    that `MPI_Recv`.
  - Still to do: build it with the cluster's `openmpi/5.0.5-ics` and `mpiifx`
    (or find a Spack/module copy).
- The hand-written interposer (`~/Desktop/QCGD-Code/profiling/mpiprof.c`) worked and
  reported received bytes, which mpiP doesn't. It covered 5 calls and only
  the immediate caller, so keep it only as a fallback where mpiP won't build.
- Display: see **Rendering**.

**Rendering** (from a survey of plugin sources on 2026-11-24; the "Borrowed
from" column names the files to read):

There are two surfaces: marks in the Fortran buffers, and a report window
with its own filetype. Bitmaps are optional, only for runs of more than
about 60 ranks.

```
 NbList-MPI.f90           NbList_MPI 50.5% self · 2,004 calls · gprof merged
  106 │ IF (ABS(DX).LT.Rij) THEN   ░░▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓   ~9.8%  34.4s
 Share-EAM.f90
 ● 74 │ CALL MPI_RECV(rmsgbuf,msgrecv,MPI_DOUBLE_PRECISION, &   ▁▁██ 90 s max · r2 r3
   75 │      nbres(nb),52+nb,MPI_COMM_WORLD,status,info)
      ┌ MPI_Recv ← f_eam_ f-eam.f90:9 ← forces_ Forces.f90:33   (cursor line only)
      │ rank  wait    share of wall
      │  2    90.1 s  58%   0 atoms
      │  3    90.1 s  58%   0 atoms
      └ 0, 1  0.0 s

 qcgd-profile   [H]ome [R]anks [M]atrix [T]ree
 r0 ████████████████████████████████▏   0.6% MPI
 r2 ▏▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓  99.2% MPI
 ▾ nord5_ 99.0%  ├ nblist_mpi_ 50.5%  └ forces_ 47.4% › f_eam_ 39.6% › share_eam_ → MPI
```

| Piece | Data | Mechanism | Borrowed from |
|---|---|---|---|
| Line heat | gprof per line | `nvim_buf_set_extmark` with `line_hl_group` from a ~16-step blended gradient, plus `virt_text_pos='right_align'` for the % | snacks `profiler/ui.lua` (blend shades), perfanno `util.lua` (`make_bg_highlights`) |
| Function totals | gprof per function | winbar, or `virt_lines_above` on the `SUBROUTINE` line | perfanno (finds the enclosing function), codelens |
| MPI call-site badge | mpiP per site × rank | a sign (`●`, coloured by max/median across ranks) plus a `virt_text_pos='eol'` sparkline `▁▂▃▄▅▆▇█` | neotest `consumers/status.lua` (sign + eol text together) |
| Expanded rank table | mpiP per site × rank | `virt_lines` on the cursor line only; one reused extmark id, debounced `CursorMoved`, cleared on `InsertEnter`/`BufLeave` and skipped on `foldclosed` | gitsigns `current_line_blame.lua`, tiny-inline-diagnostic `renderer.lua` |
| Report window | everything | scratch buffer, filetype `qcgd-profile`, winbar panel tabs, `foldmethod=manual`, a row → `file:line` table for `<CR>`, `CursorMoved` preview float | trouble v3 `view/render.lua`, `jsonl/` view, `vault/sidebar.lua`, overseer sidebar |
| Rank bars | compute / MPI / unaccounted per rank | `virt_text_win_col` segments, one highlight group per segment type | lazy.nvim `view/render.lua` `M:progressbar` |
| Call tree | gprof `-q` merged with mpiP's 3-frame stacks | folded tree, % right-aligned; mpiP sites hang under the gprof node they were called from | litee-calltree, trouble's indent tree |
| Drill-down | call graph | fzf-lua `fzf_exec` where `ctrl-h`/`ctrl-l` reload the list with callers/callees; builtin previewer marks the line | perfanno's telescope extension |
| Bitmap heatmap (optional) | rank × site | indexed PNG written in Lua (uncompressed DEFLATE blocks, `PLTE` LUT), placed as kitty Unicode-placeholder cells in `virt_lines` | `utils/md_render_math_kitty.lua`, snacks `image/placement.lua` |

Rules:

- **Text by default.** A one-line Braille sparkline covers all 200 ranks.
  Rank bars are one line per rank, worst first, with the balanced middle
  folded into one row. The bitmap is an opt-in view.
- **Bucket ranks by their max, not their mean**, so one slow rank among 25
  still shows.
- **A fixed set of about 16 highlight groups**, never one per rank. Each new
  group costs a redraw of every window (`md_render_math_kitty.lua:70`, about
  8 ms in the full config).
- **Parse, compute percentiles and bucket once per profile load**, never per
  cursor move.
- **Anchor MPI marks on the line where the `CALL` starts.** For a call
  continued with `&`, mpiP and `addr2line` give the last line of the
  statement: `Share-EAM.f90:75` is the `CALL MPI_RECV` that starts on line
  74. Walk back over the continuation lines.
- **Mark per-line gprof numbers `~`** (they are approximate under `-O2`).
  Function totals and the call tree are the reliable numbers.

Build order:

1. Report window: rank bars and the top MPI sites. These alone show the
   empty-rank problem.
2. `CALL MPI_*` badges with the cursor-line table.
3. gprof line heat.
4. Call tree and fzf-lua drill-down.
5. Bitmap heatmap.

**Open questions:**

- gprof does not sample shared libraries, so time inside `MPI_*` comes only
  from mpiP. Anything outside both (I/O, system calls, other libraries) shows
  up only as unaccounted wall time.
- Line attribution under `-O2` is approximate: loads are charged to
  neighbouring lines. Default to function level and offer lines as a toggle.
- Matching rank to file: `gmon.out.<pid>` carries a pid, not a rank. Map it
  through `OMPI_COMM_WORLD_RANK` (e.g. a wrapper that sets the prefix per rank).
- The production build uses `mpiifx`. Intel supports `-p`, but check that its
  gmon output reads with GNU gprof.

## MPI rank debugger

- **Status:** idea
- **Added:** 2026-11-24

**Pitch:** Debug one rank out of many. Launch every rank under `gdbserver`,
pick a rank from a picker to attach nvim-dap to it, and send breakpoints to
all ranks.

**Why it's worth it:** `plugins/dap/dap.lua` (around line 230) already has a
gdb attach configuration commented "e.g. one MPI rank", but it attaches to one
process picked by hand.

**Sketch:**

- `mpirun -n N` starts each rank under `gdbserver :<base+rank>`, holding it
  until attach.
- An fzf-lua picker lists rank, pid and port.
- One DAP session per attached rank, plus a "broadcast breakpoint" command.
- At an `MPI_*` collective call site, virtual text shows which ranks are
  stopped there, for diagnosing hangs.

**Prior art:** generic "pick a pid and attach" recipes for nvim-dap. VS Code
MPI extensions use the same gdbserver trick.

**Open questions:** nvim-dap is built around one session at a time. Holding
ranks before attach without a race is also unsolved.

## OpenMP data-sharing checker

- **Status:** idea
- **Added:** 2026-11-24

**Pitch:** Static diagnostics for `!$OMP PARALLEL` regions: any scalar
assigned inside the region that is not `PRIVATE`, `SHARED`, `REDUCTION` or
declared locally. These default to shared, so they are probable races.

**Why it's worth it:** `fortran/openmp.lua` already supplies the sentinel and
directive predicates. `scan.lua` and `lsp_callhierarchy.lua` already track
nesting depth, so they can find where a region ends. `unused.lua` and
`diag.lua` already turn findings into tagged `vim.diagnostic` entries.

**Also flag:**

- loop indices that are not private;
- shared allocatable arrays written by each thread;
- unnamed `CRITICAL` sections.

**Prior art:** LLOV and similar race detectors work on LLVM IR. They are
research tools, not editor integrations.

**Open questions:** COMMON and MODULE variables referenced inside a region
need cross-file scope resolution (the same problem `ftnchek.lua` solves) to
avoid false positives.

## COMMON block atlas

- **Status:** idea
- **Added:** 2026-11-24

**Pitch:** A picker that lines up one COMMON block's members across every file
that declares it, with type and order mismatches highlighted. Plus a
project-wide list of blocks and the files that touch each.

**Why it's worth it:** `fortran/ftnchek.lua` already parses ftnchek's
COMMON-mismatch findings into `{header, details[]}` with `path`, `lnum` and
`col`. Today they only appear as flat diagnostics.

**Prior art:** none found.

**Effort:** S. It is UI work (fzf-lua and `fzf_look`) on data that already
exists.

## Checkpoint refs per agent turn

- **Status:** idea
- **Added:** 2026-11-26

**Pitch:** Every turn of a coding agent becomes a git ref. A picker lists the
turns with their prompt and diffstat; from it, diff any turn against another or
against now, review it in CodeDiff, or restore the whole tree or one file. It
works for any agent (Claude Code, opencode, omp) and catches changes made by
shell commands too.

**Why it's worth it:**

- Claude Code's `/rewind` only restores edits made through its own file
  tools; a file only a Bash command changed (`sed -i`, `mv`, `rm`) is not
  tracked
  ([docs](https://code.claude.com/docs/en/checkpointing#bash-command-changes-not-tracked)).
  A git snapshot of the worktree has no such gap.
- The viewers already exist: CodeDiff opens on a picked commit
  (`<leader>gV`), and `:Gitsigns change_base <ref>` draws the gutter against
  any ref.
- It is the base that **Agent context: your edits sent as a diff** (below)
  is built on.

**Prior art:**

- CodeCompanion code reviews snapshot the worktree to
  `refs/worktree/codecompanion/baseline` through a private index, so staged
  changes are never touched; one baseline per review round, not per turn
  ([docs](https://codecompanion.olimorris.dev/usage/code-review)).
- vibing.nvim takes a git tree snapshot per turn for its own chat.
- Desktop ACP clients (Volt, Capsule) and Cursor have per-turn checkpoints.
  Nothing found for an external CLI agent in Neovim.

**Sketch:**

```
 Agent turns · claude 7f3a                  preview: turn 3 → turn 4
 > 4  14:22  "move ghost-cell unpack into halo.f90"  3 files  +41 −18
   3  14:15  "fix MPI tag mismatch"                  1 file    +2  −2
   2  14:09  "add pack_face helper"                  2 files  +60  −5
   1  14:01  baseline (before the first prompt)
 <CR> review in CodeDiff   <C-r> restore all   <C-f> restore this file   <C-x> delete
```

- Snapshot without touching the user's index:
  ```sh
  GIT_INDEX_FILE=.git/agent.index git add -A   # untracked included, .gitignore honoured
  tree=$(GIT_INDEX_FILE=.git/agent.index git write-tree)
  commit=$(git commit-tree "$tree" -p "$prev" -m "$prompt_text")
  git update-ref "refs/worktree/agent/$session/$n" "$commit"
  ```
  `refs/worktree/` is per git worktree, so agents in separate worktrees never
  share turns.
- Triggers: a hook script on Claude Code's `UserPromptSubmit` (before the
  turn) and `Stop` (after it); opencode's event stream; a manual key for
  anything else. The script does the snapshotting, so it works with Neovim
  closed; Neovim only lists, diffs and restores.
- Skip the commit when the tree equals the previous snapshot's.
- Restore: `git restore --source=<ref> --worktree -- <paths>`, delete files
  added since the ref (`git diff --name-only --diff-filter=A <ref>`), then
  `:checktime`.
- Picker: fzf-lua over `git for-each-ref refs/worktree/agent/<session>`, the
  prompt from the commit message, preview `git diff <prev> <ref>` through
  delta.

**Open questions:**

- omp's trigger: which hook or extension point runs before and after a turn.
- Restoring files does not rewind the agent's conversation; it still believes
  its edits exist. Either tell it in the next prompt or pair the restore with
  the agent's own conversation rewind.
- Pruning: refs keep their objects alive. Delete sessions older than N days,
  or on branch merge.
- Large untracked outputs (simulation dumps not in `.gitignore`) would be
  snapshotted every turn. Needs a size cap or an exclude list.

## Agent context: your edits sent as a diff

- **Status:** idea
- **Added:** 2026-11-26
- **Depends on:** Checkpoint refs per agent turn

**Pitch:** When you edit files between two agent turns, the next prompt
carries exactly those edits as a unified diff, so the agent works on the code
as it is now and you don't have to describe what you changed.

**Why it's worth it:**

- Fixing or redirecting an agent by editing its output by hand is the
  fastest correction, but the agent only finds out if it happens to re-read
  the file.
- With per-turn checkpoints the diff is free: the `Stop` snapshot of the last
  turn against the working tree at the next prompt is precisely what changed
  since the agent stopped.

**Prior art:** magenta.nvim
(`node/server/src/supervisors/file-supervisor.ts`). Each tracked file keeps
the content the agent last saw. Before each request: a file never sent goes in
whole, an unchanged one adds nothing, a changed one (by the user, a formatter,
anything) is appended as a unified diff with 2 lines of context under "These
files are part of your context… (+3/−1)". The earlier full copy is never
rewritten. That is also why it keeps Anthropic's prompt cache hitting: the
cache covers the start of the prompt, and anything rewritten early
invalidates everything after it, so an append-only history keeps the prefix
byte-identical. It places one `cache_control` marker on the last block
(`providers/anthropic-cache.ts`). Claude Code appears to tell the model when a
file it read was changed outside it [INFERENCE: seen in use, not in its docs];
that covers files it read, not files you changed that it never opened.

**Sketch:**

- At `UserPromptSubmit`, after taking that turn's snapshot: `git diff
  <last Stop snapshot> <new snapshot>`. That is your edits only, since the
  agent was idle in between.
- Return it as hook context (Claude Code adds `UserPromptSubmit` hook output
  to the prompt), headed "The user edited these files since your last turn".
- Cap the size; above it, send the file list and diffstat and let the agent
  read what it needs.
- Drop files the agent never touched or read in this session, so unrelated
  work in the repo does not leak in (the session's snapshots list the files
  the agent changed; reads need the transcript).
- The cache half of magenta's trick only matters for a harness Neovim builds
  requests for itself (magenta, CodeCompanion's API mode). CLI agents own
  their prompt; a hook can only append, which is already cache-friendly.

**Open questions:**

- Formatter-on-save noise: conform rewrites whole files. Diff against the
  formatted text the agent wrote, or filter whitespace-only hunks.
- omp: whether an extension can add context before a turn (same question as
  the checkpoint triggers).

## Code maps

- **Status:** idea
- **Added:** 2026-11-26

**Pitch:** Ask a flow question ("how does a halo exchange get from the time
loop to `MPI_Sendrecv`?") and get a short, ordered tree of steps, each a place
in the code with a one-line note, that jumps to its code. Saved to disk, kept
anchored to symbols, and usable as agent context.

**Why it's worth it:**

- Reading an unfamiliar flow (or an agent's change to one) is jumping between
  `gd`, `gr` and grep while holding the order in your head.
- `fortran/lsp_callhierarchy.lua` already serves
  `callHierarchy/outgoingCalls` for Fortran, and clangd and rust-analyzer
  serve it for C and Rust, so the skeleton of a map can be computed rather
  than invented by a model.

**Prior art:**

- Windsurf/Devin Codemaps
  ([docs](https://docs.devin.ai/desktop/codemaps.md)): an agent explores and
  writes a hierarchical map, every node jumps to its file and function,
  suggested topics come from recent navigation, a map can be @-mentioned to
  the agent.
- CodeTour+ (<https://github.com/trcoffman/codetour>): linear tours with a
  Neovim player, re-anchored through git history. guide.nvim and explain.nvim
  are linear tours too.
- callgraph.nvim exports LSP call hierarchies to Graphviz: a graph, not a
  narrative.

**Sketch:**

```
 Codemap: halo exchange per timestep        .codemaps/halo-exchange.json
 ▾ 1 time loop advances one step          src/main.f90   run_simulation
   ▾ 2 faces packed into send buffers     src/halo.f90   pack_halo
       3 x and y faces copied separately  src/halo.f90   pack_face
   ▾ 4 neighbours exchanged               src/halo.f90   exchange_halo
       5 one MPI_Sendrecv per direction   src/halo.f90   exchange_halo:142
     6 ghost cells unpacked               src/halo.f90   unpack_halo     ⚠ not found
 <CR> jump   K preview   zo/zc fold   m diagram   y yank as prompt   r regenerate
```

- Format: `{title, question, nodes:[{id, parent, label, note, path, symbol}],
  edges:[{from, to, kind}]}` in `.codemaps/<slug>.json`.
- Generation, two modes:
  - from the call hierarchy: start at a symbol, walk `outgoingCalls` to a
    depth, then a model only orders, prunes and annotates the nodes (cheap,
    nothing invented);
  - from a question: a skill tells the CLI agent to explore and write the
    JSON.
- Anchoring: nodes store a symbol, not a line. On open each is resolved again
  with Tree-sitter or `documentSymbol`; one that no longer resolves gets ⚠.
- Views: a tree buffer (extmarks, folds, `<CR>` jumps, `K` preview float)
  and a Mermaid block of the edges drawn by snacks.image or md-render.
- As context: the JSON is short; `y` yanks it as a prompt.

**Open questions:**

- The Mermaid view needs `mmdc`; not checked whether it is installed.
- A map from a question is only as right as the agent's exploration. ⚠
  catches maps gone stale, not maps wrong from the start.
- Fortran function calls inside expressions: `lsp_callhierarchy.lua` keeps a
  `NAME(` candidate only when the project defines a procedure `NAME` (trap 1
  in its header), so they are in the hierarchy; an array named like a project
  procedure would be counted as a call.

## Function lifecycle view

- **Status:** exploring
- **Added:** 2026-11-26
- **Related:** Code maps (same tree view, built from incoming calls instead
  of an agent's exploration)

**Pitch:** Put the cursor in a function, or on one line of it, and see every
path from an entry point down to it (the incoming call hierarchy walked to
the roots, reversed, merged into a tree), each call site labelled with its
loop, condition, branch arm, parallel region or period. Answers *when* and
*how often* it runs. Generic across languages: language adapters, optional
capability packs (MPI, OpenMP, GPU, threads/async, Neovim callbacks) switched
per language, build scope and run profiles for live/dead paths, profiler
overlays.

**Full design:** [`function-lifecycle-view.md`](function-lifecycle-view.md):
example UIs on QCGD and Lua, the generic architecture and config, measured
call sources per language, Tree-sitter context queries, packs, build scope
and run profiles, what the Fortran engine needs first, build order, and the
research notes it came from.
