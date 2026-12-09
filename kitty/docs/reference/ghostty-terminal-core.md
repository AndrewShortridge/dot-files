# Ghostty terminal core: memory and performance primitives

What Ghostty's terminal state and VT parsing core (`src/terminal/`, with `src/simd/`, `src/unicode/`, `src/datastruct/`, `src/fastmem.zig`, `src/tripwire.zig`) does to stay fast and lean: how a page of cells is laid out in memory, how rare data moves to side tables, how scrollback is bounded, compressed and addressed, how bytes become cells with as little per-byte work as possible, and the checks that keep it correct. Everything here is read from the shallow clone at `reference/ghostty`, upstream commit `67dd25c`. Paths are repo-relative. Figures are only the ones the source states; `[INFERENCE]` marks my own conclusions. Each "Applies here" note points at this kitty config (Python kittens, remote-control scripts, Rust Picker) and is a suggestion, not something already done.

## Primitives

### `Offset(T)`, `OffsetBuf`: typed offsets in place of pointers
- Where: `reference/ghostty/src/terminal/size.zig:40-145`.
- What: `Offset(T)` is a `packed struct(OffsetInt)` holding a byte offset from the page's "true base", and `ptr(base)` turns it into a `[*]T`. `Offset(T).Slice` adds a `len`. `OffsetBuf` lets nested structures (hash maps, sets, allocators) lay themselves out inside one buffer, with every offset measured from byte zero of the allocation.
- Invariants: `OffsetInt == u32`, which a test pins (`size.zig:180-185`), so a page can be at most `maxInt(u32)` bytes (`max_page_size`, `size.zig:8`). The comment above it still says u16/65 KB, but the code and the test say u32. `ptr` asserts alignment (`size.zig:66-67`).
- Cost: 4 bytes per reference instead of 8. Every access does one add against the base.

### `Page`: one contiguous zeroed block per screen section
- Where: `reference/ghostty/src/terminal/page.zig:147-237` (struct), `:1950-1999` (`layout`), `:2001-2086` (`MetaLayout`).
- What: one mmap'd, page-aligned block laid out as `[rows][cells][styles, graphemes, strings, hyperlinks]` (`page.zig:1953-1962`). The `Page` value holds only offsets, `size`, `capacity` and a `dirty` bit.
- Invariants: zero is the empty state everywhere. `initBuf` writes only the row headers (`page.zig:260-323`). The cell array starts on a cache line (`cells_align`, `page.zig:134-145`). `size <= capacity`, and capacity is fixed when the page is created (`page.zig:225-232`).
- Cost: copying a page is one `memcpy` (`cloneBuf`, `page.zig:693-709`). `reinit` zeroes it as u64 words, "empirically quite a bit faster" (`page.zig:333-339`).

### `Cell`: an 8-byte packed cell
- Where: `reference/ghostty/src/terminal/page.zig:2471-2779`.
- What: `packed struct(u64)` holding a 2-bit `content_tag`, a 24-bit content union (a u21 codepoint, a palette index, or RGB), a 16-bit `style_id`, a 2-bit `wide`, `protected`, `hyperlink`, a 2-bit `semantic_content` and 16 bits of padding.
- Invariants: the all-zero cell is a valid empty cell (`page.zig:2473-2474`). `style_id == 0` is the default style and needs no lookup (`page.zig:2498-2500`). A cell with only a background colour stores it inline (`bg_color_palette`/`bg_color_rgb`) "so that cells with only backgrounds don't take up style map space" (`page.zig:2532-2536`).
- Cost: 8 bytes per cell whatever it holds. Graphemes, styles and links cost extra only when used.

### `Row`: an 8-byte row header with summary flags
- Where: `reference/ghostty/src/terminal/page.zig:2271-2469`.
- What: `packed struct(u64)` holding an `Offset(Cell)` to the row's cells, `wrap`/`wrap_continuation`, the summary flags `grapheme`, `styled`, `hyperlink`, `semantic_prompt`, `kitty_virtual_placeholder`, `dirty` and `blank`, and 22 bits of padding.
- Invariants: each flag may be wrongly set but never wrongly clear (`styled` `:2289-2299`, `dirty` `:2324-2335`, `blank` `:2337-2361`). `reset` asserts the row holds no managed memory (`:2465-2468`).
- Cost: `markWritten` sets dirty and clears blank in one load and one store, which is "measurable when printing text" (`page.zig:2417-2427`).

### `Capacity`, `std_capacity`, `Layout`
- Where: `reference/ghostty/src/terminal/page.zig:2089-2269`.
- What: rows and cols, plus a capacity for each side table (styles, grapheme bytes, string bytes, hyperlink bytes, hyperlink cells). `std_capacity` is 215x215 cells, 128 styles and 8192 grapheme bytes (`page.zig:2094-2099`). `adjust`/`fitRows` trade rows for cols within the same byte budget (`page.zig:2171-2253`).
- Invariants: a comptime check guarantees that the standard capacity at max cols still fits `max_page_size` (`PageList.zig:553-558`).
- Cost: the standard page is the unit the pool hands out, "400 KiB on ReleaseFast targets" (`src/terminal/compress/AGENTS.md`, Benchmarking).

### `RefCountedSet` (used for `style.Set` and `hyperlink.Set`)
- Where: `reference/ghostty/src/terminal/ref_counted_set.zig:9-60` (contract), `:76-80` (load factor), `:126-144` (`psl_stats`). Styles: `reference/ghostty/src/terminal/style.zig:20-37`, `:658-692`.
- What: an open-addressed Robin Hood table of item ids over a flat item array, living inside the page's memory. `add`, `use`, `release` and `get(id)` are O(1) by id. A style is a 16-byte `packed struct(u128)` hashed straight from its bits (`style.zig:658-665`).
- Invariants: id 0 is reserved (the default). A dead item stays in place until its id or slot is needed again ("Dead items are removed later", `ref_counted_set.zig:30-31`). When the set is full, `add` returns `OutOfMemory` and "the caller decides what to do" (`:15-16`). The load factor is 0.8125 (`:79`).
- Cost: a release is a counter decrement. Deletion work is deferred and paid in bulk.

