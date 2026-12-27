# GPUI runtime: one owner, deferred effects, two-frame rendering

How Zed's UI framework lets many features share state on one thread without locks, redraw only what changed, keep caches bounded, and keep the main thread free. Scope is `reference/zed/crates/gpui/src/` (app, entity map, executors, window frame lifecycle, elements, views, scene, text system, atlas, keymap, globals) plus the crates it delegates to: `reference/zed/crates/scheduler/` (tasks, test scheduler), `reference/zed/crates/gpui_platform/`, `gpui_linux/`, `gpui_apple/`, `gpui_wgpu/` (platform, renderer, atlas). Upstream commit: `dae18d9` (`git -C reference/zed rev-parse --short HEAD`). Paths below are relative to this repo; `gpui/` abbreviates `reference/zed/crates/gpui/src/`, `sched/` abbreviates `reference/zed/crates/scheduler/src/`, and a bare `gpui_wgpu/`, `gpui_apple/`, `gpui_linux/` or `gpui_platform/` abbreviates `reference/zed/crates/<that crate>/`.

## Primitives

**EntityMap + `Entity<T>` / `WeakEntity<T>`**: `gpui/app/entity_map.rs:57-91`, `:515-560`, `:847-925`.
- What: every model and view lives in `entities: SecondaryMap<EntityId, Box<dyn Any>>` owned by `App`. A handle is an `EntityId` (slotmap key) plus a `Weak` to the shared `EntityRefCounts { counts: SlotMap<EntityId, AtomicUsize>, dropped_entity_ids: Vec<EntityId> }`. The handle "doesn't truly _own_ the state" and gives access "only when a reference to an `App` is available" (`gpui/_ownership_and_data_flow.rs:16-18`).
- Invariants: an entity is either in the map or leased onto the stack (`lease_inner` removes it, `end_lease_inner` puts it back, `:295-307`); a second lease or a read during a lease panics with "cannot update X while it is already being updated" (`:310-313`); a lease dropped without `end_lease` panics (`:335-341`). Last strong drop pushes the id onto `dropped_entity_ids` (`:440-455`); the value is dropped later inside `flush_effects`, never inside `Drop`.
- Cost: lookup is a slotmap index; a handle clone/drop is one atomic add under a read lock. No per-entity `RefCell`/`Mutex`.

**Effect queue**: `gpui/app.rs:990` (`pending_effects: VecDeque<Effect>`), `:1038-1039` (dedupe sets), `:1067` (`pending_updates`), `:3755-3777` (`enum Effect { Notify, Emit, RefreshWindows, NotifyGlobalObservers, Defer, EntityCreated }`).
- Invariants: effects run only when the outermost `update` finishes (`:1570-1575`); `Notify` and `NotifyGlobalObservers` are queued at most once per key until applied (`:2379-2395`); `Emit` payloads live in a per-app `event_arena` cleared when the queue drains (`gpui/app/context.rs:739-753`, `gpui/app.rs:2463`).

**SubscriberSet + `Subscription`**: `gpui/subscription.rs:14-39`, `:53-162`, `:259-306`.
- What: `BTreeMap<EmitterKey, BTreeMap<usize, Subscriber>>` behind `Rc<RefCell<..>>`; each subscriber has a shared `Cell<SubscriberState>` (`Pending | Active | Dropped`). `Subscription` is `#[must_use]` and holds one boxed unsubscribe closure.
- Invariants: a new subscriber is `Pending` and skipped by `retain` until activated (activation is itself deferred, `gpui/app.rs:1630-1634`); dropping the `Subscription` removes it; `detach()` forgets the closure, so it lives until the emitter is released.

**Task + executors**: `sched/executor.rs:433-461` (`Task<T>`), `:609-617` (`detach`), `:375-431` (`DedicatedExecutor`); `gpui/executor.rs:19-33`, `:118-186`, `:316-487`.
- What: `Task` wraps `async_task::Task`; `#[must_use]`, "If you drop a task it will be cancelled immediately" (`sched/executor.rs:437`). `ForegroundExecutor` is `!Send` (`not_send: PhantomData`) and runs on the main thread; `BackgroundExecutor` feeds a worker pool; `Scope` runs borrowing tasks and on drop "synchronously waits for their futures to be destroyed" (`gpui/executor.rs:147-151`).
- Cost: one allocation per spawned future; cancellation is dropping the handle.

**Priority**: `sched/scheduler.rs:37-70`. `High`/`Medium`/`Low` carry weights 60/30/10 for weighted random pick "to prevent starvation"; `RealtimeAudio` gets its own thread.

**TestScheduler**: `sched/test_scheduler.rs:34-91`, `:310-419`, `:599-659`, `:744-807`.
- What: a single-threaded scheduler that owns every runnable (foreground "sessions" and background) and a fake clock with a sorted timer list. Each `step` fires elapsed timers or runs one runnable chosen by seeded RNG, weighted by priority, keeping FIFO order within a session (`:346-406`).
- Defaults: `randomize_order: true`, `allow_parking: false`, `timeout_ticks: 1..=1000` (`:761-771`).

**WindowInvalidator**: `gpui/window.rs:131-228`. `Rc<RefCell<{ dirty, draw_phase, dirty_views: FxHashSet<EntityId>, update_count, platform_waker }>>` shared between `App` and the window. `invalidate_view` records the view and, only outside a draw, sets `dirty` and calls the platform waker once on the clean-to-dirty edge (`:177-202`).

**Arena / `ArenaBox` / `ElementArenaScope` / `ArenaClearNeeded`**: `gpui/arena.rs:22-257`, `gpui/window.rs:341-497`.
- What: a bump allocator of fixed-size chunks (1 MiB each for both the element and the event arena, `gpui/app.rs:1186-1187`) plus a `Vec` of `(ptr, drop_fn)` so values are dropped on clear. `ArenaBox` carries an `Rc<Cell<bool>>` validity flag checked on every deref (`gpui/arena.rs:232-257`).
- Invariants: `clear` is deferred while `scope_depth > 0` (nested draw, `:133-148`); clearing replaces the validity flag so stale boxes panic instead of reading freed memory (`:150-158`); an allocation larger than a chunk panics (`:209-213`). Chunks are kept after clear: capacity is the high-water mark.

