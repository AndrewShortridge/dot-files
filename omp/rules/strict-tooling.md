---
# strict-tooling: on-demand rule (layer 6). A rulebook rule: the model sees its
# name and description every turn and reads the body through
# rule://strict-tooling when the work matches. Moved out of RULES.md: these
# govern building and configuring checkers, not ordinary code edits.
description: Principles for building or configuring checkers, linters, language servers, formatters and TTSR rules. Read before changing lint/LSP/formatter config, languages.toml, lsp.json or a rule file, or writing a checker.
---
- One job per tool. Python: ty checks types, ruff lints and formats, basedpyright reports only what those two lack. Never report the same diagnostic from two tools: switch the overlap off at its source, or filter it (`~/.config/helix/servers/lsp-diagnostic-filter.py`). When each of two checks also catches cases the other misses, keep both and drop only the coincident report (same code pair, same position).
- A false "clean" is worse than noise. Never trade a check's coverage for speed or quiet; a tool that cannot check a file says so instead of reporting nothing.
- Strict by default, measured. Before adding a lint rule, flag, checker or TTSR rule, run it on real code (`omp ttsr scan -r <rule> <dir>` for a rule) and report how many diagnostics it produces; add it only with that number.
- `~/.config/helix/languages.toml` is the single source of truth for language servers, formatters and their flags. Change tools there first; Neovim mirrors it (its spec fails on drift) and the omp LSP config is generated from it (`gen-lsp.py`). Never hand-edit a generated mirror.