### `BitmapAllocator`
- Where: `reference/ghostty/src/terminal/bitmap_allocator.zig:10-75`.
- What: a fixed number of power-of-two chunks, one bit each in u64 words, addressed by offsets. A `search_start` hint skips words already known to be full.
- Invariants: an all-zero bitmap means everything is free, so `initAssumeZeroed` writes nothing (`:63-75`).
- Cost: it can fragment, and the source says so (`:20-24`). Chunk sizes are tuned per use: 4 codepoints for graphemes ("most skin-tone emoji are <= 4 codepoints", `page.zig:84-95`) and 32 bytes for OSC 8 strings (`page.zig:102-118`).

### `AutoOffsetHashMap`
- Where: `reference/ghostty/src/terminal/hash_map.zig:1-40`.
- What: a fork of the std HashMap that stores offsets, so a page `memcpy` keeps the map valid. Its layout size can be computed ahead of time, and removal uses backward-shift deletion instead of tombstones, because "a fixed-capacity map cannot outgrow tombstone buildup" (`:26-35`).
- Cost: a removal may move other entries, so pointers into the map are invalidated (`:37-40`).

### Grapheme and hyperlink side tables
- Where: graphemes `reference/ghostty/src/terminal/page.zig:1700-1760` (`appendGrapheme`). Hyperlinks `reference/ghostty/src/terminal/hyperlink.zig:14-22`, `:75-90`.
- What: the cell offset maps to an `Offset(u21).Slice` (graphemes), or to a hyperlink id whose `PageEntry` URI and id strings live in `string_alloc`. "It's very unlikely a cell is a hyperlink, so its a waste to store the hyperlink ID in the cell itself" (`hyperlink.zig:19-22`).
- Invariants: `content_tag == codepoint_grapheme` if and only if the map holds an entry for the cell (checked by `verifyIntegrity`, `page.zig:464-488`). A grapheme stops growing at `grapheme_max_len = 64` codepoints (`page.zig:92`, `:1733-1735`).

### `PageList`, `Node`, serials
- Where: `reference/ghostty/src/terminal/PageList.zig:51-307` (Node), `:401-516` (fields).
- What: an intrusive doubly linked list of nodes. Each node holds a `Data` union, `resident: Page` or `compressed: compression.Page` (`:88-91`), plus `owned: pool|heap` (`:65-77`) and a `serial` generation (`:407-431`).
- Invariants: `owned` has no default "so that every construction site is forced to make an explicit decision" (`:75-77`). Serials are never reused. `page_serial_epoch` advances only on `reset` (`:421-431`).
- Cost: `rows()`, `cols()` and `capacity()` read metadata without touching (or decompressing) page memory (`:224-245`).

### `MemoryPool` and `UntouchedPool`
- Where: `reference/ghostty/src/terminal/PageList.zig:309-399`, `reference/ghostty/src/datastruct/untouched_pool.zig:6-32`.
- What: three pools. Fixed-size standard pages come from an `UntouchedPool`, and nodes and pins come from their own pools. The pre-allocation counts are `page_preheat = 4`, `node_preheat = 1` and `pin_preheat = 2` (`PageList.zig:35-49`).
- Invariants: the pool keeps its free list outside the items, so "an idle item in the pool costs no physical memory, only virtual memory" (`PageList.zig:341-347`). Every path that returns an item must zero it first.

### `Pin` and tracked pins
- Where: `reference/ghostty/src/terminal/PageList.zig:8009-8034`, `:6537-6608`. Highlights: `reference/ghostty/src/terminal/highlight.zig:20-60`. Selection bounds: `reference/ghostty/src/terminal/Selection.zig:32-50`.
- What: `{node, y, x, garbage}`. An untracked pin is a plain value that is valid until the next structural edit. A tracked pin is heap-allocated and registered in `tracked_pins`, and every edit that moves rows rewrites it.
- Cost: "This isn't cheap so callers should limit the number of active pins" (`PageList.zig:8021-8023`).

### `Limits`
- Where: `reference/ghostty/src/terminal/PageList.zig:7824-8007`.
- What: separate `bytes` and `lines` limits, each an explicit value with a floor (`min`) computed from the screen size. `enforce` removes whole historical pages only.

### `compression.Page`, LZ4 and `terminal/mem`
- Where: `reference/ghostty/src/terminal/compress/Page.zig:1-80`, `reference/ghostty/src/terminal/mem.zig:1-37`, `:147-160`, `:343-355`, `reference/ghostty/src/terminal/compress/AGENTS.md`.
- What: an LZ4 block of the page memory plus the complete `Page` value. The OS drops the physical pages, but the virtual range stays mapped (Linux `MADV_DONTNEED`, Darwin `MADV_FREE_REUSABLE`/`FREE_REUSE`).
- Invariants: a page is compressed only when the result beats break-even (`requiredScratch`, `Page.zig:58-80`). A restore can never fail on allocation, because the mapping is still there.

### `Mask(T, fields, group_len)`
- Where: `reference/ghostty/src/terminal/page.zig:2781-3031`.
- What: comptime field masks over packed-struct backing integers, with vector OR-reduce over a group of values. "A masked compare can then answer a multi-field question with one AND and one compare" (`:2834-2842`).

