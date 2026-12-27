# Ghostty: threads, rendering and fonts, from PTY bytes to pixels

How Ghostty moves child-process output into the terminal model and onto the GPU without stalling the UI: the per-surface thread topology, the fixed-size messages and mailboxes between threads, the lock discipline around the shared terminal, dirty tracking from page rows to GPU cell buffers, frame pacing, GPU buffer and font-atlas reuse, the shared font grids and shaping cache, compile-time backend selection, and how they benchmark and inject failures. Terminal page memory layout belongs to the core-memory note and the C API to the libghostty note; this note covers only the page-level dirty bits. Upstream commit `67dd25c` (`git -C reference/ghostty rev-parse --short HEAD`). Every path is relative to this repo's root.

## Primitives

**BlockingQueue(T, capacity)**: `reference/ghostty/src/datastruct/blocking_queue.zig:9-217`
- What: a fixed-capacity ring (`data: [bounds]T`) behind one mutex, with a "not full" condition for producers and no blocking pop. The consumer is woken by an external event-loop handle (eventfd/xev.Async), not by the queue (`:15-23`).
- Invariants: one consumer, any number of producers (`:25-27`). `push` returns the new length, and 0 means it failed (`:104-106`). The timeouts are `.instant`, `.forever` or `.ns` (`:48-59`). `drain()` holds the lock across a whole batch and wakes every waiting producer once at the end (`:178-210`).
- Memory/time: `capacity * @sizeOf(T)` allocated once in `create`. It never grows and allocates nothing per message.

**Mailbox (termio SPSC)**: `reference/ghostty/src/termio/mailbox.zig:11-109`
- What: a `BlockingQueue(termio.Message, 64)` plus an `xev.Async` wakeup. `send` queues the message without waking the consumer. `notify` wakes it, so a producer can send N messages and wake once.
- Invariants: when the queue is full the sender wakes the writer, unlocks the renderer mutex it holds, blocks, then relocks it (`:84-95`). `deinit` frees messages that were never processed (`:47-55`).

**termio.Message**: `reference/ghostty/src/termio/message.zig:8-146`
- What: a tagged union of every request the IO thread accepts. Writes come in three forms: `write_small` (inline), `write_stable` (a borrowed slice) and `write_alloc` (owned).
- Invariants: the size is pinned by a test at 40 bytes (`:142-146`). The comment budgets for it: "we can queue 26,000 messages before consuming a MB" (`:10-12`). The inline write is `MessageData(u8, 38)`, the "largest other union value" (`:14-17`). `deinit` releases the payload of a message that is never processed (`:118-132`).

**MessageData(Elem, small_size)**: `reference/ghostty/src/datastruct/message_data.zig:5-91`
- What: a union of `small` (inline array plus length, its integer sized by `IntFittingRange`), `stable` (a slice that outlives the message) and `alloc` (a heap copy plus its allocator). `init` picks `small` when the data fits and copies to the heap otherwise (`:43-74`).
- Invariants: the ownership of every payload is explicit, so the code that drops a message knows what to free.

**renderer.Message**: `reference/ghostty/src/renderer/message.zig:9-117`
- What: focus, visibility, resize, cursor-blink reset, font-grid swap (pointer plus old and new keys, `:29-43`), config (heap-allocated derived configs, `:48-53`), and search highlights handed over in an `ArenaAllocator` (`:76-84`).
- Invariants: search results are asynchronous and "may be off for a frame or two", and the renderer must tolerate that (`:55-58`). Unlike `termio.Message`, no test pins its size.

**apprt surface Message and App.Mailbox**: `reference/ghostty/src/apprt/surface.zig:14-64`, `reference/ghostty/src/App.zig:539-566`
- What: renderer/IO → app-thread messages. `WriteReq = MessageData(u8, 255)`, and desktop notifications are fixed `[63:0]u8`/`[255:0]u8` arrays truncated on a UTF-8 boundary (`surface.zig:19-58`). `App.Mailbox` is `BlockingQueue(Message, 64)`, and every push calls `rt_app.wakeup()` (`App.zig:549-565`). A message names its surface by `surface_id`, because "the surface may be freed, and its address reused, before the message is handled" (`App.zig:541-546`).
- Known debt: `set_title: [256]u8` is inline, with a TODO to move it to a WriteReq-style payload (`surface.zig:60-64`). A test checks that allocated requests are freed (`:338-356`).

**ReadThread gather/parse pipeline**: `reference/ghostty/src/termio/Exec.zig:1269-1720`
- What: two threads per pty. `io-gather` drains the nonblocking pty into a ring of `buffer_count = 4` buffers of `64 * 1024` bytes. `io-reader` parses each published buffer under the terminal lock (`:1305-1318`, `:1364-1410`).
- Invariants: each buffer belongs to exactly one stage at a time, so buffer contents need no lock and only the ring metadata is locked (`:1359-1363`). A full ring blocks the gather stage, and the kernel pty queue then pushes back on the child (`:1552-1563`).
- Memory/time: 256 KiB of fixed buffers per surface. One batch is also the unit of lock hold time (`:1315-1318`).

**renderer.State**: `reference/ghostty/src/renderer/State.zig:13-105`
- What: the shared `mutex`, `*Terminal`, preedit, mouse, and the demand-handoff atomics `demand` and `handoff_gen`.
- Invariants: the mutex guards the members' values, not the struct (`:13-16`). `lockDemand`/`unlockDemand` (renderer) and `yieldToDemand` (parse loop) together hand the lock over fairly. The parse loop sleeps at most `handoff_timeout_ns = 1 ms` (`:47-52`).

**renderer.Thread**: `reference/ghostty/src/renderer/Thread.zig:1-857`
- What: one xev loop per surface with handles `wakeup` (coalescing), `draw_now` (vsync tick, not coalesced), `stop`, an animation timer, a 600 ms cursor-blink timer and an idle compression timer (`:20-67`). Its mailbox is a `BlockingQueue(Message, 64)` (`:27`).
- Invariants: the packed `flags` (`cursor_blink_visible`, `visible`, `focused`, `has_inspector`) belong to this thread alone (`:85-101`).

**RenderState**: `reference/ghostty/src/terminal/render.zig:289-1414`
- What: the renderer's own copy of the viewport. `row_data` is a `MultiArrayList(Row)` laid out for read locality (`:316-320`). Each row has its own arena, its cells as a `MultiArrayList(Cell)`, a `dirty` bit, its selection and its highlights (`:467-503`). The update has two phases, `beginUpdate` (needs the terminal) and `endUpdate` (render-state memory only) (`:920-945`).
- Invariants: `Dirty` is the enum `false`/`partial`/`full` (`:848-860`). Pins may be compared but not dereferenced after the lock is released, so every row also stores its page `serial` (`:477-485`). Memory is kept at the high-water mark until `deinit` (`:282-288`).

