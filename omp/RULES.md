<!-- RULES.md: omp layer 5, the user's strict-checking principles as standing rules.
     omp loads ~/.omp/agent/RULES.md as the sticky always-apply rule "RULES" into every
     session's system prompt. Install: omp/link.sh. Check: `omp ttsr list` does not list it;
     ask a session for `rule://RULES`. -->

## Strict checking: the user's principles

- One job per tool. Python: ty checks types, ruff lints and formats, basedpyright reports only what those two lack. Never report the same diagnostic from two tools: switch the overlap off at its source, or filter it (`~/.config/helix/servers/lsp-diagnostic-filter.py`).
- Fix the cause, never suppress it. A suppression is the last resort for a proven false positive and always names its code: `# type: ignore[code]`, `# noqa: CODE`, `// eslint-disable-next-line rule -- why`, `#[expect(clippy::lint, reason = "why")]`, `# shellcheck disable=SCxxxx`, `// NOLINT(check)`. No bare or blanket forms.
- Strict by default, measured. Before adding a lint rule, flag or checker, run it on real code and report how many diagnostics it produces; add it only with that number.
- The project's own config wins over user-level defaults: pyproject.toml/ruff.toml, rustfmt.toml, .clang-tidy, eslint.config.*, selene.toml/.luacheckrc, .editorconfig. Never edit a project's config to silence a check.
- Indent with 2 spaces everywhere unless the project's config says otherwise. Never tabs where the language indents with spaces.
- Fortran: lowercase keywords (fortitude S233); format with fprettify `-i 2 --case 1 1 1 1`.
- `~/.config/helix/languages.toml` is the single source of truth for language servers, formatters and their flags. Change tools there first; Neovim mirrors it (its spec fails on drift) and the omp LSP config is generated from it. Never hand-edit a generated mirror.
- Call tools by their pinned absolute paths (`~/.local/share/nvim/mason/bin/...`); `PATH` holds older conda copies of ty and ruff.
- A file you edited may be reformatted right after the edit (the format hook says so): re-read it before editing it again.