### `Parser` and `parse_table`
- Where: `reference/ghostty/src/terminal/Parser.zig:14-30`, `:196-226`, `:257`. `reference/ghostty/src/terminal/parse_table.zig:1-55`, `:360-374`.
- What: the vt100.net DEC state machine. A comptime `[256][State]Transition` table decides each transition, and `next(c)` returns a fixed `[3]?Action`. Parser state is fixed-size: `MAX_INTERMEDIATE = 4`, `MAX_PARAMS = 24` u16 params, and a separator bitset.

### `Stream`
- Where: `reference/ghostty/src/terminal/stream.zig:733-1010`, `:1290-1593`.
- What: wraps `Parser` and `UTF8Decoder`, drives the handler, and contains every bulk path (SIMD ground decode, printable runs, OSC/APC string slurping, CSI fast paths).

### `UTF8Decoder`, `simd.vt`, `simd.indexOf`, `simd.codepointWidth`
- Where: `reference/ghostty/src/terminal/UTF8Decoder.zig:1-56`, `reference/ghostty/src/simd/vt.zig:6-50`, `reference/ghostty/src/simd/vt.cpp:20-246`, `reference/ghostty/src/simd/index_of.zig`, `reference/ghostty/src/simd/codepoint_width.zig`.
- What: a byte-at-a-time Hoehrmann DFA (two small tables, no allocation) for the scalar path. A Highway/simdutf C++ kernel decodes UTF-8 up to the next ESC and reports whether everything it consumed was ASCII. Scalar Zig fallbacks are kept for builds without SIMD (wasm).

### `unicode.lut.Tables` and `Properties`
- Where: `reference/ghostty/src/unicode/lut.zig:1-20`, `:134-145`. `reference/ghostty/src/unicode/props.zig:10-35`. `reference/ghostty/src/unicode/props_table.zig:1-18`.
- What: a 3-stage table generated at build time: `stage3[stage2[stage1[cp >> 8] + (cp & 0xFF)]]`. Each entry is a `packed struct(u16)`: width 0-2, `width_zero_in_grapheme`, grapheme break class and `emoji_vs_base`. Identical 256-entry blocks are deduplicated in the generator.

### `RenderState`, `SlidingWindow`, search `Thread`
- Where: `reference/ghostty/src/terminal/render.zig:29-60`, `reference/ghostty/src/terminal/search/sliding_window.zig:16-37`, `reference/ghostty/src/terminal/search/Thread.zig:1-8`, `:37-43`.
- What: consumers that copy what they need while holding the lock and do the expensive work after releasing it.

### `tripwire`, `fastmem`
- Where: `reference/ghostty/src/tripwire.zig:1-40`, `reference/ghostty/src/fastmem.zig:4-22`.
- What: `tripwire` lets tests inject failures at named points, and costs nothing outside tests. `fastmem` uses libc `memcpy`/`memmove` when libc is linked, and provides `rotateOnce` (one `memmove`) for shifting rows.

### Sizes stated in the source

| Item | Size or limit | Where |
|---|---|---|
| `Cell`, `Row` | 8 bytes each (`packed struct(u64)`) | `page.zig:2271`, `:2475` |
| `Style` | 16 bytes (`packed struct(u128)`), asserted at comptime | `style.zig:23`, `:666-671` |
| `Properties` (Unicode) | 2 bytes (`packed struct(u16)`) | `unicode/props.zig:10` |
| Offsets | u32, so a page is at most `maxInt(u32)` bytes | `size.zig:8-12`, `:180-185` |
| Rows/cols per page, unique styles/links | u16 (`CellCountInt`) | `size.zig:19-32` |
| Standard page | 215 x 215 cells, 128 styles, 8192 grapheme bytes, about 400 KiB | `page.zig:2094-2099`, `compress/AGENTS.md` |
| Grapheme chunk / max length | 4 codepoints / 64 codepoints | `page.zig:90-92` |
| String chunk | 32 bytes | `page.zig:114` |
| Default unique hyperlinks / linked cells per link | 4 / 16 | `page.zig:121-132` |
| Style/link set load factor | 0.8125 | `ref_counted_set.zig:80` |
| Robin Hood probe-length guard | 32 | `ref_counted_set.zig:144` |
| CSI params / intermediates | 24 / 4 | `Parser.zig:196`, `:209` |
| Stream decode buffer | 4096 codepoints on the stack | `stream.zig:855` |
| Pool preheat (pages / nodes / pins) | 4 / 1 / 2 | `PageList.zig:38-49` |
| Grow-hint memory | 3 pages | `PageList.zig:4588` |
| Pages inspected per incremental compression step | 8 | `PageList.zig:5624` |
| Search refresh | 24 ms ("40 FPS") | `search/Thread.zig:43` |
| Row `styled` flag speedup on erase | "around 4x" | `page.zig:2295-2298` |

## Principles

### 1. A page is one block of bytes, and everything inside it is an offset
- **Mechanism.** `Page.init` mmaps one page-aligned block. Rows, cells, the style set, the grapheme allocator and map, the string allocator and the hyperlink set and map are all carved out of it through `OffsetBuf` (`page.zig:245-323`, `:1950-2086`). No field holds a pointer into another allocation.
- **Evidence.** "The entire concept behind a page is that everything is stored as offsets so we can do a simple linear copy of the backing memory" (`page.zig:696-708`). The hash-map fork exists because the std map used pointers (`hash_map.zig:1-24`). The compressor stores the `Page` value as-is and restores the bytes to the same address, because "page internals use offsets, so a shallow page copy remains valid" (`compress/Page.zig:1-15`).
- **Why it is fast and lean.** Clone, snapshot, compress, pool, and hand to a renderer are each one bulk operation with nothing to fix up. References take 4 bytes, not 8.
- **Cost/limit.** A page is capped at 4 GiB (`size.zig:8-12`). Every access pays a base add. Every side table has a fixed capacity, so growing one means rebuilding the page (see 4).
- **Applies here.** The Picker deserialises each row into `Row { title: String, cells: Vec<Field>, footer: Vec<Field> }` (`crates/picker/src/protocol.rs:44-71`), which is 1 + 2N heap allocations per row. A single text buffer with `(u32 offset, u32 len)` spans per field would make the row file one allocation and keep rows fixed-size. `[INFERENCE]` Row counts today (Commands, windows, sessions) are hundreds, not millions, so measure the open-to-first-frame time before changing anything. Python: not applicable.

