<!-- RULES.md: omp layer 5, the user's strict-checking and architecture principles as standing rules.
     omp loads ~/.omp/agent/RULES.md as the sticky always-apply rule "RULES" into every
     session's system prompt. Install: omp/link.sh. Check: `omp ttsr list` does not list it;
     ask a session for `rule://RULES`. -->

## Strict checking: the user's principles

- One job per tool. Python: ty checks types, ruff lints and formats, basedpyright reports only what those two lack. Never report the same diagnostic from two tools: switch the overlap off at its source, or filter it (`~/.config/helix/servers/lsp-diagnostic-filter.py`). When each of two checks also catches cases the other misses, keep both and drop only the coincident report (same code pair, same position).
- A false "clean" is worse than noise. Never trade a check's coverage for speed or quiet; a tool that cannot check a file says so instead of reporting nothing.
- Fix the cause, never suppress it. A suppression is the last resort for a proven false positive and always names its code: `# type: ignore[code]`, `# noqa: CODE`, `// eslint-disable-next-line rule -- why`, `#[expect(clippy::lint, reason = "why")]`, `# shellcheck disable=SCxxxx`, `// NOLINT(check)`. No bare or blanket forms.
- Strict by default, measured. Before adding a lint rule, flag or checker, run it on real code and report how many diagnostics it produces; add it only with that number.
- The project's own config wins over user-level defaults: pyproject.toml/ruff.toml, rustfmt.toml, .clang-tidy, eslint.config.*, selene.toml/.luacheckrc, .editorconfig. Never edit a project's config to silence a check.
- Indent with 2 spaces everywhere unless the project's config says otherwise. Never tabs where the language indents with spaces.
- Fortran: lowercase keywords (fortitude S233); format with fprettify `-i 2 --case 1 1 1 1`.
- `~/.config/helix/languages.toml` is the single source of truth for language servers, formatters and their flags. Change tools there first; Neovim mirrors it (its spec fails on drift) and the omp LSP config is generated from it. Never hand-edit a generated mirror.
- Call tools by their pinned absolute paths (`~/.local/share/nvim/mason/bin/...`); `PATH` holds older conda copies of ty and ruff.
- A file you edited may be reformatted right after the edit (the format hook says so): re-read it before editing it again.

## Writing code the strict checks accept

Every tool runs at its strictest measured tier: ty's strict rules, ruff preview + `ANN`, typescript-eslint `strictTypeChecked`, `clippy::pedantic`, clang-tidy's `bugprone/cppcoreguidelines/modernize/misc/performance/readability` families with `-Wall -Wextra`, gfortran `-Wall -Wextra -Wconversion-extra` with fortitude's non-style categories, ShellCheck `enable=all`, lua-language-server with luacheck. A warning is a defect: write code that passes them the first time.

- No implicit dynamic types. Every parameter, return and generic carries its type; an unknown value takes the language's explicit unknown form and is narrowed before use. Python: annotate all signatures, no bare `Any`, `list[int]` not `list`. TS: no `any`, catch values are `unknown`. Fortran: `implicit none (type, external)`. Lua: every name `local` (only `vim` is global).
- Narrow, never assert. No `!` non-null assertions, no cast between unrelated types, no cast to route around a check; prove the type with a test (`isinstance`, `instanceof`, a `match`) or convert explicitly.
- No silent numeric conversion. Write every narrowing or mixed-kind conversion out: Fortran `1.0_dp` and `real(n, dp)`, C/C++ an explicit cast where the value can't change, Rust `try_from` over `as`.
- Never drop an outcome. Await, return, match or explicitly discard every result, promise and error: TS `void promise()`, Rust `Result` and `#[must_use]`, C/C++ checked return values, shell `local x; x=$(cmd)` so the status survives. Throw only real error types, never strings.
- State contracts explicitly. Overrides say so (Python `@override`, C++ `override`); Fortran dummies declare `intent` and functions a `result`; C++ single-argument constructors are `explicit` and unmutated pointees `const`; Rust public fallible or panicking functions document `# Errors` / `# Panics` and quote code in docs with backticks.
- Cover every case. A `match`/`switch`/`case`/`select` handles all variants or has an explicit default arm.
- Import exactly what you use. No unused imports, no reliance on transitive includes (C/C++ include-what-you-use), Fortran `use mod, only: name`, imports sorted.
- No dead code. Remove unused bindings, parameters, imports and private members, dead stores, unreachable branches, always-true conditions, redundant type members and trailing `return`s.
- Use the modern explicit form over a legacy one that still compiles: ES modules not `require`, `[[ ]]` and `command -v` in bash, Fortran `real(real64)`/`[...]`/`==` not `real*8`/`(/ /)`/`.eq.`/`COMMON`, C++ `modernize-*` forms.
- Keep functions small: cyclomatic complexity ≤ 10 and ≤ 5 parameters (group the rest in a struct or derived type). One statement per line.
- Quote and scope everything: shell expansions are always quoted; no shadowing of outer or intrinsic names.
- A suppression silences exactly one named diagnostic, never a group, category, range or `all`, on the smallest scope, with a reason; prefer the self-policing form that warns when it goes stale (`#[expect(lint, reason = "…")]`, `// @ts-expect-error -- why`). Package-wide lint levels live in the project's config (`Cargo.toml [lints]`, `pyproject.toml`), never sprinkled inline.
- The formatter owns layout (ruff format, prettier, rustfmt, clang-format LLVM, stylua, shfmt `-i 2 -ci -bn`, fprettify): never hand-format against it.
- Put new source where the project's type config reaches (a tsconfig `include`, the Cargo workspace, the Python package): a file outside it gets weaker checking.