**Page and row dirty bits**: `reference/ghostty/src/terminal/page.zig:188-195`, `:2331-2335`; `Terminal.zig:237-255`; `Screen.zig:90-98`
- What: `Row.dirty` per row and `Page.dirty` for operations that dirty the whole page. `Terminal.Dirty` (palette, reverse colors, clear, preedit, glyph glossary) and `Screen.Dirty` (selection, hyperlink hover) are packed bit structs.
- Invariant, quoted: "Dirty tracking may have false positives but should never have false negatives" (`page.zig:2332-2334`).

**cell.Contents**: `reference/ghostty/src/renderer/cell.zig:34-133`
- What: the CPU copy of the GPU cell data. `bg_cells` is one flat `rows*cols` array. `fg_rows` holds one `ArrayList(CellText)` per row, plus a list before and a list after the rows for the cursor (`:68-70`, `:91-112`).
- Invariants: each row list starts with capacity `cols * 3` (glyph plus decorations, `:100-111`) and is cleared with `clearRetainingCapacity`, so rebuilding a row reuses its capacity. A resize swaps everything at once after the fallible part (`errdefer comptime unreachable`, `:119-126`).

**SwapChain / FrameState**: `reference/ghostty/src/renderer/generic.zig:302-484`
- What: `buf_count = GraphicsAPI.swap_chain_count` frame states, 3 for both Metal and OpenGL (`Metal.zig:37-38`, `OpenGL.zig:34`). They are gated by a semaphore (`frame_sema`) so that the CPU never writes a frame the GPU is still reading (`:356-364`). Each frame holds its uniform, cell and background buffers, its two atlas textures with `*_modified` stamps, and its render target.
- Memory: the buffers start at size 1 and grow to need (`:402-411`). The whole chain is released when the surface is hidden (`:1232-1256`).

**GPU Buffer(T).sync**: `reference/ghostty/src/renderer/metal/buffer.zig:69-183`, `opengl/buffer.zig:76-108`
- What: copies the frame data into one persistent buffer. When the data no longer fits, the buffer is reallocated at `len * 2` (`metal/buffer.zig:76-93`). `syncFromArrayLists` concatenates the per-row lists straight into GPU memory, with no intermediate array (`:125-183`). It never shrinks.

**DisplayLink (macOS only)**: `reference/ghostty/src/renderer/DisplayLink.zig:1-256`
- What: wraps CVDisplayLink. Its `requested` state is one packed 64-bit atomic `{running, display}` (`:54-76`). Changes are applied only on the main thread through `dispatch_async`, and many requests collapse into one sync through `sync_queued` (`:159-219`). On other platforms it is `void` (`generic.zig:44-47`).

**Atlas**: `reference/ghostty/src/font/Atlas.zig:1-376`
- What: a square rectangle-packing texture (skyline nodes, after Jylänki and freetype-gl, `:1-15`) with atomic `modified` and `resized` counters (`:42-51`). `reserve` never enlarges the texture and returns `error.AtlasFull` instead (`:76-79`, `:132-141`). `grow` copies the old pixels into a larger zeroed array (`:313-364`).
- Memory: starts at 512×512 per atlas, one grayscale and one BGRA (`SharedGrid.zig:104-107`), with 64 nodes preallocated (`Atlas.zig:90-93`).

**SharedGrid**: `reference/ghostty/src/font/SharedGrid.zig:1-537`
- What: the font state shared by all surfaces with the same font config: the codepoint→font-index cache, the glyph→atlas-region cache, two atlases, the resolver and the metrics, all behind one `RwLock` (`:53-76`). A process-wide `id` lets a cache built from one grid be told apart from a later grid at the same address (`:42-51`).
- Invariants: never resized or re-familied. A config change builds a new grid (`:13-18`). The metrics never change after init (`generic.zig:1333-1335`).

**SharedGridSet**: `reference/ghostty/src/font/SharedGridSet.zig:1-472`, Key `:559-765`
- What: `HashMapUnmanaged(Key, ReffedGrid)` with heap-allocated grids, so pointers survive map resizes (`:433-452`), a `u32` refcount (`:468-472`) and one mutex (`:47-48`). The `Key` is the derived font config: descriptors per style, codepoint map, metric modifiers, size and FreeType load flags, hashed with Wyhash (`:559-600`, `:737-765`).

**Collection / DeferredFace / CodepointResolver**: `reference/ghostty/src/font/Collection.zig:1-15`, `:731-830`; `DeferredFace.zig:1-60`; `CodepointResolver.zig:1-275`
- What: faces ordered by priority per style. An entry is `deferred` (discovery pattern plus cached charset/langset for `hasCodepoint`) or `loaded`. The resolver adds codepoint-map overrides, fallback discovery and a descriptor cache that also stores misses (`CodepointResolver.zig:264-267`).

**Sprite face**: `reference/ghostty/src/font/sprite/Face.zig:1-171`
- What: box drawing, blocks, braille, powerline and legacy-computing glyphs are drawn in code rather than taken from a font. The codepoint→draw-function table is built at compile time from function names `draw<CP>`/`draw<MIN>_<MAX>`. It is sorted and checked for overlapping ranges at compile time (`:55-145`), and the lookup is an `inline for` over the ranges (`:147-162`).

**ShaperCache / CacheTable**: `reference/ghostty/src/font/shaper/Cache.zig:1-106`, `reference/ghostty/src/datastruct/cache_table.zig:1-139`
- What: `CacheTable(u64, []shape.Cell, ctx, 256, 8)`: 256 buckets of 8 entries each, LRU within a bucket by rotation (`cache_table.zig:6-19`, `:79-121`). The key is `TextRun.hash` (`shaper/run.zig:13-39`).
- Memory: fixed table, at most 2048 cached runs. On eviction the evicted slice is freed (`Cache.zig:66-79`).

**Exec write pool**: `reference/ghostty/src/termio/Exec.zig:403-525`, `termio/backend.zig:9-11`
- What: writes to the pty are split into pooled `Write{req, buf: [64]u8}` entries from a `MemoryPool`, queued on an `xev.WriteQueue` and returned to the pool in the completion callback (`Exec.zig:471-490`). The request and its buffer must both stay at a stable address until the write completes (`:494-497`).

**tripwire**: `reference/ghostty/src/tripwire.zig:1-288`
- What: per-function failure points (`tripwire.module(enum{...}, fn)`). `check(.point)` returns the configured error in tests, and the `inline` calling convention makes every check disappear outside tests (`:86-90`, `:126-128`, `:219-223`). `end(.reset)` fails if an expected trip never fired (`:192-212`).