### 2. Zero means empty, and untouched memory is free
- **Mechanism.** Every cell, flag and allocator bitmap reads zero as empty. `initBuf` writes only the row headers, "so the OS pages behind everything else stay untouched until first use" (`page.zig:260-267`). `BitmapAllocator.initAssumeZeroed`, `StyleSet.initAssumeZeroed` and the hash maps write nothing (`bitmap_allocator.zig:63-75`). The page pool never reads or writes an idle item (`untouched_pool.zig:6-16`). Growing into a page's spare rows needs no clearing, because "rows in unused page capacity are always in the default zero state" (`PageList.zig:4269-4277`).
- **Why it is fast and lean.** Creating a page costs one mmap and a row-header loop. Demand paging means a preheated but unused page costs address space only (`PageList.zig:35-38`, `:341-344`).
- **Cost/limit.** It is a contract every writer must keep. Anything that returns memory to the pool must zero exactly the bytes it dirtied (`PageList.zig:4377-4392`), and safe builds assert that the rest is still zero.
- **Applies here.** Rust Picker: the `Default` impls (`Matcher::default`, `crates/picker/src/matching.rs:62-78`) already build empty `Vec`s without allocating. Keep "empty" a valid `Default` on new types. Python: not applicable.

### 3. Keep the hot record at 8 bytes and move rare data out behind small ids
- **Mechanism.** A `Cell` is a `u64` (`page.zig:2475`). Text with the default style uses `style_id = 0` and never touches the style table (`page.zig:2498-2500`, `Pin.style` `PageList.zig:8066-8074`). A cell with only a background colour stores it inline (`page.zig:2532-2536`). A hyperlink is one bit in the cell plus an entry in an offset map (`hyperlink.zig:19-22`). A multi-codepoint grapheme is a tag plus an entry in a chunk allocator (`page.zig:202-213`). A style is 16 bytes and stored once per page however many cells use it (`style.zig:20-37`).
- **Why it is fast and lean.** Scanning, copying, comparing and erasing cells moves 8 bytes per cell. Rare features cost memory only where they appear.
- **Cost/limit.** Rare-path work is slow by design. "Grapheme data is relatively rare so this is considered a slow path" (`page.zig:208-213`). Erasing or moving a grapheme cell has to update the map keyed by cell offset.
- **Applies here.** The row-file protocol already separates hot from cold. Only fields with `search: true` go through the matcher (`crates/picker/src/matching.rs:80-95`), and `footer` is drawn only for the selected row. Keep new per-row data (icons, previews) out of `searched`, and load it only for rows in view.

### 4. Side tables have fixed capacity: a full table returns a typed error, and the owner grows it
- **Mechanism.** `RefCountedSet.add` returns `OutOfMemory` when full (`ref_counted_set.zig:15-16`). `Screen.manualStyleUpdate` catches it, calls `increaseCapacity` (which doubles that one dimension and clones the page into a new node, `PageList.zig:4926-4971`), and falls back to splitting the page on `OutOfSpace` (`Screen.zig:2521-2544`). Clone errors map one to one onto the dimension that needs to grow (`IncreaseCapacity.forCloneError`, `PageList.zig:4860-4899`). Styles are interned when SGR changes, not on every print: "Our priority is to keep print fast" (`Screen.zig:2516-2520`).
- **Why it is fast and lean.** The page never resizes in place and has no growth policy of its own. The owner decides when to grow from measurements, and the print loop never allocates.
- **Cost/limit.** Growing copies the whole page. Doubling from zero would never terminate, so zero jumps straight to the standard default (`PageList.zig:4943-4954`). Interning takes a reference that must be released, and the ref count is checked with ">=" rather than "==" because fast paths trim rows without releasing (`page.zig:397-405`).
- **Applies here.** The nearest analogue is the which-key cache (`kittens/which_key_cache.py`): a full or stale cache should report it as a distinct outcome and let its owner rebuild it, rather than grow silently. Otherwise not applicable at this config's scale.

### 5. Summary flags may be wrongly set, never wrongly clear
- **Mechanism.** `Row.styled`, `hyperlink`, `grapheme`, `semantic_prompt` and `dirty` can be stale-true. `Row.blank` can be stale-false. `Page.dirty` marks whole-page changes.
- **Evidence.** `styled` makes erase operations "MUCH MUCH faster in the case that the row was never styled. At the time of writing this, the speed difference is around 4x" (`page.zig:2289-2299`). `managedMemory()` checks the flags "ordered on purpose for likelihood" (`page.zig:2439-2444`). `eraseRow` marks the whole page dirty because per-row marking "is slower and this is a hot function" (`PageList.zig:6043-6047`). The render state skips rows that are not dirty (`render.zig:538-548`).
- **Why it is fast and lean.** One bit read skips a whole row of work. Clearing a flag exactly would cost a scan, so it is never attempted.
- **Cost/limit.** A false positive costs a wasted slow path. A false negative is a visual artifact, and `verifyIntegrity` checks the `blank` direction (`page.zig:443-462`).
- **Applies here.** The Picker redraws every line on every key (`crates/kitty_picker/src/main.rs:311-333`). `Frame` already derives `PartialEq` (`crates/picker/src/layout.rs:113-118`). Keep the last `Frame`, compare it line by line, and emit `MoveTo` + spans only for changed lines, clearing everything after a resize. The Sidebar's `show` writes a whole `screen_frame` every time (`scripts/kitty_workspaces/terminal.py:85-87`) and can diff the same way.

