# libghostty as a foundation: the embedding API over Ghostty's own core

Scope: how libghostty lets other programs build terminals on Ghostty's core. It covers the public C ABI of
libghostty-vt (`include/ghostty/vt.h`, `src/terminal/c/`, `src/lib_vt.zig`), how that ABI stays stable and is
checked against the Zig types behind it, what an embedder must provide and what is optional, how the library
stays dependency-free and builds for wasm, the render-state API an embedder pulls frames from, and the older
app-level embedding API (`include/ghostty.h`, `src/apprt/embedded.zig`) that the macOS app and ZenTerm use. The
two consumers are Ghostling (`reference/ghostling/main.c`, one C file on libghostty-vt) and ZenTerm
(`reference/zen-term/Sources/TerminalKit/`, a Swift app on a patched `ghostty.h`). The last part of Principles
maps each seam to what kitty offers this config. Upstream commits: ghostty `67dd25c`, ghostling `63842bf`
(it pins ghostty `f64f4aca` in `reference/ghostling/CMakeLists.txt:38-40`, so some of its calls use older names
such as `ghostty_mouse_encoder_setopt` and `ghostty_render_state_colors_get`), zen-term `394d025`.

There are two libraries, and they should not be confused:

| | libghostty-vt | libghostty-internal (`ghostty.h`) |
|---|---|---|
| What | Terminal state, parser, encoders, render state. No pty, no window, no font, no GPU | The whole Ghostty app: config, surfaces, termio threads, Metal renderer, keybinds |
| Header | `include/ghostty/vt.h` + `include/ghostty/vt/*.h` | `include/ghostty.h` |
| Promise | "The C ABI is stable from 1.0" (`include/ghostty/vt.h:10`) | "tailored to the needs of the macOS app and not designed for external use" (`include/ghostty.h:1-11`) |
| Who drives | The embedder owns every loop and thread | The library owns threads; the embedder pumps `ghostty_app_tick` on `wakeup` |
| Consumers | Ghostling, the wasm examples, zen-server's headless terminals | Ghostty.app, ZenTerm |

## Primitives

**`GhosttyResult`**: `reference/ghostty/include/ghostty/vt/types.h:128-187`, Zig mirror
`reference/ghostty/src/terminal/c/result.zig:1-12`. A `c_int` enum: `SUCCESS = 0`, every error negative
(`OUT_OF_MEMORY -1`, `INVALID_VALUE -2`, `OUT_OF_SPACE -3`, `NO_VALUE -4`, `IO_ERROR -5`, `LIMIT_EXCEEDED -6`,
`REJECTED -7`, `UNSUPPORTED -8`). Invariant: "`result < 0` tests for any error". Every C enum ends with a
`_MAX_VALUE = INT_MAX` sentinel so pre-C23 compilers size it as `int` (`types.h:84-124`). Cost: one register.

**Opaque handle**: `typedef struct GhosttyTerminalImpl* GhosttyTerminal;` (`types.h:196`). Behind it is a
`TerminalWrapper` (`reference/ghostty/src/terminal/c/terminal.zig:73-98`) holding a pointer to the same
`ZigTerminal` the app uses, plus the C-only state: the persistent VT `Stream` (sequences split across
`vt_write` calls), the `Effects` callback table, and registries of tracked grid refs and searches. Invariants:
created by `_new(allocator, &out)`, destroyed by the matching `_free`, every `_free` accepts NULL
(`reference/ghostty/dist/doxygen/pages/conventions.md`, "Handles").

