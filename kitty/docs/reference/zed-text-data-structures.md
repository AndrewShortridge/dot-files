# Zed text data structures: persistent trees, anchors and incremental derived views

Why editing a huge buffer in Zed stays fast and memory-lean. Covers the generic persistent B+-tree (`crates/sum_tree`), the rope built on it (`crates/rope`), the collaborative text buffer with anchors, version vectors and undo (`crates/text`, `crates/clock`), the language layer's syntax and diagnostic stores (`crates/language/src/{buffer,syntax_map,diagnostic_set}.rs`), the multi-buffer (`crates/multi_buffer`), and the editor's display-map chain (`crates/editor/src/display_map*`), plus small helpers in `crates/collections`, `crates/util` and `crates/gpui_util`. Upstream: `zed-industries/zed` at `dae18d9`. Crate paths in this paragraph are relative to `reference/zed/`; citations below are repo-relative to this config, and line numbers are for that commit. Sizes not stated in the source are computed here and marked `[INFERENCE]`.

## Primitives

**SumTree\<T\>** — `reference/zed/crates/sum_tree/src/sum_tree.rs:205-212`, `Node` at `:1421-1434`.
- What: a B+-tree whose every node caches the `Summary` of its subtree. `pub struct SumTree<T: Item>(Arc<Node<T>>)`; internal nodes hold `child_summaries` and `child_trees`, leaves hold `items` and `item_summaries`, each an inline `heapless::Vec<_, { 2 * TREE_BASE }, u8>` (no heap allocation per node beyond the `Arc`).
- Invariants: at most `2 * TREE_BASE` children per node (`:208`); a node with fewer than `TREE_BASE` children is "underflowing" (`:1511-1516`) and gets merged on append. `TREE_BASE = 6` in release, `2` under `cfg(test)` (`:14-17`), so nodes hold 6..12 entries.
- Memory/time: every edit is `O(log n)` node rewrites; a clone is one `Arc` increment. Summaries are stored twice (in the parent's `child_summaries` and the child's own `summary`) so a seek reads one contiguous array per level without dereferencing children (`find_iterate`, `:446-503`).

**Summary / Dimension / SeekTarget / Dimensions / Bias** — `sum_tree.rs:46-203`.
- `Summary` is a monoid (`zero`, `add_summary`) with an optional borrowed `Context` (e.g. the buffer snapshot needed to compare anchors). `Dimension` is any value accumulated from summaries ("Zed's rope has a `TextSummary` type that summarizes lines, characters, and bytes. Each of these are different dimensions we may want to seek to", `:91-93`). `SeekTarget` compares a target with a running dimension; `Dimensions<D1, D2, D3>` (`:138-164`) accumulates up to three dimensions in one descent while seeking by the first. `Bias::{Left, Right}` (`:166-203`) settles ties at equal positions.

**Cursor / FilterCursor / slice / suffix / summary** — `reference/zed/crates/sum_tree/src/cursor.rs:28-36, 400-569, 782-835`.
- A cursor keeps an explicit stack `ArrayVec<StackEntry, 16, u8>` (`:31`) of `(&node, index, position)`; no allocation. `seek_forward` refuses to move backwards (`"cannot seek backward"`, `:466-469`), so repeated forward seeks share the walk. `slice(end)` returns the traversed prefix *as a new tree* whose whole subtrees are the old `Arc`s (`SliceSeekAggregate::push_tree` is `self.tree.append(tree.clone(), cx)`, `:804-811`); `summary(end)` only adds summaries (`:814-835`). `FilterCursor` (`sum_tree.rs:602-614`, `cursor.rs:294-383`) descends only into subtrees whose summary passes a predicate.

**TreeMap\<K, V\> / TreeSet\<K\>** — `reference/zed/crates/sum_tree/src/tree_map.rs:7-40, 252-310`.
- An ordered map as a `SumTree<MapEntry<K, V>>` whose summary is the max key (`MapKey<K>(Option<K>)`). It inherits O(1) clone, so it is used where a map is part of a snapshot (`custom_blocks_by_id` in `block_map.rs:42,78`; `diagnostics: TreeMap<LanguageServerId, DiagnosticSet>` in `language/src/buffer.rs:199`; `History::operations` in `text.rs:149`).

**Chunk** — `reference/zed/crates/rope/src/chunk.rs:8-102`.
- At most `MAX_BASE = Bitmap::BITS = 128` bytes of UTF-8 in an inline `ArrayString<128, u8>`, plus four `u128` bitmaps, one bit per byte: `chars` (char starts), `chars_utf16` (UTF-16 code units), `newlines`, `tabs` (`:16-33`). `MIN_BASE = 64` (`:13`). In tests `Bitmap = u16`, shrinking chunks to 16 bytes (`:8-11`).
- Memory: 64 bytes of bitmaps + 129 bytes of text and length per chunk; `[INFERENCE]` about 208 bytes per chunk with `u128` 16-byte alignment, i.e. 1.6x–3.3x the text it holds at 128–64 bytes fill.

**Rope** — `reference/zed/crates/rope/src/rope.rs:25-28`, summaries `:1256-1305`.
- `pub struct Rope { chunks: SumTree<Chunk> }`. `TextSummary` per chunk: byte `len`, `chars`, `len_utf16`, `lines: Point`, first/last line char counts, `last_line_len_utf16`, `longest_row`, `longest_row_chars` (`:1281-1305`). Each field is a `Dimension` (`usize`, `OffsetUtf16`, `Point`, `PointUtf16`, `:1485-1580`); `DimensionPair<K, V>` (`:1584-1590`) compares only `K` while carrying `V`.

**Lamport / Global (version vector)** — `reference/zed/crates/clock/src/clock.rs:57-200`.
- `Lamport { replica_id: u16, value: u32 }`. `Global { values: SmallVec<[u32; 4]> }`: "4 is chosen as it is the biggest count that does not increase the size of the field itself. Coincidentally, it also covers all the important non-collab replica ids" (`:71-73`). Operations: `observe`, `join` (pointwise max), `meet` (pointwise min), `observed_all`, `changed_since`. `Clone` is hand-written via `SmallVec::from_slice` to avoid SmallVec's generic clone (`:78-81`).