**Frame (rendered / next)**: `gpui/window.rs:1053-1101`, `:1141-1225`. Two instances per window. Everything a frame produces is a flat `Vec` (hitboxes, mouse listeners, input handlers, tooltips, cursor styles, deferred draws, painted images) plus `element_states: FxHashMap<(GlobalElementId, TypeId), ElementStateBox>`, a `DispatchTree` and a `Scene`. `PrepaintStateIndex` and `PaintIndex` are tuples of `Vec` lengths: positions into those arrays.

**ViewElement cache**: `gpui/view.rs:249-329`, `:519-655`. Per entity-backed view: `ViewElementState { prepaint_range, paint_range, cache_key { bounds, content_mask, text_style, opacity }, accessed_entities }`, stored as element state of the view's global id.

**Scene**: `gpui/scene.rs:41-68`, `:220-335`, `:396-434`; `gpui/bounds_tree.rs:1-20`. Struct-of-arrays: one `Vec` per primitive kind (`shadows`, `quads`, `paths`, `underlines`, three sprite kinds, `surfaces`, `native_views`) plus `paint_operations` (the replay log). Draw order comes from a `BoundsTree` of 8-entry pages ("Eight lanes of each coordinate fit in two 16-byte aligned vectors", `bounds_tree.rs:1-3`).

**LineLayoutCache**: `gpui/text_system/line_layout.rs:669-704`, `:721-950`. Two `FrameCache`s (`previous_frame`, `current_frame`), each `FxHashMap<Arc<CacheKey>, Arc<LineLayout>>` plus `used_lines: Vec<Arc<CacheKey>>`; key is `(text, font_size, runs, wrap_width, max_lines, force_width)` (`:995-1003`). `LineLayoutIndex` carries `font_generation`.

**Text side caches**: `gpui/text_system.rs:234-241` (`font_ids_by_font`, `font_metrics`, `raster_bounds` under `RwLock`; `wrapper_pool` of `CharWidthCache` per `(font, size)`); `gpui/text_system.rs:641-698` (`WindowTextSystem` per-window font-id cache reset on generation change); `gpui/text_system/line_wrapper.rs:39-47` (`CharWidthCache { ascii: [Option<Pixels>; 128], other: FxHashMap<char, Pixels> }`); `gpui/window.rs:1447-1511` (`WindowGlyphCache`, cap `MAX_GLYPH_CACHE_ENTRIES = 16_384`).

**PlatformAtlas / AtlasState**: `gpui/platform.rs:1879-1883` (`AtlasKey::{Glyph, Svg, Image}`), `:1923-1944` (trait), `:1962-2060` (`AtlasState { tiles_by_key: FxHashMap<AtlasKey, AtlasTile>, glyphs_invalidated, backend }`), `:2205-2256` (`AtlasTile { texture_id, tile_id, padding, bounds }`, `TileId` = serialized `etagere::AllocId`). Backends: `reference/zed/crates/gpui_wgpu/src/wgpu_atlas.rs:18-24` (1024x1024 pages, `DEDICATED_TEXTURE_THRESHOLD = 512`, `MAX_PACKED_TILES_PER_TEXTURE = 16_384`), `reference/zed/crates/gpui_apple/src/metal_atlas.rs`.

**WindowImageAtlasCache**: `gpui/window.rs:1228-1438`. Tracks resident image tiles with `last_used_frame`; inactive image bytes capped at `MAX_INACTIVE_IMAGE_ATLAS_BYTES = 64 * 1024 * 1024`, evicted oldest texture group first.

**InstanceBufferPool** (Metal): `reference/zed/crates/gpui_apple/src/metal_renderer.rs:47-117`, `:1534-1558`. Pool of equal-size GPU buffers (default 2 MiB), max 256 MiB; a buffer of the wrong size is not returned to the pool.

**DispatchTree / Keymap / ActionRegistry**: `gpui/key_dispatch.rs:66-128`, `:264-308`, `:483-572`; `gpui/keymap.rs:11-280`; `gpui/keymap/binding.rs:10-13`, `:112-124`; `gpui/action.rs:234-304`. The dispatch tree is a `Vec<DispatchNode>` with parent indices rebuilt every frame; `DispatchNodeId` is "**not** stable between frames" (`key_dispatch.rs:66-67`). The keymap is a `Vec<KeyBinding>` in insertion order with `binding_indices_by_action_id` and a `KeymapVersion` bumped on every change.

**TaffyLayoutEngine LayoutCache**: `gpui/taffy.rs:134-180`. Layout nodes survive between frames keyed by element-id path so "Taffy's layout cache can skip subtrees whose styles and children didn't change"; unrequested nodes go on `free_nodes` and are reused before allocating.

**Globals**: `gpui/global.rs`, `gpui/app.rs:2880-2897`. One value per `TypeId`; `update_global` leases it out of `globals_by_type` and queues `NotifyGlobalObservers` when it is returned.

**FramePacer**: `gpui/window.rs:1631-1689`. Keeps throttled frames on cadence; minimum interval is the max of the inactive, low-power and thermal intervals that apply.

## Principles

### 1. One owner holds all state; handles resolve through it, and mutation leases the value out

- **Mechanism**: `App` owns the entity map. `update_entity` wraps `self.update(..)`, removes the boxed value from the map (`lease_erased`), calls the closure with `&mut T` and a `Context<T>` that derefs to `&mut App`, then reinserts it (`gpui/app.rs:3604-3616`, `:3667-3683`). Because the entity is physically out of the map during its own update, the closure can freely update *other* entities through the same `&mut App`, and re-entering the same one is a loud panic (`gpui/app/entity_map.rs:310-313`). Globals use the same lease (`gpui/app.rs:2880-2897`).
- **Evidence**: `gpui/app/entity_map.rs:164-199` ("Move an entity to the stack."), `:295-307`; `gpui/_ownership_and_data_flow.rs:1-34`; upstream rule "Trying to update an entity while it's already being updated must be avoided as this will cause a panic" (`reference/zed/AGENTS.md:65`).
- **Why it is fast/lean**: no lock, no `RefCell` borrow flag per object, no ownership cycles between views (a parent holds `Entity<Child>`, the child holds a `WeakEntity<Parent>` or nothing). Rust's borrow checker sees one `&mut App`, so cross-entity mutation needs no interior mutability.
- **Cost/limit**: single-threaded by construction (`App` is reached through `Rc<AppCell>`, `gpui/app/async_context.rs:22-33`); a re-entrant update is a runtime panic, not a compile error; reads go through a `Box<dyn Any>` downcast.
- **Applies here**: kitty's `Boss` is our `App`: scripts and watchers should hold kitty window/tab ids (handles) and resolve them through the boss on each use, never cache `Window` objects across ticks. `scripts/kitty_workspaces/change_tracker.py` already keeps one owner for snapshot state and hands the Sidebar a pushed copy of rows; keep it that way, and treat "id no longer resolves" as a normal outcome (GPUI's `WeakEntity::update` returns `Result`, `gpui/app/entity_map.rs:886-925`).