### 6. Standard-size pages come from a pool, and new pages size themselves from measured use
- **Mechanism.** A page whose layout fits `std_size` is a pool item, anything larger is a heap allocation, and `Node.owned` records which. When the byte limit forces a prune, `grow` reuses the popped first page's pool item for the new last page, zeroing only the old layout's bytes (`PageList.zig:4303-4424`). `growCapacity` gives a new page what the last page used plus a 3-page ring of hints (`grow_hint_pages = 3`), and shrinks a dimension only after two light pages (`PageList.zig:4453-4584`). If the carried capacity does not fit a pool item, rows are traded for fit only when that keeps at least 90% of the heap page's rows per byte (`:4558-4576`). During a column reflow, `recycle_node` skips the pool round trip, because "that syscall pair per page is a significant part of reflow cost" (`PageList.zig:443-450`).
- **Evidence for the hints.** Random OSC 8 output with a one-page memory shrank and regrew the hyperlink map on "about one page in nine". Remembering three pages makes that "about one page in ninety" (`PageList.zig:4475-4479`). A trimmed page can hold "as few as about 68% of the standard rows", and using heap pages instead "kept the limit but was about 17% slower" (`:4504-4515`). The hyperlink set carries at least 32 entries, which "costs about 2 KB" (`:4736-4742`).
- **Why it is fast and lean.** Steady-state scrolling at the limit is a recycle, not an allocate/free pair. Output dense in styles or links stops paying the grow-by-copy on every page.
- **Cost/limit.** The page list can sit one pool item over its byte limit while trimmed pages exist (`:4511-4513`). `compact` produces exact-size heap pages whose freed pool items return only when the pool resets (`PageList.zig:3900-3914`).
- **Applies here.** The Rust Picker's `Matcher` already keeps `scored`, `hits`, `haystack`, `indices` and `best` across keystrokes (`crates/picker/src/matching.rs:39-56`). Keep that rule for the per-frame `Vec<Line>`/`Span` strings too: reuse last frame's buffers instead of allocating a fresh `String` per span (`layout.rs:104-111`). Python: not applicable.

### 7. Bound scrollback by bytes and lines, page by page, without cutting into the active area
- **Mechanism.** `Limits.enforce` removes whole historical pages from the front while either limit is exceeded. It stops at the page holding the top of the active area and fixes the viewport once after the loop (`PageList.zig:7899-7946`). The byte floor is the active area plus one extra page, "so that we can fit partial pages" (`:7948-7999`). The line floor is one standard page (`:8001-8006`).
- **Why it is fast and lean.** Pruning is O(pages), never a per-row copy, and a recycled page skips the allocator.
- **Cost/limit.** Both limits are heuristics at page granularity: "complete historical pages are the smallest unit that enforcement removes" (`:7884-7886`). Pins into a pruned page move to the next page and are marked `garbage` (`:7927-7933`, `:4347-4357`).
- **Applies here.** `kitty.conf:422` sets `scrollback_lines 20000`, a lines-only bound. kitty also offers a byte-bounded second buffer, `scrollback_pager_history_size` (MB), which is what `scripts/scrollback-viewer.sh` would page through. Decide whether you want that second buffer before raising the line count. The same "bound by count and by bytes" rule fits this config's own growing files (Workspace snapshot index, Sidebar log at `scripts/kitty_workspaces/sidebar_app.py:179`). `[INFERENCE]` Whether those are bounded today was not checked.

### 8. Compress cold history in bounded idle steps, and keep the mapping so restore cannot fail
- **Mechanism.** `compress(.incremental)` inspects at most `incremental_compression_max_inspected = 8` candidate pages per call and compresses at most one (`PageList.zig:5622-5624`, `:5686-5757`). Candidates are complete pages behind the active boundary and outside the viewport (`CompressionIterator`, `:5573-5620`). Progress is stored as a page serial, not a node pointer, "so it remains safe when PageList operations destroy, replace, or reuse nodes between steps" (`:5499-5506`). A verification pass reruns until it compresses nothing, which catches pages restored by search or scrolling (`:5507-5510`, `:5738-5756`). Mutations bump a 48-bit `activity_serial` that consumers compare to decide whether to start again (`:5525-5537`). `compressPage` builds the candidate in a borrowed pool item as scratch, gives up when the result exceeds break-even, then decommits strictly, and publishes the new state only after both steps succeed (`:5772-5856`).
- **Why it is fast and lean.** No step does unbounded work, so it can run between frames. Restore needs only `recommit` + decode, with no allocation (`compress/Page.zig:11-15`, `mem.zig:31-36`).
- **Cost/limit.** It works only where the OS can reclaim memory under a retained mapping, and elsewhere returns `.unsupported` (`PageList.zig:5689-5693`). Restoring on access costs latency, so decompression speed is ranked above compression speed (`compress/AGENTS.md`, Priorities). `page_size` counts logical bytes, not compressed ones (`PageList.zig:433-436`).
- **Applies here.** The Workspace change tracker already turns a burst of watcher events into one timed pass (`scripts/kitty_workspaces/change_tracker.py:1-28`), and ADR 0004 adds one tab per tick. The missing piece is the activity token. Keep a monotonic counter that each event bumps, have the snapshot pass record the value it wrote, and skip the pass when the counter has not moved, instead of comparing every tab's shape again.