**Locator** — `reference/zed/crates/text/src/locator.rs:4-72`.
- A dense order key `SmallVec<[u64; 2]>`: `Locator::between(lhs, rhs)` always finds a key in between without renumbering. "This shift is essential! It optimizes for the common case of sequential typing" (`:58`): it steps by `gap >> 48`, and takes `rhs - 1` for small gaps so that "every edit in a run that moves backwards, like holding backspace" does not grow the key by a digit (`:60-63`).

**Fragment / FragmentSummary / InsertionFragment** — `reference/zed/crates/text/src/text.rs:562-610, 3157-3262`.
- The buffer is a sequence of fragments, each a slice of one insertion: `id: Locator`, `timestamp` (the insertion), `insertion_offset`, `len: u32`, `visible`, `deletions: SmallVec<[Lamport; 2]>`, `max_undos: Global`. Summary: visible and deleted byte counts, `max_id`, and `max_version` / `min_insertion_version` / `max_insertion_version` (joined and met up the tree, `:3197-3214`). `InsertionFragment` is the reverse index `(insertion timestamp, split_offset) -> fragment Locator` in a second `SumTree` (`:599-610`).

**BufferSnapshot (text)** — `text.rs:112-124`.
- `visible_text: Rope`, `deleted_text: Rope`, `fragments: SumTree<Fragment>`, `insertions: SumTree<InsertionFragment>`, `insertion_slices: TreeSet<…>`, `undo_map: UndoMap`, `version: clock::Global`. Every field is a persistent tree or a small value, so `#[derive(Clone)]` is O(1) in buffer size. `Buffer` (`:59-68`) is that snapshot plus history, deferred remote ops and subscriptions; `Buffer::snapshot()` returns `&BufferSnapshot` (`:827-829`).

**Anchor** — `reference/zed/crates/text/src/anchor.rs:8-28`; multi-buffer `reference/zed/crates/multi_buffer/src/anchor.rs:15-37`.
- `(timestamp_replica_id: u16, timestamp_value: u32, offset: u32, bias: Bias, buffer_id: BufferId)`: the insertion that wrote the text, a byte offset inside that insertion, and which neighbour to stick to. Fields are inlined "to avoid the alignment of our fields from increasing the size of this struct. This saves 8 bytes" (`:15-17`); `[INFERENCE]` 24 bytes, `Copy`. A multi-buffer `Anchor` is `Min | Excerpt(ExcerptAnchor { text_anchor, path: PathKeyIndex, diff_base_anchor }) | Max`.

**UndoMap** — `reference/zed/crates/text/src/undo_map.rs:1-115`.
- `SumTree<UndoMapEntry>` keyed by `(edit_id, undo_id)` storing an `undo_count`; an edit is undone iff its max count is odd (`is_undone`, `:68-70`). `was_undone(edit_id, version)` answers for any past version.

**Edit / Patch / Topic / Subscription** — `text.rs:520-560`, `reference/zed/crates/text/src/patch.rs:8-215`, `reference/zed/crates/text/src/subscription.rs`.
- `Edit<D> { old: Range<D>, new: Range<D> }` in any coordinate type. `Patch<T>(Vec<Edit<T>>)` is sorted and non-overlapping, checked in debug (`patch.rs:18-30`); `compose` merges two successive patches into one (`:88-212`), `invert` swaps old/new. `Topic` holds `Weak<Mutex<Patch>>` per subscriber; `publish` composes the new edits into each live subscriber's patch and drops dead ones; `Subscription::consume` takes the accumulated patch (`subscription.rs:9-66`).

**SyntaxSnapshot** — `reference/zed/crates/language/src/syntax_map.rs:37-74, 193-269`.
- `layers: SumTree<SyntaxLayerEntry>` (one tree-sitter tree per injected language layer, ranged by anchors) with `parsed_version` and `interpolated_version`. `SyntaxLayerSummary` carries `min_depth`, `max_depth`, `range`, `contains_unknown_injections`, `contains_wrap_characters` for pruning.

**DiagnosticSet** — `reference/zed/crates/language/src/diagnostic_set.rs:12-24, 379-403`.
- "The diagnostics are stored in a `SumTree`, which allows this struct to be cheaply copied, and allows for efficient retrieval of the diagnostics that intersect a given range" (`:17-20`). Entries are `DiagnosticEntry<Anchor>` (`:27-40`). Summary: `min_start`, `max_end`, `count`, compared through the buffer snapshot context.

**MultiBufferSnapshot** — `reference/zed/crates/multi_buffer/src/multi_buffer.rs:781-798, 984-992`.
- `excerpts: SumTree<Excerpt>` (ordered by `PathKey`), per-buffer snapshots, `diff_transforms: SumTree<DiffTransform>` for expanded diff hunks, and counters `edit_count`, `non_text_state_update_count`, `trailing_excerpt_update_count` that downstream stages compare.

**Display-map stage (Transform + Snapshot + sync)** — `reference/zed/crates/editor/src/display_map.rs:1-40`.
- Each stage has a `Transform` item whose summary is `{ input: TextSummary, output: TextSummary }` ("`input` corresponds to 'text in the layer below', and `output` corresponds to the text exposed to the layer above", `:28-31`), a cloneable `…Snapshot` holding the lower stage's snapshot plus `transforms: SumTree<Transform>` and a `version: usize`, and newtype coordinates per space (`InlayOffset`, `FoldPoint`, `TabPoint`, `WrapRow`, `BlockRow`). Stages: `InlayMap` (`inlay_map.rs:40-102`), `FoldMap` (`fold_map.rs:749-760, 1252-1294`), `TabMap` (`tab_map.rs:18-33, 208-217`; no tree), `WrapMap` (`wrap_map.rs:45-87`), `BlockMap` (`block_map.rs:38-81, 367-373, 545-552`).

**collections** — `reference/zed/crates/collections/src/collections.rs:1-4`, `vecmap.rs:1-21`.
- `HashMap`/`HashSet`/`IndexMap`/`IndexSet` are crate-wide aliases to `FxHash` (`rustc_hash`). `VecMap<K, V> { keys: Vec<K>, values: Vec<V> }` is a struct-of-arrays map "suitable for small key-value stores where the item count is not large enough to overcome the overhead of a more complex algorithm" (`:3-4, 14-16`).