**Benchmark harness**: `reference/ghostty/src/benchmark/Benchmark.zig:1-80`, `benchmark/AGENTS.md`
- What: a vtable with `setupFn`/`stepFn`/`teardownFn`. Setup runs outside the timing, the run lasts a duration or one pass, and on macOS each run is wrapped in an `os_signpost` interval for Instruments.

**Crash thread context**: `reference/ghostty/src/crash/sentry.zig:28-47`
- What: a `threadlocal var thread_state: ?ThreadState` of `{type: main|renderer|io, surface}`, set by each thread entry function (`renderer/Thread.zig:210-215`, `termio/Thread.zig:246-251`, `Exec.zig:1424-1429`).

**Constants the source states** (each value is what the cited file says; none was measured here):

| Constant | Value | Where |
|---|---|---|
| IO, renderer and app mailbox capacity | 64 messages | `termio/mailbox.zig:15`, `renderer/Thread.zig:27`, `App.zig:552` |
| `termio.Message` size | 40 bytes (test-pinned) | `termio/message.zig:142-146` |
| Inline write payload (termio / surface) | 38 / 255 bytes | `termio/message.zig:17`, `apprt/surface.zig:17` |
| PTY write chunk / write-pool prealloc | 64 bytes / 32 | `Exec.zig:507`, `termio/backend.zig:9-11` |
| Gather ring | 4 × 64 KiB | `Exec.zig:1313`, `:1318` |
| Saturation threshold / spins / poll / budget | 1 KiB / 16 / 1 ms / 3 ms | `Exec.zig:1326-1357` |
| Lock handoff timeout | 1 ms | `renderer/State.zig:52` |
| Resize coalesce / sync-output reset / selection scroll | 25 ms / 1000 ms / 15 ms | `termio/Thread.zig:31`, `:38`, `:41` |
| Cursor blink / blink-reset throttle | 600 ms / 500 ms | `renderer/Thread.zig:20`, `Termio.zig:726` |
| Animation draw cadence | 8 ms | `generic.zig:1109` |
| Compression idle / step | 250 ms / 1 ms | `renderer/Thread.zig:756-757` |
| Swap chain | 3 frames | `Metal.zig:38`, `OpenGL.zig:34` |
| RenderState reset | every 100,000 frames | `generic.zig:1386` |
| Dirty-scan group | 8 rows/cells | `render.zig:2626` |
| fg row capacity | `cols * 3` | `cell.zig:105` |
| GPU buffer growth | 2× the need | `metal/buffer.zig:84`, `opengl/buffer.zig:83` |
| Atlas start / growth / node prealloc | 512² / 2× / 64 | `SharedGrid.zig:104-106`, `:485`; `Atlas.zig:93` |
| Codepoint and glyph cache initial capacity | 128 each | `SharedGrid.zig:121`, `:124` |
| Shaper cache | 256 buckets × 8 | `shaper/Cache.zig:32-45` |

## Principles

### 1. Each surface runs its own fixed set of threads, and the terminal has one lock

- **Mechanism:** each surface spawns a renderer thread and an IO (writer) thread (`Surface.zig:753-767`). The IO backend then spawns `io-reader` and `io-gather` (`Exec.zig:139-145`, `:1462-1476`). The terminal is mutated only by the parse stage and by IO-thread handlers, always under `renderer_state.mutex`. The renderer reads it under the same mutex. The app (main) thread never parses. It talks to the other threads only by message plus wakeup (`Surface.zig:2549-2585`). The writer thread exists to keep work off the parse thread: "The goal is to offload as much from the reader thread as possible since it is the hot path" (`termio/Thread.zig:1-11`). State that every write needs is copied into the thread so that no lock is taken: `linefeed_mode` "is duplicated here so that the write thread doesn't need to grab a lock to check this on every write" (`termio/Thread.zig:76-84`).

  ```
  app/main thread ── msg + wakeup ──▶ renderer thread (xev loop: wakeup, draw_now, timers)
    │   ▲                               reads Terminal under State.mutex (lockDemand),
    │   └──── App.Mailbox ◀──────────── owns RenderState, cell.Contents, SwapChain
    ▼                                             ▲ renderer_wakeup / renderer_mailbox
  IO writer thread (xev loop) ────────────────────┤ pty writes, resize, config, sync-output timer
                                                  │
  io-gather (read/poll pty) ──▶ 4×64 KiB ring ──▶ io-reader (parse stage)
                                 mutates Terminal under State.mutex, termio mailbox for replies,
                                 renderer_wakeup per batch, yieldToDemand between batches
  ```

