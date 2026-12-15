## Agent skills

### Issue tracker

Issues live as markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Reference codebases

Ghostty (incl. libghostty), Zed, and ZenTerm are cloned read-only under `reference/`. Consult them as prior art for performance and architecture before designing: start from the distilled findings in `docs/reference/README.md`. See `docs/agents/reference-codebases.md`.