### 2. Side effects are queued and delivered when the outermost update ends

- **Mechanism**: `App::update` increments `pending_updates`; only the call that brings it back from 1 runs `flush_effects` (`gpui/app.rs:1557-1575`). `cx.notify()`, `cx.emit()`, `defer`, global updates and entity creation all push an `Effect`. `flush_effects` loops: release dropped entities (calling release listeners), release dropped focus handles, pop one effect, apply it; repeat until empty, then schedule a frame for each dirty window and clear the event arena (`:2400-2468`). Duplicate `Notify`s for one entity collapse via `pending_notifications` (`:2379-2395`). Observers registered during a flush are `Pending` until a deferred activation, so they never see the event that was in flight when they subscribed (`:1630-1634`, `gpui/subscription.rs:60-106`).
- **Evidence**: doc comment "Effects can themselves cause effects, so we continue looping until all effects are processed" (`gpui/app.rs:2397-2399`); `apply_notify_effect` iterates a clone of the subscriber set and retains by return value (`:2526-2532`, `gpui/subscription.rs:126-162`).
- **Why it is fast/lean**: no observer runs while its emitter is mid-update, so observers can read the emitter; N notifies in one update cost one observer pass; event payloads are bump-allocated and freed in one reset.
- **Cost/limit**: observers see state after the whole update, not each intermediate value; an effect loop can in principle cycle forever (an observer that always re-notifies) and nothing bounds it.
- **Applies here**: ADR-0002 already turns `on_tab_bar_dirty` into "mark the Workspace, arm one timer per burst". Adopt GPUI's two refinements in `change_tracker.py`/`kitty_workspaces_watcher.py`: dedupe pending work by key (a set of Workspace names, not a list of events), and never push to the Sidebar or write a snapshot from inside a kitty callback; record, then deliver from the one timer callback, looping until no new marks appeared during the pass.

### 3. Registrations and background work are values whose drop cancels them

- **Mechanism**: `Subscription` runs its unsubscribe closure on drop (`gpui/subscription.rs:300-306`); `detach()` is the explicit opt-out (`:275-280`). `Task` is `#[must_use]` and cancels on drop (`sched/executor.rs:433-440`). `Context::spawn` hands the future a `WeakEntity<T>` of its owner (`gpui/app/context.rs:225-233`), so a long task never keeps its view alive. Observers capture the observed entity weakly and remove themselves when it is gone (`gpui/app.rs:1644-1655`). Release of an entity removes its observers, listeners and window invalidators (`:2473-2490`).
- **Evidence**: `reference/zed/AGENTS.md:73-83` ("If this task is dropped, then its work is cancelled"); `reference/zed/AGENTS.md:133` (subscriptions stored in `_subscriptions: Vec<Subscription>`).
- **Why it is fast/lean**: closing a view drops its fields, which cancels its tasks and subscriptions with no explicit teardown code, and superseded work (a task replaced in a field) stops consuming CPU.
- **Cost/limit**: forgetting to store a `Task` silently cancels it (mitigated by `#[must_use]`); `detach` leaks by design until the emitter dies.
- **Applies here**: Python timers from `fast_data_types.add_timer` (`scripts/kitty_float/host.py:300-304`) and the Sidebar's push listener are registrations; wrap each in an object whose `close()` (or context-manager exit) cancels it, owned by the thing it serves, so a closed Drawer or Sidebar cannot leave a timer firing against vanished windows.

### 4. Invalidation is scoped by what the last frame actually read

- **Mechanism**: during a draw every `read`/`lease` of an entity records its id in `AccessedEntities` (innermost scope, `gpui/app/entity_map.rs:63-83`, `:287-302`). At the end of the draw the window subscribes to exactly that set (`gpui/window.rs:4367-4377` → `gpui/app.rs:1601-1628`, `window_invalidators_by_entity`, `tracked_entities`). `App::notify(id)` looks up only windows whose tracked set contains `id`; if none, it just queues the `Notify` effect for observers (`gpui/app.rs:3443-3478`). A hit calls `WindowInvalidator::invalidate_view`, which inserts the id into `dirty_views` and wakes the platform once (`gpui/window.rs:177-202`). At the next draw, `mark_view_dirty` walks from that view to the root through the dispatch tree, stopping at the first ancestor already marked (`gpui/window.rs:2860-2872`).

  The whole path of one `cx.notify()`, in order:
  1. `Context::notify` calls `App::notify(entity_id)` (`gpui/app/context.rs:216-218`).
  2. `App::notify` filters the entity's window invalidators through `tracked_entities` (what each window read in its last draw) (`gpui/app.rs:3444-3463`).
  3. No live window: push `Effect::Notify` once (deduped by `pending_notifications`) so observers run at flush (`:3465-3469`).
  4. Live window: `invalidate_view` adds the id to `dirty_views`, flips `dirty`, queues `Effect::Notify`, and calls the platform waker only on the clean-to-dirty edge (`gpui/window.rs:177-202`). During a draw it records the view but does not re-dirty the window.
  5. End of the outermost update: `flush_effects` runs observers, then calls `schedule_frame()` on each dirty window (`gpui/app.rs:2452-2461`).
  6. Next vsync: `draw` turns `dirty_views` into dirty ancestors (`gpui/window.rs:4379-4385`, `:2860-2872`), re-renders from the root, and every cached view not in that set replays its old output (Principle 7).
  7. End of draw: the accessed-entity set is recorded again, so step 2 sees the new subscription set (`gpui/window.rs:4339`, `:4367-4377`).
