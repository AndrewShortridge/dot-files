# JSONL PRDs 07 to 24: building issues and PRDs side by side

A plan for changing how the JSONL PRDs are implemented, so that issues of
one PRD, and PRDs of different modules, are built at the same time without
any issue being built before something it depends on. It covers the 18 PRDs
not yet sliced into issues, `.scratch/jsonl-07-*` to `.scratch/jsonl-24-*`.

Written on 2026-12-05 from the six implementation sessions of PRDs 01 to 06
(their transcripts, the subagent transcripts beside them, the scripts and
state files in `~/.config/nvim-worktrees/`, and the commits on
`development`). Nothing in this plan is built. PRD 06 was still running when
it was written and is finished with the pipeline it started with.

## What PRDs 01 to 06 showed

| PRD | Issues committed | Commits that touch a spec only | Agent-hours | Hours with two agents running | Widest level of its issue graph |
|---|---|---|---|---|---|
| 01 | 14 | 12 | 5.8 | 0 | 9 |
| 02 | 23 | 20 | 13.6 | 0 | 12 |
| 03 | 32 | 27 | 8.6 | 0 | 13 |
| 04 | 42 | 4 | 32.1 | 1.7 | 22 |
| 05 | 48 of 49 | 30 | 33.6 | 4.2 | 15 |
| 06 | 51 so far | 41 | 44.5 | 3.9 | 22 |

- **Dependency order was never the limit.** The `Blocked by` graphs are 4 to
  6 levels deep. The work still ran at 1.00 to 1.14 agents at a time.
- **The spec was.** Every issue added a numbered point to one spec header
  and a case at one place in one file, so two branches always conflicted in
  the same hunks. PRD 03 ran no pair for that reason, although two at a time
  was asked for. PRDs 04 to 06 paired only an issue of the main spec with
  one of the perf spec or of a document.
- **Most issues built nothing.** 134 of 210 commits changed a spec and no
  module: the first issue of a PRD had already delivered the behaviour.
- **Deduplication was the largest cost**: 36 to 55% of agent time (three of
  the six stages), per issue. The two validators took 38 to 45%.
- **Three repeat rounds were caused by running two issues at once:**
  - PRD 04 issue 08 wrote a helper its partner, issue 07, landed in the same
    minute.
  - PRD 05 issue 29 ran beside issue 04 and needed table entries of issues
    04 and 05. Its `Blocked by` did not say so. Three rounds.
  - PRD 06 issue 33 failed a gate at a load average of 70 on 16 cores: two
    validators were each running a spec against many broken copies of the
    module.
- **The user's uncommitted work in the main checkout got in the way.** A
  fast-forward into `development` is refused when it changes a file with
  local edits. Two rounds in PRD 06 (issues 01 and 47, `which-key.lua`),
  and a move-aside-and-put-back in `integrate()`.
- **A PRD's `Depends on:` line can be incomplete.** PRD 06 says PRD 04. Its
  issues 41 to 45 pin colours and folds, which are PRD 05's. It worked only
  because the PRDs ran in number order.

## The rule that keeps dependency order

Order is enforced where a branch starts and where it lands, not by a list.

1. **An issue starts only when every issue it is blocked by is integrated.**
   Its worktree is cut from the tip of the integration branch at that
   moment, so the blockers' commits are in it. The pipeline checks this with
   `git merge-base --is-ancestor <blocker's commit> HEAD` before the first
   agent runs.
2. **A PRD starts only when every PRD on its `Depends on:` line is fully
   integrated.** No part-way starts across PRDs.
3. **Integration is one at a time, under one lock:** rebase onto the tip,
   run the gates on the rebased commit, fast-forward. This is what
   `integrate()` and `follow_development()` do today.
4. **Two open issues never write the same thing.** Each issue declares what
   it writes (step 2 below) and holds a lock on each item while it is open.
5. **An issue found to need another issue waits for it.** It is not retried
   and it does not build the other issue's piece (step 7).

Rules 1 to 3 hold for any number of workers. Rules 4 and 5 are what the
three parallel failures above were missing.

## PRDs: what can be open at the same time

From the `Depends on:` lines, with the two corrections of step 1:

```mermaid
graph LR
  P07-->P08-->P09-->P10-->P11-->P12
  P11-->P14
  P13-->P14
  P04-->P14
  P09-->P24
  P13-->P24
  P14-->P15-->P16-->P22-->P23
  P14-->P17-->P20-->P21
  P14-->P18
  P06-->P18
  P17-->P23
  P19-->P20
```

