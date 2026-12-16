# Function lifecycle view

- **Status:** exploring
- **Added:** 2026-11-26
- **Listed in:** `docs/plugin-ideas.md` ("Function lifecycle view")
- **Related:** "Code maps" in `docs/plugin-ideas.md` (same tree view, built
  from an agent's exploration instead of incoming calls)

Everything known about this idea is in this file. The first part is the
design as decided; the appendices are the research notes it was built from,
kept verbatim as the investigating agents wrote them on 2026-11-26. Where an
appendix disagrees with the first part, the first part wins; the
disagreements are listed in §11. Line numbers into the config and into QCGD
were true on 2026-11-26 and will drift.

Contents:

1. Pitch
2. Why it's worth it
3. Prior art
4. Example UIs (QCGD and a Lua example)
5. Generic design: core, language adapters, packs
6. Call sources per language
7. Call-site context labels
8. Capability packs
9. Build scope and liveness
10. Configuration, keymaps, views, checkhealth
11. Disagreements between the research notes, resolved
12. What the Fortran engine needs first
13. Build order
14. Open questions and risks
15. Found along the way (outside the plugin)

Appendices (research notes, verbatim):

- A. Architecture and configuration
- B. Call sources (measured)
- C. Call-site context: queries, walk algorithm, prototype `walk.lua`
- D. Capability packs
- E. Build scope and liveness
- F. QCGD call graph (the data behind the example UIs)
- G. QCGD: the Fortran engine probed
- H. QCGD: run phases, production flags, profile numbers

---

## 1. Pitch

Put the cursor in a function, or on one line of it, and see every path from
an entry point down to it: the incoming call hierarchy walked to the roots
(`PROGRAM`, `main`, a test, an event), reversed, and merged into one tree read
top-down. Each call site is labelled with its surroundings: the enclosing
loop and its bounds, the `IF`/`ELSE IF` condition (with the negated earlier
arms), the `SELECT CASE`/`switch`/`match` arm, a parallel region, a rank test,
a period such as `MOD(ISTEP, N)`. It answers *when* and *how often* a function
runs, not only who calls it. With the run's input values it marks which paths
are live; with a profile it adds call counts and time. No model is involved.

It works for any language with a call source (a language server's call
hierarchy, its references, or Tree-sitter plus ripgrep), and optional
capability packs (MPI, OpenMP, GPU offload, threads/async, Neovim callbacks)
add the edges, entry points and labels a plain call hierarchy misses.

## 2. Why it's worth it

- `gai` (fzf-lua) and Trouble's `lsp_incoming_calls` both show one level of
  callers (checked in their sources).
- The data and the speed exist. The in-process Fortran engine
  (`lua/andrew/fortran/lsp_callhierarchy.lua`) answers the first
  `incomingCalls` in 26-91 ms (index build) and later ones in about 0.2-0.35 ms;
  a whole walk to the roots takes 6-16 ms on QCGD. rust-analyzer walks a whole
  Rust project in 200 ms, clangd answers a level in about 1 ms.
- The answer is not obvious from a call graph. On QCGD, TEMPER has 11 paths of
  which 3 are live under the production `md.input`, and SHARE_EAM's 3 paths
  differ only in a `KBOUND` branch at `Forces.f90:28-33`.
- The same labels help outside HPC: in this config most Lua is callbacks
  (198 keymaps, 168 user commands, 135 `vim.schedule`, 117 autocmds,
  28 lazy `config` functions across 352 files), and a callback's real root
  is the event that fires it.

## 3. Prior art

Recursive caller trees exist; all are rooted at the function and expand
outward to callers. None reverses them into paths from an entry point, labels
call sites with their loops and conditions, or evaluates guards:

- lspsaga `:Lspsaga incoming_calls` (expandable float);
- litee-calltree.nvim (stale, about 4 years old);
- marcomayer/calltree.nvim, telescope-hierarchy.nvim;
- caller.nvim (ripgrep plus Tree-sitter, no language server);
- callgraph.nvim (exports LSP call hierarchies to Graphviz).

Patterns borrowed for the architecture (aerial, conform, nvim-lint, neotest,
overseer, trouble v3, nvim-dap, lazy.nvim, nvim-treesitter-context) are listed
with file:line in Appendix A §1.

## 4. Example UIs

Real QCGD data (`~/Desktop/QCGD-Code`, Fortran + MPI), gathered 2026-11-26.
Production `md.input`: KPOT=9, KBOUND=0, LGOT=0, NWRITE=1000, NWriteType=2,
LRVE=1, KDEF=10 (piston), NSTEP=100000; a restart from step 24000, so ISTEP
runs 24001-124000. Profile numbers are from the 4-rank, 500-step test in
`~/Desktop/QCGD-Code/profiling/README.md` (110,592 atoms), not from the
production run; production call counts are derived from the flags. The data
behind each UI is in Appendices F-H.

### 4.1 Hover in a function (cursor anywhere in `SHARE_EAM`)

```
╭─ SHARE_EAM · lifecycle ──────────────────────── md.input: KPOT=9 KBOUND=0 ─╮
│ every step · once per rank · 100,000 calls (ISTEP 24001‥124000)            │
│                                                                            │
│ ● MD ─▶ NORD5 ─▶ Forces ─▶ F_EAM ─▶ SHARE_EAM                       live   │
│   Main.f90:262   Nord5.f90:65   Forces.f90:33   f-eam.f90:9                │
│ ○ … Forces ─▶ F_EAM_br ─▶ SHARE_EAM          KBOUND=2         not taken    │
│ ○ … Forces ─▶ F_EAM_br_test ─▶ SHARE_EAM     KBOUND=11        not taken    │
│   hidden: F_EAM_b (F-EAM-b.f90:14) not built                               │
│                                                                            │
│ runs after  EAM_Density (f-eam.f90:7)                                      │
│ runs before the force loop outer_loop (f-eam.f90:11)                       │
│ profile: 0.07% CPU · empty ranks wait ~90 s at Share-EAM.f90:75            │
╰────────────────────────────────────────────────────────────────────────────╯
```

The three paths only differ at `Forces.f90:28-33`, where KBOUND picks one
force routine; comparing those guards with `md.input` turns "3 paths" into
"1 live". `F-EAM-b.f90` is not in the Makefile; without build scope it would
show as a fourth caller.

### 4.2 Hover on one line (cursor on the `MPI_RECV` at `Share-EAM.f90:74`)

```
╭─ Share-EAM.f90:74  CALL MPI_RECV(rmsgbuf, …) ──────── in SHARE_EAM (per step) ─╮
│ neigh3: DO nbb = 1,26                       :13   up to 26× per call           │
│   IF (mypid.NE.nbpid(nb))                   :61   skipped for the self-neighbour│
│     ELSE of IF (MOD(nodecheck,2).EQ.0)      :72   odd ranks receive first      │
│ empty-rank test (2×1×2 grid), share of run time:                               │
│   r0 —   r1 0.03%   r2 43.5%   r3 43.5%   ← ranks 2, 3 hold 0 atoms            │
│ waiting on: the neighbours' NbList_MPI + EAM_Density [INFERENCE]               │
╰────────────────────────────────────────────────────────────────────────────────╯
```

The function's lifecycle sits above this line; the context inside the
function narrows it. The last row is an inference: the empty ranks' 90 s : 60 s
wait split matches NbList_MPI + EAM_Density against F_EAM compute (0.595 vs
0.602). The context walk prototype (Appendix C §7) produces exactly the three
context rows from the source.

### 4.3 Panel for a function with many callers (`TEMPER`)

```
 Lifecycle  TEMPER  Temper.f90:7         11 paths · 3 live      [a] all  [l] live only
 ▾ PROGRAM MD                                                     Main.f90:19
   ▾ setup
       ○ SetTTM ▸ Solid ▸ Symmetry ▸ TEMPER         :226  IF (LGOT.EQ.2)              off
   ▾ main_loop  DO ISTEP = 24001‥124000                           :258
     ● Collect ▸ TEMPER                  every 50   :337  MOD(ISTEP,NEPRT)       2,000×
     ● SwriteRVE ▸ Symmetry ▸ TEMPER     every 1000 :352  MOD(ISTEP,1000)∧LRVE∧LGOT=0  100×
     ● SwriteRVE ▸ Symmetry ▸ TEMPER     every 1000 :388  MOD(ISTEP,NWRITE)∧LRVE  100×
     ▸ ○ 6 direct calls (thermostat / barostat)     :276‥327  KFLAG=0, LFLAG=0         off
     ○ Solid ▸ Symmetry ▸ TEMPER         every NTST :343  IF (LGOT.EQ.2)              off
 ⚠ Liquid.f90:13 calls TEMPER with 3 arguments (it takes 5); Liquid itself is never called
 <CR> jump to call site   K show the guard chain   za fold   gp profile overlay
```

Folding mutually exclusive call sites into one row takes the tree from 21
nodes to 9. The two SwriteRVE rows are two call sites in the same output step;
gprof agrees (8 calls = 4 ranks × 2).

### 4.4 Virtual lines above the definition (`NbList_MPI`)

```
     ⟲ setup ×1  Main.f90:219   ⟳ every step ×100,000  Nord5.f90:45 · after SHARE, before Forces
     50.5% of CPU (gprof) · rebuilt every step: RLIST = RM leaves no margin (SetInit.f90:138)
   1       SUBROUTINE NbList_MPI()
```

For the "once at setup vs every step" split a merged tree hides. Despite its
name, NbList_MPI contains no MPI calls.

### 4.5 Guard chain in the winbar (`Swrite`)

```
 MD › main_loop :258 › MOD(ISTEP,NWRITE)=0 :359 › ELSE LGOT≠2 :371 › CASE(2) NWriteType :377 › Swrite
 every 1000 steps · 100× this run · instead of: SwriteOne (CASE 1 :375) │ SwriteTTMOne/SwriteTTM (LGOT=2 :362-365)
 also defined: Swrite-02.f90:5 (not built)
```

A one-node tree under four conditions, plus what would have run instead.

### 4.6 Position within one step (a strip; an SVG in a rendered view)

```
 One MD step · NORD5 (Nord5.f90:14-89) · width ∝ gprof self time
 P│L│M│S│ NbList_MPI :45  50.5%           │EAM_D 7.6%│█│ force loop (F_EAM self) 39.6%  │C
                                                       ▲ SHARE_EAM f-eam.f90:9 · 0.07% CPU · empty ranks wait ~90 s here
 P predictor · L LINKLIST :41 · M MIGRATE :42 · S SHARE :44 · C corrector
 then in main_loop: MPI_BARRIER :263 · Collect every 50 · SwriteRVE every 1000 · Swrite every 1000 · Shock_Load ≤ step 100000
```

Answers "when, within one step": SHARE_EAM costs almost nothing itself, but
it is where empty ranks wait for neighbours to finish the 58% of the step in
front of it.

### 4.7 The same view in Lua (`floating_terminal.close`, with the `nvim` pack)

```
 Lifecycle  floating_terminal.close  terminal.lua            packs: nvim
 ▾ ⚡ TermClose (buffer-local, the floating terminal's buffer)
     ⇢ vim.schedule  :151
       floating_terminal.close()  :152
   ┄ armed by: floating_terminal.open() :147  IF options.hide_on_exit :144  (new terminal buffer only)
       ← floating_terminal.toggle() :246/:255 ← ⚡ <leader>tt :331
 ▸ other callers (keymaps / :FloatingTerminal subcommands)
```

File: `lua/andrew/custom/plugins/terminal.lua`. A callback's root is the
event (`⚡ trigger`); the path that registered it is a folded "armed by" row
(edge kinds in §8.2).

## 5. Generic design: core, language adapters, packs

### 5.1 The split

```mermaid
flowchart LR
  subgraph Core["Core: knows no language"]
    W[walk callers to entry points] --> P[paths → tree → collapse] --> R[one Result]
  end
  subgraph Plug["Added per language / per project"]
    S[call sources<br/>lsp · lsp references · treesitter · fortran-extras]
    L[language adapter<br/>entry points · label query · guard syntax]
    K[packs<br/>mpi · openmp · cuda · rayon · asyncio · nvim …]
    B[build scope + run profile<br/>make · cmake · cargo · md.input]
    O[profile overlays<br/>gprof · mpiP · perf · py-spy · jit.p]
  end
  S --> W
  L --> W
  K --> W
  B --> P
  O --> R
  R --> V[views<br/>hover · panel · virtual lines · winbar · strip · Trouble · fzf]
```

| Generic (written once) | Per language | Per pack (switch on or off) |
|---|---|---|
| Breadth-first walk, cycle guard, caps, cancelling | Which call source to ask, in what order | Extra entry points (signal handlers, routes, autocmds, `#[test]`) |
| Reversing paths and merging them into a tree | Entry-point rules (`PROGRAM`, `main`, `#[test]`) | Extra edges the server misses (callbacks, kernel launches, task spawns) |
| Folding rules (same chain, alternatives, phases) | `queries/<lang>/lifecycle.scm` (loops, branches, exits) | `queries/<lang>/lifecycle_<pack>.scm` (regions, rank variable) |
| Comparing guards with the run's values (true / false / unknown) | How conditions are written (`.EQ.`, `MOD`, `%`, truthiness) | Labels (collective, blocking, parallel region, rank 0 only) and warnings |
| All views, caching, `:checkhealth` | Name used to match profiler output (`share_eam_`) | Profile readers (mpiP, nsys, py-spy …) |

### 5.2 Pipeline for one request

```
buf,cursor ─▶ config.resolve(buf) ─▶ provider.prepare ─▶ walk (incoming, entries) ─▶ scope.mark
          ─▶ context.frames(site) ─▶ guards.eval(values) ─▶ paths ─▶ tree ─▶ collapse ─▶ overlays.join
          ─▶ hooks.on_result ─▶ view.render(Result)
```

Each stage writes into one `lifecycle.Result`; every view reads only that.
Later stages are optional: with no values source every `live` is nil, with no
overlay there are no numbers.

### 5.3 Module layout

Lives in the config as `lua/andrew/lifecycle/` (always on the runtimepath, so
`:checkhealth andrew.lifecycle` always works; a lazy-loaded `dir=` plugin has
no health check until something loads it, verified with Trouble). Queries go
in the existing `queries/<lang>/` under new names.

```
lua/andrew/lifecycle/
├── init.lua            -- setup(opts), API: open(view), paths(), supported(buf), toggle_pack()
├── config.lua          -- defaults, layer merge (§10.2), per-(root, lang) cache, validation
├── registry.lua        -- lazy metatables for languages/providers/packs/scopes/values/overlays/views;
│                       -- runtimepath discovery (overseer-style); register()
├── health.lua          -- :checkhealth andrew.lifecycle (§10.5)
├── commands.lua        -- :Lifecycle {hover|panel|paths|trouble|lines|winbar|strip|info|reload|pack|profile}
├── types.lua           -- ---@class definitions only (Appendix A §3)
├── core/               -- async (callbacks + semaphore, no nvim-nio), session, walk, entries, graph,
│                       -- paths, tree, collapse, narrow (line mode), cache
├── providers/          -- lsp.lua (call hierarchy), lsp_references.lua (references + enclosing def),
│                       -- treesitter.lua (ripgrep + Tree-sitter, require-alias resolver)
├── lang/               -- fortran.lua c.lua cpp.lua rust.lua python.lua lua.lua
├── context/            -- init.lua (frames per site), matchers.lua (ancestor/prefix/bracket), label.lua
├── packs/              -- mpi/ openmp/ gpu/ rust/ python/ nvim/ c_callbacks/  (one module, per-language adapters)
├── scope/              -- make.lua cmake.lua compile_commands.lua cargo.lua python.lua nvim.lua,
│                       -- profiles.lua (run profiles), readers/, eval/ (guard evaluator)
├── overlays/           -- gprof mpip perf nsys pyspy cprofile jitp snacks_profiler lazy_profile
└── views/              -- hover panel virtual_lines winbar strip trouble fzf

queries/<lang>/lifecycle.scm          -- base context query per language
queries/<lang>/lifecycle_<pack>.scm   -- one per pack and language
tests/lifecycle_*_spec.lua
```

The only Fortran-specific glue: an optional provider
`lua/andrew/fortran/lifecycle_provider.lua` that calls `lsp_callhierarchy`
directly (no LSP round trip) and later its whole-walk request. The generic
`lsp` provider already works against fortran-extras, so this is an
optimisation.

### 5.4 Data model (summary)

Full `---@class` interfaces: Appendix A §3 (data model, provider, language
adapter, matchers, pack, scope, values, overlay, view, health). The parts the
research notes defined separately, merged here:

```lua
---@class lifecycle.Def                       -- one definition, not one name
---@field key string                          -- uri .. "#" .. selectionRange.start.line (Fortran: data.path..":"..data.lnum)
---@field name string
---@field container? string                   -- ty module path, clangd class, rust-analyzer signature
---@field kind integer                        -- LSP SymbolKind
---@field uri string
---@field range lsp.Range                     -- whole body (needed for context labelling)
---@field sel lsp.Range                       -- the name; next-level requests use this
---@field lang string
---@field item? lsp.CallHierarchyItem         -- sent back verbatim (keeps item.data)
---@field entry? {kind: "program"|"main"|"test"|"script"|"module"|"callback"|"command"|"trait"|"export"|"user", why: string}
---@field scope? "linked"|"unlinked"|"orphan"|"unknown"
---@field symbol_key? string                  -- profile join key ("share_eam_")

---@class lifecycle.Edge                      -- one per call SITE (labels are per site)
---@field caller lifecycle.Def                -- for "trigger": a synthetic event node
---@field callee lifecycle.Def
---@field uri string                          -- the caller's document (LSP fromRanges semantics)
---@field range lsp.Range                     -- the site
---@field kind "call"|"ref"|"dispatch"|"macro"|"module"|"register"|"trigger"|"defer"|"spawn"|"launch"|"implicit"
---@field via? "closure"|"callback"           -- site inside an anonymous fn, attributed to its named parent
---@field confidence "exact"|"resolved"|"name"|"guess"
---@field source string                       -- "lsp:ty", "lsp-refs:lua_ls", "ts", "fortran-extras", "pack:mpi"
---@field n_defs? integer                     -- name-only matches: how many definitions share the name
---@field frames? lifecycle.Frame[]           -- context labels, innermost last (§7)
---@field live? boolean                       -- nil = unknown (§9)
---@field why? string                         -- "KBOUND=2", "not built", "LGOT.EQ.2 is false"
```

`confidence`: `exact` = semantic `incomingCalls`; `resolved` = server
references + Tree-sitter enclosing function; `name` = name-only match with one
definition; `guess` = name-only with several.

### 5.5 Collapse rules

Found on QCGD (Appendix F §7), where a fully expanded tree is small (no
recursion, at most 4 calls deep, worst case 11 paths and 21 nodes) but the
guard text crowds it (TEMPER carries 45 context lines; Swrite has 4 guards on
one node):

- merge call sites from the same caller to the same callee within one
  `IF`/`SELECT` chain (TEMPER: 21 nodes → 9);
- show runtime alternatives (the `KBOUND` choice of force routine) as one
  node with a branch badge (SHARE_EAM: 8 nodes → 4);
- always show a phase badge (setup / per step / teardown) and the `MOD`
  period;
- fold unconditional hops (`NORD5 → Forces`) into a dotted line;
- hide callers in unbuilt files and dead callers (`Liquid`) behind a toggle;
- cap the walk (depth, paths, nodes) with a "+N more callers" row, and mark
  cycles `↺` (none on QCGD; they exist elsewhere).

## 6. Call sources per language

Measured headlessly with this config on 2026-11-26 (Appendix B): the nvim
config (Lua, 578 files), `~/src/qutebrowser` (Python), a Rust project
(Omarchy-Style-Monitor-Manager), a scratch C++ project with a compile
database, QCGD (Fortran).

| Language | Server | Call hierarchy? | Speed | Misses |
|---|---|---|---|---|
| Lua | lua_ls | no | `references` 92-365 ms first, 8-77 ms later; ready only after ~23 s | no references for `Conv:eat` (0 of 14), an unannotated class table; paths stop at string-built `require` (`fortran/lsp.lua:162,203`); finds `M.f` across `require` (15 of 15) |
| Python | ty 0.0.110 (mason) | yes | 7-93 ms; a whole walk 68 requests in 2.25 s | real calls only; Qt `connect` slots, `functools.partial`, `Thread(target=)`, `submit`, `Pool.map` get 0 callers (its `references` does return them) |
| Python | basedpyright (installed, not configured) | yes | 1.6 s first, 63-80 ms later; walk 159 requests in 36.7 s | counts references as callers; reaches `(module)` roots |
| Python | pylsp | no | `references` 0.5-5.4 s | too slow to carry a walk |
| Rust | rust-analyzer | yes | 1-100 ms; a whole walk 200 ms | trait impls reached via `format!` (`Display::fmt`): 0 callers and 8.1 s first request; functions named only in attributes (`#[serde(default="one")]`); returns `thread::spawn(worker)` and `.map(compute)` |
| C/C++ | clangd 23 | yes | about 1 ms | direct, macro, template, lambda, OpenMP-region and virtual calls found; `signal`/`atexit`/`pthread_create` show as callers; for function pointers the edge points where the address is taken |
| Fortran | fortls | no | `references` 22-58 ms | ignores `includeDeclaration=false` (returns the definition and `END SUBROUTINE` lines); needs a self-filter |
| Fortran | fortran-extras (in-process) | yes | first 91 ms (index build), later 0.2 ms; a whole walk 6-16 ms | same edges as an independent parser (151); see §12 |

Fallbacks when there is no call hierarchy:

- **`references` + Tree-sitter:** for each reference, the nearest named
  function around it is the caller; anonymous functions are attributed to
  their named parent (`via = "closure"`); the site is a `call` only if it is
  the callee of a call node, otherwise `ref` (that correctly marked autocmd
  callbacks and a C function-pointer assignment). Per step: lua_ls ~145 ms,
  fortls ~35 ms, pylsp ~870 ms.
- **Tree-sitter + ripgrep, no server:** whole-repo index 2.9 s (config,
  8.4 MB), 1.55 s (qutebrowser), 0.41 s (QCGD), 69 ms (Rust project); one name
  ~10 ms rg + 6-35 ms parsing. Blind inside macros; Python name collisions (13
  definitions of `_on_config_changed`); Fortran array indexing looks like calls
  (7,590 for 117 procedures) unless filtered by the project's procedure names.
  Beats lua_ls on `Conv:eat` (14 of 14).
- ast-grep: not installed for Neovim (`/usr/bin/sg` is `newgrp`) and no
  faster. ctags: definitions only, no calls; at most a name → definition index.

Walk policy:

- The first available provider answers `incoming`.
- **Dead-end probe:** when it returns 0 edges, the next reference-capable
  provider is asked for that node only, so a callback shows as "entry via
  callback/registration" instead of "unused". Rust trait impls get a
  `dispatch` note ("invoked by the language") instead of a parent.
- Name-only matches are opt-in and labelled `name`/`guess` with `n_defs`.
- Caps from cost: `slow` providers (basedpyright, pylsp refs, lua_ls refs)
  get depth ≤ 6, ≤ 40 requests, 2 in flight and a "+N more" row; `local`
  providers walk fully.
- **Self-filter:** drop sites inside the callee's own range unless it is a
  genuine recursive call (not the header or `END` line). Needed for fortls.
- One call-hierarchy client per buffer, chosen by `lsp_clients` order, never
  "all clients".
- LSP columns are UTF-16, Tree-sitter columns are bytes: convert before every
  lookup.

Order per language:

| Language | 1 (primary) | 2 (dead-end probe / augment) | 3 (opt-in) | Entry points |
|---|---|---|---|---|
| Fortran | fortran-extras call hierarchy | fortls `references` + enclosing def, self-filtered | Tree-sitter tags filtered by the definition set | `PROGRAM` unit; orphan vs unlinked from build scope |
| C/C++ | clangd call hierarchy (warn without `compile_commands.json`) | clangd `references` | Tree-sitter + rg | `main`; `signal`/`atexit`/`pthread_create` sites → `callback`; `__attribute__((constructor))` |
| Rust | rust-analyzer call hierarchy | rust-analyzer `references` | — | `experimental/runnables` (main/test/bench, ~8 ms per file); `#[tokio::main]`; trait-impl methods → `trait` |
| Python | ty call hierarchy | ty `references` + Tree-sitter | basedpyright | `if __name__ == "__main__"`, `[project.scripts]`, pytest, decorator registries via packs |
| Lua | lua_ls `references` + Tree-sitter | Tree-sitter + rg with a `require`-alias resolver | — | `nvim` pack: autocmd callbacks, keymaps, user commands, lazy spec `config/init/opts/keys`, `plugin/`/`after/` top level, busted `describe/it` |

The `require`-alias resolver: `local scan = require("andrew.fortran.scan")`
then `scan.X` means module `andrew/fortran/scan.lua`, field `X`.

## 7. Call-site context labels

Details, all queries and the prototype walk: Appendix C.

- **Own queries, not `context.scm`.** nvim-treesitter-context's queries only
  mark where a sticky header starts and ends (`@context`, `@context.end`);
  they can't tell a loop from a branch, have no captures for conditions, case
  values, guards or exits, and the bundled Fortran one doesn't compile. Reuse
  the mechanism: query files on the runtimepath, `; inherits: c` (C++ gets
  7 + 21 = 28 patterns), and a user file without `;; extends` replacing the
  bundled one.
- **One capture vocabulary for every language:** `@lifecycle.loop` (`.header`,
  `.once`, `.body`, `.var`, `.label`), `@lifecycle.loop.flat` (Fortran
  label-DO), `@lifecycle.branch` (`.subject`), `@lifecycle.arm` (`.condition`,
  `.guard`), `@lifecycle.region` (`.directive`), `@lifecycle.directive`
  (comment sentinels like `!$omp`), `@lifecycle.closure`, `@lifecycle.exit`
  (`.target`, `.unless`), `@lifecycle.rank.var` (MPI pack), and
  `(#set! lifecycle.kind …)` tags.
- **Status:** drafts for all six languages plus the openmp, mpi, nvim and
  rayon packs, 14 files, all compiling against the installed parsers. The
  prototype labelled all 56 hand-picked sites as expected and ran over 552
  QCGD and 2,016 Lua call sites with no errors; ~6 ms per site re-parsing,
  under 1 ms with the tree cached. All 93 QCGD files parse with no error nodes,
  including the `&`-continued strings that confuse `scan.lua`.
- **Three kinds of matcher**, because some surroundings are not ancestors:
  - *ancestor*: a loop or `IF` that encloses the call;
  - *prefix*: C/C++ `#pragma omp parallel for` parses as a `preproc_call`
    just *before* the `for_statement`, not its parent;
  - *bracket*: Fortran `!$omp parallel … !$omp end parallel` are `comment`
    nodes, paired by the walk.
- **Walk:** find the call from `fromRange` (search forward at a Fortran
  `IF (…) &` boundary); stop at the enclosing procedure, walking through
  closures and naming the call that receives them; one query pass over the
  procedure, indexed by node id; read it along the ancestor path; scan siblings
  for flat Fortran label-DO ranges and `!$omp` pairs; merge `else`+`if` and
  `#elif` into one `ELSE IF`; `MOD(var,N)` / `var % N` on a loop variable
  becomes `⟳ every N`; collect earlier exits (return, STOP, CYCLE/EXIT, break,
  `?`, let-else, `goto`) with their guards, leaving out exits in mutually
  exclusive arms.
- **Branch labels** show the condition of the arm taken and negate the
  earlier arms of the chain; `CASE DEFAULT` shows as `subject ∉ {…}`.
- **Gotchas (verified):** `#match?` adds `\v` (very magic), so classic
  `\(a\|b\)` matches nothing; write `(a|b)`. Asking for matches rooted at one
  node (`max_start_depth = 0`, treesitter-context's trick) misses patterns
  whose parent is a wildcard; use one full pass per procedure.

Example, the Fortran MPI pack query:

```query
; queries/fortran/lifecycle_mpi.scm: MPI_ABORT is an exit; the rank variable is
; the 2nd argument of MPI_COMM_RANK (used to badge rank tests in conditions).
((subroutine_call subroutine: (identifier) @_n) @lifecycle.exit
 (#match? @_n "\\c^mpi_abort$")
 (#set! lifecycle.kind "stop"))
((subroutine_call
   subroutine: (identifier) @_n
   (argument_list . (_) . (identifier) @lifecycle.rank.var))
 (#match? @_n "\\c^mpi_comm_rank$"))
```

## 8. Capability packs

Details per pack (MPI, OpenMP, CUDA/HIP/OpenACC, Rust threads/async/rayon,
Python asyncio/threads/multiprocessing/web/cli/pytest, Neovim + lazy.nvim,
C signals/threads), draft queries and profile adapters: Appendix D.

### 8.1 What a pack contributes, and how it is switched

Each pack is one module with a per-language adapter. A language that a pack
does not list is "unavailable" for it (one checkhealth warning, nothing
breaks). An adapter provides any of:

- `detect(ctx)`: for `"auto"`;
- `entries`: extra roots (signal handlers, routes, autocmds, tests);
- `edges`: edges the call source misses, cached per file + mtime;
- `classify`: types a non-call reference the server already returned (clangd
  puts `signal(SIGINT, handler)` in `incomingCalls`; Python's `references`
  returns `Thread(target=work)` that `incomingCalls` misses);
- `query` / `matchers`: `queries/<lang>/lifecycle_<pack>.scm` plus prefix or
  bracket matchers;
- `labels`: badges per site (`Allreduce · collective`), with
  `scope = "inherit"` for labels that hold for every node below the site;
- `normalize_symbol`: profile join (`step._omp_fn.0` → the region).

Modes are `true`, `false` or `"auto"`. `"auto"` decides once per project root
and language and records why ("found `use mpi` in src/main.f90:3"): build
files first (`-fopenmp`/`-qopenmp` in `compile_commands.json`, `mpicc`), then
one ripgrep per pack (reusing `scan.rg_cmd`), then the buffer's own query.

### 8.2 Edge kinds

| Edge | Meaning | Examples |
|---|---|---|
| `─▶` call | direct synchronous call | everything a call hierarchy returns |
| `┄▶` register | makes the callback callable later; it does not run here | `signal`, `atexit`, `nvim_create_autocmd`, `@app.route` |
| `⚡` trigger | an outside event; the real root | SIGINT, `TermClose`, `BufWritePost *.f90`, `GET /health`, `<leader>tt` |
| `⇢` defer | same thread, runs later | `vim.schedule`, `!$omp task`, `asyncio.create_task` |
| `⇉` spawn | runs concurrently | `pthread_create`, `thread::spawn`, `tokio::spawn`, `Pool.map` |
| `⤳` launch | host → device | `k<<<g,b>>>()`, `hipLaunchKernelGGL`, `!$acc parallel` |
| `◇` dispatch | through a table, variable or handle | C ops struct, `MPI_Op_create(fn)` → `MPI_Allreduce(…, op, …)` |
| `∘` implicit | the language calls it | C++/Rust `drop`, pytest fixture injection, `__attribute__((constructor))` |

A callback has two parents in the reversed tree: the trigger (when it runs)
and the registration path (what must happen first). The view shows the
trigger as the root and the registration as a folded "armed by" row (§4.7).

### 8.3 Inherited labels and cross-pack warnings

| Rule | Condition on one path | Badge |
|---|---|---|
| collective under rank guard | `mpi.collective` site with an inherited rank guard on the same communicator | ⚠ "not every rank reaches this collective" (0 false alarms on QCGD's 186 collectives; all 93 send/recv sit under `mypid` guards) |
| MPI inside threads | `mpi.*` with inherited `omp.parallel` / thread spawn | ⚠ "needs MPI_THREAD_MULTIPLE" (or SERIALIZED/FUNNELED in `single`/`masked`), compared with `MPI_Init_thread`'s `required` |
| orphaned worksharing | callee contains `!$omp do` / `#pragma omp for`, no inherited parallel region | info "binds to a team of one; runs serially here" |
| blocking in async | inherited async task + a known blocking call (`std::thread::sleep`, `std::fs::*`, `time.sleep`, `requests.*`) | ⚠ "blocks the executor" |
| fast event context | inherited `nvim.fast` (uv callback) + a `vim.api.*`/`vim.fn.*` call not marked api-fast | ⚠ E5560 (`:h lua-loop-callbacks`) |
| async-signal-unsafe | inherited signal handler + `printf`/`malloc`/`exit`… | ⚠ "not async-signal-safe" |
| device boundary | inherited device region + a callee neither `__device__` nor `!$acc routine` | ⚠ "host function on a device path" |

### 8.4 Facts that shape the packs (probed)

- clangd already includes non-call references in `incomingCalls`
  (`signal`, `atexit`, `pthread_create`; a `{ .run = fast }` entry as a
  Variable-kind caller; `o->run()` is invisible), so C packs mostly classify.
- rust-analyzer returns `thread::spawn(worker)` and `.map(compute)` and
  credits closure calls to the enclosing function, so Rust packs mostly label.
- Python packs add edges as "references minus incoming calls".
- Lua liveness is exact: `nvim_get_autocmds`, `nvim_get_keymap`,
  `nvim_get_commands` expose callbacks, and `debug.getinfo` maps them to
  `file:line`.
- GCC/gfortran name OpenMP regions `step._omp_fn.N` / `MAIN__._omp_fn.N`; the
  pack maps those profile names back to regions (numbering under `-O2`
  unverified; debug-info line ranges are safer).
- Lua profiling needs no install: `jit.p` with mode `"Gpl-100"` writes folded
  `file:line` stacks. The Snacks profiler only traces module-table functions
  and autocmd callbacks.
- MPI rank variables are found project-wide from the 2nd argument of
  `MPI_Comm_rank`, one hop of propagation plus a per-project override
  (QCGD's `nodecheck` needs the override).
- The CUDA pack needs the `cuda` Tree-sitter parser: the `cpp` parser
  silently mis-reads `<<<…>>>`.

### 8.5 Reuse from the Fortran registry

The MPI and OpenMP packs can reuse `lua/andrew/fortran/registry.lua`: 404 MPI
routine signatures (argument names `comm`, `root`, `dest`, `op`), the lookup
function, hover text, MPI install discovery from `mpi.lua`,
`openmp.sentinel`, and the 42 OpenMP directive entries. Missing: a `class`
field per routine (collective / point-to-point / blocking …), best generated
in `snippets/gen-mpi.lua`; name-based rules already classify 208 of the 404.

## 9. Build scope and liveness

Details, the per-ecosystem table, the evaluator's lowering table and risks:
Appendix E.

### 9.1 Build scope: which definitions are in the program

Per build system, not per language. Each source returns the files, per-file
defines, entry points, where the answer came from and how confident it is.
Detection order: user override, CMake file-api, Meson, `compile_commands.json`,
Cargo, fpm, Python, Make, Neovim config. Unbuilt definitions are tagged, not
dropped: duplicate-picking prefers built ones, and unbuilt callers go in a
"hidden: … not built" row.

| Ecosystem | How | Notes |
|---|---|---|
| Make | `make -pqrR` (print database, question mode, no builtins) | QCGD: 14 ms, link line `../mpi_run.exe:` lists 81 objects, 12 sources unbuilt. Not `make -n`: it ran the `$(MAKE) $(EXE)` line. `-pqrR` still runs `$(shell …)` |
| CMake | file-api `target-*.json` | `compile_commands.json` lists a file shared by two targets twice with different `-D` and no target name. Writing the file-api query touches the build dir: ask once |
| Meson | `meson-info/intro-targets.json` | docs only (not installed) |
| fpm | `fpm.toml` + `use` closure from the mains | docs only; fpm prunes library objects no app needs |
| Cargo | `cargo metadata` (120 ms) + the `mod` tree after `#[cfg]` | rust-analyzer flags the rest `unlinked-file` |
| Python | `ruff analyze graph --no-type-checking-imports --detect-string-imports` (26 ms) | BFS from entries (`[project.scripts]`, `__main__`, tests) |
| Lua / Neovim config | auto-sourced roots + lazy specs + `require` closure | a static scan misses 54 of 352 modules (e.g. `pcall(require, "andrew.fortran." .. mod)`), so Lua scope can only dim, never hide |

Override: `.lifecycle/scope.lua` or the project file (§10.3).

### 9.2 Compile-time liveness

Open buffers use the language server's answer; other files use small
built-in evaluators.

- clangd 23 sends `textDocument/inactiveRegions` once the client advertises
  the capability (without it, inactive lines come back as `comment` semantic
  tokens); its incoming calls already leave out callers in inactive code.
- rust-analyzer reports `inactive-code` and `unlinked-file` through pull
  diagnostics only; `cfg`-off functions are absent from the call hierarchy,
  `cfg(test)` callers are present. This config runs it with
  `cargo.allFeatures = true` (`rustaceanvim.lua:151-153`), so its view is "all
  features on", not a real run: evaluate `cfg` from Cargo features and
  `rustc --print cfg` instead.
- basedpyright's incoming calls include unreachable sites; its unreachable
  reports depend on `--pythonversion` / `--pythonplatform`.
- Fortran `#if` only counts when the file is preprocessed (`.F90` or `-cpp`).
  OpenMP `!$` lines reuse `openmp_enabled(root)`. QCGD has neither: all its
  liveness is run-time.

### 9.3 Run-time liveness: run profiles

A run profile describes one run's input values. Files live in
`<root>/.lifecycle/run-profiles/<name>.lua`, loaded through `vim.secure.read`
into an empty sandbox (data only). Readers: Fortran READ order, Fortran
namelist, unit-to-file table, env, JSON/TOML/YAML, argparse (clap/click by
design), the live Neovim session (`vim.g`/`vim.o`/`vim.env` only), and a Lua
function only with `trust_functions`.

The QCGD production profile:

```lua
-- ~/Desktop/QCGD-Code/.lifecycle/run-profiles/production.lua
return {
  name = "production",
  description = "md.input as on the cluster; restart from Restart-24000.dump",
  dialect = "fortran",
  readers = {
    readers.fortran_read {
      source = "code/ReadFiles.f90",            -- READ order = record order
      units_from = { file = "md.rc", pattern = "^UNIT%s+(%d+)%s+(%S+)" },  -- 14 -> md.input, 11 -> md.ttm, 15 -> dump
      units = { 14, 11, 15 },                   -- 11 only read under IF(LGOT.EQ.2) (:188): skipped, LGOT=0
                                                -- 15: Case(2) of SELECT CASE(NReadType) (:64) -> TIME (:66)
    },
  },
  set = {
    -- Restart-24000.dump is not in the local tree, so TIME is unknown here;
    -- ReadFiles.f90:73 computes iStep0 = NINT(TIME/DELTA).
    ISTEP0 = { 24000, from = "Restart-24000.dump (ReadFiles.f90:73)" },
  },
  derive = {
    ALLPBC = "LIDX.EQ.1 .AND. LIDY.EQ.1 .AND. LIDZ.EQ.1",   -- SetNodes.f90:227
  },
  loops = {
    ["code/Main.f90:main_loop"] = { var = "ISTEP", from = "1 + iStep0", to = "NSTEP + iStep0" },  -- Main.f90:258
  },
  ranks = { count = 4, var = { "mypid" } },     -- MPI pack; the 4-rank profiling test
  unknown = { "HDONE", "NSTOCH", "NNSTOCH" },   -- runtime state: never guess
}
```

The prototype `fortran_read` reader rebuilt all 24 `md.input` values from the
real files (`ReadFiles.f90:16-18` with `FORMAT(I10)` and `FORMAT(D15.5)`, one
`I10` value per line), and its counts matched §4: Collect 2,000, Swrite and
SwriteRVE 100 each, `F_EAM` live, every KBOUND and LGOT branch off.
`NReadType` is a local of ReadFiles, not COMMON. A `:Lifecycle profile new`
command can write this file from the reader; the user fills in `set` for what
cannot be read (missing files, derived state).

### 9.4 Guard evaluator

Each language's condition syntax is lowered into one shared form, compiled
once into a Lua closure, and evaluated three-valued: true, false or unknown
(false ∧ unknown = false; true ∨ unknown = true). Per-language rules for
truthiness, integer division and `MOD`. Only a fixed list of side-effect-free
built-ins is evaluated (Fortran `MOD`, `ABS`, `MIN`, …); any user function
makes the result unknown. Guards on a loop counter are counted over its range
(and over MPI ranks). Compiled closures: 2.6 ms per 100,000 loop steps;
walking the syntax tree each time took 1-1.9 s.

Safety rules:

- Each value is only used for guards that come after the READ that set it.
  QCGD: `Main.f90:108` calls OpenFiles before ReadFiles (`:111`), so the
  KDEF/LGOT checks at `OpenFiles.f90:41,46` see values not yet read.
- Only rank 0 reads (`Main.f90:106`); other ranks get values at `BCAST_POS`
  (`:121`).
- A profiled name assigned anywhere besides the READ makes its guards unknown
  (none of QCGD's guard variables are reassigned).
- A wrong "not live" hides the path the user is looking for, so dead paths
  stay listed and "live only" is an opt-in filter.

### 9.5 Profile overlays

One shared model: per function, per call site, per edge, plus folded stacks.
Adapters: gprof, mpiP, the hand-written `mpiprof.c` output, perf, nsys,
py-spy, cProfile, `jit.p`, the Snacks profiler, lazy's profile data. A
recorded stack that matches a path marks that path "observed live". Join key:
the language adapter's `symbol_key` (Fortran: `name:lower() .. "_"`; whether
ifx names symbols the same way is unchecked).

## 10. Configuration, keymaps, views, checkhealth

### 10.1 The spec

On/off per language goes under `languages.*.packs`; pack options go under
`packs.*` (conform's split between `formatters_by_ft` and `formatters`).

```lua
-- lua/andrew/plugins/lifecycle.lua (virtual spec: carries opts; code in lua/andrew/lifecycle/)
return {
  name = "andrew-lifecycle",
  virtual = true,
  cmd = "Lifecycle",
  opts_extend = { "entries.add" },
  opts = {
    languages = {
      fortran = {
        providers = { "lsp" }, lsp_clients = { "fortran-extras" },
        packs = { mpi = true, openmp = "auto", openacc = false },
        scope = { "make" }, overlays = { gprof = "auto", mpip = "auto" },
      },
      c = { packs = { mpi = "auto", openmp = "auto", signals = true }, scope = { "compile_commands" } },
      cpp = { inherit = "c", packs = { openmp = true, mpi = false, cuda = "auto" } }, -- C++ with OpenMP only
      rust = { packs = { threads = true, rayon = "auto", tokio = "auto" }, scope = { "cargo" } },
      python = { lsp_clients = { "ty" }, packs = { asyncio = "auto", pytest = true, mpi4py = "auto" } },
      lua = { providers = { "lsp_references", "treesitter" }, packs = { nvim = true, lazy = "auto" } },
      _ = { enabled = false },                -- other filetypes: off
    },
    packs = {                                 -- options only
      mpi = { rank_vars = { "myid", "mypid", "rank" }, root_rank = 0 },
      openmp = { show_clauses = false },
    },
    walk = { max_depth = 12, max_paths = 64, max_nodes = 400, concurrency = 8, timeout_ms = 5000 },
    collapse = { same_chain = true, alternatives = true, unconditional = true, unlinked = "toggle", phases = true },
    views = {
      default = "hover",
      hover = { border = "rounded", max_width = 90 },
      panel = { backend = "native", position = "right", width = 72 },
      virtual_lines = { enabled = false },
      winbar = { enabled = false },
    },
    project_file = ".lifecycle.lua",
  },
  config = function(_, opts) require("andrew.lifecycle").setup(opts) end,
}
```

A missing pack key means the language adapter's default. Any `packs` or
`providers` value may also be `fun(ctx)`.

### 10.2 Config layers (low → high), resolved per (buffer root, language), cached

1. Built-in: `Language.defaults`, then module defaults.
2. Lazy `opts` (merged across specs and `.lazy.lua`); `languages[lang]` wins
   over `languages._`; `inherit` copies the parent language first.
3. `opts.projects[root]`, longest prefix of the buffer's root.
4. `<root>/.lifecycle.lua`, read with `vim.secure.read` (untrusted: skipped,
   checkhealth says so). `exrc` is off in this config and would run
   arbitrary code; lazy's `.lazy.lua` is read once, for the startup cwd only.
5. Session: `:Lifecycle pack openmp off`, view toggles, `vim.b.lifecycle`.

`vim.tbl_deep_extend("force")`; lists replace, except `entries.add`, which
concatenates. Root: `require("andrew.utils.root").get(buf)`. Invalidated by
BufWritePost on the project file or a scope source's watched files,
`:Lifecycle reload`, and a `DirChanged` that changes the root.
`:Lifecycle info` shows which layer set what for the current buffer.

### 10.3 QCGD project file

```lua
-- ~/Desktop/QCGD-Code/.lifecycle.lua
return {
  entries = { add = { "MD" } },
  languages = {
    fortran = {
      packs = { mpi = true, openmp = false },   -- QCGD has no !$OMP
      scope = { "make" },
      overlays = { gprof = true, mpip = false },
    },
  },
  scope = { make = { makefile = "code/Makefile" } },
  run_profile = "production",                   -- .lifecycle/run-profiles/production.lua (§9.3)
  overlays = { gprof = { file = "profiling/gprof-4rank-500step.txt" } },
}
```

### 10.4 Keymaps and views

- `gal` hover, `gaL` panel, in `lua/andrew/lsp_keymaps.lua` next to
  `gai`/`gao`, gated with the existing `enabled = fun(buf)` hook
  (`lsp_keymaps.lua:398-410`) on `require("andrew.lifecycle").supported(buf)`.
  A `has = "callHierarchy/incomingCalls"` gate would never bind in Lua
  buffers. `K` stays hover docs.
- `<leader>uv` virtual lines and `<leader>uB` winbar guard chain as snacks
  toggles; `<leader>xc` the Trouble view (a registered `lifecycle` source,
  nesting via `item:add_child`); `:Lifecycle paths` an fzf-lua picker of whole
  paths previewing the call site. All five keys were free on 2026-11-26.
- Views read one `Result`: hover (§4.1, §4.2), panel (§4.3, shared with Code
  maps), virtual lines (§4.4), winbar (§4.5), strip (§4.6), Trouble, fzf.
- Docs to add when built: an AGENTS.md LSP keymap row and Project Structure
  entry, CONTEXT.md terms (*Entry point*, *Call site*, *Frame*, *Guard chain*,
  *Pack*, *Live path*, *Build set*), a `tests/lifecycle_keys_spec.lua` for the
  `supported()` gate.

### 10.5 `:checkhealth andrew.lifecycle`

```
Core ~
- ✅ OK setup() ran; options from: lazy opts, projects["~/Desktop/QCGD-Code"], .lifecycle.lua (trusted)
- ✅ OK ripgrep 14.1.0 (treesitter provider)
- ⚠️ WARNING disable = { "packs.cuda" } matches no module

Languages ~
- ✅ OK fortran (fortran, fortran_fixed, fortran_free): providers lsp[fortran-extras] ✓; query lifecycle ✓
- ✅ OK python: providers lsp[ty] ✓ (pylsp has no callHierarchyProvider)
- ✅ OK lua: providers lsp_references[lua_ls] ✓ treesitter ✓ (lua_ls has no callHierarchyProvider)
- ❌ ERROR c: query lifecycle failed to compile: Invalid node type "do_loop" at 3:2

Packs (current buffer root: ~/Desktop/QCGD-Code) ~
- ✅ OK mpi: on (project file) · fortran ✓ c ✓ cpp ✓ python ✓(mpi4py)
- ✅ OK openmp: off (project file); auto would say: no `!$omp` found
- ⚠️ WARNING rayon: on for rust but no queries/rust/lifecycle_rayon.scm

Scope and values ~
- ✅ OK make: code/Makefile, 81 linked objects; 12 sources not linked
- ✅ OK run profile: production (24 values from md.input, 1 set by hand, 3 unknown)

Overlays ~
- ✅ OK gprof: profiling/gprof-4rank-500step.txt, 117 symbols joined, 0 unmatched

Probe (current buffer, cursor procedure) ~
- ✅ OK walk SHARE_EAM: 5 requests, 3 paths, 1 live, 12 ms
```

A base query that fails to compile is an ERROR (it loses every label for
that language); a pack that is on but unavailable for a language is a
WARNING. The probe runs one capped walk (`max_nodes = 50`,
`timeout_ms = 2000`) only when the current buffer is supported.

## 11. Disagreements between the research notes, resolved

- **ty and call hierarchy.** Appendix E says ty does not answer call
  hierarchy; it used conda's ty 0.0.40 (first on the shell PATH). Neovim runs
  mason's ty 0.0.110, which does (Appendices A, B, D). Decision: ty is the
  Python call source; the binary matters.
- **Pack switch location.** Appendix D writes `packs = { fortran = {…} }`;
  Appendix A writes `languages.fortran.packs` with `packs.<name>` holding
  options. Decision: Appendix A's form (§10.1).
- **Lua call source.** Appendix A says Tree-sitter only; Appendix B measured
  lua_ls `references` + Tree-sitter enclosing function as better first
  (`M.f` across `require` 15 of 15) with Tree-sitter + rg as the fallback
  (and during lua_ls's ~23 s start-up). Decision: Appendix B's order.
- **Edge kinds.** Appendix B: call/ref/dispatch/macro/module; Appendix D:
  call/ref/register/trigger/defer/spawn/launch/dispatch/implicit. Decision:
  the union (§5.4).
- **Pack interface.** Appendix A (query, captures, matchers, classify,
  entries, labels, detect) and Appendix D (detect, entries, edges, classify,
  labels, normalize_symbol). Decision: the union (§8.1).
- **`!$omp` in tree-sitter-fortran.** Appendix A inferred comment nodes;
  Appendix C confirmed it.
- **lua_ls version.** 3.14.0 (Appendix B) and 3.19.2 (Appendix D) were both
  seen; neither has call hierarchy.

## 12. What the Fortran engine needs first

From the probe of `lua/andrew/fortran/lsp_callhierarchy.lua` on QCGD
(Appendix G):

| Needed | Why | Where |
|---|---|---|
| The linked set from `code/Makefile` | `F_EAM_b` and unbuilt `SwriteRVE` copies show up as callers | a `make` scope source (§9.1); tags in `ensure_defs`/`ensure_calls` (`lsp_callhierarchy.lua:338-394`) |
| A stable choice between duplicate definitions | jumping to `Swrite` opened the unbuilt `Swrite-02.f90` in 19 of 20 runs | `best_def` (`lsp_callhierarchy.lua:488-500`): prefer linked, sort |
| String state carried across `&` lines | strings continued onto the next line give 9 fake PROGRAM units (e.g. `Main.f90:452`); `SetInit`'s outgoing calls come back empty | `scan.mask` (`scan.lua:64-92`), `scan.scan_lines` (`:719-755`); recheck `project_definitions` (`:994-1008`) |
| Entry points told apart from dead code | `MD` and `F_EAM_b` both return "no callers"; a program is labelled Module (`lsp_callhierarchy.lua:88`) | an `entries()` function; tag nodes entry / orphan / unlinked |
| Incoming calls per definition, not per name | both `Swrite` definitions get identical answers | `item_identity` (`lsp_callhierarchy.lua:552-560`) |
| Call-site context | every UI depends on it | the generic Tree-sitter context (§7) covers it; a Fortran-only tracker next to `nesting_depths` (`scan.lua:678-704`) is no longer needed |
| The whole walk in one request | today one request per level | `paths_to_entries` after `M.incoming` (`lsp_callhierarchy.lua:741`) |

Plus for the fortls fallback: a self-filter (fortls ignores
`includeDeclaration=false`).

## 13. Build order

1. Core walk + `lsp` provider + hover view, on Fortran (fortran-extras) and
   C/C++ (clangd): paths, tree, entry rules, caps. No labels yet.
2. Base context queries for all six languages + the walk (§7), with the
   compile check in checkhealth.
3. Panel view with collapse rules; `lsp_references` + `treesitter` providers
   (Lua); dead-end probe.
4. Build scope (Make, compile_commands, Cargo); the Fortran engine fixes in §12.
5. Run profiles + guard evaluator (Fortran first, QCGD as the test case).
6. Packs: MPI and OpenMP (Fortran, C, C++), then `nvim`, then the rest.
7. Overlays: gprof, mpiP, then perf / py-spy / `jit.p`.
8. Remaining views: virtual lines, winbar, strip, Trouble, fzf.

## 14. Open questions and risks

- **Edges no source reports:** Rust trait dispatch (and 8.1 s for the first
  request), Rust implicit calls (`Drop`, operators, `?`, `for`), Python Qt
  slots and `functools.partial`, Lua callbacks stored in tables, string-built
  `require`, procedure and C function pointers. "No known caller" is not
  "unused".
- **Parser drift:** queries are tied to the installed parser revisions;
  compile every `lifecycle*.scm` at setup and drop a broken pack on its own.
- **Not covered by the queries:** fixed-form Fortran, GOTO-built loops (only
  appear as GOTO exits), `!$ ` conditional lines, an `#ifdef` that splits a
  statement, short-circuit `and`/`or` operands, C switch fallthrough,
  `cfg_if!`.
- **Exit noise:** 333 of 552 QCGD sites have an earlier exit, mostly setup
  STOPs. Show nearby exits only; fold the rest into "+N earlier exits".
- **"Unconditional"** ignores an earlier `STOP`, `CYCLE` or `RETURN` unless
  the exit collection above catches it; best-effort.
- **Python ambiguity:** `submit`/`map` receivers need a type heuristic; ty and
  basedpyright count callers differently, so take `kind` from the Tree-sitter
  site check, not the server.
- **Async without a library:** nvim-nio is only a dap-ui dependency; the core
  uses callbacks + a semaphore, and walks on slow providers stay capped and
  cancellable.
- **Several call-hierarchy clients:** `lsp_clients` decides; with no
  preference the first wins and checkhealth names it.
- **Run profiles:** unknown stays unknown; values mutated between read and
  guard; missing input files (QCGD's restart dump); `make -pqrR` still runs
  `$(shell …)`.
- **Not verified:** clangd on `.cu` (no nvcc here), GCC `_omp_fn.N` numbering
  under `-O2`, ifx symbol names for the profile join, Trouble's rendering of
  deep nested trees, clangd without `compile_commands.json`, per-level cost on
  large codebases (Kokkos, helix).

## 15. Found along the way (outside the plugin)

- **rust-analyzer version:** Neovim runs mason's rust-analyzer 0.3.3130
  because `init.lua:7-8` puts mason first on PATH. It found 1 of 5 calls to
  `Identity::compare` (the other 4 are method calls inside `assert_eq!`);
  rustup's 1.93 found all 5. Cause not confirmed.
- **Two ty binaries:** mason's 0.0.110 (Neovim) serves call hierarchy;
  conda's 0.0.40 (shell PATH) does not.
- **lua_ls:** ~23 s to become ready on the config; no method references on
  unannotated class tables.
- **QCGD, unverified, from reading the code:**
  - `Bcast-Pos.f90:9` broadcasts 18 integers (`NINTEGER`) but `/NNM/` holds
    17; `Bcast-Pos.f90:12` broadcasts doubles over a block whose last member
    `iStep0` is an integer under `IMPLICIT REAL*8`.
  - `Main.f90:108` calls OpenFiles before ReadFiles (`:111`), so the KDEF/LGOT
    checks at `OpenFiles.f90:41,46` see values not yet read.
  - `KPOT=10` gets its potential table at setup (`Main.f90:147`), but
    `Forces` has no branch for it, so no forces are computed.
  - `Shock_Load` hard-codes 1000 m/s (`Loading.f90:447`), so the velocity in
    `md.load` is ignored; with NDEP=100000 compared to the absolute step,
    a restart from 24000 stops driving the piston at step 100000.
  - The `cat` wildcard at `Swrite.f90:169` matches its own output file
    ("input file is output file" in `std_err` for steps 25000-37000).

---

# Appendices: research notes (verbatim, 2026-11-26)

These are the notes the investigating agents wrote, unedited except that
their headings are nested one level deeper and their references to each other
(`local://…` files) are replaced with appendix letters. They mention scratch
files under `/tmp` that no longer exist; anything needed from them (queries,
the prototype walk, sample files) is copied in. References to
`plugin-ideas.md:521-689` point at the entry as it stood on 2026-11-26; that
content is now §1-§4, §12 and §14 of this file. Where the notes disagree with
the sections above, the sections above win (§11).

## Appendix A. Architecture and configuration

Slice: architecture, adapter/pack interfaces, user config, checkhealth, fit with
`~/.config/nvim`. Inputs: `docs/plugin-ideas.md:521-689` (Function lifecycle
view) and `:452-519` (Code maps). Plugin sources were read on disk under
`~/.local/share/nvim/lazy/` where installed. aerial.nvim, neotest and
overseer.nvim are not installed, so their sources were fetched from GitHub
`master` on 2026-11-26: aerial `28fe6e822a`, neotest `27bf921498`, overseer
`a93d9f6d6d`. Paths below are relative to each repository.

### 0. Facts checked for this design (2026-11-26, headless, nvim 0.13-dev-2122)

| Fact | How checked | Consequence |
|---|---|---|
| `callHierarchyProvider`: **lua_ls nil, pylsp nil, ruff nil, ty true, clangd true**, ctags_lsp nil | opened a Lua, a Python and a C++ file with the user's config, read `client.server_capabilities` | Lua needs a non-LSP call source (Tree-sitter plus ripgrep, the way caller.nvim works). For Python the LSP source is **ty**, not pylsp. rust-analyzer was not probed; it is known to support call hierarchy [INFERENCE]. |
| `:checkhealth foo.bar` finds `lua/foo/bar/health.lua` | scratch runtimepath in /tmp | `:checkhealth andrew.lifecycle` works for a module that lives in the config dir |
| `:checkhealth trouble` → "No healthcheck found" while trouble is not loaded yet (it loads on `cmd = "Trouble"`) | headless run with the user's config | a lazy-loaded `dir=` plugin has **no** healthcheck until something loads it. That argues for keeping the module under `lua/andrew/` (§5) |
| C++ `#pragma omp parallel for` parses as `(preproc_call directive: (preproc_directive) argument: (preproc_arg))`, the **previous sibling** of the `for_statement`, not its parent | parsed `/tmp/lcarch/t.cpp` with the installed cpp parser | a context rule cannot always be "an ancestor of the call". The interface needs `prefix` and `bracket` matchers as well (§3.4) |
| `lsp_keymaps.on_attach` already supports `enabled = fun(buf)` next to `has` | `lua/andrew/lsp_keymaps.lua:398-410` | the lifecycle keys can live in `lsp_keymaps.lua` without changing how `has` works (§6) |
| lazy.nvim `virtual = true` specs are not installed and not put on the runtimepath | `lazy.nvim/lua/lazy/types.lua:64`, `core/loader.lua:344,358` | the config can use a lazy spec only for its `opts` merging (§5) |
| `vim.secure.read(path)` / `vim.secure.trust` | `runtime/lua/vim/secure.lua:113,198` | project files are read through the trust prompt, as lazy does with `.lazy.lua` |

### 1. Patterns table

| Plugin | Pattern | Where (file:line) | Copy? Used here as |
|---|---|---|---|
| aerial.nvim | **Ordered backend list with fallback.** `backends = { "treesitter", "lsp", "markdown", "asciidoc", "man" }`; the first backend whose `is_supported` passes wins | `lua/aerial/config.lua:2-4`; `lua/aerial/backends/init.lua:66-79` (`get_best_backend`) | **Yes.** `languages.<lang>.providers = { "lsp", "treesitter" }` |
| aerial.nvim | `is_supported(bufnr) -> boolean, reason?`. The reason string is shown to the user | `backends/init.lua:4-9` (class), `:22-45`; `backends/lsp/init.lua:92-100` ("No LSP client found that supports symbols") | **Yes.** Every provider, pack and overlay has `is_supported`/`detect` returning `ok, reason`; checkhealth prints the reason |
| aerial.nvim | `get_status(bufnr)`: every candidate backend with `supported`, `error`, `attached` | `backends/init.lua:49-61` | **Yes.** `:Lifecycle info` and checkhealth list all providers, not only the chosen one |
| aerial.nvim | Lazy backend modules: `pcall(require, "aerial.backends." .. name)` | `backends/init.lua:13-16` | **Yes.** `lang/<name>.lua`, `packs/<name>.lua` and `providers/<name>.lua` are loaded on first use |
| aerial.nvim | Per-filetype option getter: the buffer variable `vim.b.aerial_<name>` first, then each part of a compound filetype, then the `_` key, then the default | `lua/aerial/config.lua:432-460`, applied to `backends` at `:545` | **Yes.** `vim.b.lifecycle` is the top config layer (§4.3) |
| aerial.nvim | On first attach, all supported backends are asked at once and the fastest one paints | `backends/init.lua:116-126` | **No.** Two call sources racing would build two graphs. Only the first available source runs |
| nvim-treesitter-context | One query per language under a fixed name: `vim.treesitter.query.get(lang, "context")`; a query that fails to compile gets one `notify_once` and is dropped | `lua/treesitter-context/context.lua:7,146-160` | **Yes.** Query name `lifecycle` (`queries/<lang>/lifecycle.scm`); a pack's query is `lifecycle_<pack>` |
| nvim-treesitter-context | A user query in the config's `queries/` replaces upstream; with a `;; extends` modeline it is appended to upstream instead | `~/.config/nvim/AGENTS.md:252-259` (the user's own context.scm trap) | **Yes, and document it.** Bundled queries are a base; a user file without `;; extends` replaces it |
| nvim-treesitter-context | `on_attach(buf) -> boolean` per buffer | `lua/treesitter-context/config.lua:12` | **Yes**, as `languages.<lang>.enabled = fun(buf)` |
| conform.nvim | `formatters_by_ft` (names) kept apart from `formatters` (per-name overrides) | `lua/conform/init.lua:4,7`; merged in `setup` `:66-77` | **Yes.** `languages.<lang>.packs = { mpi = true }` turns a pack on; `packs.mpi = {...}` holds its options |
| conform.nvim | A compound filetype is tried most-specific first, then each part, then `_`. A `*` entry is always added | `init.lua:223-245` (`get_matching_filetype`), `:250-286` (`list_formatters_for_buffer`) | **Yes**, for filetype → language. `_` is the fallback language (Tree-sitter-only) |
| conform.nvim | A `formatters_by_ft[ft]` value may be `fun(bufnr)` | `init.lua:276-283` | **Yes.** Any `packs` / `providers` value may be `fun(ctx)` |
| conform.nvim | `inherit = true \| "name" \| false`: an override merges into the built-in, inherits from a named one, or replaces it; a missing parent is an explicit error | `init.lua:692-750`; `types.lua:36` | **Yes.** `languages.cpp = { inherit = "c" }`; a user pack can `inherit = "openmp"` |
| conform.nvim | Availability carries a message: "Condition failed", "Command '%s' not found", "Root directory not found" | `init.lua:765-808`; `types.lua:17` (`condition`) | **Yes.** Same wording style in checkhealth |
| conform.nvim | Health: one `ok`/`warn` line per formatter, "ready (filetypes)" or "unavailable: msg"; a separate `:ConformInfo` float | `lua/conform/health.lua:30-49`, `:67` (`show_window`) | **Yes.** checkhealth plus `:Lifecycle info` for the current buffer |
| nvim-lint | `linters_by_ft` plus a `linters` table whose `__index` does `pcall(require, "lint.linters." .. key)` | `lua/lint.lua:39,162-170` | **Yes.** `registry.providers`, `.packs` and `.languages` are lazy metatables |
| nvim-lint | Compound filetypes are split and their linter sets deduplicated | `lint.lua:224-240` | Covered by conform's rule |
| nvim-lint | Plain-table adapter (`lint.Linter`: `cmd`, `args`, `parser`); users add one by assigning a table | `lint.lua:173-187` | **Yes.** Packs and overlays are plain tables; `register()` is optional |
| neotest | The adapter interface as `---@class` with async methods: `root`, `filter_dir`, `is_test_file`, `discover_positions`, `build_spec`, `results` | `lua/neotest/adapters/interface.lua` (whole file) | **Yes.** §3 follows its shape |
| neotest | `projects = { [root] = config }`: a path prefix chooses that project's adapters, else the global list | `lua/neotest/adapters/init.lua:71-80`; `lua/neotest/config/init.lua:66,483-496` (`setup_project` deep-extends with `"keep"` over the global config) | **Yes.** `opts.projects[root]` is config layer 3 |
| neotest | `consumers`: output plugins kept apart from adapters | `config/init.lua:52` | **Yes.** `views` are consumers of one result model |
| neotest | Adapters are user-built objects (`require("neotest-python")({...})`) [INFERENCE: from neotest's README, not this source] | — | **No.** A function-valued adapter list is hard to merge across lazy specs. Use names plus options tables |
| overseer.nvim | A provider has `condition = { filetype, dir }`, `cache_key`, async `generator(opts, cb)` | `lua/overseer/template.lua:11-18,33-35` | **Yes.** Scope sources, values sources and overlays use `detect` + `load(cb)` + `cache_key` |
| overseer.nvim | Provider discovery is a runtimepath glob `lua/overseer/template/**/*.lua`, recomputed only when `'runtimepath'` changes; `disable_template_modules` lists names or `^patterns` | `template.lua:83-135`; `lua/overseer/config.lua:107-117` | **Yes.** `lua/andrew/lifecycle/{lang,packs,providers,overlays}/*.lua` are discovered the same way, and `disable = { "packs.cuda" }` |
| overseer.nvim | `condition_matches` returns a reason string ("Does not match filetype …", "Not in dir …") | `template.lua:145-170` | **Yes** (same as aerial) |
| overseer.nvim | `template_timeout_ms`, `template_cache_threshold_ms`; health prints per-provider elapsed ms, "(cached)" or the error | `config.lua:118-122`; `lua/overseer/health.lua:12-60` | **Yes.** The walk has caps and timeouts; checkhealth times a probe walk |
| overseer.nvim | `add_hook_template(opts, hook)`: change any matching template after it is built | `template.lua:285-304` | **Yes** (small): `hooks.on_result(result)` runs after collapse |
| trouble v3 | `trouble.Source = { highlights?, config?, setup?, get, preview? }`; `get` may be a table of sub-sources (`lsp.incoming_calls`) | `lua/trouble/sources/init.lua:4-13,40-50` | **Yes.** The Trouble view registers a `lifecycle` source with sub-sources `paths` and `sites` |
| trouble v3 | `register(name, source)` runs `setup`, adds highlights and merges `source.config` into the defaults (a source brings its own modes); `load()` globs the runtimepath | `sources/init.lua:21-37,52-60`; `lua/trouble/config/init.lua:265-267` | **Yes.** `require("trouble.sources").register("lifecycle", …)` plus a `modes.lifecycle` it brings |
| trouble v3 | A mode inherits from another mode by name, as a chain | `config/init.lua:283-330` | Not needed |
| trouble v3 | Nested items: `item:add_child(item)` sets `item.parent` | `lua/trouble/item.lua:125-127` | **Yes.** The merged path tree maps onto Trouble items |
| trouble v3 | `lsp_incoming_calls` lists the call **sites**, one level | `lua/trouble/sources/lsp.lua:49-50,98-106` | Prior art (the doc's "one level of callers") |
| nvim-dap | `adapters[type]` is a table or a factory `fun(cb, config)`; `configurations[ft]` is a list | `lua/dap.lua:261,286,614-650` | **Partly.** A provider's `prepare`/`incoming` take callbacks, like a dap adapter factory |
| nvim-dap | `providers.configs` is a locked table of named providers (`dap.global`, `dap.launch.json`); their results are concatenated in sorted name order | `dap.lua:288-324,531-545` | **Yes.** Entry points come from several providers (language rules, packs, user list, project file), merged in a fixed order |
| nvim-dap | `enrich_config(config, on_config)`: the adapter completes the config just before it runs | `dap.lua:199,507-520` | **Yes**, as `Language.enrich(ctx)`: fill compiler flags, values file, etc. per root |
| lazy.nvim | `opts` merge across specs; `opts = function(plugin, opts)` changes the merged value; `opts_extend` concatenates list paths | `lua/lazy/core/plugin.lua:429-480` (`_values`, `opts_extend` at `:470-477`) | **Yes.** Lifecycle opts are a lazy `opts` table, so a second spec (or `.lazy.lua`) can extend it. Set `opts_extend = { "entries.add" }` |
| lazy.nvim | `.lazy.lua` found by walking up from cwd, read through `vim.secure.read`, appended last | `core/plugin.lua:21,295-319,332`; `core/config.lua:23` (`local_spec = true`) | **Partly.** It works for free, but only for the cwd at startup. A per-buffer-root project file is still needed (§4.4) |
| lazy.nvim | `virtual = true`: a spec that is never installed or put on the runtimepath | `lua/lazy/types.lua:64` | **Yes.** A virtual spec carries the opts of the module in the config dir (§5) |
| lazy.nvim | A `require` of a plugin's module loads the plugin | `core/loader.lua:531-550` (`auto_load`) | Not relevant if the module lives under `lua/andrew/` (it is always on the runtimepath) |
| user config | `has = "<method>"` gates plus `enabled = fun(buf)`, re-run on every `LspAttach` | `lua/andrew/lsp_keymaps.lua:63-80` (`M.has`), `:370-380` (`gai`/`gao`), `:398-410` (`on_attach`) | **Yes** (§6) |
| user config | Root detection spec `{ "lsp", { ".git", "lua" }, "cwd" }` with a per-buffer cache | `lua/andrew/utils/root.lua:23,111,142` | **Yes.** The project root for config layers comes from `require("andrew.utils.root").get(buf)` |

### 2. Module layout

Placement and loading are decided in §5. The tree is written as
`lua/andrew/lifecycle/`.

```
lua/andrew/lifecycle/
├── init.lua            -- setup(opts), public API: hover(), panel(), paths(), supported(buf), toggle_pack()
├── config.lua          -- defaults, layer merge (§4.3), per-(root, lang) cache, validation (vim.validate)
├── registry.lua        -- lazy metatables: languages / providers / packs / scopes / values / overlays / views;
│                       -- runtimepath discovery (overseer-style, recomputed when 'runtimepath' changes); register()
├── health.lua          -- :checkhealth andrew.lifecycle (§7)
├── commands.lua        -- :Lifecycle {hover|panel|paths|trouble|lines|winbar|strip|info|reload|pack}
├── types.lua           -- ---@class definitions only (§3)
├── core/
│   ├── async.lua       -- callback-to-coroutine helpers (no nvim-nio dependency), concurrency limiter, timeouts
│   ├── session.lua     -- one request: target, resolved config, cancellation token, timings
│   ├── walk.lua        -- breadth-first incomingCalls to the entry points: cycle guard (↺), max_depth/max_paths/
│   │                   -- max_nodes/concurrency/timeout, "+N more callers", stops on an entry rule
│   ├── entries.lua     -- entry-point rules: language + packs + user + project, merged in name order (dap pattern)
│   ├── graph.lua       -- nodes keyed by Item.key (per definition, not per name), edges carry the call sites
│   ├── paths.lua       -- enumerate entry→target paths (capped), reverse
│   ├── tree.lua        -- merge shared prefixes into one tree read from the entry point down
│   ├── collapse.lua    -- rule pipeline: same_chain, alternatives, unconditional hops, unlinked, phase badges
│   ├── narrow.lua      -- line mode: frames inside the target between its header and the cursor line
│   └── cache.lua       -- results keyed by (target key, config hash, provider generation, changedticks)
├── providers/          -- CALL SOURCES (CallSourceSurvey's slice)
│   ├── lsp.lua         -- prepareCallHierarchy + callHierarchy/incomingCalls on any client that has them
│   └── treesitter.lua  -- ripgrep for the name + Tree-sitter call-node check (Lua; anything without an LSP source)
├── lang/               -- LANGUAGE ADAPTERS (one file per language; filetypes, entries, context, symbol_key)
│   ├── fortran.lua  c.lua  cpp.lua  rust.lua  python.lua  lua.lua
├── context/            -- CALL-SITE CONTEXT (ContextQueries' slice)
│   ├── init.lua        -- frames for one site: base query + enabled packs' queries/matchers; cached per (buf, changedtick)
│   ├── matchers.lua    -- ancestor / prefix / bracket matchers (§3.4)
│   └── label.lua       -- short labels ("DO ISTEP = 24001‥124000", "MOD(ISTEP,NWRITE)=0", "CASE(2) NWriteType")
├── packs/              -- CAPABILITY PACKS (CapabilityPacks' slice)
│   ├── mpi.lua  openmp.lua  ...      -- each pack: detect + per-language queries/matchers/entries/overlays
├── scope/              -- BUILD SET AND LIVENESS (ScopeAndLiveness' slice)
│   ├── init.lua        -- mark items linked / unlinked / unknown
│   ├── make.lua  compile_commands.lua  cargo.lua      -- build-set sources
│   ├── values.lua      -- run input values (values file, namelist, user table)
│   └── guards.lua      -- evaluate a Guard against the values: true / false / nil (unknown)
├── overlays/           -- PROFILERS
│   ├── gprof.lua  mpip.lua  perf.lua  pstats.lua
└── views/              -- CONSUMERS of one Result (neotest's "consumers")
    ├── hover.lua       -- float (example UIs 1 and 2)
    ├── panel.lua       -- tree buffer: folds, <CR> jump, K guard chain, [a]/[l] filters (UI 3); shared with Code maps
    ├── virtual_lines.lua -- above the definition (UI 4)
    ├── winbar.lua      -- guard chain (UI 5)
    ├── strip.lua       -- one-step strip (UI 6)
    ├── trouble.lua     -- trouble source "lifecycle" (sub-sources: paths, sites)
    └── fzf.lua         -- fzf-lua picker over flat paths, previewing the call site

queries/<lang>/lifecycle.scm            -- base context query per language (in the config's queries/, §5)
queries/<lang>/lifecycle_<pack>.scm     -- one per pack and language (e.g. queries/cpp/lifecycle_openmp.scm)
tests/lifecycle_*_spec.lua              -- run by `make test` (tests/run_all.lua)
```

Pipeline for one request (`core/session.lua`):

```
buf,cursor ─▶ config.resolve(buf) ─▶ provider.prepare ─▶ walk (incoming, entries) ─▶ scope.mark
          ─▶ context.frames(site) ─▶ guards.eval(values) ─▶ paths ─▶ tree ─▶ collapse ─▶ overlays.join
          ─▶ hooks.on_result ─▶ view.render(Result)
```

Each stage writes into one `lifecycle.Result` (§3.1), and every view reads only
that. Later stages are optional: with no values source every `live` is nil,
with no overlay there are no numbers.

### 3. Interfaces (`types.lua`)

#### 3.1 Data model

```lua
---@alias lifecycle.Mode boolean|"auto"            -- packs, overlays, scope: on / off / detect
---@alias lifecycle.Reason string                   -- human text shown in checkhealth / :Lifecycle info

---@class lifecycle.Item                            -- one definition (not one name)
---@field key string                                -- stable identity: provider name .. uri .. "#" .. selectionRange.start.line
---@field name string
---@field kind integer                              -- vim.lsp.protocol.SymbolKind
---@field uri string
---@field range lsp.Range
---@field selectionRange lsp.Range
---@field detail? string
---@field data? any                                 -- provider round-trip data (LSP CallHierarchyItem.data)
---@field lsp? lsp.CallHierarchyItem                -- original, sent back to incomingCalls verbatim
---@field entry? lifecycle.EntryKind                -- set by core/entries.lua
---@field scope? "linked"|"unlinked"|"unknown"      -- set by scope/
---@field symbol_key? string                        -- profile join key, from Language.symbol_key (e.g. "share_eam_")

---@alias lifecycle.EntryKind "program"|"main"|"test"|"script"|"callback"|"export"|"user"|"orphan"|"external"

---@class lifecycle.Site                            -- one call, i.e. one fromRanges entry
---@field caller lifecycle.Item
---@field callee lifecycle.Item
---@field uri string
---@field range lsp.Range
---@field frames lifecycle.Frame[]                  -- innermost last; filled by context/
---@field live? boolean                             -- nil = unknown; filled by scope/guards
---@field why? string                               -- "KBOUND=2" / "not built" / "LGOT.EQ.2 is false"

---@alias lifecycle.FrameKind
---| "loop"      -- DO / for / while / loop
---| "cond"      -- IF / if / elif
---| "else"      -- ELSE arm (the negated guard chain is kept)
---| "case"      -- SELECT CASE / switch / match arm
---| "parallel"  -- !$OMP PARALLEL, #pragma omp, rayon par_iter, ...
---| "rank"      -- IF (myid == 0), comm.rank == 0
---| "period"    -- MOD(ISTEP, N) == 0, step % n == 0
---| "phase"     -- setup / step / teardown, assigned by Language.phase
---| "guard"     -- early return/cycle (best effort, see doc open question)
---| "closure"   -- call inside a lambda/closure: the path is not a direct call

---@class lifecycle.Frame
---@field kind lifecycle.FrameKind
---@field label string                              -- short text for views
---@field range lsp.Range
---@field source string                             -- "base" or pack name
---@field guard? lifecycle.Guard
---@field chain? string                             -- id shared by the arms of one IF/SELECT chain (for collapse)
---@field trips? {from?: string, to?: string, step?: string}   -- loop bounds as text
---@field period? string                            -- the N in MOD(ISTEP, N)
---@field badge? string                             -- e.g. "every 50", "KBOUND=2", "rank 0"

---@class lifecycle.Guard
---@field lang string
---@field text string                               -- source text of the condition
---@field negated boolean                           -- true on ELSE arms
---@field vars string[]                             -- identifiers in it, for joining with values
---@field node? TSNode                              -- only while the buffer is unchanged

---@class lifecycle.TreeNode
---@field item lifecycle.Item
---@field sites lifecycle.Site[]                    -- sites from the parent into this node (merged)
---@field children lifecycle.TreeNode[]
---@field paths integer                             -- paths through this node
---@field live integer                              -- of which live (nil-live counted apart in `unknown`)
---@field unknown integer
---@field flags {cycle?: boolean, truncated?: boolean, more?: integer, collapsed?: string}

---@class lifecycle.Result
---@field target lifecycle.Item
---@field line? {lnum: integer, frames: lifecycle.Frame[]}   -- line mode (UI 2)
---@field roots lifecycle.TreeNode[]
---@field hidden {item: lifecycle.Item, why: string}[]       -- "F_EAM_b not built"
---@field warnings string[]                                  -- "Liquid.f90:13 calls TEMPER with 3 arguments"
---@field stats {paths: integer, live: integer, nodes: integer, requests: integer, ms: integer, capped?: string}
---@field overlays table<string, lifecycle.ProfileData>
---@field config lifecycle.Resolved                          -- what produced it (for the header line)
```

#### 3.2 Call source (provider)

```lua
---@class lifecycle.ProviderCtx
---@field buf integer
---@field root string
---@field lang string
---@field config lifecycle.Resolved
---@field cancelled fun(): boolean

---@class lifecycle.Provider
---@field name string                                -- "lsp", "treesitter", "fortran-extras"
---@field is_supported fun(buf: integer, lang: string): boolean, lifecycle.Reason?
---@field prepare fun(ctx: lifecycle.ProviderCtx, pos: lsp.Position, cb: fun(err?: string, items?: lifecycle.Item[]))
---@field incoming fun(ctx: lifecycle.ProviderCtx, item: lifecycle.Item, cb: fun(err?: string, calls?: {from: lifecycle.Item, fromRanges: lsp.Range[]}[]))
---Optional: the whole walk in one request (the fortran engine's planned paths_to_entries,
---plugin-ideas.md:675). When present, core/walk.lua does not iterate.
---@field paths? fun(ctx: lifecycle.ProviderCtx, item: lifecycle.Item, caps: lifecycle.WalkCaps, cb: fun(err?: string, graph?: {nodes: lifecycle.Item[], edges: {from: string, to: string, ranges: lsp.Range[]}[]}))
---@field identity? fun(item: lifecycle.Item): string   -- default: uri#line (per definition, plugin-ideas.md:673)
---@field cost "local"|"rpc"                         -- "rpc" lowers default concurrency/caps
---@field invalidate? fun(root: string)              -- e.g. require("andrew.fortran.lsp_callhierarchy").invalidate (lsp_callhierarchy.lua:286)
---@field check? fun(h: lifecycle.Health)            -- extra checkhealth lines

---@class lifecycle.WalkCaps
---@field max_depth integer
---@field max_paths integer
---@field max_nodes integer
---@field concurrency integer
---@field timeout_ms integer
```

`providers/lsp.lua` options: `client = string|string[]|fun(client): boolean`
picks the client when several advertise call hierarchy (Fortran: fortls and
the in-process `fortran-extras`, `lua/andrew/fortran/lsp.lua:56,119`). Default:
the first client in `vim.lsp.get_clients({ bufnr, method = "callHierarchy/incomingCalls" })`
whose name is in the language's `lsp_clients` preference list.

#### 3.3 Language adapter

```lua
---@class lifecycle.EntryRule
---@field kind lifecycle.EntryKind
---@field query? string                    -- capture @entry in queries/<lang>/lifecycle.scm (e.g. program_statement, #[test])
---@field name? string|string[]            -- exact names ("main", "MD")
---@field pattern? string                  -- Lua pattern on the name
---@field match? fun(item: lifecycle.Item, ctx: lifecycle.ProviderCtx): boolean
---@field no_callers? lifecycle.EntryKind  -- how to tag a node the walk could not continue from: "orphan" (default) or e.g. "callback" for Lua

---@class lifecycle.Language
---@field name string                      -- "fortran"
---@field filetypes string[]               -- { "fortran", "fortran_fixed", "fortran_free" } (andrew/fortran/init.lua:6)
---@field ts_lang? string                  -- parser name if different from name
---@field inherit? string                  -- "c" for cpp (conform's inherit)
---@field defaults lifecycle.LanguageConfig        -- this language's defaults (packs, providers, scope)
---@field entries lifecycle.EntryRule[]
---@field context lifecycle.ContextSpec
---@field symbol_key? fun(item: lifecycle.Item): string     -- profile join; Fortran: name:lower() .. "_"
---@field phase? fun(frames: lifecycle.Frame[], ctx: lifecycle.ProviderCtx): "setup"|"step"|"teardown"|nil
---@field eval_guard? fun(guard: lifecycle.Guard, values: table<string, any>): boolean|nil   -- tiny per-language expression evaluator
---@field enrich? fun(ctx: lifecycle.ProviderCtx, cb: fun())         -- dap's enrich_config: per-root facts (flags, makefile)
---@field check? fun(h: lifecycle.Health)

---@class lifecycle.ContextSpec
---@field query string                     -- "lifecycle" → queries/<lang>/lifecycle.scm
---@field captures table<string, lifecycle.FrameKind>   -- e.g. { ["frame.loop"] = "loop", ["frame.cond"] = "cond" }
---@field matchers? lifecycle.Matcher[]    -- text-level rules the query cannot express
---@field label? fun(frame: lifecycle.Frame, node: TSNode, src: integer|string): string
---@field statement? string[]              -- node types counted as one statement (prefix matchers look for its previous sibling)
---@field join_continuations? boolean      -- Fortran `&` lines are joined before labelling (plugin-ideas.md:671)
```

#### 3.4 Context matchers (why three kinds)

```lua
---@class lifecycle.Matcher
---@field kind "ancestor"|"prefix"|"bracket"
---@field frame lifecycle.FrameKind
---@field node? string|string[]            -- node types to look at (ancestor/prefix) or that hold markers (bracket)
---@field open? string                     -- Lua pattern on the node text: "^%s*!%$[oO][mM][pP]%s+[pP][aA][rR][aA][lL][lL][eE][lL]"
---@field close? string                    -- "^%s*!%$[oO][mM][pP]%s+[eE][nN][dD]%s+[pP][aA][rR][aA][lL][lL][eE][lL]"
---@field text? string                     -- prefix: pattern on the directive text, e.g. "^#%s*pragma%s+omp"
---@field label? fun(text: string): string
```

- `ancestor`: a node that encloses the call (DO, IF, `for_statement`). Most
  of them come from query captures.
- `prefix`: a directive that is the **previous sibling** of the statement
  holding the call. Checked: C++ `#pragma omp parallel for` is a
  `preproc_call` sibling of the `for_statement`. The same holds for Rust
  attributes [INFERENCE].
- `bracket`: paired markers in one block, e.g. Fortran `!$omp parallel` …
  `!$omp end parallel`. tree-sitter-fortran parses these as `comment` nodes
  [INFERENCE; ContextQueries to confirm], so they are neither ancestors nor
  attached to a statement.

#### 3.5 Capability pack

```lua
---@class lifecycle.Pack
---@field name string                       -- "mpi"
---@field desc string
---@field requires? string[]                -- other packs it builds on
---@field defaults? table                   -- pack options (rank_vars, comm names, ...), user-overridable via opts.packs[name]
---@field detect? fun(ctx: lifecycle.ProviderCtx): boolean, lifecycle.Reason   -- used when the mode is "auto"
---@field languages table<string, lifecycle.PackLanguage>   -- per language; a language not listed = pack unavailable there
---@field overlays? string[]                -- overlays it makes available ("mpip")
---@field check? fun(h: lifecycle.Health, ctx?: lifecycle.ProviderCtx)

---@class lifecycle.PackLanguage
---@field query? string                     -- "lifecycle_mpi" → queries/<lang>/lifecycle_mpi.scm
---@field captures? table<string, lifecycle.FrameKind>
---@field matchers? lifecycle.Matcher[]
---@field classify? fun(frame: lifecycle.Frame, opts: table): lifecycle.Frame?   -- e.g. turn a "cond" on a rank variable into "rank"
---@field entries? lifecycle.EntryRule[]    -- e.g. a pytest pack adds test_* functions as entries
---@field labels? table<string, string>     -- call name → badge, e.g. MPI_Barrier → "sync"
```

Example `detect` rules for `"auto"` (the full set is CapabilityPacks'): mpi
when the root contains `use mpi`, `mpif.h` or `#include <mpi.h>` (one
ripgrep, cached per root), or when `compile_commands.json` names `mpicc`/`mpicxx`.
openmp when `!$omp` / `#pragma omp` appears, or `-fopenmp` / `-qopenmp` is
among the flags. The reason string records what matched ("found `use mpi` in
src/main.f90:3").

#### 3.6 Scope, values, overlays, views

```lua
---@class lifecycle.ScopeSource                -- build set (ScopeAndLiveness' slice)
---@field name string                         -- "make", "compile_commands", "cargo"
---@field detect fun(root: string): boolean, lifecycle.Reason
---@field load fun(root: string, opts: table, cb: fun(err?: string, set?: table<string, true>, info?: string))  -- absolute paths of linked files
---@field watch? fun(root: string, opts: table): string[]     -- files whose BufWritePost/fs change invalidates the set

---@class lifecycle.ValuesSource              -- the run's input values
---@field name string                         -- "table", "file", "namelist"
---@field detect fun(root: string, opts: table): boolean, lifecycle.Reason
---@field load fun(root: string, opts: table, cb: fun(err?: string, values?: table<string, any>, origin?: string))

---@class lifecycle.ProfileRow
---@field calls? integer
---@field self_pct? number
---@field total_pct? number
---@field self_s? number
---@field per_rank? number[]

---@class lifecycle.ProfileData
---@field tool string
---@field file string
---@field mtime integer
---@field by_key table<string, lifecycle.ProfileRow>   -- joined on Item.symbol_key
---@field by_site? table<string, lifecycle.ProfileRow> -- "path:line" (mpiP call sites)

---@class lifecycle.Overlay
---@field name string                         -- "gprof", "mpip", "perf", "pstats"
---@field languages? string[]
---@field detect fun(root: string, opts: table): string?, lifecycle.Reason   -- returns the file it would read
---@field load fun(file: string, opts: table, cb: fun(err?: string, data?: lifecycle.ProfileData))

---@class lifecycle.View
---@field name string
---@field open fun(result: lifecycle.Result, opts: table)
---@field update? fun(result: lifecycle.Result)   -- re-render after a toggle without a new walk
---@field close? fun()
---@field auto? {events: string[], debounce_ms: integer}   -- virtual_lines / winbar refresh on CursorHold etc.
```

#### 3.7 Health reporter

```lua
---@class lifecycle.Health                    -- thin wrapper over vim.health so adapters stay testable
---@field ok fun(msg: string)
---@field warn fun(msg: string, advice?: string|string[])
---@field error fun(msg: string, advice?: string|string[])
---@field info fun(msg: string)
```

### 4. User configuration

#### 4.1 Defaults (shape)

```lua
---@class lifecycle.LanguageConfig
---@field enabled? boolean|fun(buf: integer): boolean
---@field inherit? string
---@field providers? string[]|fun(ctx): string[]        -- priority list (aerial)
---@field lsp_clients? string[]                          -- preference among clients with callHierarchy
---@field packs? table<string, lifecycle.Mode>
---@field entries? {add?: (string|lifecycle.EntryRule)[], remove?: string[]}
---@field scope? string[]|false                          -- build-set sources, tried in order
---@field values? string[]|false
---@field overlays? table<string, lifecycle.Mode|table>
---@field walk? lifecycle.WalkCaps
---@field views? table                                   -- per-language view overrides (e.g. virtual_lines off for lua)

---@class lifecycle.Config : lifecycle.LanguageConfig
---@field languages table<string, lifecycle.LanguageConfig>   -- "_" = fallback for any other filetype (conform/aerial)
---@field packs table<string, table>                        -- per-pack OPTIONS (conform's `formatters`), not on/off
---@field collapse {same_chain: boolean, alternatives: boolean, unconditional: boolean, unlinked: "hide"|"show"|"toggle", phases: boolean}
---@field views {default: string, hover: table, panel: table, virtual_lines: table, winbar: table, strip: table, trouble: table, fzf: table}
---@field projects table<string, lifecycle.Config>         -- neotest's projects, keyed by root (~ expanded)
---@field project_file string|false                        -- ".lifecycle.lua"
---@field disable string[]                                 -- module names or ^patterns not to discover (overseer)
---@field hooks {on_result?: fun(r: lifecycle.Result): lifecycle.Result?}
```

Pack mode: `true` turns the pack on, `false` turns it off, `"auto"` runs
`Pack.detect` once per root and caches the answer with its reason. A key that
is not set takes the language adapter's default. A pack that is on but has no
`languages[lang]` entry gives one warning in checkhealth; nothing breaks.

#### 4.2 Example: `lua/andrew/plugins/lifecycle.lua`

```lua
-- Function lifecycle view (lua/andrew/lifecycle/). A virtual spec: nothing
-- is installed; the spec only carries opts so they merge across specs
-- and .lazy.lua like any plugin's (lazy core/plugin.lua:429-480).
return {
  name = "andrew-lifecycle",
  virtual = true,
  event = "VeryLazy",
  cmd = "Lifecycle",
  opts_extend = { "entries.add" },
  opts = {
    walk = { max_depth = 12, max_paths = 64, max_nodes = 400, concurrency = 8, timeout_ms = 5000 },
    languages = {
      fortran = {
        -- fortran-extras serves call hierarchy in-process (fortran/lsp.lua:119); fortls is not asked.
        providers = { "lsp" },
        lsp_clients = { "fortran-extras" },
        packs = { mpi = true, openmp = "auto" },
        scope = { "make" },
        values = { "file" },
        overlays = { gprof = "auto", mpip = "auto" },
      },
      c = { packs = { openmp = "auto", mpi = "auto" }, scope = { "compile_commands" }, overlays = { perf = "auto" } },
      cpp = { inherit = "c", packs = { openmp = true, mpi = false } },  -- C++ with OpenMP only
      rust = { packs = { rayon = "auto", tokio = "auto" }, scope = { "cargo" } },
      python = { lsp_clients = { "ty" }, packs = { mpi4py = "auto", pytest = true }, overlays = { pstats = "auto" } },
      -- lua_ls has no callHierarchyProvider (probed): Tree-sitter + ripgrep source.
      -- Keymaps/autocmds/user commands count as entry points ("callback").
      lua = { providers = { "treesitter" }, packs = { nvim = true } },
      _ = { enabled = false },             -- other filetypes: off
    },
    packs = {                              -- options only; on/off lives under languages.*.packs
      mpi = { rank_vars = { "myid", "mypid", "rank", "my_rank" }, root_rank = 0 },
      openmp = { show_clauses = false },
    },
    collapse = { same_chain = true, alternatives = true, unconditional = true, unlinked = "toggle", phases = true },
    views = {
      default = "hover",
      hover = { border = "rounded", max_width = 90 },
      panel = { backend = "native", position = "right", width = 72 },   -- "trouble" uses the trouble source
      virtual_lines = { enabled = false },                               -- toggled by <leader>uv
      winbar = { enabled = false },                                      -- toggled by <leader>uB
    },
    projects = {
      ["~/Desktop/QCGD-Code"] = {
        entries = { add = { "MD" } },
        languages = { fortran = { packs = { openmp = false } } },        -- QCGD has no !$OMP
      },
    },
    project_file = ".lifecycle.lua",
  },
  config = function(_, opts)
    require("andrew.lifecycle").setup(opts)
  end,
}
```

#### 4.3 Layers (low → high), resolved per (buffer root, language), cached

1. Built-in: `Language.defaults`, then the module defaults.
2. `opts` (lazy-merged across specs and `.lazy.lua`). `languages[lang]`
   wins over `languages._`. `inherit` copies the parent language's table
   first (conform `init.lua:707-735`).
3. `opts.projects[root]`, where the key is the longest prefix of the buffer's
   root (neotest `adapters/init.lua:71-80`).
4. The project file `<root>/.lifecycle.lua`, read with `vim.secure.read`.
   An untrusted file is skipped and checkhealth says so.
5. Session state: `:Lifecycle pack openmp off`, view toggles, and
   `vim.b.lifecycle` (aerial's buffer-variable pattern, `config.lua:432-460`).

Merging uses `vim.tbl_deep_extend("force")`. Lists are replaced, except
`entries.add`, which is concatenated (the same rule as lazy's `opts_extend`).
The root comes from `require("andrew.utils.root").get(buf)` (`utils/root.lua:142`).
The cache is invalidated by: BufWritePost on the project file or on a scope
source's `watch` files, `:Lifecycle reload`, and a `DirChanged` that changes
the root.

#### 4.4 Project file: `<root>/.lifecycle.lua` (QCGD example)

```lua
return {
  entries = { add = { "MD" } },
  languages = {
    fortran = {
      packs = { mpi = true, openmp = false },
      scope = { "make" },
      values = { "table" },
      overlays = { gprof = true, mpip = false },
    },
  },
  scope = { make = { makefile = "code/Makefile", var = "OBJS" } },   -- plugin-ideas.md:669 (lines 33-38)
  values = {
    table = {
      origin = "md.input (production)",
      KPOT = 9, KBOUND = 0, LGOT = 0, NWRITE = 1000, NWriteType = 2, LRVE = 1,
      ISTEP = { from = 24001, to = 124000 },
    },
  },
  overlays = { gprof = { file = "profiling/gprof-4rank-500step.txt" } },
}
```

Why not `exrc`: `'exrc'` is off in this config (checked: `vim.o.exrc == false`),
and an exrc file runs arbitrary editor code, not just config. `.lazy.lua` also
works (it is layer 2), but lazy reads it once, for the cwd at startup
(`core/plugin.lua:295-319`). A session that opens buffers under two project
roots needs a lookup per root, which only layer 4 provides.

### 5. Where it lives and how it loads

| Option | For | Against |
|---|---|---|
| **A. `lua/andrew/lifecycle/` + virtual lazy spec (recommended)** | Same layout as `andrew/fortran/` and `andrew/vault/` (AGENTS.md:73-118). Always on the runtimepath, so `:checkhealth andrew.lifecycle` always works (verified). Queries go in the existing `queries/<lang>/` with a new name, so no clash with `context.scm`/`highlights.scm`. Tests fit `tests/run_all.lua` | Module name `andrew.lifecycle.*`; moving it out later means renaming modules |
| B. Standalone dir (`dir = stdpath("config") .. "/lifecycle.nvim"`) with `lua/lifecycle/` | Ready to publish; generic `require("lifecycle")` | Lazy-loaded, so checkhealth finds nothing until something loads it (verified with trouble). Its own `queries/` and `doc/` would duplicate config conventions. AGENTS.md:911-937 allows `dir`, but no current module uses it |

With A, `setup()` only stores the options, creates `:Lifecycle` and the
autocmds. No adapter is required until the first request. `supported(buf)`
must stay cheap: it maps the filetype to a language name and calls
`Provider.is_supported`. When it runs before `VeryLazy` (fortran-extras can
attach on FileType first), it uses the defaults; `setup` is idempotent.

Keep the plugin generic. The only user-specific glue is one optional provider
in the Fortran tree, `lua/andrew/fortran/lifecycle_provider.lua`. It calls
`lsp_callhierarchy.prepare/incoming` (`lsp_callhierarchy.lua:617,676`) directly,
with no LSP round trip, and later `paths_to_entries`. It is registered through
`require("andrew.lifecycle").register("providers", "fortran-extras", …)`. The
generic `lsp` provider already works against fortran-extras, so this provider
is an optimisation, not a requirement.

### 6. Fit with the user's conventions

- **opts over config.** All settings are in `opts`; `config` is a single
  `setup(opts)` call (AGENTS.md:885-909).
- **Gated keymaps.** These go in `lua/andrew/lsp_keymaps.lua` next to
  `gai`/`gao` (`:370-380`). A `has = "callHierarchy/incomingCalls"` gate
  would be wrong for Lua (lua_ls lacks it), so the gate is the existing
  `enabled` hook (`:401-402`):

  ```lua
  local function lifecycle(view)
    return function() require("andrew.lifecycle").open(view) end
  end
  local function lifecycle_ok(buf) return require("andrew.lifecycle").supported(buf) end
  { "gal", lifecycle("hover"), desc = "Lifecycle (hover)", enabled = lifecycle_ok },
  { "gaL", lifecycle("panel"), desc = "Lifecycle (panel)", enabled = lifecycle_ok },
  ```

  `tests/lsp_keymaps_gated_spec.lua:218-233` checks only `has` strings, so it
  needs no change. Add a `tests/lifecycle_keys_spec.lua` for the
  `supported()` gate (a Lua buffer binds through the Tree-sitter provider; a
  markdown buffer does not). `K` stays hover docs (plugin-ideas.md:688).
- **Toggles** use snacks (`Snacks.toggle.new{…}:map(key)`, like
  `plugins/snacks.lua:491-492`): `<leader>uv` virtual lines, `<leader>uB`
  winbar guard chain. Both keys are free (every `<leader>u*` key was listed).
- **Trouble** keeps the `<leader>x` group (AGENTS.md:243-246, 397). Add
  `<leader>xc` "Lifecycle paths (Trouble)" (free: used are xd xe xE xf xF xl
  xq xt xw). `views/trouble.lua` calls `require("trouble.sources").register("lifecycle", src)`
  when `trouble` loads (`sources/init.lua:21-37`), with `src.config.modes.lifecycle`.
  The nesting uses `item:add_child` (`item.lua:125-127`).
- **fzf-lua** gets a flat "all paths" picker (`views/fzf.lua`, `fzf_exec`
  with the builtin previewer at the call site), reachable as
  `:Lifecycle paths`. It is like `gai` but for whole paths.
- **which-key:** `ga` group descriptions come from the `desc` fields; nothing extra.
- **Docs:** add a row to the AGENTS.md LSP keymap table and a Project
  Structure entry, plus a CONTEXT.md glossary section (terms: *Entry point*,
  *Call site*, *Frame*, *Guard chain*, *Pack*, *Live path*, *Build set*).
  That file is "the language used when discussing this configuration's own
  features".

### 7. `:checkhealth andrew.lifecycle` design

The order follows conform (one line per adapter, ready or unavailable with a
reason) and overseer (timing, cached). Every section starts with
`vim.health.start`.

```
andrew.lifecycle:                                                   2 ⚠️

Core ~
- ✅ OK Neovim 0.13.0 (needs 0.11+)
- ✅ OK setup() ran; options from: lazy opts, projects["~/Desktop/QCGD-Code"], .lifecycle.lua (trusted)
- ✅ OK ripgrep 14.1.0 (treesitter provider)
- ℹ️ Discovered: 6 languages, 2 providers, 7 packs, 3 scope sources, 3 values sources, 4 overlays
- ⚠️ WARNING disable = { "packs.cuda" } matches no module
  - ADVICE: check the name against `:Lifecycle info modules`

Languages ~
- ✅ OK fortran (fortran, fortran_fixed, fortran_free): providers lsp[fortran-extras] ✓; query lifecycle ✓; entries 2 rules
- ✅ OK cpp (inherits c): providers lsp[clangd] ✓; query lifecycle ✓
- ✅ OK python: providers lsp[ty] ✓ (pylsp has no callHierarchyProvider)
- ✅ OK lua: providers treesitter ✓ (lua_ls has no callHierarchyProvider)
- ⚠️ WARNING rust: providers lsp ✗ "no attached client advertises callHierarchy/incomingCalls" (checked on: no rust buffer open)
  - ADVICE: open a .rs file and rerun; rust_analyzer comes from rustaceanvim
- ❌ ERROR c: query lifecycle failed to compile: Invalid node type "do_loop" at 3:2
  - ADVICE: a user query in ~/.config/nvim/queries/c/lifecycle.scm without `;; extends` replaces the bundled one

Packs (current buffer root: ~/Desktop/QCGD-Code) ~
- ✅ OK mpi: on (project file) · fortran ✓ c ✓ cpp ✓ python ✓(mpi4py)
- ✅ OK openmp: off (project file); auto would say: no `!$omp` found
- ℹ️ openmp for cpp: auto → on: "-fopenmp in compile_commands.json"   (other roots, cached)
- ⚠️ WARNING rayon: on for rust but no queries/rust/lifecycle_rayon.scm

Scope and values ~
- ✅ OK make: code/Makefile, 93 linked files (OBJS, lines 33-38); 4 project files not linked
- ✅ OK values: table "md.input (production)", 7 names
- ℹ️ guards: 0 unknown names on the last result

Overlays ~
- ✅ OK gprof: profiling/gprof-4rank-500step.txt (2026-11-20), 117 symbols joined, 0 unmatched
- ℹ️ mpip: off

Probe (current buffer, cursor procedure) ~
- ✅ OK walk SHARE_EAM: 5 requests, 3 paths, 1 live, 12 ms (cached: no)
```

Rules:

- Probing is opt-in for expensive work. The "Probe" section runs one capped
  walk (`max_nodes = 50`, `timeout_ms = 2000`) only when the current buffer is
  supported. It waits with `vim.wait` the way overseer's health does
  (`health.lua:20-33`) and warns on timeout.
- A pack that is on, or `"auto"` that detected on, but unavailable for the
  language is a WARNING. A query that fails to compile is an ERROR, because a
  failed query loses all context for that language (treesitter-context
  behaves the same, AGENTS.md:252-259).
- `:Lifecycle info` is the floating per-buffer version (conform's
  `show_window`, `health.lua:67`). It shows the resolved layer stack for the
  current buffer: which layer set each pack mode, the provider chosen and
  why, and the root.

### 8. Open risks

- **Async without a library.** nvim-nio is installed only as a dap-ui
  dependency. `core/async.lua` uses plain callbacks plus a semaphore; walks
  on rpc providers must stay capped and cancellable (plugin-ideas.md:686-687).
- **Identity across providers.** Items are keyed per definition (uri + line),
  so a re-walk after an edit that shifts lines misses the cache. Accepted:
  the cache is per changedtick anyway.
- **Choosing among LSP clients.** fortls and fortran-extras both attach to
  Fortran, but only fortran-extras advertises call hierarchy. Elsewhere two
  clients may both advertise it (e.g. if pylsp gains it next to ty), so
  `lsp_clients` decides. With no preference set, the first client wins and
  checkhealth names it.
- **Packs that cut across languages** (MPI in Fortran, C and Python) keep one
  module with a per-language table. Pack authors must state which languages
  they cover, or checkhealth cannot warn.
- **`.lazy.lua` and the project file both exist.** Both are allowed. They are
  layers 2 and 4, and `:Lifecycle info` shows which layer set what.
- **Lua entries** (keymaps, autocmds, user commands as `callback` entries)
  rely on the treesitter provider recognising
  `vim.keymap.set(…, fn)`/`nvim_create_autocmd(…, {callback = fn})`. Callbacks
  stored in tables still end a path early ("no known caller" ≠ unused,
  plugin-ideas.md:683-685).
- **Not verified here:** rust-analyzer's call hierarchy (rustaceanvim was not
  started in the probe), tree-sitter-fortran's node for `!$omp`, and Trouble's
  rendering of deep `add_child` trees beyond symbols mode.


## Appendix B. Call sources (measured)

Probed 2026-11-26, headless (`nvim --headless --clean -l probe.lua`, servers started with
`vim.lsp.start`, timed with `client:request_sync`). Scratch harness in /tmp (deleted afterwards).
"first" is the first request after the server reported idle; "later" is the same request again.
The "ready" times below are upper bounds, because the harness also waited out an idle window.

### 1. What the user's config actually starts

| Language | Clients attached (config evidence) | callHierarchy? |
|---|---|---|
| Lua | `lua_ls` (lspconfig.lua:413-460, 678); lazydev supplies libraries | **no** |
| Python | `pylsp` (579-604, 685, from PATH = mason), `ty` + `ruff` (mason-managed, 696-708). `pyright` is configured (554-571) but never enabled. `basedpyright-langserver` is installed in conda but not configured | ty: **yes**; pylsp: no |
| Rust | rustaceanvim (`plugins/rustaceanvim.lua:72`, no `cmd`, so `rust-analyzer` from PATH). init.lua:7-8 puts mason's bin first, so **mason RA 0.3.3130-standalone** runs, not rustup RA 1.93 [INFERENCE: rustaceanvim's default cmd resolves through PATH] | yes |
| C/C++ | `clangd` 23.1.0 (mason-managed), plus `ctags_lsp` (620-653: completion, definitions, symbols only) | clangd: yes |
| Fortran | `fortls` 3.2.x (536-547) + in-process `fortran-extras` (`fortran/lsp.lua:119` advertises `callHierarchyProvider`; handlers at lsp.lua:190-212 → `lsp_callhierarchy.lua`) | fortls: **no**; extras: yes |

`gai`/`gao` are already gated on `callHierarchy/incomingCalls` (lsp_keymaps.lua:371-379), so in
Lua and under pylsp alone they are never bound.

### 2. Per-language capability table (measured)

Projects: nvim config (578 Lua files, 8.4 MB), `~/src/qutebrowser` (452 .py, 4 MB),
`~/Desktop/Personal-Projects/Omarchy-Style-Monitor-Manager` (11 .rs, 2.8 kLOC), a scratch C++
project with a compile_commands.json, QCGD `code/` (93 Fortran files, 0.6 MB).

#### Lua: lua_ls 3.14.0 (sumneko)

- `callHierarchyProvider: false`; `prepareCallHierarchy` → MethodNotFound. Ready after ~23 s
  ("Loading workspace" then "Diagnosing").
- `references` (includeDeclaration=false): first 92-365 ms, later 8-77 ms.
  - `scan.project_root` (`M.f` across `require`): **15/15**, including the inline
    `require("andrew.fortran.scan").project_root(...)` forms (ftnchek.lua:272, lsp.lua:411) and one
    in tests/.
  - `scan.nesting_depths`: 4 (2 real callers + 2 in a busted spec).
  - local `poskey`: 2/2.
  - callback-only `refresh_unless_text_or_off`: 2 refs, both `callback = fn` (md_render_math.lua:3097/3102).
    Tree-sitter classifies these as `ref`, not `call`.
  - **Miss:** `function Conv:eat()` (render.lua:646, `local Conv = {}; Conv.__index = Conv`) →
    `references` returns `null`; there are 14 `:eat()` calls. Unannotated metatable classes are not
    followed [cause INFERENCE].
  - **Dead end:** `fortran/lsp.lua:203` `p.incoming(params, cb)`, where
    `p = provider("lsp_callhierarchy")` = `pcall(require, "andrew.fortran." .. mod)` (lsp.lua:162).
    A string-built `require` is invisible to lua_ls, so the walk stops at `M.incoming`/`M.prepare`.
- A references-plus-Tree-sitter walk to the roots (below): 14 requests in 1.5 s
  (`nesting_depths`); 38 requests in 5.5 s (`project_root`); about 145 ms per level-node.
- Roots it reached: `callback` (autocmd), `config` (lazy spec), `run_config` (tests/), plus the
  dynamic-require dead ends above.

#### Python

| | ty 0.0.110 | basedpyright 1.39.6 | pylsp 1.15.0 (jedi 0.20) | pyright 1.1.407 |
|---|---|---|---|---|
| callHierarchyProvider | **yes** (added in astral-sh/ruff#25338, <https://github.com/astral-sh/ruff/pull/25338>; issue <https://github.com/astral-sh/ty/issues/1976>) | yes | no (MethodNotFound) | advertised |
| ready | ~3 s, no progress | ~5 s | ~4.5 s | prepare and references both timed out at 30 s in this harness, cause unknown; not enabled by the user |
| incoming, first / later | 93 / 7 ms (`utils.elide`); 8-70 ms first otherwise | 1614 / 81 ms; 107-178 / 63-71 ms | n/a; `references` 0.6-5.4 s first, ~0.5 s later | — |
| `utils.elide` (10 sites, 5 modules + tests) | 10/10 | 10/10 | refs 10/10 | |
| base method via `super()._on_load_finished` | 2/2 | 2/2 (x2 fromRanges each) | refs 2 | |
| `self._cntwidget(...)` (4 self calls) | 4/4 | — | — | |
| slot passed to `signal.connect(self._on_config_changed)` | **0** (not a call) | **1** (`__init__`; counts references) | refs 1 | |
| `functools.partial(self._tab_close, …)` | **0** | **1** (`tab_close`) | refs 1 | |
| `@cmdutils.register` command `tab_close` | 0 (no static caller: an entry) | 0 | 0 | |
| walk from `elide` to the roots | 68 requests, **2.25 s**, depth 7, 43 roots (stops at Qt slots) | 159 requests, **36.7 s**, depth 12, 84 roots, reaches `(module) qutebrowser.py` and `(module) __main__.py` | refs walk capped at 40 requests: 34.7 s | |

- ty reports `detail` = dotted module path (`qutebrowser.browser.commands`) and a range that
  includes the decorators (`tab_close` item starts at line 239, its `@cmdutils.register`).
- basedpyright represents module-level callers as items named `(module) <file>`, which marks an
  entry point for free.

#### Rust: rust-analyzer

| | rustup RA 1.93.0 | mason RA 0.3.3130-standalone (the one nvim runs) |
|---|---|---|
| ready (until `cargo check` finished) | ~9.6 s | ~11.5 s |
| `reconcile` (2 sites in a `loop` in `watch`) | 1 caller x2 ranges; 2.2 ms | same |
| `edid::parse` (1 prod + 6 inside `assert!` in `#[test]`s) | 5 callers, 7 ranges; 100 / 15 ms | same, 39 / 1.4 ms |
| `Identity::compare` (1 prod + 4 inside `assert_eq!` in `#[cfg(test)] mod tests`) | **5/5** | **1/5**. `references` from the call site at model.rs:241 also returns 0 and prepare returns nothing, so method calls inside std macros in the test module are unresolved [cause INFERENCE: sysroot/std mismatch of the standalone build] |
| `impl Display for Mode::fmt` (only reached via `format!`/`{}`) | 0 callers; **8.1 s first**, 1.0 s later | 0; 3.1 s / 0.27 s |
| `fn one()` named only in `#[serde(default = "one")]` | 0 | 0 |
| walk to the roots | 36-41 requests, 200-264 ms; roots `main` + `#[test]` fns | 36-38 requests, 95-113 ms |

- Closures: a call inside `std::thread::spawn(move || …)` is attributed to the enclosing named fn.
- Entry points: `experimental/runnables` (an RA extension; rustaceanvim's `:RustLsp runnables`
  uses it) answers per file in about 8 ms: `run monman @54` (main), each `test … @line`, and
  `test-mod`. A ready-made entry recogniser.

#### C/C++: clangd 23.1.0 (scratch project, compile_commands.json, `-fopenmp`)

- `callHierarchyProvider: true`; ready ~2 s; incoming 0.7-1.9 ms; walk from `compute`:
  7 requests, 4.8 ms, root `main`.
- Direct calls: yes. Calls inside `#pragma omp parallel for` are attributed to the enclosing
  function `run`.
- Via a macro (`#define CALL_STEP(x) step(x)`): counted (`run` x2 = direct + macro).
- Lambda body `[&](int k){ compute(k); }`: attributed to the enclosing `run`.
- Template `tmpl<double>`: yes.
- **Function pointer / std::function:** `handler`'s only incoming is `run`, at the
  *address-taken* site (`void (*cb)(int) = handler;` main.cpp:15), not at `cb(i)`. clangd builds
  incoming calls from references whose container is a function [INFERENCE from behaviour]. The
  path is kept, but the site points at the registration.
- **Virtual:** `Derived::f` gets `run` (`b->f(i)` through `Base*`).
- Without a compile database, only open files are indexed: call-graph.nvim's FAQ reports
  incomplete graphs, <https://github.com/ravenxrz/call-graph.nvim>. QCGD's `profiling/mpiprof.c`
  has no compile_commands.json. [INFERENCE for QCGD]

#### Fortran

- **fortls:** `callHierarchyProvider: false` (MethodNotFound). `references`: 22-58 ms. It
  **ignores `includeDeclaration=false`**: every answer contains the definition line *and* the
  `END SUBROUTINE name` line (SHARE_EAM: 6 = 4 calls + Share-EAM.f90:3 + :117; TEMPER: 11 = 9 + 2).
  An unfiltered references walk therefore never reaches a root (each unit "calls" itself), so the
  adapter must drop references inside the target's own definition. With that filter, the walk
  costs 5-12 requests and 0.15-0.45 s.
- **fortran-extras (in-process, `lsp_callhierarchy.lua`):**
  - prepare: 1-2.4 ms. First `incoming`: 91 ms (builds the index). Later: 0.17-0.4 ms.
  - Whole walk to the roots: SHARE_EAM 8 requests in 6 ms (roots `MD`, `F_EAM_b`); TEMPER
    10 requests in 16 ms (roots `MD`, `Liquid`); NbList_MPI 3 requests in 0.8 ms.
  - Matches the doc's 2026-11-26 table: 26-66 ms first, 0.35 ms later.
  - `item.data` = `{lname, kind, root, path, lnum, col}` (lsp_callhierarchy.lua:429-449) is
    the per-definition identity the lifecycle view needs.
- **Pure Tree-sitter (tags.scm from the grammar repo):** gives the same caller sets as
  fortran-extras (TEMPER 9 sites: Main x6, Collect, Symmetry, Liquid; SHARE_EAM 4; NbList_MPI 2).
  It matches 117 definitions, but `call_expression` also matches every array index: 7,590
  "calls" over 454 distinct names. Filter call names against the definition set, which is the
  engine's trap 1.

### 3. Fallbacks without call hierarchy: cost and quality

#### 3a. `textDocument/references` + Tree-sitter enclosing function

Algorithm (implemented in the probe, about 100 lines):

1. Request references (includeDeclaration=false). Then drop any reference inside the target's
   own definition node; fortls needs this.
2. For each location, parse the file (cache it per file and `changedtick`), then
   `root:named_descendant_for_range(row, col, row, col)`.
3. Walk `:parent()` up to the first function-like node that has a name:
   - lua: `function_declaration`; also `function_definition` when its parent is
     `expression_list` < `assignment_statement`, or a table `field`.
   - python: `function_definition` (`lambda` is anonymous).
   - rust: `function_item` (`closure_expression` is anonymous).
   - c/cpp: `function_definition` → declarator chain (`lambda_expression` is anonymous).
   - fortran: `subroutine`/`function`/`program`/`module_procedure` → `*_statement` → `name`.
4. Anonymous function nodes are counted as `anon_hops`. The edge is attributed to the nearest
   *named* ancestor and marked "via callback/closure".
5. Nothing found → `<top level>` (module scope: a root).
6. Classify the site: climb access nodes (`dot_index_expression`, `method_index_expression`,
   `attribute`, `field_expression`, `scoped_identifier`, `qualified_identifier`). If the parent is
   a call node (`function_call`, `call`, `call_expression`, `subroutine_call`,
   `macro_invocation`) and we are its callee, the site is `call`; otherwise it is `ref`
   (callback registration, fn pointer, `partial`, connect).
   - This separated the autocmd `callback = fn` and the C `cb = handler` correctly.
7. The next level queries the caller's *name node*. For `M.foo` / `Conv:eat`, take the rightmost
   identifier (`field`/`method`), or the server answers for `M`.

Cost (Tree-sitter half): 0.4-43 ms per reference set, dominated by first parses (≈ 8 MB/s;
200 KB in 35 ms). The server half is above: lua_ls ~145 ms/node, fortls ~35 ms/node,
pylsp ~870 ms/node (unusable for whole walks).

Caveat: LSP columns are UTF-16 by default, Tree-sitter's are bytes. Convert with
`vim.str_byteindex` (the probe only saw ASCII).

#### 3b. Pure Tree-sitter + ripgrep (no server)

Whole-repo index (parse every file, run the tags query, resolve each call's enclosing function
by walking parents), measured:

| repo | files / bytes | parse | query | enclose | total | defs / call sites |
|---|---|---|---|---|---|---|
| nvim config (Lua) | 578 / 8.4 MB | 0.95 s | 0.84 s | 0.93 s | **2.9 s** | 5,043 / 55,836 |
| qutebrowser (Python) | 452 / 4.1 MB | 0.57 s | 0.48 s | 0.38 s | **1.55 s** | 8,601 / 34,423 |
| QCGD (Fortran) | 93 / 0.6 MB | 0.11 s | 0.08 s | 0.16 s | **0.41 s** | 117 / 7,590 (array refs) |
| Omarchy (Rust) | 11 / 0.1 MB | 18 ms | 16 ms | 15 ms | **69 ms** | 269 / 1,111 |

- On-demand per name: `rg -w name` ~10 ms over the config, then parse only the hit files
  (6-35 ms). Under 50 ms per level, so never index the whole repo up front.
- `enclose` can be made one pass per file (sort sites, single DFS) instead of a parent walk per
  site [not measured].
- Quality, all from the same runs:
  - Lua: `project_root` 15/15, `eat` 14/14 (better than lua_ls here), callbacks 0 (correct:
    they are not calls).
  - Python: `elide` 10/10.
    - Name-only collisions: `_on_config_changed` has 13 defs; the 2 "callers" found are in
      test_loader.py, the wrong target.
    - `_on_load_finished` (5 defs): webkittab.py:969 attributed to the base, which is wrong (it is
      the override).
    - `partial(self._tab_close)` is missed (it is not a call).
  - Rust: `parse` 4/7 and `compare` 1/5. **Calls inside macro token trees (`assert!`,
    `assert_eq!`) are invisible to Tree-sitter.** Trait dispatch: 0.
- Queries: aider's tags.scm for lua/python/rust/c/cpp
  (<https://github.com/Aider-AI/aider/tree/main/aider/queries/tree-sitter-language-pack>; no
  Fortran). Upstream grammar `queries/tags.scm` exists for all five, including tree-sitter-fortran
  (<https://github.com/stadelmanma/tree-sitter-fortran/blob/master/queries/tags.scm>:
  `subroutine_call` / `call_expression` → `@reference.call`).
  - Parsers live in `~/.local/share/nvim/lazy/nvim-treesitter/parser/*.so` (master branch,
    treesitter.lua:16). Neovim bundles c and lua.
- caller.nvim (<https://github.com/Sushants-Git/caller.nvim>) has the same two engines.
  - LSP engine: `incomingCalls`, else `references` + `documentSymbol`, and it adds non-call
    references as `ref` rows (route handlers).
  - Grep engine: ripgrep + Tree-sitter, TypeScript only; it resolves receivers by following
    imports.
  - Its row vocabulary is reusable: `ref`, `‹module scope›`, `›callback`, `unresolved`.

#### 3c. ast-grep

`/usr/bin/sg` on this machine is `newgrp`; ast-grep is **not installed** for Neovim. The harness's
own ast-grep 0.50 took 0.49 s wall (3.2 s CPU) for `$M.project_root($$$A)` over the config
(15 hits) and 0.11 s for `$O.elide($$$A)` on qutebrowser (9 hits). It is no better than
rg + Tree-sitter, adds a dependency, and has no Fortran. Not recommended.

#### 3d. Universal Ctags 6.1.0

- `ctags -R --fields=+neKZS --extras=+r`: config 89-107 ms (6,607 tags), QCGD 36 ms,
  Omarchy 12 ms. qutebrowser took 2.3 s because it also indexed the venv.
- **Definitions only**: no call references for any of the five languages.
- `end:` lines only for Python and C/C++ (Lua, Rust and Fortran give none).
- Lua scoping is lossy: `M.project_root` becomes `project_root` with scope `M`.
- Useful at most as a cheap def index (name → file:line for entry candidates); never as an edge
  source. The user's own `ctags_lsp` comment (lspconfig.lua:629-648) already records its
  single-file scoping.

### 4. Recommended source stack

#### Edge record (one per call *site*, because labels are per site)

```lua
---@class lc.Def                       -- a node
---@field id string                    -- provider-stable identity: uri .. "#" .. sel.start (Fortran: data.path..":"..data.lnum)
---@field name string
---@field container? string            -- ty detail (module path), clangd detail (class), RA signature
---@field kind integer                 -- LSP SymbolKind
---@field uri string
---@field range lsp.Range              -- whole body, needed for context labelling
---@field sel lsp.Range                -- the name; next-level requests use this position
---@field lang string
---@field item? lsp.CallHierarchyItem  -- opaque round-trip (keeps item.data, e.g. fortran-extras identity)
---@field entry? {kind: "main"|"program"|"test"|"module"|"callback"|"command"|"export", why: string}
---@field status? "linked"|"unlinked"|"orphan"   -- filled by packs (Makefile link set etc.)

---@class lc.Edge
---@field caller lc.Def
---@field callee lc.Def
---@field uri string                   -- caller's document (LSP fromRanges semantics)
---@field range lsp.Range              -- the site
---@field kind "call"|"ref"|"dispatch"|"macro"|"module"
---           -- ref: callback/fn pointer/partial/connect; dispatch: super()/virtual/trait;
---           -- module: top-level site (caller is the file)
---@field via? "closure"|"callback"    -- site inside an anonymous fn attributed to its named parent
---@field confidence "exact"|"resolved"|"name"|"guess"
---           -- exact: semantic incomingCalls; resolved: server references + TS enclose;
---           -- name: name-only TS/rg with 1 def; guess: name-only with N>1 defs (store n_defs)
---@field source string                -- "lsp:ty", "lsp-refs:lua_ls", "ts", "fortran-extras"
---@field n_defs? integer
```

#### Provider interface

```lua
---@class lc.Provider
---@field id string
---@field available fun(buf: integer): boolean        -- e.g. a client with the method, parser present
---@field prepare fun(buf: integer, pos: lsp.Position, cb: fun(err, defs: lc.Def[]))
---@field incoming fun(def: lc.Def, cb: fun(err, edges: lc.Edge[]))
---@field paths? fun(def: lc.Def, opts: {max_depth: integer, max_nodes: integer}, cb)  -- whole walk in one call (fortran-extras' planned paths_to_entries)
---@field cost "local"|"request"|"slow"                -- the walker's concurrency/caps key off this
```

Plus `lc.EntryRecognizer = fun(def: lc.Def, ctx): lc.Def.entry|nil`, per language and per
pack, run on every node with no incoming edges *and* on every node (tests/commands can have
callers).

#### Walker policy

- **Primary:** the first `available` provider in the stack answers `incoming`.
- **Dead-end probe:** when the primary returns 0 edges, run the next, ref-capable provider for
  that node only. Its non-call references turn the node into "entry via callback/registration"
  rather than "unused". Covered cases:
  - Qt `connect`, autocmd `callback =`, `partial`, C fn pointers;
  - Rust trait impls (`fmt`): attach a `dispatch` note instead of a parent.
- **Name fallback is opt-in and labelled `name`/`guess`**, never silently merged. Show
  `n_defs` when > 1.
- **Caps** (the measured costs above): `cost="slow"` providers (basedpyright, pylsp refs,
  lua_ls refs) get depth ≤ 6, ≤ 40 requests, 2 in flight, and a "+N more" row; `local`
  providers walk fully.
- **Self-filter:** drop sites inside `callee.range` unless the site's own enclosing def is the
  callee *and* it is not on the header/END line (recursion is real). This is needed for fortls.

#### Per-language order

| Language | 1 (primary) | 2 (dead-end probe / augment) | 3 (opt-in name fallback) | Entry recognisers |
|---|---|---|---|---|
| Fortran | `fortran-extras` CH (local; 0.2 ms/level; `paths` once built) | fortls `references` + TS enclose, self-filtered (procedure pointers, `EXTERNAL` dummy args) | TS tags filtered by the def set | `PROGRAM` unit; orphans vs unlinked from the Makefile pack |
| C/C++ | clangd CH (requires compile_commands.json; else warn) | clangd `references` (sites already include address-taken) | TS tags + rg | `main`; address-taken/`pthread_create`/`signal` sites → `callback`; `__attribute__((constructor))`; the MPI/OpenMP packs only *label* sites |
| Rust | rust-analyzer CH | RA `references` (catches `fn` items passed as values) | TS (misses macro bodies, so low value) | `experimental/runnables` (main/test/bench, 8 ms/file); `#[tokio::main]`; trait-impl methods (`fmt`, `drop`, `next`, `deref`) → entry kind `trait` (invoked by the language) |
| Python | ty CH (fast: 7-93 ms; calls only) | ty `references` + TS enclose (signal `connect`, `partial`, decorators). basedpyright CH as an opt-in provider (counts references as callers, reaches `(module)` roots; 10-20x slower) | TS tags (name collisions are common) | `(module)` / `if __name__ == "__main__"`; `[project.scripts]` in pyproject.toml; `test_*`/pytest fixtures; decorator registries via packs (`@app.route`, `@click.command`, `@cmdutils.register`) |
| Lua | lua_ls `references` + TS enclose (no CH in 3.14.0) | TS + rg by name for method calls (`:eat()`) and for `require` aliases lua_ls drops | (same as 2) | Neovim pack: `nvim_create_autocmd{callback}`, `vim.keymap.set` rhs, `nvim_create_user_command`, lazy spec `config/init/opts/keys`, `plugin/`/`after/` top level, busted `describe/it` |

Ideas worth carrying over:

- A Lua `require` resolver for the name fallback: `local scan = require("andrew.fortran.scan")`
  → `scan.X` means module `andrew/fortran/scan.lua`, field `X`. caller.nvim follows imports this
  way for TypeScript. It cuts Lua name collisions to near zero for module functions [INFERENCE].
- One call-hierarchy client per buffer. When two attached clients both answer (e.g. ty +
  basedpyright if the user enables both), pick by the provider order, not "all clients".
  `vim.lsp.buf.incoming_calls` behaviour with several clients was not checked here.

### 5. Open risks

- **mason RA vs rustup RA:** the RA nvim actually runs misses method calls inside std macros
  (`Identity::compare` 1/5 vs 5/5), so test-path coverage differs. Either point rustaceanvim at
  `~/.cargo/bin/rust-analyzer` or document it. Cause not verified.
- **Trait/`Display` callers:** RA returns 0 and takes 8.1 s on the first request. Mark trait-impl
  methods instead of asking.
- **Python semantics differ by server:** ty = calls only; basedpyright = calls + references.
  The same tree changes shape when the user switches servers, so the edge `kind` must come from
  the Tree-sitter site classifier, not from the server.
- **lua_ls:**
  - ready only after ~23 s;
  - first `references` up to 365 ms;
  - no method refs on unannotated metatable classes;
  - a string-built `require` ends paths (`fortran/lsp.lua:162/203`). The Lua lifecycle needs
    the name fallback more than any other language does.
- **pylsp references (0.5-5.4 s each)** cannot carry a walk. In the user's Python setup ty is
  the only usable source.
- **pyright 1.1.407** stalled (30 s timeouts) in the probe. Unexplained, and irrelevant while it
  stays disabled.
- **Tree-sitter is blind inside macro token trees** (Rust `assert!`, C macros, which are
  syntactically opaque in their definitions). TS edges inside macros are wrong or missing.
- **Fortran array-vs-call ambiguity** for any non-engine source (7,590 raw "calls" for 117
  procedures).
- **Position encoding:** LSP UTF-16 vs Tree-sitter bytes. Convert before every
  `named_descendant_for_range`.
- **clangd without compile_commands.json:** only open files are indexed [INFERENCE].
- **Not measured:** clangd/RA at large scale (Kokkos, the helix workspace). The per-level cost
  there is the main unknown for the "one request per caller" walk.


## Appendix C. Call-site context: queries, walk algorithm, prototype walk.lua

Labels for each call site: enclosing loop and its header, if/elif/else
condition (with negated earlier arms), switch/select/match arm, try/except,
parallel region, preprocessor arm, closure host, earlier exits. Covers Lua,
Python, Rust, C, C++, Fortran. Everything below was run headlessly on
2026-11-26 against Neovim `v0.13.0-dev-2122+g4ef4bed584` and the parsers
nvim-treesitter installs (`~/.local/share/nvim/lazy/nvim-treesitter/parser/*.so`,
nvim-treesitter `cf12346a`). Scratch files were in `/tmp/lc` and are deleted;
the queries and the prototype walk are copied in full in this report (§5, §10).

### 1. Decision: separate `queries/<lang>/lifecycle.scm`; reuse the mechanism, not `context.scm`

nvim-treesitter-context (`8decd73`) cannot supply these labels:

- **Its captures say nothing about the construct.** A context query only has
  `@context`, `@context.start`, `@context.end`, `@context.final`
  (`lua/treesitter-context/context.lua:126-137`), which mark where a sticky
  header starts and ends. A loop, a branch and a struct all look the same.
  The walk needs to know which child is the condition, which is the body, and
  which part runs once.
- **It lists the wrong things.** The C query has `struct_specifier`,
  `enum_specifier` and `declaration`; the Rust one has `impl_item`,
  `struct_expression`, `call_expression (arguments)` and `let_declaration`
  arrays; the Lua one has `table_constructor`. Python's lumps
  `for_statement`, `else_clause` and `pair` together. Meanwhile `elif` arms
  have no condition capture, and there is nothing for `case` values, match
  guards, `#pragma omp` or exits.
- **It breaks when the grammar changes.** The bundled Fortran query does not
  compile against the installed grammar (`do_loop` became
  `do_loop_statement`), which is why the user overrides it in
  `~/.config/nvim/queries/fortran/context.scm`. A lifecycle query has the same
  exposure, so it should live in its own file with its own compile check,
  and a failure must not take sticky context down with it.

What to reuse:

- **File placement and modelines.** `vim.treesitter.query.get(lang,
  'lifecycle')` reads `queries/<lang>/lifecycle.scm` from every runtimepath
  directory. `; inherits: c` works: `cpp/lifecycle.scm` compiled to 28
  patterns, its own 7 plus 21 from C. A user file with no `;; extends`
  replaces the plugin's, the same precedence the user's Fortran
  `context.scm` comment describes.
- **Packs as separate query files.** Name them
  `queries/<lang>/lifecycle_<pack>.scm` and load them with
  `query.get(lang, 'lifecycle_openmp')`. Only packs the user turned on are
  loaded. `cpp/lifecycle_openmp.scm` is just `; inherits: c`.
- **Not reused: the per-node probe** `query:iter_matches(node, buf, 0, -1,
  { max_start_depth = 0 })` (`context.lua:115`). It misses patterns whose
  root is a wildcard. `((_ (preproc_call) @d . (_) @r))` returned 0 matches
  rooted at the C `compound_statement`, but a full pass over the tree found
  `d=preproc_call@17 r=for_statement@18 p=compound_statement@1`.
  `(_ alternative: (preproc_else))` failed the same way. [INFERENCE] The
  tree-sitter query engine starts wildcard-parent patterns at the child step,
  so depth 0 is never the parent. The walk below therefore makes one
  unrestricted `iter_matches` pass over the enclosing procedure and indexes
  the captures by node id.

### 2. Installed grammars: the node types that matter

Revisions from `nvim-treesitter/lockfile.json`: lua `db16e76`, python `710796b`,
rust `e86119b`, c `2a265d6`, cpp `e5cea0e`, fortran `d738334`. All ABI 14.
Symbols and fields were listed with `vim.treesitter.language.inspect(lang)`
(`symbols` is a name→named map in 0.13, not a list), and the shapes below come
from parsing sample files and printing the trees with field names.

| Construct | Lua | Python | Rust | C / C++ | Fortran |
|---|---|---|---|---|---|
| counted / foreach loop | `for_statement clause: for_numeric_clause\|for_generic_clause body:` | `for_statement left: right: body: alternative: else_clause` | `for_expression pattern: value: body:` (+`label`) | `for_statement initializer: condition: update: body:`; C++ `for_range_loop declarator: right: body:` | `do_loop_statement` > `block_label_start_expression`?, `loop_control_expression`, body stmts **as direct children** |
| while / repeat | `while_statement condition: body:`, `repeat_statement body: condition:` | `while_statement condition: body:` | `while_expression condition: body:`, `loop_expression body:` | `while_statement`, `do_statement body: condition:` | `do_loop_statement > while_statement > parenthesized_expression`; plain `DO` = `do_loop_statement` with no control child |
| label DO | – | – | – | – | `do_label_statement` (`statement_label_reference`, `loop_control_expression`) is **flat**: the body is the following siblings up to `statement_label` `10` |
| other loops | – | `list/set/dictionary_comprehension body: for_in_clause if_clause`, `generator_expression` | – | – | `concurrent_statement > concurrent_header`, `forall_statement`, `where_statement`/`elsewhere_clause` |
| if chain | `if_statement condition: consequence: alternative: elseif_statement\|else_statement` (**flat**) | `if_statement condition: consequence: alternative: elif_clause\|else_clause` (**flat**) | `if_expression condition: consequence: alternative: else_clause > if_expression` (**nested**) | `if_statement condition: consequence: alternative: else_clause > if_statement` (**nested**); C++ `condition_clause` | `if_statement > parenthesized_expression, stmts…, elseif_clause, else_clause` (**flat, no fields**, one-line IF is the same node) |
| ternary | – | `conditional_expression` (no fields: positional `a if c else b`) | – | `conditional_expression condition: consequence: alternative:` | – |
| multi-way | – | `match_statement subject: body: block > case_clause (case_pattern, guard: if_clause, consequence:)` | `match_expression value: body: match_block > match_arm pattern: match_pattern (condition: guard) value:` | `switch_statement condition: body: compound_statement > case_statement value:?` (statements are case children; fallthrough) | `select_case_statement > selector, case_statement > case_value_range_list\|default`; `select_type_statement > type_statement`; `select_rank_statement > rank_statement` |
| try | `pcall(function…)` | `try_statement body:, except_clause value:, except_group_clause, else_clause, finally_clause` | `try_expression` (`?`) | C++ `try_statement body:, catch_clause parameters: body:` | – |
| preprocessor | – | – | `attribute_item (attribute (identifier "cfg") arguments: token_tree)` **preceding sibling** | `preproc_ifdef name:`, `preproc_if condition:`, `preproc_elif`, `preproc_else`, nested under `alternative:`; `preproc_call directive: "#pragma" argument: preproc_arg` **preceding sibling** | same `preproc_*` nodes as C (`preproc_ifdef name:`, `alternative: preproc_else`) |
| directives | – | – | – | `#pragma omp …` = `preproc_call` (sibling before the governed statement) | `!$omp …` = plain `comment` siblings: begin/end pairs, or before a DO |
| closures | `function_definition` (anonymous when inside `arguments`) | `lambda` | `closure_expression`, `async_block` | C++ `lambda_expression` | – |
| exits | `return_statement`, `break_statement`, `goto_statement`, `error(...)` | `return/break/continue/raise_statement`, `sys.exit` | `return/break/continue_expression` (+`label`), `try_expression`, `panic!` (`macro_invocation macro:`), `let_declaration alternative: block` (let-else) | `return/break/continue/goto_statement`, `exit()`; C++ `throw_statement` | `keyword_statement` (EXIT, CYCLE, RETURN, GO TO, CONTINUE: text decides), `stop_statement`, `arithmetic_if_statement` |
| call node | `function_call name:` | `call function:` | `call_expression function:`, `macro_invocation` | `call_expression function:` | `subroutine_call subroutine:`, `call_expression` (no field: first child) |

Checks against real code:

- `&` continuation is handled by the grammar. The `subroutine_call` spans
  both lines in `CALL MPI_RECV(…, &\n nbres(nb),…)`. Display text only needs
  the `&`/newline removed.
- All 93 QCGD `.f90` files parse with **0 `ERROR`/`MISSING` nodes** (160 ms
  total). That includes the `&`-continued strings that give
  `scan.lua`'s masker fake PROGRAM units.

### 3. Capture vocabulary (shared by all languages)

| Capture | On | Meaning for the walk |
|---|---|---|
| `@lifecycle.loop` | loop node | repeats; frame `loop` |
| `@lifecycle.loop.header` | sub-node | text shown (from `@lifecycle.loop.var` start to header end when the var comes first: `item in cfg.items`) |
| `@lifecycle.loop.once` | sub-node | evaluated once before iterating (iterable, numeric bounds, C initializer). A call inside it is labelled *once, in loop header* |
| `@lifecycle.loop.body` | sub-node | per iteration (also the default for any other part, e.g. a `while` test: *each iteration, loop test*) |
| `@lifecycle.loop.var` | sub-node | induction variable; used for the period (`MOD(ISTEP,N)`, `i % N`) |
| `@lifecycle.loop.label` | sub-node | `main_loop:`, `'outer`, label-DO `10`; matches `EXIT name` / `break 'name` |
| `@lifecycle.loop.flat` | node | loop whose body is the *following siblings* (Fortran label DO) |
| `@lifecycle.branch` | owner node | if-chain, switch/select/match, try, where, ternary, `#if`, comprehension filter, loop-else owner |
| `@lifecycle.branch.subject` | sub-node | switch/select/match subject |
| `@lifecycle.arm` | node (sub-node of the branch, or the branch node itself) | one alternative. **Rule: every pattern that captures `@lifecycle.arm` also captures its owner as `@lifecycle.branch`.** An arm equal to its branch is a *root arm*, for grammars where the first arm's statements are the branch's own children (Fortran IF/WHERE, `#ifdef`) |
| `@lifecycle.arm.condition` | sub-node | the arm's test (if/elif condition, case values, except type, match pattern) |
| `@lifecycle.arm.guard` | sub-node | an extra guard (Rust/Python match `if …`) |
| `@lifecycle.region` | node containing the call (or the statement right after a directive) | parallel/critical/cfg/unsafe/with/protected/deferred region |
| `@lifecycle.region.directive` | sub-node | directive text (`omp parallel for`, `(feature = "mpi")`, `vim.schedule`) |
| `@lifecycle.directive` | comment node | begin/end sentinel paired by the walk over siblings (Fortran `!$omp`; also suits `!$acc`) |
| `@lifecycle.closure` | node | body runs when called. The walk names the *host* call that receives it |
| `@lifecycle.exit` | node | return/break/continue/cycle/exit/stop/raise/throw/goto/`?`/panic/let-else |
| `@lifecycle.exit.target` | sub-node | label of a labelled exit |
| `@lifecycle.exit.unless` | sub-node | the exit fires when this does *not* hold (Rust let-else pattern) |
| `@lifecycle.rank.var` | node | (MPI pack) the rank variable, for badging rank tests |

Metadata: `(#set! lifecycle.kind "<kind>")` on the match, read as
`metadata['lifecycle.kind']`. Kinds used: loops `for foreach while repeat loop
concurrent forall comprehension generator`; arms `if elseif else case default
except try try-else finally loop-else filter where ifdef #if #else`; regions
`openmp critical cfg unsafe with protected deferred event parallel`; closures
`function lambda closure async`; exits `return break continue jump stop raise
goto propagate let-else`. Captures that start with `_` are private to their
predicates and are skipped by the index.

### 4. Queries (core per language + packs), full text

Core: `queries/<lang>/lifecycle.scm`. Packs: `queries/<lang>/lifecycle_<pack>.scm` (loaded only when enabled).

#### `queries/lua/lifecycle.scm`

```query
; lifecycle.scm -- call-site context captures (Lua; tree-sitter-lua db16e76)
; Rule: every pattern that captures @lifecycle.arm also captures the construct
; owning that arm as @lifecycle.branch (the walk groups arms by it).

; Loops
((for_statement
   clause: (for_numeric_clause name: (identifier) @lifecycle.loop.var) @lifecycle.loop.header @lifecycle.loop.once
   body: (_)? @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "for"))

((for_statement
   clause: (for_generic_clause
     (variable_list) @lifecycle.loop.var
     (expression_list) @lifecycle.loop.once) @lifecycle.loop.header
   body: (_)? @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "foreach"))

((while_statement
   condition: (_) @lifecycle.loop.header
   body: (_)? @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "while"))

((repeat_statement
   body: (_)? @lifecycle.loop.body
   condition: (_) @lifecycle.loop.header) @lifecycle.loop
 (#set! lifecycle.kind "repeat"))

; if / elseif / else: a FLAT chain, arms are children of if_statement
((if_statement
   condition: (_) @lifecycle.arm.condition
   consequence: (_)? @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "if"))

((if_statement
   alternative: (elseif_statement
     condition: (_) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "elseif"))

((if_statement
   alternative: (else_statement) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; pcall/xpcall(function() ... end): errors inside do not escape
((function_call
   name: (identifier) @_f @lifecycle.region.directive
   arguments: (arguments . (function_definition) @lifecycle.region))
 (#any-of? @_f "pcall" "xpcall")
 (#set! lifecycle.kind "protected"))

; Anonymous functions: deferred; the walk names the host call
((function_definition) @lifecycle.closure
 (#set! lifecycle.kind "function"))

; Exits
((return_statement) @lifecycle.exit (#set! lifecycle.kind "return"))
((break_statement) @lifecycle.exit (#set! lifecycle.kind "break"))
((goto_statement (identifier) @lifecycle.exit.target) @lifecycle.exit (#set! lifecycle.kind "goto"))
((function_call name: (identifier) @_f) @lifecycle.exit
 (#eq? @_f "error")
 (#set! lifecycle.kind "raise"))
((function_call name: (dot_index_expression) @_f) @lifecycle.exit
 (#eq? @_f "os.exit")
 (#set! lifecycle.kind "stop"))
```

#### `queries/lua/lifecycle_nvim.scm`

```query
; Capability pack "nvim" for Lua: callbacks the editor runs later.
((function_call
   name: (_) @lifecycle.region.directive
   arguments: (arguments (function_definition) @lifecycle.region))
 (#any-of? @lifecycle.region.directive "vim.schedule" "vim.defer_fn" "vim.schedule_wrap" "vim.keymap.set" "vim.api.nvim_create_user_command")
 (#set! lifecycle.kind "deferred"))
((function_call
   name: (_) @lifecycle.region.directive
   arguments: (arguments (table_constructor (field name: (identifier) @_k value: (function_definition) @lifecycle.region))))
 (#any-of? @lifecycle.region.directive "vim.api.nvim_create_autocmd" "vim.lsp.start")
 (#any-of? @_k "callback" "on_attach" "handler")
 (#set! lifecycle.kind "event"))
```

#### `queries/python/lifecycle.scm`

```query
; lifecycle.scm -- call-site context captures (Python; tree-sitter-python 710796b)
; Rule: every @lifecycle.arm pattern also captures its owner as @lifecycle.branch.

((for_statement
   left: (_) @lifecycle.loop.var
   right: (_) @lifecycle.loop.once @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "foreach"))
((while_statement
   condition: (_) @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "while"))
; for/while ... else: runs once, when the loop ends without `break`
(([(for_statement alternative: (else_clause) @lifecycle.arm)
   (while_statement alternative: (else_clause) @lifecycle.arm)]) @lifecycle.branch
 (#set! lifecycle.kind "loop-else"))

; Comprehensions: body per element, first iterable once, if_clause filters
(([(list_comprehension body: (_) @lifecycle.loop.body
     . (for_in_clause left: (_) @lifecycle.loop.var right: (_) @lifecycle.loop.once) @lifecycle.loop.header)
   (set_comprehension body: (_) @lifecycle.loop.body
     . (for_in_clause left: (_) @lifecycle.loop.var right: (_) @lifecycle.loop.once) @lifecycle.loop.header)
   (dictionary_comprehension body: (_) @lifecycle.loop.body
     . (for_in_clause left: (_) @lifecycle.loop.var right: (_) @lifecycle.loop.once) @lifecycle.loop.header)]) @lifecycle.loop
 (#set! lifecycle.kind "comprehension"))
((generator_expression body: (_) @lifecycle.loop.body
   . (for_in_clause left: (_) @lifecycle.loop.var right: (_) @lifecycle.loop.once) @lifecycle.loop.header) @lifecycle.loop
 (#set! lifecycle.kind "generator"))
((_ body: (_) @lifecycle.arm (if_clause (_) @lifecycle.arm.condition)) @lifecycle.branch
 (#set! lifecycle.kind "filter"))

; if / elif / else (FLAT chain)
((if_statement
   condition: (_) @lifecycle.arm.condition
   consequence: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "if"))
((if_statement
   alternative: (elif_clause condition: (_) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "elseif"))
((if_statement
   alternative: (else_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; a() if c else b()   (no fields in this grammar: positional)
((conditional_expression
   . (_) @lifecycle.arm
   . (_) @lifecycle.arm.condition) @lifecycle.branch
 (#set! lifecycle.kind "if"))
((conditional_expression
   (_) (_) . (_) @lifecycle.arm .) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; match / case with optional guard
((match_statement
   subject: (_) @lifecycle.branch.subject
   body: (block
     alternative: (case_clause
       (case_pattern) @lifecycle.arm.condition
       guard: (if_clause (_) @lifecycle.arm.guard)?) @lifecycle.arm)) @lifecycle.branch
 (#set! lifecycle.kind "case"))

; try / except / else / finally
((try_statement body: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "try"))
((try_statement (except_clause value: (_)? @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "except"))
((try_statement (except_group_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "except"))
((try_statement (else_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "try-else"))
((try_statement (finally_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "finally"))

; with: context-manager region
((with_statement (with_clause) @lifecycle.region.directive body: (_)) @lifecycle.region
 (#set! lifecycle.kind "with"))

; Deferred bodies (nested `def` is a procedure: the adapter stops there)
((lambda) @lifecycle.closure (#set! lifecycle.kind "lambda"))

; Exits
((return_statement) @lifecycle.exit (#set! lifecycle.kind "return"))
((break_statement) @lifecycle.exit (#set! lifecycle.kind "break"))
((continue_statement) @lifecycle.exit (#set! lifecycle.kind "continue"))
((raise_statement) @lifecycle.exit (#set! lifecycle.kind "raise"))
((call function: (attribute) @_f) @lifecycle.exit
 (#any-of? @_f "sys.exit" "os._exit")
 (#set! lifecycle.kind "stop"))
((call function: (identifier) @_f) @lifecycle.exit
 (#any-of? @_f "exit" "quit")
 (#set! lifecycle.kind "stop"))
```

#### `queries/rust/lifecycle.scm`

```query
; lifecycle.scm -- call-site context captures (Rust; tree-sitter-rust e86119b)
; Rule: every @lifecycle.arm pattern also captures its owner as @lifecycle.branch.

((for_expression
   (label)? @lifecycle.loop.label
   pattern: (_) @lifecycle.loop.var
   value: (_) @lifecycle.loop.once @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "foreach"))
((while_expression
   (label)? @lifecycle.loop.label
   condition: (_) @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "while"))
((loop_expression
   (label)? @lifecycle.loop.label
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "loop"))

; if / else if / else  (else-if is NESTED: else_clause > if_expression; the walk merges)
((if_expression
   condition: (_) @lifecycle.arm.condition
   consequence: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "if"))
((if_expression
   alternative: (else_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; let-else: later statements run only if the pattern matched
((let_declaration
   pattern: (_) @lifecycle.exit.unless
   alternative: (block) @lifecycle.exit)
 (#set! lifecycle.kind "let-else"))

; match arms; the guard is part of match_pattern (field `condition`)
((match_expression
   value: (_) @lifecycle.branch.subject
   body: (match_block
     (match_arm
       pattern: (match_pattern
         condition: (_)? @lifecycle.arm.guard) @lifecycle.arm.condition) @lifecycle.arm)) @lifecycle.branch
 (#set! lifecycle.kind "case"))

; Deferred bodies (fn items are procedures: the adapter stops there)
((closure_expression) @lifecycle.closure (#set! lifecycle.kind "closure"))
((async_block) @lifecycle.closure (#set! lifecycle.kind "async"))

; Regions
((unsafe_block) @lifecycle.region (#set! lifecycle.kind "unsafe"))
; #[cfg(...)] on the next statement/item
((_
   (attribute_item (attribute (identifier) @_a arguments: (token_tree) @lifecycle.region.directive))
   .
   (_) @lifecycle.region)
 (#eq? @_a "cfg")
 (#set! lifecycle.kind "cfg"))

; Exits
((return_expression) @lifecycle.exit (#set! lifecycle.kind "return"))
((break_expression (label)? @lifecycle.exit.target) @lifecycle.exit (#set! lifecycle.kind "break"))
((continue_expression (label)? @lifecycle.exit.target) @lifecycle.exit (#set! lifecycle.kind "continue"))
((try_expression) @lifecycle.exit (#set! lifecycle.kind "propagate"))
((macro_invocation macro: (identifier) @_m) @lifecycle.exit
 (#any-of? @_m "panic" "unreachable" "todo" "unimplemented")
 (#set! lifecycle.kind "raise"))
((call_expression function: (scoped_identifier) @_f) @lifecycle.exit
 (#any-of? @_f "std::process::exit" "process::exit" "std::process::abort")
 (#set! lifecycle.kind "stop"))
```

#### `queries/rust/lifecycle_rayon.scm`

```query
; Capability pack "rayon" for Rust: parallel iterators, scopes, threads.
; Iterator adaptors count only when the receiver chain went parallel (par_*).
((call_expression
   function: (field_expression field: (field_identifier) @lifecycle.region.directive) @_chain
   arguments: (arguments (closure_expression) @lifecycle.region))
 (#lua-match? @_chain "%.par_")
 (#set! lifecycle.kind "parallel"))
((call_expression
   function: (field_expression field: (field_identifier) @lifecycle.region.directive)
   arguments: (arguments (closure_expression) @lifecycle.region))
 (#any-of? @lifecycle.region.directive "spawn" "spawn_fifo" "spawn_broadcast")
 (#set! lifecycle.kind "parallel"))
((call_expression
   function: (scoped_identifier) @lifecycle.region.directive
   arguments: (arguments (closure_expression) @lifecycle.region))
 (#any-of? @lifecycle.region.directive "rayon::scope" "rayon::join" "rayon::spawn" "std::thread::spawn" "thread::spawn" "std::thread::scope" "thread::scope")
 (#set! lifecycle.kind "parallel"))
```

#### `queries/c/lifecycle.scm`

```query
; lifecycle.scm -- call-site context captures (C; tree-sitter-c 2a265d6). C++ inherits.
; Rule: every @lifecycle.arm pattern also captures its owner as @lifecycle.branch.

((for_statement
   initializer: (_)? @lifecycle.loop.once
   condition: (_)? @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "for"))
; loop variable (separate patterns: merged by the walk)
(for_statement
  initializer: (declaration declarator: (init_declarator declarator: (identifier) @lifecycle.loop.var)))
(for_statement
  initializer: (assignment_expression left: (identifier) @lifecycle.loop.var))
((while_statement
   condition: (_) @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "while"))
((do_statement
   body: (_) @lifecycle.loop.body
   condition: (_) @lifecycle.loop.header) @lifecycle.loop
 (#set! lifecycle.kind "repeat"))

; if / else if / else (else-if NESTED: else_clause > if_statement; the walk merges)
((if_statement
   condition: (_) @lifecycle.arm.condition
   consequence: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "if"))
((if_statement
   alternative: (else_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))
((conditional_expression
   condition: (_) @lifecycle.arm.condition
   consequence: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "if"))
((conditional_expression
   alternative: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; switch: case_statement holds its statements as children (fallthrough!)
((switch_statement
   condition: (_) @lifecycle.branch.subject
   body: (compound_statement
     (case_statement value: (_) @lifecycle.arm.condition) @lifecycle.arm)) @lifecycle.branch
 (#set! lifecycle.kind "case"))
((switch_statement
   body: (compound_statement
     (case_statement !value) @lifecycle.arm)) @lifecycle.branch
 (#set! lifecycle.kind "default"))

; Preprocessor conditionals: statements are children; #elif/#else nest in `alternative`
((preproc_ifdef name: (identifier) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "ifdef"))
((preproc_if condition: (_) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "#if"))
((preproc_elif condition: (_) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "#if"))
((preproc_elifdef name: (identifier) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "ifdef"))
((_ alternative: [(preproc_else) (preproc_elif) (preproc_elifdef)] @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "#else"))

; Exits
((return_statement) @lifecycle.exit (#set! lifecycle.kind "return"))
((break_statement) @lifecycle.exit (#set! lifecycle.kind "break"))
((continue_statement) @lifecycle.exit (#set! lifecycle.kind "continue"))
((goto_statement label: (_) @lifecycle.exit.target) @lifecycle.exit (#set! lifecycle.kind "goto"))
((call_expression function: (identifier) @_f) @lifecycle.exit
 (#any-of? @_f "exit" "abort" "_Exit" "quick_exit" "longjmp")
 (#set! lifecycle.kind "stop"))
```

#### `queries/c/lifecycle_openmp.scm`

```query
; Capability pack "openmp" for C (cpp: `; inherits: c` in cpp/lifecycle_openmp.scm)
; `#pragma omp <construct>` governs the NEXT sibling statement/block.
((_
   (preproc_call
     directive: (preproc_directive) @_d
     argument: (preproc_arg) @lifecycle.region.directive)
   .
   (_) @lifecycle.region)
 (#eq? @_d "#pragma")
 (#lua-match? @lifecycle.region.directive "^%s*omp%s")
 (#not-match? @lifecycle.region.directive "^\\s*omp\\s+(barrier|taskwait|taskyield|flush|threadprivate|declare|requires|cancel|cancellation|end)>")
 (#set! lifecycle.kind "openmp"))
```

#### `queries/c/lifecycle_mpi.scm`

```query
; Capability pack "mpi" for C/C++.
((call_expression function: (identifier) @_n) @lifecycle.exit
 (#eq? @_n "MPI_Abort")
 (#set! lifecycle.kind "stop"))
((call_expression
   function: (identifier) @_n
   arguments: (argument_list . (_) . (pointer_expression argument: (identifier) @lifecycle.rank.var)))
 (#eq? @_n "MPI_Comm_rank"))
```

#### `queries/cpp/lifecycle.scm`

```query
; inherits: c
; lifecycle.scm -- C++ additions (tree-sitter-cpp e5cea0e)
((for_range_loop
   declarator: (_) @lifecycle.loop.var
   right: (_) @lifecycle.loop.once @lifecycle.loop.header
   body: (_) @lifecycle.loop.body) @lifecycle.loop
 (#set! lifecycle.kind "foreach"))

((try_statement body: (_) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "try"))
((try_statement (catch_clause parameters: (_) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "except"))

((lambda_expression) @lifecycle.closure (#set! lifecycle.kind "lambda"))

((throw_statement) @lifecycle.exit (#set! lifecycle.kind "raise"))
((co_return_statement) @lifecycle.exit (#set! lifecycle.kind "return"))
((call_expression function: (qualified_identifier) @_f) @lifecycle.exit
 (#any-of? @_f "std::exit" "std::abort" "std::terminate" "std::quick_exit")
 (#set! lifecycle.kind "stop"))
```

#### `queries/cpp/lifecycle_openmp.scm`

```query
; inherits: c
```

#### `queries/cpp/lifecycle_mpi.scm`

```query
; inherits: c
```

#### `queries/fortran/lifecycle.scm`

```query
; lifecycle.scm -- call-site context captures (Fortran; tree-sitter-fortran d738334)
; Rule: every @lifecycle.arm pattern also captures its owner as @lifecycle.branch.
; Block constructs keep their body statements as DIRECT children (no body field).

; Block DO
((do_loop_statement
   (block_label_start_expression)? @lifecycle.loop.label
   (loop_control_expression . (identifier) @lifecycle.loop.var) @lifecycle.loop.header @lifecycle.loop.once) @lifecycle.loop
 (#set! lifecycle.kind "for"))
((do_loop_statement
   (block_label_start_expression)? @lifecycle.loop.label
   (while_statement (parenthesized_expression) @lifecycle.loop.header)) @lifecycle.loop
 (#set! lifecycle.kind "while"))
((do_loop_statement
   (block_label_start_expression)? @lifecycle.loop.label
   (concurrent_statement (concurrent_header) @lifecycle.loop.header @lifecycle.loop.once)) @lifecycle.loop
 (#set! lifecycle.kind "concurrent"))
; plain `DO ... END DO` (no control): fallback, the walk prefers a match with a header
((do_loop_statement) @lifecycle.loop
 (#set! lifecycle.kind "loop"))
((forall_statement) @lifecycle.loop
 (#set! lifecycle.kind "forall"))
; Label DO (`DO 10 I=1,N ... 10 CONTINUE`) is FLAT in this grammar: the body is
; the following siblings up to `statement_label` 10. The walk ranges it.
((do_label_statement
   (statement_label_reference) @lifecycle.loop.label
   (loop_control_expression . (identifier) @lifecycle.loop.var) @lifecycle.loop.header) @lifecycle.loop.flat
 (#set! lifecycle.kind "for"))

; IF / ELSE IF / ELSE: FLAT chain. The IF node is also the first arm (its body
; statements are its own children); one-line `IF (c) stmt` is the same node.
((if_statement . (parenthesized_expression) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "if"))
((if_statement (elseif_clause . (parenthesized_expression) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "elseif"))
((if_statement (else_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))
((arithmetic_if_statement) @lifecycle.exit (#set! lifecycle.kind "goto"))

; WHERE / ELSEWHERE (masked array assignment; elemental calls run per element)
((where_statement . (parenthesized_expression) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "where"))
((where_statement (elsewhere_clause) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "else"))

; SELECT CASE / SELECT TYPE / SELECT RANK
((select_case_statement
   (selector) @lifecycle.branch.subject
   (case_statement (case_value_range_list) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "case"))
((select_case_statement
   (selector) @lifecycle.branch.subject
   (case_statement (default)) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "default"))
((select_type_statement
   (selector) @lifecycle.branch.subject
   (type_statement type: (_) @lifecycle.arm.condition) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "case"))
((select_type_statement
   (selector) @lifecycle.branch.subject
   (type_statement (default)) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "default"))
((select_rank_statement
   (selector) @lifecycle.branch.subject
   (rank_statement) @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "case"))

; Preprocessor (gfortran -cpp / .F90)
((preproc_ifdef name: (identifier) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "ifdef"))
((preproc_if condition: (_) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "#if"))
((preproc_elif condition: (_) @lifecycle.arm.condition) @lifecycle.branch @lifecycle.arm
 (#set! lifecycle.kind "#if"))
((_ alternative: [(preproc_else) (preproc_elif)] @lifecycle.arm) @lifecycle.branch
 (#set! lifecycle.kind "#else"))

; Regions
((coarray_critical_statement) @lifecycle.region (#set! lifecycle.kind "critical"))

; Exits. keyword_statement covers EXIT, CYCLE, RETURN, GO TO, CONTINUE, ...
((keyword_statement) @lifecycle.exit
 (#match? @lifecycle.exit "\\c^\\s*(exit|cycle|return|go\\s*to)>")
 (#set! lifecycle.kind "jump"))
((stop_statement) @lifecycle.exit (#set! lifecycle.kind "stop"))
```

#### `queries/fortran/lifecycle_openmp.scm`

```query
; Capability pack "openmp" for Fortran. Directives are comments; begin/end
; pairing across siblings is done by the walk (see report), the query only
; finds the sentinels.
((comment) @lifecycle.directive
 (#lua-match? @lifecycle.directive "^%s*![$][oO][mM][pP]")
 (#set! lifecycle.kind "openmp"))
```

#### `queries/fortran/lifecycle_mpi.scm`

```query
; Capability pack "mpi" for Fortran: aborts are exits; the rank variable is
; the 2nd argument of MPI_COMM_RANK (used to badge rank tests in conditions).
((subroutine_call subroutine: (identifier) @_n) @lifecycle.exit
 (#match? @_n "\\c^mpi_abort$")
 (#set! lifecycle.kind "stop"))
((subroutine_call
   subroutine: (identifier) @_n
   (argument_list . (_) . (identifier) @lifecycle.rank.var))
 (#match? @_n "\\c^mpi_comm_rank$"))
```

### 5. Compile results

Each file was loaded headlessly with `vim.treesitter.query.get(lang, name)`, which parses the query and resolves `; inherits:`. `/tmp/lc` was prepended to `runtimepath`, and the parsers came from nvim-treesitter's `parser/`. Every core file except cpp also parsed on its own with `vim.treesitter.query.parse(lang, text)`. Standalone, the cpp file is 7 patterns; with `inherits: c` it is 28.

```
lua      lifecycle            OK 14 patterns, captures: lifecycle.loop.var lifecycle.loop.header lifecycle.loop.once lifecycle.loop.body lifecycle.loop lifecycle.arm.condition lifecycle.arm lifecycle.branch _f lifecycle.region.directive lifecycle.region lifecycle.closure lifecycle.exit lifecycle.exit.target
lua      lifecycle_nvim       OK 2 patterns, captures: lifecycle.region.directive lifecycle.region _k
python   lifecycle            OK 25 patterns, captures: lifecycle.loop.var lifecycle.loop.once lifecycle.loop.header lifecycle.loop.body lifecycle.loop lifecycle.arm lifecycle.branch lifecycle.arm.condition lifecycle.branch.subject lifecycle.arm.guard lifecycle.region.directive lifecycle.region lifecycle.closure lifecycle.exit _f
rust     lifecycle            OK 17 patterns, captures: lifecycle.loop.label lifecycle.loop.var lifecycle.loop.once lifecycle.loop.header lifecycle.loop.body lifecycle.loop lifecycle.arm.condition lifecycle.arm lifecycle.branch lifecycle.exit.unless lifecycle.exit lifecycle.branch.subject lifecycle.arm.guard lifecycle.closure lifecycle.region _a lifecycle.region.directive lifecycle.exit.target _m _f
rust     lifecycle_rayon      OK 3 patterns, captures: lifecycle.region.directive _chain lifecycle.region
c        lifecycle            OK 21 patterns, captures: lifecycle.loop.once lifecycle.loop.header lifecycle.loop.body lifecycle.loop lifecycle.loop.var lifecycle.arm.condition lifecycle.arm lifecycle.branch lifecycle.branch.subject lifecycle.exit lifecycle.exit.target _f
c        lifecycle_mpi        OK 2 patterns, captures: _n lifecycle.exit lifecycle.rank.var
c        lifecycle_openmp     OK 1 patterns, captures: _d lifecycle.region.directive lifecycle.region
cpp      lifecycle            OK 28 patterns, captures: lifecycle.loop.once lifecycle.loop.header lifecycle.loop.body lifecycle.loop lifecycle.loop.var lifecycle.arm.condition lifecycle.arm lifecycle.branch lifecycle.branch.subject lifecycle.exit lifecycle.exit.target _f lifecycle.closure
cpp      lifecycle_mpi        OK 2 patterns, captures: _n lifecycle.exit lifecycle.rank.var
cpp      lifecycle_openmp     OK 1 patterns, captures: _d lifecycle.region.directive lifecycle.region
fortran  lifecycle            OK 24 patterns, captures: lifecycle.loop.label lifecycle.loop.var lifecycle.loop.header lifecycle.loop.once lifecycle.loop lifecycle.loop.flat lifecycle.arm.condition lifecycle.branch lifecycle.arm lifecycle.exit lifecycle.branch.subject lifecycle.region
fortran  lifecycle_mpi        OK 2 patterns, captures: _n lifecycle.exit lifecycle.rank.var
fortran  lifecycle_openmp     OK 1 patterns, captures: lifecycle.directive
```

All 14 files compile against the installed parsers (lua db16e76, python 710796b, rust e86119b, c 2a265d6, cpp e5cea0e, fortran d738334).

### 6. Walk algorithm

Input: a buffer (or file text), `lang`, a position from
`CallHierarchyIncomingCall.fromRanges[i]`, and the enabled packs. Output:
frames ordered outer to inner, plus earlier exits. The prototype is
`walk.lua` in §10.

1. **Resolve the call node.** Take `root:named_descendant_for_range(pos)` and
   climb `:parent()` to the first node of an adapter call type (`function_call`,
   `call`, `call_expression`, `macro_invocation`, `subroutine_call`). Fallback,
   found on QCGD `SetBulk.f90:85` and `TTMInit.f90:296`
   (`IF (…) &` with the `CALL` on the next line): a zero-width position at the
   `&` boundary resolves to the IF, so search that node's descendants
   breadth-first for the first call starting at or after the position. In the
   real plugin, pass the whole `fromRange`.
2. **Find the procedure boundary.** Build the ancestor path and stop at the
   innermost *procedure* (adapter, not query). Procedures: Fortran
   `subroutine function program module_procedure`; Python
   `function_definition`; Rust `function_item`; C/C++ `function_definition`;
   Lua `function_declaration`, or a `function_definition` that is assigned or
   returned. An anonymous Lua function inside `arguments` is a closure: the
   walk goes through it and labels it. If nothing matches, the scope is the
   file root (`(file top level)`, e.g. autocmds in `core/keymaps.lua`).
   Ideally the boundary is the node whose range equals the call-hierarchy
   `from.range`.
3. **Index the procedure in one pass.** For the core query plus each enabled
   pack query, run `iter_matches(proc, src, 0, -1)` once. Then
   `idx[node:id()] = {{cap, match}}` for every non-`_` capture. Cache it per
   (buffer, changedtick, procedure).
4. **Visit each path node A (proc+1 … call's parent), with C the child on the
   path:**
   - **regions**: `idx[A]` has `@lifecycle.region` → frame. This covers
     regions applied from a sibling directive, because the `#pragma`/`#[cfg]`
     pattern captures the *governed* statement, which is on the path.
   - **loop**: `idx[A]` has `@lifecycle.loop`. Prefer the match with a header
     (the Fortran plain-DO fallback loses). Role: `once` if the call is in
     `@loop.once`, `header` if in `@loop.header`, else `each`. The var can
     come from any match rooted there (C has separate var patterns).
   - **branch**: collect `arms_of(A)` from every match that captured A as
     `@lifecycle.branch`, sorted by start. The taken arm is, in order:
     (a) the arm whose `@arm.condition` contains the call (role *in test of*);
     (b) the innermost sub-arm containing the call; (c) the root arm (A
     itself). If the call is only in the `@branch.subject`, the role is
     *in subject of*. **Negation:** for if-chain kinds
     (`if elseif else #if ifdef #else where`), every arm that starts before
     the taken arm and does not contain it contributes `¬(cond)`. The root
     arm always counts as before. For `case` there is no negation, since
     values are exclusive. For `default` the result is
     `subject ∉ {v1; v2…}`. Other arms are kept as `alternatives` for the
     "instead of" row.
   - **closure**: `idx[A]` has `@lifecycle.closure`. The host is the first
     ancestor call before a statement or declaration boundary, and its callee
     text is shown (`data.iter().map`, `pcall`, `vim.schedule`).
   - **sibling-delimited constructs** (also at A = procedure). Scan
     `C:prev_named_sibling()` backwards:
     - *flat loops*: a `@lifecycle.loop.flat` sibling S with label L
       encloses C unless some `statement_label` L lies between S and C and
       is not immediately followed by C. That exception covers the
       terminating labelled statement, which belongs to the loop.
     - *directive comments* (`@lifecycle.directive`, pack spec in
       `M.directive_packs`): strip the sentinel, lowercase, and take the
       longest construct name built from the leading words (`parallel do`,
       `critical`). An `end X` increments `ends[X]`. A begin X with
       `ends[X]>0` decrements it, because that region closed before C.
       Otherwise, a *block* construct (`parallel`, `critical`, `single`, …)
       encloses C. A *loop* construct (`do`, `parallel do`, `simd`, …)
       applies only when C is the next non-comment sibling: `!$omp end do` is
       optional.
5. **Post-passes.**
   - **else-if merge**: a branch frame whose taken arm is `else`/`#else`, and
     whose arm node is the next branch frame's node (or that node is the
     arm's only named child), merges into it. The negations concatenate and
     the result reads `ELSE IF cond` / `#elif cond`. This flattens C/Rust
     `else_clause > if_*` and C `preproc_ifdef > alternative: preproc_elif >
     alternative: preproc_else`.
   - **region+closure merge**: a pack region whose node is a closure becomes
     `callback/<kind> passed to <directive>`.
   - **period**: in a branch condition, `mod(V, N)` or `V % N`, where V is the
     var of an enclosing loop frame, gives `⟳ every N`. This is
     case-insensitive for Fortran.
6. **Earlier exits** (doc open question "Unconditional ignores an earlier
   STOP, CYCLE or RETURN"). For each path level A/C, walk the previous
   siblings S of C, keeping only those in the **same arm** as C. The arm of
   x is the sub-arm of A, or of A's parent (a C switch body), that contains
   x; otherwise it is "root". Search S's subtree for `@lifecycle.exit`, not
   descending into closures or procedures. For each exit:
   - the guard is the arm condition, or negated chain, or `subject ∉ {…}`,
     of every branch between the exit and S, computed with the same
     `branch_frame`;
   - a loop-type exit (`break`, `continue`, Fortran `EXIT`/`CYCLE`) is
     dropped when it targets a loop, or a C `switch`, nested inside S. A
     label (`EXIT main_loop`, `break 'outer`) keeps it when the label names
     an enclosing loop;
   - let-else uses `@exit.unless`: `pattern Some(z) fails`. `?` uses
     `Err/None`.
   - Exits nested in a reported exit (the `return` inside a let-else block)
     are not repeated.

Display text: drop `comment` descendants inside the span (so Fortran
trailing `! …` and C `/* */` vanish), remove `&\s*\n\s*&?` and `\\\n`,
collapse whitespace, and truncate by characters.

#### Special cases (what the assignment asked for)

| Case | Handling | Tested |
|---|---|---|
| else/elif chains, negated siblings | flat chains: arms of one branch. Nested (C/Rust else-if, `#elif`): else-if merge | Lua, Python, Fortran, C, Rust, cpp |
| Fortran `&` continuation | grammar spans lines; text normaliser strips `&` | Share-EAM:74, Migrate:112 |
| Fortran one-line IF | same `if_statement` node, root arm with condition; also as an exit guard (`IF (skip(j)) CYCLE`) | Main:337, s.f90:29 |
| Fortran label DO | `@lifecycle.loop.flat` + sibling range | s.f90:37 |
| Fortran plain DO | fallback `((do_loop_statement) @lifecycle.loop)`; header-bearing match preferred | plain.f90:3 |
| Fortran `!$omp` | pack query finds sentinels; walk pairs begin/end | s.f90:29, s.f90:64 |
| C `#ifdef/#elif/#else`, Fortran `#ifdef/#else` | root arm + `alternative:` arms + merge | s.c:5, s.c:7, s.f90:5, s.f90:7 |
| C `#pragma omp` | pack pattern `(_ (preproc_call …) . (_) @lifecycle.region)` | s.c:19, s.cpp:14 (nested `parallel` > `single`) |
| Python comprehension | loop (`for_in_clause right:` once) + `filter` branch (`if_clause`): `keep(x)` = *in test of FILTER*; `transform(x)` = filtered body | s.py:24 ×2 |
| Python lambda / conditional expression | closure; positional `conditional_expression` arms | s.py:26 |
| Python match guard / try-except | `case_clause guard:` → `@arm.guard`; `except_clause value:` | s.py:21, s.py:14 |
| Rust closures | closure host from the enclosing call (`data.iter().map`); rayon pack only if the chain has `.par_` | s.rs:21, r2.rs:2/3, s.rs:24 |
| Rust match guards | guard captured inside `match_pattern`; condition text cut before the guard | s.rs:17 |
| Rust let-else, `?`, labelled break | exits with `@exit.unless`, `propagate`, label-aware target | s.rs:14, :26, :28 |
| Rust `#[cfg]` | sibling pattern on `attribute_item` | s.rs:26 |
| Lua anonymous functions | closure; host = enclosing call; nvim pack: autocmd `callback =`/`vim.schedule` | s.lua:18/24/25, terminal.lua:152, keymaps.lua:285 |
| C switch / fallthrough | `case_statement` arms under `compound_statement`; `default` = `∉`; a `break` in another case is excluded (switch body arm-key) | s.c:24, s.c:30 |

### 7. Tested examples (headless)

Format: call `:line` in procedure, then frames from outer to inner (`:line` of the construct), then `⤴` earlier exits. Sample files are listed in §11. The real sites are QCGD (`~/Desktop/QCGD-Code/code`) and this Neovim config. Compare `Share-EAM.f90:74` with the doc's example UI 2 (`neigh3: DO nbb = 1,26 :13 / IF (mypid.NE.nbpid(nb)) :61 / ELSE of IF (MOD(nodecheck,2).EQ.0) :72`): the same three rows came out with no Fortran-specific code beyond the query. Times are per walk, including a fresh string parse; the first walk in a language includes parser and query load.

```
### fortran s.f90:14 [lgot_two] packs={openmp,mpi} 120.71ms
call lgot_two(a, b)  :14   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    ELSE IF (lgot .eq. 2)   ¬(myrank == 0)                                    :13
### fortran s.f90:19 [swrite_one] packs={openmp,mpi} 1.55ms
call swrite_one()  :19   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    CASE 1  (of (nwritetype))   ¬(myrank == 0) ∧ ¬(lgot .eq. 2)            :18
### fortran s.f90:29 [work] packs={openmp,mpi} 1.72ms
call work(j)  :29   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    region[openmp] !$omp parallel do private(j)                                :26
      DO j = 1, n  [each iteration]                                              :27
  ⤴ earlier exit if ¬(myrank == 0) ∧ ¬(lgot .eq. 2) ∧ (nwritetype) ∉ {1; 2, 3} → stop 'bad' [stop] :23
  ⤴ earlier exit if (skip(j)) → cycle [jump] :28
### fortran s.f90:33 [iterate] packs={openmp,mpi} 1.81ms
call iterate()  :33   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    DO WHILE (err > tol)  [each iteration]                                     :32
  ⤴ earlier exit if ¬(myrank == 0) ∧ ¬(lgot .eq. 2) ∧ (nwritetype) ∉ {1; 2, 3} → stop 'bad' [stop] :23
### fortran s.f90:37 [labelled] packs={openmp,mpi} 1.90ms
call labelled(i)  :37   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    10 DO i = 1, 3  [each iteration]                                           :36
  ⤴ earlier exit if ¬(myrank == 0) ∧ ¬(lgot .eq. 2) ∧ (nwritetype) ∉ {1; 2, 3} → stop 'bad' [stop] :23
  ⤴ earlier exit if (err < 0) → exit main_loop [jump] :34
### fortran s.f90:40 [pure_thing] packs={} 2.07ms
call pure_thing(i)  :40   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    DO CONCURRENT concurrent (i = 1:n, mask(i))  [each iteration]              :39
  ⤴ earlier exit if ¬(myrank == 0) ∧ ¬(lgot .eq. 2) ∧ (nwritetype) ∉ {1; 2, 3} → stop 'bad' [stop] :23
  ⤴ earlier exit if (err < 0) → exit main_loop [jump] :34
### fortran s.f90:43 [f] packs={} 2.10ms
f(a)  :43   in program p
  main_loop: DO istep = 1, nsteps  [each iteration]                          :9
    WHERE (a > 0)                                                              :42
  ⤴ earlier exit if ¬(myrank == 0) ∧ ¬(lgot .eq. 2) ∧ (nwritetype) ∉ {1; 2, 3} → stop 'bad' [stop] :23
  ⤴ earlier exit if (err < 0) → exit main_loop [jump] :34
### fortran s.f90:5 [mpi_init] packs={} 0.92ms
call mpi_init(ierr)  :5   in program p
  IFDEF USE_MPI                                                              :4
### fortran s.f90:64 [crit] packs={openmp} 0.48ms
call crit()  :64   in subroutine s()
  region[openmp] !$omp critical                                              :63
### fortran s.f90:64 [crit] packs={} 0.36ms
call crit()  :64   in subroutine s()
### fortran Share-EAM.f90:74 [MPI_RECV] packs={mpi} 2.20ms
CALL MPI_RECV(rmsgbuf,msgrecv,MPI_DOUBLE_PRECISION, nbres(n…  :74   in SUBROUTINE SHARE_EAM()
  neigh3: DO nbb = 1,26  [each iteration]                                    :13
    IF (mypid.NE.nbpid(nb))                                                    :61
      ELSE   ¬(MOD(nodecheck,2).EQ.0)                                           :72
  ⤴ earlier exit if (ncom(nb).EQ.1) ∧ (i.GT.0) → GOTO 10 [jump] :50
### fortran Main.f90:378 [Swrite] packs={mpi} 8.57ms
CALL Swrite()  :378   in PROGRAM MD
  main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0  [each iteration]         :258
    IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1)   ⟳ every nwrite        :359
      ELSE   ¬(LGOT .EQ. 2)                                                     :371
        CASE 2  (of (NWriteType))                                                  :377
  ⤴ earlier exit if (nprocess .ne. nnodes) → STOP [stop] :99
  ⤴ earlier exit if (KPOT) ∉ {0; 4; 5; 6; 7; 8; 9; 10; 11} → Stop [stop] :159
### fortran Main.f90:337 [Collect] packs={mpi} 9.51ms
CALL Collect()  :337   in PROGRAM MD
  main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0  [each iteration]         :258
    IF (MOD(ISTEP, NEPRT) .EQ. 0 .OR. ISTEP .EQ. 1)   ⟳ every neprt          :337
  ⤴ earlier exit if (nprocess .ne. nnodes) → STOP [stop] :99
  ⤴ earlier exit if (KPOT) ∉ {0; 4; 5; 6; 7; 8; 9; 10; 11} → Stop [stop] :159
### fortran Main.f90:352 [SwriteRVE] packs={mpi} 7.02ms
CALL SwriteRVE()  :352   in PROGRAM MD
  main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0  [each iteration]         :258
    IF (((MOD(ISTEP, 1000) .EQ. 0) .OR. (ISTEP .EQ. 1)) .AND. (LRVE .EQ. 1))   ⟳ every 1000 :350
      IF (LGOT .EQ. 0)                                                           :351
  ⤴ earlier exit if (nprocess .ne. nnodes) → STOP [stop] :99
  ⤴ earlier exit if (KPOT) ∉ {0; 4; 5; 6; 7; 8; 9; 10; 11} → Stop [stop] :159
### fortran Forces.f90:33 [F_EAM] packs={mpi} 1.23ms
CALL F_EAM()  :33   in SUBROUTINE Forces()
  ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPO…   ¬(KPOT.EQ.0) ∧ ¬(KPOT.EQ.5) :27
    ELSE   ¬(KBOUND.EQ.2) ∧ ¬(KBOUND.EQ.11)                                :32
### fortran Migrate.f90:112 [MPI_RECV] packs={mpi} 4.68ms
CALL MPI_RECV(rmsgbuf,msgrecv,MPI_DOUBLE_PRECISION, nbres(n…  :112   in SUBROUTINE MIGRATE()
  neigh1: DO nbb = 1,26  [each iteration]                                    :28
    IF (mypid.NE.nbpid(nb))                                                    :107
      IF (MOD(nodecheck,2).EQ.0)                                                 :108
  ⤴ earlier exit if (i.gt.0) → GOTO 10 [jump] :95
### lua s.lua:5 [run] packs={} 4.32ms
run(v)  :5   in function M.setup(opts)
  FOREACH i, v in ipairs(opts)  [each iteration]                             :3
    IF v.enabled                                                               :5
### lua s.lua:9 [skip] packs={} 0.70ms
skip(v)  :9   in function M.setup(opts)
  FOREACH i, v in ipairs(opts)  [each iteration]                             :3
    ELSE   ¬v.enabled ∧ ¬v.lazy                                            :8
### lua s.lua:18 [attach] packs={nvim} 1.44ms
attach(ev.buf)  :18   in function M.setup(opts)
  callback/event[function] passed to vim.api.nvim_create_autocmd             :16
  ⤴ earlier exit if not ev.buf → return [return] :17
### lua s.lua:24 [risky] packs={} 0.69ms
risky()  :24   in function M.setup(opts)
  callback/protected[function] passed to pcall                               :24
### lua s.lua:25 [later] packs={nvim} 0.70ms
later()  :25   in function M.setup(opts)
  callback/deferred[function] passed to vim.schedule                         :25
### lua keymaps.lua:285 [vim.cmd] packs={nvim} 7.64ms
vim.cmd("tabnext " .. current_tab)  :285   in (file top level)
  callback/event[function] passed to vim.api.nvim_create_autocmd             :282
### lua terminal.lua:152 [floating_terminal.close] packs={nvim} 3.20ms
floating_terminal.close()  :152   in function floating_terminal.open()
  ELSE   ¬(floating_terminal.bufnr and vim.api.nvi…)                      :120
    IF floating_terminal.options.hide_on_exit                                  :145
      callback/event[function] passed to vim.api.nvim_create_autocmd             :147
        callback/deferred[function] passed to vim.schedule                         :151
### lua lsp_callhierarchy.lua:192 [ipairs] packs={} 3.31ms
ipairs(res.defs)  :192   in local function build_spans(lines)
  FOREACH _, d in ipairs(res.defs)  [once, in loop header]                   :192
### lua scan.lua:690 [math.max] packs={} 6.06ms
math.max(0, depth - 1)  :690   in function M.nesting_depths(masked_lines, defs)
  FOREACH lnum, masked in ipairs(masked_lines)  [each iteration]             :687
    IF endkw and (endkw == "" or UNIT_END_KEYWORDS[endkw])                     :690
### lua scan.lua:699 [masked:match] packs={} 6.48ms
masked:match("^%s*abstract%s+interface%s*$")  :699   in function M.nesting_depths(masked_lines, defs)
  FOREACH lnum, masked in ipairs(masked_lines)  [each iteration]             :687
    IF not endkw or (endkw ~= "" and not UNIT_END_KEYWORDS[endkw])             :698
### fortran s.f90:7 [serial_init] packs={} 1.19ms
call serial_init()  :7   in program p
  #ELSE   ¬USE_MPI                                                          :6
### fortran plain.f90:3 [x] packs={} 0.23ms
call x()  :3   in subroutine q()
  DO   [each iteration]                                                      :2
### fortran plain.f90:6 [y] packs={} 0.25ms
call y()  :6   in subroutine q()
### python s.py:6 [other] packs={} 16.52ms
other(item)  :6   in def main(cfg):
  FOREACH item in cfg.items  [each iteration]                                :2
    ELSEIF item.kind == 2   ¬(item.kind == 1)                                 :5
### python s.py:8 [fallback] packs={} 1.18ms
fallback(item)  :8   in def main(cfg):
  FOREACH item in cfg.items  [each iteration]                                :2
    ELSE   ¬(item.kind == 1) ∧ ¬(item.kind == 2)                           :7
### python s.py:14 [recover] packs={} 1.01ms
recover(e)  :14   in def main(cfg):
  EXCEPT ValueError as e                                                     :13
### python s.py:21 [go] packs={} 1.29ms
go()  :21   in def main(cfg):
  CASE "go"  (of cmd)  guard ready()                                         :20
### python s.py:24 [transform] packs={} 2.03ms
transform(x)  :24   in def main(cfg):
  COMPREHENSION for x in data  [each iteration]                              :24
    FILTER keep(x)                                                             :24
### python s.py:24 [keep] packs={} 1.99ms
keep(x)  :24   in def main(cfg):
  COMPREHENSION for x in data  [each iteration]                              :24
    in test of FILTER keep(x)                                                  :24
### python s.py:26 [b()] packs={} 2.28ms
b()  :26   in def main(cfg):
  ELSE   ¬cond()                                                            :26
### python s.py:29 [consume] packs={} 0.77ms
consume(e)  :29   in async def h():
  FOREACH e in stream()  [each iteration]                                    :28
### rust s.rs:8 [odd] packs={} 29.31ms
odd(i)  :8   in fn main() {
  FOREACH i in 0..n  [each iteration]                                        :2
    ELSE   ¬(i % 2 == 0) ∧ ¬(i == 3)                                       :7
### rust s.rs:14 [tick] packs={} 2.60ms
tick()  :14   in fn main() {
  'outer LOOP   [each iteration]                                             :12
  ⤴ earlier exit if done() → break 'outer [break] :13
### rust s.rs:17 [go(] packs={} 1.28ms
go(x)  :17   in fn main() {
  CASE Cmd::Go(x)  (of cmd)  guard ready(x)                                  :17
### rust s.rs:21 [transform] packs={} 0.99ms
transform(x)  :21   in fn main() {
  closure[closure] passed to data.iter().map                                 :21
### rust s.rs:24 [par_work] packs={rayon} 8.20ms
par_work()  :24   in fn main() {
  callback/parallel[closure] passed to rayon::scope                          :24
    callback/parallel[closure] passed to spawn                                 :24
  ⤴ earlier exit if pattern Some(z) fails → { return; } [let-else] :23
### rust s.rs:26 [mpi_init] packs={} 1.03ms
mpi_init()  :26   in fn main() {
  region[cfg] (feature = "mpi")                                              :26
  ⤴ earlier exit if pattern Some(z) fails → { return; } [let-else] :23
### rust s.rs:28 [raw_call] packs={} 1.13ms
raw_call()  :28   in fn main() {
  region[unsafe]                                                             :28
  ⤴ earlier exit if pattern Some(z) fails → { return; } [let-else] :23
  ⤴ earlier exit if Err/None → fallible()? [propagate] :27
### c s.c:5 [shm_init] packs={} 22.14ms
shm_init()  :5   in int main(int argc, char **argv) {
  #elif defined(USE_SHM)   ¬USE_MPI                                         :4
### c s.c:7 [serial_init] packs={} 0.61ms
serial_init()  :7   in int main(int argc, char **argv) {
  #ELSE   ¬USE_MPI ∧ ¬defined(USE_SHM)                                   :6
### c s.c:15 [even] packs={} 0.90ms
even(i)  :15   in int main(int argc, char **argv) {
  FOR i = 0; i < n  [each iteration]                                         :9
    ELSE   ¬(rank == 0) ∧ ¬(i % 2)                                         :14
### c s.c:19 [work] packs={openmp} 4.06ms
work(j)  :19   in int main(int argc, char **argv) {
  region[openmp] omp parallel for                                            :18
    FOR j = 0; j < n  [each iteration]                                         :18
### c s.c:21 [done] packs={} 0.80ms
done()  :21   in int main(int argc, char **argv) {
  REPEAT (!done())  [each iteration, loop test]                              :21
### c s.c:24 [one] packs={} 0.84ms
one()  :24   in int main(int argc, char **argv) {
  CASE 1  (of (mode))                                                        :23
### c s.c:30 [dflt] packs={} 0.82ms
dflt()  :30   in int main(int argc, char **argv) {
  DEFAULT  (of (mode))   (mode) ∉ {1; 2}                                   :29
### c s.c:33 [b()] packs={} 1.02ms
b()  :33   in int main(int argc, char **argv) {
  ELSE   ¬c                                                                 :33
  ⤴ earlier exit if (err) → return fail(); [return] :32
### cpp s.cpp:3 [use] packs={} 64.35ms
use(p)  :3   in int main() {
  FOREACH &x : xs  [each iteration]                                          :2
    IF (auto p = get(x); p)                                                    :3
### cpp s.cpp:8 [handle] packs={} 0.51ms
handle(e)  :8   in int main() {
  EXCEPT (const std::exception &e)                                           :7
### cpp s.cpp:10 [inner] packs={} 0.41ms
inner(k)  :10   in int main() {
  closure[lambda] (runs when called)                                         :10
### cpp s.cpp:14 [region] packs={openmp} 13.19ms
region()  :14   in int main() {
  region[openmp] omp parallel                                                :12
    region[openmp] omp single                                                  :14
```

#### Bulk run (robustness and cost)

Every call site was walked in a fresh string parse of its file, so these
times include re-parsing and re-indexing:

- **QCGD:** 552 `subroutine_call` sites in 93 `.f90` files, packs
  `mpi,openmp`. 0 errors after the fallback in step 1 (2 before it).
  3.5 s total, about 6 ms per site, max 103 ms on the first call (parser
  and query load). Frames produced: `if` 422, `else` 55, `elseif` 26,
  `case` 35, `loop:for` 215, plain `loop` 7. 333 sites have at least one
  earlier exit.
- **Lua:** 2016 `function_call` sites in `lua/andrew/fortran/*.lua`, pack
  `nvim`. 0 errors, about 3.5 ms per site. Closures 359, `foreach` 610,
  `while` 109, `if` 957. 967 sites have earlier exits; these are mostly
  `if not x then return end` guards.

With the tree from `vim.treesitter.get_parser(buf)` and the index cached per
procedure, a site costs one path walk (sub-millisecond on the samples:
0.3-1.5 ms including the index).

### 8. Gotchas found (all verified)

- `#match?` / `#not-match?` regexes are run **very magic**: Neovim
  prepends `\v` unless the pattern starts with `\v`, `\m`, `\M` or `\V`.
  `"\\c^\\s*\\(exit\\|cycle\\)\\>"` matched nothing. The fix is
  `"\\c^\\s*(exit|cycle|return|go\\s*to)>"`. `#lua-match?` and `#any-of?`
  avoid the problem.
- `iter_matches(…, { max_start_depth = 0 })` misses wildcard-parent
  patterns (§1). Use one full pass plus a node-id index.
- An `@lifecycle.arm` pattern without its owner captured cannot be grouped
  by the walk. Hence the rule that every arm pattern also captures its
  owner as `@lifecycle.branch`.
- `.` anchors ignore anonymous nodes. `(argument_list (_) . (identifier))`
  matched *every* adjacent pair: the MPI pack captured both `mypid` and
  `ierr` from `CALL MPI_COMM_RANK(MPI_COMM_WORLD, mypid, ierr)` at
  `Main.f90:86`. `(argument_list . (_) . (identifier))` returns `mypid`
  only.
- The Python grammar's `conditional_expression` has no fields. The arms are
  positional: `. (_) @arm . (_) @condition` and `(_) (_) . (_) @arm .`.
- `vim.treesitter.language.inspect(lang).symbols` is a `name → named` map
  on 0.13, not a list.
- Headless runs need nvim-treesitter's `parser/` on `runtimepath`: lazy
  loads it only on buffer events.

### 9. Open risks

- **Grammar drift.** The queries are tied to the lockfile revisions above;
  the bundled Fortran `context.scm` is the precedent. The plugin should
  parse each `lifecycle*.scm` at setup with `pcall` and drop only the
  failing pack, reporting it in `:checkhealth`.
- **Fixed-form Fortran** (`.f`, column-6 continuation) is not covered;
  QCGD is free-form. [INFERENCE] tree-sitter-fortran targets free form
  only.
- **GOTO loops** (QCGD `NbList-MPI.f90`: `110 j = link(j) … GOTO 110`) are
  invisible as loops. They show up only as `GOTO` exits, e.g.
  `earlier exit if (ncom(nb).EQ.1) ∧ (i.GT.0) → GOTO 10` at
  `Share-EAM.f90:50`. A backwards-GOTO detector (target label before the
  jump) could add a `loop[goto]` frame. Not implemented.
- **`!$` conditional-compilation lines** (`!$ CALL omp_set_num_threads(4)`)
  are comments to the grammar, so the call is invisible to both
  tree-sitter and [INFERENCE] the call hierarchy.
- **`#ifdef` that splits a C statement** (e.g. two alternative `if (…) {`
  headers) produces `ERROR` nodes. Arms inside an ERROR subtree are
  unlabeled. A walk that meets an `ERROR` ancestor should label it
  `⚠ unparsed`.
- **Short-circuit operands** (`a or f()`, `x and g()`, `?:` covered,
  `&&`/`||` not) are not labelled. `scan.lua:699` `masked:match(…)` only
  runs when the first operand is falsy. This is an optional
  `@lifecycle.arm` on the right operand of `or`/`and`/`||`/`&&`.
- **Exits are noisy** (333/552 QCGD sites, from setup `STOP`s such as
  `Main.f90:99 IF (nprocess .ne. nnodes) STOP`). The UI should show only
  exits inside the innermost enclosing loop or block, with a "+N earlier
  exits" row. Classifying them is mechanical (all have line and guard).
- **C switch fallthrough**: a call in `case 2` that `case 1` falls into
  is labelled `CASE 2` only.
- **Closure hosts are textual.** Whether `callback/event` runs once, per
  event or never needs the packs' knowledge, not syntax. Exits after a
  closure's *registration* do not affect the closure body; the walk handles
  this because it does not descend into closures.
- **Labels are per call site, not per path.** Composing them along an
  incoming-call path, so that "every 1000" under "each iteration" means
  "every 1000 steps", is the tree builder's job. This slice provides
  `frames[]` with `kind`, `role`, `cond`, `negated`, `notin`, `period`,
  `var`, `line` for that.
- The Rust `cfg` region marks the *next statement* only; `#![cfg]` inner
  attributes and `cfg_if!` macros are not covered.

### 10. Appendix: prototype `walk.lua` (as tested)

```lua
-- Prototype: call-site context walk driven by queries/<lang>/lifecycle*.scm
-- One query pass over the enclosing procedure builds an index node-id -> match
-- records; the walk then reads the index along the call's ancestor path.
local ts = vim.treesitter
local M = {}

local function set(list)
  local s = {}
  for _, v in ipairs(list) do s[v] = true end
  return s
end

-- Per-language adapter: only what queries cannot say.
M.adapters = {
  lua = {
    call = { function_call = 'name' },
    procedure = function(n)
      local t = n:type()
      if t == 'function_declaration' then return true end
      if t ~= 'function_definition' then return false end
      local p = n:parent()
      while p and (p:type() == 'expression_list' or p:type() == 'field' or p:type() == 'table_constructor') do
        p = p:parent()
      end
      return p ~= nil and p:type() ~= 'arguments' -- assigned/returned => procedure; argument => closure
    end,
  },
  python = { call = { call = 'function' }, procedure = set({ 'function_definition' }) },
  rust = { call = { call_expression = 'function', macro_invocation = 'macro' }, procedure = set({ 'function_item' }) },
  c = { call = { call_expression = 'function' }, procedure = set({ 'function_definition' }),
    break_target = set({ 'switch_statement' }) },
  cpp = { call = { call_expression = 'function' }, procedure = set({ 'function_definition' }),
    break_target = set({ 'switch_statement' }) },
  fortran = {
    call = { subroutine_call = 'subroutine', call_expression = false },
    procedure = set({ 'subroutine', 'function', 'program', 'module_procedure' }),
    ci = true,
    words = { ['for'] = 'DO', ['while'] = 'DO WHILE', concurrent = 'DO CONCURRENT', loop = 'DO', ['if'] = 'IF',
      ['elseif'] = 'ELSE IF', ['else'] = 'ELSE', case = 'CASE', default = 'CASE DEFAULT', where = 'WHERE' },
  },
}
-- Comment-delimited directive packs (begin/end pairing over siblings).
M.directive_packs = {
  openmp = {
    prefix = '^%s*![$][oO][mM][pP]%s*',
    loop = set({ 'do', 'parallel do', 'simd', 'do simd', 'parallel do simd', 'taskloop', 'distribute',
      'distribute parallel do', 'teams distribute parallel do', 'target teams distribute parallel do' }),
    block = set({ 'parallel', 'single', 'master', 'masked', 'critical', 'sections', 'section', 'task',
      'workshare', 'parallel sections', 'parallel workshare', 'ordered', 'target', 'teams', 'atomic', 'taskgroup' }),
  },
}

local function sb(n) local _, _, b = n:start(); return b end
local function eb(n) local _, _, b = n:end_(); return b end
local function contains(o, i) return sb(o) <= sb(i) and eb(i) <= eb(o) end
local function line(n) return (n:start()) + 1 end

-- Display text for a byte span: drop comment nodes, Fortran `&` continuations, collapse blanks.
local function span_text(root_node, s, e, src, max)
  local cuts = {}
  local function collect(x)
    for c in x:iter_children() do
      if sb(c) < e and eb(c) > s then
        if c:type() == 'comment' then cuts[#cuts + 1] = { sb(c), eb(c) } else collect(c) end
      end
    end
  end
  collect(root_node)
  local out, pos = {}, s
  for _, c in ipairs(cuts) do
    if c[1] >= pos then out[#out + 1] = src:sub(pos + 1, c[1]); pos = c[2] end
  end
  out[#out + 1] = src:sub(pos + 1, e)
  local t = table.concat(out):gsub('&%s*\n%s*&?', ' '):gsub('\\\n', ' '):gsub('%s+', ' ')
  t = vim.trim(t)
  max = max or 70
  if vim.fn.strchars(t) > max then t = vim.fn.strcharpart(t, 0, max - 1) .. '…' end
  return t
end
local function text(n, src, max)
  if not n then return nil end
  return span_text(n, sb(n), eb(n), src, max)
end

local function is_proc(ad, n)
  if type(ad.procedure) == 'function' then return ad.procedure(n) end
  return ad.procedure[n:type()] == true
end

-- ---------------------------------------------------------------------------
-- Index: node id -> { {cap = capture name, m = match record}, ... }
local function build_index(queries, scope, src)
  local idx = {}
  for _, q in ipairs(queries) do
    for _, match, meta in q:iter_matches(scope, src, 0, -1) do
      local m = { caps = {}, kind = meta['lifecycle.kind'] }
      for id, nodes in pairs(match) do m.caps[q.captures[id]] = nodes end
      for name, nodes in pairs(m.caps) do
        if name:sub(1, 1) ~= '_' then
          for _, n in ipairs(nodes) do
            local l = idx[n:id()] or {}
            idx[n:id()] = l
            l[#l + 1] = { cap = name, m = m }
          end
        end
      end
    end
  end
  return idx
end
local function first(m, name) local l = m.caps[name]; return l and l[1] end
local function has(idx, node, cap)
  for _, e in ipairs(idx[node:id()] or {}) do
    if e.cap == cap then return e end
  end
end

-- arms owned by branch node B (grouped through the @lifecycle.branch capture)
local function arms_of(idx, B)
  local arms = {}
  for _, e in ipairs(idx[B:id()] or {}) do
    if e.cap == 'lifecycle.branch' then
      for _, a in ipairs(e.m.caps['lifecycle.arm'] or {}) do
        arms[#arms + 1] = { node = a, kind = e.m.kind, cond = first(e.m, 'lifecycle.arm.condition'),
          guard = first(e.m, 'lifecycle.arm.guard'), subject = first(e.m, 'lifecycle.branch.subject') }
      end
    end
  end
  table.sort(arms, function(a, b) return sb(a.node) < sb(b.node) end)
  return arms
end

local IF_CHAIN = set({ 'if', 'elseif', 'else', '#if', 'ifdef', '#else', 'default', 'where' })

local function branch_frame(A, T, idx, src)
  local arms = arms_of(idx, A)
  if #arms == 0 then return nil end
  local taken, role, subject
  for _, a in ipairs(arms) do
    subject = subject or a.subject
    if a.cond and contains(a.cond, T) then taken, role = a, 'condition' end
  end
  if not taken then
    for _, a in ipairs(arms) do
      if not a.node:equal(A) and contains(a.node, T) and (not taken or contains(taken.node, a.node)) then taken = a end
    end
  end
  if not taken then
    for _, a in ipairs(arms) do if a.node:equal(A) then taken = a end end
  end
  if not taken then
    if subject and contains(subject, T) then
      return { type = 'branch', kind = arms[1].kind, role = 'subject', line = line(A), node = A, negated = {},
        subject = text(subject, src) }
    end
    return nil -- e.g. the call is in a loop body and the arms are its for-else
  end
  local function paren(s)
    if not s or s:match('^%b()$') or not s:find('[%s=<>]') then return s end
    return '(' .. s .. ')'
  end
  local negated, alts, values = {}, {}, {}
  for _, a in ipairs(arms) do
    if a ~= taken and a.cond then
      local before = a.node:equal(A) or (sb(a.node) < sb(taken.node) and not contains(a.node, taken.node))
      if before and IF_CHAIN[taken.kind] and IF_CHAIN[a.kind] then
        negated[#negated + 1] = paren(text(a.cond, src, 40))
      elseif taken.kind == 'default' and a.kind == 'case' then
        values[#values + 1] = text(a.cond, src, 20) -- CASE DEFAULT: none of the listed values
      end
    end
    if a ~= taken and not contains(a.node, taken.node) then
      alts[#alts + 1] = { kind = a.kind, cond = text(a.cond, src, 30), line = line(a.node) }
    end
  end
  local notin
  if #values > 0 then
    notin = ('%s ∉ {%s}'):format(text(subject, src, 20) or '?', table.concat(values, '; '))
  end
  -- a match guard sits inside the pattern node (Rust): show the pattern without it
  local cond = text(taken.cond, src)
  if taken.guard and taken.cond and contains(taken.cond, taken.guard) then
    cond = span_text(taken.cond, sb(taken.cond), sb(taken.guard), src, 70):gsub('%s*if$', '')
  end
  return {
    type = 'branch', kind = taken.kind, role = role, line = line(taken.node), node = A, arm = taken.node,
    cond = cond, guard = text(taken.guard, src), negated = negated, alternatives = alts,
    subject = text(subject, src), notin = notin,
  }
end

local function loop_frame(A, T, idx, src)
  local best, var, label
  for _, e in ipairs(idx[A:id()] or {}) do
    if e.cap == 'lifecycle.loop' then
      if not best or (first(e.m, 'lifecycle.loop.header') and not first(best.m, 'lifecycle.loop.header')) then best = e end
    elseif e.cap == 'lifecycle.loop.var' then
      var = var -- vars are attached to the node, see below
    end
  end
  if not best then return nil end
  -- var/label may come from any match rooted here (C: separate var patterns)
  for _, e in ipairs(idx[A:id()] or {}) do
    if e.cap == 'lifecycle.loop' then
      var = var or first(e.m, 'lifecycle.loop.var')
      label = label or first(e.m, 'lifecycle.loop.label')
    end
  end
  if not var then
    for c in A:iter_children() do
      for _, e in ipairs(idx[c:id()] or {}) do if e.cap == 'lifecycle.loop.var' then var = c end end
      for cc in c:iter_children() do
        for _, e in ipairs(idx[cc:id()] or {}) do if e.cap == 'lifecycle.loop.var' and not var then var = cc end end
        for ccc in cc:iter_children() do
          for _, e in ipairs(idx[ccc:id()] or {}) do if e.cap == 'lifecycle.loop.var' and not var then var = ccc end end
        end
      end
    end
  end
  local m = best.m
  local once, header = first(m, 'lifecycle.loop.once'), first(m, 'lifecycle.loop.header')
  local role = 'each'
  if once and contains(once, T) then role = 'once'
  elseif header and contains(header, T) then role = 'header' end
  local htext
  if header then
    local s = (var and sb(var) < sb(header)) and sb(var) or sb(header) -- Python/Rust: "x in xs"
    htext = span_text(A, s, eb(header), src, 60)
  end
  return { type = 'loop', kind = m.kind, role = role, line = line(A), label = text(label, src),
    header = htext or '', var = text(var, src) }
end

local function closure_frame(A, idx, src, ad)
  local e = has(idx, A, 'lifecycle.closure')
  if not e then return nil end
  -- host: the call whose arguments hold the closure
  local host, p = nil, A:parent()
  while p and not is_proc(ad, p) do
    local f = ad.call[p:type()]
    if f ~= nil then
      local fnode = f and p:field(f)[1] or p:named_child(0)
      host = text(fnode, src, 50)
      break
    end
    local t = p:type()
    if t:find('statement') or t:find('declaration') or t == 'block' or t == 'assignment' then break end
    p = p:parent()
  end
  return { type = 'closure', kind = e.m.kind, line = line(A), host = host }
end

local function region_frames(A, idx, src)
  local out = {}
  for _, e in ipairs(idx[A:id()] or {}) do
    if e.cap == 'lifecycle.region' then
      out[#out + 1] = { type = 'region', kind = e.m.kind, line = line(A),
        directive = text(first(e.m, 'lifecycle.region.directive'), src) }
    end
  end
  return out
end

-- Sibling-delimited constructs at level A: Fortran label-DO and directive comments.
local function sibling_frames(C, idx, src, packs)
  local out, ends = {}, {}
  local S = C:prev_named_sibling()
  while S do
    local flat = has(idx, S, 'lifecycle.loop.flat')
    if flat then
      local label = text(first(flat.m, 'lifecycle.loop.label'), src)
      local closed = false
      local X = S:next_named_sibling()
      while X and not X:equal(C) do
        local nxt = X:next_named_sibling()
        if X:type() == 'statement_label' and text(X, src) == label and not (nxt and nxt:equal(C)) then closed = true end
        X = nxt
      end
      if not closed then
        table.insert(out, 1, { type = 'loop', kind = flat.m.kind, role = 'each', line = line(S), label = label,
          header = text(first(flat.m, 'lifecycle.loop.header'), src), var = text(first(flat.m, 'lifecycle.loop.var'), src) })
      end
    end
    local d = has(idx, S, 'lifecycle.directive')
    local spec = d and M.directive_packs[d.m.kind]
    if spec then
      local body = text(S, src, 300):gsub(spec.prefix, ''):lower()
      local is_end = body:match('^end%s*') ~= nil
      body = body:gsub('^end%s*', '')
      local name, words = nil, {}
      for w in body:gmatch('[%a_]+') do
        words[#words + 1] = w
        local cand = table.concat(words, ' ')
        if spec.loop[cand] or spec.block[cand] then name = cand end
      end
      if name then
        if is_end then
          ends[name] = (ends[name] or 0) + 1
        elseif (ends[name] or 0) > 0 then
          ends[name] = ends[name] - 1
        else
          local applies = spec.block[name]
          if not applies then -- loop construct: only the DO right after it
            local nxt = S:next_named_sibling()
            while nxt and nxt:type() == 'comment' do nxt = nxt:next_named_sibling() end
            applies = nxt and nxt:equal(C)
          end
          if applies then
            table.insert(out, 1, { type = 'region', kind = d.m.kind, line = line(S), directive = text(S, src) })
          end
        end
      end
    end
    S = S:prev_named_sibling()
  end
  return out
end

-- Earlier exits that can skip the call: in a previous sibling subtree of a path
-- node, in the same arm as the call, not inside a nested closure/procedure,
-- and (break/continue/EXIT/CYCLE) not aimed at a loop nested inside that sibling.
local function exit_frames(path, pi, idx, src, ad)
  local out, seen = {}, {}
  for i = pi, #path - 1 do
    local A, C = path[i], path[i + 1]
    -- the arm (of A, or of A's owner when A is a switch body) that holds x
    local owners = { A, A:parent() }
    local function arm_key(x)
      for _, o in ipairs(owners) do
        for _, a in ipairs(o and arms_of(idx, o) or {}) do
          if not a.node:equal(o) and contains(A, a.node) and contains(a.node, x) then return a.node:id() end
        end
      end
      return 'root'
    end
    local armC = arm_key(C)
    local S = C:prev_named_sibling()
    while S do
      if arm_key(S) == armC then
        local stack = { S }
        while #stack > 0 do
          local n = table.remove(stack)
          local ex = has(idx, n, 'lifecycle.exit')
          local nested = (has(idx, n, 'lifecycle.closure') or is_proc(ad, n))
          if ex and not seen[n:id()] then
            seen[n:id()] = true
            local kind = ex.m.kind
            local t = text(n, src, 40)
            local tl = t:lower()
            local loopish = kind == 'break' or kind == 'continue'
              or (kind == 'jump' and (tl:match('^exit') or tl:match('^cycle')))
            -- guard: conditions of arms between the exit and S; inner loop target
            local guard, inner_loop = {}, false
            local xlabel = text(first(ex.m, 'lifecycle.exit.target'), src)
              or (kind == 'jump' and tl:match('^%a+%s+([%w_]+)$')) or nil
            local x = n:parent()
            while x and not x:equal(A) do
              local lf = has(idx, x, 'lifecycle.loop') and loop_frame(x, n, idx, src)
              if lf or (ad.break_target and ad.break_target[x:type()]) then
                local lab = lf and lf.label and lf.label:gsub(':$', ''):lower()
                if not xlabel or lab == xlabel:lower() then inner_loop = true end
              end
              local bf = branch_frame(x, n, idx, src)
              if bf and bf.role ~= 'condition' then
                local g = bf.cond or bf.notin or (#bf.negated > 0 and ('¬' .. table.concat(bf.negated, ' ∧ ¬')))
                  or bf.kind:upper()
                table.insert(guard, 1, g)
              end
              x = x:parent()
            end
            local unless = first(ex.m, 'lifecycle.exit.unless')
            if kind == 'propagate' then guard[#guard + 1] = 'Err/None' end
            if unless then guard = { 'pattern ' .. text(unless, src, 30) .. ' fails' } end
            if not (loopish and inner_loop) then
              out[#out + 1] = { type = 'exit', kind = kind, line = line(n), text = t,
                guard = #guard > 0 and table.concat(guard, ' ∧ ') or 'always' }
            end
            -- do not descend: exits nested in this exit (let-else block) are covered
          elseif not nested then
            for c in n:iter_children() do if c:named() then stack[#stack + 1] = c end end
          end
        end
      end
      S = S:prev_named_sibling()
    end
  end
  table.sort(out, function(a, b) return a.line < b.line end)
  return out
end

-- Merge an `else` arm with the if nested in it (C/Rust else-if, #elif chains).
local function merge_else_if(frames)
  local out = {}
  for _, f in ipairs(frames) do
    local prev = out[#out]
    local merged = false
    if f.type == 'branch' and prev and prev.type == 'branch' and prev.arm
      and (prev.kind == 'else' or prev.kind == '#else') then
      local e = prev.arm
      local only = e:named_child_count() == 1 and e:named_child(0) or nil
      if e:equal(f.node) or (only and only:equal(f.node)) then
        f.negated = vim.list_extend(vim.list_extend({}, prev.negated), f.negated)
        if f.kind == 'if' or f.kind == '#if' or f.kind == 'ifdef' then f.chained = true end
        out[#out] = f
        merged = true
      end
    end
    if not merged then out[#out + 1] = f end
  end
  return out
end

-- Fold a pack region whose node is a closure into the closure frame.
local function merge_region_closure(frames)
  local out = {}
  for _, f in ipairs(frames) do
    local prev = out[#out]
    if f.type == 'closure' and prev and prev.type == 'region' and prev.line == f.line and prev.directive then
      f.region = prev.kind
      f.host = prev.directive
      out[#out] = f
    else
      out[#out + 1] = f
    end
  end
  return out
end

-- Period: MOD(var, N) / var % N in a condition, var = an enclosing loop variable.
local function periods(frames, ci)
  local vars = {}
  for _, f in ipairs(frames) do
    if f.type == 'loop' and f.var then vars[#vars + 1] = ci and f.var:lower() or f.var end
    if f.type == 'branch' and f.cond and #vars > 0 then
      local c = ci and f.cond:lower() or f.cond
      for _, v in ipairs(vars) do
        local n = c:match('mod%s*%(%s*' .. vim.pesc(v) .. '%s*,%s*([%w_]+)%s*%)')
          or c:match('%f[%w_]' .. vim.pesc(v) .. '%s*%%%s*([%w_]+)')
        if n then f.period = n end
      end
    end
  end
end

function M.walk(lang, src, row, col, packs)
  local ad = M.adapters[lang]
  local queries = { ts.query.get(lang, 'lifecycle') }
  for _, p in ipairs(packs or {}) do
    local ok, q = pcall(ts.query.get, lang, 'lifecycle_' .. p)
    if ok and q then queries[#queries + 1] = q end
  end
  local root = ts.get_string_parser(src, lang):parse()[1]:root()
  local start = root:named_descendant_for_range(row, col, row, col)
  local T = start
  while T and ad.call[T:type()] == nil do T = T:parent() end
  if not T then
    -- zero-width position on a boundary (e.g. Fortran `IF (c) &` + CALL on the
    -- next line resolves to the IF): take the first call starting at/after it
    local stack = { start }
    while #stack > 0 and not T do
      local n = table.remove(stack, 1)
      local r, c = n:start()
      if ad.call[n:type()] ~= nil and (r > row or (r == row and c >= col)) then T = n end
      for ch in n:iter_children() do if ch:named() then stack[#stack + 1] = ch end end
    end
  end
  assert(T, 'no call at position')
  local path = {}
  local p = T
  while p do table.insert(path, 1, p); p = p:parent() end
  local pi = 1
  for i = #path - 1, 1, -1 do
    if is_proc(ad, path[i]) then pi = i; break end
  end
  local idx = build_index(queries, path[pi], src)
  local frames = {}
  for i = pi, #path - 1 do
    local A, C = path[i], path[i + 1]
    if i > pi then
      vim.list_extend(frames, region_frames(A, idx, src))
      local lf = loop_frame(A, T, idx, src)
      if lf then frames[#frames + 1] = lf end
      local bf = branch_frame(A, T, idx, src)
      if bf then frames[#frames + 1] = bf end
      local cf = closure_frame(A, idx, src, ad)
      if cf then frames[#frames + 1] = cf end
    end
    vim.list_extend(frames, sibling_frames(C, idx, src, packs))
  end
  -- regions that are the call itself (sibling-applied directive on the call statement)
  vim.list_extend(frames, region_frames(T, idx, src))
  frames = merge_region_closure(merge_else_if(frames))
  periods(frames, ad.ci)
  return {
    call = text(T, src, 60), line = line(T),
    procedure = pi == 1 and '(file top level)' or (src:sub(sb(path[pi]) + 1, eb(path[pi])):match('^[^\n]*')),
    frames = frames, exits = exit_frames(path, pi, idx, src, ad),
  }
end

function M.render(r, lang)
  local words = (M.adapters[lang] or {}).words or {}
  local function W(k) return words[k] or k:upper() end
  local lines = { ('%s  :%d   in %s'):format(r.call, r.line, r.procedure) }
  local depth = 1
  for _, f in ipairs(r.frames) do
    local s
    if f.type == 'loop' then
      local role = f.role == 'once' and 'once, in loop header'
        or f.role == 'header' and 'each iteration, loop test' or 'each iteration'
      s = ('%s%s %s  [%s]'):format(f.label and (f.label .. ' ') or '', W(f.kind), f.header, role)
    elseif f.type == 'branch' then
      local k = f.kind
      local head
      if f.role == 'condition' then head = 'in test of ' .. W(k) .. ' ' .. (f.cond or '')
      elseif f.role == 'subject' then head = 'in subject of ' .. W(k) .. ' ' .. (f.subject or '')
      elseif k == 'case' then head = ('%s %s  (of %s)'):format(W(k), f.cond or '?', f.subject or '?')
      elseif k == 'default' then head = ('%s  (of %s)'):format(W(k), f.subject or '?')
      elseif f.chained then head = (k:sub(1, 1) == '#' or k == 'ifdef') and ('#elif ' .. (f.cond or ''))
        or (W('elseif') .. ' ' .. (f.cond or ''))
      elseif f.cond then head = W(k) .. ' ' .. f.cond
      else head = W(k) end
      if f.guard then head = head .. '  guard ' .. f.guard end
      if #f.negated > 0 then head = head .. '   ¬' .. table.concat(f.negated, ' ∧ ¬') end
      if f.notin then head = head .. '   ' .. f.notin end
      if f.period then head = head .. '   ⟳ every ' .. f.period end
      s = head
    elseif f.type == 'region' then
      s = ('region[%s] %s'):format(f.kind or '?', f.directive or '')
    elseif f.type == 'closure' then
      s = ('%s[%s]%s'):format(f.region and ('callback/' .. f.region) or 'closure', f.kind,
        f.host and (' passed to ' .. f.host) or ' (runs when called)')
    end
    lines[#lines + 1] = ('%s%-74s :%d'):format(('  '):rep(depth), s, f.line)
    depth = depth + 1
  end
  for _, e in ipairs(r.exits) do
    lines[#lines + 1] = ('  ⤴ earlier exit if %s → %s [%s] :%d'):format(e.guard, e.text, e.kind, e.line)
  end
  return table.concat(lines, '\n')
end

return M
```

### 11. Appendix: sample files used in §7

#### `s.f90`

```
     1	program p
     2	  use mpi
     3	  integer :: i, j, istep
     4	#ifdef USE_MPI
     5	  call mpi_init(ierr)
     6	#else
     7	  call serial_init()
     8	#endif
     9	  main_loop: do istep = 1, nsteps
    10	    if (mod(istep, nwrite) == 0) call swrite(istep)
    11	    if (myrank == 0) then
    12	      call root_only()
    13	    else if (lgot .eq. 2) then
    14	      call lgot_two(a, &
    15	                    b)
    16	    else
    17	      select case (nwritetype)
    18	      case (1)
    19	        call swrite_one()
    20	      case (2, 3)
    21	        call swrite_many()
    22	      case default
    23	        stop 'bad'
    24	      end select
    25	    end if
    26	    !$omp parallel do private(j)
    27	    do j = 1, n
    28	      if (skip(j)) cycle
    29	      call work(j)
    30	    end do
    31	    !$omp end parallel do
    32	    do while (err > tol)
    33	      call iterate()
    34	      if (err < 0) exit main_loop
    35	    end do
    36	    do 10 i = 1, 3
    37	      call labelled(i)
    38	10  continue
    39	    do concurrent (i = 1:n, mask(i))
    40	      call pure_thing(i)
    41	    end do
    42	    where (a > 0)
    43	      b = f(a)
    44	    elsewhere
    45	      b = 0
    46	    end where
    47	    block
    48	      call in_block()
    49	    end block
    50	    associate (x => a(1))
    51	      call assoc(x)
    52	    end associate
    53	    select type (obj)
    54	    type is (foo)
    55	      call foo_thing()
    56	    class default
    57	      call other()
    58	    end select
    59	  end do main_loop
    60	  if (x) return
    61	contains
    62	  subroutine s()
    63	    !$omp critical
    64	    call crit()
    65	    !$omp end critical
    66	  end subroutine
    67	end program
```

#### `plain.f90`

```
     1	subroutine q()
     2	  do
     3	    call x()
     4	    if (c) exit
     5	  end do
     6	  10 call y()
     7	end subroutine
```

#### `s.lua`

```
     1	local M = {}
     2	function M.setup(opts)
     3	  for i, v in ipairs(opts) do
     4	    if v.enabled then
     5	      run(v)
     6	    elseif v.lazy then
     7	      defer(v)
     8	    else
     9	      skip(v)
    10	    end
    11	  end
    12	  for i = 1, 10 do work(i) end
    13	  while busy() do poll() end
    14	  repeat tick() until done()
    15	  vim.api.nvim_create_autocmd('BufEnter', {
    16	    callback = function(ev)
    17	      if not ev.buf then return end
    18	      attach(ev.buf)
    19	    end,
    20	  })
    21	  do
    22	    scoped()
    23	  end
    24	  local ok, err = pcall(function() risky() end)
    25	  vim.schedule(function() later() end)
    26	end
    27	return M
```

#### `s.py`

```
     1	def main(cfg):
     2	    for item in cfg.items:
     3	        if item.kind == 1:
     4	            handle(item)
     5	        elif item.kind == 2:
     6	            other(item)
     7	        else:
     8	            fallback(item)
     9	    while running():
    10	        step()
    11	    try:
    12	        risky()
    13	    except ValueError as e:
    14	        recover(e)
    15	    finally:
    16	        cleanup()
    17	    with open(f) as fh:
    18	        read(fh)
    19	    match cmd:
    20	        case "go" if ready():
    21	            go()
    22	        case _:
    23	            stop()
    24	    xs = [transform(x) for x in data if keep(x)]
    25	    cb = lambda y: inner(y)
    26	    z = a() if cond() else b()
    27	    async def h():
    28	        async for e in stream():
    29	            await consume(e)
    30	    return xs
```

#### `s.rs`

```
     1	fn main() {
     2	    for i in 0..n {
     3	        if i % 2 == 0 {
     4	            even(i);
     5	        } else if i == 3 {
     6	            three(i);
     7	        } else {
     8	            odd(i);
     9	        }
    10	    }
    11	    while busy() { poll(); }
    12	    'outer: loop {
    13	        if done() { break 'outer; }
    14	        tick();
    15	    }
    16	    match cmd {
    17	        Cmd::Go(x) if ready(x) => go(x),
    18	        Cmd::Stop => { stop(); }
    19	        _ => other(),
    20	    }
    21	    let v: Vec<_> = data.iter().map(|x| transform(x)).collect();
    22	    if let Some(y) = maybe() { use_it(y); }
    23	    let Some(z) = opt() else { return; };
    24	    rayon::scope(|s| { s.spawn(|_| par_work()); });
    25	    #[cfg(feature = "mpi")]
    26	    mpi_init();
    27	    let r = fallible()?;
    28	    unsafe { raw_call(); }
    29	}
    30	#[test]
    31	fn t() { check(); }
```

#### `r2.rs`

```
     1	fn f() {
     2	    let v: Vec<_> = data.par_iter().map(|x| heavy(x)).collect();
     3	    let w: Vec<_> = data.iter().map(|x| light(x)).collect();
     4	}
```

#### `s.c`

```
     1	int main(int argc, char **argv) {
     2	#ifdef USE_MPI
     3	  MPI_Init(&argc, &argv);
     4	#elif defined(USE_SHM)
     5	  shm_init();
     6	#else
     7	  serial_init();
     8	#endif
     9	  for (int i = 0; i < n; i++) {
    10	    if (rank == 0) {
    11	      root();
    12	    } else if (i % 2) {
    13	      odd(i);
    14	    } else
    15	      even(i);
    16	  }
    17	#pragma omp parallel for
    18	  for (int j = 0; j < n; j++)
    19	    work(j);
    20	  while (busy()) poll();
    21	  do { tick(); } while (!done());
    22	  switch (mode) {
    23	  case 1:
    24	    one();
    25	    break;
    26	  case 2: {
    27	    two();
    28	  }
    29	  default:
    30	    dflt();
    31	  }
    32	  if (err) return fail();
    33	  int y = c ? a() : b();
    34	  return 0;
    35	}
```

#### `s.cpp`

```
     1	int main() {
     2	  for (auto &x : xs) {
     3	    if (auto p = get(x); p) use(p);
     4	  }
     5	  try {
     6	    risky();
     7	  } catch (const std::exception &e) {
     8	    handle(e);
     9	  }
    10	  auto f = [&](int k) { inner(k); };
    11	  #pragma omp parallel
    12	  {
    13	    #pragma omp single
    14	    region();
    15	  }
    16	  if constexpr (N > 1) multi();
    17	  throw err();
    18	}
```


## Appendix D. Capability packs

Slice: the optional packs a user config turns on per language. For each pack this covers
(a) extra entry points, (b) extra edges the call hierarchy misses, with draft detection,
(c) extra call-site labels, (d) profile adapters, and (e) auto-detection.

Everything was gathered on 2026-11-26 against Neovim v0.13.0-dev-2122, the parsers in
`~/.local/share/nvim/lazy/nvim-treesitter/parser/`, and the language servers the user's config
starts. Probes ran headless (`nvim -u NONE`) on scratch files in `/tmp/lcp`, deleted afterwards.
Anything not observed is marked **[INFERENCE]**.

---

### 0. Probed facts that shape every pack

| # | Fact (observed) | Consequence for packs |
|---|---|---|
| F1 | **clangd** (mason) `callHierarchy/incomingCalls` also returns references that are not calls. `handler ← main [27:17]` for `signal(SIGINT, handler)`, `worker ← main [29:27]` for `pthread_create(&t,NULL,worker,NULL)`, `cleanup ← main [28:9]` for `atexit(cleanup)`. | C/C++ packs do not need to *find* these edges. They need to **classify** them, because today they render as plain calls. |
| F2 | clangd reports a dispatch-table entry as an incoming call from a **variable**: `fast ← table (kind 13 = Variable)` for `static const struct ops table = { .run = fast };`. The indirect call `o->run(1)` in `go` is invisible. | The walk has to treat `from.kind == 13` as a dispatch node rather than a caller. The signals/callbacks pack labels it `◇ via table.run` and lists candidate dispatch sites. |
| F3 | **rust-analyzer** returns non-call references too: `worker ← main [9:26]` for `thread::spawn(worker)` and `compute ← main [12:49]` for `.map(compute)`. A call inside a closure is credited to the enclosing fn (`compute ← main [10:35]` for `thread::spawn(move \|\| compute(2))`; `← amain [19:43]` for `spawn_blocking(\|\| compute(3))`). | The Rust packs add **labels** (thread or task boundary), not edges, by walking up from the `fromRange` to the closure or async block. |
| F4 | **ty 0.0.110** (mason; first on Neovim's PATH per `init.lua:1-8`; `lspconfig.lua:696-707` enables it) supports `callHierarchy`. `work ← health, fetch`, but **not** `Thread(target=work)` (:32), `ex.submit(work, 2)` (:34) or `p.map(work, …)` (:36). Its `textDocument/references` **does** return 32:28, 34:18 and 36:14. (The conda `ty 0.0.40` on the shell PATH answers "Unknown request".) | The Python packs must **add** edges. Generic recipe: `references − incomingCalls.fromRanges` = candidate registrations, which pack classifiers then type. |
| F5 | **pylsp** (mason) has `callHierarchyProvider = nil`. **fortls** also has `nil`; the in-process `fortran/lsp_callhierarchy.lua` fills that role. | Python's call hierarchy comes from ty. Fortran's comes from the in-process engine. |
| F6 | **lua_ls 3.19.2 (mason) and 3.14.0 (conda)** answer `textDocument/prepareCallHierarchy` with `-32601 MethodNotFound`. `textDocument/references` works and returns every use of `refresh`: `7:69 8:35 11:15 12:26 17:37`, i.e. the call inside the anonymous callback, the keymap rhs, `vim.schedule(refresh)`, the call inside the `defer_fn` callback, and the lazy `keys` entry. | For Lua the core walk is *references + Tree-sitter enclosing function* (another slice). The nvim pack's classifier is what makes those references meaningful. |
| F7 | A running Neovim can list live callbacks. `nvim_get_autocmds()`, `nvim_get_keymap()` and `nvim_get_commands({})` all expose `callback` (a function). `debug.getinfo(cb,"S")` gives `short_src:linedefined`. Probe: `autocmd BufWritePost *.f90 -> live.lua:1`, `keymap \q -> live.lua:1`, command keys include `callback`. | The nvim pack gets **exact live/dead** marking for free, with no config parsing. |
| F8 | GCC outlines OpenMP regions as `<parent>._omp_fn.N`. `omp.c`: `step._omp_fn.0/1/2` for parallel-for, parallel and task. gfortran: `MAIN__._omp_fn.0/1/2`. Runtime entry symbols: `GOMP_parallel`, `GOMP_task`, `GOMP_single_start`, `GOMP_barrier`. | gprof and perf report time against `X._omp_fn.N`. The OpenMP pack's name normalizer maps it back to `X` plus the N-th region. |
| F9 | LuaJIT `jit.p` ships in Neovim (`runtime/lua/jit/p.lua`). `require("jit.p").start("Gpl-100", file)` writes folded stacks of `file:line` frames, caller first: `jp.lua:4;jp.lua:2;jp.lua:1 4`. | A zero-install Lua profile adapter: per-call-site sample counts. |
| F10 | Snacks profiler (`snacks/profiler/core.lua:132-187`) only wraps functions in **module tables** (`attach_mod`) and **autocmd callbacks** (`M.autocmd`). Each trace has `def` and `ref` (caller `file:line`, `core.lua:100-112`). Local functions are not traced. | Snacks gives per-edge timings for `M.fn` and autocmds. jit.p is needed for local functions. |
| F11 | The user's config, scanned with the draft `lua2.scm` (352 files under `lua/`), contains: `vim.keymap.set` ×198, `nvim_create_user_command` ×168, `vim.schedule` ×135, `callback =` fields ×126, `nvim_create_autocmd` ×117, lazy `config =` ×28, `vim.system` ×21, uv `:start` ×16, `build =` ×15, `vim.ui.select` ×13, `schedule_wrap` ×12, `defer_fn` ×12. | In the user's own Lua, most edges are callback edges. Without the nvim pack the lifecycle view of most config functions would be empty. |
| F12 | QCGD (`~/Desktop/QCGD-Code/code/*.f90`, 93 files, tree-sitter-fortran parsed all with 0 error trees): 186 collective calls, **0** under a `mypid` guard; all **93/93** `MPI_SEND`/`MPI_RECV` calls under a `mypid` guard. The rank variable comes from `CALL MPI_COMM_RANK(MPI_COMM_WORLD, mypid, ierr)` (`Main.f90:86`) and is used in 51 files. | Rank-guard detection has to be **project-wide by variable name**, seeded from the `MPI_Comm_rank` output argument. The "collective under rank guard" hazard has no false positives on this code. |

---

### 1. Pack contract (proposal; align with ArchitectureConfig)

#### 1.1 Config

The user's example ("Fortran with MPI and OpenMP on, C++ with OpenMP only") as config:

```lua
require("lifecycle").setup({
  packs = {
    fortran = { mpi = true,  openmp = true, openacc = "auto", cuda = false },
    cpp     = { openmp = true, mpi = false, cuda = "auto", hip = "auto", threads = "auto", signals = "auto" },
    c       = { mpi = "auto", openmp = "auto", threads = "auto", signals = true },
    rust    = { threads = true, async = "auto", rayon = "auto", mpi = false },
    python  = { asyncio = "auto", threads = "auto", multiprocessing = "auto",
                web = "auto", cli = "auto", pytest = "auto", mpi = "auto" },
    lua     = { nvim = "auto", lazy = "auto" },
  },
  -- per-project overrides (rank variable names, profile files) in .lifecycle.lua or vim.g
})
```

- Each value is `true`, `false` or `"auto"` (§9). Absent means `"auto"`.
- A pack is one module per runtime model (`lifecycle.packs.mpi`) with one adapter per language
  (`lifecycle.packs.mpi.fortran`, `.c`, `.python`). Shared data lives in the pack root, e.g.
  `mpi.routines` (§2.3). `c` and `cpp` share an adapter wherever node types match (§A.1 shows where they don't).

#### 1.2 Interface

```lua
---@class lifecycle.Pack
---@field id string                         "mpi"
---@field langs table<string, lifecycle.PackAdapter>
---@field profiles? table<string, lifecycle.ProfileAdapter>  -- §10

---@class lifecycle.PackAdapter
---@field detect fun(ctx: lifecycle.Ctx): boolean|nil        -- §9; nil = no opinion
---@field entries? fun(ctx, file): lifecycle.Entry[]        -- extra roots (a)
---@field edges? fun(ctx, file): lifecycle.Edge[]           -- edges the LSP lacks (b), cached per file+mtime
---@field classify? fun(ctx, ref: lifecycle.Ref): lifecycle.Edge|nil
---       -- types a non-call reference that clangd/RA put in incomingCalls (F1, F3),
---       -- or that references() returned and incomingCalls did not (F4, F6)
---@field labels? fun(ctx, site: lifecycle.Site): lifecycle.Label[]   -- (c)
---@field normalize_symbol? fun(name: string): string, table?          -- profile join (§10.2)

---@class lifecycle.Edge
---@field kind "call"|"ref"|"register"|"trigger"|"defer"|"spawn"|"launch"|"dispatch"|"implicit"
---@field from lifecycle.Node      -- for "trigger": a synthetic event node (autocmd, signal, route…)
---@field to lifecycle.Node
---@field site {path:string, lnum:integer, col:integer}
---@field text string              -- "registered as SIGINT handler", "tokio::spawn"
---@field pack string

---@class lifecycle.Label
---@field pack string
---@field kind string              -- "mpi.collective", "omp.parallel", "rust.spawn", …
---@field text string              -- short badge: "Allreduce · collective"
---@field scope "site"|"inherit"   -- inherit = holds for every node below this site on the path
---@field severity? "info"|"warn"
---@field range? integer[]         -- the construct, for K (guard chain) and jump
---@field facts? table             -- {root="0", comm="MPI_COMM_WORLD", threads="num_threads(4)"}
```

#### 1.3 Edge kinds and how the tree draws them

| kind | meaning | glyph | examples |
|---|---|---|---|
| `call` | direct synchronous call (LSP) | `─▶` | everything today |
| `register` | A makes B callable later; B does **not** run here | `┄▶` "armed by" | `signal`, `atexit`, `nvim_create_autocmd`, `@app.route` |
| `trigger` | external event → callback; this is the real root | `⚡` | SIGINT, `BufWritePost *.f90`, `GET /health`, `<leader>x` |
| `defer` | same thread, runs later | `⇢` | `vim.schedule`, `!$omp task`, `asyncio.create_task`, `cudaLaunchHostFunc` |
| `spawn` | runs concurrently on another thread/task/process | `⇉` | `pthread_create`, `thread::spawn`, `tokio::spawn`, `Pool.map` |
| `launch` | host → device | `⤳` | `k<<<g,b>>>()`, `hipLaunchKernelGGL`, `!$acc parallel` |
| `dispatch` | through a table, variable or handle | `◇` | `struct ops { .run = fast }`, `MPI_Op_create(fn)` → `MPI_Allreduce(…, op, …)` |
| `implicit` | the language calls it; no source text does | `∘` | C++/Rust `drop`, pytest fixture injection, `__attribute__((constructor))` |

A callback gets **two** parents in the reversed tree: the `trigger` (when it runs) and the
`register` path (what must happen first for it to be armed). The view shows the trigger as the
root and the registration path as a folded `armed by: M.setup ← config (lazy, VeryLazy)` row.
This keeps the "every path from an entry point" promise honest.

#### 1.4 Inherited labels and cross-pack hazards

Labels with `scope = "inherit"` flow down the reversed tree: a call site inside
`!$omp parallel` makes every callee below it "in parallel region". The leaf shows a summary
badge (`⇉ omp parallel @Forces.f90:40 · rank 0 only @Main.f90:300`). Cross-pack rules then run
over the inherited set on each path:

| rule | condition on one path | badge |
|---|---|---|
| collective under rank guard | `mpi.collective` site with an inherited `mpi.rank_guard` on the same communicator | ⚠ "not every rank reaches this collective" (0 hits on QCGD, F12) |
| MPI inside threads | `mpi.*` site with inherited `omp.parallel` / `threads.spawn` | ⚠ "needs MPI_THREAD_MULTIPLE" (or SERIALIZED/FUNNELED if inside `single`/`masked`); compare with the `required` argument of `MPI_Init_thread` |
| orphaned worksharing | callee contains `!$omp do` / `#pragma omp for`, and the path has no inherited `omp.parallel` | info "binds to a team of one; runs serially here" (semantics from `data/openmp.lua` `parallel.description`) |
| blocking in async | inherited `async.task` plus a call to a known blocking function (`std::thread::sleep`, `std::fs::*`, `time.sleep`, `requests.*`) | ⚠ "blocks the executor" |
| fast event context | inherited `nvim.fast` (uv callback) plus a `vim.api.*` / `vim.fn.*` call not marked api-fast | ⚠ E5560 (`:h lua-loop-callbacks`, lua.txt:477-491) |
| async-signal-unsafe | inherited `c.signal_handler` plus `printf`/`malloc`/`exit`… | ⚠ "not async-signal-safe" |
| device boundary | inherited `gpu.device` plus a callee that is neither `__device__` nor `!$acc routine` | ⚠ "host function on a device path" |

---

### 2. MPI pack

Languages: Fortran (`use mpi`, `use mpi_f08`, `include 'mpif.h'`), C/C++ (`MPI_*`), Python (mpi4py).
Rust `mpi` crate (rsmpi): detection only **[INFERENCE: API shapes not probed]**.

| | Fortran | C / C++ | Python (mpi4py) |
|---|---|---|---|
| **(a) Entries** | none new; `PROGRAM` runs once **per rank** (badge "×nprocs") | `main` per rank | `if __name__ == "__main__"` per rank |
| **(b) Edges** | `dispatch`: `MPI_Op_create(fn, commute, op)` → each collective that passes `op` as its `op` argument (registry: `op` arg in 27 interfaces). `register`: `MPI_Comm_create_errhandler(fn)`, `MPI_Comm_create_keyval(copy, delete)`, `MPI_Grequest_start(query, free, cancel)`. Fortran passes these as actual arguments; the engine must keep an actual argument that names a project procedure. | Same set; clangd already reports them as refs (F1), so the pack only classifies. `MPI_Comm_spawn("exe")` → `spawn` edge into another program (a string, so leaf only). | `MPI.Op.Create(fn)`: ty's incomingCalls misses it (F4), so the pack adds it from `references()`. |
| **(c) Labels** | per MPI call site: class (§2.3), blocking or not, root/dest/source/tag/comm argument text taken from `interface[]`. Per guard: `rank_guard` (inherit) with kind root-only / subset / parity / self-skip. Per region: "between `MPI_Isend` :a and `MPI_Wait` :b" (pending request). | same, args by position (C order = Fortran order without the trailing `ierror`) | same, but args by keyword (`dest=`, `root=`); lowercase = pickle (object), Uppercase = buffer |
| **(d) Profiles** | mpiP (`-k N` stacks), `mpiprof.c` TSV, gprof (CPU only), nsys `mpi_event_sum` | same plus perf | py-spy per rank (`mpirun … py-spy record -f raw -o r%r …` **[INFERENCE]**). mpiP sites resolve to libpython frames, so they don't help. |
| **(e) Detect** | `^\s*use\s+(mpi\|mpi_f08)\b` (i), `include\s+['"]mpif\.h` (i), `mpi.include_dirs()` resolves `mpif.h`; Makefile `mpif90\|mpiifort\|mpiifx` | `#include\s*[<"]mpi\.h`, compile_commands `mpicc\|mpicxx\|-lmpi`, CMake `find_package\(MPI` | `from mpi4py import\|import mpi4py`, pyproject dep `mpi4py` |

#### 2.1 Rank-guard detection (the label the doc's example 2 depends on)

1. **Seed rank variables** project-wide from rank queries:
   - Fortran/C: the 2nd actual argument of `MPI_Comm_rank` (registry `interface[2].name == "rank"`). In C, strip `&`.
     QCGD: `mypid` (`Main.f90:86`).
   - mpi4py: `x = comm.Get_rank()` / `x = comm.rank` (query `py_mpi.scm`, `@rank.var`).
   - OpenMP analogue: `omp_get_thread_num()` results, which give the "thread 0 only" guard.
2. **Propagate one hop**: a variable assigned from an expression mentioning a rank variable.
   This catches the doc's `MOD(nodecheck,2)` only partly: QCGD's `nodecheck = longnode | kornode | midlnode`
   (`Liquid.f90:73-79`) is a node coordinate, not a direct function of `mypid`. So a per-project
   `rank_vars = { "mypid", "nodecheck" }` override is needed. **[INFERENCE: nodes derive from mypid in SetInit]**
3. A **guard** is any `if`/`else if`/`else`/`select case`/`?:` whose condition mentions a rank variable.
   Classify by shape: `== 0` / `== root` → *root-only*; `mod(rank,2)` → *parity*;
   `/= nbpid(nb)` → *self-skip*; anything else → *rank subset*. Scope `inherit`.

#### 2.2 Draft queries (validated on `/tmp/lcp/{c/main.c,f/m.f90,py/app.py}`)

Fortran (`fortran.scm`):

```scheme
(use_statement (module_name) @detect.use)                 ; matched "mpi"@2
(include_statement (filename) @detect.include)            ; matched "'mpif.h'"@4
((subroutine_call subroutine: (identifier) @mpi.fn) @mpi.call
 (#lua-match? @mpi.fn "^[mM][pP][iI]_"))                  ; MPI_Init@6, MPI_Comm_rank@7, MPI_Barrier@12, MPI_Finalize@30
((call_expression (identifier) @mpi.fn) @mpi.call         ; MPI_Wtime() etc.
 (#lua-match? @mpi.fn "^[mM][pP][iI]_"))
((if_statement (parenthesized_expression) @guard.cond) @guard.if
 (#lua-match? @guard.cond "[rR][aA][nN][kK]"))            ; demo only; the real filter is the rank-var set (§2.1)
```

The in-process Fortran engine does not need Tree-sitter for this. `scan.scan_call_statements`
(`scan.lua:560`) already yields `CALL MPI_X` sites, and `lsp_callhierarchy.item_for_external`
(`:510-520`) returns them as `detail = "external"` items. The pack can label those items directly.

C/C++ (`c.scm`):

```scheme
((call_expression function: (identifier) @mpi.fn arguments: (argument_list) @mpi.args) @mpi.call
 (#lua-match? @mpi.fn "^P?MPI_%u"))                       ; MPI_Send@14, MPI_Recv@16, MPI_Allreduce@18 …
((if_statement condition: (_) @guard.cond) @guard.if
 (#lua-match? @guard.cond "[%w_]*[rR]ank[%w_]*"))         ; (rank == 0)@13
```

Python (`py_mpi.scm`):

```scheme
((call function: (attribute object: (_) @mpi.comm attribute: (identifier) @mpi.fn)
       arguments: (argument_list) @mpi.args) @mpi.call
 (#any-of? @mpi.fn "send" "recv" "isend" "irecv" "Send" "Recv" "Isend" "Irecv" "Sendrecv"
   "bcast" "Bcast" "reduce" "Reduce" "allreduce" "Allreduce" "gather" "Gather" "allgather"
   "Allgather" "scatter" "Scatter" "alltoall" "Alltoall" "scan" "Scan" "barrier" "Barrier"
   "Ibarrier" "Ibcast" "Iallreduce" "Split" "Dup" "Get_rank" "Get_size" "Wait" "Waitall"))
(assignment left: (identifier) @rank.var
  right: [(call function: (attribute attribute: (identifier) @_m)) (attribute attribute: (identifier) @_m)]
  (#any-of? @_m "Get_rank" "rank")) @rank.def
```

Matches: `comm.Get_rank()`@37, `comm.send(1, dest=1)`@38, `comm.Barrier()`@39, `comm.bcast(None, root=0)`@40.
Narrow `@mpi.comm` to names bound from `MPI.COMM_WORLD`, `.Split(…)` or `.Dup()` in the same scope; otherwise `x.send` on a socket is labelled MPI.

#### 2.3 What a generic MPI pack can reuse from the Fortran registry

| Reuse | Where | How |
|---|---|---|
| 404 routine entries (400 subroutines + 4 functions) with `interface[]` argument names; `comm` appears in 152, `request` 87, `win` 42, `op` 27, `tag` 23, `root` 22, `dest` 18, `source` 11 | `fortran/data/mpi.lua` (generated by `snippets/gen-mpi.lua`, 1193 lines, from Open MPI 5.0.10 `mpi.mod`/`mpi_f08_interfaces.mod`) | Find the argument that is `root`/`dest`/`comm`/`op` by **name**, then index the actual argument. The same index works for C (same order minus `ierror`) and by keyword for mpi4py. |
| Case-folded lookup door | `registry.mpi(name)` (`registry.lua:145-154`) | C is case-sensitive but spells names the same, so `registry.mpi(name)` serves C after a case check. |
| `summary`, `description`, `href`, `see_also`, `standard` | same entries | `K` on a label shows the hover text the Fortran side already shows. |
| MPI install discovery | `mpi.candidates()`, `mpi.include_dirs()`, `mpi.is_external_header()` (`mpi.lua:67-228`) | `auto` detection: "`mpif.h`/`mpi.h` resolvable and the source mentions it". |
| Seeding order: "project definitions win" | `mpi.seed()` (`mpi.lua:348`) | A project wrapper `MPI_SEND` must not be classified as the library call. Same rule for the pack. |
| OpenMP sentinel parser | `openmp.sentinel(line)` (`openmp.lua:153-172`) | Fortran OpenMP/OpenACC directive detection (§3). |
| 42 OpenMP directive entries with `clauses` and prose | `fortran/data/openmp.lua`, `registry.directive(word)` (`registry.lua:196-208`) | Construct semantics for labels (§3.1). Map C's `for` to Fortran's `do`. |

**What is missing** and should be generated, not hand-kept: a `class` field per routine.
A name-rule classifier over the registry, run in this probe, assigns:

| class | n | examples |
|---|---|---|
| collective / blocking | 22 | barrier bcast reduce allreduce gather(v) scatter(v) allgather(v) alltoall(v,w) scan exscan reduce_scatter(_block) neighbor_* |
| collective / nonblocking | 22 | ibarrier ibcast iallreduce … |
| persistent init | 27 | `*_init` |
| p2p / blocking | 10 | send recv ssend bsend rsend sendrecv(_replace) probe mprobe mrecv |
| p2p / nonblocking | 10 | isend irecv issend ibsend irsend iprobe improbe imrecv isendrecv(_replace) |
| completion | 10 | wait(all/any/some) test(all/any/some) start(all) |
| one-sided | 24 | put get accumulate … win_fence win_lock … |
| collective setup | 33 | init finalize comm_split/dup/create cart_create win_create file_open … |
| io | 50 | file_* |
| local / query | 196 | comm_rank comm_size wtime type_* … |

Put this into `gen-mpi.lua` as `class = "collective"|…` and `blocking = true|false`. The
Fortran engine (inlay hints, hover) and the pack then share it, which is the registry's own rule
("`interface[]` … the single source", `registry.lua:17-21`). Python method names map onto the
same classes (lowercase or Capitalized, minus the `MPI_` prefix).

#### 2.4 Labels emitted (examples, in the doc's notation)

```
:74  CALL MPI_RECV(rmsgbuf,…)   p2p · blocking · source=nbpid(nb) · tag=…    rank: ELSE of MOD(nodecheck,2)=0
:263 CALL MPI_BARRIER(...)      collective · blocking · comm=WORLD           all ranks
     ⚠ collective under rank guard IF (mypid.EQ.0) :300                       (rule §1.4)
```

---

### 3. OpenMP pack

Languages: Fortran (`!$omp`, fixed-form `c$omp`/`*$omp`), C/C++ (`#pragma omp`), including tasks and `target` offload.

| | Fortran | C / C++ |
|---|---|---|
| **(a) Entries** | none | none |
| **(b) Edges** | `defer`: `!$omp task` body → its callees, "runs later, at the latest by `taskwait`/`taskgroup` end/barrier :N". `launch`: `!$omp target` region callees, which run on the device; `!$omp declare target` marks a procedure device-compiled. `dispatch`: `!$omp declare variant(base:variant) match(device={arch(…)})` → the call to `base` may run `variant`. `register`: `!$omp declare reduction(op: T: combiner)` → the combiner function is called inside every `reduction(op:…)` region. | Same constructs as `#pragma omp`. clangd sees the calls inside regions; the pack adds the region semantics and the `declare variant` edge, which clangd does not resolve **[INFERENCE]**. |
| **(c) Labels** (all `inherit` except sync points) | `parallel` (team; `num_threads(n)` / `if(…)` facts), `do`/`for` (iterations split; implicit barrier unless `nowait`), `sections`/`section`, `single` (one thread, barrier), `masked`/`master` (thread 0, no barrier), `critical(name)` / `atomic` (serialized), `ordered`, `simd`, `task`/`taskloop` (deferred), `target`/`teams`/`distribute` (device, `map(…)` facts), `workshare`. Site-only sync points: `barrier`, `taskwait`, `taskyield`, `flush`, `cancel`. Hazards: orphaned worksharing (§1.4); `if (omp_get_thread_num() == 0)` = thread guard. | same |
| **(d) Profiles** | gprof/perf time lands on `MAIN__._omp_fn.N` / `proc._omp_fn.N` (F8). Map it to the N-th outlined region of `proc`. GCC numbers regions in emission order **[INFERENCE: order = source order, observed 0/1/2 matching parallel-do, parallel, task]**. nsys `openmp_sum`. `OMP_DISPLAY_ENV=true` gives the team size for the "×threads" badge. | same; clang names regions `.omp_outlined.` and offload kernels `__omp_offloading_<dev>_<file>_<fn>_l<line>`, which carry the line **[INFERENCE]** |
| **(e) Detect** | `openmp.sentinel(line) == "directive"`, `use omp_lib`, compile flag `-fopenmp\|-qopenmp\|-mp` | `^\s*#\s*pragma\s+omp\b`, `#include <omp.h>`, compile_commands `-fopenmp`, CMake `find_package(OpenMP` |

#### 3.1 Region extent

Two parser shapes, both observed in this probe:

- **C/C++**: `preproc_call(directive: "#pragma", argument: preproc_arg "omp …")`, and the
  structured block is the **next named sibling** (`for_statement` [31-33], `compound_statement`
  [35-41], `expression_statement` for `#pragma omp task` + `compute(1);` [38-39]). Nested pragmas
  nest as children of the sibling block, so a construct is the `[pragma, next_named_sibling]` pair.
  Standalone directives (`barrier`, `taskwait`, `taskyield`, `flush`, `cancel`,
  `target update/enter data/exit data`) have no block.
- **Fortran**: directives are flat `comment` siblings (`!$omp parallel do private(i)` [13],
  `!$omp end parallel do` [17], `!$omp parallel`…`!$omp end parallel` [18-24]). Pair them with a
  stack over the comment siblings of each block: push on `!$omp X`, pop on `!$omp end X`.
  `!$omp do` / `parallel do` / `simd` / `taskloop` without an `end` bind to the next
  `do_loop_statement` sibling. `scan.mask` (`scan.lua:45-95`) blanks everything after `!`, so the
  engine's line scanner never sees directives. The pack reads **raw** lines and calls
  `openmp.sentinel` for each.

```scheme
; c.scm  (valid for both c and cpp)
((preproc_call directive: (preproc_directive) @_d argument: (preproc_arg) @omp.text) @omp.pragma
 (#eq? @_d "#pragma") (#lua-match? @omp.text "^%s*omp%s"))
; fortran.scm
((comment) @dir.line (#lua-match? @dir.line "^[!cC*][%$]"))   ; then openmp.sentinel() → omp vs acc vs other
```

Matched in the probe: C `omp parallel for schedule(static)`@30, `omp parallel`@34,
`omp single`@36, `omp task`@38, `omp target teams distribute parallel for map(to: buf)`@42.
Fortran: every `!$omp …` line @13-24 and `!$acc parallel loop`@25.

---

### 4. GPU offload packs: CUDA, HIP, OpenACC

| | CUDA C++ (`.cu`) / HIP | CUDA Fortran | OpenACC (Fortran `!$acc`, C `#pragma acc`) |
|---|---|---|---|
| **(a) Entries** | none (host `main`). `__global__` functions are roots **on the device side**: label them "kernel", not "no callers". | `attributes(global) subroutine` likewise | none |
| **(b) Edges** | `launch`: `k<<<grid, block, shmem, stream>>>(args)`, `cudaLaunchKernel((void*)k, …)`, `hipLaunchKernelGGL(k, …)`, `cudaLaunchCooperativeKernel`; CUDA graphs `cudaGraphAddKernelNode` (`params.func = (void*)k`). `defer` (host callback): `cudaLaunchHostFunc(stream, fn, data)`, `cudaStreamAddCallback(stream, cb, …)`. clangd sees `<<<>>>` as a call only with a working CUDA toolchain **[INFERENCE; no nvcc here]**. | `call k<<<g,b>>>(args)`: neither the Fortran engine nor tree-sitter-fortran knows `<<<`, so this is a regex edge | `launch`: callees inside `!$acc parallel\|kernels\|serial` regions run on the device; `!$acc routine(seq\|vector\|worker\|gang)` marks a device-callable procedure |
| **(c) Labels** | `gpu.device` (inherit) on kernel bodies; launch config facts (`grid`, `block`, `stream`); "async: host continues; results valid after `cudaDeviceSynchronize`/`cudaStreamSynchronize`/blocking `cudaMemcpy` at :N"; `__device__` vs `__host__ __device__` | same | `async(n)` / `wait(n)`, data region `copyin/copyout/present` facts, `loop gang/vector` |
| **(d) Profiles** | `nsys stats --report cuda_gpu_kern_sum,cuda_api_sum,cuda_gpu_mem_time_sum --format csv` (kernel name, instances, total/avg ns), `nvtx_sum` for user ranges; `ncu` per kernel; HIP `rocprofv3 --kernel-trace --stats` CSV **[INFERENCE: flag names]** | same | nsys `openacc_sum`; NVHPC `NV_ACC_TIME=1` prints per-region times with file:line **[INFERENCE]** |
| **(e) Detect** | extension `.cu`/`.cuh`/`.hip`; `__global__`; `<<<`; `#include <cuda_runtime.h>\|<hip/hip_runtime.h>`; flags `-x cuda`, `--cuda-gpu-arch`, `nvcc`, `hipcc` | `use cudafor`, `attributes\s*\(\s*global`, flag `-cuda` | `!$acc` (any sentinel `openmp.sentinel` rejects as OpenMP, see `openmp.lua:143-149`), `#pragma acc`, `use openacc`, flags `-acc`, `-fopenacc` |

The `cpp` parser **mis-parses** a launch: `axpy<<<(n+255)/256, 256>>>(…)` becomes nested
`binary_expression`/`template_function` (observed), and `__global__` gives an `ERROR` node.
The right parser is `cuda` (tree-sitter-grammars/tree-sitter-cuda; not installed here), whose grammar adds
`kernel_call_expression` aliased to `call_expression` with a `kernel_call_syntax` child
(<https://github.com/tree-sitter-grammars/tree-sitter-cuda/blob/master/grammar.js>):

```scheme
; cuda.scm — needs the `cuda` parser
(call_expression function: (_) @launch.kernel (kernel_call_syntax) @launch.config
                 arguments: (argument_list) @launch.args) @launch.call
((call_expression function: (identifier) @_f arguments: (argument_list . (identifier) @launch.kernel)) @launch.call
 (#any-of? @_f "hipLaunchKernelGGL" "cudaLaunchKernel" "hipLaunchKernel" "cudaLaunchCooperativeKernel"))
```

Regex fallback (also used for CUDA Fortran), per raw line:
`^%s*([%w_:]+)%s*<<<` (C++) and `^%s*[cC][aA][lL][lL]%s+([%w_]+)%s*<<<` (Fortran).

---

### 5. Rust packs: threads, async (tokio / async-std / smol), rayon

F3 means rust-analyzer already gives the edges, so these packs mostly **label**.

| | threads | async | rayon |
|---|---|---|---|
| **(a) Entries** | — | `#[tokio::main]`, `#[async_std::main]`, `#[actix_web::main]`, `#[tokio::test]`; axum/actix handlers registered by path (`.route("/", get(handler))`; RA reports `handler` as a ref like F3 **[INFERENCE]**) | — |
| general entries (core, listed for completeness) | `fn main` in `src/main.rs`, `src/bin/*.rs`, `examples/*.rs`, `build.rs`; `#[test]`, `#[bench]`; `criterion_group!(name, f…)` macro args; `#[no_mangle] pub extern "C" fn` (FFI); `#[proc_macro*]`; `#[wasm_bindgen]` | | |
| **(b) Edges** | classify refs: `thread::spawn(f)`, `thread::Builder::spawn`, `s.spawn` in `thread::scope` → `spawn`. Calls in a closure handed to these get a `spawn` edge type instead of `call`. | `tokio::spawn(async {…})`, `task::spawn_local`, `spawn_blocking(\|\| …)`, `JoinSet::spawn` → `spawn`; `.await` keeps it `call` with the label "await point" | `rayon::join(a, b)`, `rayon::scope(\|s\| s.spawn(…))`, `par_iter()…map(f)` → `spawn` (pool) |
| implicit edges | `impl Drop` (scope end), operator traits (`a + b` → `Add::add`), `?` → `From::from`, `for` → `IntoIterator`/`Iterator::next`, `Deref`, `Display::fmt` via `format!`. RA's incomingCalls does not list these **[INFERENCE]**. Open risk (§10). | | |
| **(c) Labels** | `rust.thread` (inherit): "on thread spawned at :10"; `join()` site = sync point | `rust.task` (inherit): "tokio task (multi-thread runtime)"; `spawn_blocking` = "blocking pool"; await points; hazard "blocking in async" | `rust.par` (inherit): "rayon pool, closure runs in parallel"; `par_*` adaptor name as fact |
| **(d) Profiles** | perf (`perf record -g --call-graph dwarf`; `perf script` → folded); cargo-flamegraph; samply | same, plus tokio-console (per-task spawn location, needs `tokio_unstable`) **[INFERENCE]**. Worker threads are named `tokio-runtime-worker` **[INFERENCE]** | perf; frames `rayon_core::join::join_context::{{closure}}` |
| **(e) Detect** | `std::thread` / `thread::spawn` in source | `Cargo.toml` `[dependencies]` `tokio\|async-std\|smol\|actix-web\|axum`; `async fn` | `Cargo.toml` `rayon`; `use rayon::prelude` |

```scheme
; rust.scm (validated on src/main.rs)
((attribute_item (attribute [(identifier) (scoped_identifier)] @entry.attr))
 . (function_item name: (identifier) @entry.name) @entry.def)          ; tokio::main@16→amain, test@25→t
(function_item name: (identifier) @entry.name (#eq? @entry.name "main")) @entry.def
(call_expression
  function: [(scoped_identifier) (identifier) (field_expression)] @spawn.fn
  arguments: (arguments [(closure_expression) @spawn.body (async_block) @spawn.body
                         (identifier) @spawn.target (scoped_identifier) @spawn.target])
  (#lua-match? @spawn.fn "spawn")) @spawn.call                          ; thread::spawn(worker)@9, (move || compute(2))@10,
                                                                        ; tokio::spawn(async move {…})@18, spawn_blocking@19
((call_expression function: (scoped_identifier) @spawn.fn arguments: (arguments (closure_expression) @spawn.body)) @spawn.call
 (#any-of? @spawn.fn "rayon::join" "rayon::scope" "thread::scope" "std::thread::scope" "rayon::in_place_scope"))  ; rayon::join@22 ×2
((call_expression function: (field_expression field: (field_identifier) @par.method)) @par.call
 (#any-of? @par.method "par_iter" "par_iter_mut" "into_par_iter" "par_chunks" "par_chunks_mut" "par_bridge"
   "par_sort" "par_sort_unstable" "par_extend" "par_drain" "par_windows"))                                        ; par_iter@21
(await_expression) @await                                                                                         ; fetch().await@18
```

**Labelling algorithm** (F3): for each `fromRange` in an incomingCalls answer, take the TS node
at the range and walk up to the first `closure_expression` / `async_block` / `function_item`.
If a closure or async block is an argument of a `@spawn.call`, the site gets that spawn label.
Otherwise, if the range itself is a `@spawn.target`, the edge kind becomes `spawn`.

---

### 6. Python packs: asyncio, threads, multiprocessing, web, cli, pytest

ty gives calls only (F4), so these packs **add edges** from `references()` minus `incomingCalls`.

| | asyncio | threads (`threading`, `concurrent.futures`) | multiprocessing | web (Flask, FastAPI, Django) | cli (click, typer, argparse) | pytest |
|---|---|---|---|---|---|---|
| **(a) Entries** | `asyncio.run(main())` target | — | `if __name__ == "__main__"` guard (also needed for spawn start method) | `@app.route`, `@app.get/post/…`, `@router.<verb>`, `@bp.route`; Django `path("x/", view)` in `urls.py` | `@click.command`, `@<group>.command()`, `@click.group`; typer `@app.command()`; `[project.scripts]` in pyproject (`name = "pkg.mod:fn"`) | `test_*` functions in `test_*.py`/`*_test.py`, `Test*` class methods, `@pytest.fixture` |
| **(b) Edges** | `create_task(c())`, `ensure_future`, `gather(…)`, `TaskGroup.create_task` → `spawn` (task). `loop.call_soon/call_later/call_at(fn)` → `defer`. `run_in_executor(None, fn)`, `asyncio.to_thread(fn)` → `spawn` (thread). `fut.add_done_callback(fn)` → `register` | `Thread(target=fn)`, `Timer(t, fn)`, `ex.submit(fn, …)`, `ex.map(fn, …)` → `spawn` | `Process(target=fn)`, `Pool.map/imap/starmap/apply_async(fn, …)`, `initializer=` → `spawn` (process: separate memory, label it) | decorator → `trigger` ("GET /items/{i}"); the framework calls the handler | group → subcommand `trigger` ("cli sub"); group callback runs first | **implicit** fixture injection: fixture `f` → every test (and fixture) with a parameter named `f` in scope (same module, `conftest.py` chain, plugins). `autouse=True` → all tests in scope |
| other edges (all packs) | `signal.signal(SIG, fn)` / `atexit.register(fn)` → `register` + `trigger`; `__enter__`/`__exit__`/`__del__`/`__init__` → `implicit` | | | | | |
| **(c) Labels** | `py.task` (inherit) "concurrent task, interleaves at awaits"; `await` points; hazard "blocking in async" | `py.thread` (inherit) "other thread (GIL)" | `py.process` (inherit) "child process, pickled args" | route method+path as trigger text | command name | fixture scope (`function`/`module`/`session`) |
| **(d) Profiles** | py-spy `record -f raw` (folded, frames `fn (file:line)`, `--idle`, `--threads`); yappi (coroutine wall time) **[INFERENCE]**. Stacks are rooted at the event loop (`_run_once → Handle._run`), so the adapter must re-root tasks by name. | py-spy `--threads` | py-spy `--subprocesses` | py-spy on the server process | cProfile: `pstats.Stats.stats[(file,line,fn)] = (cc, nc, tt, ct, callers)`, i.e. **exact per-edge call counts** | `pytest --durations=0`; cProfile per test |
| **(e) Detect** | `import asyncio`, `async def` | `import threading`, `concurrent.futures` | `import multiprocessing` | `from flask\|fastapi\|django` | `import click\|typer` | `test_*.py`, `conftest.py`, `[tool.pytest.ini_options]` |

```scheme
; python.scm (validated on py/app.py)
(decorated_definition
  (decorator [(call function: (_) @deco.fn) (attribute) @deco.fn (identifier) @deco.fn])
  definition: (function_definition name: (identifier) @entry.name)) @entry.def
      ; app.route@17→health, router.get@21→item, click.command@30→cli
((if_statement condition: (comparison_operator (identifier) @_n (string (string_content) @_m))
               consequence: (block) @entry.main)
 (#eq? @_n "__name__") (#eq? @_m "__main__"))                                   ; cli()@43
(call function: (_) @spawn.fn
  arguments: (argument_list (keyword_argument name: (identifier) @_k value: [(identifier) (attribute)] @spawn.target)
             (#any-of? @_k "target" "func" "fn" "callback" "initializer"))) @spawn.call   ; Thread(target=work)@32
(call function: (attribute attribute: (identifier) @spawn.method)
  arguments: (argument_list . [(identifier) (attribute)] @spawn.target)
  (#any-of? @spawn.method "submit" "map" "imap" "imap_unordered" "starmap" "map_async" "starmap_async"
    "apply" "apply_async" "to_thread" "call_soon" "call_soon_threadsafe" "call_later" "call_at"
    "add_done_callback")) @spawn.call                                                  ; ex.submit(work,2)@34, p.map(work,…)@36
(call function: (attribute attribute: (identifier) @_m)
  arguments: (argument_list . (_) . [(identifier) (attribute)] @spawn.target)
  (#eq? @_m "run_in_executor")) @spawn.call
(call function: [(attribute attribute: (identifier) @task.fn) (identifier) @task.fn]
  arguments: (argument_list (call function: (_) @task.target))
  (#any-of? @task.fn "create_task" "ensure_future" "gather" "run" "start_soon" "run_coroutine_threadsafe")) @task.call
      ; asyncio.create_task(fetch(i))@24
(import_from_statement module_name: (dotted_name) @detect.from)
(import_statement name: (dotted_name) @detect.import)
(import_statement name: (aliased_import name: (dotted_name) @detect.import))
```

`map` and `submit` are common method names. Keep a `@spawn.call` only when its object is bound
from `ThreadPoolExecutor`/`ProcessPoolExecutor`/`Pool`/`mp.Pool` in scope, or when ty's hover
type on the object names one of those classes.

---

### 7. Neovim Lua packs: `nvim` and `lazy`

lua_ls has no call hierarchy (F6). These packs supply most of the edges in a Lua config (F11).

| | nvim | lazy (lazy.nvim specs) |
|---|---|---|
| **(a) Entries (triggers)** | `nvim_create_autocmd(ev, {pattern, callback})` → ⚡ `BufWritePost *.f90`; `vim.keymap.set(mode, lhs, rhs)` / `nvim_set_keymap(…, {callback=})` / `nvim_buf_set_keymap` → ⚡ `n <leader>x`; `nvim_create_user_command(name, fn)` / `nvim_buf_create_user_command(buf, name, fn)` → ⚡ `:Lifecycle`; `vim.on_key(fn)`; LSP `on_attach`, `vim.lsp.handlers[m] = fn`; `nvim_buf_attach(buf, false, {on_lines, on_bytes, on_detach, on_reload})`; `nvim_set_decoration_provider(ns, {on_win, on_line, on_start, on_buf, on_end})`; files sourced by Neovim: `init.lua` (startup), `plugin/*.lua` (startup), `ftplugin/<ft>.lua` (each FileType), `after/…`, `lsp/<name>.lua` (`vim.lsp.config`) | spec field functions: `init` (always at startup), `config` / `opts` (when the plugin loads), `build` (install/update), `cond` / `enabled` (spec resolution), `keys` entries `{ lhs, fn, desc }`; trigger text from sibling fields `event` / `cmd` / `ft` / `keys` / `lazy = false` (types: `lazy/types.lua:31-41,57-75`) |
| **(b) Edges** | `register`: the registering function → callback, and `trigger`: event → callback (§1.3). `defer`: `vim.schedule(fn)`, `vim.schedule_wrap(fn)`, `vim.defer_fn(fn, ms)`, `timer:start(t, r, fn)` (uv, **fast context**), `vim.system(cmd, opts, on_exit)`, `vim.fn.jobstart(cmd, {on_exit, on_stdout, on_stderr})`, `vim.ui.select(items, opts, on_choice)`, `vim.ui.input(opts, on_confirm)`. `spawn`: `vim.async.run(fn)` (Neovim 0.13, `doc/lua-async.txt`: run/await/pawait/wrap/iter/sleep/timeout/semaphore). `implicit`: `require("mod")` runs the module chunk once at first require. | `config` ← plugin load ← trigger; `opts` → `config(_, opts)` → usually `require(main).setup(opts)` (`implicit` edge from lazy's default config to `<main>.setup`) |
| **(c) Labels** | phase: startup / on event / on key / on command / deferred / timer; `nvim.fast` (inherit) for uv callbacks, which feeds the E5560 hazard (`:h lua-loop-callbacks`, lua.txt:477-491); `once = true`, `buffer = n` facts; augroup name | `lazy.trigger`: "VeryLazy", "cmd Lazy", "ft fortran", "key <leader>z"; `priority` |
| **(d) Profiles** | **jit.p** folded `file:line` stacks (F9); `jit.profile` API for in-session sampling; **Snacks.profiler** traces (module functions + autocmds, `def`/`ref` locs, F10); `nvim --startuptime` (sourced files) | `require("lazy.core.util")._profiles` (the `:Lazy profile` tree; `Util.track` in `lazy/core/util.lua:7-26`, `core/loader.lua:101-157`); `plugin._.loaded = {event=…, time=…}` gives the load reason, i.e. live/dead per spec (`types.lua:18`) |
| **(e) Detect** | buffer path under `stdpath("config")`, a `lua/` dir next to `plugin/` (a plugin repo), `.luarc.json` with `vim` in globals, or `vim.api.`/`vim.keymap.` in the file | `lazy-lock.json` at the root, or a file that `return`s a table whose first positional field is a `"owner/repo"` string |

**Live/dead from the running session (F7):** for every callback edge, match its target function's
`(source, linedefined)` against `debug.getinfo(cb, "S")` of each item in `nvim_get_autocmds({})`,
`nvim_get_keymap(m)` / `nvim_buf_get_keymap`, `nvim_get_commands({})` / `nvim_buf_get_commands`.
A hit means armed now (●). A miss with the registering code present means not registered in this
session (○, e.g. ftplugin not loaded yet). For lazy specs, `require("lazy.core.config").plugins[name]._.loaded`
gives the same answer for `config`.

```scheme
; lua2.scm (validated on lua/init.lua, and run over the user's 352 config files, F11)
((function_call name: [(dot_index_expression) (identifier)] @reg.fn arguments: (arguments) @reg.args) @reg.call
 (#lua-match? @reg.fn "^[%w_.]+$"))
(field name: (identifier) @cbfield.key
  value: [(identifier) (dot_index_expression) (function_definition) (function_call)] @cbfield.value
  (#any-of? @cbfield.key "callback" "on_exit" "on_stdout" "on_stderr" "on_lines" "on_bytes" "on_detach"
    "on_reload" "on_win" "on_line" "on_start" "on_buf" "on_end" "on_attach" "on_init" "handler"
    "init" "config" "build" "opts" "cond" "enabled")) @cbfield
((function_call name: (method_index_expression method: (identifier) @uv.method)
                arguments: (arguments (_) @uv.cb .)) @uv.call
 (#any-of? @uv.method "start" "read_start" "on_exit"))
; lazy keys = { { "<lhs>", fn, desc = … } }
(field name: (identifier) @_keys
  value: (table_constructor (field value: (table_constructor
    . (field value: (string) @lazy.lhs)
    . (field value: [(function_definition) (identifier) (dot_index_expression)] @lazy.keyfn))))
  (#eq? @_keys "keys"))
```

The callback slot is chosen in Lua from a table keyed by the **full** callee name. Last-segment
matching gives false positives (in the F11 scan: `vim.diagnostic.set` ×13 matched `set`,
`vim.fn.input`/`vim.fn.system` matched `input`/`system`):

```lua
local SLOT = {  -- callee → which argument holds the callback (number) or which opts field (string)
  ["vim.api.nvim_create_autocmd"] = { opts = 2, field = "callback", trigger = "autocmd" },
  ["vim.keymap.set"] = { arg = 3, trigger = "keymap" },
  ["vim.api.nvim_set_keymap"] = { opts = 4, field = "callback", trigger = "keymap" },
  ["vim.api.nvim_buf_set_keymap"] = { opts = 5, field = "callback", trigger = "keymap" },
  ["vim.api.nvim_create_user_command"] = { arg = 2, trigger = "command" },
  ["vim.api.nvim_buf_create_user_command"] = { arg = 3, trigger = "command" },
  ["vim.schedule"] = { arg = 1, kind = "defer" }, ["vim.schedule_wrap"] = { arg = 1, kind = "defer" },
  ["vim.defer_fn"] = { arg = 1, kind = "defer" }, ["vim.on_key"] = { arg = 1, trigger = "key" },
  ["vim.system"] = { arg = 3, kind = "defer", fast = true }, -- on_exit [INFERENCE: runs in a fast context]
  ["vim.fn.jobstart"] = { opts = 2, field = { "on_exit", "on_stdout", "on_stderr" }, kind = "defer" },
  ["vim.ui.select"] = { arg = 3, kind = "defer" }, ["vim.ui.input"] = { arg = 2, kind = "defer" },
  ["vim.api.nvim_buf_attach"] = { opts = 3, field = { "on_lines", "on_bytes", "on_detach", "on_reload" }, trigger = "buffer" },
  ["vim.api.nvim_set_decoration_provider"] = { opts = 2, field = { "on_start", "on_buf", "on_win", "on_line", "on_end" }, trigger = "redraw" },
  ["vim.async.run"] = { arg = 1, kind = "spawn" },
  [":start"] = { arg = 3, kind = "defer", fast = true },  -- uv timer
}
```

A small local-alias pass maps `local autocmd = vim.api.nvim_create_autocmd`, `local api = vim.api`
and `local map = vim.keymap.set` onto the table keys. In the user's config, `vim.api` and
`vim.keymap.set` are used fully qualified at almost every site; the top `local x = vim.api.…` bindings
are getters like `nvim_get_current_buf` (rg, 2026-11-26).

---

### 8. C/C++ `signals` + `threads` packs (callbacks)

| | signals / callbacks | threads |
|---|---|---|
| **(a) Entries** | `main`, `__attribute__((constructor))` (before main), `((destructor))` and `atexit`/`at_quick_exit`/`on_exit` handlers (after main), signal handlers (async, any time), C++ static-object constructors **[INFERENCE: needs a global-declaration scan]**, symbols exported for `dlsym` (`extern "C"` in a `.so`) | thread start routines |
| **(b) Edges** | classify clangd refs (F1). By callee and argument index: `signal`/`std::signal` 2, `sigaction` via `sa.sa_handler`/`sa_sigaction` assignment then `sigaction(SIG, &sa, …)`, `atexit` 1, `at_quick_exit` 1, `on_exit` 1, `pthread_atfork` 1-3, `pthread_key_create` 2 (destructor at thread exit), `qsort` 4 / `bsearch` 5 (synchronous: keep as `call`), libuv `uv_timer_start` 2 / `uv_signal_start` 2, glib `g_signal_connect` 3 / `g_idle_add` 1 / `g_timeout_add` 2, MPI callbacks (§2). Dispatch tables (F2): `initializer_pair` `.field = fn` and `obj.field = fn` → `dispatch`, plus a list of call sites `(call_expression function: (field_expression field: (field_identifier) @f))` with the same field name. C++ virtual overrides: calls through a base pointer credit the base method **[INFERENCE: overrides then show "no callers"]**; offer `textDocument/implementation`-based `dispatch` edges. | `pthread_create` 3, `pthread_once` 2, `thrd_create` 2, `call_once` 2, `std::thread t(f, …)`, `std::jthread`, `std::async(policy, f)` → `spawn` |
| **(c) Labels** | `c.signal_handler` (inherit; feeds the async-signal-safe hazard), "after main" (atexit), "before main" (constructor), `◇ via ops.run` | `c.thread` (inherit); `join` site = sync point |
| **(d) Profiles** | perf / gprof; signal delivery via `strace -e trace=signal` or `perf trace -e 'signal:*'` **[INFERENCE: event names]** | perf (`-g`), per-thread `perf report --sort comm,tid` |
| **(e) Detect** | `#include <signal.h>\|<csignal>`, `__attribute__((constructor` | `#include <pthread.h>\|<threads.h>\|<thread>\|<future>`, link `-lpthread`/`-pthread` |

```scheme
; c_callbacks.scm for cpp (validated on c/t.cpp); for c, drop qualified_identifier / lambda_expression
; (the c parser rejects them: "Invalid node type qualified_identifier")
((call_expression
   function: [(identifier) (qualified_identifier)] @reg.fn
   arguments: (argument_list [(identifier) (qualified_identifier) (pointer_expression argument: (identifier))
                              (cast_expression value: (identifier)) (lambda_expression)] @reg.target)) @reg.call
 (#any-of? @reg.fn "signal" "std::signal" "sigaction" "atexit" "at_quick_exit" "on_exit"
   "pthread_create" "pthread_once" "pthread_atfork" "pthread_key_create" "thrd_create" "call_once"
   "std::async" "std::call_once" "MPI_Op_create" "MPI_Comm_create_errhandler" "MPI_Comm_create_keyval"
   "MPI_Grequest_start" "uv_timer_start" "uv_signal_start" "g_signal_connect" "g_idle_add" "g_timeout_add"
   "cudaLaunchHostFunc" "cudaStreamAddCallback"))
      ; std::async(…, calc)@10, std::signal(SIGINT, on_int)@12; c: signal@27, atexit@28, pthread_create@29
(declaration type: (qualified_identifier) @spawn.type
  declarator: (init_declarator value: (argument_list . [(identifier) (qualified_identifier) (lambda_expression)] @spawn.target))
  (#any-of? @spawn.type "std::thread" "std::jthread")) @spawn.decl      ; std::thread t(worker,1)@9, std::jthread j([]{…})@11
((assignment_expression left: (field_expression field: (field_identifier) @_f) right: (identifier) @sig.target) @sig.assign
 (#any-of? @_f "sa_handler" "sa_sigaction"))                           ; sa.sa_handler = on_int@14
((function_definition (attribute_specifier (argument_list (identifier) @_a))
   declarator: (function_declarator declarator: (identifier) @entry.name)) @entry.def
 (#any-of? @_a "constructor" "destructor"))                            ; early@7
(initializer_pair designator: (field_designator) @tbl.field value: (identifier) @tbl.target) @tbl.entry
(assignment_expression left: (field_expression field: (field_identifier) @tbl.field) right: (identifier) @tbl.target) @tbl.entry
```

The query captures every identifier argument (including `SIGINT`, `&t`, `std::launch::async`).
The `SLOT` table (callee → argument index, as in §7) keeps the callback argument. Simpler still,
since clangd reports the ref (F1): run the classifier only on the `fromRanges` the walk already
has. Climb from the range node. Is it the `function:` field of a `call_expression`? Then it's a
call. Is it inside an `argument_list` of callee F at index k? Then `SLOT[F][k]`. Is it an
`initializer_pair` or `assignment_expression` right side? Then dispatch.

---

### 9. Auto-detection (`"auto"`)

Resolution order for one `(lang, pack)` with value `"auto"`. Cache per project root; invalidate on
`BufWritePost` of a manifest or build file.

1. **Build-system signals** (cheapest, most reliable). `compile_commands.json` flags (`-fopenmp`,
   `-lmpi`, compiler `mpicc`/`mpif90`/`nvcc`/`hipcc`, `-x cuda`, `-acc`). `Makefile` variables
   (QCGD's `F90=mpif90` in `README.md` §1). `CMakeLists.txt` `find_package(MPI|OpenMP|CUDA)`.
   `Cargo.toml` `[dependencies]`. `pyproject.toml`/`requirements*.txt`. `lazy-lock.json`.
2. **Project text scan**: one `rg -l -m1 -i` per pack over the language's globs. The Fortran engine
   already has `scan.rg_cmd`/`scan.rg_lines` (`scan.lua:891-967`) and `scan.file_globs`; reuse them.
3. **Buffer query**: the `@detect.*` captures above, for an unsaved buffer or a file outside the root.

| pack | lang | text signal (rg, PCRE, `-i` for Fortran) | build signal |
|---|---|---|---|
| mpi | fortran | `^\s*use\s+mpi(_f08)?\b` · `^\s*include\s+['"]mpif\.h` · `#include\s+["<]mpif\.h` | `mpif90\|mpifort\|mpiifort\|mpiifx` |
| mpi | c/cpp | `#\s*include\s*[<"]mpi\.h[>"]` · `\bMPI_Init(_thread)?\s*\(` | `mpicc\|mpicxx\|mpic\+\+\|-lmpi` · `find_package\(MPI` |
| mpi | python | `^\s*(from\s+mpi4py\s+import\|import\s+mpi4py)` | dep `mpi4py` |
| openmp | fortran | `^\s*!\$omp\b` (fixed form `^[cC*!]\$omp`; confirm with `openmp.sentinel`) · `^\s*use\s+omp_lib` | `-fopenmp\|-qopenmp\|-mp\b` |
| openmp | c/cpp | `^\s*#\s*pragma\s+omp\b` · `#include\s*<omp\.h>` | `-fopenmp` · `find_package\(OpenMP` |
| openacc | fortran/c | `^\s*!\$acc\b` · `^\s*#\s*pragma\s+acc\b` · `use\s+openacc` | `-acc\|-fopenacc` |
| cuda | cpp | ext `.cu/.cuh` · `__global__` · `<<<` · `cuda_runtime\.h` | `nvcc\|-x cuda\|--cuda-gpu-arch` |
| cuda | fortran | `use\s+cudafor` · `attributes\s*\(\s*global` | `-cuda\|-Mcuda` |
| hip | cpp | ext `.hip` · `hip/hip_runtime\.h` · `hipLaunchKernelGGL` | `hipcc` |
| threads | c/cpp | `<pthread\.h>\|<threads\.h>\|<thread>\|<future>` | `-pthread\|-lpthread` |
| signals | c/cpp | `<signal\.h>\|<csignal>` · `__attribute__\s*\(\(\s*(con\|de)structor` | — |
| threads | rust | `std::thread\|thread::spawn\|thread::scope` | — |
| async | rust | `#\[tokio::main\]\|async fn` | deps `tokio\|async-std\|smol\|actix-web\|axum` |
| rayon | rust | `use rayon` · `\.par_iter` | dep `rayon` |
| asyncio | python | `^\s*import asyncio\|^\s*async def` | — |
| threads | python | `import threading\|concurrent\.futures` | — |
| multiprocessing | python | `import multiprocessing\|from multiprocessing` | — |
| web | python | `from (flask\|fastapi\|django)\|import (flask\|fastapi)` | deps |
| cli | python | `import (click\|typer)\|from (click\|typer)` | `[project.scripts]` |
| pytest | python | files `test_*.py`, `conftest.py` | `[tool.pytest` |
| nvim | lua | root `== stdpath("config")`, or `lua/` + `plugin/` dirs, or `\bvim\.(api\|keymap\|fn)\.` | `.luarc.json` with `vim` |
| lazy | lua | `return\s*\{\s*["'][\w.-]+/[\w.-]+["']` | `lazy-lock.json` |

`"auto"` is decided **per project and language**, not per file. A Fortran file with no `use mpi`
still calls MPI through a module that does (QCGD brings MPI in through `include 'mpif.h'` in 229
files, per `mpi.lua:7-8`). Per-file results only decide whether label queries run on that file at all.

---

### 10. Profile adapters (d), common model

#### 10.1 Normalized profile

```lua
---@class lifecycle.Profile
---@field source string                                   -- "gprof", "mpip", "perf", "pyspy", "jitp", "snacks", "nsys", "cprofile"
---@field fns   table<string, {self?:number, total?:number, calls?:integer, per_rank?:table<integer,number>}>  -- key: normalized symbol
---@field sites table<string, {calls?:integer, time?:number, per_rank?:table<integer,{count:integer,mean:number,max:number}>}> -- key: "path:lnum" of the call site
---@field edges table<string, {calls:integer}>            -- key: caller .. "\0" .. callee (gprof -q, cProfile)
---@field stacks? {frames:string[], weight:number, thread?:string, rank?:integer}[]  -- folded; frames caller→callee
```

Join priority: **site** (`path:lnum`, exact for mpiP, py-spy, jit.p, Snacks `ref`) >
**edge** (gprof `-q`, cProfile) > **function**. Folded stacks do a second job: an observed stack
that matches a reversed path marks it **observed live**. This complements the config-based
liveness from the scope slice; mpiP `-k 3` stacks did this on QCGD
(`share_eam_ ← f_eam_ (f-eam.f90:9) ← forces_ (Forces.f90:33)`, `profiling/README.md`).

#### 10.2 Adapters

| adapter | packs | input | gives | name normalizer |
|---|---|---|---|---|
| **gprof** | any compiled | `gprof -b -p` (flat), `-q` (call graph), `-l -p` (lines); `gprof -s` merges ranks (`profiling/README.md` §4) | fns (self %, calls), **edges with call counts**, hot lines | gfortran `name_` → `name`; module procs `__mod_MOD_name`; `MAIN__` → PROGRAM; `X._omp_fn.N` → X + OMP region N (F8); GCC clones `.constprop.N`/`.isra.N`/`.part.N` stripped |
| **mpiP** | mpi | `*.mpiP` report: `@--- Callsites` (`ID Lev File/Address Line Parent_Funct MPI_Call`; `-k n` gives one row per stack level), `@--- Callsite Time statistics` (`Name Site Rank Count Max Mean Min App% MPI%`), `@--- MPI Time` per rank (<https://github.com/LLNL/mpiP/blob/main/doc/UserGuide.md>) | sites per rank (the doc's `r0 — r1 0.03% r2 43.5%` row), stacks | `Parent_Funct` same as gprof; under `-O2` lines are return-address lines, possibly off by one statement (`README.md:141-142`, quoted in qcgd-RuntimeSemantics) |
| **mpiprof TSV** | mpi | `mpiprof.<rank>.tsv` from `QCGD-Code/profiling/mpiprof.c`: `#rank r wall w exe path`, then `call offset calls seconds bytes max` | sites per rank incl. **bytes**; offset → `addr2line -f -s -e exe 0x<off-1>` | as gprof |
| **perf** | C/C++/Fortran/Rust, OpenMP, threads | `perf record -g --call-graph dwarf`, then `perf script` (parse internally or via `stackcollapse-perf`/`inferno-collapse-perf`) | stacks (per `comm`/`tid` → thread labels), fns | Rust: drop `::h[0-9a-f]{16}`, `{{closure}}` → enclosing fn + closure line **[INFERENCE: needs debuginfo line]**; C++: demangle |
| **nsys** | cuda, hip?, openacc, openmp, mpi | `nsys stats --report <r> --format csv`: `cuda_gpu_kern_sum`, `cuda_api_sum`, `cuda_gpu_mem_time_sum`, `nvtx_sum`, `openmp_sum`, `openacc_sum`, `mpi_event_sum`, `osrt_sum` (names checked in the Nsight Systems Analysis Guide, <https://docs.nvidia.com/nsight-systems/AnalysisGuide/index.html>) | kernel fns (instances, time), API fns | kernel names: demangle; template args stripped |
| **py-spy** | python (all) | `py-spy record -f raw -o out.txt [--threads] [--idle] [--subprocesses] [--native] -- python …` (formats flamegraph/raw/speedscope/chrometrace, `src/config.rs`) | folded stacks with `fn (file:line)` frames, i.e. site counts | strip `(file:line)` for fn; keep `file:line` as site |
| **cProfile** | python, pytest | `.prof` → `pstats.Stats(f).stats` via a `python -c` helper that emits JSON | **exact edges** (`callers` dict: (cc, nc, tt, ct) per caller) | `(file, line, fn)` |
| **jit.p** | nvim, lazy | `require("jit.p").start("Gpl-100", path)` … `stop()` (F9) | folded `file:line` stacks; sites | `file:line` ↔ TS function at that line |
| **Snacks.profiler** | nvim, lazy | `Snacks.profiler.core.events` / `Snacks.profiler.tracer.find{…}` after stop | per-trace `def`, `ref` (caller site), time, count; autocmd traces named `autocmd:<ev>:<pat>` (F10) | `modname.fname` |
| **lazy** | lazy | `require("lazy.core.util")._profiles` (tree of `{data, time}`), `plugin._.loaded` | per-plugin init/config/load times, load reason | plugin name ↔ spec file |

---

### 11. Open risks

1. **Python edge noise**: `submit`/`map`/`run` are common method names. Without ty's type of the
   receiver (hover, or `textDocument/typeDefinition`), the threads pack will label some ordinary
   `.map(f, …)` calls as spawns. The receiver-binding check (§6) is heuristic.
2. **Rust implicit calls** (`Drop`, operators, `?`/`From`, `for`/`next`, `Deref`) are invisible
   to call hierarchy and need type information that only rust-analyzer has. No cheap edge source
   exists. The pack can only offer an "implementations" toggle for trait methods.
3. **Region pairing in Fortran**: a stray `!$omp end` or a conditional-compilation `!$` line
   breaks the stack. Directives inside `#ifdef` are counted whether or not the flag is on.
   Free-form continuation `!$omp parallel &` / `!$omp& private(…)` must be joined first, like the
   engine's `&` handling (doc row "String state carried across `&` lines").
4. **CUDA without the `cuda` parser** relies on a line regex; multi-line launches
   (`k<<<\n g, b>>>`) are missed. clangd's behaviour on `.cu` without a CUDA SDK is unverified here
   (no `nvcc` on this machine).
5. **Rank-variable propagation** is one hop plus a per-project override. QCGD's
   `nodecheck` already needs the override (§2.1).
6. **GCC `_omp_fn.N` numbering** was observed to follow source order in one file. Inlined or
   cloned regions (`-O2`) may renumber **[INFERENCE]**. Prefer DWARF line ranges of the outlined
   function (`addr2line` on its start address) over N.
7. **Lua aliases and dynamic registration** (`for _, m in ipairs(maps) do vim.keymap.set(unpack(m)) end`)
   defeat static slots. The F7 runtime introspection still finds these callbacks, so a
   "live-only" view is complete where the static one isn't.
8. **Pack × core coupling**: the classifier on `fromRanges` assumes the core keeps the
   LSP `fromRanges` and the server name per edge. ArchitectureConfig's walk must preserve both.
9. **Cost**: the references fallback (Python, Lua) is one `references` request per node on top of
   `incomingCalls`. Keep it lazy: run it only when a node has zero callers, or on user demand (`+N registrations` row).

---

### Appendix A. Probe artifacts (all deleted after the run)

- Samples: `c/main.c` (MPI + OpenMP + signal/atexit/pthread), `c/ops.c` (dispatch table),
  `c/t.cpp` (std::thread/async/jthread/signal/sigaction/constructor), `c/k.cu`, `f/m.f90` (MPI +
  OpenMP + OpenACC), `py/app.py` (asyncio/threading/mp/mpi4py/flask/fastapi/click), `rs/src/main.rs`
  (thread/tokio/rayon/test), `lua/init.lua` (autocmd/keymap/usercmd/schedule/defer/lazy spec).
- Query runner: `vim.treesitter.query.parse` + `iter_matches` with the nvim-treesitter parsers on
  `rtp`. Every query in this document parsed, and its matches are quoted inline.
- LSP probes: `vim.lsp.start` headless, `prepareCallHierarchy` → `incomingCalls`, and `references`.
  clangd (mason), rust-analyzer (`~/.cargo/bin`), ty 0.0.110 (mason), lua_ls 3.19.2 (mason) / 3.14.0 (conda), pylsp and fortls (capabilities only).

#### A.1 c vs cpp node differences that matter to packs

`qualified_identifier`, `lambda_expression` and `template_function` exist only in `cpp`; a
shared query that names them fails to compile for `c` (observed error at `3:29`). Keep one
`c.scm` with the common subset and add a `cpp.scm` with the extras.


## Appendix E. Build scope and liveness

This covers two generic features taken from the Fortran prototype:

- **Build scope**: which definitions are actually in the program.
- **Liveness**: which guarded paths are live, first under the build configuration
  (compile time) and then under one run's inputs (run time).

All probes ran on 2026-11-26/27 in scratch copies under `/tmp/lsx/` (since deleted).
They used `nvim --clean --headless` with the user's mason/cargo/conda binaries.
The user's config and projects were not modified.

Versions used:

- clangd 23.1.0
- rust-analyzer 1.93.0
- basedpyright 1.39.6
- ty 0.0.40
- ruff 0.14.11
- GNU make
- cmake + ninja (conda)
- nvim 0.13.0-dev-2122

Not installed: meson, fpm, bear, compiledb. Rows that depend on them are marked *(docs only)*.

---

### 0. Verified facts this design rests on

| # | Fact | Evidence |
|---|---|---|
| F1 | `make -pqrR` prints the expanded database in **14 ms** on QCGD and runs no recipe. The link target line `../mpi_run.exe: …` lists 81 objects. | Run in a copy of `~/Desktop/QCGD-Code/code` |
| F2 | 12 QCGD sources are **not built**: AddEnergy, Centro-Symm, CutFarAtoms, Defects, Defects-CNA, Deposition, **F-EAM-b**, **Swrite-02**, Swrite1DBin, **SwriteRVE.Orig**, SwriteTTM.Orig, SwriteTTMOne-02. Every object has a source. | `comm` of F1's list against `*.f90` |
| F3 | `make -n -B` **does** run the `$(MAKE) $(EXE)` recipe line of `default:` (it printed the sub-make's compile lines), so `-n` is not side-effect free. `-q` is the safe mode. | Same copy. GNU make manual, [MAKE Variable](https://www.gnu.org/software/make/manual/html_node/MAKE-Variable.html) |
| F4 | `compile_commands.json` lists `src/a.c` **twice**, once per target, with different `-D` flags (`-DUSE_MPI=1` in `demo`, none in `tool`). It has no target field. A file that no target compiles (`fast.c`) is simply absent. | `/tmp` CMake project |
| F5 | The CMake file-api (`build/.cmake/api/v1/query/codemodel-v2`) gives one `target-*.json` per target: `{name, type, sources[].path, compileGroups[].{language, defines[].define, sourceIndexes}}`. | Same project |
| F6 | clangd 23 sends `textDocument/inactiveRegions` (`{textDocument, regions: Range[]}`) when the client sets `capabilities.textDocument.inactiveRegionsCapabilities.inactiveRegions = true`. Without that capability it marks the same lines (3, 9, 12) as semantic tokens of type `comment` with no modifiers. | `/tmp` C file. Docs: [clangd extensions, Inactive regions](https://clangd.llvm.org/extensions) |
| F7 | clangd `callHierarchy/incomingCalls` **omits callers in inactive code**: `helper` lists only `main:15`, not its own call in the `#else` branch at :9. | Same |
| F8 | rust-analyzer 1.93 serves inactive code through **pull** diagnostics (`textDocument/diagnostic`, which nvim 0.12+ advertises). Example item: `code = "inactive-code"`, severity 4, `tags = {1}`, message `code is inactive due to #[cfg] directives: feature = "fast" is disabled`. Nothing was pushed. | `/tmp` cargo project |
| F9 | rust-analyzer: `prepareCallHierarchy` on a `#[cfg(feature="fast")] fn` returns nothing. `incomingCalls(exchange)` includes the `#[cfg(test)]` caller `t`, so cfg(test) is on. With `settings.cargo.features = {"fast"}` the inactive-code diagnostics vanish, so the inactive set follows the **editor's** cargo settings. | Same |
| F10 | rust-analyzer reports a file that no `mod` declaration reaches as `unlinked-file` (severity 4): "This file is not included anywhere in the module tree". | `src/orphan.rs` |
| F11 | **The user's rust-analyzer runs with `cargo.allFeatures = true`** (`lua/andrew/plugins/rustaceanvim.lua:151-153`). Its inactive-code set is therefore "every feature on", not the run's features. | Read |
| F12 | basedpyright `incomingCalls(win_only)` returns call sites at :13 (`if sys.platform == "win32"`) **and** :19 (after `return`), so unreachable sites are included. ty 0.0.40 answers `prepareCallHierarchy` with "Unknown request". | `/tmp` Python package |
| F13 | basedpyright CLI with `reportUnreachable` reports `sys.version_info < (3, 8)` (:17) and post-`return` (:19) as unreachable. It reports the `sys.platform` branch (:13) **only** with `--pythonplatform Linux`. `--pythonversion 3.7` makes :17 reachable. Unreachability is a function of `pythonVersion`/`pythonPlatform`. Over LSP (`--clean`, no settings) neither server pushed or pulled any diagnostics in 15 s (not chased further). | Same |
| F14 | `ruff analyze graph` builds the import graph in **26 ms** as JSON `{file: [deps]}`. `--direction dependents` reverses it. `--no-type-checking-imports` drops `if TYPE_CHECKING:` imports. `--detect-string-imports --min-dots 1` picks up `importlib.import_module("pkg.m")`. An implicit parent `pkg/__init__.py` is **not** listed as a dependency of `import pkg.cli`. | Same |
| F15 | `cargo metadata --format-version 1 --offline` takes **120 ms**. It gives `packages[].features`, `packages[].targets[].{name, kind, src_path}` and `resolve.nodes[].features` (here `["default","mpi"]`). | `/tmp` cargo project |
| F16 | lazy.nvim, user config headless: `require("lazy.core.config").plugins` has 50 enabled plugins, 47 lazy. `.spec.disabled` is empty. | Headless with the user's config |
| F17 | A static `require("…")` string-literal closure over the user's config reaches 298 of 352 Lua modules. The 54 misses include `andrew.fortran.lsp_callhierarchy`, which **is** used through `pcall(require, "andrew.fortran." .. mod)` (`lua/andrew/fortran/lsp.lua:163`). Static Lua reachability is advisory only. | Python one-off over `lua/**` |
| F18 | Tree-sitter shapes of guard conditions (user's parsers in `~/.local/share/nvim/lazy/nvim-treesitter/parser/`): see §4.2. Operators are **anonymous** children (Fortran `.and.`, `.eq.`; Python `==`), so the operator is read from the first unnamed child. | Headless `:sexpr()` dump |
| F19 | A tree-walking evaluator takes 1–1.9 s per guard over 100,000 ISTEP values. The same guard compiled once to Lua closures takes **2.6 ms**. | `/tmp/lsx/bench.lua` |
| F20 | A prototype READ-order reader plus a Kleene evaluator reproduces the doc's QCGD numbers: Collect 2,000×, SwriteRVE 100×, Swrite 100×, Forces KPOT branch live, every KBOUND/LGOT branch off. See §3.4 and §4.6. | `/tmp/lsx/proto.lua` |

---

### 1. Build scope

#### 1.1 Contract

A **scope** is the set of source files (and, where cheap, the defines per file) that make up one build artifact. Providers are per **build ecosystem**, not per language: a CMake project with C++ and Fortran uses one provider.

```lua
---@class lifecycle.Scope
---@field id string              -- "make:../mpi_run.exe", "cmake:demo", "cargo:rs::bin/rs", "py:pkg"
---@field files table<string,true>|nil   -- absolute paths in the artifact; nil = unknown => filter nothing
---@field flags table<string,{defines:table<string,string|true>, undefs:string[], lang:string, preprocess:boolean}>|nil
---@field entries {path:string, symbol?:string, kind:"main"|"program"|"test"|"script"|"plugin"}[]
---@field cfg table|nil          -- Rust: active cfg set; Python: {version, platform}; see §2
---@field source string          -- human-readable provenance, e.g. "code/Makefile:33-38,55 via make -pqrR"
---@field confidence "build"|"heuristic"|"user"
---@field stamp table<string,integer>   -- mtime of every file read, for invalidation

---@class lifecycle.ScopeProvider
---@field name string
---@field markers string[]                   -- root files that trigger detection
---@field watch string[]                     -- globs whose write invalidates (BufWritePost)
---@field targets fun(root:string, cb:fun(t:{id:string, label:string, kind:string}[]))
---@field load fun(root:string, target_id:string, cb:fun(s:lifecycle.Scope|nil, err?:string))
```

How the core uses a scope:

- Definitions outside `files` are kept in the index but tagged `unbuilt`.
  - `best_def` prefers built definitions. This is the doc's "jump opens `Swrite-02.f90` in 19 of 20 runs" fix at `lsp_callhierarchy.lua:488-500`.
  - Callers in unbuilt files collapse into the "hidden: F_EAM_b (F-EAM-b.f90:14) not built" row.
  - An unbuilt file is **never** dropped silently.
- If `files == nil` (unknown), nothing is filtered and the header shows `scope: unknown`.
- One root can have several artifacts (QCGD has one; the CMake test has `demo` and `tool`; cargo has `rs` and `tool`).
  - The active target persists per root.
  - A file in several targets carries one `flags` entry per target (F4). Liveness uses the active target's.
- Caching and invalidation reuse the existing pattern in `lua/andrew/fortran/lsp_diagnostics.lua:137-170`:
  - a small fixed list of build files read at the root (`M.BUILD_FILES`, `M.BUILD_GLOBS`);
  - a `vim.g` escape hatch with top precedence;
  - a per-root cache dropped by a `BufWritePost` autocmd on the build-file patterns (`:588-594`).
  - The call index already has the hook: `M.invalidate(root)` (`lsp_callhierarchy.lua:286`).
- **Detection order** at a root, where the first hit wins:
  1. user override (`.lifecycle/scope.lua`, then `vim.g.lifecycle_scope`);
  2. CMake file-api reply;
  3. Meson `meson-info/`;
  4. `compile_commands.json` alone;
  5. `Cargo.toml`;
  6. `fpm.toml`;
  7. `pyproject.toml`/`setup.cfg`;
  8. `Makefile`/`GNUmakefile`/`makefile`;
  9. a Neovim config root (`init.lua` + `lazy-lock.json`, or root == `stdpath("config")`);
  10. none.

  Root detection: Fortran keeps `scan.project_root` (`scan.lua:820-849`, markers `.git .fortls code`). Elsewhere use `require("andrew.utils.root")` (`lua/andrew/utils/root.lua:111 detect`).

#### 1.2 Per-ecosystem table

| Ecosystem | Detect | Obtain the set cheaply | Files → scope | Entries | Cost | Override |
|---|---|---|---|---|---|---|
| **Make** (QCGD) | `Makefile`, `GNUmakefile`, `makefile`, `*.mk` at root or in `code/` | `make -pqrR -f <mk> -C <dir>` (print db, question mode, no builtins). Parse `^<target>: <prereqs>` and `^VAR := …` lines. | Link targets = file targets whose prerequisites contain `.o`/`.obj` and that are not objects themselves. Each object stem maps to `<stem>.{f90,F90,f,F,c,cc,cpp}` in the target dir (VPATH lines from the db). | Fortran `PROGRAM` units / C `main` in built files | 14 ms (F1) | `target = "../mpi_run.exe"`, or `objs_vars = {"OBJS","OBJS-TTM",…}` to skip `make` |
| **CMake** | `CMakeLists.txt`. Build dir = `compile_commands.json`'s dir, or `build*/CMakeCache.txt` | File-api: drop an empty `<build>/.cmake/api/v1/query/codemodel-v2` and read `reply/index-*.json`, then `target-*.json` (F5). Until the next configure exists, fall back to `compile_commands.json` (no per-target split, F4). | `target.sources[].path` (relative to source dir). Defines from `compileGroups[].defines`. | `type == "EXECUTABLE"` targets; tests from `ctest --show-only=json-v1` *(docs only)* | Reading JSON ≈ free. Configure is the user's. | `target = "demo"`, `build_dir = "build-rel"` |
| **Meson** *(docs only)* | `meson.build` + `<build>/meson-info/` | `<build>/meson-info/intro-targets.json` (or `meson introspect <build> --targets`): `target_sources[].{language, compiler, parameters, sources}` ([IDE integration](https://mesonbuild.com/IDE-integration.html)). Meson writes `compile_commands.json` in the build dir too. | `sources` per target; `-D` from `parameters` | `type == "executable"`, `intro-tests.json` | file read | same keys as CMake |
| **compile_commands.json only** (bear/compiledb) | file at root or `build/` | `vim.json.decode` | every `file`; `-D/-U/-include` from `arguments`/`command` | `main` in listed files | file read | `build_dir` |
| **fpm** *(docs only)* | `fpm.toml` | Auto-discovery: `src/` = library, `app/` = executables, `test/`, `example/`, unless `auto-executables = false` etc. or `[[executable]] source-dir/main`. **fpm prunes library objects that no app/test/example needs** ([manifest, "Only the objects required … are actually included"](https://fpm.fortran-lang.org/spec/manifest.html)), so scope = the module `use` closure from the mains. | closure over `use`/`submodule` edges. Our scan already finds `module`/`use`. | `[[executable]] main` / `app/*.f90` `program` units, tests | ms (TOML subset + scan) | `features = {"mpi"}` / `profile = "release"`, because features can add sources and macros ([features and profiles, fpm ≥ 0.13](https://fpm.fortran-lang.org/spec/features.html)) |
| **Cargo** | `Cargo.toml` | `cargo metadata --format-version 1 --offline [--features …]` (F15, [docs](https://doc.rust-lang.org/cargo/commands/cargo-metadata.html)) for targets and resolved features. The **module tree** (`mod x;` from each `src_path`) decides which `.rs` files compile. rust-analyzer flags the rest as `unlinked-file` (F10). | files reached by `mod` declarations from `targets[].src_path`, *after* `#[cfg]` on the `mod` items (§2.3) | `kind` = bin/test/bench/example, `#[test]` fns, `fn main` | 120 ms + tree-sitter walk of `mod_item` | `target = "bin:rs"`, `features = {"fast"}`, `no_default_features = true` |
| **Python** | `pyproject.toml`, `setup.cfg`, `setup.py`; else any `*.py` | `ruff analyze graph --no-type-checking-imports --detect-string-imports <root>` (F14, [settings](https://docs.astral.sh/ruff/settings/#analyze)). BFS from the entries. Add each module's parent `__init__.py` files (F14 gap). | reached modules. TYPE_CHECKING-only imports are not runtime edges. | `[project.scripts]`/`[project.gui-scripts]`/`[project.entry-points.*]` → `module:func`. `__main__.py`. Files with `if __name__ == "__main__":`. pytest `testpaths` or `test_*.py`. | 26 ms | `entries = {"pkg.cli:main"}`, `include = {"plugins/*.py"}` (plugin registries are invisible) |
| **Lua / Neovim config** | root == `stdpath("config")`, or `init.lua` + `lazy-lock.json` | Auto-sourced roots: `init.lua`, `plugin/**`, `ftplugin/**`, `after/**`, `lsp/*.lua`, `colors/*`. lazy specs: `require("lazy.core.config").plugins` (enabled) vs `.spec.disabled` and `cond` (F16, [spec](https://lazy.folke.io/spec)); `{ import = "andrew.plugins" }` pulls every file in that dir (`lua/andrew/lazy.lua:45,49`). Then a `require` closure: string literals, plus `pcall(require, "lit")`, plus prefix concatenation `"andrew.fortran." .. x`, which means "any module under the prefix". | reached modules; disabled plugin specs' modules tagged `disabled` | `init.lua`, keymaps/autocmds/user commands (see risks) | <50 ms | `include = {"andrew.fortran.*"}`. Default confidence = `heuristic` (F17: 54 false misses without the prefix rule). |
| **Lua library / plain Python script / anything else** | — | none | `files = nil` | — | — | `include`/`exclude` globs |

#### 1.3 Ecosystem notes

**Make (QCGD).**

- `code/Makefile:33-38` define `OBJS`, `OBJS-TTM`, `OBJS-loading`, `OBJS-potentials`, `OBJS-structures`, `OBJS-RVE`.
- `:55` links them all into `$(EXE) = ../mpi_run.exe`.
- `default:` (`:47-52`) has no prerequisites and recurses with `$(MAKE) $(EXE)`. That is why the provider reads the link target's prerequisite line and not the default goal's. `.DEFAULT_GOAL := default` comes out of the db.
- Why `-pqrR`:
  - `-q` runs no recipes (F3: `-n` still ran the sub-make);
  - `-rR` keeps builtin rules out of the dump.
- Hazards:
  - `$(shell …)` still runs at parse time;
  - generated `include`s are attempted.
- Mitigation: run with `timeout` (500 ms) in the project dir, with `env MAKEFLAGS=` cleared. Fallback when make is missing or fails: textual parse of `VAR = … .o` lines and `\` continuations; `include *.mk` is followed one level.
- This is the same file set `lsp_diagnostics.lua` already reads for `-fopenmp`.

**CMake.**

- compile_commands alone cannot answer "which target". F4 shows `a.c` once per target with **different** defines.
- The file-api query is a zero-byte file, so it is safe to create in the *build* dir: the build dir is generated output, not the source tree.
  - **Do it only after the user confirms once per project.** It is a write.
  - Until then, use compile_commands with `confidence = "heuristic"` and merge targets.

**Cargo.**

- Scope is two-level.
  - Crate targets come from `cargo metadata`.
  - Module files come from walking `mod_item` nodes (tree-sitter `rust`) from `src_path`, resolving `#[path]` and `mod foo;` to `foo.rs`/`foo/mod.rs`.
- A `#[cfg(feature="x")] mod foo;` gates the whole file, so the walk evaluates the cfg (§2.3).

**Python.**

- ruff's graph is static. For anything registered by name it misses edges unless string imports are on:
  - `importlib` loads with fewer dots than `--min-dots`;
  - Django settings, pluggy entry points.
- A module outside the scope shows "not imported by any entry". It is not hidden by default (`confidence = "heuristic"`).

**Lua/Neovim.**

- This is the weakest static scope (F17), but the running editor **is** the program.
- A live provider adds `package.loaded` keys and `require("lazy.core.config").plugins[name]._.loaded` from the current session.
  - That says what *has* run, not what can run.
  - Use it only to upgrade `unknown` to `reached`, never to hide.

#### 1.4 User override (scope)

`.lifecycle/scope.lua` at the project root. It is loaded as data: see §3.1 for the trust/sandbox rule.

```lua
-- ~/Desktop/QCGD-Code/.lifecycle/scope.lua
return {
  provider = "make",              -- "auto" (default) | "make" | "cmake" | "meson" | "compile_commands" | "cargo" | "fpm" | "python" | "nvim" | "none"
  makefile = "code/Makefile",
  target   = "../mpi_run.exe",    -- artifact (cmake: target name; cargo: "bin:rs")
  include  = {},                  -- extra globs forced in scope
  exclude  = { "code/*.Orig.f90", "code/*-02.f90" },   -- forced out (only needed if no provider)
  entries  = { { path = "code/Main.f90", symbol = "MD" } },
  hide_unbuilt = true,            -- false: show unbuilt callers inline, dimmed
}
```

Global equivalent: `vim.g.lifecycle_scope = { ["~/Desktop/QCGD-Code"] = { provider = "make", target = "../mpi_run.exe" } }`. Precedence: project file, then `vim.g`, then auto.

---

### 2. Compile-time liveness

The question here: is a call site compiled in under the active scope's flags? The answer has three states: `compiled`, `inactive`, `unknown`. Sources, best first:

| Language | Authoritative source (open buffers) | Own evaluator (files on the path that are not open) | Inputs for own evaluator | How the call hierarchy already treats inactive code |
|---|---|---|---|---|
| C/C++ | clangd `textDocument/inactiveRegions` with the capability set (F6). Fallback: semantic tokens `comment` covering whole lines in `#if` regions (F6). | cpp-conditional walker over `preproc_if`/`preproc_ifdef`/`preproc_elif`/`preproc_else` nodes (tree-sitter `c`/`cpp`). Condition evaluated with the **C dialect** of §4 plus `defined(X)`; an undefined identifier = 0 (C rule). | `flags[file].defines` from compile_commands (F4, per target) + `#define`s seen earlier in the same file | clangd omits inactive callers entirely (F7). Inactive alternatives must come from a textual pass if the UI shows them ("would call X under -DFAST"). |
| Fortran | none. fortls evaluates `#if` for its own parse with `pp_defs`/`include_dirs`/`pp_suffixes` ([fortls options](https://fortls.fortran-lang.org/options.html)) but publishes no inactive ranges. | same cpp walker, run on lines (`^%s*#%s*(if|ifdef|ifndef|elif|else|endif)`). It applies **only** if the file is preprocessed: uppercase suffix (`.F90 .F .fpp`), `-cpp`/`-fpp`, CMake `Fortran_PREPROCESS`, or fpm `preprocess.cpp.suffixes`. Otherwise `#` lines are a compile error, not inactive code. **OpenMP conditional-compilation sentinel** `!$ ` lines are live iff `require("andrew.fortran.lsp_diagnostics").openmp_enabled(root)` (`lsp_diagnostics.lua:137-170`; sentinel recogniser `openmp.lua:153 M.sentinel`). | defines from the Makefile db (`F90FLAGS`, `FPPFLAGS` `-D…`), compile_commands, fpm `preprocess.cpp.macros` (+ active features) | the in-process engine is textual: calls in both `#ifdef` branches are edges. QCGD has **no** `#if` and no `!$` lines in any `.f90` (grep), so its liveness is purely run-time. |
| Rust | rust-analyzer pull diagnostics `code == "inactive-code"` (F8). Message names the failing predicate. Also `unlinked-file` (F10). **But** it reflects the editor's `cargo.features`; the user runs `allFeatures = true` (F11). | `cfg` predicate evaluator: `all(…)`, `any(…)`, `not(…)`, `key`, `key = "v"`. Applied to `attribute_item` `#[cfg(...)]` on items/statements/`mod`, `#[cfg_attr]` (ignored for liveness), and `cfg!(…)` inside `if` conditions (`macro_invocation` with `macro: (identifier) = "cfg"`, F18). | `feature = …` from `cargo metadata --features <profile> … resolve.nodes[pkg].features`. `target_os`, `unix`, `target_arch`, … from `rustc --print cfg [--target]`. `test` and `debug_assertions` from the profile (`cargo test` / dev profile = on). | RA hides cfg-off functions from `prepareCallHierarchy` (F9) and includes `cfg(test)` callers (F9), so tests show up as roots. The view tags them `test` and filters them by profile. |
| Python | basedpyright `reportUnreachable`/unreachable hints, parameterised by `pythonVersion`/`pythonPlatform` (F13). CLI fallback: `basedpyright --outputjson --pythonplatform <p> --pythonversion <v> <files>` (1.4 s for a small set). ty: no call hierarchy, no unreachable hints observed (F12). | Python dialect of §4 with compile-time constants: `TYPE_CHECKING = False` (runtime), `typing.TYPE_CHECKING`, `sys.platform`, `os.name`, `sys.version_info` (tuple compare), `__debug__` (`python -O` → False), `platform.system()` (allowlisted, value from profile). | `{ python = "3.12", platform = "linux", optimize = 0 }` from the run profile, else the interpreter `python3 -c 'import sys;print(sys.version_info[:2], sys.platform)'` | basedpyright **includes** unreachable call sites (F12), so they must be marked, not trusted. Calls inside `if TYPE_CHECKING:` are always dead at runtime; ruff scope drops those imports (F14). |
| Lua | — | Lua dialect with live constants: `vim.fn.has("nvim-0.12")`, `jit ~= nil`, `vim.uv or vim.loop`, `vim.g.*` (§3.3 `live` reader). | the running editor | lua_ls call hierarchy is textual; everything is an edge. |

**Integration with the open-buffer sources.**

- For an open buffer, register handlers through the existing LSP setup: the `textDocument/inactiveRegions` handler plus the client capability, both in `lsp_capabilities.lua`. Cache the ranges per `bufnr`/`changedtick`.
- For rust-analyzer, read `vim.diagnostic.get(buf, {namespace = …})` and filter `user_data.lsp.code == "inactive-code"`. Pull diagnostics are already requested by nvim (F8), so no extra request is needed.
- For files on a path that are not open, use the own evaluator. Both sources fill one `inactive(path, lnum) → true|false|nil` cache.
- **Disagreement rule:** an LSP answer wins only if its configuration matches the profile's.
  - clangd: same compile_commands, so trust it.
  - RA with `allFeatures`: mismatch, so use the own evaluator and show `RA config differs` in the header.

---

### 3. Run-time liveness: run profiles

#### 3.1 Files and loading

- Location: `<root>/.lifecycle/run-profiles/<name>.lua`.
- Active profile: `<root>/.lifecycle/active`, a one-line name. It is switched by a picker (fzf-lua) and shown in the panel header (`md.input: KPOT=9 KBOUND=0`).
- No profile means run-time liveness is off. Paths stay `?`, not `live`.
- Loading:
  1. `local text = vim.secure.read(path)`. This is Neovim's `:trust` database, the same mechanism as exrc: content-hashed, and it prompts once.
  2. `load(text, "@"..path, "t", env)` with `env = { readers = R, derive = D }` and **no** `vim`, `io`, `os` or `require`. The file can only return data built from the reader constructors.
  3. Executable readers (a user Lua function) are allowed only when `trust_functions = true` *and* the file is trusted. Default off.
- Staleness: the result caches `stamp = {file → mtime/size}` for every input file a reader opened. A changed `md.input` re-reads it. If a referenced input is **missing**, the reader yields `unknown` for its names and the header shows `md.rc: UNIT 15 Restart-24000.dump missing`. That happens on QCGD today: the dump is not in the local tree.

#### 3.2 Schema

```lua
---@class lifecycle.RunProfile
---@field name string
---@field description? string
---@field dialect? "fortran"|"c"|"cpp"|"python"|"rust"|"lua"   -- default: from the entry file's filetype
---@field readers lifecycle.Reader[]           -- applied in order; later wins
---@field set? table<string, any|{[1]:any, from:string}>   -- literal values (with provenance)
---@field derive? table<string, string>       -- NAME = expression in `dialect`, evaluated with §4
---@field loops? table<string, {var:string, from:string, to:string, step?:string}>  -- key = "file:label" or "file:line"
---@field ranks? {count:integer, var?:string|string[]}       -- MPI pack dimension
---@field threads? {count:integer, var?:string}               -- OpenMP pack dimension
---@field build? {features?:string[], defines?:table, python?:string, platform?:string, test?:boolean}
---@field unknown? string[]                    -- names that are runtime state: never guess
---@field trust_mutation? string[]             -- names the user asserts are not reassigned (§5.3)
```

Names are case-folded for Fortran and exact elsewhere. A dotted name (`cfg.solver.steps`) matches a normalised access chain (§4.3).

#### 3.3 Readers

Reader constructors are pure descriptors (`readers.fortran_read{…}` returns `{kind="fortran_read", …}`). The core implements them.

| Kind | Reads | Arguments | Notes |
|---|---|---|---|
| `fortran_read` | an input file positionally, **in the order of the program's own `READ` statements** | `source` (file holding the READs, e.g. `code/ReadFiles.f90`), `unit`, `file` or `units_from`, `procedure?` | Abstract interpretation of one procedure's READs (details below). |
| `fortran_namelist` | `&grp KBOUND=0, LGOT=0 /` | `file`, `group?` | self-describing; trivial |
| `units_from` (helper) | unit → file table | `{file = "md.rc", pattern = "^UNIT%s+(%d+)%s+(%S+)"}` | QCGD opens files from a table (`OpenFiles.f90:9-35`, `md.rc`). Literal `OPEN(UNIT=n, FILE='x')` is found automatically. |
| `env` | environment variables | `{ "OMP_NUM_THREADS", X = "default" }` | values from the profile, not the editor's env, unless `from_editor = true` |
| `json` / `toml` / `yaml` | a config file, flattened to dotted keys | `file`, `prefix` (e.g. `"cfg"`) | JSON via `vim.json.decode`. TOML/YAML through `python3 -c 'import tomllib,json…'` (`tomllib` is in Python 3.11+) or a TOML-subset parser. Run once per mtime. |
| `argparse` | `parser.add_argument(...)` defaults, then `argv` overrides | `source`, `argv = {"--mode","fast"}`, `namespace = "args"` | tree-sitter `python`: `call` with `attribute.attribute == "add_argument"`. `dest` = first long option with `-` → `_`. `default=`, `action="store_true"`, `type=`. Gives `args.mode`. |
| `clap` / `click` *(design only)* | Rust `#[arg(default_value_t = …)]` / click `@click.option(..., default=)` | `source`, `argv` | [INFERENCE] same shape as argparse |
| `live` | values from **this** Neovim session | `{ "vim.g.file_picker_backend", "vim.o.background" }` | for Lua/Neovim code: reads `vim.g`/`vim.o`/`vim.env` only, never calls functions |
| `lua` | `function(ctx) return {…} end` | — | only with `trust_functions` |

**`fortran_read` algorithm.** The prototype was verified on QCGD (F20).

1. Collect `FORMAT` labels: `^%s*(%d+)%s+FORMAT%s*%((.*)%)`. Collect `READ(u, fmt) list` statements in `procedure` (default: whole `source`), in **source order**, with their enclosing guard chain from the construct tracker (§4 / ContextQueries).
2. Walk them with a per-unit record cursor. `REWIND u` resets the cursor.
   - **Formatted** (`fmt` = label): expand descriptors (`3I10` → 3×I10, `D15.5`, `F8.3`, `A10`, `nX`). Item *k* consumes descriptor *k*. Running out of descriptors starts a **new record** (format reversion). So `READ(14,100) NSTEP,…,LGOT` with `100 FORMAT(I10)` reads one value from the first 10 columns of each of 15 lines. Text after column 10 (`- NSTEP (Number of steps)`) is ignored, as the compiler ignores it.
   - **List-directed** (`*`): tokens split on blanks/commas across records. `r*c` repeats, `/` ends the list, and each READ starts a new record. `READ(15,*)` with an empty list skips one record.
   - Implied-DO lists (`(X(J),J=1,N)`) consume `N` items. They yield no names; `N` must be known or the cursor becomes `unknown` for the rest of that unit.
3. A guarded READ (`IF (LGOT.EQ.2) READ(11,…)`, `SELECT CASE (NReadType) CASE(2) READ(15,*) TIME`) is evaluated with §4 against the values read **so far**. True: read. False: skip. Unknown: stop the unit, and every later name on it is `unknown`.
4. Every value records its provenance (`md.input:14 (READ at ReadFiles.f90:16, I10)`), its program point (the READ statement), and for `D`/`E`/`F` the descriptor. An integer without a decimal point under `D15.5` is scaled by 10⁻⁵, as Fortran does.

#### 3.4 QCGD example

The run order comes from `~/Desktop/QCGD-Code/code/ReadFiles.f90`:

- `:15` `REWIND 14`
- `:16` `READ(14,100) NSTEP,MATER,NEPRT,NWRITE,NTYPE,KFLAG,LFLAG,KPOT,KDEF,NDEP,LIDX,LIDY,LIDZ,KBOUND,LGOT`, then md.input records 1–15
- `:17` `READ(14,200) QTEM,QPRESS,AddEn,DELTA`, then records 16–19
- `:18` `READ(14,100) NRestart,NReadType,NWriteType,LRVE,iQCGD_lev`, then records 20–24
- `:231` `100 FORMAT (I10)`; `:232` `200 FORMAT (D15.5)`
- Unit 14 maps to `md.input` through `~/Desktop/QCGD-Code/md.rc:3` `UNIT 14 md.input old`.

```lua
-- ~/Desktop/QCGD-Code/.lifecycle/run-profiles/production.lua
return {
  name = "production",
  description = "md.input as on the cluster; restart from Restart-24000.dump",
  dialect = "fortran",
  readers = {
    readers.fortran_read {
      source = "code/ReadFiles.f90",            -- READ order = record order
      units_from = { file = "md.rc", pattern = "^UNIT%s+(%d+)%s+(%S+)" },  -- 14 -> md.input, 11 -> md.ttm, 15 -> dump
      units = { 14, 11, 15 },                   -- 11 only read under IF(LGOT.EQ.2) (:188): skipped, LGOT=0
                                                -- 15: Case(2) of SELECT CASE(NReadType) (:64) -> TIME (:66)
    },
  },
  set = {
    -- Restart-24000.dump is not in the local tree, so TIME is unknown here;
    -- ReadFiles.f90:73 computes iStep0 = NINT(TIME/DELTA).
    ISTEP0 = { 24000, from = "Restart-24000.dump (ReadFiles.f90:73)" },
  },
  derive = {
    -- SetNodes.f90:227 is the only assignment; the default is the zero-initialised COMMON (see risks)
    ALLPBC = "LIDX.EQ.1 .AND. LIDY.EQ.1 .AND. LIDZ.EQ.1",
  },
  loops = {
    ["code/Main.f90:main_loop"] = { var = "ISTEP", from = "1 + iStep0", to = "NSTEP + iStep0" },  -- Main.f90:258
  },
  ranks = { count = 4, var = { "mypid" } },     -- MPI pack; profiling/README.md 4-rank test
  unknown = { "HDONE", "NSTOCH", "NNSTOCH" },   -- runtime state (Main.f90:235, Temper.f90:16)
}
```

The prototype reader produced these values from the real files:

```
NSTEP=100000 md.input:1   MATER=29 :2   NEPRT=50 :3    NWRITE=1000 :4  NTYPE=1 :5
KFLAG=0 :6   LFLAG=0 :7   KPOT=9 :8     KDEF=10 :9     NDEP=100000 :10
LIDX=1 :11   LIDY=1 :12   LIDZ=0 :13    KBOUND=0 :14   LGOT=0 :15            (READ at :16, I10)
QTEM=300 :16 QPRESS=0 :17 ADDEN=0 :18   DELTA=0.002 :19                       (READ at :17, D15.5)
NRESTART=4000 :20  NREADTYPE=2 :21  NWRITETYPE=2 :22  LRVE=1 :23  IQCGD_LEV=1 :24   (READ at :18, I10)
```

This matches the doc's "production md.input: KPOT=9, KBOUND=0, LGOT=0, NWRITE=1000, NWriteType=2, LRVE=1". It also corrects one doc detail: `KDEF=10` (piston), not 0. `NReadType` is a **local** of ReadFiles (`:8`), not COMMON. It binds only inside ReadFiles, so the binding check of §4.3 matters.

Generation: a `:Lifecycle profile new` command can write this file from step 1 of §3.3. The user then fills in `set` for what cannot be read: missing files, derived state. That answers the doc's open question ("parse the READ order, or keep a small per-project values file") with both: parse by default, and the file records the result plus the user's corrections.

---

### 4. Condition evaluator

#### 4.1 Shape

```
guard CST node ──(per-language lowering table)──▶ IR ──(compile once)──▶ closure(env) ──▶ Tri
```

```lua
---@alias lifecycle.Tri true|false|nil            -- nil = unknown
---@class lifecycle.GuardResult
---@field value lifecycle.Tri
---@field needs string[]        -- names whose absence made it unknown (empty when decided)
---@field used table<string,string>   -- name -> provenance of the value used
---@field count? integer        -- times true over the enumerated dimension(s)
---@field first? integer        -- first iteration where true
---@field period? integer       -- gcd of gaps between true iterations
---@field per_rank? table<integer, lifecycle.Tri>   -- MPI dimension
---@field reason? string        -- "user function SOMEF() not evaluated", "before ReadFiles (Main.f90:111)"
```

IR nodes: `lit(v)`, `name(path)` (dotted, normalised), `not(a)`, `and(a,b)`, `or(a,b)`, `cmp(op,a,b)`, `arith(op,a,b)`, `neg(a)`, `call(fn,args)` (allowlisted intrinsics only), `in(a, set|ranges)` for CASE arms and Python `in`, `cfg(pred)` for Rust `cfg!`, `defined(X)` for cpp, `opaque(reason)`.

#### 4.2 Lowering table

Node types were checked against the user's parsers (F18).

| Dialect | and / or / not | compare | arithmetic | atoms | calls (allowlist) | other |
|---|---|---|---|---|---|---|
| Fortran | `logical_expression`: operator = anonymous child `.and.`/`.or.`/`.eqv.`/`.neqv.`; **one named child = `.not.`** | `relational_expression` (`.eq. == .ne. /= .lt. < .le. <= .gt. > .ge. >=`) | `math_expression` (`+ - * / **`), `unary_expression` (`-`) | `identifier`, `number_literal` (`1.0d0`, `_kind` suffix), `boolean_literal`, `string_literal`, `derived_type_member_expression` (`a%b`) | `call_expression (identifier) (argument_list …)`: `MOD MODULO ABS MIN MAX INT NINT REAL DBLE IAND IOR BTEST TRIM ADJUSTL LEN_TRIM`. Any other name → `opaque` (side effects). | `SELECT CASE` arms: `case_statement` values/ranges `2:6` → `in`. `ELSE IF` = `elseif_clause`. |
| C / C++ | `binary_expression` `&& \|\|`, `unary_expression` `!` | `binary_expression` `== != < <= > >=` | `+ - * / % & \| ^ << >>`, `unary_expression` `- ~` | `identifier`, `number_literal` (`u`/`l` suffixes, hex), `char_literal`, `true`/`false`, `null`, `field_expression` (`a.b`, `a->b`) | none by default (`strcmp`, `getenv` → `opaque`, or `env` reader if literal) | `conditional_expression`, `switch` `case_statement`, preprocessor `preproc_defined`, undefined identifier in `#if` = 0 |
| Python | `boolean_operator` (`and`/`or`, returns operands), `not_operator` | `comparison_operator` (**chained**, no left/right fields; `in`, `not in`, `is`, `is not`) | `binary_operator`, `unary_operator` | `identifier`, `attribute`, `subscript` with string/int key, `integer`, `float`, `string`, `true`/`false`/`none`, `tuple` | `len` of literal, `os.environ.get("X", d)` / `os.getenv` → env reader, `platform.system()` → profile | `match` `case` patterns of literals → `in`. Everything else `opaque`. |
| Rust | `binary_expression` `&& \|\|`, `unary_expression` `!` | `== != < <= > >=` | `+ - * / %` (integer division truncates) | `identifier`, `field_expression`, `integer_literal`, `boolean_literal`, `string_literal`, `scoped_identifier` (consts/enums from profile) | `macro_invocation` `cfg!(…)` → `cfg`. `matches!(x, A \| B)` with path patterns → `in`. Other macros → `opaque`. | `if let`/`while let` → `opaque`. `match` arms with literal patterns → `in`. |
| Lua | `binary_expression` `and`/`or` (return operands), `unary_expression` `not` | `== ~= < <= > >=` | `+ - * / // % ^ ..`, `unary_expression` `-` and `#` (of a literal table/string) | `identifier`, `dot_index_expression`, `bracket_index_expression` with string key, `number`, `string`, `true`/`false`/`nil` | `vim.fn.has("x")` and `vim.fn.exists("g:x")` via the `live` reader. Others → `opaque`. | — |

#### 4.3 Semantics per dialect

- **Three-valued logic (Kleene).** `false AND ? = false`, `true OR ? = true`, `NOT ? = ?`. Fortran `.AND.` has no defined evaluation order, which makes this exactly right. For C/Python/Rust/Lua short-circuit, Kleene gives the same answer when the left operand is known. When it is unknown and the right one is known, the answer is still sound because the operands are side-effect free: every opaque call returns `?`, it is not run.
- **Truthiness:**
  - Python: `0 "" None [] {}` are falsy.
  - Lua: only `nil` and `false` are falsy, and `and`/`or` return operands.
  - C: non-zero is true.
  - Fortran and Rust: logical only. A non-logical operand → `?`.
- **Integer arithmetic:**
  - Fortran `/` on integers truncates. `MOD` has the sign of the dividend; `MODULO` floors.
  - C `/` truncates and `%` follows the dividend.
  - Python `//` and `%` floor.
  - Lua `//` floors; `%` floors (`a - floor(a/b)*b`).
  - Rust `%` follows the dividend.
  - Division by zero → `?`. Integer vs real type comes from the literal (Fortran `1000` vs `1000.0d0`) and from the reader's descriptor (`I` vs `D`).
- **Name binding.** A name in a guard binds to a profile value only if it is the *same entity*:
  - **Fortran:** the guard's unit `INCLUDE`s / `USE`s the declaring header/module, the name is not a dummy argument or local declaration in that unit, and (COMMON) its position in the block matches. QCGD declares `COMMON/NNM/ NSTEP,…,LGOT,NAN,NRestart` in `common.h:103-104` and every unit includes `common.h`.
  - **C:** global/extern declaration, or a struct member path.
  - **Python:** `args.x` where `args = parser.parse_args()` in the same function, or a dotted config path.
  - **Rust:** field path.
  - **Lua:** `vim.g.*` paths.
  - Unverifiable binding → the value is still used, with result tag `assumed`. The UI shows `≈` instead of `●`/`○`.
- **Fortran case folding:** names and operators are case-insensitive. Profile keys are upper-cased.

#### 4.4 Safety

- No `load`, `eval`, or `vim.fn` on project text. The IR is closed and only allowlisted pure intrinsics evaluate. A user function in a guard (`IF (CHECK(x))`, `if is_ready():`) is `opaque`. It is never called, because it may have side effects.
- Bounds:
  - IR depth ≤ 64 and string ops ≤ 1 KiB;
  - enumeration ≤ 10⁶ points per guard (§4.5);
  - wall budget 5 ms per guard, then `?` with `reason = "budget"`.
- The evaluator never reads files. Readers do, once per profile load, and only files named in the profile.

#### 4.5 Counting over loops and ranks

- The IR is compiled once to closures (F19: 2.6 ms for 100,000 evaluations vs 1–1.9 s walking the tree).
- If a guard's `needs` contains a loop variable with a range in `profile.loops`, enumerate the range and report `count`, `first`, `period`. Over `MOD(v,P)` terms, enumerating one LCM window plus the edge constants (`ISTEP .EQ. 1`) gives the same answer with fewer iterations: an optimisation, not a requirement.
- Same for `ranks.var` (0‥count−1) and `threads.var`. The MPI/OpenMP packs supply the dimension and its variable names (`mypid`, `omp_get_thread_num()` → treated as `name("omp_get_thread_num()")`). This evaluator only enumerates.
- Loop bounds are themselves expressions (`1 + iStep0`, `NSTEP + iStep0`) evaluated with §4. If they are unknown, the count is unknown, but `period` from a bare `MOD(v, N)` with known `N` is still reported ("every 1000").

#### 4.6 Prototype results on QCGD

These are the real guards, with values from §3.4 and `ISTEP0 = 24000`:

```
Main.f90:113  (KFLAG .EQ. 1)                                   false
Main.f90:170  ((KFLAG .EQ. 2) .AND. (mypid .eq. 0) .AND. (LFLAG .EQ. 0))   false   (mypid unknown but irrelevant)
Main.f90:226  (LGOT .EQ. 2)                                    false   -> SetTTM path "off"
Main.f90:265  (.NOT. ALLPBC .AND. MOD(ISTEP, NEPRT) .EQ. 0)    unknown needs ALLPBC (-> with derive: 2000×)
Main.f90:275  (KFLAG .EQ. 3 .AND. HDONE .EQ. 0)                false   (HDONE runtime state, irrelevant)
Main.f90:337  (MOD(ISTEP, NEPRT) .EQ. 0 .OR. ISTEP .EQ. 1)     2000×  first 24050      = doc "Collect every 50, 2,000×"
Main.f90:350  (((MOD(ISTEP,1000).EQ.0).OR.(ISTEP.EQ.1)).AND.(LRVE.EQ.1))  100× first 25000 = doc "SwriteRVE 100×"
Main.f90:351  (LGOT .EQ. 0)                                    true
Main.f90:359  (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1)    100×   first 25000      = doc "Swrite 100×"
Main.f90:415  (ISTEP .GT. 1 .and. KDEF .NE. 0)                 100000× (KDEF=10: Shock_Load path live)
Forces.f90:27 (KPOT.EQ.4.or.…KPOT.EQ.9.or.KPOT.EQ.11)          true    -> F_EAM branch live
Forces.f90:28 (KBOUND.EQ.2) / :30 (KBOUND.EQ.11)               false / false -> F_EAM_br, F_EAM_br_test "not taken"
Forces.f90:41 (LGOT.EQ.2) / :44 (KFLAG.EQ.4.AND.Nstoch.GT.0)   false / false
```

`ISTEP .EQ. 1` is never true under the restart range, so the "or step 1" disjunct correctly contributes nothing.

Bug found while prototyping: Lua's `f(a,b) and x or nil` idiom turns a `false` comparison into unknown. The evaluator must return explicit tri-values, never `cond and v or nil`.

#### 4.7 From guards to paths

- A call site's guard chain comes from ContextQueries: enclosing `IF`/`ELSE IF`/`CASE`/`DO`/`WHERE`, with `ELSE` = conjunction of the negated earlier conditions.
- A path is the Kleene AND of every guard chain along it, plus compile-time `inactive` (§2), plus scope (§1).

| State | When |
|---|---|
| `live ●` | every guard on the path is true |
| `not taken ○` | some guard is false; the badge shows the first false guard, e.g. `KBOUND=2` |
| `not compiled ⊘` | some site on the path is inactive |
| `hidden` | the path passes through an unbuilt file |
| `? unknown` | otherwise; `needs` is listed |

- Counts multiply along the path only when guards are independent (different loops). Otherwise the count shown is the innermost guard's count over its loop, and the outer loop's trip count is shown separately.

---

### 5. Risks

#### 5.1 Unknown stays unknown

- Every source of `?` is shown with its cause (`needs ALLPBC`, `user function`, `before ReadFiles`, `RA config differs`). It is never rounded to live or dead.
- Kleene logic decides more than it looks: most QCGD guards with an unknown conjunct (`mypid`, `HDONE`, `Nstoch`) still resolved to `false` (§4.6). Unknown should be rare when the profile is complete.
- **Over-pruning is the real danger.** A wrong `false` hides the path the user was looking for. Therefore:
  - `[l] live only` is a filter the user toggles, never the default;
  - dead paths stay listed (the doc's `[a] all`);
  - `assumed` bindings (§4.3) never produce `false` by themselves. They show `≈`.

#### 5.2 Side effects

- The evaluator runs no project code: no functions, no `#include` expansion, no `make` recipes.
- Three external tools are invoked:
  - `make -pqrR`: still runs `$(shell …)` at parse (F3). Mitigations: `timeout`, explicit opt-in per project the first time (`vim.secure`-style prompt), and the textual fallback.
  - `cargo metadata --offline`: may run nothing; build scripts do not run for metadata [INFERENCE: `cargo metadata` does not execute `build.rs`].
  - `ruff analyze graph`: pure.
- Writing the CMake file-api query file is a write into the build dir; ask once.
- Run-profile files are Lua: they go through `vim.secure.read` plus an empty sandbox `env` (§3.1).

#### 5.3 Variables mutated between the read and the guard

1. **Reassignment.** For each profiled name, the adapter lists write sites:
   - Fortran: assignment LHS, `READ` input lists, `DATA`, actual arguments to procedures with `INTENT(OUT/INOUT)` or no interface, `EQUIVALENCE`, COMMON members **by position** under other names in another unit;
   - C: assignment/`++`/`&x`;
   - Python: attribute assignment, `setattr`, dict writes;
   - Rust: `&mut`/`mut` bindings;
   - Lua: assignment.

   Any write site other than the reader downgrades guards on that name to `?` unless the name is in `trust_mutation`.

   QCGD check (grep): `KPOT KBOUND LGOT KFLAG LFLAG NWRITE LRVE NWriteType KDEF NEPRT NSTEP` have **no** assignment outside the READ. `iStep0` is written at `ReadFiles.f90:23,73`. `TIME` is written at `Main.f90:259` (every step) and `SetQuench.f90:10`. `MATER` is passed by reference in `CALL EF1_EAM(1, MATER, MATER)` (`Main.f90:129`, …), but the dummies `KE1/KE2` are never assigned in `Eftab*.f90`, so a one-level callee check clears it.
2. **Read-before-write (ordering).** Real on QCGD:
   - `Main.f90:108` calls `OpenFiles` **before** `ReadFiles` (`:111`).
   - `OpenFiles.f90:41` (`IF(LGOT.NE.2)`) and `:46` (`IF(KDEF.GT.1) OPEN(UNIT=200,…)`) therefore test COMMON values that are not yet read: zero-initialised in practice, not the profile's `KDEF=10`.
   - The profile would wrongly call `:46` live.
   - Rule: every profile value carries its program point (the READ statement). A guard is evaluated with it only if the guard's site is **after** that point on the path. The lifecycle tree already orders sibling calls in the entry procedure. Otherwise the result is `? (before ReadFiles, Main.f90:111)`.
3. **Ranks.**
   - `ReadFiles` runs on rank 0 only (`Main.f90:106 IF (mypid .eq. 0) THEN`).
   - Other ranks receive the values at `CALL BCAST_POS()` (`Main.f90:121`), which broadcasts whole COMMON blocks by count from the first member (`Bcast-Pos.f90:9` `MPI_BCAST(NSTEP,NINTEGER,…)`, `:12` `MPI_BCAST(TIME,NREAL,MPI_DOUBLE_PRECISION,…)`).
   - The MPI pack should move the "valid after" point to the broadcast for ranks ≠ 0.
   - Observed while checking: `NINTEGER = 18` but `/NNM/` has 17 members (`common.h:102-104`). `NREAL = 12` doubles but `/XNN/`'s last member `iStep0` is a default INTEGER under `IMPLICIT REAL*8(A-H,O-Z)` (`common.h:2`). Both broadcasts read 4 bytes past their block [INFERENCE: consequence depends on the linker's layout]. Worth a separate note to the user; it is also the kind of thing the MPI pack could flag.
4. **Derived values.**
   - `ALLPBC` is set only under `IF(LIDX.EQ.1.AND.LIDY.EQ.1.AND.LIDZ.EQ.1)` (`SetNodes.f90:227`). Its value otherwise is the COMMON's initial state, which the standard leaves undefined; in practice it is zero (`.FALSE.`).
   - `derive` makes that assumption explicit in the profile instead of baked into the tool.
5. **Values not in the input file.**
   - `iStep0` comes from the restart dump (`TIME/DELTA`, `ReadFiles.f90:73`). That file is absent locally, so it must be `set` by hand with provenance.
   - Profiles go stale when the run changes: re-read on mtime, and show the input file's date in the header.

#### 5.4 Other risks

- **Format traps.** `D15.5` with no decimal point scales by 10⁻⁵, and the reader must replicate it. `I10` ignores the comment text after column 10 only because of the width; list-directed READs would choke on it. That is why `md.input` must be read with the program's own formats, not a "first number on the line" heuristic. The heuristic happens to work for QCGD's integers, but it is wrong in general.
- **Configuration mismatch between tools.**
  - rust-analyzer `allFeatures` (F11) vs the run's features.
  - basedpyright's default platform does not narrow `sys.platform` (F13).
  - clangd uses one compile command per file even if two targets compile it with different `-D` (F4) [INFERENCE: which one clangd picks].
  - Always show which config produced a `⊘`.
- **Open-buffer-only LSP data.** clangd `inactiveRegions` is pushed only for open files, and rust-analyzer pull diagnostics need `didOpen`. For files on a path that are not open, the own evaluator is the source. They can disagree if headers define macros. Mitigation: `#include`d `#define`s are not followed, so the result is `?` when an undefined-in-flags identifier is tested **and** the file includes project headers.
- **Static scope misses dynamic loading.** Python plugins, Lua `require(prefix .. x)` (F17), C `dlopen`, Fortran procedure pointers. Scope `confidence = "heuristic"` must never hide; it only dims.
- **Fortran `#if` in `.f90`.** Not preprocessed without `-cpp`. Evaluating it as cpp would invent liveness. Gate on the preprocess flag (§2).
- **Cost.** Every provider in the table runs in ≤ 120 ms except a CMake configure (the user's) and basedpyright CLI (≈1.4 s, optional cross-check). Cache per root and invalidate on build-file writes, like `openmp_cache`.

---

### 6. What this slice exposes to the core (for ArchitectureConfig / CapabilityPacks / ContextQueries)

```lua
scope.detect(root) -> provider_name|nil
scope.targets(root, cb)                          -- pick list
scope.load(root, target_id?, cb)                 -- lifecycle.Scope (cached, invalidated on build-file write)
scope.status(scope, path) -> "built"|"unbuilt"|"unknown"

compiletime.inactive(path, lnum, scope) -> true|false|nil, reason
-- sources: clangd inactiveRegions cache, RA inactive-code diagnostics, own cpp/cfg/pyconst evaluators

profile.list(root) / profile.active(root) / profile.load(root, name) -> {values, provenance, stamps, loops, ranks, threads, derive}
guard.compile(node, dialect) -> ir|nil           -- tree-sitter node of a condition / case arm
guard.eval(ir, env, {dims = {ISTEP={lo,hi}, mypid={0,3}}, before = program_point}) -> lifecycle.GuardResult
```

Packs plug in by:

- adding allowlisted intrinsics (`omp_get_thread_num`, `MPI_Comm_rank` result variable names);
- adding dimensions (`ranks`, `threads`);
- adding readers (`mpirun -np` from a job script, `OMP_NUM_THREADS` from `job_shock.sh`).

The evaluator core and the dialect tables stay pack-free.


## Appendix F. QCGD call graph (the data behind the example UIs)

Source: `~/Desktop/QCGD-Code/code` (93 `.f90` files present; read-only). All line numbers are 1-based in the file named.
Generated by a throw-away regex/structure parser (free-form Fortran, `&` continuations joined, statement labels stripped, comment/string aware) and hand-verified against the source for every site on a target path.

### 0. Global facts the UI needs

#### Linked set
- Linked = every `.o` in `Makefile` lines 33–38 (`OBJS`, `OBJS-TTM`, `OBJS-loading`, `OBJS-potentials`, `OBJS-structures`, `OBJS-RVE`) → 81 files.
- **12 files present but NOT linked** (all defs inside are invisible to the binary):
  `AddEnergy.f90` (AddEnergy:4), `Centro-Symm.f90` (Centro_Symm:5), `CutFarAtoms.f90` (CutFarAtoms:1), `Defects-CNA.f90` (Defects_CNA:5), `Defects.f90` (Defects:5), `Deposition.f90` (Deposition:6, ROTATE_RND:123), `F-EAM-b.f90` (F_EAM_b:2), `Swrite-02.f90` (Swrite:5), `Swrite1DBin.f90` (**SwriteRVE**:1), `SwriteRVE.Orig.f90` (SwriteRVE:1), `SwriteTTM.Orig.f90` (SwriteTTM:3), `SwriteTTMOne-02.f90` (SwriteTTMOne:2).
- `Makefile.orig` differs only in `OBJS-TTM` (lacks `SwriteTTMRVE.o SwriteTTM1DBin.o`).

#### Duplicate definitions (same lowercase name, >1 file) — resolution
| name | linked definition | unlinked shadows |
|---|---|---|
| `Swrite` | `Swrite.f90:5` | `Swrite-02.f90:5` |
| `SwriteRVE` | `SwriteRVE.f90:1` | `SwriteRVE.Orig.f90:1`, `Swrite1DBin.f90:1` (file name ≠ procedure name!) |
| `SwriteTTM` | `SwriteTTM.f90:3` | `SwriteTTM.Orig.f90:3` |
| `SwriteTTMOne` | `SwriteTTMOne.f90:2` | `SwriteTTMOne-02.f90:2` |

No name is defined twice *within* the linked set (no link-time ambiguity).
Correction to the brief: the EAM force files do **not** share a name. They define four distinct routines — `F_EAM` (`f-eam.f90:2`, linked), `F_EAM_br` (`F-EAM-br.f90:2`, linked), `F_EAM_br_test` (`F-EAM-br-test.f90:2`, linked), `F_EAM_b` (`F-EAM-b.f90:2`, **unlinked**). Each is a separate *runtime* alternative chosen by `KBOUND` inside `Forces` (`Forces.f90:28-34`), so they show up as sibling branches in the tree, not as link-time duplicates. The `Eftab-*` files likewise define distinct `EF1_*` names (`EF1_EAM`, `EF1_EAM_LAMMPS`, `EF1_CG_EAM_TAB`, …), picked by `SELECT CASE (KPOT)` at `Main.f90:124-160`.
UI suggestion: the file → procedure jump should prefer the linked definition and show the unlinked shadows greyed (e.g. "also defined in Swrite-02.f90:5 (not built)").

#### Constructs present / absent
- **No `!$OMP` directives anywhere** (0 matches across all `.f90`). The "SMP added" comment at `Main.f90:9` is historical. The OMP-region label is always empty for this code.
- No `ENTRY` statements. One module (`AllocatedArraysLMPX.f90:1`), which contains no procedures. One `CONTAINS` (`TTMDiffuse-Col.f90:266`), holding 5 internal procedures (WriteOutputMessage:267, WriteInputMessage:281, WriteLaserSource:294, WriteLaserEtrans:315, TTM_LCs:336). None of them is ever called.
- Function references (non-`CALL` edges) found: `RN` (`Gleq.f90:55`), `leng` (`OpenFiles.f90:16,24,29`), `Cond` (`TTMDiffuse.f90:58`, `TTMDiffuse-Col.f90:153`), `SourceZ` (`TTMDiffuse.f90:81`). None of them is on a target path.
- Non-structured control flow: backward `GOTO` loops (linked-list walks over `ltop`/`link`) in `Share-EAM.f90:40-50`, `NbList-MPI.f90` (labels 110/114/115), `Migrate.f90` (labels 10/50/60/70), `Share.f90`, `Share-SW.f90`, etc. None of them encloses a call site on a target path. They only matter for the cost *inside* the targets (see the per-target "inside" notes).
- Totals: 117 definitions (104 in linked files), 142 user-procedure call sites in linked files.

#### Whole-program shape (explosion check)
- Call graph is a shallow DAG. **No cycles** (no recursion). Max root→leaf depth = 4 call edges.
- Highest root-path counts of any linked procedure: `TEMPER` 11, `Pressure` 11, `flushout` 11. Next: `TTMTemper` 5, `HEATING` 5, `Symmetry` 4. Every other procedure has ≤3 paths.
- `PROGRAM MD` has 76 user call sites. `NORD5` has 9, `Forces` 7, `Collect` 6. Expanding *siblings* along a path, not the path itself, is where the UI blows up.
- **Linked but never called (dead ends; no incoming edge from any linked caller):** `Wall_Reflect` (call commented out at `Main.f90:412`), `EF1_EAM_LAMMPS_ZBL` (commented out at `Main.f90:145`), `EF1_CG_YM_EAM` (commented out at `Main.f90:150-151`), `EF1_EAM_ZBL`, `EF1_EAM_Gunkelmann_Fe`, `Liquid` (its call is commented out at `Solid.f90:11`), `SHARE_LOP`, `SetEnd`, `Shock`, `TRIAXIAL_STRAIN`, `UNIAXIAL_STRAIN_TENSION`, `BCAST_VEL`, `BCAST_Suppl`, plus the 5 internal procedures of `TTMDiffuse_Col`.
- **Callers that exist only in unlinked files:** `ROTATE_RND` (only caller `Deposition.f90:50`, unlinked). Among the targets: `F_EAM_b` → `EAM_Density` (`F-EAM-b.f90:11`) and → `SHARE_EAM` (`F-EAM-b.f90:14`). The UI must drop these (or show them struck through) because they would otherwise add a phantom 4th branch.

#### Global gating variables
None of the conditions on any target path involves a rank variable. Every guard is an input parameter held in a COMMON block: `/NNM/` (NSTEP, NEPRT, NWRITE, KFLAG, LFLAG, KPOT, KBOUND, LGOT, …; `common.h:103-104`), `/ATMM/` (NWriteType, LRVE; `common.h:107`), and `/XNN/` (iStep0; `common.h:112`). Rank 0 reads them (`Main.f90:106-117`), then `BCAST_POS` broadcasts the blocks: `MPI_BCAST(NSTEP,NINTEGER=18,...)` (`Bcast-Pos.f90:9`, `common.h:102`) covers the 17-variable `/NNM/`, and `MPI_BCAST(NWriteType,NcutAtoms=5,...)` (`Bcast-Pos.f90:10`, `common.h:106`) covers `/ATMM/`. So **every rank takes the same branch** at every site on these paths. The "rank" label for the target call sites is "all ranks, lock-step". Rank conditions appear only *inside* the targets: `mypid.NE.nbpid(nb)`, `MOD(nodecheck,2)` (even/odd send-recv ordering), and `mypid .eq. 0` in Swrite.

#### Phases of PROGRAM MD (for the top-level label)
- setup: `Main.f90:85-253`, run once.
- per-step: `main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0` (`Main.f90:258` … `END DO main_loop` `Main.f90:457`). That is NSTEP iterations.
- teardown: `Main.f90:460-482`.
- `ISTEP .EQ. 1` clauses (`Main.f90:337,345,350,359`) fire only on a fresh run (`iStep0 = 0`). On a restart the first ISTEP is `1+iStep0`. [INFERENCE: iStep0 > 0 on restart, set by ReadFiles; not traced]

#### Per-step ordering inside NORD5 (needed for "WHEN" in the step)
`Nord5.f90`: predictor `trans_loop` (14-39) → `LINKLIST` (41) → **`MIGRATE`** (42) → `SHARE` (44) → **`NbList_MPI`** (45) → `IF(LGOT.EQ.2)` TTM block (48-59) → `Forces` (65) → corrector `trans2_loop` (69-89).
Inside `Forces`: zeroing (6-8) → potential dispatch (12-35) → `IF (LGOT.EQ.2) CALL F_TTM()` (41) → `IF(KFLAG.EQ.4.AND.Nstoch.GT.0) CALL Gleq()` (44).
Inside every `F_EAM*`: **`EAM_Density`** is the first call, **`SHARE_EAM`** is the second, then the force loop `outer_loop` (`f-eam.f90:7,9,11`; `F-EAM-br.f90:16,19,25`; `F-EAM-br-test.f90:14,17,22`).
Inside MD's step after NORD5: barostat/thermostat block (265-333) → `Collect` (337) → TTM writes (341-346) → RVE writes (350-357) → **`Swrite`** family (359-391) → restart writes (396-406) → loading (415-454).

---

### 1. SHARE_EAM — `Share-EAM.f90:3` (linked; only definition)

**Paths: 3** (same 4-edge procedure chain except the last hop; 8 call-site nodes in the merged tree, 6 if collapsed by procedure). No cycles. Unlinked extra caller: `F_EAM_b` @ `F-EAM-b.f90:14` (excluded).

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
└─ Main.f90:262  CALL Nord5()  -> NORD5 (Nord5.f90:9)  [LOOP]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
   └─ Nord5.f90:65  CALL Forces()  -> Forces (Forces.f90:3)
          · (unconditional, straight-line in NORD5)
      ├─ Forces.f90:29  CALL F_EAM_br()  -> F_EAM_br (F-EAM-br.f90:2)
      │      · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
      │      · L28 IF (KBOUND.EQ.2) THEN
      │  └─ F-EAM-br.f90:19  CALL SHARE_EAM()  -> SHARE_EAM (Share-EAM.f90:3)
      │         · (unconditional, straight-line in F_EAM_br)
      ├─ Forces.f90:31  CALL F_EAM_br_test()  -> F_EAM_br_test (F-EAM-br-test.f90:2)
      │      · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
      │      · L30 ELSE IF (KBOUND.EQ.11)  [after IF (KBOUND.EQ.2)@28]
      │  └─ F-EAM-br-test.f90:17  CALL SHARE_EAM()  -> SHARE_EAM (Share-EAM.f90:3)
      │         · (unconditional, straight-line in F_EAM_br_test)
      └─ Forces.f90:33  CALL F_EAM()  -> F_EAM (f-eam.f90:2)
             · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
             · L32 ELSE  [after IF (KBOUND.EQ.2)@28; ELSE IF (KBOUND.EQ.11)@30]
         └─ f-eam.f90:9  CALL SHARE_EAM()  -> SHARE_EAM (Share-EAM.f90:3)
                · (unconditional, straight-line in F_EAM)
```

Flat path list:

```text
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM_br_test@Forces.f90:31 -> SHARE_EAM@F-EAM-br-test.f90:17
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM_br@Forces.f90:29 -> SHARE_EAM@F-EAM-br.f90:19
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM@Forces.f90:33 -> SHARE_EAM@f-eam.f90:9
```

**Lifecycle reading**
- WHEN: per MD step, inside NORD5 after the neighbour list is rebuilt (`Nord5.f90:45`), in `Forces` (`Nord5.f90:65`), right after `EAM_Density` (the preceding statement in each `F_EAM*`). It is never called during setup.
- HOW OFTEN: exactly **once per step per rank**, NSTEP times in total, **only if** `KPOT ∈ {4,6,7,8,9,11}` (`Forces.f90:27`). The three branches are mutually exclusive on `KBOUND` (`Forces.f90:28,30,32`), so at runtime exactly one of the three paths is live. A UI can collapse them to one node: `Forces → F_EAM{_br|_br_test|} [KBOUND=2 | 11 | else]`.
- Branch caveats found while reading:
  - `KBOUND=11` with `KPOT=4` executes `F_EAM_br_test` once and then hits `IF(KPOT.EQ.4.AND.KBOUND.EQ.11) THEN … STOP` (`Forces.f90:47-53`). In practice the `_br_test` path is live only for `KPOT ∈ {6,7,8,9,11}`.
  - `KPOT=10` is accepted by setup (`Main.f90:147-148`, `EF1_CG_EAM`), but `Forces` has no branch for 10 (`Forces.f90:12-35`), so neither SHARE_EAM nor any force routine runs. [INFERENCE: probably a bug or intentionally unsupported]
- Rank: no rank condition on the path. All ranks call it in lock-step, which is required because it does pairwise blocking exchange.
- Inside (the leaf label the user asked about):
  - `neigh3: DO nbb = 1,26` (`Share-EAM.f90:13`)
  - → `IF(mypid.NE.nbpid(nb)) THEN` (`:61`)
  - → `IF(MOD(nodecheck,2).EQ.0) THEN` (`:62`): even nodes do SEND `:63` then RECV `:66`
  - → `ELSE` (`:72`): odd nodes do **RECV `:74-75`** then SEND `:80`. Self-neighbour (periodic wrap onto the same rank) takes the copy branch `:83-86`.

  So the MPI_RECV at `:74` runs up to 26× per call, on ranks whose `nodecheck` (long/mid/kor node class, `:15-24`) is odd. Before the exchange a GOTO linked-list walk `10 CONTINUE … GOTO 10` (`:40-50`) packs `RhoDen` per boundary cell, inside `DO icn = 1,nbcell(nb)` (`:34`) under `IF(ncom(nb).EQ.1)` (`:32`).
- Per-run count: ≈ NSTEP calls × ≤26 message pairs. [INFERENCE: actual sends per call = number of `nbb` with `mypid.NE.nbpid(nb)`, topology-dependent]

Raw edges on the target paths (JSON):

```json
{"target": "share_eam", "paths": 3, "cycles": [], "dead_end_roots": [], "unlinked_callers": [{"caller": "F_EAM_b", "site": "F-EAM-b.f90:14"}],
 "edges": [
  {"caller": "F_EAM_br_test", "caller_def": "F-EAM-br-test.f90:2", "callee": "SHARE_EAM", "callee_def": "Share-EAM.f90:3", "site": "F-EAM-br-test.f90:17", "kind": "CALL", "stmt": "CALL SHARE_EAM()", "context": [], "tags": []},
  {"caller": "F_EAM_br", "caller_def": "F-EAM-br.f90:2", "callee": "SHARE_EAM", "callee_def": "Share-EAM.f90:3", "site": "F-EAM-br.f90:19", "kind": "CALL", "stmt": "CALL SHARE_EAM()", "context": [], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM_br", "callee_def": "F-EAM-br.f90:2", "site": "Forces.f90:29", "kind": "CALL", "stmt": "CALL F_EAM_br()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L28 IF (KBOUND.EQ.2) THEN"], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM_br_test", "callee_def": "F-EAM-br-test.f90:2", "site": "Forces.f90:31", "kind": "CALL", "stmt": "CALL F_EAM_br_test()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L30 ELSE IF (KBOUND.EQ.11)  [after IF (KBOUND.EQ.2)@28]"], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM", "callee_def": "f-eam.f90:2", "site": "Forces.f90:33", "kind": "CALL", "stmt": "CALL F_EAM()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L32 ELSE  [after IF (KBOUND.EQ.2)@28; ELSE IF (KBOUND.EQ.11)@30]"], "tags": []},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "NORD5", "callee_def": "Nord5.f90:9", "site": "Main.f90:262", "kind": "CALL", "stmt": "CALL Nord5()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0"], "tags": ["LOOP"]},
  {"caller": "NORD5", "caller_def": "Nord5.f90:9", "callee": "Forces", "callee_def": "Forces.f90:3", "site": "Nord5.f90:65", "kind": "CALL", "stmt": "CALL Forces()", "context": [], "tags": []},
  {"caller": "F_EAM", "caller_def": "f-eam.f90:2", "callee": "SHARE_EAM", "callee_def": "Share-EAM.f90:3", "site": "f-eam.f90:9", "kind": "CALL", "stmt": "CALL SHARE_EAM()", "context": [], "tags": []}
 ]}
```

---

### 2. NbList_MPI — `NbList-MPI.f90:1` (linked; only definition)

**Paths: 2** (3 tree nodes). Depth 1 and 2. No cycles, no unlinked callers.

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
├─ Main.f90:219  CALL NbList_MPI()  -> NbList_MPI (NbList-MPI.f90:1)
│      · (unconditional, straight-line in MD)
└─ Main.f90:262  CALL Nord5()  -> NORD5 (Nord5.f90:9)  [LOOP]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
   └─ Nord5.f90:45  CALL NbList_MPI()  -> NbList_MPI (NbList-MPI.f90:1)
          · (unconditional, straight-line in NORD5)
```

Flat path list:

```text
MD -> NbList_MPI@Main.f90:219
MD -> NORD5@Main.f90:262 -> NbList_MPI@Nord5.f90:45
```

**Lifecycle reading**
- WHEN, two distinct lifecycle phases:
  1. **setup, once**: `Main.f90:219`, after `SHARE()` (`:216`) and before `SetTTM` (`:226`). Unconditional.
  2. **every MD step**: `Nord5.f90:45`, after `MIGRATE` (`:42`) and `SHARE` (`:44`), before `Forces` (`:65`). Unconditional inside NORD5.
- HOW OFTEN: **NSTEP + 1** times per rank. All ranks, no rank/config guard.
- Despite the name it contains **no MPI calls** (0 MPI call sites in `NbList-MPI.f90`). The MPI part is the preceding `SHARE` call, which ships the skin atoms. Its cost structure: `DO iz/iy/ix` (`:14-16`) × GOTO chain walk over the host cell (`115 … GOTO 115`, `:24/:138`; `110 … GOTO 110`, `:36/:75`) × `DO nb = 1,13` neighbour cells (`:79`) × chain walk (`114 … GOTO 114`, `:92/:129`).
- UI note: a good example of the "setup vs per-step" split. The two leaves should be shown as `×1 (setup)` and `×NSTEP (step)` rather than merged.

Raw edges on the target paths (JSON):

```json
{"target": "nblist_mpi", "paths": 2, "cycles": [], "dead_end_roots": [], "unlinked_callers": [],
 "edges": [
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "NbList_MPI", "callee_def": "NbList-MPI.f90:1", "site": "Main.f90:219", "kind": "CALL", "stmt": "CALL NbList_MPI()", "context": [], "tags": []},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "NORD5", "callee_def": "Nord5.f90:9", "site": "Main.f90:262", "kind": "CALL", "stmt": "CALL Nord5()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0"], "tags": ["LOOP"]},
  {"caller": "NORD5", "caller_def": "Nord5.f90:9", "callee": "NbList_MPI", "callee_def": "NbList-MPI.f90:1", "site": "Nord5.f90:45", "kind": "CALL", "stmt": "CALL NbList_MPI()", "context": [], "tags": []}
 ]}
```

---

### 3. EAM_Density — `EAM-Density.f90:3` (linked; only definition)

**Paths: 3**, identical shape to SHARE_EAM. Sites: `F-EAM-br.f90:16`, `F-EAM-br-test.f90:14`, `f-eam.f90:7`. Unlinked extra caller: `F_EAM_b` @ `F-EAM-b.f90:11` (excluded).

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
└─ Main.f90:262  CALL Nord5()  -> NORD5 (Nord5.f90:9)  [LOOP]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
   └─ Nord5.f90:65  CALL Forces()  -> Forces (Forces.f90:3)
          · (unconditional, straight-line in NORD5)
      ├─ Forces.f90:29  CALL F_EAM_br()  -> F_EAM_br (F-EAM-br.f90:2)
      │      · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
      │      · L28 IF (KBOUND.EQ.2) THEN
      │  └─ F-EAM-br.f90:16  CALL EAM_Density()  -> EAM_Density (EAM-Density.f90:3)
      │         · (unconditional, straight-line in F_EAM_br)
      ├─ Forces.f90:31  CALL F_EAM_br_test()  -> F_EAM_br_test (F-EAM-br-test.f90:2)
      │      · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
      │      · L30 ELSE IF (KBOUND.EQ.11)  [after IF (KBOUND.EQ.2)@28]
      │  └─ F-EAM-br-test.f90:14  CALL EAM_Density()  -> EAM_Density (EAM-Density.f90:3)
      │         · (unconditional, straight-line in F_EAM_br_test)
      └─ Forces.f90:33  CALL F_EAM()  -> F_EAM (f-eam.f90:2)
             · L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]
             · L32 ELSE  [after IF (KBOUND.EQ.2)@28; ELSE IF (KBOUND.EQ.11)@30]
         └─ f-eam.f90:7  CALL EAM_Density()  -> EAM_Density (EAM-Density.f90:3)
                · (unconditional, straight-line in F_EAM)
```

Flat path list:

```text
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM_br_test@Forces.f90:31 -> EAM_Density@F-EAM-br-test.f90:14
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM_br@Forces.f90:29 -> EAM_Density@F-EAM-br.f90:16
MD -> NORD5@Main.f90:262 -> Forces@Nord5.f90:65 -> F_EAM@Forces.f90:33 -> EAM_Density@f-eam.f90:7
```

**Lifecycle reading**
- WHEN: per step, first statement of the selected `F_EAM*` (immediately before `SHARE_EAM`).
- HOW OFTEN: once per step per rank when `KPOT ∈ {4,6,7,8,9,11}`. Same KBOUND exclusivity and same KPOT=10 / KPOT=4+KBOUND=11 caveats as SHARE_EAM.
- Purely local, no MPI. Body: `outer_loop: DO I=1,NN1` (`:10`) × `inner_loop: DO K=1,NNG(I)` (`:17`), with three `STOP` guards (`:11-15`, `:29-34`, `:47-53`).
- UI note: EAM_Density and SHARE_EAM have **identical** incoming trees. A "sibling context" line ("followed by SHARE_EAM @ +2 lines") is more informative here than the tree itself.

Raw edges on the target paths (JSON):

```json
{"target": "eam_density", "paths": 3, "cycles": [], "dead_end_roots": [], "unlinked_callers": [{"caller": "F_EAM_b", "site": "F-EAM-b.f90:11"}],
 "edges": [
  {"caller": "F_EAM_br_test", "caller_def": "F-EAM-br-test.f90:2", "callee": "EAM_Density", "callee_def": "EAM-Density.f90:3", "site": "F-EAM-br-test.f90:14", "kind": "CALL", "stmt": "CALL EAM_Density()", "context": [], "tags": []},
  {"caller": "F_EAM_br", "caller_def": "F-EAM-br.f90:2", "callee": "EAM_Density", "callee_def": "EAM-Density.f90:3", "site": "F-EAM-br.f90:16", "kind": "CALL", "stmt": "CALL EAM_Density()", "context": [], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM_br", "callee_def": "F-EAM-br.f90:2", "site": "Forces.f90:29", "kind": "CALL", "stmt": "CALL F_EAM_br()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L28 IF (KBOUND.EQ.2) THEN"], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM_br_test", "callee_def": "F-EAM-br-test.f90:2", "site": "Forces.f90:31", "kind": "CALL", "stmt": "CALL F_EAM_br_test()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L30 ELSE IF (KBOUND.EQ.11)  [after IF (KBOUND.EQ.2)@28]"], "tags": []},
  {"caller": "Forces", "caller_def": "Forces.f90:3", "callee": "F_EAM", "callee_def": "f-eam.f90:2", "site": "Forces.f90:33", "kind": "CALL", "stmt": "CALL F_EAM()", "context": ["L27 ELSE IF (KPOT.EQ.4.or.KPOT.EQ.6.or.KPOT.EQ.7.or.KPOT.EQ.8.or.KPOT.EQ.9.or.KPOT.EQ.11)  [after IF (KPOT.EQ.0)@12; ELSE IF (KPOT.EQ.5)@24]", "L32 ELSE  [after IF (KBOUND.EQ.2)@28; ELSE IF (KBOUND.EQ.11)@30]"], "tags": []},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "NORD5", "callee_def": "Nord5.f90:9", "site": "Main.f90:262", "kind": "CALL", "stmt": "CALL Nord5()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0"], "tags": ["LOOP"]},
  {"caller": "NORD5", "caller_def": "Nord5.f90:9", "callee": "Forces", "callee_def": "Forces.f90:3", "site": "Nord5.f90:65", "kind": "CALL", "stmt": "CALL Forces()", "context": [], "tags": []},
  {"caller": "F_EAM", "caller_def": "f-eam.f90:2", "callee": "EAM_Density", "callee_def": "EAM-Density.f90:3", "site": "f-eam.f90:7", "kind": "CALL", "stmt": "CALL EAM_Density()", "context": [], "tags": []}
 ]}
```

---

### 4. MIGRATE — `Migrate.f90:3` (linked; only definition)

**Paths: 1** (2 nodes). No cycles, no unlinked callers. Notably it is **not** called during setup (the initial distribution is `FIRSTLIST_fast`/`FIRSTLIST_slow`, `Main.f90:181-187`).

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
└─ Main.f90:262  CALL Nord5()  -> NORD5 (Nord5.f90:9)  [LOOP]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
   └─ Nord5.f90:42  CALL MIGRATE()  -> MIGRATE (Migrate.f90:3)
          · (unconditional, straight-line in NORD5)
```

Flat path list:

```text
MD -> NORD5@Main.f90:262 -> MIGRATE@Nord5.f90:42
```

**Lifecycle reading**
- WHEN: per step, inside NORD5 after `LINKLIST` (`Nord5.f90:41`) and before `SHARE` (`:44`) / `NbList_MPI` (`:45`).
- HOW OFTEN: exactly **NSTEP** times per rank. Unconditional, all ranks.
- Inside:
  - `neigh1: DO nbb = 1,26` (`Migrate.f90:28`) → `IF (mypid.NE.nbpid(nb))` (`:107`) → `IF (MOD(nodecheck,2).EQ.0)` (`:108`): SEND `:109` / RECV `:112`. `ELSE` (`:118`): RECV `:120` / SEND `:126`. This is the same even/odd pattern as SHARE_EAM.
  - A compaction phase is driven by GOTO loops: `50` @`:200` ← `GOTO 50` @`:208` and `:284`; `60` @`:204` ← `:210`; `70` @`:238` ← `:251`.
  - Diagnostic `flush` calls on error branches: `:193` (`IF (NN1.GT.LPMZ)` `:190`), `:234`, `:248`.
- Simplest shape of the set. Good as the "trivial" case in a mock-up.

Raw edges on the target paths (JSON):

```json
{"target": "migrate", "paths": 1, "cycles": [], "dead_end_roots": [], "unlinked_callers": [],
 "edges": [
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "NORD5", "callee_def": "Nord5.f90:9", "site": "Main.f90:262", "kind": "CALL", "stmt": "CALL Nord5()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0"], "tags": ["LOOP"]},
  {"caller": "NORD5", "caller_def": "Nord5.f90:9", "callee": "MIGRATE", "callee_def": "Migrate.f90:3", "site": "Nord5.f90:42", "kind": "CALL", "stmt": "CALL MIGRATE()", "context": [], "tags": []}
 ]}
```

---

### 5. Swrite — `Swrite.f90:5` (linked). Unlinked duplicate: `Swrite-02.f90:5`

**Paths: 1** (1 node, depth 1). No cycles, no unlinked callers (Swrite-02's definition is a shadow only; it has no callers of its own).

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
└─ Main.f90:378  CALL Swrite()  -> Swrite (Swrite.f90:5)  [CASE,LOOP,MOD-FREQ]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
       · L359 IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1) THEN
       · L371 ELSE  [after IF (LGOT .EQ. 2)@360]
       · L374 SELECT CASE (NWriteType) -> L377 CASE (2)
```

Flat path list:

```text
MD -> Swrite@Main.f90:378
```

**Lifecycle reading** (the richest label of the set despite a trivial tree)
- WHEN: per step, in the output phase after `Collect`/TTM/RVE output (`Main.f90:337-357`) and before restart output (`:396`).
- Full guard, verbatim:
  - `main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0` (`Main.f90:258`)
  - → `IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1) Then` (`:359`)
  - → `ELSE` of `IF (LGOT .EQ. 2) Then` (`:360` / `:371`), i.e. TTM off
  - → `Select Case (NWriteType)` (`:374`) → `CASE (2)` (`:377`)
  - → `CALL Swrite()` (`:378`)
- HOW OFTEN: every `NWRITE` steps, plus step 1 on a fresh run; only when `LGOT≠2` and `NWriteType=2`. The sibling alternatives the UI should show as "instead of": `SwriteOne` (`CASE (1)`, `:375-376`), and for `LGOT=2` `SwriteTTMOne` / `SwriteTTM` (`:362-365`). Followed by `MPI_BARRIER` (`:384`), then `IF (LRVE .EQ. 1) CALL SwriteRVE()` (`:387-388`).
- Count: ≈ ⌊(NSTEP+iStep0)/NWRITE⌋ − ⌊iStep0/NWRITE⌋ (+1 if iStep0=0 and NWRITE≠1). [INFERENCE: arithmetic from the guard]
- Rank: called by **all ranks**; there is no rank guard at the call site. Inside, rank-specific work:
  - every rank writes its own `Step-<ISTEP>.<mypid>.dump` (`Swrite.f90:115`)
  - `If (mypid .eq. 0)` writes the header (`:129-140`) and runs `execute_command_line(mv …)` (`:149-152`)
  - collective `MPI_BARRIER` at top level (`:154`)
  - `IF(mypid.eq.0)` runs `cat`/`rm` (`:168-175`)
  - `If (mypid.ge.1000) stop` (`:113`)

  This is the case where the rank overlay matters *inside* the target, not on its path.

Raw edges on the target paths (JSON):

```json
{"target": "swrite", "paths": 1, "cycles": [], "dead_end_roots": [], "unlinked_callers": [],
 "edges": [
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "Swrite", "callee_def": "Swrite.f90:5", "site": "Main.f90:378", "kind": "CALL", "stmt": "CALL Swrite()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L359 IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1) THEN", "L371 ELSE  [after IF (LGOT .EQ. 2)@360]", "L374 SELECT CASE (NWriteType) -> L377 CASE (2)"], "tags": ["CASE", "LOOP", "MOD-FREQ"]}
 ]}
```

---

### 6. (extra) TEMPER — `Temper.f90:7` (linked; only definition)

**Why add it:** none of the five fixed targets exercises fan-in. This is the target that stress-tests the view. It has 11 root paths, 5 distinct procedure paths, 4 direct callers, 6 sibling call sites in MD under mutually exclusive `LFLAG`/`KFLAG`/`MOD(ISTEP,2)` guards, a setup-phase path 4 calls deep, MOD-frequency guards at three different periods (`NEPRT`, `NTST`, `1000`/`NWRITE`), and a linked-but-dead caller with an arity mismatch. Two runners-up, each with 11 paths: `Pressure`, whose fan-in is flat (2 caller procedures, 11 sites), and `flushout`. All 11 `flushout` call sites sit under an `IF (mypid.eq.0)` rank guard (e.g. `Main.f90:230→232`, `Collect.f90:74→97/121/139`, `F-EAM-br.f90:177→180`, `F-EAM-br-test.f90:153→156`, `FirstList.f90:200→204`, `Swrite2TTM.f90:100→159/182`, `SwriteTTM1DBin.f90:156→220/223`). That makes it the best candidate if a **rank-overlay** demo is wanted, because none of the fixed targets has a rank guard on its path.

Merged root→target tree (each `├─ file:line stmt -> Callee (def)` is a call site; `·` lines are its enclosing context, outermost first; tags: LOOP, MOD-FREQ, CASE, RANK, OMP):

```text
PROGRAM MD  (Main.f90:19)
├─ Main.f90:226  CALL SetTTM()  -> SetTTM (SetTTM.f90:2)
│      · L226 IF (LGOT .EQ. 2) <inline>
│  └─ SetTTM.f90:95  CALL Solid()  -> Solid (Solid.f90:2)
│         · (unconditional, straight-line in SetTTM)
│     └─ Solid.f90:12  Call Symmetry()  -> Symmetry (Symmetry.f90:4)
│            · (unconditional, straight-line in Solid)
│        └─ Symmetry.f90:25  CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)  -> TEMPER (Temper.f90:7)
│               · (unconditional, straight-line in Symmetry)
├─ Main.f90:276  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L275 IF (KFLAG .EQ. 3 .AND. HDONE .EQ. 0) THEN
├─ Main.f90:282  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L281 IF (KFLAG .EQ. 5 .AND. Nstoch .GT. 0) THEN
├─ Main.f90:298  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L294 ELSE IF (LFLAG .EQ. 3)  [after IF (LFLAG .EQ. 1)@287]
│      · L295 IF (KFLAG .EQ. 2) THEN
│      · L296 IF (ISTEP .GE. 1000) THEN
│      · L297 IF (MOD(ISTEP, 2) .EQ. 0) THEN
├─ Main.f90:307  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L294 ELSE IF (LFLAG .EQ. 3)  [after IF (LFLAG .EQ. 1)@287]
│      · L305 ELSE  [after IF (KFLAG .EQ. 2)@295]
│      · L306 IF (MOD(ISTEP, 2) .EQ. 0) THEN
├─ Main.f90:318  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L314 ELSE IF (LFLAG .EQ. 4)  [after IF (LFLAG .EQ. 1)@287; ELSE IF (LFLAG .EQ. 3)@294]
│      · L315 IF (KFLAG .EQ. 2) THEN
│      · L316 IF (ISTEP .GE. 1000) THEN
│      · L317 IF (MOD(ISTEP, 2) .EQ. 0) THEN
├─ Main.f90:327  CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)  -> TEMPER (Temper.f90:7)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L314 ELSE IF (LFLAG .EQ. 4)  [after IF (LFLAG .EQ. 1)@287; ELSE IF (LFLAG .EQ. 3)@294]
│      · L325 ELSE  [after IF (KFLAG .EQ. 2)@315]
│      · L326 IF (MOD(ISTEP, 2) .EQ. 0) THEN
├─ Main.f90:337  CALL Collect()  -> Collect (Collect.f90:1)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L337 IF (MOD(ISTEP, NEPRT) .EQ. 0 .OR. ISTEP .EQ. 1) <inline>
│  └─ Collect.f90:7  CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)  -> TEMPER (Temper.f90:7)
│         · (unconditional, straight-line in Collect)
├─ Main.f90:343  CALL Solid()  -> Solid (Solid.f90:2)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L341 IF (LGOT .EQ. 2) THEN
│      · L343 IF (MOD(ISTEP, NTST) .EQ. 0) <inline>
│  └─ Solid.f90:12  Call Symmetry()  -> Symmetry (Symmetry.f90:4)
│         · (unconditional, straight-line in Solid)
│     └─ Symmetry.f90:25  CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)  -> TEMPER (Temper.f90:7)
│            · (unconditional, straight-line in Symmetry)
├─ Main.f90:352  CALL SwriteRVE()  -> SwriteRVE (SwriteRVE.f90:1)  [LOOP,MOD-FREQ]
│      · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
│      · L350 IF (((MOD(ISTEP, 1000) .EQ. 0) .OR. (ISTEP .EQ. 1)) .AND. (LRVE .EQ. 1)) THEN
│      · L351 IF (LGOT .EQ. 0) THEN
│  └─ SwriteRVE.f90:36  CALL Symmetry()  -> Symmetry (Symmetry.f90:4)
│         · (unconditional, straight-line in SwriteRVE)
│     └─ Symmetry.f90:25  CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)  -> TEMPER (Temper.f90:7)
│            · (unconditional, straight-line in Symmetry)
└─ Main.f90:388  CALL SwriteRVE()  -> SwriteRVE (SwriteRVE.f90:1)  [LOOP,MOD-FREQ]
       · L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0
       · L359 IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1) THEN
       · L371 ELSE  [after IF (LGOT .EQ. 2)@360]
       · L387 IF (LRVE .EQ. 1) THEN
   └─ SwriteRVE.f90:36  CALL Symmetry()  -> Symmetry (Symmetry.f90:4)
          · (unconditional, straight-line in SwriteRVE)
      └─ Symmetry.f90:25  CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)  -> TEMPER (Temper.f90:7)
             · (unconditional, straight-line in Symmetry)
```

Flat path list:

```text
MD -> Collect@Main.f90:337 -> TEMPER@Collect.f90:7
MD -> TEMPER@Main.f90:276
MD -> TEMPER@Main.f90:282
MD -> TEMPER@Main.f90:298
MD -> TEMPER@Main.f90:307
MD -> TEMPER@Main.f90:318
MD -> TEMPER@Main.f90:327
MD -> Solid@Main.f90:343 -> Symmetry@Solid.f90:12 -> TEMPER@Symmetry.f90:25
MD -> SetTTM@Main.f90:226 -> Solid@SetTTM.f90:95 -> Symmetry@Solid.f90:12 -> TEMPER@Symmetry.f90:25
MD -> SwriteRVE@Main.f90:352 -> Symmetry@SwriteRVE.f90:36 -> TEMPER@Symmetry.f90:25
MD -> SwriteRVE@Main.f90:388 -> Symmetry@SwriteRVE.f90:36 -> TEMPER@Symmetry.f90:25
```

**Lifecycle reading**
- Setup (once, `LGOT=2` only): `Main.f90:226 IF (LGOT .EQ. 2) CALL SetTTM()` → `SetTTM.f90:95 CALL Solid()` → `Solid.f90:12 Call Symmetry()` → `Symmetry.f90:25 CALL Temper(...)`.
- Per step, direct from MD (each under the main loop):
  - `:276` `IF (KFLAG .EQ. 3 .AND. HDONE .EQ. 0)` (slow heating; [INFERENCE] stops once `HEATING(TEMPTR, HDONE)` at `:277` sets HDONE≠0)
  - `:282` `IF (KFLAG .EQ. 5 .AND. Nstoch .GT. 0)` (Berendsen T)
  - `:298` / `:307` `ELSEIF (LFLAG .EQ. 3)` (NPT), with `KFLAG.EQ.2 & ISTEP.GE.1000` / else, and `MOD(ISTEP, 2) .EQ. 0`
  - `:318` / `:327` `ELSEIF (LFLAG .EQ. 4)` (NPT-aniso), same sub-structure
- Per step, indirect:
  - `:337 IF (MOD(ISTEP, NEPRT) .EQ. 0 .OR. ISTEP .EQ. 1) CALL Collect()` → `Collect.f90:7` (unconditional)
  - `:341 IF (LGOT .EQ. 2)` + `:343 IF (MOD(ISTEP, NTST) .EQ. 0) CALL Solid()` → Symmetry → Temper
  - `:350 IF (((MOD(ISTEP, 1000) .EQ. 0) .OR. (ISTEP .EQ. 1)) .AND. (LRVE .EQ. 1))` + `:351 If (LGOT .EQ. 0)` → `SwriteRVE.f90:36 CALL Symmetry()` → Temper
  - `:359 MOD(ISTEP, NWRITE)…` + `:371 ELSE` (LGOT≠2) + `:387 IF (LRVE .EQ. 1)` → `SwriteRVE` → Symmetry → Temper
- Mutual exclusivity the UI can exploit:
  - `:298/:307/:318/:327` sit in one IF/ELSEIF chain on `LFLAG` (`:287/:294/:314`), so at most one fires per step.
  - `:276` and `:282` are exclusive on `KFLAG` (3 vs 5).
  - `:352` (`LGOT.EQ.0`) and the `:343` Solid path (`LGOT.EQ.2`) are exclusive on LGOT.
  - Max realistic calls per step ≈ 1 (thermostat) + 1 (Collect) + 1–2 (Solid/SwriteRVE via Symmetry). [INFERENCE]
- Dead caller: `Liquid.f90:13 CALL Temper(QINT,POTT,TEMPTR)` passes **3 args to a 5-arg routine**. Liquid is linked but uncalled (its call site is commented out at `Solid.f90:11`), so it shows up as a dead-end root in the reverse walk and should be pruned. A commented-out caller also exists at `Main.f90:465`.
- Inside: no MPI. `Temper` is purely rank-local. Every caller that needs the global value reduces it: `Symmetry.f90:26-27` (MPI_REDUCE + MPI_BCAST), `Collect.f90:16-25` (MPI_REDUCE ×5).

Raw edges on the target paths (JSON):

```json
{"target": "temper", "paths": 11, "cycles": [], "dead_end_roots": ["liquid"], "unlinked_callers": [],
 "edges": [
  {"caller": "Collect", "caller_def": "Collect.f90:1", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Collect.f90:7", "kind": "CALL", "stmt": "CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)", "context": [], "tags": []},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "SetTTM", "callee_def": "SetTTM.f90:2", "site": "Main.f90:226", "kind": "CALL", "stmt": "CALL SetTTM()", "context": ["L226 IF (LGOT .EQ. 2) <inline>"], "tags": []},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:276", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L275 IF (KFLAG .EQ. 3 .AND. HDONE .EQ. 0) THEN"], "tags": ["LOOP"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:282", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L281 IF (KFLAG .EQ. 5 .AND. Nstoch .GT. 0) THEN"], "tags": ["LOOP"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:298", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L294 ELSE IF (LFLAG .EQ. 3)  [after IF (LFLAG .EQ. 1)@287]", "L295 IF (KFLAG .EQ. 2) THEN", "L296 IF (ISTEP .GE. 1000) THEN", "L297 IF (MOD(ISTEP, 2) .EQ. 0) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:307", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L294 ELSE IF (LFLAG .EQ. 3)  [after IF (LFLAG .EQ. 1)@287]", "L305 ELSE  [after IF (KFLAG .EQ. 2)@295]", "L306 IF (MOD(ISTEP, 2) .EQ. 0) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:318", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L314 ELSE IF (LFLAG .EQ. 4)  [after IF (LFLAG .EQ. 1)@287; ELSE IF (LFLAG .EQ. 3)@294]", "L315 IF (KFLAG .EQ. 2) THEN", "L316 IF (ISTEP .GE. 1000) THEN", "L317 IF (MOD(ISTEP, 2) .EQ. 0) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Main.f90:327", "kind": "CALL", "stmt": "CALL Temper(ENT, QINT, POTT, TEMPTR, TEMPST)", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L314 ELSE IF (LFLAG .EQ. 4)  [after IF (LFLAG .EQ. 1)@287; ELSE IF (LFLAG .EQ. 3)@294]", "L325 ELSE  [after IF (KFLAG .EQ. 2)@315]", "L326 IF (MOD(ISTEP, 2) .EQ. 0) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "Collect", "callee_def": "Collect.f90:1", "site": "Main.f90:337", "kind": "CALL", "stmt": "CALL Collect()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L337 IF (MOD(ISTEP, NEPRT) .EQ. 0 .OR. ISTEP .EQ. 1) <inline>"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "Solid", "callee_def": "Solid.f90:2", "site": "Main.f90:343", "kind": "CALL", "stmt": "CALL Solid()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L341 IF (LGOT .EQ. 2) THEN", "L343 IF (MOD(ISTEP, NTST) .EQ. 0) <inline>"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "SwriteRVE", "callee_def": "SwriteRVE.f90:1", "site": "Main.f90:352", "kind": "CALL", "stmt": "CALL SwriteRVE()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L350 IF (((MOD(ISTEP, 1000) .EQ. 0) .OR. (ISTEP .EQ. 1)) .AND. (LRVE .EQ. 1)) THEN", "L351 IF (LGOT .EQ. 0) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "MD", "caller_def": "Main.f90:19", "callee": "SwriteRVE", "callee_def": "SwriteRVE.f90:1", "site": "Main.f90:388", "kind": "CALL", "stmt": "CALL SwriteRVE()", "context": ["L258 main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0", "L359 IF (MOD(ISTEP, NWRITE) .EQ. 0 .OR. ISTEP .EQ. 1) THEN", "L371 ELSE  [after IF (LGOT .EQ. 2)@360]", "L387 IF (LRVE .EQ. 1) THEN"], "tags": ["LOOP", "MOD-FREQ"]},
  {"caller": "SetTTM", "caller_def": "SetTTM.f90:2", "callee": "Solid", "callee_def": "Solid.f90:2", "site": "SetTTM.f90:95", "kind": "CALL", "stmt": "CALL Solid()", "context": [], "tags": []},
  {"caller": "Solid", "caller_def": "Solid.f90:2", "callee": "Symmetry", "callee_def": "Symmetry.f90:4", "site": "Solid.f90:12", "kind": "CALL", "stmt": "Call Symmetry()", "context": [], "tags": []},
  {"caller": "SwriteRVE", "caller_def": "SwriteRVE.f90:1", "callee": "Symmetry", "callee_def": "Symmetry.f90:4", "site": "SwriteRVE.f90:36", "kind": "CALL", "stmt": "CALL Symmetry()", "context": [], "tags": []},
  {"caller": "Symmetry", "caller_def": "Symmetry.f90:4", "callee": "TEMPER", "callee_def": "Temper.f90:7", "site": "Symmetry.f90:25", "kind": "CALL", "stmt": "CALL Temper(ENT,QINT,POTT,TEMPTR,TEMPST)", "context": [], "tags": []}
 ]}
```

---

### 7. Explosion risk and collapse recommendations

| target | root paths (call-site level) | distinct procedure paths | merged-tree nodes (sites) | merged-tree nodes (procedures) | max depth |
|---|---|---|---|---|---|
| SHARE_EAM | 3 | 3 | 8 | 6 | 4 |
| NbList_MPI | 2 | 2 | 3 | 2 | 2 |
| EAM_Density | 3 | 3 | 8 | 6 | 4 |
| MIGRATE | 1 | 1 | 2 | 2 | 2 |
| Swrite | 1 | 1 | 1 | 1 | 1 |
| TEMPER (extra) | 11 | 5 | 21 | 9 | 4 |
| Pressure (ref) | 11 | 2 | 12 | 2 | 2 |
| flushout (ref) | 11 | 7 | 19 | 9 | 4 |

- **Full expansion never explodes** here. Worst case in the whole linked program is 11 root paths / 21 tree nodes. The graph is a shallow DAG (depth ≤4, no recursion). Showing the full merged tree is affordable for every procedure.
- What *does* bloat the view is context lines. TEMPER's tree has 21 nodes but ~45 context lines; Swrite has 1 node but 4 nested guards. Sensible collapses:
  1. **Collapse sibling call sites by (caller, callee)** when they sit in the same IF/ELSEIF/SELECT chain. Show one node `MD → TEMPER ×6 sites` with a sub-list of guard alternatives (`LFLAG=3 | LFLAG=4 | KFLAG=3 | KFLAG=5`). TEMPER goes 21 → 9 nodes.
  2. **Collapse runtime-exclusive alternatives** (`F_EAM_br` / `F_EAM_br_test` / `F_EAM` under `KBOUND`) into one node with a branch badge. SHARE_EAM/EAM_Density go 8 → 4 rows.
  3. **Always show the phase badge on the MD hop** (setup ×1 / step ×NSTEP / teardown) and the MOD period (`every NWRITE`, `every NEPRT`, `every NTST`, `every 2`, `every 1000`). That answers "how often" without opening the nodes.
  4. **Hide unconditional straight-line hops** (`NORD5 → Forces`, `Solid → Symmetry`, `Collect → Temper`) as a dotted chain `NORD5 ⋯ Forces`, since they carry no label.
  5. **Prune** hops from unlinked files (`F_EAM_b`) and dead linked roots (`Liquid`) by default, with a toggle.
- Also mark the static "unconditional" claim as best-effort: `CYCLE`/`STOP`/early `RETURN` before a site are not modelled (e.g. `Forces.f90:20` STOP), apart from the noted `Forces.f90:47-53` STOP.

### 8. Method & limits
- Parser: free-form only (verified: no fixed-form continuation/comment columns in any file). It joins `&` continuations, carrying string state across lines, strips `!` comments outside strings, strips numeric statement labels, and tracks named/unnamed `DO`, `DO WHILE`, block `IF/ELSE IF/ELSE/END IF`, inline `IF (…) stmt`, `SELECT CASE/CASE`, `WHERE`, and `!$OMP … / !$OMP END` (none present). Every procedure ended with a balanced construct stack. Backward `GOTO n` ranges are reported as `GOTO-loop`, forward ones as "may be skipped".
- Function references are counted only for names defined as `FUNCTION` (RN, leng, SourceZ, Cond). Array/intrinsic look-alikes are ignored.
- Edges to MPI/intrinsics (`MPI_*`, `flush`, `execute_command_line`, `random_number`, `cpu_time`) are excluded from the graph and shown only as leaf detail.
- Each site on a target path was re-read in the source. Contexts quoted above match `Main.f90:258-391`, `Nord5.f90:41-65`, `Forces.f90:12-35`, `f-eam.f90:7-9`, `F-EAM-br.f90:16-19`, `F-EAM-br-test.f90:14-17`, `Collect.f90:7`, `Solid.f90:12`, `SetTTM.f90:95`, `SwriteRVE.f90:36`, `Symmetry.f90:25`, `Share-EAM.f90:13-87`.


## Appendix G. QCGD: the Fortran engine probed

Engine: `~/.config/nvim/lua/andrew/fortran/lsp_callhierarchy.lua` (840 lines) on top of `scan.lua` (1310 lines). It is served as the in-process LSP client `fortran-extras` (`lsp.lua:56`, handlers `lsp.lua:190-212`, attach `lsp.lua:407-417`).
Code base: `~/Desktop/QCGD-Code/code`, 93 `.f90` files (101 directory entries, counting the Makefiles, `.h` files, `.mod` files and the stray `]`). Nothing under QCGD or `~/.config/nvim` was modified. All scratch scripts lived in /tmp and have been deleted.

### 1. Running it headlessly

The default user config works. `nvim --headless -c 'luafile /tmp/x.lua'` loads the full config. Running `:edit` on a QCGD `.f90` file sets filetype `fortran`, and `fortran-extras` attaches within the first `vim.wait` poll. `fortls` attaches as well. A whole run of six targets plus the MD outgoing check takes about 0.7 s of wall time, startup included.

There are two ways to drive it, and they give the same results:

- **Through the client.** Get the client with `vim.lsp.get_clients({bufnr=b, name="fortran-extras"})[1]`. Then send requests with `client:request("textDocument/prepareCallHierarchy", {textDocument={uri=…}, position={line=L-1, character=C-1}}, cb, b)` and `client:request("callHierarchy/incomingCalls", {item=item}, cb, b)`. Wait for each with `vim.wait(…, function() return done end, 1)`.
- **Directly.** Call `require("andrew.fortran.lsp_callhierarchy").prepare(params, cb)`, `.incoming({item=…}, cb)` and `.outgoing(...)`. Call `.reset()` first to force a cold index.
- Hand-built items need only `uri`, `name` and `data={lname, root, path, lnum, col}`. See `item_identity` at `lsp_callhierarchy.lua:552-560`. With those, the walk can run over every defined name without opening any buffers.

The root resolves to **`/home/andrew/Desktop/QCGD-Code`**, the parent directory, not `code/`. This is because `ROOT_MARKERS = {".git", ".fortls", "code"}` (`scan.lua:820`) matches the child directory named `code`. It does no harm today because there is no Fortran outside `code/`.

### 2. Timings (3 client-mode runs plus 1 direct run, same machine)

| Step | Client mode | Direct mode |
|---|---|---|
| `scan.project_definitions` (1 rg pass, 126 defs) | — | 10.1 / 11.2 / 15.7 ms |
| `scan.project_calls` (3 parallel rg passes, 811 raw hits → 151 internal edges) | — | 12.9 / 15.8 / 34.2 ms |
| **First `incomingCalls` (builds the index)** | **37.6 / 46.0 / 54.2 ms** | 66 ms; 25.8–29.3 ms over 3 cold resets |
| Later `incomingCalls`, mean (30 requests per run) | 0.36 / 0.37 / 0.57 ms | 0.34 ms (warm repeat: 0.10–0.33 ms) |
| Later `incomingCalls`, max (first touch of a new file's spans) | 3.9 / 4.0 / 8.1 ms | 3.7 ms |
| `prepare` on a definition, first request | 31–45 ms | 1 ms |
| `prepare`, later requests | 5–18 ms | 0–2 ms |
| Full graph: `incoming` for all 117 unique procedure names | — | 75 ms in total |
| `outgoing` of PROGRAM MD | 66 ms | — |

Client-mode `prepare` is 5–45 ms against 0–2 ms direct. That gap is event-loop scheduling: replies always go through `vim.schedule` (`lsp.lua:362-369`), and fortls is attaching at the same time. [INFERENCE]

**Speed is not a gap.** The whole graph is cheap enough to compute on the server side in one request.

### 3. Per-target results (BFS over incomingCalls, depth cap 8)

Every `fromRange` was checked against the source text: **151 of 151 internal edges start exactly on the callee name**. The range end is exclusive and 0-based in LSP; it is shown here 1-based.

#### SHARE_EAM — `Share-EAM.f90:3`, item range 3-117 (contains MPI_RECV at `Share-EAM.f90:66,74`)

```
d0 SHARE_EAM <- F_EAM_b       F-EAM-b.f90:2  site 14:14   [F-EAM-b.f90 NOT LINKED]
             <- F_EAM_br_test F-EAM-br-test.f90:2 site 17:14
             <- F_EAM_br      F-EAM-br.f90:2 site 19:14
             <- F_EAM         f-eam.f90:2    site 9:14
d1 F_EAM_b       <- (nil)          <- dead end, looks the same as an entry point
d1 F_EAM_br_test <- Forces Forces.f90:3 site 31:20
d1 F_EAM_br      <- Forces Forces.f90:3 site 29:20
d1 F_EAM         <- Forces Forces.f90:3 site 33:20
d2 Forces        <- NORD5  Nord5.f90:9 site 65:14
d3 NORD5         <- MD (detail=program, kind=2) Main.f90:19 site 262:10
d4 MD            <- (nil)
```

The real context, which the engine does not report:

- `Forces.f90:26-33` is `ELSEIF (KPOT.EQ.4.or.…11)`, then `IF(KBOUND.EQ.2)` → F_EAM_br, `ELSEIF(KBOUND.EQ.11)` → F_EAM_br_test, `ELSE` → F_EAM.
- `Main.f90:259` is `main_loop: DO ISTEP = 1 + iStep0, NSTEP + iStep0`.
- So there are three mutually exclusive paths, and each runs once per step.

#### NbList_MPI — `NbList-MPI.f90:1`, range 1-146

```
d0 NbList_MPI <- MD    Main.f90:19 site 219:8    (setup, before main_loop: once)
              <- NORD5 Nord5.f90:9 site 45:14    (every step, via Main.f90:262)
d1 NORD5 <- MD Main.f90:19 site 262:10
```

The engine gives the two MD paths, one once-only and one per step, no labels. Both look the same.

#### EAM_Density — `EAM-Density.f90:3`, range 3-58

The shape is identical to SHARE_EAM. The sites are `F-EAM-b.f90:11` (unlinked), `F-EAM-br-test.f90:14`, `F-EAM-br.f90:16` and `f-eam.f90:7`. From there it is Forces (`Forces.f90:29/31/33`) → NORD5 (`Nord5.f90:65`) → MD (`Main.f90:262`), at depth 4. The F_EAM_b branch is again a dead end.

#### MIGRATE — `Migrate.f90:3`, range 3-289

```
d0 MIGRATE <- NORD5 Nord5.f90:9 site 42:14
d1 NORD5   <- MD    Main.f90:19 site 262:10
```

#### Swrite — `Swrite.f90:5`, range 5-179

```
d0 Swrite <- MD Main.f90:19 site 378:16
```

The real context is `Main.f90:375-378`: `Select Case (NWriteType)` / `Case (2)` / `CALL Swrite()`, inside an `Else` branch, inside main_loop. The engine reports none of that.

Duplicate: `Swrite-02.f90:5` defines the same name (not linked). Incoming is keyed by name only, so it answers the same for both definitions.

#### Added target: RN — `Gleq.f90:61` (FUNCTION)

Why it was added: none of the five fixed targets is a function, and none is reached through a function reference rather than `CALL`. RN is also the deepest chain in the program (depth 6).

```
d0 RN        <- FvRand    Gleq.f90:48 site 55:19   (`rnd(i)=rn()` inside `DO i=1,nel,incr`, Gleq.f90:54)
d1 FvRand    <- GaussRand Gleq.f90:29 site 37:14
d2 GaussRand <- GLEQ      Gleq.f90:4  site 10:14
d3 GLEQ      <- Forces    Forces.f90:3 site 44:45  (`IF(KFLAG.EQ.4.AND.Nstoch.GT.0) CALL Gleq()`)
d4 Forces    <- NORD5     Nord5.f90:9 site 65:14
d5 NORD5     <- MD        Main.f90:19 site 262:10
```

The function reference was found correctly because RN is a project-defined name (trap 1 filter, `lsp_callhierarchy.lua:590`). The caller declares `REAL*8:: rn` (`Gleq.f90:53`), which does not confuse the engine.

**PROGRAM MD** itself: `prepare` on `Main.f90:19` returns `{name="MD", kind=2 (Module), detail="program", range 19-483}`, and `incoming` returns nil. MD is reported, but only as a `from` item whose own incoming is empty. Nothing marks it as an entry point.

### 4. Independent check

The check script (Python, deleted) worked like this:

- It stripped `!` comments outside strings.
- It joined `&` continuation lines.
- It tracked units with a SUBROUTINE/FUNCTION/PROGRAM/MODULE ↔ `END [unit]` stack.
- It recorded `CALL name`, plus `name(` for the 4 defined FUNCTIONs: `cond`, `leng`, `rn`, `sourcez`.
- It read the linked set from `Makefile:33-38`.

Results:

- **Edges:** engine 151, independent 151, identical by (callee, file, line). Every caller attribution matches.
- **Continuation calls:** 0 in QCGD. Calls with `&` only continue their arguments, e.g. `Bcast-Pos.f90:24`, so the callee name is always on the first line.
- **`!$OMP`:** 0 in QCGD.
- **Preprocessor directives:** 0 in QCGD.
- **Array/procedure name collisions:** none. No type, DIMENSION or COMMON declaration subscripts a procedure name.
- **Linked set:** 81 of the 93 `.f90` files are linked. The 12 unlinked files are `AddEnergy`, `Centro-Symm`, `CutFarAtoms`, `Defects-CNA`, `Defects`, `Deposition`, `F-EAM-b`, `Swrite-02`, `Swrite1DBin`, `SwriteRVE.Orig`, `SwriteTTM.Orig` and `SwriteTTMOne-02`. Every OBJS entry exists on disk.
- **Stray file:** `code/]` is a Fortran file with no extension (a copy of `SwriteTTM()`). The engine never sees it (`FILE_GLOBS`, `scan.lua:853`), and the build does not use it either.

#### Discrepancy table

| # | Discrepancy | Evidence | Engine location | Effect on lifecycle view |
|---|---|---|---|---|
| D1 | **Phantom PROGRAM definitions from continued string literals.** The engine finds 9 definitions that do not exist. `mask()` resets the quote state on every line, so on the continuation line `Program halted!"` is read as `PROGRAM halted`. | `Main.f90:452` `halted`; `ReadFiles.f90:105,159,177,182` `terminated` ×4; `ReadFiles.f90:209` `halts`; `SetInit.f90:29` `stops`; `Eftab-EAM-LAMMPS.f90:180` and `Eftab-EAM-LAMMPS-ZBL.f90:178` `will` | `scan.mask` `scan.lua:64-92` (per-line `quote`); `scan_definitions` `scan.lua:177-209`; `project_definitions` `scan.lua:994-1008` (rg is line-based, so it cannot know a line starts inside a string) | Entry-point detection by `kind=program` would list 10 programs instead of 1. |
| D2 | **Phantom units swallow the rest of their host.** Each phantom opens a unit that never closes, so `enclosing()` gives every later line to the phantom. | `outgoing(MD)` is missing `CPU_TIME@Main:463`, `flush@477` and `MPI_FINALIZE@481`. `outgoing(SetInit)` returns **nothing**; its 11 CALLs are all after line 29. Final nesting depth is 1 for Main/SetInit/Eftab-LAMMPS(-ZBL) and 5 for ReadFiles. | `build_spans` `lsp_callhierarchy.lua:186-214`; `enclosing` `224-234` | Today 0 internal incoming edges are misattributed (checked against the independent graph). That is luck: any project call after `Main.f90:452` would be reported as coming from "PROGRAM halted", which looks like a separate entry point. |
| D3 | **Host spans are right only because each file ends at the END line.** The span loop falls back to `last = n`. | `EF1_EAM_LAMMPS` span is 2-231, but its END is at 230; `EF1_EAM_LAMMPS_ZBL` is 2-311, END at 310. MD 19-483, ReadFiles 3-234 and SetInit 4-252 happen to be exact because the END is the last line. | `build_spans` `195-201` | A second unit after a phantom in the same file would be swallowed. |
| D4 | **Unlinked files are treated as real callers.** | SHARE_EAM and EAM_Density each list `F_EAM_b` (`F-EAM-b.f90`, not in OBJS) as a caller. RVETemper is listed as called from three `SwriteRVE`s: `Swrite1DBin.f90:35`, `SwriteRVE.Orig.f90:30` (both unlinked) and `SwriteRVE.f90:35` (linked). Other edges from unlinked files: `rotate_rnd←Deposition.f90:50`, `symmetry←Swrite1DBin.f90:36 / SwriteRVE.Orig.f90:31`, `ttmtemper←SwriteTTM.Orig.f90:42 / SwriteTTMOne-02.f90:30`. | `ensure_defs` `327-362`, `ensure_calls` `367-405` (no linked filter); `incoming` `676-741` | Fake branches; dead ends such as F_EAM_b; one caller shown three times. |
| D5 | **Duplicate definitions resolve differently from run to run.** `best_def` takes the first PROC in rg output order, and multi-threaded rg does not sort. | `prepare` on the call site, 20 cold runs each: `Swrite@Main:378` → Swrite-02.f90 19×, Swrite.f90 1×. `SwriteRVE@Main:352` → SwriteRVE.Orig 15×, Swrite1DBin 2×, SwriteRVE.f90 (linked) 3×. `SwriteTTM@Main:365` → .Orig 9×, linked 11×. `SwriteTTMOne@Main:363` → -02 11×, linked 9×. `outgoing(MD)` in one run linked SwriteRVE to `Swrite1DBin.f90:1` and SwriteTTM to `SwriteTTM.Orig.f90:3`. | `best_def` `488-500`; `scan.rg_cmd` `scan.lua:891-901` (no `--sort path`) | Clicking a node opens the wrong (unlinked) file. |
| D6 | **Incoming is keyed by name only, not by definition.** | `item_identity` returns `lname`, and `incoming` reads `e.calls_by_lname[lname]`. Incoming for `Swrite-02.f90:Swrite` is the same as for `Swrite.f90:Swrite`. | `item_identity` `552-560`; `incoming` `685` | The UI cannot tell which duplicate is live; the engine needs linked-set knowledge for that (see D4). |
| D7 | **A PROGRAM is reported as SymbolKind 2 (Module).** | `SYMBOL_KIND.program = 2` | `lsp_callhierarchy.lua:88` | A consumer must test `detail == "program"`, not `kind`. |
| D8 | **"No callers" means two different things.** Entry (MD) and dead code (F_EAM_b) both return nil. | probe | `incoming` `686-688` | The tree cannot mark entry versus orphan without extra logic. |
| D9 | **The project root is the parent of `code/`.** | `root = ~/Desktop/QCGD-Code` | `ROOT_MARKERS` `scan.lua:820`, `project_root` `830-849` | Harmless now. Makefile lookup must not assume the root is the Makefile's directory. |
| — | Function references, ranges, `CALL` inside one-line IF (`Main:337`, `Forces:44`), the space in `Call GaussRand (`, and dedupe of the two scanner passes (traps 2 and 3) | all correct | — | — |

### 5. What the engine lacks for the lifecycle view, and where each piece would go

1. **Makefile-aware linked set.**
   - Add `scan.linked_files(dir)`, next to `project_root` (`scan.lua:830`). It finds the nearest `Makefile` above the file with `vim.fs.find` (here `code/Makefile`) and parses `OBJS*` (`Makefile:33-38`) into a set of `.f90` paths. Do not use the root (D9).
   - In `ensure_defs` (`lsp_callhierarchy.lua:338-354`), tag each def with `d.linked`.
   - In `ensure_calls` (`380-394`), tag or drop sites whose `c.path` is unlinked.
   - Make `best_def` (`488-500`) prefer linked, then sort by path, so it is deterministic. Fixes D4 and D5.
   - Carry `linked` in `item_for_unit` / `item_for_def` `data` (`439-446`, `471-478`) so the UI can grey out a node or report a duplicate. Add `Makefile` to the invalidation autocmd (`823-838`), which today fires only on BufWritePost of Fortran files.
2. **String state across continuation lines (fixes D1–D3).**
   - Give `scan.mask` (`scan.lua:45-95`) an optional in/out quote state.
   - Have `scan_lines` (`719-755`) carry it across lines that end in `&` inside a string.
   - `project_definitions` (`994-1008`) cannot see file context from rg lines, so its hits must be re-validated against `scan_lines` of the whole file (the per-file pass that `build_spans` already runs).
   - A statement-start rule in `scan_definitions` (`177-237`) would **not** be enough. `Main.f90:452` (`Program halted!"`), `SetInit.f90:29` (`Program stops'`) and `ReadFiles.f90:182` (`Program terminated'`) all begin their physical line with `Program`. Only knowing that the previous line ended inside an open string identifies them.
3. **Entry-point detection.**
   - Add `M.entries(root)` near `best_def`: linked defs with `kind == "program"`. After fix 2 this is just `MD` at `Main.f90:19`.
   - Mark each node `entry=true`, `orphan=true` (no callers and not a program, e.g. F_EAM_b) or `unlinked=true`. Fixes D8.
4. **Server-side path walk.** The lifecycle view needs every path to an entry, merged top-down, and the current API answers one level per request. Add `M.paths_to_entries(item, cb)` after `M.incoming` (`741`). It would do a BFS over `e.calls_by_lname` plus `spans_for`/`enclosing` (all already cached), with a visited set (cycle guard) and a depth cap. It returns the inverted tree (MD → NORD5 → Forces → F_EAM_br → SHARE_EAM). The cost is trivial: all 117 names take 75 ms.
5. **Call-site context: the core gap.** Today a site is only `flsp.name_range(...)` (`incoming` `720`).
   - `scan.nesting_depths` (`scan.lua:678-704`) deliberately ignores constructs.
   - Add `scan.construct_stack(masked_lines)` next to it. It would join `&` continuation into logical statements and track:
     - `[label:] DO var = lo, hi[, step]` / `DO WHILE` / `END DO` (e.g. `main_loop` at `Main:259`, `trans_loop` in Nord5, `DO i=1,nel,incr` at `Gleq:54`);
     - block `IF (cond) THEN` / `ELSEIF` / `ELSE` / `END IF`, including which branch;
     - one-line logical `IF (cond) CALL x` (`Main:337`, `Forces:44`);
     - `SELECT CASE (expr)` / `CASE (v)` / `CASE DEFAULT` (`Main:375-378`);
     - `!$OMP PARALLEL/DO … END` (comment lines, so this needs the raw line before masking);
     - rank/MPI conditions as tagged IFs: a condition mentioning `mypid`/`myid`, or `MPI_` calls in the same block.
   - Store the stack per line in `Spans` (`build_spans` `186-214`, which already has `res.masked`).
   - Expose it in `incoming` either by attaching `from.data.sites = {{range, context={…}}}` alongside `fromRanges` (LSP has no slot for this, and `data` round-trips), or through a custom method `fortran/callSiteContext` registered in `lsp.lua` handlers (`190-212`).
   - It must cover statements before the main loop as well. `Main.f90:219` (NbList_MPI, setup, runs once) and `Nord5.f90:45` (per step) are indistinguishable today.
6. **Per-definition incoming.**
   - Key incoming by the definition, not the name: `item.data.path` + `lnum` → `linked`.
   - In `item_identity` (`552-560`), use `data.path` to decide whether the item is the linked definition. If it is not, return its callers tagged as resolved elsewhere. Fixes D6.
7. **Kind for programs.** Either keep `SYMBOL_KIND.program = 2` (`88`) and document `detail == "program"` as the entry test, or add `data.entry = true` in `item_for_unit` (`439-446`). Fixes D7.
8. **Overlay hook (optional).** Add `data.lname`, already present, as the join key for gprof/mpiP. With ifx, gprof symbol names are expected to be lowercase with a trailing underscore (`share_eam_`) [INFERENCE: not verified]. Counts could be attached in `paths_to_entries` and are not needed in the per-request API.


## Appendix H. QCGD: run phases, production flags, profile numbers

Paths: `code/` is `~/Desktop/QCGD-Code/code/`; other bare file names are under `~/Desktop/QCGD-Code/`.
The "production run" is the one in `log.out` / `std_err.22414901` / `job_shock.sh`, which used the current `md.input`.

### 0. Production configuration at a glance

- 200 MPI ranks, grid 10×10×2 (`code/parameters.h:34-37`; `log.out:31` "All 200 are online"; `job_shock.sh` `--ntasks=200`).
- It is a **restart**: `md.rc:6` reads `Restart-24000.dump` (UNIT 15). `ReadFiles.f90:67-74` sees TIME≈48 ps, so `iStep0 = NINT(TIME/delta) = 24000` (`log.out:50` "Restart from step # 24000").
  The main loop therefore runs `ISTEP = 24001 … 124000` (`Main.f90:258`, NSTEP=100000).
- Physics: Cu (MATER=29), EAM in LAMMPS format, scaled for QCGD (KPOT=9 → `Main.f90:143-144` `EF1_EAM_LAMMPS`). A piston shock (KDEF=10) drives 1,490,598 piston atoms with KHIST=1000 (`log.out:55-57`). x and y are periodic, z is free (LIDZ=0). The laser/TTM is off (LGOT=0) and no thermostat is used (KFLAG=0).
- Load imbalance: ranks 0–99 own **0 atoms** and ranks 100–199 own about 735k atoms each. The total is 73,495,070 atoms (from the `log.out:83-283` per-rank table). With `mynodez = mypid/(nxnodes*nynodes)` (`SetNodes.f90:33`), ranks 0–99 are the whole `mynodez=0` z-layer [INFERENCE: the sample sits entirely in one z half; `ZSIZE=8.0` in `parameters.h:40` leaves a lot of empty box].
- Progress: the loop started at `log.out:292`, with the first energy row at step 24050 (`log.out:294`) and the last at **38000** (`log.out:573`). The job began Sun Feb 1 11:04:57 EST 2026 (`log.out:29-30`) and was **CANCELLED** 2026-02-03T08:38:43 (`std_err.22414901:20`).
  That is about 164,000 s for about 14,000 steps, so **≈11.7 s per MD step** [INFERENCE: derived from the timestamps, includes setup, and assumes both timestamps are in the same zone].

### 1. Flag table (md.input → common.h → where it branches)

All md.input integers are read one per record by `ReadFiles.f90:16` (FORMAT I10, `:231`). Lines 16-19 are read by `:17` and lines 20-24 by `:18`. The values are stored in `common.h:103-104` (`/NNM/`), `:107` (`/ATMM/`) and `:112` (`/XNN/`, holding TIME, DELTA, iStep0).

| Flag | md.input line | Production value | Where it selects | Effect in production |
|---|---|---|---|---|
| NSTEP | 1 | 100000 | `Main.f90:258` loop bound `NSTEP+iStep0` | 100,000 steps, ISTEP 24001..124000 |
| MATER | 2 | 29 (Cu) | potential table, `Main.f90:144` arg | Cu |
| NEPRT | 3 | 50 | `Main.f90:265` (NAN reduce), `:337` (Collect) | energy row every 50 steps (`log.out:294…`) |
| NWRITE | 4 | 1000 | `Main.f90:359` | snapshot (Swrite) every 1000 steps |
| NTYPE | 5 | 1 | `ReadFiles.f90:100` | single type (other values STOP, `:103-106`) |
| KFLAG | 6 | 0 | `Main.f90:113,170,272,275,281,295,315`; `Forces.f90:44` | no quench/vel/heating/Berendsen/GLEQ |
| LFLAG | 7 | 0 | `Main.f90:170,287,294,314`; `Nord5.f90:77` | no barostat/NPT |
| KPOT | 8 | 9 | `Main.f90:124-160` (table), `Forces.f90:12,24,27` | `EF1_EAM_LAMMPS` once; `F_EAM` every step |
| KDEF | 9 | 10 | `Main.f90:415-454`, `ReadFiles.f90:118-185` | piston: `SHOCK_LOAD` (`Main.f90:445`) |
| NDEP | 10 | 100000 | `Main.f90:445` `ISTEP .LE. NDEP` | piston active only for ISTEP ≤ 100000 (see §3.6) |
| LIDX/LIDY/LIDZ | 11/12/13 | 1/1/0 | `SetNodes.f90:227` (ALLPBC), `Migrate.f90:53-55`, `Nord5.f90:77` | ALLPBC=.FALSE., so the NAN reduce at `Main.f90:265` runs every NEPRT |
| KBOUND | 14 | 0 | `Forces.f90:28-34`, `Nord5.f90:18,77` | `F_EAM` (not `F_EAM_br`/`_br_test`) |
| LGOT | 15 | 0 | `Main.f90:226,341,351,360`; `Nord5.f90:48`; `Forces.f90:41`; `ReadFiles.f90:188` | the whole TTM/laser path is off; md.ttm is not read |
| QTEM/QPRESS/AddEn | 16/17/18 | 300 / 0 / 0 | Vel/barostat/AddEnergy | unused (KFLAG=0, LFLAG=0) |
| DELTA | 19 | 0.002 ps | `Main.f90:259`, Nordsieck | 2 fs step |
| BackUp → **NRestart** | 20 | 4000 | `Main.f90:396` | WriteEnd every 4000 steps + last step |
| ReadType | 21 | 2 | `ReadFiles.f90:46-115` | dump read; drives `iStep0` (`:73`) |
| WriteType → **NWriteType** | 22 | 2 | `Main.f90:361,374,397` | `Swrite` (not SwriteOne), `WriteEnd` (not WriteEndOne) |
| LRVE | 23 | 1 | `Main.f90:350,387` | SwriteRVE on (called twice per output step, §3.7) |
| QCGD level → iQCGD_lev | 24 | 1 | read `ReadFiles.f90:18` | (not a branch flag in the loop) |

Other inputs and hard-coded switches:
- `md.load` (read only when KDEF≠0, `ReadFiles.f90:118`). For KDEF=10, `:145-146` reads line 1 as `pistonVelocity` (1.0E9, `log.out:55`) and line 2 as `loadingFreaquency` (1). **Both are dead for the piston.** `pistonVelocity` is a local of ReadFiles (`:12`), and `Shock_Load` hard-codes `Vel=1000.0d0` m/s (`Loading.f90:447`). The job name "MD-1.0KmS" matches the hard-coded value.
- `md.ttm` (UNIT 11) supplies NTST and nAbsorptionModel (`ReadFiles.f90:190`, `commonTTM.h:46`), which are used by `Nord5.f90:51-58` and `Main.f90:343-345`. It is skipped because LGOT=0.
- `nFirstListType = 0` is hard-coded (`Main.f90:180`), so `FIRSTLIST_slow` (`:186`) is unreachable.
- `RLIST(I) = RM(I)` (`SetInit.f90:138`) gives the neighbour list no skin margin, so it has to be rebuilt every step.
- `IF (... .OR. ISTEP .EQ. 1)` guards (`Main.f90:337,345,350,359`) **never fire on a restart**, because ISTEP starts at iStep0+1 = 24001. This matters for any "first step" label in the UI.

### 2. Run phases (PROGRAM MD, `code/Main.f90`)

| # | Phase | Lines | Condition | Production |
|---|---|---|---|---|
| P0 | MPI init, rank-count check (STOP if `nprocess≠nnodes`) | `Main.f90:85-103` | always | once |
| P1 | Input on rank 0: `OpenFiles("md.rc")`, `ReadFiles`, [`SetQuench` if KFLAG=1], `Gather` | `Main.f90:106-117` | `mypid.eq.0` | once, rank 0 only |
| P2 | Broadcast positions/params `BCAST_POS` | `Main.f90:121` | always | once |
| P3 | Potential tables `SELECT CASE (KPOT)` | `Main.f90:124-160` | KPOT arm | `CASE (9)` → `EF1_EAM_LAMMPS` (`:144`) |
| P4 | `SetInit` (DXR, RLIST=RM, …); `Vel` if KFLAG=2 ∧ rank 0 ∧ LFLAG=0 | `Main.f90:165`, `:170-172` | — | SetInit once; Vel skipped |
| P5 | Domain decomposition: `SETNODES`, `FIRSTLIST_fast` | `Main.f90:175`, `:180-187` | nFirstListType=0 hard-coded | once |
| P6 | Initial lists: `LINKLIST` → `SHARE` → **`NbList_MPI`** | `Main.f90:193`, `:216`, `:219` | always | once |
| P7 | TTM init `SetTTM` | `Main.f90:226` | LGOT=2 | skipped |
| P8 | Initial output `WriteInit`, `Flushout(17)` | `Main.f90:230-233` | rank 0 | once |
| P9 | **Main MD loop** `main_loop: DO ISTEP = 1+iStep0, NSTEP+iStep0` | `Main.f90:258-457` | — | 100,000 iterations |
| P10 | Finish: CPU time, `MPI_FINALIZE` | `Main.f90:460-482` | — | once |

There is **no separate equilibration phase** in the code. Equilibration is a different md.input: the KFLAG/LFLAG branches inside the same loop (`Main.f90:272-333`), including an "Initial Velocity Equilibration" wait of `ISTEP .GE. 1000` (`:296`, `:316`). This production file is a shock-segment restart [INFERENCE: TIME=48 ps at restart and the piston atoms already exist, so an earlier 24,000-step segment produced `Restart-24000.dump`].

#### P9 in detail: one iteration of `main_loop`

1. `TIME = TIME + DELTA` (`Main.f90:259`).
2. **`CALL Nord5()`** (`Main.f90:262`), every step:
   - predictor `trans_loop` `DO I=1,NN13` (`Nord5.f90:14-39`)
   - `LINKLIST` (`:41`) → **`MIGRATE`** (`:42`) → `NN13=NN1*3` (`:43`) → `SHARE` (`:44`) → **`NbList_MPI`** (`:45`)
   - TTM block `IF (LGOT.EQ.2)` (`:48-59`): `TTMTemper`, `SHARE_TTM`, then `TTMDiffuse`/`TTMDiffuse_col` by nAbsorptionModel. Off in production.
   - **`CALL Forces()`** (`:65`). In `Forces.f90`: KPOT=9 matches `:27`, and KBOUND=0 gives the `ELSE` at `:32` → **`F_EAM`** (`:33`). `F_EAM` (`f-eam.f90`) calls **`EAM_Density`** (`f-eam.f90:7`) then **`SHARE_EAM`** (`f-eam.f90:9`), then runs its force loop `outer_loop DO I=1,NN1` (`f-eam.f90:11-123`). After that come `F_TTM` if LGOT=2 (`Forces.f90:41`) and `Gleq` if KFLAG=4 ∧ Nstoch>0 (`Forces.f90:44`). Both are off.
   - corrector `trans2_loop` (`Nord5.f90:69-89`)
3. `MPI_BARRIER` (`Main.f90:263`). This is the second-largest wait on empty ranks (§4).
4. NAN reduce+bcast when `.NOT.ALLPBC .AND. MOD(ISTEP,NEPRT)==0` (`Main.f90:265-269`), i.e. every 50 steps.
5. Thermostat/barostat branches (`Main.f90:272-333`), keyed on KFLAG=1/3/5 and LFLAG=1/3/4. None run in production.
6. `Collect` when `MOD(ISTEP,NEPRT)==0 .OR. ISTEP==1` (`Main.f90:337`), every 50 steps. It prints the energy row (`Collect.f90:119`).
7. Barrier `:339`. The TTM outputs `Solid`/`Swrite2TTM` when LGOT=2 (`:341-346`) are off. Barrier `:348`.
8. RVE output when `(MOD(ISTEP,1000)==0 .OR. ISTEP==1) .AND. LRVE==1` (`:350-357`). With LGOT=0 this calls `SwriteRVE` (`:352`).
9. Snapshot when `MOD(ISTEP,NWRITE)==0 .OR. ISTEP==1` (`:359`). Because LGOT≠2, the `Else` at `:371` runs `SELECT CASE (NWriteType)`. Case 2 calls **`Swrite`** (`:378`). Then a barrier (`:384`) and `SwriteRVE` again if LRVE=1 (`:387-389`).
10. Barrier `:393`. Restart dump when `MOD(ISTEP,NRestart)==0 .OR. ISTEP==NSTEP+iStep0` (`:396`). NWriteType=2 selects `WriteEnd` (`:401`). Barrier `:409`.
11. Loading when `ISTEP .GT. 1 .and. KDEF .NE. 0` (`:415`), with `SELECT CASE (KDEF)`. `Case (10)` runs `If (ISTEP .LE. NDEP) CALL SHOCK_LOAD()` (`:444-445`).

No `!$OMP` directives appear on any target path. All parallelism is MPI domain decomposition [INFERENCE: none of the files read here contains `!$OMP`. CallGraphBuilder's full scan is authoritative].

### 3. Per-target lifecycle notes

Linked set (Makefile lines 33-38): `Share-EAM.o`, `NbList-MPI.o`, `EAM-Density.o`, `Migrate.o` and `Swrite.o` are all linked (`Makefile:33,36`).

#### 3.1 SHARE_EAM (`Share-EAM.f90:3`), the only definition
- **What it does.** It is a halo exchange of the EAM host electron density `RhoDen`. For each of the 26 neighbour sub-domains (`neigh3: DO nbb = 1,26`, `Share-EAM.f90:13`), it packs `RhoDen` of the boundary-cell atoms (`:34-54`) and swaps it with blocking `MPI_SEND`/`MPI_RECV` (tag `52+nb`). The send/recv order is chosen by the parity of `nodecheck`: even sends first (`:62-71`, recv at `:66-67`), odd receives first (`:72-81`, **recv at `:74-75`**). It then writes the received densities into the skin atoms in arrival order (`:99-110`). F_EAM needs the neighbours' densities for skin atoms before it can compute embedding forces (`f-eam.f90:8` comment).
- **When / how often.** Once per MD step on every rank: `Main.f90:262` → `Nord5.f90:65` → `Forces.f90:33` → `f-eam.f90:9`. Per call it posts up to 26 recvs. If `nbpid(nb)==mypid` it copies locally instead (`:83-86`). Conditions on the path are KPOT ∈ {4,6,7,8,9,11} (`Forces.f90:27`; production 9) and KBOUND ∉ {2,11} (`Forces.f90:28-33`; production 0). It is **never called during setup**: Forces is first called inside step 1.
  Production: 100,000 calls per rank. In the profiled 2×2×1 run, the mpiP counts give 24 recvs per call per rank (Share-EAM:67 + :75 = 48,000 recvs / 2,000 calls, §4) [INFERENCE: the other 2 of the 26 neighbours are self-copies].
- **Alternative callers (other code paths).** `F_EAM_br` (`F-EAM-br.f90:19`, KBOUND=2) and `F_EAM_br_test` (`F-EAM-br-test.f90:17`, KBOUND=11) are linked (`Makefile:36`) but not taken in production. `F_EAM_b` (`F-EAM-b.f90:14`) is **not linked**: F-EAM-b.o is not in any OBJS list.
- **Empty-rank shape.** A rank with NN1=0 still runs the full 26-neighbour handshake with 1-word messages (just `nb`, `:28`). It blocks at `:75` until its loaded neighbour has finished `NbList_MPI` + `EAM_Density`. This is the largest MPI cost of the code (§4).

#### 3.2 NbList_MPI (`NbList-MPI.f90:1`), the only definition
- **What it does.** It builds the full Verlet neighbour list `NNG(i)`/`NNNG(k,i)` from the link-cell chains `ltop`/`link`. It walks each owned cell (`:14-16`), first over pairs within the same cell (`:33-75`), then over 13 half-shell neighbour cells (`:79-134`). It uses a box pre-check on DX/DY/DZ (`:105-110`) before the r² test against `RList2`. Each found pair is stored on both atoms if they are owned (`:114-121`).
  The skin test at `:29-31` mixes `.and.`/`.or.` without parentheses [INFERENCE: precedence makes it differ from the comment's intent; not a lifecycle issue].
- **When / how often.** Once at setup (`Main.f90:219`, after LINKLIST/SHARE) and **once per step** (`Nord5.f90:45`, unconditional). It is rebuilt every step because `RLIST = RM` (`SetInit.f90:138`; README.md:159-161).
  Production: 1 + 100,000 calls per rank. Nothing reads the setup-time list before step 1 rebuilds it at `Nord5.f90:45` [INFERENCE: WriteInit and SetTTM do not reference NNG/NNNG; the only NNG consumers are force/analysis routines called after Nord5].
- **Cost.** It is the hottest routine (50.5%, §4). On an empty rank it is a no-op loop over empty cells.

#### 3.3 EAM_Density (`EAM-Density.f90:3`), the only definition
- **What it does.** It computes the EAM host electron density at each owned atom, `RhoDen(I) = Σ_j f(r_ij)`. It loops over the neighbour list (`:10-55`), linearly interpolates the tabulated density function `DFT` (`:36-42`), and skips pairs beyond `RM(IJ)` (`:27`).
  It STOPs if NNG>MAXNNB (`:11-15`), if two atoms are closer than `RM/NT` (`:29-34`), or if ρ exceeds `RhoM` (`:47-53`). Only owned atoms get a value (`1:NN1`, `:8`); skin values come from SHARE_EAM.
- **When / how often.** Once per step, just before SHARE_EAM: `f-eam.f90:7` (same path and conditions as 3.1). Production: 100,000 calls per rank.
- **Other callers.** `F-EAM-br.f90:16` and `F-EAM-br-test.f90:14` (linked, KBOUND 2/11), and `F-EAM-b.f90:11` (not linked).

#### 3.4 MIGRATE (`Migrate.f90:3`), the only definition
- **What it does.** It moves atoms between sub-domains. For each of the 26 neighbours (`neigh1`, `:28`) it packs the atoms in the skin cells. That is 21 doubles per atom: position+image shift, Q1–Q5 Nordsieck derivatives, KTYPE, KHIST, IDG (`:62-82`). It marks their slots empty. Atoms leaving through a free boundary are dropped, not sent (`leave`, `:53-55`).
  It then does a blocking SEND/RECV with tag `nb` (`:107-133`), inserts the arrivals into holes or at NN1+1 and into link cells (`:137-187`), and compacts the arrays (`:200-286`). NN1 changes here, which is why `Nord5.f90:43` recomputes NN13.
- **When / how often.** Once per step, unconditionally: `Main.f90:262` → `Nord5.f90:42`. It runs right after the predictor moves atoms and LINKLIST rebins them, and is not called during setup (FIRSTLIST distributes atoms initially). Production: 100,000 calls per rank.
- **Cost.** It is negligible in CPU (gprof 0.01%). On empty ranks its recv at `Migrate.f90:121` waits about 0.6 s per 500 steps (§4).

#### 3.5 Swrite (`Swrite.f90:5`), linked. **Duplicate:** `Swrite-02.f90:5` also defines `Subroutine Swrite()`, but Swrite-02.o is not in OBJS, so the linked one is `Swrite.f90`
- **What it does.** It writes a per-rank LAMMPS/OVITO dump snapshot. It converts velocities and energies to physical units (`:46-90`), computes per-atom kinetic+virial stress `StrX/Y/Z` and temperature, and writes `data/Step-<ISTEP>.<rank>.dump` (`:115-147`, header on rank 0 only, `:129-140`). Rank 0 then shells out `mv` (`:149-152`, `wait=.false.`), `MPI_BARRIER` (`:154`), `cat … >> Step-N.dump` and `rm` (`:168-175`). Units are converted back at `:158-160`.
- **When / how often.** It runs when `MOD(ISTEP,NWRITE)==0 .OR. ISTEP==1` (`Main.f90:359`) ∧ `LGOT≠2` (`Else`, `:371`) ∧ `NWriteType==2` (`SELECT CASE`, `:374`/`:377`), from `Main.f90:378`. Production (NWRITE=1000, WriteType=2, restart): steps 25000, 26000, …, 124000, i.e. **100 calls**. `ISTEP==1` never fires.
  Observed: `std_err.22414901:1-19` shows `cat: data/Step-25000.dump: input file is output file` through `Step-37000`, one per Swrite call. This is itself a bug: the `cat` glob `Step-N*.dump` (`:169`) matches its own output file, plus the async `mv` race at `:151`.
- **Profiling.** There is **no measurement for Swrite**. The local profiling used `WriteType=1` (README.md:32), which selects `SwriteOne` (`Main.f90:376`) instead.

#### 3.6 (context) SHOCK_LOAD (`Loading.f90:434`; `Shock.f90:2` defines a different routine, `Shock`)
- It sets `Q1D(3,i) = Vel/100*DELTA` with Vel = 1000 m/s hard-coded, for KHIST=1000 piston atoms (`Loading.f90:446-455`). It runs every step when `ISTEP>1 ∧ KDEF=10 ∧ ISTEP≤NDEP` (`Main.f90:415,444-445`). Production: ISTEP 24001..100000 is 76,000 calls. **ISTEP 100001..124000 runs with no piston drive** [INFERENCE: NDEP is compared with the absolute ISTEP, which includes the iStep0=24000 offset].

#### 3.7 Extra target: SwriteRVE (`SwriteRVE.f90:1`). Its lifecycle shape is "same procedure, two sibling paths in the same step"
Why add it: the five fixed targets each have exactly one live path in production. SwriteRVE is reached from two call sites in the same iteration whose guards overlap:
- `Main.f90:352`: `(MOD(ISTEP,1000)==0 .OR. ISTEP==1) .AND. LRVE==1` ∧ `LGOT==0`
- `Main.f90:388`: `MOD(ISTEP,NWRITE)==0 .OR. ISTEP==1` ∧ `LGOT≠2` ∧ `LRVE==1`

With NWRITE=1000, both fire at every 1000th step, so SwriteRVE runs **twice per output step** and writes the same `RVE-Step-<ISTEP>.*` files twice (`SwriteRVE.f90:202-208`) [INFERENCE: the second call overwrites the first]. It calls `Symmetry` (`SwriteRVE.f90:36`, centro-symmetry, which needs NNG) and has barriers at `:181,257,270`. Line `:310` is a barrier per the archived mpiP callsite list.
The measurement confirms the doubling: gprof shows `swriterve_` called 8 times = 4 ranks × 2 at ISTEP=1 in a 500-step run. mpiP shows the separate callsite stacks `SwriteRVE.f90:310 ← Main.f90:355` and `SwriteRVE.f90:310 ← Main.f90:388` [INFERENCE: mpiP's "355" is the `:352` call; the -O2 return-address line skews, README.md:141-142]. In production, `std_err.22414901:10-16` shows mv/cat/rm failures for `RVE-Step-32000`, consistent with the duplicate call racing on the same file names [INFERENCE].
UI implication: the merged tree should show two leaves under the same `IF` frequency, i.e. "×2 per 1000 steps".

#### Frequency summary (production, per rank)

| Target | Path (top-down) | Guard | Calls in the full 100k-step run |
|---|---|---|---|
| NbList_MPI | MD → `Main.f90:219` | setup, always | 1 |
| NbList_MPI | MD → main_loop `Main.f90:258` → Nord5 `:262` → `Nord5.f90:45` | every step | 100,000 |
| MIGRATE | MD → main_loop → Nord5 → `Nord5.f90:42` | every step | 100,000 |
| EAM_Density | … → Nord5 → Forces `Nord5.f90:65` → `Forces.f90:33` [KPOT∈{4,6..9,11} ∧ KBOUND=0] → F_EAM → `f-eam.f90:7` | every step | 100,000 |
| SHARE_EAM | same as above → `f-eam.f90:9` | every step, 26 neighbour exchanges each | 100,000 |
| Swrite | MD → main_loop → `Main.f90:359` [MOD(ISTEP,NWRITE)=0 ∨ ISTEP=1] → `:371` [LGOT≠2] → `:374/377` [NWriteType=2] → `:378` | every 1000 steps | 100 (13 observed before cancel) |
| SwriteRVE | `Main.f90:350-352` and `Main.f90:359-388` | every 1000 steps, twice | 200 |
| Shock_Load | `Main.f90:415` [ISTEP>1 ∧ KDEF≠0] → `:444` CASE(10) → `:445` [ISTEP≤NDEP] | steps 24001..100000 | 76,000 |

### 4. Profiling overlay numbers

#### 4.1 Sources
- **README.md** (`profiling/README.md`) is the curated summary. Its line numbers are cited below.
- **Archived raw output.** The raw gmon/mpiP files were in `/tmp/qcgd-prof`, `/tmp/qcgd-prof-z` and `/tmp/qcgd-short` and **no longer exist**. Their tool outputs survive in the omp session archive, session `01a2103e-0e33-744a-9dcf-54c9e807b766` (project `~/.config/kitty`, 2026-11-25 UTC), cited by tool call id:
  - gprof flat profile: `toolu_01Nq8Hs5hnh9A5NwuMjvLi5e` (01:43:51Z)
  - gprof call graph + line profile: `toolu_01RgMr1zuLXEo9bF6z2PkCrA` (01:43:56Z)
  - interposer per-rank/per-site tables for case A and case B: `toolu_01JJjDnnK1GJitAZLtVmiC3d` (01:58:31Z)
  - mpiP case-B 500-step report (ASLR-split sites): `toolu_01HfXYxVqJoAUBDkLNXzcfnp` (02:08:23Z)
  - mpiP case-B short run with ASLR off and -k 3 stacks: `toolu_01FkoL289VJDD7LaD78ah1ZZ` (02:11:10Z), plus subagent reads of `/tmp/qcgd-short/pie.exe.4.44498.1.mpiP`
- **Test case** (README.md:146-148): 110,592-atom fcc Cu slab, KPOT=9, KDEF=10, z free, LGOT=0, KFLAG=2, 500 steps, 4 ranks, gfortran -O2 -pg (README.md:39), Open MPI 5.0.10 (README.md:16).
  Case **A** is the balanced 2×2×1 grid (README.md:150). Case **B** is 2×1×2 with the slab in the lower z half, so ranks 2 and 3 are empty (README.md:165-166). Production has the same imbalance for 100 of its 200 ranks (README.md:166, `log.out:83-283`).
- All gprof call counts are **summed over 4 ranks** (`gprof -s` merge, README.md:123). Per rank, divide by 4.

#### 4.2 gprof flat profile, case A, 4 ranks merged (archive `toolu_01Nq8Hs5…`)

| Function | self % | self s | calls (4 ranks) | self ms/call | total ms/call | Interpretation |
|---|---|---|---|---|---|---|
| `nblist_mpi_` | **50.50** | 177.96 | 2004 | 88.80 | 88.80 | 4×(1 setup + 500 steps) |
| `f_eam_` | **39.55** | 139.34 | 2000 | 69.67 | 83.11 | 4×500 |
| `eam_density_` | **7.56** | 26.65 | 2000 | 13.33 | 13.33 | 4×500 |
| `nord5_` | 0.83 | 2.93 | 2000 | 1.47 | 174.34 | per-step total ≈ 174 ms |
| `ef1_eam_lammps_` | 0.64 | 2.24 | 4 | 560.02 | 560.02 | setup, once per rank |
| `share_` | 0.25 | 0.88 | 2004 | 0.44 | 0.44 | setup + every step |
| `forces_` | 0.21 | 0.74 | 2000 | 0.37 | 83.48 | |
| `symmetry_` | 0.11 | 0.37 | 8 | 46.25 | 46.64 | via SwriteRVE |
| `swriterve_` | 0.09 | 0.30 | **8** | 37.50 | 85.39 | 2 per rank at ISTEP=1 (two call sites) |
| `linklist_` | 0.08 | 0.28 | 2004 | 0.14 | 0.14 | |
| `swriteone_` | 0.07 | 0.24 | 4 | 60.00 | 60.00 | WriteType=1 stand-in for Swrite |
| `share_eam_` | 0.07 | 0.23 | 2000 | 0.12 | 0.12 | CPU only; MPI wait is invisible to gprof (README.md:3-5) |
| `writeendone_` | 0.01 | 0.05 | 4 | 12.50 | 12.50 | last step |
| `pressure_` | 0.01 | 0.03 | 44 | 0.68 | 0.68 | |
| `migrate_` | 0.01 | 0.02 | 2000 | 0.01 | 0.01 | |
| `shock_load_` | 0.01 | 0.02 | **1996** | 0.01 | 0.01 | 4×499 (ISTEP>1) |
| `temper_` | 0.01 | 0.02 | 52 | | | |
| `vel_` | 0.01 | 0.02 | 1 | | | KFLAG=2, rank 0 |
| `collect_` | 0.00 | 0.00 | 44 | 0.00 | 1.07 | 4×11 (ISTEP=1 + 10×NEPRT) |

README.md:152-157 rounds these to nblist_mpi 50.5%, f_eam 39.6%, eam_density 7.6%, everything else <1%.
Per-rank self seconds are nearly identical across ranks: nblist 44.28–44.68 s, f_eam 34.30–35.48 s, eam_density 6.39–6.80 s.

#### 4.3 gprof call graph edges (caller → callee, calls/total; archive `toolu_01RgMr1z…`)
```
[2] 99.0%  nord5_  2.93 self  345.74 children  2000 calls
      nblist_mpi_   2000/2004   (177.60 s)
      forces_       2000/2000   (0.74 self + 166.23 children)
      share_        2000/2004
      linklist_     2000/2004
      migrate_      2000/2000
[3] 50.5%  nblist_mpi_  177.96 self  2004 calls
[4] 47.4%  forces_  0.74 self  166.23 children  2000 calls
      f_eam_        2000/2000   (139.34 self + 26.88 children)
```
Edges derived from the totals above [INFERENCE]:
- `MAIN__ → nblist_mpi_`, `→ share_` and `→ linklist_` are each 4/2004, from setup at `Main.f90:219/216/193`.
- `f_eam_ → eam_density_` is 2000/2000 (26.65 s) and `f_eam_ → share_eam_` is 2000/2000 (0.23 s). They sum to f_eam's 26.88 s of children.

Overlay per step and per rank: Nord5 is 174 ms, of which NbList 88.8 ms, F_EAM own work 69.7 ms, EAM_Density 13.3 ms, Share 0.44 ms, LinkList 0.14 ms, SHARE_EAM CPU 0.12 ms, MIGRATE 0.01 ms. That is for about 27.6k atoms per rank (110,592/4) [INFERENCE].

#### 4.4 Hot lines (gprof -l, case A, archive `toolu_01RgMr1z…`)
| Line | % | s |
|---|---|---|
| `NbList-MPI.f90:106` | 9.56 | 33.68 |
| `NbList-MPI.f90:128` | 7.85 | 27.65 |
| `f-eam.f90:66` | 4.57 + 4.50 (two addresses) | 31.93 |
| `f-eam.f90:63` | 4.30 | 15.15 |
| `NbList-MPI.f90:94` | 4.25 | 14.98 |
| `NbList-MPI.f90:107` | 4.14 | 14.58 |
| `f-eam.f90:31` | 3.95 | 13.92 |
| `NbList-MPI.f90:109` | 2.80 | 9.85 |
| `NbList-MPI.f90:101` | 2.51 + 2.10 | 16.25 |
| `f-eam.f90:76` | 2.25 | 7.94 |
| `NbList-MPI.f90:120` | 2.06 | 7.25 |
| `NbList-MPI.f90:105` | 1.89 | 6.65 |
| `EAM-Density.f90:42` | 1.78 + 1.45 | 11.36 |
| `f-eam.f90:90` | 1.53 | 5.38 |

README.md:162-163 quotes `NbList-MPI.f90:106` 9.8%, `f-eam.f90:66` 9.1% (rows for the same line summed), and `NbList-MPI.f90:128` 7.8%. Per-line numbers smear under -O2 (README.md:141-142).

#### 4.5 MPI per rank (README.md:165-175 and archive)

README.md:168-171:

| Rank | Total | Computation (gprof) | MPI | Main MPI site |
|---|---|---|---|---|
| 0, 1 (have atoms) | 155 s | 150 s | 0.9–3.9 s | |
| 2, 3 (empty) | 155 s | 0.7 s | 153.8 s | `MPI_Recv` at `Share-EAM.f90:75` (90 s); `MPI_Barrier` at `Main.f90:263` (60 s) |

- README.md:173-174: the balanced 2×2×1 run took 92.7 s, so the empty ranks made the same 4 cores **1.7× slower**.
- README.md:174-175: the stack is `share_eam_ ← f_eam_ (f-eam.f90:9) ← forces_ (Forces.f90:33)`.
- README.md:6-7: gprof + mpiP time comes to 97–100% of wall time on each rank.

**Case B, interposer per-site per-rank** (archive `toolu_01JJjDnn…`, 500 steps; wall 155.0 s per rank):

| Site | Calls (4 ranks) | r0 | r1 | r2 | r3 |
|---|---|---|---|---|---|
| `MPI_Recv Share-EAM.f90:75` (share_eam) | 24000 | 0.0 | 0.0 | **90.1 s** | **90.1 s** |
| `MPI_Barrier Main.f90:263` | 2000 | 0.3 | 0.3 | **59.6 s** | **59.6 s** |
| `MPI_Recv Migrate.f90:121` (migrate) | 24000 | 0.0 | 0.0 | 0.6 | 0.6 |
| `MPI_Barrier SwriteRVE.f90:310` | 8 | 0.0 | 1.2 | 1.2 | 1.2 |
| `MPI_Barrier SwriteRVE.f90:270` | 8 | 0.0 | 0.6 | 0.6 | 0.6 |
| `MPI_Barrier WriteEndOne.f90:267` | 4 | 0.0 | 0.5 | 0.5 | 0.5 |
| `MPI_Bcast Bcast-Pos.f90:9` | 4 | 0.0 | 0.3 | 0.3 | 0.3 |

Rank totals: MPI r0 0.9 s, r1 3.9 s, r2 153.8 s (Recv 90.8, Barrier 62.6), r3 153.8 s. gprof sampled 150.2 s / 150.1 s on ranks 0/1 (nblist 76.7, f_eam 58.2) and 0.7 s on the empty ranks.

**Case B, mpiP 500 steps** (archive `toolu_01HfXYxV…`): AppTime 154 s per rank. MPI%: r0 0.64, r1 2.67, **r2 99.44, r3 98.99**, overall 50.43%.
The top sites were Recv 8.96e4 ms (count 12000) and Recv 8.96e4 ms (count 9000), which are Share-EAM:75 split per rank by ASLR (README.md:85-88), followed by Barrier 5.9e4 ms ×2 (500 calls each, Main.f90:263).
12000/500 = **24 recvs/step** on one empty rank and 9000/500 = 18 on the other.

**Case B short run, mpiP with ASLR off and `-k 3`** (archive `toolu_01FkoL28…` + `pie.exe.4.44498.1.mpiP`; 30 steps, AppTime 11.7 s):
- MPI%: r0 0.60, r1 23.02, r2 94.84, r3 94.83.
- Site 90 = `Share-EAM.f90:75 ← f-eam.f90:9 ← Forces.f90:33`, Recv, per rank:

  | Rank | Count | Max ms | Mean ms | App% |
  |---|---|---|---|---|
  | r0 | (no calls) | | | |
  | r1 | 180 (6/step) | 0.0535 | 0.0181 | 0.03 |
  | r2 | 540 (18/step) | 173 | 9.43 | **43.49** |
  | r3 | 720 (24/step) | 175 | 7.07 | **43.50** |

  Aggregate: 1.02e4 ms, 21.75% App, 40.79% MPI, COV 0.87.
- Site 1 = `Main.f90:263` Barrier: 30 calls per rank. Mean 0.278 / 0.664 / **102 / 102** ms on r0–r3; App% 26.24 on ranks 2 and 3.
- Site 38 = `Share-EAM.f90:67` Recv (even-parity branch): 1440 calls total, 53.4 ms aggregate. Site 89 = `Migrate.f90:121` Recv: r2 0.49%, r3 0.50% App, aggregate 117 ms. Site 25 = `Migrate.f90:113` Recv: 27.3 ms aggregate.
- Share-EAM sends: site 72 = `:64` and site 83 = `:81`, each 1440 sends, about 4.44e6 bytes, mean 3.09e3 bytes. Migrate sends: site 57 = `:110` and site 86 = `:127`, each 1440 sends, mean about 155 bytes. Share (positions) sends at `Share.f90:74/91`: 1440 each, mean 1.54e4 bytes.

**Case A (balanced), interposer** (archive `toolu_01JJjDnn…`): wall 92.7 s; MPI r0 2.3, r1 4.8, r2 3.6, r3 4.2 s.

| Site | Total | Calls | r0 | r1 | r2 | r3 |
|---|---|---|---|---|---|---|
| `SwriteRVE.f90:310` Barrier | 3.7 s | 8 | | | | |
| `Main.f90:263` Barrier | 3.1 s | 2000 | 1.3 | 1.1 | 0.2 | 0.5 |
| `Share-EAM.f90:75` Recv | 1.0 s | 24000 | 0.0 | 0.5 | 0.0 | 0.5 |
| `Share-EAM.f90:67` Recv | 0.8 s | 24000 | 0.6 | 0.0 | 0.1 | 0.0 |

The two Share-EAM recv sites together make 48,000 recvs / 2,000 SHARE_EAM calls, which is **24 per call per rank**. Which line a rank waits on is fixed by its `nodecheck` parity (`Share-EAM.f90:62`).

#### 4.6 Why the empty-rank split is 90 s : 60 s [INFERENCE, consistent with the numbers]
An empty rank reaches `Share-EAM.f90:75` almost at once, then blocks until its loaded neighbour has finished `NbList_MPI` + `EAM_Density` (50.5% + 7.6% = 58.1% of compute). After the exchange, the loaded rank runs the `F_EAM` force loop (39.6%) while the empty rank waits at `Main.f90:263`.
58.1 : 39.6 = 0.595 of the waiting, versus the measured 90.1 / (90.1+59.6) = 0.602.
So on empty ranks the UI can label SHARE_EAM's recv as "waiting for neighbours' NbList+EAM_Density" and the Main:263 barrier as "waiting for neighbours' F_EAM".

#### 4.7 Gaps
- No Swrite numbers. The profile used WriteType=1 → SwriteOne (README.md:32).
- No call-graph data for production (ifx `-p` + GNU gprof is untested, README.md:48-49).
- Production speed is only the derived ≈11.7 s/step (§0).
- The README's call-graph claims are limited to "Nord5 calls NbList_MPI on every step" (README.md:159). All call counts above come from the archived raw output, not the README.
