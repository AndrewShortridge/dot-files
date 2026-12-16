# Vault — Neovim Obsidian-Compatible Knowledge Management Plugin

A custom Neovim plugin that provides a complete Obsidian-compatible knowledge management system, including structured note templates, a vault index, search, and project/area/domain organization — all without leaving Neovim. Dataview blocks (`dataview`, `dataviewjs`) are left as text: Neovim no longer runs them, and they are being migrated to Obsidian bases (`improvements/BASES.md`).

## Architecture

```
lua/andrew/vault/
├── init.lua              # Entry point: keymaps, commands, template dispatch
├── engine.lua            # Core: coroutine I/O, date utilities, file ops, rendering
├── pickers.lua           # UI pickers for projects, areas, domains
├── templates/
│   ├── init.lua          # Template registry (groups all templates)
│   ├── daily_log.lua     # Daily Log
│   ├── weekly_review.lua # Weekly Review
│   ├── task.lua          # Task Note
│   ├── meeting.lua       # Meeting Note
│   ├── simulation.lua    # Simulation Note
│   ├── analysis.lua      # Analysis Note
│   ├── finding.lua       # Finding Note
│   ├── draft.lua         # Draft Note
│   ├── changelog.lua     # Changelog
│   ├── journal.lua       # Journal Entry
│   ├── presentation.lua  # Presentation Note
│   ├── concept.lua       # Concept Note
│   ├── domain_moc.lua    # Domain Map of Content
│   ├── literature.lua    # Literature Note
│   ├── methodology.lua   # Methodology Note
│   ├── person.lua        # Person Note
│   ├── area_dashboard.lua      # Area Dashboard
│   ├── recurring_task.lua      # Recurring Task
│   ├── asset.lua               # Asset Note
│   ├── financial_snapshot.lua  # Financial Snapshot
│   └── project_dashboard.lua   # Project Dashboard
└── vault_index.lua       # The vault index: notes, frontmatter, tags, links, tasks
```

## Vault Root

All notes are stored under:

```
~/Documents/Obsidian-Vault/
```

Configured in `engine.lua` as `M.vault_path`.

## Vault Directory Structure

```
~/Documents/Obsidian-Vault/
├── Projects/           # Active projects, each with Dashboard.md
│   └── <ProjectName>/
│       ├── Dashboard.md
│       ├── Tasks/
│       ├── Simulations/
│       ├── Analysis/
│       ├── Meetings/
│       ├── Findings/
│       ├── Drafts/
│       ├── Changelogs/
│       ├── Presentations/
│       └── Journal/
├── Areas/              # Life/work areas (Career, Finance, Health, etc.)
│   └── <AreaName>/
│       ├── Dashboard.md
│       ├── (recurring tasks)
│       └── (assets)
├── Domains/            # Knowledge domains
│   └── <DomainName>/
│       ├── <DomainName>.md   (Map of Content)
│       └── (concept notes)
├── Library/            # Literature notes
│   └── <PaperTitle>/
│       ├── <PaperTitle>.md     (the literature note)
│       └── (the paper PDF, added manually)
├── Methods/            # Methodology notes
├── People/             # Person notes
└── Log/                # Daily logs and weekly reviews
```

## Keybindings

All keybindings are in normal mode under the `<leader>v` prefix.

### Template Quick-Access

| Key | Action | Description |
|-----|--------|-------------|
| `<leader>vn` | New Note | Opens template picker to select any template |
| `<leader>vd` | Daily Log | Creates today's daily log in `Log/YYYY-MM-DD/` |
| `<leader>vw` | Weekly Review | Creates a weekly review in `Log/` |
| `<leader>vt` | Task | Creates a task note under a selected project |
| `<leader>vm` | Meeting | Creates a meeting note (standalone or project-scoped) |
| `<leader>vs` | Simulation | Creates a simulation note (LAMMPS or GEMMS) |
| `<leader>va` | Analysis | Creates an analysis note under a project |
| `<leader>vf` | Finding | Creates a finding note under a project |
| `<leader>vl` | Literature | Creates a literature note in `Library/{title}/` |
| `<leader>vp` | Project | Creates a new project dashboard in `Projects/` |
| `<leader>vj` | Journal | Creates a journal entry under a project |
| `<leader>vc` | Concept | Creates a concept note under a domain |