Two PRDs may be open together when neither depends on the other, directly
or through another PRD, and they write different modules.

| When | Open together | Module each writes |
|---|---|---|
| Now | 07, 13, 19 | `transcript_format`, `file_slices`, `follower` |
| After 07 | 08 | `transcript_format` |
| After 08 | 09 | `transcript_format` |
| After 09 | 10; and 24 once 13 is in too | `conversation`; the survey script |
| After 10 | 11 | `transcript_layout` |
| After 11 | 12; and 14 once 13 is in too | `transcript_layout`; `transcript_view` and the entry module |
| After 14 | 15, 16, 17, 18, 20, 21, 22, 23, one at a time | `transcript_view` (16, 22 and 23 also `transcript_layout`; 22 also `transcript_format`) |

- **The chain 07 to 11 is the longest path to PRD 14**, the first PRD with
  something to look at. It gets the workers first. 13, 19 and 24 fit beside
  it at any time.
- **After 14 the PRDs are serial again.** All eight extend `transcript_view`.
  The gain there comes from issues inside one PRD (below), not from two PRDs
  at once. Their order: 15, 16, 17, 18, 20, 21, 22, 23.
- **PRD 18 adds cases to the record preview's two existing specs.** Those
  keep their one-file layout, so its issues take a lock on the spec file
  and run one at a time.

## Issues: what can be open at the same time

An issue is one of two kinds, decided when the PRD is sliced:

- **Build**: expected to change a module. It holds that module's lock, so
  build issues of one module run one at a time.
- **Pin**: expected to add cases only. It holds no lock except its own new
  case file, so any number run beside each other and beside a build issue,
  once their blockers are integrated.

Replaying the measured duration of every issue of PRDs 01 to 06 against its
`Blocked by` graph gives these hours. It is a model, not a run: it knows
afterwards which files each issue touched, and it ignores rebases and load.

| PRD | As run | Today's rule, 2 workers | Cases in their own files, 2 workers | 3 workers | 4 workers |
|---|---|---|---|---|---|
| 01 | 5.8 | 5.8 | 3.1 | 2.2 | 1.9 |
| 02 | 13.6 | 13.6 | 7.2 | 4.9 | 4.2 |
| 03 | 8.6 | 8.6 | 4.5 | 3.1 | 2.4 |
| 04 | 31.0 | 29.2 | 25.3 | 25.3 | 25.3 |
| 05 | 32.5 | 28.2 | 16.9 | 12.2 | 12.2 |
| 06 | 42.0 | 37.6 | 21.6 | 14.8 | 11.3 |

PRD 04 is the likely shape of PRD 14: 37 of its 42 issues changed
`record_preview.lua`, so workers did not help. A PRD that creates a module
is mostly build issues. PRDs that extend one (08, 09, 12, 15 to 23) are
where most pin issues are expected; step 2's count, made when each PRD is
sliced, is what says so.

## The changes, in the order to make them

### 1. Correct and complete the PRD headers

- Add the two dependencies the text implies and the header omits:
  - PRD 16 needs PRD 15: "the fold text the view supplies (PRD 15) is given
    the same groups".
  - PRD 22 needs PRD 16: "one more highlight group for the link kind
    (extends PRD 16)".
- Add a `Writes:` line under `Depends on:` in each of the 18 PRDs, naming
  the modules and documents the PRD changes. The table above is the first
  draft of it. Rule 2 and "different modules" are checked against these two
  lines by the pipeline, not by reading.
- Done when: a script prints the table above from the headers alone.

### 2. Slice with two more fields per issue

The issue template of PRDs 01 to 06 gains:

```
Kind: build | pin

## Touches

- module: transcript_format
- fixtures: jsonl_transcript_format
- doc: KEYMAPS.md
```

- `Touches` lists what the issue is expected to write besides its own case
  file: `module:` a Lua module, `fixtures:` a shared test file, `doc:` a
  document, `entry` the entry module, `spec:` one of the three one-file
  specs that exist today. A pin issue usually lists nothing.
- `Blocked by` may name an issue of another PRD, written with its PRD
  directory. `read_blockers()` reads only `NN-name.md` today.
- The note "each issue adds its point after the last one" is no longer
  written into issues of a new spec (step 3).
