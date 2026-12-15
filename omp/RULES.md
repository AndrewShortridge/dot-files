---
# RULES.md: omp layer 5, the user's standing rules for every task. omp loads
# ~/.omp/agent/RULES.md as the sticky always-apply rule "RULES" into every
# session's system prompt, subagents included; frontmatter (these comments) is
# stripped first. Keep it to rules that hold for nearly every coding task:
# conditional principles are on-demand rules in rules/ (layer 6), unambiguous
# violations are TTSR rules in rules/ (layer 4). Install: link.sh.
# Check: ask a session for `rule://RULES`.
---
## Checking

- Fix the cause, never suppress it. A suppression is the last resort for a proven false positive: it silences exactly one named diagnostic (`# type: ignore[code]`, `# noqa: CODE`, `// eslint-disable-next-line rule -- why`, `#[expect(clippy::lint, reason = "why")]`, `# shellcheck disable=SCxxxx`, `// NOLINT(check)`), on the smallest scope, with a reason, in the self-policing form that warns when it goes stale where one exists (`#[expect(...)]`, `// @ts-expect-error -- why`). Package-wide lint levels live in the project's config (`Cargo.toml [lints]`, `pyproject.toml`), never inline.
- The project's own config wins over user-level defaults: pyproject.toml/ruff.toml, rustfmt.toml, .clang-tidy, eslint.config.*, selene.toml/.luacheckrc, .editorconfig. Never edit a project's config to silence a check.
- Call tools by their pinned absolute paths (`~/.local/share/nvim/mason/bin/...`); `PATH` holds older conda copies of ty and ruff.

## Writing code the strict checks accept

Every tool runs at its strictest measured tier: ty's strict rules, ruff preview + `ANN`, typescript-eslint `strictTypeChecked`, `clippy::pedantic`, clang-tidy's `bugprone/cppcoreguidelines/modernize/misc/performance/readability` families with `-Wall -Wextra`, gfortran `-Wall -Wextra -Wconversion-extra` with fortitude's non-style categories, ShellCheck `enable=all`, lua-language-server with luacheck. A warning is a defect: write code that passes them the first time.

- No implicit dynamic types. Every parameter, return and generic carries its type; an unknown value takes the language's explicit unknown form and is narrowed before use. Python: annotate all signatures, no bare `Any`, `list[int]` not `list`. TS: no `any`, catch values are `unknown`. Fortran: `implicit none (type, external)`. Lua: every name `local` (only `vim` is global).
- Narrow, never assert. No `!` non-null assertions, no cast between unrelated types, no cast to route around a check; prove the type with a test (`isinstance`, `instanceof`, a `match`) or convert explicitly.
- No silent numeric conversion. Write every narrowing or mixed-kind conversion out: Fortran `1.0_dp` and `real(n, dp)`, C/C++ an explicit cast where the value can't change, Rust `try_from` over `as`.
- Never drop an outcome. Await, return, match or explicitly discard every result, promise and error: TS `void promise()`, Rust `Result` and `#[must_use]`, C/C++ checked return values, shell `local x; x=$(cmd)` so the status survives. Throw only real error types, never strings.
- State contracts explicitly. Overrides say so (Python `@override`, C++ `override`); Fortran dummies declare `intent` and functions a `result`; C++ single-argument constructors are `explicit` and unmutated pointees `const`; Rust public fallible or panicking functions document `# Errors` / `# Panics` and quote code in docs with backticks.
- Cover every case. A `match`/`switch`/`case`/`select` handles all variants or has an explicit default arm.
- Bound every repetition. A loop, retry, poll, recursion or delegation chain has a bound a reader can see: a finite input, a count, a depth or a deadline; exceeding it is a typed error naming what ran out. A loop meant to run forever (an event loop, a server) says so and leaves only through its cancellation path.
- Validate once, at the edge. Input from outside the trust boundary (user, file, network, environment, FFI, public API) is checked where it enters, bounded in what it can fill (a fixed buffer, any larger allocation opt-in and capped), and converted to a validated type: one type per unit or coordinate space, "not yet validated" included, with explicit named conversions. Code behind the edge trusts that type and never checks it again.
- Indirection stays enumerable. A callback, dynamic dispatch, reflection or lookup by name has a target set a reader or tool can list; where the set is closed, use an enum and an exhaustive match.
- The code reviewed is the code run. A macro, decorator or code generator produces output a reviewer can inspect (expanded, committed, or regenerated and diffed by a check). Each compile-time or feature flag doubles the configurations: add one only when a runtime value cannot do the job, and test every state it gates.
- Import exactly what you use. No unused imports, no reliance on transitive includes (C/C++ include-what-you-use), Fortran `use mod, only: name`, imports sorted.
- No dead code. Remove unused bindings, parameters, imports and private members, dead stores, unreachable branches, always-true conditions, redundant type members and trailing `return`s.
- Use the modern explicit form over a legacy one that still compiles: ES modules not `require`, `[[ ]]` and `command -v` in bash, Fortran `real(real64)`/`[...]`/`==` not `real*8`/`(/ /)`/`.eq.`/`COMMON`, C++ `modernize-*` forms.
- Keep functions small: cyclomatic complexity ≤ 10 and ≤ 5 parameters (group the rest in a struct or derived type). One statement per line.
- Quote and scope everything: shell expansions are always quoted; each name lives in the smallest scope that uses it and serves one purpose; no shadowing of outer or intrinsic names.
- The formatter owns layout (ruff format, prettier, rustfmt, clang-format LLVM, stylua, shfmt `-i 2 -ci -bn`, fprettify): never hand-format against it. Where a language has none, indent 2 spaces unless the project's config says otherwise, never tabs where the language indents with spaces.
- Put new source where the project's type config reaches (a tsconfig `include`, the Cargo workspace, the Python package): a file outside it gets weaker checking.
- Create and change source files with the edit and write tools (inside eval: `await tool.edit(...)` / `await tool.write(...)`), never with shell redirection or heredocs, `sed -i`, `open(..., "w")` or eval's `write()` helper: only those tools are formatted, rule-checked and diagnosed.

## Design

- Dependencies point down. The core knows nothing of platform or UI: a low layer defines the interface or registry and higher layers register implementations at start-up. Crossing a layer boundary fails the build or the static check.
- Every effect on the outside world (files, network, clock, scheduler, subprocess) goes through an interface that has a deterministic in-memory fake.
- Inject a failure at every error path in tests, at no cost outside them, and assert that nothing leaked.
- A recurring mistake becomes a lint that names its reason and its replacement.
- A comment on a design choice states the reason, the measured gain and the limit it accepts; a workaround says when to delete it.
