# Zed: many features in one process without each slowing the others

Scope: how Zed folds projects, file trees, LSP, terminal, git, search, extensions, settings, collaboration and AI into one
process, and what keeps each feature from stalling the UI thread or duplicating another's memory. Covers
`crates/project` (Project and its stores), `worktree`, `fs`, `rpc` + `proto`, `settings`, `extension_host` +
`extension`, `lsp`, `terminal` + `terminal_view`, `search` + project search, `zed` (startup), `workspace` + `db`/`sqlez`
(persistence), and in most depth `picker`, `command_palette`, `file_finder`, `fuzzy` and `fuzzy_nucleo`, compared
against this repo's `crates/picker`. The text data structures (sum_tree, rope, display map) are covered in
`docs/reference/zed-text-data-structures.md`. Upstream commit: `dae18d9` (`git -C reference/zed rev-parse --short HEAD`).

The threading model all of it relies on is stated once in `reference/zed/AGENTS.md:71-85`: "All use of entities and UI
rendering occurs on a single foreground thread"; `cx.background_spawn` runs elsewhere; and "If this task is dropped,
then its work is cancelled", unless it is awaited, detached or stored in a field.

## Primitives

**Entity / WeakEntity / Task** (gpui; conventions in `reference/zed/AGENTS.md:60-85`). An `Entity<T>` is a handle into
the one App that owns all state; `WeakEntity<T>` returns a `Result` when its target is gone; `Task<T>` is a future
whose drop cancels it. Invariant: no entity is updated re-entrantly ("will cause a panic"). Cost: every async
continuation re-enters through `this.update(cx, …)` and must handle a vanished entity.

**Store with a Local/Remote variant** (`reference/zed/crates/project/src/buffer_store.rs:34-75`,
`lsp_store.rs:4955-4985`, `worktree_store.rs:226-236`, `git_store.rs:622-635`). One struct per concern whose `state`/
`mode` field is `enum { Local(..), Remote(..) }`; the public API (`open_buffer`, …) matches on it once and returns the
same `Task<Result<Entity<Buffer>>>` either way (`buffer_store.rs:941-944`). Each store also holds an optional
`downstream_client: Option<(AnyProtoClient, u64)>` so the same instance serves collaborators. Invariant: callers never
see which variant they hold.

**Worktree `Snapshot`** (`reference/zed/crates/worktree/src/worktree.rs:185-209`). `Clone`able value of two
`SumTree`s (`entries_by_path`, `entries_by_id`) plus `scan_id` / `completed_scan_id`. Each `Entry`
(`worktree.rs:4115-4154`) carries its `char_bag: CharBag` (fuzzy prefilter computed at scan time), `is_ignored`,
`is_hidden`, `size`, `inode`, `mtime`. `EntrySummary` (`worktree.rs:4390-4397`) keeps `count`, `non_ignored_count`,
`file_count`, `non_ignored_file_count` per subtree, so "the n-th visible file" is one descent. Cloning a snapshot is
O(1) (persistent tree; see the text data structures doc).

**BackgroundScanner + `ScanState`** (`worktree.rs:4494-4512`, `461-472`). Background task owning
`async_lock::Mutex<BackgroundScannerState>`; publishes `ScanState::Updated { snapshot, changes, barrier, scanning }`
on an unbounded channel; the foreground `scan_state_updater` (`worktree.rs:1430-1460`) swaps the snapshot in and emits
`Event::UpdatedEntries(changes)`.

**`Fs` trait, `RealFs`, `FakeFs`** (`reference/zed/crates/fs/src/fs.rs:104-235`, `1593-1631`). Every file, watch, git
and trash operation is an async trait method; `FakeFs` is an in-memory tree with inode/mtime counters, call counters
(`metadata_call_count`, `read_dir_call_count`), `pause_events` / `flush_events(count)` (`fs.rs:1980-2005`,
`2290-2296`) and injectable `remove_dir_errors`. Comment at `fs.rs:1595`: "Use an unfair lock to ensure tests are
deterministic."

**FsWatcher coalescing stream** (`reference/zed/crates/fs/src/fs_watcher.rs:39-106`). OS callbacks push `PathEvent`s
into a shared `Mutex<Vec<PathEvent>>` and send a bare `()` wake; the consumer stream waits `latency` then
`mem::take`s the whole vector. `FS_WATCH_LATENCY = 100 ms` (`worktree.rs:84`).

**Typed envelope + message macros** (`reference/zed/crates/proto/src/macros.rs:2-70`,
`typed_envelope.rs:11-30`). `messages!((Name, Priority), …)` generates the envelope decode table with a
`Foreground`/`Background` priority per message (`proto/src/proto.rs:41-60`); `request_messages!` binds request to
response type (`RequestMessage::Response`); `entity_messages!` names the field holding the remote entity id.

**ProtoMessageHandlerSet** (`reference/zed/crates/rpc/src/proto_client.rs:90-185`). `TypeId` of payload → handler;
`(entity TypeId, remote id)` → `EntityMessageSubscriber::{Entity { handle: AnyWeakEntity }, Pending(Vec<…>)}`.
Messages for an entity not yet created are queued, not dropped; registering a handler twice panics (`:145`).

**Peer channels and MessageStream** (`reference/zed/crates/rpc/src/peer.rs:123-131`,
`message_stream.rs:8-10,40-95`). Outgoing unbounded ("application code can always send messages without yielding"),
incoming bounded at 256 (1 in tests) for backpressure; one reusable encode buffer shrunk back to `MAX_BUFFER_LEN = 1 MiB`
after every message; zstd level 4 (−7 in tests).

**SettingsStore** (`reference/zed/crates/settings/src/settings_store.rs:60-127`, `145-160`, `409-436`,
`1395-1440`). `setting_values: TypeIdHashMap<Box<dyn AnySettingValue>>`; each `Settings` type implements
`from_settings(&SettingsContent) -> Self`; `get_global(cx)` is a type-id hash lookup returning `&T`.