- A PRD's module header comment is written by one closing issue, as PRD
  06's issue 54 does. In PRD 04, 29 issues edited the top of the module.
- Slicing two PRDs at once is safe: each writes only its own
  `.scratch/jsonl-NN-*/issues/`.
- Done when: PRDs 07, 13 and 19 are sliced this way and a script lists, for
  each, its build issues, its pin issues and its widest level.

### 3. New specs keep one case file per issue

For every spec created from PRD 07 on:

- `tests/jsonl_<module>_spec.lua` is a loader: a short header, then every
  file of `tests/jsonl_<module>_cases/` run in file-name order, then
  `_H.finish()`. `tests/run_all.lua` globs `tests/*_spec.lua` only, so the
  case files are not taken for specs.
- A case file is named after its issue (`08-12-<slug>.lua`: PRD, issue). It
  opens with its own "what this is guarding" text and registers its cases
  with the harness and the fixtures it is handed.
- What two case files share lives in `tests/jsonl_<module>_fixtures.lua`,
  as the record preview's specs do. Changing it needs the `fixtures:` lock.
- Cases that must run first or last get a reserved prefix (`00-`, `99-`)
  instead of a rule about where in the file to add.
- Each file is its own Lua chunk, so the limit of 200 locals applies per
  issue, not per spec.