**util helpers** — `reference/zed/crates/util/src/util.rs:196-217` (`extend_sorted`: merge a sorted batch into a sorted, length-capped, deduplicated `Vec`), `reference/zed/crates/gpui_util/src/lib.rs:210-229` (`debug_panic!`: panic in debug builds, log with a backtrace in release; `some_or_debug_panic`).

### Sizes, capacities and budgets stated in code

| Constant | Value | Where | What it bounds |
|---|---|---|---|
| `TREE_BASE` | 6 (2 in tests) | `sum_tree.rs:14-17` | node fan-out 6..12 |
| cursor stack | 16 entries, inline | `cursor.rs:31` | tree height a cursor can walk |
| `MAX_BASE` / `MIN_BASE` | 128 / 64 bytes (16 / 8 in tests) | `chunk.rs:8-14` | rope chunk size |
| `NUM_CHUNKS` | 4 (16 in tests) | `rope.rs:178-181` | chunks `push` builds inline before `push_large` |
| `PARALLEL_THRESHOLD` | `84 * (2 * TREE_BASE)` = 1008 chunks (4 in tests) | `rope.rs:235-238` | when a bulk load builds leaves with rayon |
| `FragmentBuilder` loose run | > 1024 fragments | `text.rs:2971-2975` | when new fragments build in parallel |
| `MAX_INSERTION_LEN` | `u32::MAX` (16 in tests) | `text.rs:55` | one insertion's length |
| `Global` inline | 4 replicas | `clock.rs:71-73` | version vector without heap |
| `Locator` inline | 2 `u64` | `locator.rs:12` | order key without heap |
| `Fragment::deletions` inline | 2 Lamports | `text.rs:569` | deletions without heap |
| sync reparse budget | 1 ms (10 ms in tests) | `buffer.rs:1159-1163` | main-thread tree-sitter time per edit |
| autoindent block budget | 300 ms after a sync parse; 300 µs elsewhere | `buffer.rs:1902, 3096` | main-thread wait for indent computation |
| wrap rewrap / update budget | 5 ms / 1 ms | `wrap_map.rs:336, 453` | main-thread wait for soft-wrap job |
| `WRAP_YIELD_ROW_INTERVAL` | 100 rows | `wrap_map.rs:36` | sync-vs-background cutoff and yield interval |
| `MAX_BYTES_TO_QUERY` | 16 KiB | `syntax_map.rs:30` | one tree-sitter query's byte range |
| `MAX_ROWS_IN_A_CHUNK` | 50 rows | `buffer.rs:159` | one highlight chunk |
| `MAX_EXPANSION_COLUMN` | 256 | `tab_map.rs:11` | columns where tabs still expand |
| `MAX_ROW_SCAN_CHUNKS` | 8 | `tab_map.rs:12` | chunks a tab-point row seek scans |
| `MAX_TABS` | 128 | `tab_map.rs:14-16` | tab width |
| undo `group_interval` | 300 ms | `text.rs:220-223` | edits merged into one undo transaction |

### One keystroke, end to end

1. `Buffer::edit` → `apply_local_edit` → `apply_edit_internal` (`text.rs:864-897, 1906`): fragments and both ropes are rebuilt by slicing the old trees around the edit (`FragmentBuilder`, `RopeBuilder`, `:2924-3037`); the version vector observes a new Lamport; one `Patch` is published to subscribers (`:895`).
2. The language buffer's `did_edit` (`language/src/buffer.rs:3042-3056`) marks it in each multi-buffer's `changed_buffers` (`was_changed`, `:2521-2530`) and calls `reparse(cx, true)`: interpolate the old syntax trees, try a 1 ms parse, else parse in the background (`:1868-1945`).
3. At the next frame, `DisplayMap::snapshot` (`display_map.rs:597`) asks the multi-buffer for a snapshot, which syncs only the changed buffer's excerpts through `edits_since_in_range` and publishes one multi-buffer patch (`multi_buffer.rs:2562-2760`).
4. The display map consumes that patch and runs it up the chain: inlay → fold → tab → wrap (≤1 ms, else interpolated) → block (`display_map.rs:550-630`), each stage touching only transforms overlapping the edit.
5. The renderer draws from the resulting `DisplaySnapshot`; when the background parse or wrap lands, the owner applies it in one update, composes its edits, and notifies, which triggers step 3 again with only those edits.

## Principles

### 1. One generic summarised B+-tree holds every ordered collection

- **Mechanism:** a single `SumTree<T: Item>` parameterised by a monoid summary replaces bespoke indices. Text chunks, CRDT fragments, the insertion index, undo counts, syntax layers, diagnostics, excerpts, diff transforms, every display-map stage and ordered maps all instantiate it, each choosing what its summary aggregates.
- **Evidence:** `sum_tree.rs:30-54, 205-212`; instances at `rope.rs:26-28`, `text.rs:112-124`, `undo_map.rs:47-48`, `syntax_map.rs:38-44`, `diagnostic_set.rs:22-24`, `multi_buffer.rs:783-788`, `inlay_map.rs:41-45`, `wrap_map.rs:57-61`, `block_map.rs:75-81`, `tree_map.rs:7`.
- **Why fast/lean:** one implementation of split, append, seek and bulk-build is optimised once (inline arrays, explicit cursor stack, parallel build) and every store gets it. The per-node summary turns "position of item k in dimension D" into one root-to-leaf descent of `O(log n)` with 6..12 comparisons per level.
- **Cost/limit:** every item pays for a cached summary twice (in its node and its parent); summaries must be associative monoids, so anything non-decomposable (e.g. "is this range balanced") cannot be indexed. Small trees pay `Arc` + node overhead that a `Vec` would not.
- **Applies here:** not applicable to the Picker's few hundred rows (`crates/picker/src/state.rs:76-96` keeps `rows: Vec<Row>`, `matches: Vec<usize>`), nor to Workspace state measured in tens of tabs. The transferable part is the shape: a store whose aggregate answers the query (row count, max width) is cheaper than recomputing it per frame. `[INFERENCE]` A tree pays off only at tens of thousands of items with mid-sequence edits, which nothing here has.