- **Evidence:** `Surface.zig:703-767`, `termio/Termio.zig:703-763`, `renderer/State.zig:13-17`, `termio/Thread.zig:76-87`.
- **Why fast/lean:** parsing, GPU submission and UI events run in parallel. The UI thread only touches its own state and handles. A copied flag costs one byte and saves a lock acquisition per write.
- **Cost/limit:** four threads per surface (plus a search thread when search runs, `Surface.zig:5136`). One coarse mutex serialises parsing against frame snapshots, which is why principles 4 and 5 exist. A duplicated flag needs a message to stay in sync (`.linefeed_mode`, `termio/Thread.zig:351`).
- **Applies here:** kitty's main thread plays Ghostty's app thread. Every watcher callback and `add_timer` callback in `scripts/kitty_workspaces/` runs on it, and ADR-0002/0004 already treat its time as the budget. The Picker (`crates/kitty_picker`) is a separate process, in effect its own "renderer thread", fed by a row file. Keep it that way: anything that blocks (the `/proc` scans in ADR-0002's measurements, ksession-rs runs) belongs outside kitty's main thread or spread over ticks (ADR-0004). Copy what a hot path reads instead of locking for it: `WindowReportStore` in `change_tracker.py` already keeps the cwd and command per window from watcher events, so a pass does not ask the system.

### 2. Messages are small, fixed in size, and say who owns their payload

- **Mechanism:** every inter-thread message is a value in a fixed slot of a fixed ring. Byte payloads use `MessageData`: inline up to a size chosen so that the union does not grow, a borrowed slice for static data, or a heap copy that carries its allocator. Each message type has a `deinit` for messages that are never processed (the IO mailbox drains through it on `deinit` and in "drain" mode, `termio/Thread.zig:298-302`). Larger state is handed over by pointer and freed by the receiver: derived configs (`renderer/message.zig:48-53`, `renderer/Thread.zig:406-415`) and search results in an arena whose ownership moves (`renderer/Thread.zig:417-431`). Fixed text fields (notifications) truncate on a codepoint boundary (`apprt/surface.zig:42-57`).
- **Evidence:** `termio/message.zig:10-17`, `:118-146`; `datastruct/message_data.zig:5-74`; `apprt/surface.zig:15-17`, `:60-64`, `:338-356`; `Exec.zig:494-508`.
- **Why fast/lean:** a queue slot is a memcpy of 40 bytes, and nothing is allocated for the common case (keystrokes are under 38 bytes). The size test stops a careless new variant from growing every slot.
- **Cost/limit:** an oversized payload costs a heap allocation, and the inline cap must be kept in step with the union by hand ("Magic number comes from the largest other union value", `termio/message.zig:14-16`). The surface union carries a 256-byte title inline, a known TODO. The renderer union's size is not pinned.
- **Applies here:** the nudge channel already follows this. One datagram carries the whole row list, bounded by `MAX_ROWS = 64` and `MAX_NAME_BYTES = 255` (`scripts/kitty_workspaces/row_codec.py:9-25`). The receiver reads `MAX_MESSAGE_BYTES + 1` and refuses anything longer (`nudge.py:56-61`), and sending never blocks (`nudge.py:1-8`, `:23`). What is missing is a test, like `termio/message.zig:142-146`, that pins the largest encodable row message under the datagram limit the receiver allows. Give `crates/picker/src/protocol.rs` replies the same explicit bound.

### 3. Producers queue without waking, and consumers drain everything, then act once

- **Mechanism:** a producer pushes and notifies once per batch. The parse loop sends termio messages during `nextSlice`, sets `termio_messaged`, and calls `mailbox.notify()` once after the whole slice (`Termio.zig:757-762`, `stream_handler.zig:151-154`). Consumers drain the whole queue and then render or redraw once. The IO thread ORs a `redraw` flag over the drained messages, skips writes ("Writes to the pty don't change anything we draw"), and notifies the renderer once after the drain (`termio/Thread.zig:304-378`). The renderer's wakeup callback drains its mailbox, then runs one `renderCallback` (`renderer/Thread.zig:474-497`). Notifying the xev async handle N times before the loop runs gives one callback [INFERENCE: libxev's eventfd/mach-port semantics; libxev is a dependency fetched by `build.zig.zon:33-35`, not in the clone].
- **Evidence:** `datastruct/blocking_queue.zig:15-23`, `:178-210`; `termio/mailbox.zig:57-108`; `App.zig:558-565`.
- **Why fast/lean:** wakeups and redraws scale with batches, not with messages or bytes. One frame absorbs a burst of 64 KiB of output plus several control messages.
- **Cost/limit:** a batch is processed with the queue lock held (`termio/Thread.zig:304-306`: handlers must be "non-blocking ENOUGH"). The capacity of 64 is a hand-picked constant ("empirically has made sense", `termio/mailbox.zig:11-15`).
- **Applies here:** the Sidebar already drains. `pushes.drain()` keeps only the latest row message, and `drain_resizes()` merges SIGWINCH bursts (`scripts/kitty_workspaces/sidebar_app.py:93-113`). The Picker does not: `run` handles one `event::read()` and then draws (`crates/kitty_picker/src/main.rs:159-194`), so a paste or key repeat draws once per key. Drain the input first: loop on `event::poll(Duration::ZERO)`, apply every ready event to `State`, then draw once, and return early only on `Run`/`Close`.

### 4. A full queue never blocks a thread that holds the lock the consumer needs

- **Mechanism:** every send made under the terminal lock first tries `.instant`. If the queue is full, the sender wakes the consumer, unlocks the renderer mutex, blocks with `.forever`, and relocks (`termio/mailbox.zig:70-95`; renderer and surface variants at `stream_handler.zig:138-186`). Code running on the IO thread never queues to its own mailbox. `changeConfig` writes the color-scheme report directly, because "if the mailbox were full, queueing would wait forever" (`Termio.zig:514-519`, `stream_handler.zig:132-136`). Optional traffic is dropped instead: the cursor-blink reset is pushed with `.instant` and ignored if it fails (`Termio.zig:731-734`), and a scrollbar update that does not fit is retried on the next frame (`generic.zig:1746-1752`).
- **Evidence:** as cited, plus `blocking_queue.zig:107-155`.
- **Why fast/lean:** the fast path is one uncontended mutex and a copy. The slow path never deadlocks, and the bounded rings bound memory.
- **Cost/limit:** the slow path gives up the terminal lock in the middle of a parse, so any code that sends under the lock must tolerate the terminal changing across the send. Dropped optional messages show up one frame late.
- **Applies here:** the Sidebar socket's rule (non-blocking send, drop when nobody listens or the queue is full, `nudge.py:20-23`) is this policy. Keep it for every message sent from kitty's main thread. A remote-control call made from a watcher back into kitty would wait on the thread it runs on. `fake_kitty.py` is the harness to prove such paths never block.

### 5. The renderer copies under the lock and derives outside it, and the lock is handed over fairly

- **Mechanism:** `updateFrame` collects what it needs in a `Critical` struct inside `state.lockDemand` (`generic.zig:1399-1562`). Within it: the synchronized-output check, the scroll-to-bottom pin compare, the Kitty animation tick, `terminal_state.beginUpdate`, the scrollbar (read here "so we don't need another cross-thread mailbox message", `:1495-1500`), a preedit clone into the frame arena, and link cells. After unlock it runs `endUpdate`, whose per-cell style denormalisation was moved out of the lock on purpose (`render.zig:920-937`, `:868-883`), then link regexes and highlights, then `rebuildCells` under a separate `draw_mutex` that contends only with `drawFrame` (`generic.zig:1645-1706`). The demand handoff exists because "Both `std.Thread.Mutex` and os_unfair_lock are unfair... Under sustained pty output the IO parse thread is exactly such a loop, so without this signal the renderer can starve for as long as the output lasts" (`State.zig:61-66`). The parse stage calls `yieldToDemand` at every batch boundary (`Exec.zig:1516-1518`). Background work that is not urgent takes the lock only with `tryLock`: compression "avoids waiting for the terminal lock" and backs off 250 ms when it is held (`renderer/Thread.zig:749-857`).
- **Evidence:** `generic.zig:1371-1710`; `terminal/render.zig:901-945`; `renderer/State.zig:36-105`; `Exec.zig:1315-1318`.
- **Why fast/lean:** the critical section copies only changed rows (principle 6) and costs "microseconds" (`State.zig:47-51`). The parse thread waits at most 1 ms per handoff. Per-frame temporaries come from one arena freed as a whole (`generic.zig:1394-1397`).
- **Cost/limit:** the renderer keeps a second copy of the viewport and retains its peak size, so it throws the `RenderState` away every 100,000 frames, "~12 minutes at 120Hz" (`generic.zig:1381-1392`; `render.zig:282-288`). Search highlights can lag a frame or two (`renderer/message.zig:55-58`).
- **Applies here:** the snapshot pass (ADR-0002) must read kitty's tab and window objects on the main thread. Everything after that read (encoding, comparing with the last pass, the `write_text` in `scripts/kitty_workspaces/snapshot_files.py:48`) works on plain values and can move off the main thread, as Ghostty runs `endUpdate`/`rebuildCells` outside the terminal lock. Measure first: move it only if the main-thread share of a pass after the read is significant [INFERENCE: not measured here].