**ThreadSafeConnection + write queue** (`reference/zed/crates/sqlez/src/thread_safe_connection.rs:20-42`, `169-190`,
`282-305`). Per-thread read connections (`ThreadLocal<Connection>`) with writes disabled (`:236-240`); one global
`QUEUES` map from db URI to a single `sqlezWorker` thread that runs queued write closures; `write()` returns a future
for the result. Database opened with `journal_mode=WAL`, `busy_timeout=500`, `synchronous=NORMAL`
(`reference/zed/crates/db/src/db.rs:130-135`).

**Shared in-flight load maps**: `BufferStore.loading_buffers: HashMap<ProjectPath, Shared<Task<…>>>`
(`buffer_store.rs:36`, `921-962`); `LanguageRegistry.loading_languages: HashMap<LanguageId, Vec<oneshot::Sender<…>>>`
(`reference/zed/crates/language/src/language_registry.rs:109`, `794-870`); `WorktreeStore.loading_worktrees`
(`worktree_store.rs:280-291`).

**Keyed job queue** (`git_store.rs:1044-1056`, `10417-10444`). `GitJob { id, job, key: Option<GitJobKey> }` with
keys `WriteIndex(paths)`, `ReloadBufferDiffBases`, `RefreshStatuses`, `ReloadGitState`. One worker per repository
drains the channel into a `VecDeque` and skips a job when a later queued job has the same key.

**WasmHost** (`reference/zed/crates/extension_host/src/wasm_host.rs:510-552`, `638-662`, `954-972`). One
process-wide `wasmtime::Engine` (`OnceLock`) with `epoch_interruption(true)`, ticked every 100 ms by a background task
holding a weak engine ref; each store `set_epoch_deadline(1)` + `epoch_deadline_async_yield_and_update(1)`; each
extension owns an `mpsc::unbounded::<ExtensionCall>()` loop; incremental-compilation cache capped at 32 MB (comment:
"Our extensions turn into roughly 512kb in the cache").

**Versioned extension enum** (`reference/zed/crates/extension_host/src/wasm_host/wit.rs:93-104`, `234-275`).
`enum Extension { V0_8_0(..), V0_6_0(..), …, V0_0_1(..) }`; each host call matches on the version and converts old
result types `.into()` the latest (`wit/since_v0_6_0.rs:55-70`).

**LanguageServer transport** (`reference/zed/crates/lsp/src/lsp.rs:121-140`, `604-690`, `1589-1612`). stdout,
stderr and stdin each on a background task; `outbound_tx` unbounded with `OutboundMessage::PendingSerialization`
closures serialized off the caller's thread; `response_handlers: HashMap<RequestId, ResponseHandler>`; a request
future carries a `defer` guard that sends `$/cancelRequest` when dropped. `DEFAULT_LSP_REQUEST_TIMEOUT_SECS = 120`.

**Terminal: PTY thread, `Content` copy** (`reference/zed/crates/terminal/src/alacritty.rs:214-237`, `380-386`,
`938-981`; `terminal.rs:1414-1480`, `2497-2516`). alacritty's `EventLoop` on its own IO thread parses PTY output into
`Arc<FairMutex<Term>>` and sends `PtyEvent::Event(event, generation)` on an unbounded channel. At paint, `sync` takes the
lock, drains queued UI events, and copies `renderable_content()` into an owned `Content { cells: Vec<IndexedCell>, … }`.

**CharBag** (`reference/zed/crates/fuzzy/src/char_bag.rs:7-31`). A `u64`: 2 bits per ASCII letter (count saturating at
2), 1 bit per digit (bits 52-61), 1 bit for `-` (bit 62). `is_superset` is one AND and compare. Other characters are
not recorded.

**Match candidates** (`reference/zed/crates/fuzzy_nucleo/src/strings.rs:20-40`, `paths.rs:23-27,82-93`).
`StringMatchCandidate { id, string: SharedString, char_bag }`; `PathMatchCandidate<'a> { is_dir, path: &'a RelPath,
char_bag }` borrowed straight from a worktree snapshot through `PathMatchCandidateSet::candidates(start)`
(`reference/zed/crates/project/src/project.rs:7096-7165`).

**Matcher pool** (`reference/zed/crates/fuzzy_nucleo/src/matcher.rs:1-52`). `static MATCHERS: Mutex<Vec<nucleo::Matcher>>`
capped at `available_parallelism()`; `get_matchers(n)` / `return_matchers` lend one per worker. Zed's `nucleo` is
`nucleo-matcher 0.3` (`reference/zed/Cargo.toml:722`), the same crate this repo uses (`Cargo.toml:23`).

**Picker + PickerDelegate** (`reference/zed/crates/picker/src/picker.rs:98-101`, `164-245`, `1226-1300`). The delegate
owns candidates, matches and selection; `update_matches(query) -> Task<()>`; optional
`finalize_update_matches(query, duration) -> bool` blocks the UI thread for at most `duration`.
`PendingUpdateMatches { delegate_update_matches, _task }` holds both tasks so replacing it cancels both synchronously.

**Top-N selection** (`reference/zed/crates/gpui_util/src/lib.rs:630-650`). `truncate_to_bottom_n_sorted_by`:
`select_nth_unstable_by(limit)` then `truncate` then sort the survivors.

**AdaptiveBatcher** (`reference/zed/crates/project/src/project_search.rs:1112-1185`). Groups streamed items; the
flush delay for a fresh batch is `min(20 * ilog2(items_so_far + 2), 300)` ms, "starts eager (small batches) and grows
batch size when items arrive quickly".

## Principles

### 1. One store per concern; local or remote is a variant inside it, not a second store