### 9. Address positions by stable identity, and let the owner keep references up to date
- **Mechanism.** A `Pin` is `{node pointer, y, x}`. Untracked pins cost nothing and are valid until the next structural edit. Tracked pins are registered with the `PageList`, and every operation that moves rows rewrites them: `eraseRow` (`PageList.zig:6031-6038`), `compact` (`:3960-3965`), prune (`:4347-4357`). A node pointer kept across edits is checked by `nodeIsValid(node, serial)`. A reused pool item gets a fresh serial, and anything older than `page_serial_epoch` is rejected in O(1) (`:6588-6608`, `:4402-4407`). Erasing a row rotates 8-byte row headers with one `memmove` (`fastmem.rotateOnce`, `PageList.zig:6029`) and never touches cell bytes.
- **Why it is fast and lean.** Scrolling and printing leave untracked pins valid with no extra work. Only the few long-lived pins (viewport, cursor, selection, search) pay for updates.
- **Cost/limit.** Every tracked pin is scanned on every structural edit. `Selection` ordering goes through the slow `pointFromPin`, which the author dislikes (`Selection.zig:13-21`). Highlights are untracked by default (`highlight.zig:20-31`).
- **Applies here.** The CONTEXT.md term **Lasting tab id** is exactly a tracked identity: kitty's own tab id does not survive a restart, so the Workspace snapshot keeps its own. The Picker already names rows by their index in the row file and leaves deleted rows in place (`crates/picker/src/state.rs:8-10`), the same stable-identity rule. A remote-control script that holds a kitty window id across another `kitten @` call is holding an untracked pin. Re-resolve it (or check that it still exists) before acting on it, especially for the **Target window**.

### 10. Parse from a precomputed table with bounded state, and hand-code only the hottest states
- **Mechanism.** `parse_table.table` is generated at comptime as `[256][State]Transition`, and a missing entry becomes `(same state, .none)` (`parse_table.zig:17-55`, `:360-374`). `Parser.next` returns at most three actions in a fixed array, and CSI params live in a fixed `[24]u16` (`Parser.zig:196-226`, `:257`). Separately, `Stream.nextNonUtf8` handles `ESC [` and the `csi_param` digits and separators directly, with saturating arithmetic (`*|=`, `+|=`). `csi_param` is "the most common parser state other than ground by a fairly wide margin" (`stream.zig:1472-1523`). OSC and APC string bodies are taken in bulk with a vector compare up to the first terminator byte (`stream.zig:1297-1366`).
- **Why it is fast and lean.** The general machine is one table load per byte. The common sequences (SGR, cursor moves) never reach it, and long OSC 8 or kitty-graphics payloads are slurped a vector at a time.
- **Cost/limit.** The fast paths duplicate parser semantics, so they are disabled for handlers that hook `vtRaw` (the inspector), which must see every action (`stream.zig:1478-1482`). The comptime duplicate-transition check is still a commented-out TODO (`parse_table.zig:379-387`).
- **Applies here.** The Sidebar's `InputDecoder` (`scripts/kitty_workspaces/terminal_input.py:66-112`) concatenates `_pending + data` and rescans an unfinished CSI from its first byte on every read, and `_pending` has no cap. A small explicit state (`ground`/`esc`/`csi` plus a bounded param buffer, like `MAX_PARAMS`) resumes where it stopped and drops sequences that run too long. The cost today is tiny (keys are a few bytes), so make this change for robustness, not speed.

### 11. Cross boundaries in batches: decode in bulk, print in runs
- **Mechanism.** At ground, `nextSliceCapped` calls the SIMD `utf8DecodeUntilControlSeq` into a `cp_buf: [4096]u32` stack buffer. ASCII is never widened, and the handler reads the input bytes instead (`stream.zig:852-931`, `simd/vt.zig:15-24`). `printRuns` splits the decoded text into printable runs with a vector scan, and a single AND-test classifies C0 and C1 controls at once (`stream.zig:933-1009`, `:1429-1434`). `Terminal.printSliceOf` checks the modes that rule out the fast path once per slice, then specialises on width class and on whether a hyperlink is open (`Terminal.zig:628-729`). `printSliceStoreRun` writes cells as `template | (cp << shift)` a vector of u64 lanes at a time. The comment notes "Zig 0.16 (LLVM 21) no longer auto-vectorizes it" (`Terminal.zig:898-981`).
- **Why it is fast and lean.** The per-codepoint cost on plain text drops to a shift, an OR and a store. Checks, mode lookups and dirty marking happen per run, not per cell.
- **Cost/limit.** It is a second implementation. Anything unusual (insert mode, no wraparound, single shifts, zero-width characters, kitty placeholders, grapheme clustering after a pending wrap) returns 0 consumed and falls back to `print`, which remains the reference (`Terminal.zig:722-727`, `:740-865`). The debug build always goes byte by byte (`stream.zig:837-850`).
- **Applies here.** Remote control is this config's boundary. Batch it the way ADR 0003/0004 already do: one `kitten @ ls` read, then derive Workspaces, recency and Sidebar rows from that snapshot, rather than calling once per window. The Picker's `draw` already queues everything and flushes once (`crates/kitty_picker/src/main.rs:311-333`).

