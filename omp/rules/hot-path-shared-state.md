---
# hot-path-shared-state: on-demand rule (layer 6). A rulebook rule: it has a
# description and no alwaysApply/condition/astCondition/question, so the model
# sees only its name and description every turn and reads the body through
# rule://hot-path-shared-state when the work matches. Frontmatter comments are
# stripped before the model sees the rule.
# Moved out of RULES.md, which stated these apply only to hot-path and
# shared-state code: a sticky rule cannot be conditional, a rulebook rule can.
# hot-path-shared-state-trigger (TTSR) sends the agent here the first time an
# edit adds concurrency or hot-path code.
description: Data layout, hot-path and shared-state principles (from Ghostty and Zed). Read before writing a loop over large or per-frame data, a cache, a lock, atomic, channel, worker or thread, or state that several threads or components share.
---
Learned from how Ghostty builds fast primitives and how Zed lets many native components share state without slowing each other, and stated so that they hold in any language: use the language's own means (an array and indices where there are no pointers, a frozen value where there is no ownership, a module boundary and a check where the compiler enforces no layer). They apply to code on a hot path and to state that several components or threads share; elsewhere write the plain form. An optimisation goes in with its measurement.

## Data design

- Lay data out for how it is used. A primitive's state is one contiguous block whose internal references are indices into it, not links to separately allocated objects: copying, moving, saving or pooling it is one bulk operation with nothing to fix up.
- Make the empty state free: the default (zeroed, unset) value of every field is valid and means "empty", so creating or clearing writes nothing.
- Keep the record every operation touches small and fixed-size. Rare or large attributes live in a shared side table behind a small id, and the default's id is reserved so the common case does no lookup.
- A summary flag that lets a slow path be skipped may be wrongly set, never wrongly clear, and every writer maintains it.
- Fixed capacity in the primitive, growth and policy in its owner. The inner loop allocates nothing: running out is a typed error naming the resource, and the owner answers it by rebuilding at a size taken from measured use. One standard size lets blocks be pooled and reused. The primitive takes its memory and limits as arguments and decides nothing about when to grow, evict or compress.
- Share read-mostly state as an immutable snapshot. A new version reuses the unchanged parts of the old one, so taking a snapshot costs O(1) and an edit copies only the path it touches. Give another thread or component a snapshot, not a lock.
- Index for the questions asked. Store with each group of items a summary of what queries need (counts, extents, latest version), so a lookup or a conversion is one descent, whole groups are skipped, and "what changed since version V" costs the changes, not the whole.
- Never keep a raw position or reference into a structure across its edits. Keep a stable identity resolved when it is needed, a reference the owner updates, or one stamped with a generation that exposes reuse.

## Hot paths

- One general path defines the behaviour. Fast paths serve the inputs that dominate real data, the general path stays as the reference, and differential tests and fuzzing prove the two equal.
- Cross a boundary with a batch, not an element: the per-call cost is paid once and the callee hoists its checks out of the loop.
- Decide ahead of time what can be decided ahead of time. Choose the platform, backend or optional capability at build or start-up, not per call, so an unused option costs nothing. Indirection (an interface, a callback, a lookup by name) is for cold seams and test fakes.
- Turn decisions into lookup tables computed ahead of time, and keep rare-case code out of the body of the common path. Tune by hand (hints, inlining, vectorising) only where a profile shows the need.
- Work is proportional to what changed and what is visible. Track change coarse to fine and let the coarsest mark decide; skip a stage whose input did not change or whose transform is the identity; process only the visible range; produce no output when nothing changed or nothing is shown.
- Express a change as a sorted, non-overlapping list of invalidated ranges. Build derived views as a chain of stages, each taking the new state and ranges of the stage below and returning its own, recomputing only those ranges. A consumer pulls the accumulated change when it needs it; it is not called per edit.
- A cache is bounded by construction (a fixed size with eviction, or "what the last pass used") and keyed by content, not position; a failure is cached too. Publish change as an increasing version number that each consumer compares with the last one it saw.
- Objects that live for one frame, request or batch are allocated together and released together. Keep two generations of per-pass state and swap them, so buffers are reused and an unchanged part carries its previous output over.

## Shared state, threads and messages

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

## Keeping it true

- Invariants are an executable checker of states only a bug can produce, never a per-function quota: side-effect free, on in debug and test runs, absent from release, pausable around a multi-step edit. An "impossible" state stops the program in development and is logged in release.
- Test data structures and concurrency with random operations against a naive reference model, from a printed seed, under a deterministic scheduler, with capacities shrunk so boundary paths (split, merge, overflow) run on tiny inputs.
- Benchmark a primitive alone and inside its pipeline, on an optimised build, with fixed-seed input generated before the timed region. Count instructions, allocations and interactive-thread time, not wall time alone: work moved to another thread is not work removed. Write the numbers into the comment or commit. Instrumentation costs nothing when off.