- **Mechanism.** `Project` composes `WorktreeStore`, `BufferStore`, `LspStore`, `GitStore` (and task, toolchain,
  image, context-server stores). Each matches on `Local`/`Remote` internally: `BufferStore::open_buffer` dedupes by
  path, then dispatches `BufferStoreState::Local(this) => this.open_buffer(..)` or `Remote(this) => …`
  (`buffer_store.rs:930-944`). The remote server process builds the *same* local stores
  (`reference/zed/crates/remote_server/src/headless_project.rs:197` `WorktreeStore::local`, `:226`
  `BufferStore::local`, `:302` `LspStore::new_local`), and the client builds the remote variants
  (`project.rs:1554`, `1601`). The `LspStoreMode` comment says it outright: `Local(LocalLspStore), // ssh host and
  collab host` / `Remote(RemoteLspStore), // collab guest` (`lsp_store.rs:4955-4958`).
- **Evidence.** Above, plus `downstream_client` fields on every store (`buffer_store.rs:40`, `lsp_store.rs:4969`,
  `worktree_store.rs:283`) and `OpenBuffer::Complete { buffer: WeakEntity<Buffer> }` (`buffer_store.rs:84-87`).
- **Why it is lean.** There is one buffer per path per process whatever reaches it (editor, search, LSP, a collaborator):
  the store keys `opened_buffers` by `BufferId` and `path_to_buffer_id` by path, and holds them *weakly*, so a buffer
  lives exactly as long as some view or share holds it. Features ask the store, never each other.
- **Cost/limit.** Every operation is async even locally (a `Task` where a direct call would do), and every store
  carries both variants' code paths and proto handlers.
- **Applies here.** This repo already has the shape: `scripts/kitty_workspaces/transports.py` gives the Workspaces
  adapter two transports (socket from outside kitty, `Boss` inside it) that "speak kitty's remote-control commands, so
  the tree read and the action strings sent are the same either way". Keep new features (Drawers, Pickers, Sidebar)
  going through that one adapter/port (`scripts/kitty_workspaces/ports.py`) rather than growing a second kitty client;
  the variant is the transport, not the feature.

### 2. Every effect goes through a trait with a deterministic fake, and tests shrink the capacities

- **Mechanism.** The worktree, buffer store, git store and settings watcher only touch disk through `Arc<dyn Fs>`.
  `FakeFs` buffers events and lets a test release them one at a time (`flush_events(count)`), counts calls, injects
  errors, and pairs with gpui's test executor (`simulate_random_delay`, `advance_clock`,
  `reference/zed/crates/gpui/src/executor.rs:209-217`). Capacities shrink under `test-support`:
  `MAX_WORKTREE_UPDATE_MAX_CHUNK_SIZE` 2 vs 256 (`proto/src/proto.rs:972-974`), incoming RPC buffer 1 vs 256
  (`peer.rs:127-130`), and the terminal's 4 ms batching timer becomes `simulate_random_delay` (`terminal.rs:1426-1432`).
- **Evidence.** `test_random_worktree_changes` runs 100 iterations of random FS mutations with `pause_events` against
  `FakeFs`, seeded via `SEED` (`reference/zed/crates/worktree/tests/integration/worktree_tests.rs:3990-4040`,
  `reference/zed/crates/gpui/src/test.rs:39-60`); `Snapshot::check_invariants` (`worktree.rs:3231`).
- **Why it is fast.** Not runtime speed: it makes the concurrent scanner and the chunked protocol testable at the
  boundary sizes (split into 2-entry chunks, 1-slot queues) where races show.
- **Cost/limit.** A large fake to keep faithful (FakeFs alone is ~1,500 lines of `fs.rs`) and an executor abstraction
  every crate must use.
- **Applies here.** Already practised: `scripts/kitty_remote/fake_kitty.py` (one fake kitty for every suite),
  `scripts/kitty_workspaces/fakes.py`, `snapshot_fakes.py`, the injected `ArmTimer` in
  `scripts/kitty_workspaces/change_tracker.py:45`, and `crates/picker/tests/property.rs:1-9` (random keys against a
  naive model, 1-3 row viewport, printed seed). The Zed addition worth copying is the *event pause*: a fake kitty that
  holds watcher callbacks (`on_tab_bar_dirty`, `on_focus_change`) and releases them in chosen batches would exercise
  `change_tracker`'s burst merging the way `FakeFs::flush_events` exercises the scanner.

### 3. One typed protocol and one handler registry for every transport

- **Mechanism.** Messages are protobuf types listed once in `messages!`, each with a priority; request/response pairs
  are bound at the type level; entity messages say which field names their target. Handlers register per payload type
  (`BufferStore::init` registers five, `buffer_store.rs:837-843`); `ProtoMessageHandlerSet::handle_message` resolves
  the target through a weak handle and queues messages for entities that do not exist yet
  (`proto_client.rs:149-178`). The same `AnyProtoClient` serves collab (websocket) and SSH remoting.
- **Evidence.** `proto/src/macros.rs:2-70`, `typed_envelope.rs:11-30`, `proto_client.rs:90-185`; worktree updates go
  out in chunks via `split_worktree_update` (`proto.rs:976-1000`, `worktree.rs:2345-2346`).
- **Why it is fast/lean.** Dispatch is a `TypeId` hash lookup, no string matching; chunked updates bound message
  size; the bounded incoming queue gives a fast peer backpressure while sends never block the UI; the encode buffer
  is reused and capped at 1 MiB.
- **Cost/limit.** A code-generation step and a protocol shared by every feature; a message to a dead entity is silently
  dropped (`handle.upgrade()?`).
- **Applies here.** The Picker protocol is the local equivalent: `crates/picker/src/protocol.rs:1-11` is canonical,
  `scripts/pickers/protocol.py` mirrors it, fixtures in `crates/picker/tests/fixtures/` hold the two together, and a
  version mismatch is refused naming both. `scripts/kitty_remote/client.py` speaks kitty's own wire protocol over
  the socket instead of a `kitten @` process per call. Keep one framing per channel (row file in, OSC user var out);
  Zed's pending-queue for not-yet-created entities has no counterpart here and is not needed (each overlay is one open).

### 4. Scan in the background, hand the UI a snapshot plus the change set