- **Evidence**: comment "`window_invalidators_by_entity` is monotonic ... Filter through `tracked_entities` to keep invalidation tight to windows that actually display this entity right now" (`gpui/app.rs:3451-3454`); `View` doc: "`cx.notify()` on that entity re-renders only this view's subtree" (`gpui/view.rs:197-203`).
- **Why it is fast/lean**: a model change in a background panel does not redraw windows that never read it; the dirty-ancestor walk is O(depth) and amortised O(1) per frame because it stops at already-dirty views.
- **Cost/limit**: a hash insert on every entity read during draw; correctness depends on every read going through the map (it does, by construction).
- **Applies here**: the Sidebar redraws on every select wake (`scripts/kitty_workspaces/sidebar_app.py:98-113`) even when the pushed rows equal what it shows. Keep the last `SidebarView` and skip `screen.show` when the new view is equal; equally, the watcher should push rows only when the rows for that OS window changed since the last push.

### 5. Per-frame objects live in a bump arena that is reset once per frame

- **Mechanism**: `AnyElement` is `ArenaBox<dyn ElementObject>`, allocated with `with_element_arena(|arena| arena.alloc(..))` (`gpui/element.rs:665-681`). `Window::draw` enters an `ElementArenaScope` and returns a `#[must_use] ArenaClearNeeded` token; the caller clears after presenting (`gpui/window.rs:4186-4196`, `:4362-4364`, `:465-497`). The element module doc states the contract: "Before the start of the next frame, the entire element tree and any callbacks they have registered with GPUI are dropped" (`gpui/element.rs:12-14`).
- **Evidence**: `gpui/arena.rs:55-79` (bump with integer-address bounds check), `:150-158` (`force_clear` resets chunk offsets and swaps the validity flag), `:194-215` (new chunk on overflow); `gpui/window.rs:380-393` explains why teardown lives in `Drop` ("a panic ... would leave the scope depth permanently elevated and defer every future clear, leaking memory unboundedly").
- **Why it is fast/lean**: building a tree of thousands of elements per frame is a pointer bump each instead of a malloc/free pair; freeing is one pass over the drop list; memory is reused at its high-water mark.
- **Cost/limit**: `unsafe` and raw pointers; an element larger than the 1 MiB chunk panics; capacity never shrinks; a stale `ArenaBox` panics at runtime rather than failing to compile.
- **Applies here**: the Rust Picker builds a fresh `Frame { lines: Vec<Vec<Span { text: String }>> }` on every key (`crates/picker/src/layout.rs:104-159`), one `String` per span. If a profile shows allocation matters, keep the frame's buffers and `clear()` them per draw (strings truncated, not dropped) rather than introducing an arena. Not applicable to the Python kittens.

### 6. Two frames swap; the next frame is built by replaying index ranges of the previous one

- **Mechanism**: a window keeps `rendered_frame` and `next_frame`. After drawing into `next_frame`, `finish` moves only the element states that this frame accessed out of the old frame (`gpui/window.rs:1215-1225`), the frames are swapped, and the new `next_frame` is cleared but keeps its capacity (`:4288-4296`, `:1141-1168`). A cached subtree records `prepaint_index()`/`paint_index()` before and after it ran (`:4788-4797`, `:4851-4864`); reusing it appends the old slices to the new vectors (`reuse_prepaint`, `reuse_paint`, `:4799-4914`), re-numbers dispatch nodes with `ReusedSubtree::refresh_node_id` (`gpui/key_dispatch.rs:93-113`, `:264-308`), and replays the scene's paint-operation log (`gpui/scene.rs:286-304`).

  One frame, in order (`gpui/window.rs:4186-4365`):
  1. Enter the element arena scope; apply pending dirty views; clear accessed-entity tracking; reset `dirty` (`:4194-4205`).
  2. If the scale factor changed, evict old-scale glyphs and SVGs from the atlas and clear the glyph cache; otherwise clear the glyph cache only if the atlas reports glyph invalidation (`:4229-4241`).
  3. `draw_roots`: request layout, prepaint and paint into `next_frame`, reusing ranges of `rendered_frame` for clean cached views (`:4242`).
  4. Hand the platform the last registered input handler, by `take()` so `Vec` lengths (and cached indices) survive (`:4257-4274`).
  5. Clear the layout engine, swap the text system's two layout frames, carry accessed element states forward, sort the scene (`:4286-4288`).
  6. Swap `rendered_frame` and `next_frame`, clear the new `next_frame`, finish the image atlas cache's frame (`:4293-4300`).
  7. Run focus listeners if the focus path changed, record accessed entities, set `needs_present`, and return the `ArenaClearNeeded` token (`:4305-4364`).
  8. The frame callback calls `draw`, then `present` (hands `rendered_frame.scene` to the renderer, `:4388-4405`), then clears the arena with the token (`:2372-2375`).