**`GhosttyAllocator` + `GhosttyAllocatorVtable`**: `reference/ghostty/include/ghostty/vt/allocator.h:150-225`,
Zig `reference/ghostty/src/lib/allocator.zig:11-125`. `{ctx, vtable}` where the vtable is
`{alloc, resize?, remap?, free, reserved[4]}`. It is deliberately Zig's `std.mem.Allocator` interface
(`allocator.zig:81-88`), so a C allocator converts to a Zig one with no adapter state (`Allocator.zig()`,
`allocator.zig:120-125`). Invariants: `alloc`/`free` required, `resize`/`remap` optional (NULL means "fall back to
alloc, copy, free"), reserved slots NULL (Debug builds panic otherwise, `allocator.zig:49-56`), the allocator is not
copied and must outlive what it allocated. Sizes on x86_64: `GhosttyAllocator` 16 bytes, vtable 64 bytes
(`reference/ghostty/src/terminal/c/abi/x86_64-linux-gnu.json`).

**Sized struct**: an `extern struct` whose first field is `size: usize`, with `pub const sized_base = "<last field
of the first released layout>"`. Helpers `sizedCheck`, `sizedField`, `sizedSet`, `sizedWrite` in
`reference/ghostty/src/lib/struct.zig:38-169`; comptime validator `validateSized` (`struct.zig:181-218`); C macro
`GHOSTTY_INIT_SIZED` (`types.h:550-560`) and `ghostty_sized_init` for bindings (`types.h:562-584`). Invariants
below in Principle 6.

**Key-addressed get/set**: `ghostty_terminal_get(t, GhosttyTerminalData key, void* out)`,
`ghostty_terminal_set(t, GhosttyTerminalOption key, const void* value)`, `_get_multi(count, keys, values,
&out_written)` (`reference/ghostty/include/ghostty/vt/terminal.h:3520-3575`). Every `_get`/`_set` returns a
`Result`, even when no current key can fail (`reference/ghostty/src/terminal/c/AGENTS.md:99-100`).

**Effects table**: `Effects` (`terminal.zig:324-345`), set through `GHOSTTY_TERMINAL_OPT_*` callbacks
(`terminal.h:2034-2567`: `WRITE_PTY`, `BELL`, `ENQUIRY`, `XTVERSION`, `TITLE_CHANGED`, `SIZE`, `COLOR_SCHEME`,
`DEVICE_ATTRIBUTES`, `CLIPBOARD_READ/WRITE`, `DESKTOP_NOTIFICATION`, `PROGRESS_REPORT`, `RENDER_HOLD`, ...). One
`userdata` pointer is passed to all of them. NULL means "ignore the sequence".

**`sys` interface**: process-global function pointers set with `ghostty_sys_set` (`include/ghostty/vt/sys.h:205-294`):
`DECODE_PNG`, `LOG`, `RANDOM_SECURE`, plus `USERDATA`. Setting one turns on the feature that needs it; not
thread-safe, set at startup (`sys.h:14-26`; Zig side `reference/ghostty/src/lib_vt.zig:23-39`).

**Render state**: `GhosttyRenderState` + `GhosttyRenderStateRowIterator` + `GhosttyRenderStateRowCells`
(`reference/ghostty/include/ghostty/vt/render.h`), wrapping `renderpkg.RenderState`
(`reference/ghostty/src/terminal/c/render.zig:23-40`), which is the same type Ghostty's own renderer holds
(`reference/ghostty/src/renderer/generic.zig:275`, `terminal_state: terminal.RenderState = .empty`). Dirty
enum `FALSE/PARTIAL/FULL` (`render.h:47-58`), per-row dirty flag, `GhosttyRenderStateRowId` (`uint64_t bits[2]`,
`render.h:78-98`), overscan rows (`render.h:60-75`).

**Output-buffer triad**: `fn(…, uint8_t* out, size_t out_len, size_t* out_written)` returning `OUT_OF_SPACE` with the
needed size in `out_written` (`reference/ghostty/src/terminal/c/key_encode.zig:149-190`); `_alloc` variants that
return a buffer freed with `ghostty_free` (`reference/ghostty/src/terminal/c/formatter.zig:336-360`,
`reference/ghostty/src/terminal/c/allocator.zig:22-35`); streaming through a `GhosttyWriter` callback
(`formatter.zig:278-302`, `include/ghostty/vt/io.h:93-113`).

**Feature gates**: `Features` packed struct of bools, all on by default (`reference/ghostty/src/terminal/build_options.zig:45-165`):
`snapshot`, `formatter`, `selection`, `search`, `render_state`, `input_encode`, `color`, `grid_introspection`,
`glyph_protocol`, `kitty_graphics`. Checked with `comptime lib.feature(.x)` (`reference/ghostty/src/terminal/lib.zig:15-33`).

**Type registry and manifest**: `type_decls` (`reference/ghostty/src/terminal/c/types.zig:383+`), the list of every
public type; it produces the JSON returned by `ghostty_type_json()` (`types.h:586-674`), schema
`src/terminal/c/types.schema.json`.

**ABI goldens**: `reference/ghostty/src/terminal/c/abi/{x86_64-linux-gnu,aarch64-macos,wasm32-freestanding}.json`
(5,921 lines each), `abi/symbols.txt` (209 public functions), checker `abi/check.zig`; ELF symbol versions
`reference/ghostty/src/terminal/c/ghostty-vt.map`.

**`CEnum(E)` / `enumFromC`**: a non-exhaustive copy of a Zig enum so any integer from C is a legal value
(`reference/ghostty/src/terminal/lib.zig:51-100`).

**`TaggedUnion`**: turns a Zig tagged union into a C `{tag, union}` with a fixed `_padding` member so new tags do not
change its size (`reference/ghostty/src/lib/union.zig:1-30`).

**App runtime config** (libghostty-internal only): `ghostty_runtime_config_s` (`include/ghostty.h:1119-1128`),
Zig `App.Options` (`reference/ghostty/src/apprt/embedded.zig:30-100`): `wakeup`, `action`, `read_clipboard`,
`confirm_read_clipboard`, `write_clipboard`, optional `close_surface`, plus `userdata`. Opaque `void*` handles
`ghostty_app_t`, `ghostty_surface_t`, `ghostty_config_t` (`ghostty.h:76-80`).

## Principles

### 1. A thin C shell over the same core the app runs

- **Mechanism.** `src/terminal/c/<module>.zig` holds small `callconv(.c)` functions that null-check, convert C enums
  and sized structs, and call straight into the Zig core; `src/terminal/c/main.zig` re-exports them;
  `src/lib_vt.zig` `@export`s each under a `ghostty_` name; the header declares it (the four-step rule in
  `src/terminal/c/AGENTS.md:6-13`). The same `src/terminal` package is compiled once for the app
  (`artifact = .ghostty`) and once for the library (`artifact = .lib`, `c_abi = true`)
  (`src/terminal/build_options.zig:5-14,35-37`; `src/build/GhosttyZig.zig:142,150-155`).
- **Evidence.** `render.zig:301-312`: `ghostty_render_state_update` is three lines around
  `state.state.update(state.alloc, t)`. `src/terminal/render.zig:24-27`: "this is in src/terminal and not
  src/renderer because the goal is that this remains generic to multiple renderers. This can aid specifically
  with libghostty-vt". `lib_vt.zig:16-21` keeps a separate root so parts "not ready for public consumption" can be
  withheld, and `lib_vt.zig:122-131` imports only the input files it needs "because the full package brings in too
  many other dependencies".
- **Why it is fast/lean.** No translation layer, no second data model, no copying at the boundary beyond what the
  API returns. The embedder gets the app's parser, page memory and render-state diffing at app speed, and any
  bug fixed for the app is fixed for embedders.
- **Cost/limit.** Every public function exists in four places by hand (module, `main.zig`, `lib_vt.zig`, header);
  only tests keep them in step (Principle 7). The Zig module API (`lib_vt.zig:1-9`) is explicitly *not* stable;
  only the C ABI is.
- **Applies here.** The Picker already follows this shape: `crates/picker` is the core and `crates/kitty_picker`
  the thin binary. Keep every kitty-specific concern (user-var replies, `READY_ENV`, palette slots in
  `crates/picker/src/protocol.rs`) in the protocol/binary layer, and keep `state.rs`/`matching.rs` free of them, so
  a second front end (a test harness, a different overlay host) reuses the core unchanged.

### 2. Opaque handles with stated ownership and lifetimes

- **Mechanism.** Long-lived objects are pointers to incomplete structs (`types.h:196`); the layout is not API.
  `_new(allocator, &out)` writes the handle; `_free(NULL)` is a no-op. Borrowed handles name their lifetime: the
  `GhosttyKittyGraphics` from `ghostty_terminal_get` is "only valid until the next call that changes the
  terminal"; a formatter borrows its terminal; a search or tracked grid ref may outlive its terminal and then
  "fails cleanly" (`dist/doxygen/pages/conventions.md`, "Handles"). The wrapper keeps registries of the
  outliving kinds so it can detach them on free (`terminal.zig:90-91`).
- **Evidence.** `AGENTS.md:19-20` ("Prefer opaque pointers for long-lived objects"); Ghostling's cleanup block
  frees every handle behind a NULL check, in reverse order of creation (`reference/ghostling/main.c:1596-1617`).
- **Why it is fast/lean.** The library can change the internal layout (and did: the render state replaced a
  per-frame screen clone, `src/terminal/render.zig:28-40`) without an ABI break. Reusable handles (row iterator,
  row cells, key event) are created once and refilled each frame (`main.c:1392-1413`: "created once up front.
  These are updated each frame rather than recreated").
- **Cost/limit.** Every field read is a function call; that is what `_get_multi` exists for (Principle 5). Borrowed
  lifetimes are documented, not enforced; misuse is a use-after-free in C.
- **Applies here.** Python scripts that hold kitty ids (window, tab) across events hold borrowed handles with no
  lifetime promise. Name the lifetime the way libghostty does: this config's **Lasting tab id** (`CONTEXT.md`) is the
  "outlives its owner" kind; a kitty window id is "valid until the window closes". Code that keeps an id across
  a `boss` event should re-resolve it and treat "gone" as a normal result, as a tracked grid ref reports no
  value.

### 3. The caller supplies the allocator; NULL picks a per-target default

- **Mechanism.** Every allocating constructor takes `const GhosttyAllocator*` first. `lib.alloc.default`
  (`src/lib/allocator.zig:46-79`) resolves NULL at compile time: tests get the leak-checking test allocator, libc
  builds get `malloc` ("lets the embedder easily override malloc/free with custom allocators like mimalloc"), wasm
  gets `std.heap.wasm_allocator`, freestanding gets `std.mem.Allocator.failing` ("makes a missing allocator show
  up as out-of-memory"), otherwise the SMP allocator. The handle remembers its allocator and frees with it
  (`render.zig:285-299`). Buffers the library allocates for you are freed with `ghostty_free(allocator, ptr, len)`
  (`src/terminal/c/allocator.zig:22-35`); the caller passes `len`, so the allocator never stores sizes.
- **Evidence.** `allocator.h:150-170` ("Simple allocators can ignore most of the arguments"; "it always passes the same
  `alignment` it used for the original allocation and the current length of the block, so your allocator does not
  need to record either"); `example/c-vt-allocator` counts live bytes to prove the terminal frees everything
  (`vt.h:130-133`); `dist/doxygen/pages/memory.md`: "When an allocator returns NULL, the function ... returns an
  error such as GHOSTTY_OUT_OF_MEMORY. It doesn't crash."
- **Why it is fast/lean.** An embedder can put a terminal in an arena, a pool or a fixed embedded heap; sized `free`
  and optional in-place `resize` let simple bump allocators work. Reserved vtable slots let the interface grow
  without a size change.
- **Cost/limit.** The allocator must be thread-safe if handles sharing it are used from different threads
  (`memory.md`); `alignment` is a log2 exponent, a trap for C authors (`memory.md`, "Alignment").
- **Applies here.** Not applicable to the Python scripts. In the Rust picker the equivalent is to keep per-open
  buffers (row file, filtered indices, frame bytes) sized once from the row count and reused across keystrokes,
  which the `keys_us` budget in `crates/picker/src/trace.rs:1-25` (1 ms at 200 rows) rewards.

### 4. Result codes that separate "you are wrong" from "I am too old"

- **Mechanism.** `INVALID_VALUE` means the library knows the key but the value is wrong; `UNSUPPORTED` means the
  library does not know the key at all, or the feature was compiled out (`types.h:146-181`). Values from C are
  never trusted as Zig enums: key enums are non-exhaustive with a `_ => .unsupported` prong ahead of `inline else`
  (`terminal.zig:2035-2051`), argument enums go through `lib.enumFromC(E, v) orelse return .invalid_value`, in every
  build mode ("Never guard the check with `std.debug.runtime_safety`", `AGENTS.md:80-97`). Option key 0 is
  always `_INVALID` "so a zeroed or uninitialized variable is never mistaken for a real option"
  (`terminal.h:2028-2034`).
- **Evidence.** `dist/doxygen/pages/values.md`, "Newer Headers, Older Libraries": a program built against a newer
  header switches on `GHOSTTY_UNSUPPORTED` to fall back (`blinking = true`) and treats other errors as real.
- **Why it is fast/lean.** The check is one integer compare per call; it turns a version skew into a branch, not
  undefined behaviour, so a shared library can be upgraded under its programs.
- **Cost/limit.** Functions that cannot return a `Result` (e.g. `_free`, `ghostty_terminal_vt_write`) cannot report
  `UNSUPPORTED` (`dist/doxygen/pages/features.md:64`).
- **Applies here.** `scripts/kitty_float/host.py:221-225` already has the `UNSUPPORTED` case:
  `KittyInternalsMissing` names the kitty internal that moved. Keep it distinct from argument errors so callers
  can fall back (e.g. ADR-0003's `posix_spawn` path falling back to kitty's own fork) instead of failing the open.

### 5. Grow by keys, not by symbols; batch keys across expensive boundaries

- **Mechanism.** Hundreds of values go through a handful of `_get`/`_set`/`_get_multi` functions keyed by enum; each
  key documents its `void*` type (`dist/doxygen/pages/values.md`: "to avoid a massive symbol surface area").
  Adding a value is adding an enum number. `_get_multi` reads N keys in one call and reports the index of the
  first failure in `out_written` (`terminal.h:3550-3575`).
- **Evidence.** `values.md`, "Reading Several Values at Once": for the Go bindings "`_get_multi` APIs improve
  performance massively"; `terminal.h:3551-3555`: "From C in the same process it costs the same as calling
  ghostty_terminal_get() once per key". The render state's cursor and colours also come as one sized struct
  (`render.zig:255-264`, `GhosttyRenderStateColors`).
- **Why it is fast/lean.** The per-call cost of an FFI or wasm crossing is paid once per batch; the symbol table
  stays at 209 functions (`abi/symbols.txt`).
- **Cost/limit.** `void*` loses static typing; a mismatched output type is a memory bug the compiler cannot see.
- **Applies here.** Remote control is this config's FFI boundary. `scripts/kitty_remote/client.py:1-18` already
  removes the `kitten @` process cost by speaking the socket protocol directly; the next step on the same
  principle is one `ls` per pass, parsed once (`scripts/kitty_remote/tree.py`), rather than a call per window. In a
  watcher, read everything a handler needs from one `boss` snapshot before acting.

### 6. Sized structs: zero is the default, size says which fields exist

- **Mechanism.** The rule of Linux `openat2` and libbpf (`src/lib/struct.zig:67-78`): a `size` below the base
  layout is rejected; for input, bytes past the library's `@sizeOf` are accepted only if all zero ("zero always
  means the default behavior"); for output, the library writes only fields that fit. Never assign the whole
  struct, never nest sized structs, put them in arrays or pass by value; new fields start at or after the
  previous `@sizeOf`, never in trailing padding, enforced at comptime (`struct.zig:184-218`,
  `AGENTS.md:63-78`). Structs that will never grow say so ("This struct has a frozen layout",
  `terminal.h:2003-2018`; frozen structs are listed as such at e.g. `terminal.h:761,866`) and skip the `size` field.
- **Evidence.** `dist/doxygen/pages/sized-structs.md`: "A field you leave at zero behaves the way the library did
  before that field existed. This is why GHOSTTY_INIT_SIZED() matters." Ghostling:
  `GhosttyRenderStateColors colors = GHOSTTY_INIT_SIZED(GhosttyRenderStateColors);` (`main.c:811`).
- **Why it is fast/lean.** Structs extend in place with no new function and no version negotiation; the check is
  one compare plus a zero scan of the unknown tail.
- **Cost/limit.** "Sized structs are mildly annoying so we do our best to limit this" (`sized-structs.md`); every
  read goes through `sizedField`.
- **Applies here.** The Picker's row file already makes new fields `#[serde(default)]`
  (`crates/picker/src/protocol.rs:49-87`), which is this rule in JSON. The stricter half is missing: protocol v4
  refuses any other version outright (`protocol.rs:19-20`). Under libghostty's rule, an added optional field whose
  absence means "old behaviour" would not bump `VERSION`; only a removed or re-typed field would.

### 7. The ABI is checked mechanically against the Zig types, in both directions

- **Mechanism.** Three independent checks:
  1. *Header parity* (`src/terminal/c/abi_test.zig:1-45`): the hand-written headers are run through translate-c and
     compared at comptime to every entry in `type_decls`: struct size, alignment, field order, offset and size;
     enum values both ways plus the `_MAX_VALUE` sentinel; opaque handles as pointers to incomplete structs;
     callback typedef parameters. A second test fails if a header type is missing from `type_decls`
     (`abi_test.zig:144`). C enums are reconstructed from translate-c's output order (`abi_test.zig:57-105`).
  2. *Goldens* (`src/terminal/c/abi/check.zig:1-50`): the built library's embedded type manifest and exported
     symbols are compared to committed per-target JSON and `symbols.txt`. Allowed: new type, new enum value with a
     new name and number, new field after the end of a sized struct, new function once listed. Everything else
     fails. "Never update the goldens to get past a failure. A change that isn't an addition needs a new major
     version" (`AGENTS.md:43-49`). The check reads ELF, Mach-O or wasm files without running them, so
     cross-compiled targets are checked on any host.
  3. *Linker versioning* (`ghostty-vt.map:1-40`): only `ghostty_*` is exported, so bundled simdutf/highway/wuffs
     cannot clash with another copy; every symbol carries `GHOSTTY_VT_1.0`, later minors chain new nodes. SONAME
     carries only the major (`PACKAGING-LIBGHOSTTY.md:293-316`).
- **Evidence.** Above; `check.zig:21-28` shows the failure format (`GhosttyCursorStyle.values.BAR: golden 0, now 1`).
- **Why it is fast/lean.** All checks are build-time; the runtime pays nothing. The manifest also serves wasm hosts
  (Principle 10), so one artifact does double duty.
- **Cost/limit.** Goldens must be regenerated per target, and the macOS one "needs a Mac" (`AGENTS.md:59`).
  Semantics (what a key *means*) are not checked; a behaviour change ships as a new function and the old one is
  `GHOSTTY_DEPRECATED` (`dist/doxygen/pages/stability.md`).
- **Applies here.** This config has two hand-mirrored contracts: `crates/picker/src/protocol.rs` mirrored by
  `scripts/pickers/protocol.py` "held to them by the fixtures in `tests/fixtures/`" (`protocol.rs:1-2`), which is
  the parity test, and kitty internals relied on by `scripts/kitty_float/` and ADR-0003 (the 14-argument
  `fast_data_types.spawn`), which have no golden. A golden for the latter is cheap: record the shapes relied on
  (call arity, module attributes) in a committed file and compare at test time, failing with the
  `KittyInternalsMissing` name before a kitty upgrade reaches a keypress.

### 8. The minimal embedder: a size, bytes in, and a pull; everything else is opt-in

- **Mechanism (libghostty-vt).** "All you need to make one is a size. It doesn't draw and it doesn't talk to a pty.
  Both of those are yours." (`terminal.h:31-39`). Required: `ghostty_terminal_new`, `ghostty_terminal_vt_write`,
  `ghostty_terminal_free`. Practically required once a real program runs: `WRITE_PTY`, because query replies
  (DSR, DECRQM, DA) go nowhere otherwise (`terminal.h:1956-1971`; Ghostling: "Without this, programs like vim and
  tmux that probe terminal capabilities would hang", `main.c:1100-1110`). Everything else is opt-in: each effect
  defaults to NULL = ignore, and for a few the null changes the handler so work is not even collected (unknown
  sequences not captured, Kitty clipboard writes fail up front, OSC 7501 gets no reply so programs do not send
  reports, `terminal.zig:324-340`). Kitty graphics stays off until a storage limit is set (`main.c:1340-1344`).
  The library "creates no threads on its own"; "Every callback runs on the thread whose call triggered it"
  (`conventions.md`, "Threads").
- **Mechanism (libghostty-internal).** The inverse: the library owns IO and render threads and a mailbox, and the
  host must provide `wakeup` (schedule a `ghostty_app_tick` on its main loop), `action` (a tagged union of every
  UI request: title, pwd, bell, mouse shape, search, ...), and the three clipboard callbacks; `close_surface` is
  the only optional one (`embedded.zig:36-100`, `embedded.zig:269-271`, `embedded.zig:1867-1873`). The runtime is
  chosen at comptime, exactly one per build (`src/apprt.zig:39-53`); `main_c.zig:21-28` asserts
  `apprt.runtime == apprt.embedded`.
- **Evidence.** Ghostling registers six effects and one `sys` hook (`main.c:1269-1338`); ZenTerm fills
  `ghostty_runtime_config_s` with closures that forward to static functions, `wakeup_cb: { _ in
  GhosttyApp.wakeup() }` and `DispatchQueue.main.async { GhosttyApp.shared.tick() }`
  (`reference/zen-term/Sources/TerminalKit/GhosttyApp.swift:53-66,199-201`).
- **Why it is fast/lean.** An unused capability costs a null check, and for the gated ones not even the parsing
  work. With no library-owned threads, an embedder can run everything on one thread (Ghostling) or split IO and
  render (Principle 9) with no hidden synchronisation.
- **Cost/limit.** Reentrancy is the host's problem: ZenTerm documents that "freeing a surface from inside
  `ghostty_app_tick` is a use-after-free, so those actions defer to `DispatchQueue.main.async`"
  (`reference/zen-term/docs/architecture.md`, "The backend"). Callbacks may arrive on the IO thread
  (ZenTerm's external IO callbacks "go to separate host callbacks on the IO thread", same file).
- **Applies here.** kitty watchers are this config's effects table: a watcher file defines only the `on_*` hooks it
  needs (`scripts/kitty_workspaces_watcher.py:93-197`), and kitty skips the rest [INFERENCE: kitty looks hooks up
  by name]. Like libghostty callbacks they run on the thread that raised them, kitty's main thread, and the
  watcher's docstring records that "kitty catches exceptions from neither `on_tab_bar_dirty` nor its timers"
  (`kitty_workspaces_watcher.py:56-57`). Same discipline as ZenTerm: record the event, schedule the work (the
  watcher's burst timer), never close or create windows re-entrantly inside the hook.

### 9. A pulled, update-in-place render state with two-level dirty tracking

- **Mechanism.** The embedder pulls a frame: `ghostty_render_state_update(state, terminal)` copies what one frame
  needs into memory the render state owns; everything after reads only that copy (`render.h:22-27`). The update
  splits into `begin_update` (needs the terminal, so hold the IO lock) and `end_update` (touches only render-state
  memory, "safe to call while the terminal is being modified") (`render.h:640-713`). Dirtiness has two layers: a
  global `FALSE/PARTIAL/FULL` and a per-row flag; an update only sets them, the embedder clears them after a
  complete frame (`ghostty_render_state_clean`) or per row (`render.h:715-730`; `next_dirty` skips clean rows,
  `render.h:880-903`). Rows carry a 128-bit id that follows the row as it scrolls and is never reused, so a
  renderer can cache shaped text per id (`dist/doxygen/pages/guides/rendering.md`, "Row identity"). A
  `RENDER_HOLD` callback marks synchronized output (mode 2026) so the embedder updates at the hold's start and not
  again until it ends ("Render holds", same guide).
- **Evidence.** `src/terminal/render.zig:28-40`: the clone-per-frame approach "was repeatedly a bottleneck blocking
  IO" through Ghostty 1.2.x, so it became a stateful structure that "optimizes for only what a renderer needs".
  The iterator holds slices straight into the render state (`render.zig:48-80`, raws, cells as a
  `MultiArrayList`, selection, dirty), and uses a sentinel index instead of an optional "because optional
  codegens into something that is less efficient" (`render.zig:42-45`). Ghostling updates once per frame "the
  only point where we need access to the terminal" (`main.c:1542-1545`) and clears each row's dirty flag after
  drawing it (`main.c:936-939`).
- **Why it is fast/lean.** Lock hold time is the copy of changed rows, not the frame; unchanged frames are
  skipped by one enum read; per-row caches survive scrolling. Data is a struct-of-arrays sliced, never cloned per
  read.
- **Cost/limit.** Row and cell data is invalid after the next update; dirty flags are conservative ("every row is
  currently marked dirty after the viewport scrolls"); the embedder must manage both dirty layers. Ghostling
  ignores dirtiness and redraws every frame because raylib clears the screen (`main.c:1560-1564`): correct, not
  minimal.
- **Applies here.** The Picker is a renderer of its own state, not a terminal's, but the frame discipline carries
  over: derive the frame from a state snapshot after each event, compare to the last frame, and write only rows
  that changed, keyed by row identity (a row index in the row file, which `protocol.rs:9-10` already makes the
  stable name) rather than screen position. [INFERENCE] The picker currently writes a full box per redrawing event;
  the `keys_us` trace (`crates/picker/src/trace.rs:21-22`) is the measurement that decides whether row diffing is
  worth its code. Synchronized output (mode 2026) around each frame is the cheap half and avoids tearing in
  kitty, which implements it.

### 10. Dependency-free, portable core: the host injects platform capabilities

- **Mechanism.** Anything needing a platform library is a `sys` hook (`lib_vt.zig:23-39`: "This lets
  libghostty-vt have no runtime dependencies on external libraries, while still allowing rich functionality ...
  (e.g. image decoding or regular expressions)"). Ghostling supplies the PNG decoder (`main.c:1269-1273`). Filesystem
  access goes through a `std.Io` the wrapper owns; `TinyIo` replaces `std.Io.Threaded` and saves "roughly 110KB of
  binary size on macOS and 370KB on Windows" (`lib_vt.zig:41-51`). Release builds make reaching the debug `Io`
  a compile error (`lib_vt.zig:497-515`) and use a lock-free, allocation-free panic that writes once and traps
  (`lib_vt.zig:517-549`). Freestanding targets set page size to 16 "so terminal page allocations ... [do not
  require] 4 KiB-aligned embedded heaps" (`lib_vt.zig:420-427`). libc is linked only for SIMD (`GhosttyZig.zig:174-181`);
  `-Dsimd` is off by default on wasm and freestanding (`src/build/Config.zig:270-280`).
- **Mechanism (wasm).** `wasm32-freestanding` is a Tier 1 target (`PACKAGING-LIBGHOSTTY.md:437-443`). The host reads
  layouts from `ghostty_type_json()` instead of hardcoding offsets (`example/wasm-vt/index.html:141-145`), and
  `ghostty_wasm_alloc_opaque`/`ghostty_wasm_alloc` give it out-parameter slots in linear memory without changing the
  C API (`src/lib/allocator/wasm.zig:1-60`, exported only on wasm, `lib_vt.zig:405-413`). The only import is a
  `log` function (`index.html:127-135`). The older `main_wasm.zig` (26 lines) is the app's wasm entry, not
  libghostty-vt's.
- **Mechanism (feature gates).** `-Dvt-features=-all,+render-state` keeps only the render-state API; disabled
  features drop their code and stream handling but keep their symbols, which return `UNSUPPORTED`
  (`build_options.zig:45-59`; `render.zig:270-273` shows the `comptime` check making the body dead code).
  Programs probe with `ghostty_build_info` (`features.md:38-44`).
- **Evidence.** `PACKAGING-LIBGHOSTTY.md:477-503`: render-state-only "roughly halves the compressed module size";
  `ReleaseSmall` ~0.8 MB, stripped `ReleaseFast` ~1.1 MB, `ReleaseFast` 10-20% faster on escape-heavy workloads.
  Wuffs is linked only when Kitty graphics is enabled (`GhosttyZig.zig:196-208`).
- **Why it is fast/lean.** Size is paid only for capabilities in use; the ABI stays identical across builds so one
  header serves every build.
- **Cost/limit.** Kitty graphics needs timestamps and is "always disabled on freestanding targets"
  (`build_options.zig:160-162`); `-Dsimd=false` "makes the library much slower" (`PACKAGING-LIBGHOSTTY.md:264-269`).
- **Applies here.** Not applicable to kitty itself. The transferable part is "inject the platform": the Picker
  binary takes everything kitty-specific from the launcher (row file, fd in `READY_ENV`, palette slots,
  `protocol.rs:22-38`), so `crates/picker` builds and tests with no kitty present; keep it that way, and keep
  the clock in the shell as `trace.rs:6` already does.

### 11. Two version numbers, checked at compile time and at run time

- **Mechanism.** Header macros (`GHOSTTY_VT_VERSION_AT_LEAST`, `include/ghostty/vt/version.h:68-77`) gate code at
  compile time; `ghostty_version()`/`ghostty_build_info()` report the loaded library; programs compare them at
  startup (`dist/doxygen/pages/stability.md`, "Checking the Version"). Minor releases only add; the SONAME
  changes only with the major. The snapshot byte format is versioned separately and excluded from the ABI promise
  (`stability.md`).
- **Evidence.** `PACKAGING-LIBGHOSTTY.md:287-327`; `example/c-vt-build-info` (`vt.h:135-138`).
- **Why it is fast/lean.** Distributions rebuild dependents only on a major bump; programs degrade per key, not per
  library.
- **Cost/limit.** macOS does not check compatibility versions at load time (`PACKAGING-LIBGHOSTTY.md:314-316`).
- **Applies here.** `scripts/kitty_remote/client.py:33-34` sends `PROTOCOL_VERSION = (0, 26, 0)` because "kitty
  rejects only clients newer than itself": that is the same one-directional rule. Pin the kitty version this
  config's internals were written against (ADR-0003 names 0.51.1) and check it once at load, the way a
  libghostty program compares header and library versions, so a kitty upgrade reports one named mismatch.

### 12. How the two consumers embed it

- **Ghostling (C, libghostty-vt, one thread).** One loop per frame: resize (terminal and `TIOCSWINSZ`), focus
  report only if mode 1004 is on, drain the non-blocking pty into `ghostty_terminal_vt_write` in 4 KiB reads,
  encode input with reusable key/mouse event handles, `ghostty_render_state_update`, draw with raylib
  (`main.c:1441-1594`). Colours are resolved by the library per cell (`ROW_CELLS_DATA_FG_COLOR`/`BG_COLOR` flatten
  style, palette and content-tag colours, `main.c:885-896`). Everything the window system owns (pty, fonts,
  textures, child reaping) stays in Ghostling.
- **ZenTerm (Swift, libghostty-internal, patched).** One `ghostty_app_t` per process (`GhosttyApp.swift:5-24`);
  surfaces get an `NSView` and a `userdata` that is a `GhosttySurfaceHandle` with a `weak var surface`, so a
  callback after teardown reads nil instead of a freed object
  (`reference/zen-term/Sources/TerminalKit/GhosttySurfaceHandle.swift:4-15`); the free is deferred past any
  in-flight feed (`GhosttySurfaceHandle.swift:17-25`). Config is generated text written to a temp file and cached
  by text, because each push "is a synchronous write and parse on main" (`GhosttyApp.swift:30-31,139-167`). Only
  `TerminalKit` may import `GhosttyKit`, enforced by SwiftLint rules `ghostty_below_seam` and
  `ghostty_names_above_seam` (`reference/zen-term/.swiftlint.yml:31-44`); the chrome sees a `TerminalSurface`
  protocol (`Sources/TerminalKit/TerminalSurface.swift:313`) that `SeamTests` implement with no backend
  (`docs/architecture.md`, "Targets").
- **Where ZenTerm outgrew the API.** Seven patches against the pinned ghostty (1,891 lines,
  `reference/zen-term/patches/`): an `external` termio backend so a server owns the pty and the surface only
  renders (`ghostty-external-io.patch` adds `ghostty_external_io_s` and appends `external_io` to
  `ghostty_surface_config_s`), grid/row/mark access (`ghostty-grid-access.patch`, behind
  `Sources/TerminalKit/GhosttyGrid.swift`), surface-message ids because "a freed surface's address is reused by
  the next one, so a pointer alone would hand a closed pane's queued exit to a new pane"
  (`docs/architecture.md`). The server side runs libghostty-vt on the same patched ghostty so both reflow
  identically (same file, "ZenTerm Server").
- **Why it matters.** The internal API is not ABI-stable, so ZenTerm can append struct fields freely but must
  rebuild and re-apply patches on every pin move, with build stamps refusing stale artifacts
  (`docs/architecture.md`). The vt API is the one designed for outsiders; the grid and external-IO needs ZenTerm
  patched in are close to what libghostty-vt already exposes (grid refs, tracked grid refs, `vt_write` with an
  embedder-owned pty).
- **Applies here.** ZenTerm is the nearest model for this config: a chrome (Workspaces, Sidebar, Drawers, floats)
  over a terminal it does not own. Its rules carry over directly: one module talks to the terminal (here
  `scripts/kitty_remote/` and the float host), everything above speaks domain types; callbacks hold weak handles
  and treat "gone" as normal; anything that closes or creates windows from inside a terminal callback is deferred
  a turn.

### Borrowing map: libghostty's seams against kitty's

kitty is not an embeddable library; its seams are in-process Python and an out-of-process socket. What can and
cannot be borrowed:

| libghostty seam | kitty's nearest seam (as used here) | Borrowable? |
|---|---|---|
| Effects callbacks, NULL = ignore | Global watchers with `on_*` hooks (`kitty.conf` `watcher` lines; `scripts/kitty_workspaces_watcher.py`) | Yes, the discipline: optional hooks, run on kitty's thread, queue work out |
| `action_cb` tagged union to host | Kitten `handle_result` running in kitty with `boss` (`scripts/picker_kitten.py:45`, `scripts/leader_chord_kitten.py:36`) | Yes: a typed request applied by the owner |
| `ghostty_terminal_get`/`_get_multi` | Remote control commands framed `ESC P @kitty-cmd <json> ESC \` (`scripts/kitty_remote/client.py:7-8`) | Yes: batch reads, one round trip |
| Render state with dirty rows and row ids | None. kitty draws its own windows; outside code sees text through remote control (`get-text`) [INFERENCE] | No; only inside this config's own drawn surfaces (the Picker, which-key box) |
| Formatter (plain/VT/HTML) | `get-text` with ANSI escapes [INFERENCE] | Partly: text out, no styles-as-data |
| Caller allocator, sized structs, wasm | None | No |
| ABI goldens, symbol versions | `PROTOCOL_VERSION` in the client; nothing for kitty internals | Yes, as tests (Principle 7) |
| Host-supplied pty (`vt_write`, external IO) | None; kitty forks every window's program (ADR-0003) | No; ADR-0003 swaps the spawn call around one launch instead |

## Anti-patterns they avoid

- **Exposing layouts of long-lived objects.** Handles are incomplete structs (`types.h:196`); the app replaced the
  render-state internals without breaking callers (`src/terminal/render.zig:28-40`).
- **One symbol per value.** Keys plus `void*` instead (`dist/doxygen/pages/values.md`), so the ABI grows by enum
  numbers.
- **Reading C integers as exhaustive enums.** Undefined behaviour in Zig; replaced with `CEnum`/`enumFromC` and
  `_ => .unsupported` in every build mode (`AGENTS.md:80-97`).
- **Updating goldens to make CI pass.** Forbidden in writing (`AGENTS.md:48-49`); non-additive change needs a major.
- **Trusting hand-written headers.** translate-c parity test both ways (`abi_test.zig:1-45`).
- **Library-owned threads and main-thread assumptions in the vt layer.** "The library creates no threads on its
  own" (`conventions.md`, "Threads").
- **Crashing on allocation failure.** Returned as `OUT_OF_MEMORY` (`memory.md`); constructors null the out-param
  on failure (`render.zig:274-280`).
- **Cloning the screen per frame.** Replaced by update-in-place render state after it blocked IO
  (`src/terminal/render.zig:28-40`).
- **Holding the terminal lock while drawing.** Two-phase update; lock only `begin_update` (`render.h:671-700`).
- **Silent capability loss.** A compiled-out feature still links and returns `UNSUPPORTED`; `ghostty_build_info`
  reports it (`build_options.zig:45-51`, `features.md:38-44`).
- **Pinning dead weight into small builds.** Compile error if release code reaches the debug `Io`
  (`lib_vt.zig:497-515`); wuffs only with Kitty graphics (`GhosttyZig.zig:196-208`).
- **Leaking bundled dependencies' symbols.** Version script exports `ghostty_*` only (`ghostty-vt.map:6-10`).
- **Raw pointers as identity across reuse (consumer side).** ZenTerm's surface-message-id patch and weak surface
  handle (`reference/zen-term/docs/architecture.md`; `GhosttySurfaceHandle.swift:4-15`).

## Further reading

- `reference/ghostty/src/terminal/c/AGENTS.md` - the rules for every C API change, one page.
- `reference/ghostty/dist/doxygen/pages/conventions.md`, `values.md`, `sized-structs.md`, `memory.md`,
  `features.md`, `stability.md` - the contract as users see it.
- `reference/ghostty/dist/doxygen/pages/guides/rendering.md` and `effects.md` - frame loop, holds, row ids; what a
  real program needs answered.
- `reference/ghostty/src/lib/struct.zig`, `src/lib/allocator.zig`, `src/lib/union.zig`, `src/terminal/lib.zig` -
  the ABI helper library.
- `reference/ghostty/src/terminal/c/abi/check.zig`, `src/terminal/c/abi_test.zig`, `src/terminal/c/types.zig` - how
  the ABI is checked.
- `reference/ghostty/src/terminal/c/render.zig` with `src/terminal/render.zig` - the shell and the core side by side.
- `reference/ghostty/src/lib_vt.zig:417-549` - binary-size discipline for release and freestanding builds.
- `reference/ghostty/PACKAGING-LIBGHOSTTY.md` - artifacts, versioning, wasm size numbers.
- `reference/ghostty/example/c-vt-render`, `c-vt-effects`, `c-vt-allocator`, `wasm-vt` - minimal programs per topic.
- `reference/ghostling/main.c:1195-1618` - a whole terminal's main loop on libghostty-vt.
- `reference/zen-term/docs/architecture.md`, `Sources/TerminalKit/GhosttyApp.swift`,
  `GhosttySurfaceHandle.swift`, `GhosttyExternalIO.swift`, `patches/ghostty-external-io.patch` - a production
  app over libghostty-internal, and where it had to patch.