- **Mechanism.** `BackgroundScanner::run` does the initial scan with one worker per CPU at `Priority::Low`
  (`worktree.rs:5429-5498`), each worker `select_biased!` between user scan requests (first), a progress timer, and
  the directory job queue. Progress is published at most every `FS_WATCH_LATENCY` by exactly one worker (an atomic
  compare-exchange, `:5462-5478`). `send_status_update` clones the snapshot (O(1)), diffs it against `prev_snapshot`
  restricted to `changed_paths`, and sends both (`:5500-5531`). Ignored and hidden directories are not descended until
  expanded (`Entry` docs, `worktree.rs:4122-4140`; `EntryKind::UnloadedDir`), and directories deeper than
  `file_scan_depth` outside git repos are deferred (`:4647-4657`). Events that arrive during the initial scan are
  drained with `futures::poll!` in one batch (`:4700-4712`).
- **Evidence.** Above; foreground side `worktree.rs:1430-1460`.
- **Why it is fast/lean.** The UI thread never walks the disk; it receives a ready snapshot and a sorted change list,
  and consumers (project panel, file finder, search, collab) recompute only for `UpdatedEntries`. Every consumer
  reads the same snapshot; nothing copies the tree.
- **Cost/limit.** The UI sees a partial tree during the initial scan (file finder results grow as it proceeds);
  ignored directories are invisible to search until expanded; `scan_id` vs `completed_scan_id` must be checked by
  anything needing a settled view.
- **Applies here.** The Workspace snapshot pass already follows the shape (ADR-0002): a change only *marks* its
  Workspace, one pass per burst reads kitty's objects, and `scripts/kitty_workspaces/snapshot_writer.py` is pure
  ("an unchanged Workspace gives the same text and is not written again"), i.e. diff-then-write. kitty's main thread
  plays Zed's foreground thread; the one gap is that the pass itself runs there. [INFERENCE] If a pass's file writes
  ever show in the measurements, the Zed split is: read kitty objects on the main thread (they cannot be read
  elsewhere), hand the plain data to a worker thread that renders and writes.

### 5. Merge bursts: drain everything ready, skip superseded work

- **Mechanism.** Four instances of one rule. (a) FS events: callbacks only append and wake; the stream waits 100 ms
  and takes all (`fs_watcher.rs:88-104`). (b) Git: a queued job is skipped if a later job with the same key is queued
  (`git_store.rs:10423-10438`). (c) Workspace persistence: `serialize_workspace` arms one 200 ms timer only if none is
  armed (`workspace.rs:8041-8056`, `SERIALIZATION_THROTTLE_TIME`, `:178`); item serialization reads its channel with
  `ready_chunks(200)`, dedupes by `item_id`, then sleeps 200 ms (`workspace.rs:8209-8240`). (d) Settings and keymap
  files are watched with a 100 ms latency (`reference/zed/crates/settings/src/settings_file.rs:179`, `220`).
- **Evidence.** Above.
- **Why it is fast.** Work scales with distinct changes per window, not with events; a save storm or `git checkout`
  costs one status refresh.
- **Cost/limit.** Up to the latency in staleness; a crash inside the window loses that window's changes.
- **Applies here.** `change_tracker.py:20-43` (`BURST_S = 0.2`, citing Zed) and `sidebar_push.py` (quiet period plus
  a max wait, so a steady stream cannot starve it: stricter than Zed's fixed throttle). Two Zed refinements fit:
  keyed skipping for the Sidebar's row messages (only the newest row message per OS window matters, so a reader that
  drains its nudge channel should apply only the last), and FS-style "append and wake" for watcher callbacks so a
  callback never does more than mark.

### 6. Register cheap descriptors at start, load on first use, share one in-flight load

- **Mechanism.** Languages register a name, matcher and a `LanguageLoader` closure; the grammar and queries load on
  first use, and concurrent requests join a waiting list (`language_registry.rs:433-458`, `794-870`). Buffers: a
  second `open_buffer` for a loading path clones the `Shared<Task>` (`buffer_store.rs:930-931`). Extensions: the
  installed set is read from `extensions/index.json`, rebuilt only when its mtime is older than the installed dir's
  (`reference/zed/crates/extension_host/src/extension_host.rs:415-450`). Extension resources reach the rest of Zed
  through `ExtensionHostProxy`, a low-layer registry of `Option<Arc<dyn …Proxy>>` slots that higher layers fill
  (`reference/zed/crates/extension/src/extension_host_proxy.rs:23-30`, `201-203`).
- **Evidence.** Above; the active theme is the exception, eagerly loaded "so the user doesn't see the default themes
  while waiting on extensions to load" (`reference/zed/crates/zed/src/zed.rs:2801-2804`).
- **Why it is lean.** Startup cost is proportional to what the first window shows; memory holds only languages
  actually opened.
- **Cost/limit.** First use pays the load (a visible delay the first time a language is opened); the index can be stale
  until the rebuild finishes.
- **Applies here.** `scripts/leader_chord/chord_code.py` (the Leader chord's mode, kept by an mtime-and-size stamp: the same mtime test as Zed's index) and
  `scripts/picker_warmup_watcher.py` (builds the Command table on kitty's first tick so the first open costs about
  1 ms instead of 46-53 ms) are this principle; the warm-up is Zed's eager theme load. Keep warm-ups to the one Picker
  source whose cold build is worth it, as `scripts/pickers/launcher.py:127` states.

### 7. Start-up: spawn what is independent, block only for what the first frame needs, with a budget

