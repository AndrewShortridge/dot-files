<!-- RULES.md: omp layer 5, the user's strict-checking principles as standing rules.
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