### User Commands

| Command | Description |
|---------|-------------|
| `:VaultNew` | Create a new note from the template picker |
| `:VaultDaily` | Create today's daily log |

## How It Works

### Template System

1. **User triggers a template** via keybinding (e.g., `<leader>vt` for Task).
2. **`engine.run()`** wraps the template execution in a Lua coroutine, enabling async user input via `vim.ui.input()` and `vim.ui.select()`.
3. **The template prompts** for required fields (title, project, status, priority, dates, etc.) using `engine.input()` and `engine.select()`, plus `pickers.project()`, `pickers.area()`, or `pickers.domain()` for organizational context.
4. **Frontmatter and body** are assembled using `engine.render()`, which performs `${variable}` substitution on the template string.
5. **`engine.write_note()`** creates the directory (if needed), writes the `.md` file to the vault, and opens it in the editor.

### Picker System

Pickers scan the vault directory structure to dynamically populate selection lists:

| Picker | Scans | Filter |
|--------|-------|--------|
| `pickers.project()` | `Projects/*/` | Must contain `Dashboard.md` |
| `pickers.project_or_none()` | `Projects/*/` | Same, plus a "None" option |
| `pickers.area()` | `Areas/*/` | Must be a directory |
| `pickers.domain()` | `Domains/*/` | Must be a directory |

### Vault Index

The index scans all `.md` files in the vault and extracts:

- **Frontmatter** — YAML key-value pairs between `---` fences
- **Inline fields** — `key:: value`, `[key:: value]`, `(key:: value)` in body text
- **Tags** — from frontmatter `tags:` field and body `#tag` syntax (with hierarchical parent expansion)
- **Wikilinks** — `[[path]]` and `[[path|display]]` for outlinks; inlinks are computed automatically
- **Tasks** — `- [ ] text` and `- [x] text` with inline fields and tags

The index is loaded from `.vault-index/` shortly after start, brought up to date by a background build, and kept current by the file watcher.

**Skipped directories** (`config.index.skip_dirs`) — never walked, so their notes
are absent from the index entirely: `.obsidian`, `.git`, `.trash`, `.vault-index`,
`node_modules`, `trash` (notes deleted by hand; matched by name at any depth).

### Search Exclusions