### 12. Answer multi-field questions with one masked integer compare
- **Mechanism.** `Mask(T, fields, group_len)` builds comptime masks over a packed struct's backing integer. The print fast path accepts a cell only if `{content_tag, style_id, wide, hyperlink}` equals a template, in one compare (`PrintSliceSimpleMask`, `Terminal.zig:983-992`). `Cell.isEmptyAll` and `hasTextAny` OR-reduce eight cells at a time (`page.zig:2731-2778`). Dirty scans OR-reduce row groups (`page.zig:2860-2862`). Unicode `Properties` is padded to u16 because a u9 backing integer "blocks LLVM from promoting temporaries to registers" (`unicode/props.zig:25-33`).
- **Why it is fast and lean.** One load reads every field, and the integer form vectorizes with `@splat`.
- **Cost/limit.** The layout becomes a performance contract. Unused bits must stay zero so that equal values have equal bits (`style.zig:20-22`, `:666-671`), and `Cell.init` bit-casts from zero to avoid uninitialised union bits that "Valgrind verifies" (`page.zig:2631-2640`).
- **Applies here.** Not applicable to the Python scripts. The Rust Picker's `Style { ink, selected }` is already `Copy` and small. Keep new per-span attributes in it, not in parallel `String`s.

### 13. Look Unicode properties up in a 3-stage table, and skip the lookup for bytes
- **Mechanism.** `lut.Generator` walks every codepoint, dedups 256-entry blocks, and emits `stage1/2/3` as Zig source at build time. `get` is two array loads plus one load of a 2-byte `Properties` (`unicode/lut.zig:1-20`, `:134-145`). The printer hardcodes width 1 for `cp <= 0xFF` (`Terminal.zig:760-791`) and reads the table only above that, once per batch start and run check (`Terminal.zig:842-865`, `:884-896`). A slower exact `codepointWidth` exists with a commented-out exhaustive cross-check against uucode, marked "UNCOMMENT THIS WHENEVER MAKING CODEPOINTWIDTH CHANGES" (`simd/codepoint_width.zig:27-40`).
- **Why it is fast and lean.** Lookups are constant time and cache-friendly, and identical blocks are stored once.
- **Cost/limit.** Adding a property can enlarge the tables, so changes should be benchmarked (`unicode/props.zig:1-5`). Width is clamped to 0-2.
- **Applies here.** `scripts/text_cells.py:19-28` calls `unicodedata.category` and `east_asian_width` for every character of every Sidebar or which-key label. Add Ghostty's bypass: if `text.isascii()` and has no controls, the width is `len(text)`. Cache `char_width` with `functools.cache`, which stays bounded because it is keyed by distinct characters. The Rust `text_width` (`crates/picker/src/layout.rs:570-577`) is table-driven through `unicode-width` and gains from the same ASCII shortcut. Both must keep matching kitty's own widths (text_cells.py is the one width owner).

### 14. Bound everything untrusted input can fill
- **Mechanism and evidence.** A grapheme stops at 64 codepoints, since "Terminal input is untrusted. In addition to bounding memory, this prevents repeated chunk growth and copying from becoming quadratic" (`page.zig:1733-1735`). CSI is capped at `MAX_PARAMS = 24` and `MAX_INTERMEDIATE = 4`, and the DCS overflow was a fuzz-found out-of-bounds write (`Parser.zig:196-209`, `:1105-1110`). Param digits use saturating math (`stream.zig:1502-1504`). `RefCountedSet` returns an error, not an unbounded probe, when a crafted input pushes the probe length to 32 (`ref_counted_set.zig:126-144`). Grapheme and string storage are capped at u32 bytes per page (`size.zig:34-38`). LZ4 decoders "must be memory-safe for arbitrary input bytes", with a stated margin argument for every wide copy (`compress/AGENTS.md`, Verifying Correctness).
- **Cost/limit.** Hostile input is silently truncated (extra combining marks are dropped) rather than rejected.
- **Applies here.** Cap `InputDecoder._pending` (principle 10). Reject oversize row files and over-long fields in `parse_row_file` (`crates/picker/src/protocol.rs:141`) before building `Row`s. Treat titles taken from kitty `ls` (set by programs inside the terminal) as untrusted when drawing: `shown` already replaces control characters (`layout.rs:579-585`), and `text_cells.py` should do the same before measuring.

### 15. Give consumers a copy, not a lock
- **Mechanism.** `RenderState` replaced per-frame screen clones that "was repeatedly a bottleneck blocking IO". `beginUpdate` runs under the terminal lock and `endUpdate` finishes on render-owned memory (`render.zig:29-60`). The search thread "trad[es] off memory usage (copying data to minimize lock time)" and refreshes at a fixed 24 ms ("40 FPS") instead of on every change (`search/Thread.zig:1-8`, `:37-43`). `SlidingWindow` keeps only the encoded text it still needs, in circular buffers (`search/sliding_window.zig:16-56`).
- **Cost/limit.** Duplicate memory for the copied state. A refresh timer means results lag behind the terminal by up to one interval.
- **Applies here.** kitty calls watchers on its main thread (`scripts/kitty_workspaces/change_tracker.py:3-5`). Keep the watcher to recording plus arming the timer (as now), and keep snapshot I/O and recipe parsing out of it. The Picker as a separate binary (ADR 0001, 0003) is this principle applied to kitty's UI thread.