## Architecture: principles learned from Ghostty and Zed

Learned from how Ghostty builds fast primitives and how Zed lets many native components share state without slowing each other, and stated so that they hold in any language: use the language's own means (an array and indices where there are no pointers, a frozen value where there is no ownership, a module boundary and a check where the compiler enforces no layer). They apply to code on a hot path and to state that several components or threads share; elsewhere write the plain form. An optimisation goes in with its measurement, as a lint does above.

### Data design

- Lay data out for how it is used. A primitive's state is one contiguous block whose internal references are indices into it, not links to separately allocated objects: copying, moving, saving or pooling it is one bulk operation with nothing to fix up.
- Make the empty state free: the default (zeroed, unset) value of every field is valid and means "empty", so creating or clearing writes nothing.
- Keep the record every operation touches small and fixed-size. Rare or large attributes live in a shared side table behind a small id, and the default's id is reserved so the common case does no lookup.
- A summary flag that lets a slow path be skipped may be wrongly set, never wrongly clear, and every writer maintains it.
- Fixed capacity in the primitive, growth and policy in its owner. The inner loop allocates nothing: running out is a typed error naming the resource, and the owner answers it by rebuilding at a size taken from measured use. One standard size lets blocks be pooled and reused. The primitive takes its memory and limits as arguments and decides nothing about when to grow, evict or compress.
- Bound everything untrusted input can fill: a fixed buffer, with any larger allocation opt-in and capped.
- Share read-mostly state as an immutable snapshot. A new version reuses the unchanged parts of the old one, so taking a snapshot costs O(1) and an edit copies only the path it touches. Give another thread or component a snapshot, not a lock.
- Index for the questions asked. Store with each group of items a summary of what queries need (counts, extents, latest version), so a lookup or a conversion is one descent, whole groups are skipped, and "what changed since version V" costs the changes, not the whole.
- One type per coordinate space or unit, "not yet validated" included; conversions are explicit, named functions.
- Never keep a raw position or reference into a structure across its edits. Keep a stable identity resolved when it is needed, a reference the owner updates, or one stamped with a generation that exposes reuse.

### Hot paths

- One general path defines the behaviour. Fast paths serve the inputs that dominate real data, the general path stays as the reference, and differential tests and fuzzing prove the two equal.
- Cross a boundary with a batch, not an element: the per-call cost is paid once and the callee hoists its checks out of the loop.
- Decide ahead of time what can be decided ahead of time. Choose the platform, backend or optional capability at build or start-up, not per call, so an unused option costs nothing. Indirection (an interface, a callback, a lookup by name) is for cold seams and test fakes.
- Turn decisions into lookup tables computed ahead of time, and keep rare-case code out of the body of the common path. Tune by hand (hints, inlining, vectorising) only where a profile shows the need.
- Work is proportional to what changed and what is visible. Track change coarse to fine and let the coarsest mark decide; skip a stage whose input did not change or whose transform is the identity; process only the visible range; produce no output when nothing changed or nothing is shown.
- Express a change as a sorted, non-overlapping list of invalidated ranges. Build derived views as a chain of stages, each taking the new state and ranges of the stage below and returning its own, recomputing only those ranges. A consumer pulls the accumulated change when it needs it; it is not called per edit.
- A cache is bounded by construction (a fixed size with eviction, or "what the last pass used") and keyed by content, not position; a failure is cached too. Publish change as an increasing version number that each consumer compares with the last one it saw.
- Objects that live for one frame, request or batch are allocated together and released together. Keep two generations of per-pass state and swap them, so buffers are reused and an unchanged part carries its previous output over.