- **Mechanism.** Before `app.run`, `main.rs` spawns the session id, installation id, crash handler and system id on
  the background executor (`reference/zed/crates/zed/src/main.rs:359-363`, `395-430`), starts watching the keymap, and
  loads the login-shell environment in the background (`:451-463`). Inside `app.run` the long list of `::init(cx)`
  calls (`:489-779`) mostly registers actions and settings types. Embedded fonts load in parallel via
  `executor.scoped` but block the foreground until done (`main.rs:2279-2301`), because text cannot lay out without
  them. Pickers get an explicit budget: a new Picker blocks up to 4 ms for its first matches ("give the delegate 4ms to
  render the first set of suggestions", `picker.rs:655-659`).
- **Why it is fast.** Blocking is reserved for what the first frame cannot do without, and bounded.
- **Cost/limit.** A long, order-sensitive init list (settings before anything that reads settings); work blocked
  "for a budget" still blocks.
- **Applies here.** ADR-0001 (Rust binary, about 2 ms start vs 84-150 ms for a Python kitten), ADR-0003 (no fork for
  the overlay) and ADR-0004 (one Session tab per tick) are the same rule with measured budgets. The kitty-picker reading
  the `READY_ENV` fd before drawing (`crates/kitty_picker/src/main.rs:22-24`) is Zed's "block only for what the frame
  needs" applied to overlay size.

### 8. Settings: parse once per change into typed values; observers compare before reacting

- **Mechanism.** `recompute_values` merges default → extensions → global → user (+ release channel, OS, profile) →
  server into one `Rc<SettingsContent>`, then calls each registered type's `from_settings` once
  (`settings_store.rs:1395-1440`). Readers call `T::get_global(cx)`, a type-id lookup. Observers diff:
  the workspace recomputes the window title only if `(window_title_format, window_title_separator)` changed
  (`reference/zed/crates/workspace/src/workspace.rs:2143-2160`); the terminal view updates the cursor shape only if it
  differs (`reference/zed/crates/terminal_view/src/terminal_view.rs:656-680`).
- **Why it is fast.** No JSON walking on read; a settings save reaches only observers whose values changed.
- **Cost/limit.** Every setting type is rebuilt on any settings change (cheap per type, linear in types).
- **Applies here.** kitty parses `kitty.conf` itself; the local analogue is the Chord spec (parsed once into a trie
  and cached) and the Picker theme (`scripts/pickers/theme.py`, set per overlay). Where a watcher reacts to kitty
  options or a reload, compare the derived value before redrawing the Sidebar or rebuilding the warm Command table.

### 9. Persistence: one writer thread per database, items serialize themselves, throttled

- **Mechanism.** SQLite in WAL mode; all writes for a file go through one `sqlezWorker` thread; reads use per-thread
  read-only connections (`thread_safe_connection.rs:20-42`, `169-190`, `236-240`, `282-305`). Each domain (workspace,
  terminal, command palette) declares its migrations (`static_connection!`,
  `reference/zed/crates/command_palette/src/persistence.rs:58-71`). Workspaces serialize the pane tree
  (`workspace.rs:8058-8075`) and each item serializes only its own state when dirty: the terminal writes cwd and title
  only if `needs_serialize` and never for task terminals (`terminal_view.rs:2065-2100`); `cleanup` deletes rows of
  items no longer alive.
- **Why it is fast/lean.** No write ever runs on the UI thread or contends with another writer; WAL lets reads proceed
  during writes; clean items cost nothing.
- **Cost/limit.** A process-wide thread per DB file and an async result for every write; `synchronous=NORMAL` can lose
  the last transactions on power loss.
- **Applies here.** Workspace snapshots are per-Workspace files rewritten only when their text changes, and the frecency
  store is JSON written by temp file + rename (`scripts/pickers/frecency.py:1-14`). Both match Zed's "dirty item writes
  its own record". [INFERENCE] The run of a Picker row records frecency synchronously after running it
  (`scripts/pickers/launcher.py:354-374`); Zed queues that write on the `sqlezWorker` thread and dispatches the action
  without waiting for it (`command_palette.rs:748-760`).
  Deferring the record to a zero-delay kitty timer would take the write off the path between Enter and the action's
  first frame; measure first, it is one small file.

### 10. Untrusted extensions: isolated, queued, made to yield, old interfaces adapted

- **Mechanism.** Wasm components in one shared engine; each extension's calls go through its own unbounded call queue
  and run on the tokio runtime (`wasm_host.rs:657-687`); epoch interruption forces a yield after at most one 100 ms
  epoch; compiled code is cached in a bounded LFU/LRU (32 MB). Each WIT version keeps its own bindings and converts
  to the latest types (`wit.rs:93-104`, `234-275`).
- **Why it is lean.** One engine and code cache for all extensions; a looping extension delays only its own queue.
- **Cost/limit.** A 100 ms epoch is "a rough upper bound for how long the extension execution can block on
  `Future::poll`" (`wasm_host.rs:538-541`), not a guarantee; every API version stays compiled in.
- **Applies here.** Not applicable directly (no plugin host). The closest is process isolation: the Picker draws in its
  own process (ADR-0001), so a bug in it cannot stall kitty. The local protocol refuses a version mismatch instead of
  adapting, which is right while both sides ship from one repo.

### 11. Cancellation is drop; late results are checked against the request they answer

- **Mechanism.** `Task` drop cancels (AGENTS.md). An LSP request future sends `$/cancelRequest` from a `defer` guard
  when dropped (`lsp.rs:1589-1600`). Project search keeps `pending_search: Option<Task<…>>`; a new search replaces it
  (`reference/zed/crates/search/src/project_search.rs:256`, `638`). The file finder flips the old search's
  `Arc<AtomicBool>` and allocates a new one (`reference/zed/crates/file_finder/src/file_finder.rs:1350-1353`) and
  stamps each search with a monotonic `search_id`; `set_search_matches` ignores ids older than the latest applied
  (`:1394-1395`). The terminal tags PTY events with an output `generation` and drops events from a replaced emulator
  (`terminal.rs:1634-1641`). The extension engine's epoch ticker exits when its weak engine ref dies (`wasm_host.rs:543-548`).
- **Why it is lean.** Superseded work stops instead of finishing and being thrown away; no explicit cancel API per
  feature.
- **Cost/limit.** Work must check (an atomic load per candidate) or be at an await point to stop; cancellation of
  non-async CPU loops is cooperative only.
- **Applies here.** Load mode's one-tab-per-tick loop (ADR-0004) should hold its remaining ticks in one owned value so
  closing the Target window or a failure drops them all. The Picker is single-threaded and synchronous (below), so it
  needs no cancellation.

### 12. Terminal integration: PTY thread → channel → first event now, then batch → copy under lock at paint → cull

- **Mechanism.** alacritty's IO thread owns the PTY and parses into the shared `Term` (`alacritty.rs:214-237`);
  `ZedListener::send_event` forwards events with their generation (`:380-386`). The UI's event loop processes the
  first event immediately "for lowered latency", then collects for 4 ms or until more than 100 events, keeping only
  the latest `Wakeup`, and applies the batch in one update (`terminal.rs:1414-1480`). At paint, `sync` drains the UI's
  queued `InternalEvent`s under one `lock_unfair` and copies the renderable cells into `last_content`
  (`terminal.rs:2497-2516`, `alacritty.rs:938-981`); selection text is computed lazily (`OnceCell`,
  `terminal.rs:1980-1982`). The element intersects the terminal with the content mask, skips it when invisible, and
  lays out only visible rows (`reference/zed/crates/terminal_view/src/terminal_element.rs:1408-1480`), merging adjacent
  same-style cells into `BatchedTextRun`s (`:96-125`). Hover hyperlink detection is throttled to 100 ms / 5 px
  (`terminal.rs:1624-1625`) and each path-regex search has a time budget, default `path_hyperlink_timeout_ms: 1`
  (`reference/zed/assets/settings/default.json:2355`, checked in
  `reference/zed/crates/terminal/src/alacritty/hyperlinks.rs:312-332`).
- **Why it is fast.** Parsing never runs on the UI thread; a flood of output costs one UI update per 4 ms; the lock
  is held only for the copy; layout is proportional to visible rows; regex work per hover is capped.
- **Cost/limit.** `make_content` copies every visible cell every sync, changed or not; scrollback up to
  `MAX_SCROLL_HISTORY_LINES = 100_000` (`terminal.rs:885-886`) lives in alacritty's grid per terminal.
- **Applies here.** kitty is the emulator, so the data flow itself is not applicable. Two pieces are: draw only the
  visible range and overwrite lines in place (the Picker does both: `crates/picker/src/layout.rs:17-21`,
  `state.visible()`), and give pattern matching over terminal text a hard time budget (relevant to
  `scripts/scrollback-viewer.sh` or any hint/link kitten added later).

### 13. Search: a pipeline of bounded stages, results streamed in order, limits enforced

- **Mechanism.** Open buffers are snapshotted as `Rope` clones (O(1)) so unsaved text is searched
  (`project_search.rs:176-199`). Paths flow from the worktree snapshot through a candidate filter, at most 64
  concurrent buffer opens (`MAX_CONCURRENT_BUFFER_OPENS`, `:174`, bounded channels `:219-246`), and `num_cpus - 1`
  workers, leaving a core free (`:371-393`). Workers finish out of order, but each path's result is a
  `oneshot::Receiver` pushed into an ordered channel, so `ensure_matched_ranges_are_reported_in_order` emits in path
  order (`:636-666`). Hard caps: 5,000 files and 10,000 ranges (`:166-167`), then `SearchResult::LimitReached`. The
  view consumes `ready_chunks(1024)`, unpacking each chunk on the background executor before one UI update
  (`search/src/project_search.rs:657-702`); remote search batches with `AdaptiveBatcher`.
- **Why it is fast/lean.** Memory is bounded by the channel sizes and the caps; the UI sees results in seconds-order
  without waiting for the whole tree; order is deterministic despite parallelism.
- **Cost/limit.** Results past the caps are never shown; one CPU is left idle by design.
- **Applies here.** Not applicable while every Picker source fits in one row file. If a file or project-folder Picker
  source grows past the keystroke budget, the Zed shape is: launcher streams rows, binary matches what has arrived,
  caps are explicit and shown.

### 14. Fuzzy matching: prepare candidates once, prefilter, split across cores, pool matchers, cancel cheaply

- **Mechanism.** `match_strings_async` (`fuzzy_nucleo/src/strings.rs:125-196`): builds a `Query` once (whitespace
  normalised, nucleo `Pattern` with `CaseMatching::Ignore`, the query's `CharBag`, `fuzzy_nucleo.rs:95-116`); splits
  candidates into `num_cpus` contiguous segments; borrows one pooled `nucleo::Matcher` per segment; each worker loop
  (`strings.rs:261-318`) checks the cancel flag (`Relaxed`), rejects by `CharBag` superset, converts to `Utf32Str`
  into a reused buffer, scores with `pattern.indices`, applies a smart-case penalty (`0.9` per mismatched-case
  character, `fuzzy_nucleo.rs:145-154`) and a length penalty (`0.01` per byte, `matcher.rs:5`), and records byte
  positions. After the join: one `Acquire` load of the cancel flag, concat, top-N (`gpui_util/src/lib.rs:630-650`).
  File paths skip the candidate build entirely: they iterate the snapshot's entries with their scan-time `char_bag`
  (`project.rs:7139-7165`), and a segment starts at an offset through `snapshot.files(include_ignored, start)`
  ([INFERENCE] a seek by `EntrySummary`'s file counts, not a walk from the first entry).
- **Why it is fast/lean.** The 64-bit prefilter rejects most non-matches with one AND before any nucleo work; matcher
  scratch memory (nucleo's matrices) is allocated once per thread and reused; segments need no locking; the top-N is
  a selection, not a full sort.
- **Cost/limit.** `CharBag` records only ASCII letters, digits and `-`, and lowercases simply, while nucleo runs with
  `Normalization::Smart`; [INFERENCE] a query letter that a candidate only contains as an accented form (`e` vs `é`)
  sets a bag bit the candidate lacks, so the prefilter can reject a row nucleo would match. Every match carries a
  `Vec<usize>` of positions, computed for all (up to 10,000) matches, not just the visible ones.
- **Applies here.** See the comparison in principle 16.

### 15. The Picker: asynchronous matching, a bounded synchronous wait, confirm-after-update

- **Mechanism.** On each edit `Picker::update_matches_with_options` calls the delegate's `update_matches`, which
  returns a `Task`; the Picker renders the old matches at once, stores both tasks in `PendingUpdateMatches` (so a
  newer query drops both, `picker.rs:1233-1262`), and calls `matches_updated` when the task finishes. Enter while a
  match is pending calls `finalize_update_matches(query, 16 ms)`; if results do not arrive in 16 ms it sets
  `confirm_on_update` and confirms when they do (`picker.rs:1026-1040`), so Enter never acts on a stale list. The
  command palette implements `finalize` with `block_with_timeout` on its result channel
  (`command_palette.rs:682-704`). The file finder adds a 100 ms debounce only when a search is already in flight
  (`file_finder.rs:2262-2274`, `SEARCH_DEBOUNCE`, `:951`): the first keystroke searches immediately, later keystrokes
  while busy are merged; and after a cancelled search it extends the previous matches instead of replacing them if
  the query did not change (`:1396-1404`). Lists are `uniform_list`, which renders only the visible index range
  (`reference/zed/crates/gpui/src/elements/uniform_list.rs:476-498`).
- **Why it is fast.** Typing is never blocked by matching; the 4 ms (open) and 16 ms (Enter) budgets hide the
  asynchrony where it would show.
- **Cost/limit.** Two code paths (sync wait, async completion) and a pending-confirm state; a stale frame between
  keystroke and results.
- **Applies here.** The local Picker does not need this: matching is synchronous inside `State::apply` and
  `kitty_picker::run` draws after each key (`crates/kitty_picker/src/main.rs:144-196`), so Enter always runs a match of
  the current query and there is no stale frame. See principle 16 for the one piece that does apply (coalescing
  pending keys).

### 16. Picker and Command palette compared with `crates/picker`

Ranking in Zed's Command palette (`reference/zed/crates/command_palette/src/command_palette.rs:580-680`): commands
are sorted by `(Reverse(usage), name)`, usage being `(last_invoked, invocations)` from SQLite; after matching,
`matches.sort_by_key` puts every *used* command that matched first, in usage order, ahead of all unused matches, which
keep score order. In other words, history beats match quality. Query aliases (`command_aliases` setting) and
interceptors (`zed://` links, `:`-style commands) can inject rows and may be exclusive (`:340-390`). Locally
(`crates/picker/src/matching.rs:59-60`, `106-129`): rank is `(Reverse(score), Reverse(frecency), title length in
characters)`, stable, so frecency only breaks score ties and the launcher's order breaks the rest.

| Aspect | Zed (`fuzzy_nucleo`, `picker`, `command_palette`, `file_finder`) | This repo (`crates/picker`, `crates/kitty_picker`, `scripts/pickers`) |
|---|---|---|
| Candidate storage | `StringMatchCandidate { id, SharedString, CharBag }` rebuilt per keystroke for the palette (`command_palette.rs:600-616`); file paths borrowed from the worktree snapshot (`project.rs:7139-7165`) | `Row { title, cells, footer: Vec<Field>, frecency }` parsed once from the row file (`protocol.rs:44-70`); `State` owns `Vec<Row>` for the whole open (`state.rs:76-115`) |
| Searched text | one string per candidate | title plus every `search` field, each atom matched field by field, never joined (`matching.rs:1-10`, `165-183`) |
| Prefilter | `CharBag` superset test before nucleo (`strings.rs:285-287`) | none: every row's searched fields go to nucleo |
| Per-keystroke setup | palette: clone all commands, read usage from SQLite on the UI thread (`command_usage`, `:392-414`, called at `:602`), sort, rebuild candidates | `Pattern::reparse` into the kept pattern; `scored`, `haystack`, `indices` buffers reused (`matching.rs:37-48`, `110-128`) |
| Parallelism | `num_cpus` segments on `executor.scoped`, pooled matchers (`strings.rs:149-187`, `matcher.rs:1-52`) | one thread, one `nucleo_matcher::Matcher` kept across keystrokes (`matching.rs:62-77`) |
| Cancellation | `AtomicBool` per candidate + drop of the `Task`; file finder `search_id` rejects stale results | none needed: synchronous, one key fully applied before the next is read |
| Debounce / coalescing | file finder: 100 ms only while a search is in flight | none: `event::read()` then filter then draw, per event |
| Case | nucleo `Ignore`; uppercase query letters only penalise (`0.9^mismatches`) | nucleo `CaseMatching::Smart`: an uppercase query letter must match case (`matching.rs:112`) |
| Length | `-0.01 * bytes` in the score | tie-break on title characters after score and frecency |
| Top-N | `select_nth_unstable` to 10,000 (palette) or 100 (file finder) | full stable sort of all matches; all are scrollable and counted (`2/203`) |
| Highlights | positions for every match, at match time | only for rows in view, recomputed when the view changes (`matching.rs:131-162`, `state.rs:264-267`) |
| Empty query | first `max_results` candidates, no positions | all rows in the launcher's (frecency) order (`matching.rs:113-116`) |
| First frame | block up to 4 ms for first matches | `State::new` filters synchronously before the first draw (`main.rs:153-155`) |
| Enter while matching | wait ≤ 16 ms, else confirm when results arrive | not possible: matches always current |
| Rendering | `uniform_list`, visible range only | `layout::frame` over `state.visible()`, lines overwritten in place |
| Usage store | SQLite `command_invocations`, written on the `sqlezWorker` thread after dispatch | JSON usage store per Picker source, zoxide-style decay, atomic rename, written after the run (`frecency.py:1-14`) |
| Budget evidence | none stated for the palette | `crates/picker/benches/keystroke.rs:1-7`: 1 ms at 200 rows, 4 ms at 5,000 per keystroke including layout |

- **What the local Picker already does better.** Highlights only the visible rows (Zed computes positions for up to
  10,000 matches); keeps candidates and scratch buffers across keystrokes (Zed's palette rebuilds candidates and hits
  SQLite on every keystroke); multi-field matching without joining fields; synchronous matching removes the stale-
  frame and pending-confirm machinery entirely.
- **Worth adopting.**
  1. Coalesce queued input before refiltering (Zed's "drain what is ready" from principle 5; the terminal's
     first-event-now-then-batch from principle 12). In `kitty_picker::run`, after `event::read()`, apply every event
     for which `event::poll(Duration::ZERO)` is true before drawing; a paste or fast typing then costs one filter
     and one frame instead of one per character. Cost: a few lines and a loop over `Outcome`s (a `Run` or `Close` must
     still end the loop at once).
  2. A per-row prefilter, if the 5,000-row budget is ever missed: compute a `u64` bag over a row's searched fields at
     parse time and skip rows whose bag is not a superset of the positive atoms' characters. It is a necessary
     condition for every positive atom kind (fuzzy, `'exact`, `^prefix`, `suffix$`) and must ignore negative atoms.
     Cost: the normalisation hole in principle 14; restrict the bag to ASCII and treat any non-ASCII query
     character as "no prefilter" so the flag can be wrongly set, never wrongly clear.
  3. Case as a penalty rather than a filter is a behaviour choice worth making deliberately: Zed's comment
     (`fuzzy_nucleo.rs:79-85`) explains that smart-case *rejection* hides `"Editor: Backspace"` from
     `editor: backspace`-style queries. Command titles here are lowercase descriptions, so the local risk is small.
  4. Query history (Up at the first row recalls past queries, `command_palette.rs:527-560`) and aliases are
     cheap features for the Command palette if wanted; both live in the delegate, not the matcher.
- **Not worth adopting here.** Multi-threaded segments, pooled matchers, cancel flags and async result delivery: they
  exist for 100k-path worktrees. With rows built once per open and a measured single-threaded budget, threads would add
  spawn cost to a binary whose case for existing is a 2 ms start (ADR-0001). [INFERENCE] Neither implementation
  narrows the next search to the previous matches when the query only grows; that is valid only when the edit appends
  to a positive fuzzy atom (a growing `!negative` atom widens the set), and is the next step if the 4 ms budget at
  5,000 rows is threatened.

## Anti-patterns they avoid

- **A second copy per feature.** Buffers are opened once per path and held weakly (`buffer_store.rs:36-41`,
  `84-87`); search snapshots open buffers as O(1) `Rope` clones (`project_search.rs:176-188`); the file finder reads
  candidates out of the worktree snapshot (`project.rs:7139-7165`).
- **Disk or process IO on the UI thread.** Scanning, LSP stdio, PTY parsing, SQLite writes, extension calls all run
  elsewhere (`worktree.rs:5429-5498`, `lsp.rs:604-690`, `alacritty.rs:214-237`, `thread_safe_connection.rs:282-305`,
  `wasm_host.rs:676-687`). Exceptions are deliberate and bounded: fonts (`main.rs:2279-2301`), the extension index
  (`extension_host.rs:415-425`), picker first results (4 ms). One unbounded exception: the palette's usage query per
  keystroke (`command_palette.rs:392-414`).
- **Per-event work for bursty sources.** FS events, terminal output, git jobs, workspace saves are all merged
  (principle 5, `terminal.rs:1414-1480`).
- **Unbounded buffers on input.** Incoming RPC queue 256, encode buffer shrunk to 1 MiB, search caps 5,000/10,000,
  compile cache 32 MB, terminal scrollback capped at 100,000 lines (`peer.rs:127-130`, `message_stream.rs:10`,
  `project_search.rs:166-167`, `wasm_host.rs:966-969`, `terminal.rs:885-886`).
- **Finishing superseded work.** Drop-to-cancel tasks, LSP `$/cancelRequest` on drop, keyed git job skipping, search id
  checks (principle 11).
- **Strong reference cycles between features.** Stores and async continuations hold `WeakEntity`; handlers resolve
  entities through weak handles (`proto_client.rs:180-183`, AGENTS.md:67).
- **Stringly settings reads.** Typed once per change, read by type id (`settings_store.rs:95-101`).
- **Breaking old extensions.** Old WIT versions are adapted, not rejected (`wit.rs:262-275`).

## Further reading

- `reference/zed/AGENTS.md` — entity, task and concurrency rules in one page.
- `reference/zed/crates/fuzzy_nucleo/src/strings.rs`, `fuzzy_nucleo.rs`, `matcher.rs`, `paths.rs` — the matcher this
  repo's Picker is closest to; `benches/match_benchmark.rs` for how they benchmark it.
- `reference/zed/crates/picker/src/picker.rs:164-400` — the full `PickerDelegate` surface (confirm, secondary confirm,
  preview, footer, persistence).
- `reference/zed/crates/command_palette/src/command_palette.rs:196-760` — usage ranking, query history, interceptors.
- `reference/zed/crates/file_finder/src/file_finder.rs:1261-1440`, `2200-2300` — cancellation, stale-result
  rejection, in-flight debounce, history-first ranking.
- `reference/zed/crates/worktree/src/worktree.rs:4494-5540` — the scanner end to end; `worktree_tests.rs:3897-4060`
  for the randomized tests.
- `reference/zed/crates/fs/src/fs_watcher.rs:39-106`, `fs.rs:1593-2360` — event coalescing and the fake.
- `reference/zed/crates/project/src/project_search.rs` — the staged search pipeline and `AdaptiveBatcher`.
- `reference/zed/crates/terminal/src/terminal.rs:1414-1480`, `2497-2516` and
  `reference/zed/crates/terminal_view/src/terminal_element.rs:1408-1480` — terminal batching, copy and culling.
- `reference/zed/crates/sqlez/src/thread_safe_connection.rs`, `reference/zed/crates/workspace/src/persistence.rs` —
  persistence.
- `docs/reference/zed-text-data-structures.md` — sum_tree, rope and the incremental display map that the snapshots
  above are built from.