### 16. Correctness is enforced by code: invariant checkers, failure injection, fuzzing, differential tests
- **Mechanism.**
  - **Invariant checker.** `Page.verifyIntegrity` checks graphemes, styles, hyperlinks, spacer placement and `blank` rows (`page.zig:341-360`, `:390-488`). `assertIntegrity` runs it only under `slow_runtime_safety`, and panics on a violation (`:375-388`). A counter (`pauseIntegrityChecks`) pauses it around multi-step edits (`:362-373`). `PageList` has its own check (`PageList.zig:830-841`), and `grow`/`compact`/`increaseCapacity` `defer self.assertIntegrity()`. The check is skipped under Valgrind, "our integrity checker" there (`page.zig:408-411`).
  - **Failure injection.** `tripwire` modules mark failure points (`PageList.zig:601-606`, `:721-727`, `:5626-5632`). Tests force each one with `errorAlways`, for example the decommit failure at `PageList.zig:9478`, because "Improper `errdefer` is one of the highest sources of bugs" (`tripwire.zig:1-12`).
  - **Fuzzing.** AFL++ harnesses for the parser, the OSC parser and the stream, each with a bump allocator reset per input (`test/fuzz-libghostty/src/fuzz_stream.zig:1-25`, `test/fuzz-libghostty/AGENTS.md`). Crashes become named regression tests (`Parser.zig:1105`, `stream.zig:5578`, `PageList.zig:16837`).
  - **Split independence.** Stream tests feed input at every split point and check the result equals one call (`stream.zig:6254-6275`), and they replay the minimised fuzz corpus as a differential check (`stream.zig:7109-7114`).
  - **Codecs.** Each codec has a round-trip, independent-walker and corruption suite, light by default and exhaustive under `GHOSTTY_LZ4_SLOW=1` (`compress/AGENTS.md`).
  - **Benchmarks.** Generated data is fixed before timing, runs go through hyperfine on ReleaseFast, never in parallel (`src/benchmark/AGENTS.md`).
- **Cost/limit.** The integrity checks are deliberately loose where fast paths cut corners: ref counts are checked with ">=", not "==" (`page.zig:397-405`). Valgrind and slow safety make debug builds slow.
- **Applies here.**
  - The scripts already test against in-memory fakes (`scripts/kitty_remote/fake_kitty.py`, `scripts/kitty_workspaces/fakes.py`, `snapshot_fakes.py`). Add failure points to the fake transport so that every remote-control error path (a timeout mid-pass, a failed `launch`) runs in tests.
  - Add a property test that `InputDecoder.feed` gives the same events whatever the split points. This is Ghostty's split-independence test applied to the Sidebar.
  - In the Picker, a `debug_assert!`-gated `State::check()` (selection inside the matches, scroll window containing the selection) is the `verifyIntegrity` analogue.

## Anti-patterns they avoid

- **Separate heap objects per cell or row.** Everything lives in one block reached through offsets (`page.zig:147-161`, `size.zig:40-71`).
- **Initialising memory the OS already zeroed, or writing pool bookkeeping into idle items.** See `page.zig:260-267` and `untouched_pool.zig:6-16`.
- **Tombstones in fixed-capacity hash tables.** They use backward-shift deletion instead (`hash_map.zig:26-35`).
- **Exact flags that would need a scan to clear.** One-sided summaries are used instead (`page.zig:2289-2299`).
- **Interning a style on every print.** It happens on SGR change (`Screen.zig:2516-2520`).
- **Growing a page in place, or letting the primitive pick its own growth policy.** `increaseCapacity` clones into a new node, and `growCapacity` lives in the owner (`PageList.zig:4911-4930`, `:4453-4519`).
- **Inferring ownership from size.** `Node.owned` is explicit because "returning one to the pool would corrupt it" (`PageList.zig:65-77`).
- **Freeing and reallocating compressed pages.** The mapping is retained, so restore cannot fail (`compress/Page.zig:11-15`, `:29-33`).
- **Holding raw node pointers across edits without a generation check.** See `PageList.zig:407-431` and `:6588-6608`.
- **Per-byte dispatch in release builds.** Byte-at-a-time parsing is debug-only (`stream.zig:837-850`).
- **Trusting the auto-vectorizer.** The cell store loop is vectorized by hand after a compiler regression (`Terminal.zig:898-902`).
- **Cloning the whole screen per frame for the renderer.** It was replaced by a stateful two-phase `RenderState` (`render.zig:31-39`).
- **Unbounded structures fed by terminal input.** Graphemes, CSI params and hash probe lengths are all capped (principle 14).

## Further reading

- `reference/ghostty/src/terminal/page.zig`: `Page.layout`, `Row`, `Cell`, `Mask`, `verifyIntegrity`, `appendGrapheme`, `exactRowCapacity`.
- `reference/ghostty/src/terminal/PageList.zig`: `grow`, `growCapacity`/`utilizationCapacity`, `Limits`, `compress*`, `increaseCapacity`, `compact`, `Pin`, `nodeIsValid`.
- `reference/ghostty/src/terminal/Terminal.zig`: `printSliceOf` → `printSliceFast` → `printSliceFill` → `printSliceStoreRun`, then `print` (the reference path).
- `reference/ghostty/src/terminal/stream.zig`: `nextSliceCapped`, `printRuns`, `consumeUntilGround`, `nextNonUtf8`, and the split-independence tests.
- `reference/ghostty/src/terminal/ref_counted_set.zig`, `reference/ghostty/src/terminal/hash_map.zig`, `reference/ghostty/src/terminal/bitmap_allocator.zig`.
- `reference/ghostty/src/terminal/compress/AGENTS.md`, `reference/ghostty/src/terminal/compress/Page.zig`, `reference/ghostty/src/terminal/mem.zig`.
- `reference/ghostty/src/terminal/render.zig` (two-phase `RenderState`) and `reference/ghostty/src/terminal/search/Thread.zig`.
- `reference/ghostty/src/unicode/lut.zig`, `reference/ghostty/src/unicode/props.zig`, `reference/ghostty/src/simd/vt.cpp`.
- `reference/ghostty/src/datastruct/untouched_pool.zig`, `reference/ghostty/src/datastruct/cache_table.zig` (fixed-bucket LRU), `reference/ghostty/src/tripwire.zig`.
- `reference/ghostty/test/fuzz-libghostty/AGENTS.md`, `reference/ghostty/src/benchmark/AGENTS.md`.