- **Evidence**: draw comment on input handlers: "Use .take() instead of .pop() to preserve Vec length, so that cached paint_range indices remain valid for reuse_paint on the next frame" (`gpui/window.rs:4257-4261`).
- **Why it is fast/lean**: buffers are reused across frames; element state is garbage-collected by "not touched last frame" with no separate GC; an unchanged subtree costs a slice copy, not a render, layout and paint.
- **Cost/limit**: indices into the previous frame are only valid for one frame, so every reusable output must be an append-only `Vec` and positions must be preserved (hence `Option` slots taken, not popped); bugs here are subtle (the comment cites issue #50456).
- **Applies here**: the Picker's `Screen::draw` rewrites every line on every key (`crates/kitty_picker/src/main.rs:311-334`). `Frame` already derives `PartialEq`; keep the previous `Frame` and emit `MoveTo` + spans only for lines whose `Line` differs, falling back to a full draw after resize (the existing `clear` flag). Same for `screen_frame(view)` in the Sidebar (`scripts/kitty_workspaces/terminal.py:85-87`). [INFERENCE] kitty already diffs cells on its side, so the gain is bytes over the pty and parse work in kitty, which matters most on a long Picker.

### 7. A clean view skips render, layout, prepaint and paint entirely, but only when opted in

- **Mechanism**: `Entity::cached(style)` (`gpui/view.rs:249-261`) lays the view out from the given style without rendering it (`request_layout_view`, `:479-502`). In prepaint, if the stored `ViewElementCacheKey` (bounds, content mask, text style, opacity bits) matches, the view is not in `dirty_views` and the window is not `refreshing`, it calls `reuse_prepaint` and restores the view's previously accessed entities so the window stays subscribed (`:535-560`); otherwise it renders inside `detect_accessed_entities` and stores the new ranges (`:562-587`). Paint mirrors this with `reuse_paint` (`:607-655`).
- **Evidence**: "Caching requires a definite size: a cached view is laid out from `style` and is *not* measured from its contents" (`gpui/view.rs:252-256`); "caching is only sound for entity-backed views, where [`Context::notify`] is the contract that busts the cache" (`:304-308`).
- **Why it is fast/lean**: in a window of many panes only the panes whose entities notified are rebuilt; everything else is a few `Vec::extend` calls.
- **Cost/limit**: the composer must know the size up front; a view that reads state without being notified shows stale output (the notify contract is on the programmer); `Window::refresh` (`gpui/window.rs:3031-3036`) and inspector picking bypass the cache.
- **Applies here**: the Which-key popup's box (`crates/which_key/src/layout.rs`, `frame`) is a pure function of (level, largest box, overlay size). Memoise the laid-out box per level within one popup so stepping back up a level redraws from cache; the key is explicit, like `ViewElementCacheKey`. Measure first: the trie is small.

### 8. Text layout caches are keyed by content and bounded by what the last frame used

- **Mechanism**: `layout_line` probes `current_frame` with a borrowed `CacheKeyRef` (no allocation on hit), then moves an entry from `previous_frame` if present, else shapes and inserts (`gpui/text_system/line_layout.rs:874-933`). `finish_frame` swaps the two frames, keeps from the old one only layouts still referenced elsewhere (`Arc::strong_count > 1`), and drops the rest (`:656-667`, `:775-791`). Reused view subtrees re-register their lines with `reuse_layouts(range)` (`:732-760`). A font database change bumps `font_generation`; every entry point compares it and resets the whole cache on change, and stale `LineLayoutIndex` ranges become no-ops (`:721-737`, `:935-950`).
- **Evidence**: comment "Text that kept its measurement isn't shaped again, so the layouts it holds must stay cached" (`line_layout.rs:782-783`); per-window font-id cache reset on generation change (`gpui/text_system.rs:679-698`); dense ASCII width table (`gpui/text_system/line_wrapper.rs:39-47`, `:561-565`); wrapper char-width caches pooled per `(font, size)` (`gpui/text_system.rs:519-534`).
- **Why it is fast/lean**: shaping (the expensive platform call) runs once per distinct (text, font runs, size); memory is bounded by two frames' worth of visible text plus whatever callers still hold, with no LRU bookkeeping.
- **Cost/limit**: text that disappears for one frame and returns is reshaped; the process-wide `raster_bounds` and `font_metrics` maps (`gpui/text_system.rs:236-238`) have no eviction [INFERENCE: none found besides generation reset].
- **Applies here**: Picker rows never change after the row file is read (`crates/picker/src/state.rs:1-10`). Compute each row field's display width (`text_width`, `crates/picker/src/layout.rs:570`) once at load and store it with the row, instead of per draw; highlights are already computed for rows in view only (`state.rs:343-347`).

### 9. Glyphs and images are packed into shared GPU atlases keyed by what they render

- **Mechanism**: `AtlasState::get_or_insert_with(key, build)` returns the existing tile or rasterizes once and packs it with `etagere` (`gpui/platform.rs:2012-2033`). Textures are 1024x1024 pages per kind (monochrome, polychrome, subpixel); tiles larger than 512 px get a dedicated texture (`gpui_wgpu/src/wgpu_atlas.rs:18-28`, `:389-420`); freed textures go on a free list (`:359-379`). Uploads are staged in `pending_uploads` and written in one pass before the frame (`:121-123`, `:524-555`). A window-local `WindowGlyphCache` (`FxHashMap<RenderGlyphParams, CachedGlyph>`) skips the atlas lock on hits and is cleared wholesale at 16,384 entries or when the atlas reports glyph invalidation (`gpui/window.rs:1447-1511`, `:4229-4241`). Images: inactive tiles beyond 64 MiB are evicted oldest-group-first (`:1228-1250`, `:1312-1400`).
- **Evidence**: `AtlasInvalidationFlag` (atomic, "Returns `true` if the atlas was cleared or any glyph tile was removed since the last call", `gpui/platform.rs:1936-1938`, `:1962-1973`); scale-factor change evicts glyphs of the old scale and all SVGs (`gpui/window.rs:4229-4238`).
- **Why it is fast/lean**: a frame of text is a handful of textured-quad batches; a glyph is rasterized once per (font, size, subpixel variant, scale).
- **Cost/limit**: glyph tiles are not evicted except on scale change or clear [INFERENCE from `remove_where` callers in `gpui/window.rs`], so atlas memory grows with distinct glyphs; clearing the glyph cache at the cap costs one burst of re-lookups.
- **Applies here**: not applicable; kitty owns glyph rendering and its sprite cache. Config-level consequence only: fewer distinct font sizes/faces across kitty windows means fewer atlas pages [INFERENCE].

### 10. The scene is struct-of-arrays, sorted by small keys, and drawn in kind-and-texture batches

- **Mechanism**: `insert_primitive` clips to the content mask, drops empty primitives, asks the `BoundsTree` for a draw order (the lowest order above everything it overlaps) and pushes into the per-kind `Vec` (`gpui/scene.rs:220-284`). `finish` sorts each kind by `(order, texture index)` using `sort_in_place`, which sorts `(u64 key, u32 index)` pairs and then applies the permutation by following cycles, after an `is_sorted_by_key` early exit (`:306-335`, `:396-434`). `batches()` merges the kinds into runs the renderer draws with one pipeline each (`:372-393`).
- **Evidence**: "Primitives are large, so a comparison sort that shuffles them directly spends most of its time copying" (`gpui/scene.rs:396-399`); "the renderer sorts primitives that share a draw order by kind, then by atlas texture, and only then in paint order" (`:469-474`); `PaddedBool32` so GPU structs contain no padding (`:20-26`).
- **Why it is fast/lean**: overlapping-only ordering lets non-overlapping primitives share an order and batch; sorting moves each large primitive once.
- **Cost/limit**: a primitive can only share the order of what it overlaps if its kind is low enough (`max_shared_kind`), so heavy interleaving of kinds splits batches.
- **Applies here**: the transferable part is "assemble the whole frame, then emit once": the Picker queues everything and flushes once (`crates/kitty_picker/src/main.rs:316-333`) and the Sidebar writes one buffer (`terminal.py:85-87`); keep it that way. GPU batching itself is not applicable.

### 11. Fixed-size buffers in the primitive, growth decided by the owner

- **Mechanism**: the Metal renderer writes per-frame instance data into buffers acquired from `InstanceBufferPool` (default 2 MiB, `gpui_apple/src/metal_renderer.rs:60-117`). When a frame needs more, `grow` doubles the pool's standard size (at least the next power of two of the request, at most `MAX_INSTANCE_BUFFER_SIZE = 256 MiB`), resets the pool so old-size buffers are dropped, and fails with a typed error naming the limit if even that is too small (`:1534-1558`). `release` only pools buffers of the current size (`:113-117`).
- **Evidence**: `anyhow::ensure!(buffer_size >= required, "instance buffer needs {required} bytes, above the maximum of {MAX_INSTANCE_BUFFER_SIZE}")` (`metal_renderer.rs:1539-1542`); wgpu has the same 256 MiB cap (`gpui_wgpu/src/wgpu_renderer.rs:19`).
- **Why it is fast/lean**: steady state allocates nothing; one standard size makes buffers poolable; growth happens once per new high-water mark.
- **Cost/limit**: memory stays at the high-water size; frames over 256 MiB of instance data fail.
- **Applies here**: the Picker reads its whole row file up front; cap it (rows and bytes) and fail with a message naming the limit, rather than letting a huge Picker source grow without bound. The Rust output path can keep one `Vec<u8>` per process for the frame bytes.

### 12. The main thread schedules; blocking and heavy work go to the pool, results come back as one update

- **Mechanism**: `ForegroundExecutor::spawn` routes runnables through `PlatformDispatcher::dispatch_on_main_thread`; `BackgroundExecutor::spawn` through `dispatch` to a worker pool (`gpui/platform_scheduler.rs:108-121`). On Linux that pool is `available_parallelism()` threads (min 2) draining a priority queue, plus one timer thread running a calloop loop (`gpui_linux/src/linux/dispatcher.rs:28-60`, `:113-133`); main-thread runnables are inserted as calloop idle callbacks (`gpui_linux/src/linux/platform.rs:194-214`). The usual shape is `cx.spawn(async move |this, cx| { let r = cx.background_spawn(work).await; this.update(cx, |this, cx| ...) })` (`reference/zed/AGENTS.md:73-83`). `spawn_when_idle` runs work in platform idle slices and exposes `idle_time_remaining` so long work can bound itself (`gpui/executor.rs:399-437`). `DedicatedExecutor` gives blocking or thread-affine work its own OS thread so "Blocking syscalls inside that work don't disturb any other executor" (`sched/scheduler.rs:163-171`, `sched/executor.rs:375-431`).
- **Evidence**: `block_on` exists but the doc says "Consider using `block_with_timeout` instead" (`gpui/executor.rs:461-478`); `PlatformScheduler::block` parks with an optional deadline and raises timer resolution on Windows (`gpui/platform_scheduler.rs:69-106`).
- **Why it is fast/lean**: the UI thread only polls futures and applies results; each result lands as one `update`, which flushes effects once.
- **Cost/limit**: `!Send` foreground futures mean data crossing to the pool must be `Send` (often a cloned snapshot); results can arrive after the entity is gone, so every continuation goes through a weak handle.
- **Applies here**: kitty's main loop is our foreground thread: watchers, the float host and the Workspace kittens' in-process code run on it. ADR-0004's "one Session tab per main-loop tick" is GPUI's idle-slice idea; apply the same to snapshot writes in `scripts/kitty_workspaces/snapshot_writer.py` (serialise on the main thread, write the file off it, or at least keep the write out of any keypress path). The Rust Picker filters on its only thread; with the row counts it serves that is fine, and nucleo's threaded matcher is the escape hatch if a source grows large.

### 13. Frames are demand-driven and paced, never polled

- **Mechanism**: `flush_effects` calls `platform_window.schedule_frame()` only for windows that are dirty, need a present, or have next-frame callbacks (`gpui/app.rs:2452-2461`). The frame callback computes demand (dirty, forced render, callbacks, required presentation, pending present, recent high-rate input) and skips idle display-link ticks; when throttled (inactive window, low power, thermal), `FramePacer` defers and asks to be called again (`gpui/window.rs:2243-2302`, `:1633-1689`). A frame request arriving while a draw is on the stack is deferred, not nested (`:2215-2236`, `:352-364`).
- **Evidence**: "Idle display-link ticks must neither consume a frame slot nor wake a demand-driven frame source" (`gpui/window.rs:2286-2287`); `InputRateTracker` keeps presenting briefly after high-rate input "to prevent display underclocking" (`:1620-1629`, `:2253-2255`).
- **Why it is fast/lean**: an idle window does no work at all; bursts of notifications coalesce into one draw at the next vsync.
- **Cost/limit**: latency is bounded below by the display link; throttled windows update at a coarser cadence.
- **Applies here**: the Sidebar already never polls (`sidebar_app.py:1-6`). The Picker blocks in `event::read()` and redraws after each event (`crates/kitty_picker/src/main.rs:159-190`); drain every already-queued event (`event::poll(Duration::ZERO)`) before drawing, so a paste or key-repeat burst filters and draws once.

### 14. Key dispatch walks a per-frame tree; the keymap is a flat, versioned list with precompiled predicates

- **Mechanism**: elements register `key_context`, focus and action listeners into the frame's `DispatchTree` (`gpui/key_dispatch.rs:71-91`). On a keystroke, the dispatch path from root to the focused node (a `SmallVec<[DispatchNodeId; 32]>`, `:563-572`) supplies a context stack; `Keymap::bindings_for_input` scans bindings newest-first, matches keystrokes (`gpui/keymap/binding.rs:112-124`), evaluates the pre-parsed `Rc<KeyBindingContextPredicate>` to get a depth, sorts matches by (depth, recency) and applies `NoAction`/`Unbind` shadowing (`gpui/keymap.rs:150-271`). A prefix of a longer binding returns `pending`; on mismatch or timeout the longest matching prefix is replayed (`gpui/key_dispatch.rs:483-561`). Reverse lookups (keys for an action, for menus and palettes) use `binding_indices_by_action_id` (`gpui/keymap.rs:18-23`, `:95-134`). Actions are registered at start-up from `inventory` and built by name from a hash map (`gpui/action.rs:282-304`).
- **Evidence**: the doc on `resolve_bindings_for_input` names the cost: `bindings_for_input` "goes through every binding on every call. Passing a pre-filtered list is cheaper when resolving many inputs against it" (`gpui/keymap.rs:184-191`); precedence rules in `:150-164`; `KeymapVersion` "changed whenever bindings are added or removed" (`:11-14`).
- **Why it is fast/lean**: keystrokes are rare relative to frames, and a linear scan over a few thousand small structs with `SmallVec` keystrokes and pre-parsed predicates is cheap; the hot reverse lookup is indexed; consumers cache by `KeymapVersion`.
- **Cost/limit**: O(bindings) per keystroke and per prefix during replay; precedence is order-dependent (later wins at equal depth).
- **Applies here**: the which-key chord trie is our dispatch tree and the Chord spec is the keymap. the launcher already keeps the built mode, keyed by a stamp of the spec's mtime and size (`scripts/leader_chord/chord_code.py`); a content hash (or a version stamped into the spec) is the `KeymapVersion` analogue and survives `touch`/checkout mtimes. The Command palette's launcher shows "the keys bound to" each Command (CONTEXT.md): build one action-to-keys index per launch, as `binding_indices_by_action_id` does, rather than scanning kitty's keymap per Command.

### 15. Platform, renderer and text system are chosen at compile time; the seam is a trait with a test implementation

- **Mechanism**: `gpui_platform::current_platform` is a `cfg_select!` over `target_os` returning `Rc<dyn Platform>`: Metal via `gpui_macos`/`gpui_apple`, D3D11 via `gpui_windows`, wgpu plus cosmic-text via `gpui_linux` (`reference/zed/crates/gpui_platform/src/gpui_platform.rs:62-85`; `gpui_linux/src/linux/platform.rs:132`). Under `test`/`test-support`, `ForegroundExecutor::new` binds to the test dispatcher's scheduler instead of a `PlatformScheduler` (`gpui/executor.rs:324-375`); `gpui/platform/test/` provides fake platform, window, display and dispatcher. Profiler hooks are behind `#[cfg(feature = "profiler")]` throughout `window.rs`.
- **Evidence**: README: `gpui_platform::application()` "picks the windowing and text backends for the host OS" and Linux backends are cargo features (`reference/zed/crates/gpui/README.md`); `BackgroundExecutor::is_test` exists "rather than `cfg(feature = "test-support")`" so compiling test support into an app does not change behaviour (`gpui/executor.rs:301-309`).
- **Why it is fast/lean**: unused backends are not linked; the `dyn Platform` call is per window event, not per primitive.
- **Cost/limit**: per-platform crates duplicate logic (three atlas backends); feature flags must be right or a backend silently becomes a placeholder (macOS without `font-kit` renders no glyphs, README).
- **Applies here**: already the pattern in `scripts/kitty_float/host.py` (kitty internals looked up once at import, `KittyInternalsMissing` on drift, ADR-0003). Keep the decision at load, never per call, and keep the fakes (`scripts/kitty_remote/fake_kitty.py`, `scripts/kitty_workspaces/fakes.py`, `snapshot_fakes.py`) as the second implementation of each seam.

### 16. Concurrency is tested under a seeded, single-threaded scheduler with a fake clock

- **Mechanism**: `TestScheduler::many` runs a test for `ITERATIONS` seeds starting at `SEED`, prints "Failing Seed: N" on panic (`sched/test_scheduler.rs:47-77`). Scheduling randomises insertion position (keeping per-session order) and picks runnables by priority-weighted RNG (`:608-659`, `:343-406`). Timers only fire when the clock is advanced (`advance_clock`, `run_until_parked` advances to the next timer when nothing is runnable, `gpui/executor.rs:213-235`). Parking (waiting on something outside the scheduler) panics unless allowed (`sched/test_scheduler.rs:590-606`). `spawn_dedicated` runs on the test loop, "No real thread is spawned, so determinism ... is preserved" (`:683-724`). A leak detector snapshots live entity handles and asserts none were added (`gpui/app/entity_map.rs:121-141`, `:1056-1165`), and `drain_tasks` breaks the scheduler/task reference cycle at test end (`sched/test_scheduler.rs:421-441`). In test mode `flush_effects` draws dirty windows synchronously, so assertions see rendered state (`gpui/app.rs:2436-2450`).
- **Evidence**: upstream rule to use GPUI timers, not `smol::Timer`, "because it may not be tracked by GPUI's scheduler" (`reference/zed/AGENTS.md:30-34`); `#[gpui::test(iterations = N, retries = M, on_failure = ..)]` (`reference/zed/crates/gpui_macros/src/test.rs:15-60`); benchmarks count retired instructions, cycles and heap allocations per iteration, configurable with `BENCH_MEASUREMENT` (`gpui/bench.rs:1-45`); `gpui/randomized_element_tree.rs` is "A seeded, mutable element tree for benchmarks and tests".
- **Why it is fast/lean**: races reproduce from a seed in milliseconds without sleeps; timeouts cost no wall time.
- **Cost/limit**: code that bypasses the executor (real threads, real timers, blocking IO) escapes the determinism and must be faked.
- **Applies here**: the change tracker's burst timer and the Sidebar's retry are clock-driven; inject a fake clock and drive random event sequences (`on_tab_bar_dirty`, `on_cwd_change`, `on_cmd_startstop`, close, quit) from a printed seed against a naive reference ("snapshot after the last event equals snapshot of final state"), using the existing fakes. For the Picker, a seeded sequence of `Key`s applied to `State` against a naive "filter all rows, sort" model covers selection and scroll edge cases.

### Costs accepted, at a glance

| Mechanism | What it buys | Cost it accepts |
|---|---|---|
| Entity map + lease (1) | lock-free shared state, no cycles | one thread; re-entrant update panics at runtime |
| Effect queue (2) | observers never see half-updated emitters; N notifies = 1 pass | observers see only the final state; unbounded effect loops possible |
| Drop-cancels `Task`/`Subscription` (3) | teardown for free, superseded work stops | an unstored task silently does nothing |
| Accessed-entity invalidation (4) | notify touches only windows that showed the entity | a hash insert per entity read during draw |
| Element arena (5) | pointer-bump allocation, one-pass free | `unsafe`; chunk-size limit; never shrinks |
| Two-frame replay (6) | unchanged subtrees cost a slice copy | append-only `Vec`s, index discipline |
| Cached views (7) | skip render/layout/paint of clean panes | definite size; stale output if a read is not notified |
| Two-frame text cache (8) | shape once per visible string, bounded memory | text absent one frame is reshaped |
| Atlas (9) | rasterize once, few texture binds | glyph tiles not evicted (scale change aside) |
| Scene SoA + key sort (10) | few large batches, one move per primitive | kind interleaving splits batches |
| Pooled fixed buffers (11) | zero steady-state GPU allocation | memory stays at high-water size; 256 MiB cap |
| Foreground/background split (12) | UI thread only applies results | `Send` boundary, weak continuations |
| Demand-driven frames (13) | idle window does nothing | latency floor of one display tick |
| Linear keymap scan (14) | simple precedence, no index maintenance | O(bindings) per keystroke |
| Compile-time platform (15) | unused backends absent | per-platform duplication; feature-flag pitfalls |
| Seeded test scheduler (16) | reproducible races, no sleeps | code outside the executor must be faked |

## Anti-patterns they avoid

- **Per-object locks or `Rc<RefCell<T>>` graphs**: state sits in one map and is leased (`gpui/app/entity_map.rs:164-199`); handles are ids plus a refcount (`:515-560`).
- **Observers running inside their emitter's update**: everything goes through `pending_effects` (`gpui/app.rs:2379-2468`); new observers activate after the current flush (`:1630-1634`).
- **Callbacks keeping their targets alive**: observers capture `downgrade()`d handles and drop themselves when the target is gone (`gpui/app.rs:1644-1655`); spawned tasks get `WeakEntity` (`gpui/app/context.rs:225-233`).
- **Freeing in `Drop` mid-update**: the last handle drop only records the id; the value and its listeners are released inside `flush_effects` (`gpui/app/entity_map.rs:440-455`, `gpui/app.rs:2473-2490`).
- **Fire-and-forget work**: `Task` and `Subscription` are `#[must_use]` and cancel on drop (`sched/executor.rs:437-440`, `gpui/subscription.rs:259-306`).
- **Redrawing on a timer or on every notify**: frames are scheduled only for dirty windows (`gpui/app.rs:2452-2461`) and idle display-link ticks are ignored (`gpui/window.rs:2286-2288`).
- **Unbounded caches**: line layouts keep two frames (`line_layout.rs:775-791`), the window glyph cache clears at 16,384 (`gpui/window.rs:1499-1501`), inactive image tiles are capped at 64 MiB (`:1228`), element state survives only if accessed (`:1215-1222`).
- **Raw positions kept across edits**: `DispatchNodeId` is per frame and remapped on reuse (`gpui/key_dispatch.rs:66-67`, `:99-108`); `ArenaBox` checks a validity flag (`gpui/arena.rs:232-238`); `LineLayoutIndex` carries the font generation so stale ranges are ignored (`line_layout.rs:732-738`).
- **Sorting large structs**: `sort_in_place` sorts 12-byte keys and permutes once (`gpui/scene.rs:396-434`).
- **Nested draws**: a re-entrant frame request is deferred (`gpui/window.rs:2215-2236`) and a nested arena clear is postponed by scope depth (`gpui/arena.rs:133-148`).
- **Real time in tests**: fake clock and seeded scheduler (`sched/test_scheduler.rs:310-341`); parking without permission panics (`:590-606`).

## Further reading

- `reference/zed/crates/gpui/src/_ownership_and_data_flow.rs` and `reference/zed/crates/gpui/docs/contexts.md`: the ownership model in upstream words.
- `reference/zed/crates/gpui/src/app.rs:1557-1628`, `:2379-2560`, `:3443-3478`: update, flush, notify.
- `reference/zed/crates/gpui/src/app/entity_map.rs`: handles, leases, access tracking, leak detector.
- `reference/zed/crates/gpui/src/subscription.rs`: pending/active/dropped subscribers.
- `reference/zed/crates/scheduler/src/executor.rs`, `scheduler.rs`, `test_scheduler.rs`: tasks, priorities, dedicated threads, deterministic scheduling.
- `reference/zed/crates/gpui/src/window.rs:131-497` (invalidator, arena scope), `:1036-1225` (frames), `:2192-2433` (frame request and pacing), `:4186-4385` (draw), `:4788-4914` (reuse).
- `reference/zed/crates/gpui/src/view.rs:197-655`: view identity and caching.
- `reference/zed/crates/gpui/src/text_system/line_layout.rs:654-1060`: two-frame layout cache.
- `reference/zed/crates/gpui/src/scene.rs` and `bounds_tree.rs`: primitive storage, draw order, batching.
- `reference/zed/crates/gpui/src/platform.rs:1879-2256` and `reference/zed/crates/gpui_wgpu/src/wgpu_atlas.rs`: atlas.
- `reference/zed/crates/gpui_apple/src/metal_renderer.rs:47-117`, `:1534-1558`: pooled instance buffers.
- `reference/zed/crates/gpui/src/key_dispatch.rs`, `keymap.rs`, `keymap/binding.rs`, `action.rs`, `reference/zed/crates/gpui/docs/key_dispatch.md`: dispatch and precedence.
- `reference/zed/crates/gpui/src/taffy.rs:134-180`: layout nodes kept across frames.
- `reference/zed/AGENTS.md`: upstream rules on entities, tasks, timers in tests.