### 6. Dirty tracking goes from coarse to fine, and a clean frame costs one scan

- **Mechanism:** writers set `Row.dirty`, `Page.dirty` for operations on a whole page, and the `Terminal.Dirty`/`Screen.Dirty` bitsets. `beginUpdate` decides `redraw` from the coarsest signals first: screen switch, any terminal or screen dirty bit (tested as a single backing integer), size, overscan change, viewport pin change (`render.zig:983-1027`). Otherwise it walks page chunks with the per-page work hoisted out of the row loop. It consumes `p.dirty` once per page (`:1200-1204`) and tests the row dirty bits 8 at a time with a vector mask (`RowDirtyMask`, `:1241-1265`, `:2623-2634`). It skips rewriting row pins when the first and last of a chunk already match (`:1210-1239`) and copies the 768-byte palette only on redraw (`:1049-1054`). The result is `Dirty.false/partial/full`. `rebuildCells` then clears and rebuilds only dirty rows' `fg_rows` and resets everything only on `full` or a grid-size change (`generic.zig:2638-2758`). `drawFrameLocked` returns without drawing unless something changed: size, a rebuilt swap chain, rebuilt cells or images, a pending animation, or a forced draw (`generic.zig:1785-1807`). An error never leaves a false clean: a failing row builder marks every remaining row dirty again (`render.zig:1266-1279`).
- **Evidence:** `page.zig:188-195`, `:2331-2335`; `Terminal.zig:237-255`; `Screen.zig:90-98`; `render.zig:848-860`, `:1136-1140`.
- **Why fast/lean:** "the common case of a clean (or mostly clean) frame [is] very cheap: a contiguous scan of row dirty flags" (`render.zig:1136-1140`). Typing a character rebuilds one row of GPU cells.
- **Cost/limit:** a false positive costs a row rebuild. Selection and hyperlink hover force a full redraw, because "the way our selections are structured today is very inefficient" (`render.zig:1301-1311`; `Screen.zig:95-97`). Every writer must keep the bits up to date.
- **Applies here:** the Sidebar redraws after every `select` wake, even when nothing visible changed (`sidebar_app.py:93-113`), and each frame clears the screen with `\x1b[2J` (`scripts/kitty_workspaces/terminal.py:54`). Keep the last `SidebarView` and skip the write when the new one is equal (Ghostty's `needs_redraw`). On a change, rewrite only the lines that differ (the row dirty bit) instead of clearing the screen. The Picker draws every line on every keystroke (`crates/kitty_picker/src/main.rs:311-334`). Keep the previous `Frame` and emit `MoveTo` plus content only for lines that differ. Moving the selection then rewrites two lines. The cost is one retained frame.

### 7. Rendering follows events, vsync and timers, and the renderer is idle when nothing changes

- **Mechanism:** a wakeup renders at once. The old coalescing render timer is commented out, kept in case "we ever want to introduce a configuration to introduce a delay to coalesce renders" (`renderer/Thread.zig:499-514`). On macOS the display link runs only while "visible and ... cell or image changes or animation" (`generic.zig:1303-1311`), and its tick posts `draw_now`, which draws without updating (`:1078-1086`; `renderer/Thread.zig:519-535`). While vsync runs, only `draw_now` draws (`renderer/Thread.zig:466-468`). Animation timers exist only when needed. `animationWake()` returns null unless a custom shader animates (an 8 ms draw-only cadence, "i.e. 120fps") or a Kitty image animation is due (an update wake), and each wake recomputes the deadline with `Timer.reset` (`generic.zig:1107-1175`; `renderer/Thread.zig:588-652`). When the surface is invisible the thread skips updates and releases the swap chain (`renderer/Thread.zig:567-570`; `generic.zig:1217-1256`). On macOS, focus and visibility set the thread's QoS (`renderer/Thread.zig:259-287`). Synchronized output (mode 2026) skips rendering (`generic.zig:1423-1427`) with a 1000 ms reset timer so that "a bad actor can't hang the terminal" (`termio/Thread.zig:36-38`, `:381-391`; `termio/message.zig:74-77`). Visibility transitions do not stop the blink and draw timers. Those keep firing and check the flags, because maintaining their state across transitions "is going to be bug-prone" (`renderer/Thread.zig:326-331`).
- **Evidence:** as cited, plus `DisplayLink.zig:1-30` (why only the main thread may start or stop the link).
- **Why fast/lean:** an idle surface makes no frames and does no GPU work. A hidden one holds no swap chain. A draw-only wake skips the terminal lock altogether.
- **Cost/limit:** the cursor timer fires every 600 ms even when nothing else happens (five times slower under Valgrind, a hack with an issue link, `renderer/Thread.zig:733-747`). A display-link state change lags until the main thread runs its dispatch.
- **Applies here:** the Picker should wrap each frame in synchronized output (`\x1b[?2026h` … `\x1b[?2026l`) as the Sidebar already does (`terminal.py:54`), so kitty never shows half a frame. Neither TUI should run a periodic timer while idle. The Sidebar's `select` timeout is set only while a read retry is pending (`sidebar_app.py:98-101`), which is this rule. `scripts/kitty_drawer/toggle.py:27` polls every 20 ms while a toggle waits. That is bounded by the toggle's lock, but an event-driven wait (a watcher or socket) would match Ghostty's wakeup model [INFERENCE: whether kitty exposes a suitable event there was not checked].

### 8. A burst is batched only when the input is saturated, and a trickle is delivered at once

- **Mechanism:** the gather stage delivers on the first `EAGAIN` while fewer than `bridge_threshold = 1024` bytes are gathered (the size of macOS's per-read tty queue), so interactive output adds no latency. A saturated stream first retries `read` up to `bridge_spin_max = 16` times, then polls for 1 ms, with a total budget of `gather_budget_ns = 3 ms`, "well under one display frame" (`Exec.zig:1320-1357`, `:1575-1694`). If the parse stage goes idle during that wait, it interrupts the gather stage's poll through a self-pipe. The pipe is written only while `bridging` is set, so "an interactive terminal never pays the pipe syscalls" (`:1386-1401`, `:1497-1514`). A full buffer moves straight on to the next buffer without polling (`:1709-1711`). Resize follows a different rule: it is coalesced for 25 ms and the latest size wins, with a TODO to add a maximum wait (`termio/Thread.zig:27-34`, `:393-410`). Cursor-blink resets are limited to one per 500 ms under heavy output (`Termio.zig:719-735`).
- **Evidence:** the numbers are the source's: 4 buffers ("Less than 4 there are minor slowdowns, above 4 there are no improvements", M4 Max, `Exec.zig:1306-1313`); 8–16 spins "catches over 90% of the gaps and nearly doubles the saturated drain rate" (`:1337-1339`).
- **Why fast/lean:** without the gather stage, `cat` stalled because "there are windows in the `process()` part where we aren't draining the kernel pty fd" (`Exec.zig:1281-1292`).
- **Cost/limit:** up to 16 extra ~0.5 µs `read` syscalls per refill gap on saturated streams, 3 ms of added latency at worst, a 1 ms poll, and an extra thread. Windows keeps the serial loop (`Exec.zig:1277`, `:142`).
- **Applies here:** the Sidebar's `RowBurst` waits for `ROW_QUIET_S = 0.03` of quiet, capped at `ROW_MAX_WAIT_S = 0.1` (`scripts/kitty_workspaces/sidebar_push.py:1-12`, `:45-48`). That is a trailing debounce, and it adds 30 ms even to a lone tab switch. Ghostty's rule suggests a leading edge: push immediately when no burst is active, then debounce whatever follows. The cost is one extra row step per burst. The snapshot pass (`change_tracker.py:19-23`, `BURST_S = 0.2`) is not latency-sensitive and should stay trailing.

### 9. GPU memory is preallocated, reused, grown by doubling, and released when hidden

- **Mechanism:** three `FrameState`s rotate behind a semaphore (`generic.zig:302-354`). Each sync copies into an existing buffer and reallocates at 2× only when the data no longer fits (`metal/buffer.zig:69-123`). Per-row CPU lists keep their capacity across frames (`cell.zig:129-133`). Textures are re-uploaded only when the atlas's `modified` counter has moved past the frame's stamp (`generic.zig:1889-1905`), and `setFontGrid` zeroes the stamps to force a sync (`:1324-1331`). The background-image buffer and render target use the same stamp-compare pattern (`:1853-1887`). The swap chain is created lazily at draw time, "because resource creation must happen somewhere our graphics API allows it" (`:1771-1783`), and freed while hidden. Images are kept ("we don't want to reupload images every time the terminal is brought back", `:1238-1240`).
- **Evidence:** `generic.zig:356-484`, `:1776-1909`, `:3674-3691`; `cell.zig:82-127`.
- **Why fast/lean:** steady-state frames allocate nothing on the GPU, and a frame in which no glyph was added touches no texture.
- **Cost/limit:** buffers never shrink below their high-water mark while visible. An atlas change uploads the whole texture (`replaceRegion(0, 0, atlas.size, atlas.size, ...)`, `generic.zig:3690`) into each of the three frames in turn. A frame waits on the semaphore when the GPU lags three frames behind (`:1811-1813`).
- **Applies here:** the Picker builds a new `Frame` with fresh `Vec`s on every draw (`crates/picker/src/layout.rs:131-134` and the `Vec::new()`s below). Keep one frame and one output `Vec<u8>` across draws, clear them, build the escape sequences into the reused buffer, and `write_all` once inside the 2026 bracket. Rust's stdout is a `LineWriter` with a small buffer, so a long frame with no newlines may go out in several `write` syscalls [INFERENCE: from std's documented stdout buffering, not measured]. One buffer per frame equals Ghostty's one-sync-per-frame.

### 10. A font grid is shared by key, reference-counted, and replaced instead of mutated

- **Mechanism:** `SharedGridSet.ref(config, size)` builds a `Key` and either increments an existing grid's refcount or builds the expensive `Collection` and grid (`SharedGridSet.zig:88-154`). `deref` frees the grid at zero (`:411-431`). A surface whose font size changes refs a new grid, then sends `font_grid{grid, set, old_key, new_key}` to its renderer, which "MUST accept the new font grid and deref the old" (`Surface.zig:2549-2585`). The renderer swaps the grid under `draw_mutex`, resets its shaper cache and marks itself fully dirty, because "cached rows may still reference an outdated atlas" (`generic.zig:1314-1358`; `renderer/Thread.zig:397-400`). The old grid's last reference is dropped on the renderer thread, after the renderer stopped using it. A shared grid is never mutated for one surface. Changing it "would cause a major disruption in the rendering of multiple surfaces" (`SharedGrid.zig:13-18`). Font discovery is created once and kept, because "some font discovery mechanisms (i.e. fontconfig) are unsafe to reinit" (`SharedGridSet.zig:454-466`).
- **Evidence:** `SharedGridSet.zig:1-9`, `:433-472`, `:559-600`; `SharedGrid.zig:1-18`.
- **Why fast/lean:** N windows with the same font share one atlas pair, one glyph cache and one set of loaded faces. Only a size or config change pays for a new grid.
- **Cost/limit:** the map's `eql` compares hashes only (`SharedGridSet.zig:447-449`), so a Wyhash collision between two configs would silently share the wrong grid. A size change rebuilds the whole stack. The surface must keep the key alive (`Surface.zig:82`, `:871`).
- **Applies here:** kitty already shares fonts, so there is nothing to build at the font level. The pattern fits the warm Command table, which `picker_warmup_watcher.py` builds once per kitty process and the launcher reuses (about 1 ms against 46–53 ms cold, `scripts/picker_warmup_watcher.py:1-12`). Key it by what it was built from (keymap and options identity) and rebuild by swapping on config reload, never by mutating it in place. `scripts/leader_chord/chord_code.py:12-16` keys the Leader chord's kept mode by the mtime and size of the files it loads. Keying by a content hash would also survive an mtime-preserving copy, at the cost of hashing the file on every leader press [INFERENCE: hash cost not measured].

### 11. Glyph caches check under a read lock first, double-check under the write lock, and cache misses

- **Mechanism:** `getIndex` and `renderGlyph` look up a packed 64-bit key under the shared read lock, "almost always true and only requires a read lock". On a miss they take the write lock and `getOrPut`, re-checking in case "another thread beat us to it", and cache negative results as well (`SharedGrid.zig:163-239`, `:415-505`). `CodepointKey` is a `packed struct(u64)` hashed as `x ^ (x >> 32)` with bitwise equality (`:507-523`). The first `getIndex` that resolves to a deferred face loads it, so that later calls need no load synchronisation (`:163-168`, `:199-236`). When the atlas fills, the glyph cache doubles it and retries once (`:483-493`). The renderer polls the atlas's atomic `modified` counter without the lock and takes the shared lock only when it must copy (`generic.zig:1890-1897`).
- **Evidence:** `SharedGrid.zig:53-76`, `:118-125` (capacity 128 for each cache, "picked empirically"); `Atlas.zig:42-51`, `:313-364`.
- **Why fast/lean:** steady state is one shared lock and one hash probe per glyph, and readers on different surfaces never contend with each other.
- **Cost/limit:** the atlas only grows, each time doubling the area, until the grid is dropped (`clear` "doesn't reclaim any previously allocated memory", `Atlas.zig:366`). `grow` holds the write lock while it copies the old pixels. The square layout wastes space (`Atlas.zig:9-14`).
- **Applies here:** the Picker's matcher builds a `Utf32Str` for every searched field of every row on every keystroke (`crates/picker/src/matching.rs:110-190`). Rows are fixed for an open, so keep each field's converted haystack once per open, keyed by row index, as Ghostty keeps the glyph for a key. The cost is memory proportional to the row file [INFERENCE: worth doing only if a trace (`crates/picker/src/trace.rs`) shows filtering dominating on a large row file]. Highlighting already runs only for shown rows (`matching.rs:133`), which matches "process only the visible range".

### 12. The shaping cache is bounded and keyed by content rather than position

- **Mechanism:** `TextRun.hash` is a Wyhash over the codepoints and their cluster offsets relative to the run start, the run length and the font index, so that "identical runs in different positions [in] the row produce the same hash" (`shaper/run.zig:13-39`, `:87-100`, `:301-315`). The cache is a `CacheTable` of 256 buckets × 8. A hit rotates the entry to the end of its bucket, and insertion into a full bucket evicts the oldest (`cache_table.zig:79-121`). Shaping goes through it for every run of a dirty row (`generic.zig:3024-3050`), and a failed `put` is ignored because the cache "is just a performance optimization". The cache is reset whenever the font grid or font features change (`generic.zig:1338-1343`, `:2186-2191`).
- **Evidence:** `shaper/Cache.zig:1-10` ("shaping was the most expensive part of rendering text (accounting for 96% of frame time on my machine)"), `:32-45`. `benchmark/ShaperRows.zig:1-4` measures "the per-frame cost a cache can't hide", which is run iteration.
- **Why fast/lean:** a fixed footprint with no rehashing, O(8) probes, and repeated prompts and status lines hit the cache wherever they appear.
- **Cost/limit:** keys are compared by hash only, and a collision renders wrong glyphs while "the core data would be correct" (`run.zig:14-19`). 2048 entries is a guess ("These numbers are guesses", `Cache.zig:37-41`). Each entry is a heap-duplicated slice.
- **Applies here:** cache Sidebar and Picker line layout by content, not by row index. `text_cells.fit`/`cell_width` and `layout.rs` lay out the same names and titles again on each draw. A small fixed-size map from (text, width) to the fitted line would carry cached lines across scrolls and reorders. Do it only if a profile shows layout cost, and bound the map by construction (a fixed capacity, or "what the last frame used").

### 13. Font loading is deferred, and built-in glyphs need no font

- **Mechanism:** a `Collection` holds `DeferredFace`s carrying the discovery pattern plus a cached charset and langset, so `hasCodepoint` answers without loading the face (`Collection.zig:10-15`; `DeferredFace.zig:1-6`, `:37-53`). The resolver walks the faces in priority order, then system fallback discovery for the regular style (`CodepointResolver.zig:100-120`, `:169-217`). A failed codepoint-map lookup is cached as `null` "so we don't do a lookup again later" (`:264-267`). Box drawing, powerline and similar glyphs come from the sprite face, whose range table is built and checked for overlaps at compile time (`sprite/Face.zig:55-145`). The backend's fields are `void` where they do not apply (`DeferredFace.zig:21-35`).
- **Evidence:** as cited; `SharedGrid.zig:88-102` requires `load_options` so that deferred loading always works.
- **Why fast/lean:** startup loads only the primary faces, and a fallback face costs memory only once a glyph needs it. Grid-perfect box drawing does not depend on which fonts are installed.
- **Cost/limit:** the first time a new script or emoji appears, discovery and loading run inside the renderer's frame under the grid write lock [INFERENCE: from `getIndex` being called during `rebuildCells`].
- **Applies here:** register cheap descriptors at start and load the heavy thing on first use. The Command palette's warm-up on the first main-loop tick (`picker_warmup_watcher.py`) is the eager version, chosen because the first open must be fast (ADR-0001). The Picker sources in `scripts/pickers/` should gather their rows (ssh hosts, project folders, ksession Sessions) only when that Picker opens, and cache a failed lookup as well as a successful one.

### 14. Backends and optional features are chosen at compile time

- **Mechanism:** `Renderer = GenericRenderer(GraphicsAPI)`, where `GraphicsAPI` is a `switch (build_config.renderer)` over Metal and OpenGL, "so that every build has exactly one renderer implementation" (`renderer.zig:35-45`). The default is Metal on Darwin and OpenGL elsewhere (`renderer/backend.zig`). The app runtime is a compile-time switch on artifact (`exe`/`lib`/`wasm_module`) and `app_runtime` (`apprt.zig:39-50`; `build_config.zig:41-43`). Optional hooks are probed with `@hasDecl` (`loopEnter`, `setMacOSDisplayID`: `renderer/Thread.zig:221-223`, `:437-441`), and optional subsystems are behind comptime flags (`compression_enabled`, `renderer/Thread.zig:166-170`; `DisplayLink` is `void` off macOS, `generic.zig:44-47`). Metal rejects an unsupported OS or apprt with `@compileError` (`Metal.zig:61-89`). OpenGL binds its context to the render thread in `threadEnter`, because GL state is thread-local (`OpenGL.zig:197-214`).
- **Evidence:** as cited.
- **Why fast/lean:** no vtables on the hot path, dead backends are absent from the binary, and an unsupported combination fails the build instead of failing at run time.
- **Cost/limit:** one binary per platform/runtime combination. Switching renderer means rebuilding. The generic renderer must stay compatible with every API it is instantiated with.
- **Applies here:** decide once, at load. The Sidebar row step picks the kitty-object reader or the `ls` fallback (`sidebar_push.py:1-12`). Make that a choice made once per kitty process, not per pass, unless the reader fails (it already fails loudly through `KittyInternalsChanged`). The Picker's `Tracer(Option<…>)` already reads no clock when tracing is off (`crates/kitty_picker/src/main.rs:206-234`). Put optional Rust capabilities behind cargo features rather than runtime flags.

### 15. Error paths are part of the design: frames stay valid, failures are injected, and benchmarks are reproducible

- **Mechanism:** a frame's fallible work comes first, then `errdefer comptime unreachable` turns any later error into a compile error (`generic.zig:1628-1629`, `:2675-2677`; `cell.zig:119-120`; `Atlas.zig:331-332`). A cell rebuild that runs out of memory keeps the previous buffer, "frozen contents" (`generic.zig:1659-1665`). A failed row is cleared and the loop continues (`:2750-2757`). `tripwire` failure points sit before `try`s whose `errdefer` matters: in grid init (`SharedGrid.zig:78-82`, `:120-128`), atlas init, reserve and grow (`Atlas.zig:95-98`, `:128-130`, `:308-311`), and glyph rendering (`SharedGrid.zig:427-449`). They compile to nothing outside tests. The `crash` messages panic the IO or renderer thread on purpose (`renderer/Thread.zig:304`; `termio/Thread.zig:324`), and the crash report records the thread type and surface (`crash/sentry.zig:28-47`). AFL++ harnesses fuzz the OSC parser, the VT parser and the full stream, where "the first byte of each input selects between the slice path (SIMD fast-path) and the scalar path", a differential test of the fast and reference paths (`test/fuzz-libghostty/README.md:1-20`). Benchmarks keep generation and measurement apart ("Do not pipe `ghostty-gen` directly into `ghostty-bench`"), reuse identical inputs across revisions, use fixed seeds and `ReleaseFast`, and compare with `hyperfine` (`benchmark/AGENTS.md`). Untimed `setupFn`/`teardownFn` and signposts are in `benchmark/Benchmark.zig:29-80`.
- **Evidence:** as cited; `benchmark/ShaperRows.zig:29-49` (options for rows, columns, iterations and an input file written to the terminal during the untimed setup).
- **Why fast/lean:** the hot path carries no defensive code, because invariants are enforced at compile time or in tests, and instrumentation costs nothing when off.
- **Cost/limit:** the tripwire points are curated by hand ("The enum must be hand-curated", `tripwire.zig:16-19`), and nothing yet asserts that every point is covered (`:73-80`).
- **Applies here:** the snapshot pass writes several files per burst. Using the fakes in `scripts/kitty_workspaces/fakes.py` and `snapshot_fakes.py`, inject a failure at each kitty read and each file write, and assert that the snapshot index and files stay consistent (temp-file-then-rename, as `snapshot_files.py:48` starts). That is the Python form of `tripwire`. For the Picker, compare a fast path against the reference path in a differential test, as the Ghostty fuzzer compares SIMD and scalar. Keep the ADR practice of measuring inside kitty with pre-built inputs, the analogue of `ghostty-gen` then `ghostty-bench`.

## Anti-patterns they avoid

- **Rendering per byte or per message.** Producers notify once per slice or drain, and the renderer renders once per wakeup (`Termio.zig:757-762`; `termio/Thread.zig:374-378`; `renderer/Thread.zig:487-493`).
- **Blocking on a full queue while holding the consumer's lock.** Senders try `.instant`, then unlock, notify and block, then relock (`termio/mailbox.zig:84-95`). A thread never queues to its own mailbox (`Termio.zig:514-519`).
- **Leaving fairness to an unfair mutex.** `lockDemand`/`yieldToDemand` with a 1 ms bound (`renderer/State.zig:54-105`).
- **Starting or stopping CVDisplayLink off the main thread.** That once froze the whole app; every change now goes through `dispatch_async` (`DisplayLink.zig:4-30`).
- **Holding peak memory forever.** The `RenderState` is reset every 100,000 frames, and the swap chain is released while hidden (`generic.zig:277-281`, `:1232-1256`).
- **Copying large state every frame.** The palette is copied only on redraw, and pins are rewritten only when they changed (`render.zig:1049-1054`, `:1210-1239`).
- **Mutating a shared resource for one user.** A new `SharedGrid` is built instead (`SharedGrid.zig:13-18`).
- **An extra message channel for data that changes with frames.** The scrollbar is read inside the frame snapshot (`generic.zig:1495-1500`).
- **Letting a program freeze the screen.** Synchronized output always ends after 1 s (`termio/Thread.zig:36-38`).
- **Waiting on the hot lock for background work.** Compression only ever uses `tryLock` and backs off (`renderer/Thread.zig:835-857`).
- **Fragile timer state machines.** Timers keep firing across visibility changes and check the flags themselves (`renderer/Thread.zig:326-331`).
- **Touching memory just to mark it free.** `UntouchedPool` keeps its free list outside the items so that demand-paged pages are never faulted in (`datastruct/untouched_pool.zig:6-23`). `LimitedAllocator` caps any single allocation (`datastruct/limited_allocator.zig:4-6`).

## Further reading

- `reference/ghostty/src/termio/Exec.zig:1269-1827`: the whole gather/parse pipeline, including the Windows serial loop.
- `reference/ghostty/src/terminal/render.zig:900-1414` and `:2650-2901`: `beginUpdate` and `RowBuilder` (cell group masks, style runs).
- `reference/ghostty/src/renderer/generic.zig:1371-2043`: `updateFrame` and `drawFrameLocked` end to end.
- `reference/ghostty/src/renderer/generic.zig:2630-3100`: `rebuildCells` and `rebuildRow` with run iteration and the shaper cache.
- `reference/ghostty/src/renderer/State.zig`: the lock handoff, 235 lines.
- `reference/ghostty/src/renderer/DisplayLink.zig`: a worked example of serialising state changes onto one thread.
- `reference/ghostty/src/font/SharedGrid.zig`, `SharedGridSet.zig`, `Atlas.zig`: the font cache stack.
- `reference/ghostty/src/font/Collection.zig:700-900`: deferred entries and the special-index encoding.
- `reference/ghostty/src/datastruct/cache_table.zig`, `blocking_queue.zig`, `message_data.zig`, `untouched_pool.zig`.
- `reference/ghostty/src/tripwire.zig`, `reference/ghostty/test/fuzz-libghostty/README.md`, `reference/ghostty/src/benchmark/AGENTS.md`.
- Consumer side: `crates/kitty_picker/src/main.rs:144-334`, `scripts/kitty_workspaces/sidebar_app.py`, `sidebar_push.py`, `change_tracker.py`, `terminal.py`, `docs/adr/0002-*.md`, `docs/adr/0004-*.md`.