Separate from the skip list above, `config.search.exclude_dirs` names directories
whose notes are indexed but never returned by a **search**. It defaults to
`.obsidian`, `Templates` and `.zennotes` (ZenNotes' own directory).

The distinction matters. `skip_dirs` removes a directory from the index, which
also removes it from wikilink resolution, backlinks, completion, tasks and the
graph. That is right for `.obsidian` (it holds no `.md` files) but wrong for
templates: a template is a real note you still want to open, link to with
`[[Some Template]]`, and have `:VaultLinkCheck` report broken links inside. So
templates stay indexed and are filtered out of search results only.

Matching is case-insensitive and applies to any directory segment at any depth
(`Projects/Templates/x.md` is excluded too). Only directory components are
matched, so a note called `Templates.md` remains searchable. Set the list to `{}`
to search everything.

Applied at three layers, in `lua/andrew/vault/search_exclude.lua`:

| Layer | Mechanism |
|-------|-----------|
| Index-backed search (`search_filter`, `search/advanced`, `search/live`) | `is_excluded()` / `filter_files()` |
| Vault greps (`engine.rg_base_opts`, `search_filter/ripgrep`) | `--iglob "!**/X/**"` |
| Vault fzf pickers (`engine.vault_search_fzf_opts`) | `file_ignore_patterns` |

Note the picker split: `vault_search_fzf_opts()` excludes, plain
`vault_fzf_opts()` does not. The latter backs backlinks, orphan lists and the
broken-link report, where hiding template notes would hide real problems.

The general (non-vault) pickers `<leader>ff`, `<leader><space>`, `<leader>/`,
`<leader>fs` and `<leader>fc` apply the same exclusions, but only when the picker
is running inside a vault — see `lua/andrew/utils/obsidian.lua`, which detects a
vault by the presence of a `.obsidian` directory. `.obsidian` itself is also
excluded unconditionally from the file picker's `fd` command, since that folder
exists nowhere else.

## Templates Reference

### Logs

| Template | Folder | Type | Key Fields |
|----------|--------|------|------------|
| Daily Log | `Log/{YYYY-MM-DD}` | `log` | date, yesterday/tomorrow nav links, dataview tasks |
| Weekly Review | `Log/{title}` | `log` (subtype: `weekly-review`) | week_of, week_number, dataviewjs aggregation |

### Project Management

| Template | Folder | Type | Key Fields |
|----------|--------|------|------------|
| Project Dashboard | `Projects/{name}/Dashboard` | `project-dashboard` | category, area, status, deadline, target, collaborators |
| Task Note | `Projects/{project}/Tasks/{name}` | `task` | status, priority (1–5), due, parent-project, blocked_by |
| Meeting Note | `Projects/{project}/Meetings/{name}` or standalone | `meeting` | date, attendees, parent-project |
| Simulation Note | `Projects/{project}/Simulations/{name}` | `simulation` | software (LAMMPS/GEMMS), run_id, campaign, hpc_path |
| Analysis Note | `Projects/{project}/Analysis/{name}` | `analysis` | status, parent-project |
| Finding Note | `Projects/{project}/Findings/{name}` | `finding` | status, parent-project |
| Draft Note | `Projects/{project}/Drafts/{name}` | `draft` | version, status, file_location |
| Changelog | `Projects/{project}/Changelogs/{name}` | `changelog` | from_version, to_version, author |
| Journal Entry | `Projects/{project}/Journal/{name}` | `journal-entry` | parent-project |
| Presentation | `Projects/{project}/Presentations/{name}` | `presentation` | event, status, file_location |

### Knowledge Base

| Template | Folder | Type | Key Fields |
|----------|--------|------|------------|
| Concept Note | `Domains/{domain}/{name}` | `concept` | domain, maturity (Seed/Developing/Mature/Evergreen) |
| Domain MOC | `Domains/{domain}/{domain}` | `domain` | domain, dataview queries for projects/methods/lit |
| Literature Note | `Library/{sanitized_title}/{sanitized_title}` | `literature` | authors, year, journal, doi, rating |
| Methodology Note | `Methods/{name}` | `methodology` | method_name, status (Experimental/Validated/Deprecated) |
| Person Note | `People/{name}` | `person` | role, institution, email |

### Areas

| Template | Folder | Type | Key Fields |
|----------|--------|------|------------|
| Area Dashboard | `Areas/{area}/Dashboard` | `area-dashboard` | category, review_frequency |
| Recurring Task | `Areas/{area}/{name}` | `recurring-task` | frequency, next_due |
| Asset Note | `Areas/{area}/{name}` | `asset` | asset_type, acquired, value |
| Financial Snapshot | `Areas/Finance/{period}` | `financial-snapshot` | period, snapshot_type (monthly/quarterly/annual) |

## Task Priority Scale

Used by the Task Note template:

| Priority | Meaning |
|----------|---------|
| 1 | Due today |
| 2 | Due in 2–4 days |
| 3 | Due within 7 days |
| 4 | Due within 30 days |
| 5 | No deadline |

## Simulation Software Support

The Simulation Note template adapts its content based on the selected software:

- **LAMMPS** — Prompts for script name; shows LAMMPS-specific parameter table
- **GEMMS** — Prompts for loading condition; shows GEMMS-specific parameters with conditional sections for Piston Shock, Laser Shock, and TTM/QCGD parameters