### 2. Snapshots are `Arc` clones; edits copy only the path they touch

- **Mechanism:** `SumTree` is `Arc<Node>`; mutation goes through `Arc::make_mut` (`push_tree_recursive`, `update_last_recursive`, `insert_recursive`), which clones a node only when another snapshot still shares it. Splicing is `cursor.slice(start)` + new items + `cursor.suffix()`, and `slice` grafts untouched subtrees by `Arc` clone.
- **Evidence:** `sum_tree.rs:212, 641, 685, 795, 1247-1282` ("Changes the tree in place, cloning only the nodes that other trees share", `:1248`); `cursor.rs:804-811`; `Rope::replace` as slice/push/suffix (`rope.rs:124-132`); `FragmentBuilder` comment: "Appending a `Tree` chunk only touches the right spine and grafts the subtree by cloning `Arc`s, so the untouched regions stay shared with the previous fragment tree" (`text.rs:2924-2980`); `BlockMap::read` hands out `self.transforms.borrow().clone()` (`block_map.rs:684-702`).
- **Why fast/lean:** taking a snapshot for a background parse, a wrap job or a render is O(1) and lock-free; an edit allocates `O(log n)` new nodes and shares the rest, so N live snapshots of a 100 MB file cost one copy of the text plus their divergent paths.
- **Cost/limit:** atomic refcount traffic on every clone and drop; `make_mut` on a shared node copies the whole 12-entry node including its summaries; dropping the last reference to a big tree is a long deallocation walk (handled in principle 13). Snapshots must be explicitly re-taken to see new state.
- **Applies here:** the Workspaces scripts already pass frozen values (`scripts/kitty_workspaces/kitty_read.py:20-73` and `domain.py:18-46` are `@dataclass(frozen=True, slots=True)`), which is the Python form of a snapshot: the snapshot pass and Sidebar row step can share one `KittyRead` without copying or locking. Keep tuples, not lists, inside them so sharing stays safe.

### 3. Seek by whichever coordinate you have; convert in the same descent; batch sorted lookups

- **Mechanism:** any `Dimension` can drive a seek, and `Dimensions<D1, D2>` accumulates a second coordinate while seeking by the first, so offset-to-point is one descent plus an in-chunk fix-up. Sorted batches reuse one cursor with `seek_forward`.
- **Evidence:** `Rope::offset_to_point` uses `find::<Dimensions<usize, Point>, _>` then `chunk.offset_to_point(overshoot)` (`rope.rs:400-412`); `offset_for_anchor` seeks fragments by `Dimensions<Option<&Locator>, usize>` (`text.rs:2560-2566`); `summaries_for_anchors_with_payload_impl` keeps one fragment cursor and one text cursor and only calls `seek` when `ALLOW_BACKWARDS` and the anchor is behind (`text.rs:2457-2525`); `seek_forward` panics on backward seeks (`cursor.rs:413-424, 466-469`).
- **Why fast/lean:** k sorted lookups in a tree of n items cost about `O(k + log n)` node visits instead of `k log n` `[INFERENCE]`; the cursor stack is a fixed 16-entry inline array, so no allocation per lookup.
- **Cost/limit:** callers must sort; the cursor's depth bound of 16 caps tree height (far above any real size at fan-out 6, `[INFERENCE]`); the multi-coordinate summary (`TextSummary` has nine fields) makes every node's summary arrays larger.
- **Applies here:** the Picker reply names a row by "its index in the row file, never by its place in the filtered view" (`crates/picker/src/protocol.rs:1-13`), which is the same split of coordinate spaces Zed makes with newtypes. Keep that as two distinct Rust types (row index vs view slot) so a mix-up fails to compile, as `InlayOffset`/`FoldPoint`/`TabPoint` do.

### 4. Summaries double as skip indices: prune whole subtrees by predicate