- The three existing specs are left as they are.
- Done when: PRD 07's first issue creates the loader and one case file, the
  aggregate runner counts its cases, strict lua_ls is clean on both, and
  `AGENTS.md` describes the layout (in that PRD's documentation issue).

### 4. One pipeline script, a ready set instead of `ORDER`

`pipeline_prd06.py` is the fifth copy of one script. Replace the copies by
one, `pipeline_jsonl.py`, that takes the PRD number and reads the rest from
the PRD header and the issues.

- Remove `ORDER`, `PARTNER`, `PARTNER_FILES`, `run_round` and `run_steps`.
- Add `ready()`: the issues not started whose blockers are all integrated
  and whose `Touches` locks are all free, longest chain of dependants
  first.
- Add `run_pool(workers)`: start ready issues up to `workers`, and look
  again each time one integrates or parks.
- `setup_worktree(n)` asserts rule 1 before returning.
- `partner_block()` becomes a list of every issue open at that moment and
  what each holds.
- `stage()` names agents `Prd<NN>I<nn><Stage><attempt>`. PRD 06 lost runs
  to "already owned by another session generation" until it did.
- The state file keeps what it keeps today, plus an issue's locks and
  whether it is parked. Resuming after an interrupted session works as
  before.
- Done when: a dry mode, in which `agent()` is replaced by a stub that
  edits the files an issue declares, runs PRD 05's real issue graph on a
  throwaway clone at 1, 2 and 4 workers, every commit passes the rule 1
  check, and no two open issues ever held one lock.

### 5. Integrate into a clean worktree

- A branch `jsonl-integration` is checked out in its own worktree. Issue
  worktrees are cut from it and fast-forwarded into it.
- `development` is fast-forwarded from it when a PRD is complete, or when
  asked: rebase the branch onto `development` first if `development` has
  moved, then `git merge --ff-only`. That is the one moment the main
  checkout's local edits matter, once per PRD instead of once per issue.
- The lock around integration becomes a file lock, so that two sessions
  (two PRDs) share it.
- This changes "each issue is committed to `development` when it is done"
  to "when its PRD is done". See "Decisions for the owner".

### 6. Limit spec runs, not agents

- A wrapper, `with-spec-slot.sh`, runs a command while holding one of N
  slots (lock files). The gates use it, and the prompts tell every agent to
  run `nvim --headless ... -l <spec>` through it, the broken-copy runs too.
  Today `GATE_LOCK` covers the orchestrator's runs only.
- Start with 8 slots on the 16 cores. `run_spec_for_gate()` keeps its one
  repeat after a failure under load and its WARN line; the count of those
  lines is the measure.
- The gates after implementation and after deduplication run the specs of
  the modules the issue touches. Every `tests/jsonl_*_spec.lua`, the
  fallback Neovim and the aggregate runner run once, on the rebased commit,
  under the integration lock.

### 7. Park an issue that needs another issue

- The verdict schema gains `needs_issues`: numbers of issues not yet
  integrated without which a criterion cannot be met.
- On a verdict with that list: keep the worktree, release the issue's
  locks, add the numbers to its blockers (and to the issue's `Blocked by`,
  so the document is true), and mark it parked. When they are integrated,
  rebase it and go on from validation.
- Remove the contract line that tells an agent to "build the smallest such
  piece here". It existed because the order was fixed.
- A pin issue whose implementer had to change a module is the same case:
  it parks until the module's lock is free, then is validated on the
  rebased tree.

### 8. Deduplicate once per batch

- After every eight integrated issues, or when nothing is ready, one
  deduplication round (investigate, implement, validate) runs over the
  batch's commits in a worktree of its own, holding the locks of what it
  changes. It lands as one `refactor` or `test` commit.
- Per-issue deduplication cannot see a helper another open issue is
  writing, and moving a helper into the fixtures file would take the
  `fixtures:` lock on almost every issue.
- This replaces steps 5 to 7 of the nine-step loop per issue. See
  "Decisions for the owner".

### 9. Optional: overlap two stages of one issue

The validator and the deduplication investigator both only read the same
tree. If deduplication stays per issue, start the investigator when the
gates after implementation pass and keep its findings only when the verdict
is "implemented". About 5 minutes of 45 an issue; an implementation was
sent back in 20 of 210 issues.

## Rollout

| Stage | What runs | Workers | Goes on when |
|---|---|---|---|
| 0 | PRD 06's last issues, on `pipeline_prd06.py` unchanged | as now | 06 is integrated |
| 1 | Steps 1 to 3; slice PRDs 07, 13, 19 | - | the three are sliced |
| 2 | Steps 4 to 7, tried in dry mode | - | the dry runs pass |
| 3 | PRDs 07, 13, 19 open together, one session each | 1 each | all three integrated; no rebase needed an agent |
| 4 | PRD 08 | 2, then 3 | no repeat round caused by another open issue |
| 5 | The table under "PRDs" | 3 in all, 4 if the load allows | - |

Stage 3 tries PRDs side by side where no file is shared. Stage 4 tries
issues side by side in one module. They are separate on purpose: a failure
then has one cause.

**What to record per PRD**, against PRDs 04 to 06: agents running at once
(1.06 to 1.14), active minutes per issue (37 to 47), issues with a repeat
round (implementation 16 of 141, deduplication 12 of 141), WARN lines from
the gates, rebases an agent had to resolve (2 in about 24 pairs).

**Go back to fewer workers when:**

- a commit fails the rule 1 check (stop everything; this is the one that
  must never happen);
- a repeat round is traced to another open issue;
- more than one integration in ten needs an agent to resolve its rebase:
  `Touches` is missing something;
- the gates WARN on more than one issue in ten: fewer spec slots first,
  then fewer workers.

## Decisions for the owner

1. **Deduplication per batch (step 8) or per issue, as now.** Per batch is
   recommended. Per issue stays possible with step 9, at the cost of the
   `fixtures:` lock making most issues serial again.
2. **Integrating into `jsonl-integration` (step 5) or straight into
   `development`.** The branch is recommended. Without it, keep
   `integrate()`'s carrying of local edits and commit or stash the main
   checkout's work on the files a PRD's `Writes:` line names before the PRD
   starts.
3. **One session per open PRD, or one session for all.** One per PRD is
   assumed above: an interrupted session stops one PRD, and step 5's and
   step 6's locks are files for that reason.
4. **How many workers.** Three chains in all is the start. Past four the
   model gains little inside one PRD, and two chains already reached a load
   of 70 before step 6.

## Not covered

- **Sessions that stop.** PRD 04 was idle for 73 of its 103 hours and PRD
  06 for 119 of 160, waiting for "continue" after an interrupted run. More
  workers do not change that.
- **PRDs 01 to 06.** Their specs and their commits stay as they are.
- **`AGENTS.md`.** It does not mention this document yet. PRD 06's issue 55
  owns that file while its pipeline runs; add the pointer after it lands.

## Keeping this document true

- When a PRD's `Depends on:` or `Writes:` line changes, check the graph and
  the table under "PRDs" again.
- Fill in what stage 3 and stage 4 measured, and change the worker and slot
  numbers to what held.
- The names `pipeline_jsonl.py`, `with-spec-slot.sh`, `jsonl-integration`,
  `Kind`, `Touches`, `Writes` and `needs_issues` are proposals. Replace
  them here once the real ones exist.