### Shared state, threads and messages

- One owner holds all mutable state; everything else holds handles that resolve only through it, so there are no per-object locks and no ownership cycles. Callbacks and asynchronous continuations hold weak handles and treat a vanished target as a normal outcome.
- Queue side effects (notifications, events, releases) and deliver them when the outermost update ends, duplicates merged. No observer runs while its emitter is being updated, and a re-entrant update fails loudly.
- A registration or a background task is a value its holder owns: letting go of it cancels it, and keeping it running past its holder is an explicit act. Superseded work is cancelled, and a late result is checked against the version it was computed for.
- The interactive thread does no blocking IO and no heavy computation: compute elsewhere against a snapshot, apply the result in one update, reconcile by version. Where the result is wanted now, wait a small fixed budget (about a millisecond), show an approximation, then replace it. Release large structures off that thread too.
- Hold a shared lock only to copy what changed into memory the consumer owns, and derive after releasing it. The consumer keeps its own copy and updates it in place; it does not clone afresh on every pass.
- Threads talk through bounded queues whose wake-up belongs to the consumer's event loop. A message is small and fixed-size, its size pinned by a test; a large payload says whether it is inline, borrowed or owned, and who releases a message never processed.
- Decide what a full queue does: never wait while holding a lock the consumer needs, and bound the receiving side so a fast sender feels backpressure. One ordered channel per destination.
- Wake once per batch, drain everything ready, refresh once per drain; merge bursts with a timer.
- Each thread gets its own derived copy of the configuration, never a shared reference. Settings are parsed into typed values once per change and read as a plain lookup; an observer compares old and new before it reacts.
- Register cheap descriptors at start-up, load the heavy thing on first use, and share one in-flight load per key. Share an expensive resource through a reference-counted set keyed by its configuration, and change configuration by swapping instances, never by mutating the shared one.

### Boundaries and layering

- Dependencies point down. The core knows nothing of platform or UI: a low layer defines the interface or registry and higher layers register implementations at start-up. What the core requires of its host is a direct call, so a missing one fails the build or the static check; what is optional goes through one message type whose handler answers "handled" or not.
- One store per concern, with where it runs (local, remote) a variant inside it and one API outside; one typed message protocol and one handler registry for every transport.
- Every effect on the outside world (files, network, clock, scheduler, subprocess) goes through an interface that has a deterministic in-memory fake.
- A library's public interface is a thin shell over the same core the application uses: opaque handles, memory management supplied by the caller, result codes, no required dependency. It changes only by adding; records carry their size or version and the zero value means default; a test or the build checks that it matches the internal types.
- One typed definition is the source of truth, and the command-line interface, help, documentation and completions are generated from it.
- Make crossing a layer boundary a failure of the build or the static check, and charge a slow feature only to those who switch it on.
- Untrusted extensions run isolated on their own task, are called through a queue and made to yield on a timer; an old interface version is a thin adapter onto the newest.

### Keeping it true

- Invariants are an executable checker: on in debug and test runs, absent from release, pausable around a multi-step edit. An "impossible" state stops the program in development and is logged in release.
- Test data structures and concurrency with random operations against a naive reference model, from a printed seed, under a deterministic scheduler, with capacities shrunk so boundary paths (split, merge, overflow) run on tiny inputs.
- Inject a failure at every error path in tests, at no cost outside them, and assert that nothing leaked.
- Benchmark a primitive alone and inside its pipeline, on an optimised build, with fixed-seed input generated before the timed region. Count instructions, allocations and interactive-thread time, not wall time alone: work moved to another thread is not work removed. Write the numbers into the comment or commit. Instrumentation costs nothing when off.
- A recurring performance or threading mistake becomes a lint that names its reason and its replacement.
- A comment on a design choice states the reason, the measured gain and the limit it accepts; a workaround says when to delete it.