- **Mechanism:** a `FilterCursor` evaluates a predicate on each child summary and descends only where it holds. Summaries are designed so the predicate can be wrongly true (forcing a look) but never wrongly false.
- **Evidence:** `edits_since` filters fragments with `!since.observed_all(&summary.max_version)` (`text.rs:2773-2775`; `max_version` joins every child's insertion, deletions and undos, `:3157-3214`); `DiagnosticSet::entries_in_range` filters by `min_start`/`max_end` (`diagnostic_set.rs:253-293, 392-402`); `SyntaxMap::reparse_` finds pending injections with `filter(|summary| summary.contains_unknown_injections)` (`syntax_map.rs:590-601`); `TransformSummary::has_inlays` / `has_wraps` decide fast paths (`inlay_map.rs:87-91`, `wrap_map.rs:83-87`).
- **Why fast/lean:** a query visits only subtrees containing a match, so "fragments changed since V" or "diagnostics in the viewport" costs proportional to the answer times tree height, not to buffer size.
- **Cost/limit:** each extra flag or bound widens every summary and must be maintained by every writer; `Global` joins at every level allocate when more than 4 replicas exist (`clock.rs:71-73`).
- **Applies here:** a summary flag that lets a pass skip work maps onto the change tracker (`scripts/kitty_workspaces/change_tracker.py:1-28`): a per-Workspace "changed" mark may be set spuriously (a title change that alters nothing) but must never be missed, which is the invariant to state in its docstring and test.

### 5. Positions that survive edits are identities, resolved on demand

- **Mechanism:** an `Anchor` names "byte `offset` of the text inserted at `timestamp`", not a buffer offset. Resolution: look up the insertion fragment by `(timestamp, offset)` in `insertions`, take its `Locator`, seek `fragments` by Locator to get the offset (two `O(log n)` descents). Deleted text keeps its fragments, so anchors inside deleted text still resolve (to the deletion point). `Bias` picks the side at insertion points.
- **Evidence:** `anchor.rs:8-28`; `anchor_at_offset` (`text.rs:2665-2700`), `offset_for_anchor` (`:2540-2574`), `try_find_fragment` (`:2615-2639`); `can_resolve` checks buffer id and `version.observed(timestamp)` (`:2702-2705`); a stale anchor panics with a `#[cold]` diagnostic (`:2576-2594`). Anchors range every derived store: syntax layers (`syntax_map.rs:194-198`), diagnostics (`diagnostic_set.rs:27-36`), folds (`fold_map.rs:432-449`), excerpts (`multi_buffer.rs:960-982`).
- **Why fast/lean:** an edit never walks the selections, folds, diagnostics or syntax layers to shift them: those stores hold anchors and stay valid untouched, so edit cost is independent of how many positions are tracked.
- **Cost/limit:** every resolution is two tree descents instead of an array index; comparing two anchors needs the buffer snapshot as context (`Summary::Context`); anchors pin tombstoned text in memory (principle 6).
- **Applies here:** the Lasting tab id (`scripts/kitty_workspaces/lasting_tab_ids.py:1-20`) and the Picker's row-file index are this principle: a stable identity resolved when needed instead of kitty's tab id or a position that a restart or a filter changes. Do not cache kitty window ids or tab indices across a main-loop tick in the Sidebar or snapshot code; resolve the Lasting tab id each pass.

### 6. CRDT fragments with tombstones and dense locators instead of offsets

- **Mechanism:** an insertion is split into fragments as later edits land inside it; a deletion marks fragments invisible and records the deleting Lamport, moving the bytes from `visible_text` to `deleted_text` (two ropes) rather than freeing them. Order is a `Locator` between neighbours, so concurrent inserts never renumber.
- **Evidence:** `Fragment` (`text.rs:562-571`), two ropes in `BufferSnapshot` (`:114-115`), `RopeBuilder` moves slices between them (`:2986-3037`), `Locator::between` (`locator.rs:52-72`), remote ops deferred until causally ready (`apply_ops`, `text.rs:903-916`).
- **Why fast/lean:** local and remote edits use the same path; undo and remote reordering need no text copies, only visibility flips; `Locator` stays one or two `u64`s for typing runs (`locator.rs:58-63`).
- **Cost/limit:** deleted text and its fragments live for the buffer's lifetime; `History::operations` keeps every operation (`text.rs:147-154`); fragment count grows with edit fragmentation, not with text size. Memory is bounded by edit history, not by visible content.
- **Applies here:** not applicable: nothing here merges concurrent edits from replicas.

### 7. "What changed since version V" costs the change, not the document

- **Mechanism:** a `clock::Global` version vector stamps every snapshot; consumers remember the version they last saw. `edits_since(&v)` returns an iterator of `Edit<D>` in any coordinate type, walking only fragments whose `max_version` is not covered by `v`, and returns nothing at once when `*since == self.version`.
- **Evidence:** `text.rs:2723-2810` (early-out `:2769-2771`, filter `:2773-2775`), `has_edits_since` (`:2837-2853`); consumers: syntax interpolation (`syntax_map.rs:424-432`), reparse (`:577-580`), multi-buffer excerpt sync with `edits_since_in_range(prev_version, excerpt.context)` (`multi_buffer.rs:2715-2738`), language buffer reparse check `this.version.changed_since(&parsed_version)` (`buffer.rs:1934`).
- **Why fast/lean:** a stage that slept through 50 edits catches up with one pruned walk; no event log has to be retained per consumer, and there is no per-edit callback.
- **Cost/limit:** version vectors grow with replicas (inline up to 4, `clock.rs:71-73`); `edits_since` reports net visible changes only (undo-then-redo may cancel out), and the walk still descends every subtree touched since `V`, so a very old `V` costs as much as the whole history in that range.
- **Applies here:** the change tracker arms one timer per burst and runs one pass (`change_tracker.py:20-23`; ADR-0002). A monotonically increasing counter per Workspace, bumped by every watcher event and compared by the pass with the counter it last wrote, would let a pass skip unchanged Workspaces without comparing tab shapes `[INFERENCE: tab-bar events do not name the tab, so the shape comparison remains for that event]`.

### 8. Undo is a counter per edit, not a reverse edit

- **Mechanism:** undoing a transaction increments the undo count of each edit it contains and broadcasts that as an `UndoOperation`; an edit is visible iff its count is even. `was_undone(edit, version)` answers for a past version by seeking `(edit_id, Lamport::MIN)` and scanning that key's entries.
- **Evidence:** `undo_or_redo` (`text.rs:1413-1422`), `undo_operations` (`:1424-1435`), `UndoMap::insert/is_undone/was_undone/undo_count` (`undo_map.rs:50-114`).
- **Why fast/lean:** undo is commutative across replicas and needs no stored inverse text; redo is the same operation with a higher count.
- **Cost/limit:** entries accumulate for the session; each fragment visibility check during `edits_since` may consult the undo map (`Fragment::was_visible`, used at `text.rs:2825, 2844`).
- **Applies here:** not applicable.

### 9. Fixed-size text chunks with per-byte bitmaps turn conversions into popcounts

- **Mechanism:** a chunk is ≤128 bytes with four `u128` bitmaps built in one 8-bytes-at-a-time pass. Offset→point is `(newlines & mask).count_ones()` for the row and `leading_zeros` for the last newline; UTF-16 lengths are popcounts of `chars_utf16`; first/last-line char counts are masked popcounts; `nth_set_bit` uses a branchless parallel bit count. Chunk boundaries never split a UTF-8 character; `push` tops up the last chunk to `MIN_BASE` before cutting new ones.
- **Evidence:** `chunk.rs:16-102` (build), `:333-369` (`len_utf16`, `lines`, `first_line_chars`, `last_line_chars`), `:408-414` (`offset_to_point`), `:472-498` (UTF-16), `:720-800` (`nth_set_bit`); `rope.rs:147-205` (`push`, `NUM_CHUNKS = 4` inline before falling back), `:207-249` (`push_large`: worst-case capacity `text.len().div_ceil(MAX_BASE - 3)` "we *really* don't want to realloc here", and `par_extend` above `PARALLEL_THRESHOLD = 84 * (2 * TREE_BASE)` = 1008 chunks); `Rope::append` merges an underfull boundary chunk (`:104-122`). The tab bitmap is reused directly by the tab stage's `TabStopChunk` (`tab_map.rs:862-889`).
- **Why fast/lean:** a coordinate conversion is one tree descent plus O(1) bit operations instead of a scan of up to 128 bytes; summaries are computed without decoding characters; loading a large file builds leaves in parallel and appends bottom-up without reallocations.
- **Cost/limit:** ~64 bytes of bitmaps per ≤128 bytes of text plus `TextSummary` per chunk (`[INFERENCE]` text is under half the rope's memory); ASCII newline/tab only (no Unicode line separators); a chunk is rebuilt (all four bitmaps) on any edit inside it. Benchmarks exist (`reference/zed/crates/rope/benches/rope_benchmark.rs:72-200`: push, append, slice, bytes_in_range, chars, clip_point, point_to_offset at 4 KB and 64 KB) but no results are checked in.
- **Applies here:** `scripts/text_cells.py:19-28` and `crates/picker/src/layout.rs:570-576` compute width per character through Unicode tables for every row drawn. The Zed lesson is "summarise once, answer by arithmetic": an ASCII fast path (`str.isascii()` / `str::is_ascii`, then width = length minus control characters) handles the dominant input with one call, as `crates/picker/src/matching.rs:217-222` already does for matching. Per the measurement rule, add it only with a timing of the Sidebar or Picker draw that shows the width call matters.

### 10. Changes travel as composed patches that the consumer pulls

- **Mechanism:** a producer publishes each edit batch as a sorted `Patch`; each subscriber's pending patch is composed in place (`Topic::publish`), and the consumer calls `consume()` when it next needs to sync, receiving one patch covering everything since its last pull. Subscribers are held weakly and pruned on publish.
- **Evidence:** `subscription.rs:9-66`; `Patch::compose` (`patch.rs:88-212`, randomized check that composing equals applying in sequence, `:555-610`); producer: `apply_local_edit` publishes once per batch (`text.rs:886-897`), `MultiBuffer::sync` publishes once per sync (`multi_buffer.rs:2562-2577`); consumer: `DisplayMap::sync_through_wrap` starts with `self.buffer_subscription.consume()` (`display_map.rs:550-560`). Ordering hazard documented at `display_map.rs:375-378`: "obtain the snapshot BEFORE creating the subscription … causing a desync".
- **Why fast/lean:** 100 keystrokes between frames become one patch of merged ranges; no observer runs during an edit; a dropped consumer costs nothing after the next publish.
- **Cost/limit:** composition is linear in the patch sizes on every publish; a consumer that never pulls accumulates a patch until it is dropped; snapshot and subscription must be taken in the right order.
- **Applies here:** ADR-0002's "a change only marks its Workspace, and a main-loop timer … does one pass per burst" and the Sidebar row step (`scripts/kitty_workspaces/sidebar_push.py:1-21`) already follow the pull shape. The row message (`row_codec.py:1-30`) sends all rows each burst; at `MAX_ROWS = 64` that is the right call, and a patch protocol would only pay off with far more rows.

### 11. A chain of derived views, each mapping (snapshot, edits) to (snapshot, edits)

- **Mechanism:** `MultiBuffer → InlayMap → FoldMap → TabMap → WrapMap → BlockMap`. Each stage's `sync` takes the lower stage's new snapshot and its edits in the lower coordinate space, slices its transform tree around the edited ranges (reusing everything else via `cursor.slice`), and returns its own snapshot plus edits in its own coordinates. Empty edits short-circuit with only a `version` bump when the lower version moved. Identity stages have fast paths. `TabMap` keeps no tree at all: tab expansion is computed on read from the chunk tab bitmaps, and edits are widened to cover the next tab on the line whose width may change.
- **Evidence:** module doc (`display_map.rs:1-40`), the chain (`display_map.rs:550-560, 597-630`); inlay empty/no-inlay fast paths ("without inlays, the InlayMap is a passthrough, so rebuild a single isomorphic transform and forward buffer edits as inlay edits verbatim", `inlay_map.rs:575-627`); fold early-out (`fold_map.rs:455-466`); tab sync and edit widening (`tab_map.rs:42-91`); wrap passthrough fast path (`wrap_map.rs:513-523`) and slice-reuse (`:524-568`); adjacent isomorphic transforms merged by `push_or_extend` (`wrap_map.rs:1388-1409`), with the fold map's invariant "found adjacent isomorphic transforms" checked in tests (`fold_map.rs:411-452`); block map composes deferred edits and returns at once when empty (`block_map.rs:804-914`).
- **Why fast/lean:** a keystroke touches only the transforms overlapping its range in each stage; a buffer without inlays, folds or wraps costs one transform per stage; the renderer reads one `DisplaySnapshot` and drills down through `Deref` to lower snapshots.
- **Cost/limit:** every stage keeps its own tree and coordinate type and must translate edits correctly (a large randomized test burden; see principle 17); snapshots are rebuilt by pull, so a forgotten `sync` shows stale output; the block map uses `RefCell`/`Cell` for interior mutability on read (`block_map.rs:43, 48`).
- **Applies here:** the Sidebar and Picker each have a short pipeline (kitty objects → rows → filtered matches → visible slice → highlighted lines). The Picker already restricts highlighting to visible rows (`matching.rs:130-135`, `state.rs:264-267`); the Zed refinement is that `refilter` (`state.rs:253-262`) is the only stage that must rerun on a query change, while a scroll should rerun only `rehighlight`, and a resize only the visible slice. Keep each stage's input and output explicit so a key can skip upstream stages.

### 12. Do it within a small budget on the UI thread, else interpolate and finish in the background

- **Mechanism (wrap):** edits queue as `(TabSnapshot, Vec<TabEdit>)`. Under `WRAP_YIELD_ROW_INTERVAL = 100` affected rows, rewrap synchronously; otherwise spawn a background job and `block_with_timeout` for 5 ms (full rewrap) or 1 ms (incremental). On timeout, `interpolate` shifts existing wraps across the edit (edited lines become unwrapped isomorphic transforms) and records `interpolated_edits`; when the job lands, the result's edits are composed after `interpolated_edits.invert()`, so consumers see a consistent patch. The job yields every 100 rows.
- **Mechanism (syntax):** on edit, `interpolate` applies the text edits to each layer's existing tree (`tree.edit`) so highlighting shifts immediately; then a reparse runs synchronously with a 1 ms budget enforced by tree-sitter's progress callback (10 ms in tests); on timeout it reparses in the background against a snapshot. Only one reparse is in flight; if the buffer, grammar or registry changed meanwhile, it reparses again.
- **Evidence:** `wrap_map.rs:36, 210-239, 286-376, 379-494, 513-581, 690-739`; `syntax_map.rs:424-541, 556-565, 1609-1661` (`ParseTimeout`, `parse_budget.saturating_sub(now.elapsed())`); `buffer.rs:124, 1158-1163, 1844-1945` (doc: "we block the main thread for up to 1ms waiting on the parse to complete"); autoindent waits `block_with_timeout(block_budget, …)` then defers (`buffer.rs:2022-2056`, budgets `Duration::from_millis(300)` at `:1902` and `Duration::from_micros(300)` at `:3096`). The `debug_assert!` "an interpolated snapshot must always have a background task rewrapping it" pins the state machine (`wrap_map.rs:231-237`).
- **Why fast/lean:** the common small edit completes before the frame with exact output; a large edit never stalls input, and the approximation (shifted wraps, shifted syntax tree) is close enough to draw.
- **Cost/limit:** a frame may show unwrapped or stale-highlighted lines; correctness depends on interpolation being invertible and composed in order; work done synchronously before a timeout is thrown away (the sync reparse is not reused by the background one).
- **Applies here:** ADR-0003/0004 already budget kitty's main thread at 16 ms per tick and spread a Session load over ticks. The Zed refinement is the explicit two-phase form: attempt within a fixed budget, and on miss show an approximation and finish off-thread. For the Sidebar, a row step that would exceed its budget could push the previous rows with the changed Workspace marked pending, then push again; only worth building if a measured row step exceeds the budget.

### 13. Free large structures off the interactive thread

- **Mechanism:** `SyntaxSnapshot::drop` swaps its layer tree for an empty one and sends the old tree over a channel to a dedicated thread that just drops what it receives.
- **Evidence:** `syntax_map.rs:46-74`: "Dropping deep treesitter Trees can be quite slow due to deallocating lots of memory. To avoid blocking the main thread, we offload the drop operation to a background thread."
- **Why fast/lean:** with persistent snapshots the *last* holder pays the whole deallocation; moving that to another thread keeps the UI thread's worst case bounded.
- **Cost/limit:** an extra thread and an `Arc` allocation per drop ("it's cheap", `:59`); memory is released a little later.
- **Applies here:** not applicable in CPython: kitty's objects and the scripts' data are freed by refcount on the main thread and nothing here is large enough to measure. In the Rust Picker the process exits on pick, so the OS reclaims everything.

### 14. Mark changed sources cheaply; sync lazily when a snapshot is requested

- **Mechanism:** each language buffer holds weak references to the change sets of the multi-buffers that show it and inserts its id on change (`record_changes`, `was_changed`). `MultiBuffer::sync` takes that set and, for each changed buffer only, rebuilds that buffer's excerpts with `edits_since_in_range(prev_version, excerpt.context)`, slicing past every unchanged path key.
- **Evidence:** `multi_buffer.rs:94` (`changed_buffers: Rc<RefCell<HashSet<BufferId>>>`), `:2562-2598` (early return when empty), `:2600-2760`; `language/src/buffer.rs:2511-2530`.
- **Why fast/lean:** a multi-buffer of 500 excerpts with one edited file pays for that file's excerpts plus `O(log n)` slices.
- **Cost/limit:** readers must go through `snapshot()` to see changes; `Rc<RefCell<…>>` ties it to one thread.
- **Applies here:** this is the change tracker's design (mark on watcher event, one pass on timer), and ADR-0002 states it. Keep the mark set keyed by Workspace name so a pass reads only marked Workspaces' tabs, as Zed reads only changed buffers.

### 15. Bound the work any single query or row can cost

- **Mechanism:** hard caps on per-query scans: syntax queries look at most 16 KB, highlight chunks are at most 50 rows, tabs past column 256 render as one space so row scans stop there, row seeks scan at most 8 chunks, tab size is capped at 128.
- **Evidence:** `MAX_BYTES_TO_QUERY = 16 * 1024` (`syntax_map.rs:30`, used at `buffer.rs:3795`); `MAX_ROWS_IN_A_CHUNK = 50`, `MAX_BYTES_TO_HIGHLIGHT_IN_A_CHUNK = 4 * MAX_BYTES_TO_QUERY` (`buffer.rs:159-160`); `MAX_EXPANSION_COLUMN = 256`, `MAX_ROW_SCAN_CHUNKS = 8`, `MAX_TABS = 128` ("Handles a tab width <= 128") (`tab_map.rs:11-16, 85-91, 210-216`).
- **Why fast/lean:** a pathological file (one 10 MB line, a minified bundle) degrades output fidelity at the cap instead of time.
- **Cost/limit:** visible inaccuracy past the cap (tabs after column 256 are one cell wide).
- **Applies here:** `row_codec.py:1-30` already caps a Sidebar message at 64 rows and 255-byte names and falls back to reading kitty. The Picker should cap a title's measured width at the box width (cut, then stop measuring) rather than measuring whole strings `[INFERENCE: whether layout.rs already stops early was not checked]`.

### 16. Small, packed, cheap-to-clone values on the hot path

- **Mechanism:** fields reordered or inlined to share padding; inline small vectors sized to the common case; `Clone` hand-written where the generic one is slow; FxHash everywhere; struct-of-arrays for tiny maps.
- **Evidence:** `Anchor` inlines the Lamport fields to save 8 bytes (`anchor.rs:13-17`); `InsertionSlice` inlines two Lamports "saving 4 bytes" (`text.rs:156-166`); `Global` inline capacity 4 (`clock.rs:71-73`), `Locator` inline 2 (`locator.rs:12`), both with `from_slice` clones (`clock.rs:78-81`, `locator.rs:14-25`); `Fragment::deletions: SmallVec<[Lamport; 2]>` (`text.rs:569`); `MAX_INSERTION_LEN = u32::MAX` lets fragment lengths be `u32` (`text.rs:55, 566-567`); `collections.rs:1-4`; `vecmap.rs:1-21`.
- **Why fast/lean:** anchors and fragments are created and compared millions of times; each byte saved multiplies, and inline storage avoids a heap allocation per value.
- **Cost/limit:** the savings are stated in comments only; no test pins `size_of::<Anchor>()` (a grep for `size_of::<` in these crates finds none), so a field change can silently regrow them. `u32` lengths cap a single insertion at 4 GiB.
- **Applies here:** the Picker's `Row` and the Sidebar's `WorkspaceRow` are few, so packing does not matter. The transferable rule is the missing one: when a message size matters (the row codec's byte layout, `row_codec.py:3-12`), pin it with a test, which Zed does not.

### 17. Shrink capacities in tests and fuzz against invariants

- **Mechanism:** constants that size nodes and chunks have test-only values so splits, merges and boundary paths run on tiny inputs; randomized tests run many seeds with an `OPERATIONS` count; stages assert invariants under `cfg(test)` or debug; impossible states use `debug_panic!` (panic in debug, log in release).
- **Evidence:** `TREE_BASE = 2` in tests (`sum_tree.rs:14-17`); `Bitmap = u16` (`chunk.rs:8-11`); `NUM_CHUNKS = 16` and `PARALLEL_THRESHOLD = 4` (`rope.rs:178-181, 235-238`); `MAX_INSERTION_LEN = 16` (`text.rs:55`); `sync_parse_timeout` 10 ms in tests (`buffer.rs:1159-1163`); `test_random` with `ITERATIONS`/`OPERATIONS` (`sum_tree.rs:1572-1583`), `#[gpui::test(iterations = 100)]` with `OPERATIONS` (`reference/zed/crates/text/src/tests.rs:170-173`); `FoldMap::check_invariants` (`fold_map.rs:411-452`); `Rope::check_invariants` after every mutation (`rope.rs:121, 174, 204, 248`); `debug_panic!` (`gpui_util/src/lib.rs:210-229`); proptest strategies for trees (`sum_tree/src/property_test.rs`); display-map microbenchmarks (`reference/zed/crates/benchmarks/benches/display_map.rs`: tab/fold point conversion, 20,000-line highlight endpoints).
- **Why fast/lean:** production constants stay tuned for speed while tests still exercise every structural path; invariant checks cost nothing in release.
- **Cost/limit:** behaviour at production sizes (e.g. the parallel build) is tested only by the same code at smaller thresholds.
- **Applies here:** the Picker's `test_support.rs` and the Workspaces fakes (`scripts/kitty_workspaces/fakes.py`, `snapshot_fakes.py`) are the place for this: make the row codec's `MAX_ROWS` and `MAX_NAME_BYTES` injectable so a test hits the "did not fit" fallback with 3 rows, and drive `ChangeTracker` with random event sequences from a printed seed against a naive "rerun everything" model.

## Anti-patterns they avoid

- **Positions stored as offsets in side tables.** Every side store keys by `Anchor` (`diagnostic_set.rs:22-36`, `syntax_map.rs:194-198`, `fold_map.rs:432-449`), so no edit walks them.
- **Full recompute on every edit.** Each display stage slices around edits and reuses the rest (`wrap_map.rs:524-568`, `inlay_map.rs:628-727`), and the syntax map reparses incrementally with the old tree (`syntax_map.rs:783-860`).
- **Per-edit observer callbacks.** Edits are composed into pending patches and pulled (`subscription.rs:30-66`, `display_map.rs:550-560`).
- **Deep copies for snapshots.** All snapshot types are `#[derive(Clone)]` over `Arc` trees (`text.rs:112`, `multi_buffer.rs:782`, `syntax_map.rs:37`, `wrap_map.rs:56`).
- **Unbounded synchronous work on the UI thread.** 1 ms / 5 ms `block_with_timeout` budgets with interpolation fallback (`wrap_map.rs:334-358, 451-475`, `buffer.rs:1892-1945`), yields every 100 rows (`wrap_map.rs:702-703, 729`).
- **Concurrent duplicate jobs.** One reparse in flight (`buffer.rs:1872-1874`), one wrap job (`wrap_map.rs:396-398`), and a version check decides whether to run again (`buffer.rs:1934-1941`).
- **Reallocating while bulk-loading.** `push_large` preallocates the worst-case chunk count (`rope.rs:207-223`); nodes use fixed-capacity inline arrays (`sum_tree.rs:1426-1432`).
- **Freeing big trees on the UI thread.** `SyntaxSnapshot` drops on a background thread (`syntax_map.rs:46-74`).
- **Unbounded scans on pathological input.** Caps on query bytes, tab expansion columns and row-scan chunks (`syntax_map.rs:30`, `tab_map.rs:11-16`).

## Further reading

- `reference/zed/crates/sum_tree/src/sum_tree.rs` — `append`, `push_tree_recursive`, `append_large` (`:774-1133`) for how concatenation keeps balance while sharing; `insert_sorted` (`:1247-1374`).
- `reference/zed/crates/sum_tree/src/cursor.rs` — `seek_internal` (`:460-569`), `search_forward` (`:294-383`).
- `reference/zed/crates/rope/src/chunk.rs` — every bitmap conversion and `nth_set_bit` (`:333-800`).
- `reference/zed/crates/text/src/text.rs` — `apply_edit_internal` and `apply_remote_edit` (fragment splitting), the `Edits` iterator (`:3039-3141`), `FragmentBuilder` (`:2924-2984`).
- `reference/zed/crates/text/src/patch.rs` — `compose` and its randomized test (`:88-212, 555-610`).
- `reference/zed/crates/language/src/syntax_map.rs` — `interpolate` (`:424-541`), `reparse_with_ranges` (`:635-1005`), `parse_text` (`:1609-1661`).
- `reference/zed/crates/language/src/buffer.rs` — `reparse` and `did_finish_parsing` (`:1844-1969`).
- `reference/zed/crates/editor/src/display_map.rs` module doc (`:1-60`), then `wrap_map.rs` (`:205-581`) as the most complete example of a stage with a background job.
- `reference/zed/crates/multi_buffer/src/multi_buffer.rs` — `sync_from_buffer_changes` (`:2600-2760`) and `sync_diff_transforms` (`:2762-…`).
- `reference/zed/crates/benchmarks/benches/display_map.rs`, `reference/zed/crates/rope/benches/rope_benchmark.rs` — how they benchmark primitives with fixed-seed inputs.
