# ZenTerm: an app layered on libghostty

How ZenTerm (a native macOS terminal in Swift/AppKit) builds panes, drawers, floats, workspaces, a control
socket and a persistent terminal server on top of libghostty, and which of its seams, process boundaries and
memory/CPU choices transfer to this kitty config. Upstream commit `394d025` (`git -C reference/zen-term
rev-parse --short HEAD`). Its submodules are not checked out in the clone; `git submodule status` pins
`vendor/ghostty` at `83fb956` and `vendor/zen-server` at `cfbee81`. The `reference/ghostty` clone used below
for renderer behaviour is at `67dd25c`, a different commit, so treat ghostty line numbers as approximate for
ZenTerm's build. All paths are repo-relative; `zt/` abbreviates `reference/zen-term/`.

## Primitives

**`TerminalSurface` / `TerminalSurfaceDelegate`**: `zt/Sources/TerminalKit/TerminalSurface.swift:252-466`.
- What: the one protocol the chrome uses to talk to a terminal. It exposes an `NSView`, title, cwd, `isBusy`,
  `foreground`, `grid`, `linkState`. It takes `start`, `focus`, `terminate`, `paste`, `submit`, `press`,
  `scroll`, `search`, `interrupt`, `setFontSize`, `applyAppearance` and `setSizeSyncSuspended`. Events go
  out through a delegate whose 19 callbacks default to no-ops (`:290-311`).
- Invariants: `start` is a no-op after `terminate()`. `paste`/`submit`/`press` do nothing until started.
  `surfaceDidFailToStart` is "never sent synchronously inside `start`" (`:270-272`). `setSizeSyncSuspended`
  holds nest ("Calls nest; an unmatched release is ignored", `:361-363`).
- Cost: a protocol witness call per operation. Optional capabilities live in a protocol extension with inert
  defaults (`:426-466`), so a fake implements about 12 members (`zt/Tests/TerminalKitTests/SeamTests.swift:6-27`).

**`TerminalSurfaceFactory.make()`**: `zt/Sources/TerminalKit/TerminalSurfaceFactory.swift`.
- What: the single place a surface is constructed. `GhosttySurface` is internal, so nothing above
  TerminalKit can name the concrete type. `makeOverride` exists under `#if DEBUG` only.
- Invariant: a release build has exactly one backend ("libghostty is the sole backend", `SeamTests.swift`).

**`GhosttySurface` + `GhosttyHostView`**: `zt/Sources/TerminalKit/GhosttySurface.swift`, `GhosttyHostView.swift`.
- What: the libghostty backend. It owns a `ghostty_surface_t`, a layer-hosting `NSView` whose Metal layer
  libghostty attaches ("Never sets `wantsLayer`", `GhosttyHostView.swift:4`), occlusion sync, and a
  size-sync hold *counter* ("A count, not a flag: overlapping animations would otherwise unfreeze panes
  another still animates", `:41-55`).
- Memory/time: each live surface is a full ghostty surface. Ghostty spawns a renderer thread and an IO thread
  per surface (`reference/ghostty/src/Surface.zig:754-762`) plus a pty read thread for the exec backend
  (`reference/ghostty/src/termio/Exec.zig:140`), and keeps its own screen and scrollback.

**`GhosttySurfaceHandle`**: `zt/Sources/TerminalKit/GhosttySurfaceHandle.swift`.
- What: libghostty's `userdata` points at this small object, which holds the surface `weak`, so a callback
  after teardown resolves to `nil` instead of a dangling pointer. `free` is deferred behind an in-flight
  external feed (`io.detach(then: free)`).

**`TerminalGrid`, `TerminalGridPoint`, `TerminalGridMark`**: `zt/Sources/TerminalKit/TerminalGrid*.swift`;
contract in `zt/docs/architecture.md:15-22`.
- What: cell-level reads of screen and scrollback. A point "renumbers when the scrollback drops rows: it is
  good for one read". Anything kept is a mark, which "follows its cell through output and reflow and reads
  `.gone` once the scrollback drops it".
- Backed by `zt/patches/ghostty-grid-access.patch` (628 lines), which adds tracked marks and row reads to
  libghostty's C API.

**`PaneNode` / `PaneTree`**: `zt/Sources/PaneKit/PaneNode.swift`, `PaneTree.swift`, `PaneTree+Ops.swift`.
- What: `indirect enum PaneNode { case leaf(PaneID); case split(id:, axis:, ratio: Double, a:, b:) }` plus
  `focusedLeaf`. It is a `Sendable` value type with integer ids supplied by the caller, no AppKit, and no
  global state (`zt/docs/architecture.md:226`).
- Ops: `splitting`, `closing` (nil means "closed the only leaf"), `settingRatio` and `edgeSplitID`. They are
  pure recursive rebuilds, O(leaves) each; trees hold a handful of leaves.

**`PaneDiff` + `PaneSurfaceRegistry`**: `zt/Sources/PaneKit/PaneDiff.swift`, `PaneSurfaceRegistry.swift`.
- What: `paneDiff(from:to:)` gives `created/removed/retained` from two leaf-id lists. `apply(diff)` terminates
  removed leaves, makes new surfaces through an injected closure, and "touches nothing retained" (doc comment:
  "Retained leaves keep their surface across any tree change").

**`TabList`**: `zt/Sources/TabKit/TabList.swift`.
- What: `order: [TabID]` + `activeIndex`. Invariant: never empty while in use. `close` returns `false` on the
  last tab, and `activeID` traps on an emptied list with a message naming the caller's bug.

**`ControlWire` / `ControlRequest` / `ControlResponse`**: `zt/Sources/ControlProtocol/`.
- What: the wire contract compiled into both the app and the `zen` CLI. It holds `version = 1`,
  `maxLineLength = 64 * 1024`, `longestReplyWait = 300`, `defaultPaneWait = 90`, `longestPaneWait = 600` and
  `answerWait(for:_:)`, the one function both ends use for per-command deadlines (`ControlWire.swift`).
  Encoding uses `.sortedKeys`.

**`SocketListener`**: `zt/Sources/ZenTerm/Core/Control/SocketListener.swift`.
- What: bind/listen/accept for both the control and nav sockets. It binds `<prefix><pid>.bind`, then renames it
  onto the flavor path while holding an exclusive `flock` on `<prefix><flavor>.lock` (`:62-75`, `:236-245`).
  Accept runs on a `DispatchSourceRead` on a serial queue (`:264`). The peer uid is checked with
  `getpeereid` (`:276`). The socket is mode `0600` and its directory `0700`.
- Invariant: "The final name only ever exists while something listens on it". The stale sweep probes with a
  `connect`, "rather than a pid check, which pid recycling could fool" (`:30-31`).

**`ControlServer`**: `zt/Sources/ZenTerm/Core/Control/ControlServer.swift`.
- What: one blocking read loop per connection on a concurrent `userInitiated` GCD queue (`:21`, `:55-72`). It
  decodes off main, applies on main through `ControlRespond`, waits on a semaphore in 0.5 s slices, and
  checks for client hangup between slices (`:96-136`). It writes the reply from the connection thread.
- Bounds: 4096-byte read chunk, 64 KiB line cap, 30 s idle `SO_RCVTIMEO`/`SO_SNDTIMEO` (`:43-46`), listen
  backlog 8.

**`ServerFrame` / `ServerLink` / `ServerAttachment`**: `zt/Sources/ServerKit/`.
- What: the zen-server client. Frames are `u32le channel | u8 kind | u32le length | payload` with a 9-byte
  header and `maxPayload = 16 << 20` (`ServerFrame.swift`). Kinds: data, credit, close, resize, focus,
  facts, automaticInput. Channel 0 carries JSON-RPC.
- Flow control: an output chunk is credited back "once its handler returns" (`ServerAttachment.swift:7`,
  `:169`). Input written while the link is down is held up to `heldInputLimit = 1 << 20`, keeping the
  newest MiB (`:20`, `:56-59`).

**`TerminalServer` + `ServerTerminalLink`**: `zt/Sources/TerminalKit/TerminalServer.swift`, `ServerTerminalLink.swift`.
- What: the app's one connection to zen-server, plus the per-surface bridge between a server terminal and a
  libghostty surface started on the patched `external` IO backend. A served surface gets
  `scrollbackLimitBytes = 10 * 1024 * 1024` and reattaches with `attachHistory = 10_000` lines
  (`TerminalServer.swift:372-375`).

**`LayoutDocument` / `LayoutRecorder` / `LayoutSyncSlot` / `LayoutMerge`**: `zt/Sources/ZenTerm/Core/Server/`.
- What: the persisted layout (`currentSchema = 2`, `LayoutDocument.swift:7`), a debounced writer
  (`settleDelay = 1`, `longestWait = 5`, `LayoutRecorder.swift:6-8`), and optimistic-concurrency writes with
  merge on conflict (`mergeAttempts = 5`, `LayoutSyncSlot.swift:6`).

**`Log` / `LogFileSink`**: `zt/Sources/AppLog/Log.swift`, `LogFileSink.swift`.
- What: tee to `os.Logger` and a rotating file (5 MB × 2 files per build flavor). `debug` messages are
  `@autoclosure`, built only when verbose. File lines are formatted and appended on a private serial queue.

**`MainClock` / `ManualClock`**: `zt/Sources/ZenTerm/Core/Support/MainClock.swift`,
`zt/Tests/ZenTermTestSupport/ManualClock.swift`.
- What: the time seam. Product delays (title poll, debounces, toasts, recorder) schedule on an injected clock.
  Tests advance it by hand, and `sleep(for:)` models a sleeping Mac by shifting every due time.

**`SurfaceRegistry` + `LeakCheck`**: `zt/Sources/TerminalKit/SurfaceRegistry.swift` (DEBUG only),
`zt/Tests/ZenTermTestSupport/LeakCheck.swift`.
- What: a weak registry of every surface made in a debug build, and a Swift Testing trait that fails a test
  leaving a surface, shell or child process behind.

**`ShellSessionLedger` / `ShellSessionReaper`**: `zt/Sources/TerminalKit/ShellSession*.swift`; contract in
`zt/docs/architecture.md:191-196`.
- What: records every shell session the app starts and sweeps those whose leader exited (SIGTERM, 150 ms,
  SIGKILL, off main). Each leader is watched with a kqueue exit source, not polled.

**`ConfigChange`**: `zt/Sources/ZenTerm/Core/Config/ConfigChange.swift`.
- What: an `OptionSet` of 13 bits naming what moved in a config reload, so observers skip work they don't
  read. Differential tests prove the gated fan-out equals the ungated one (`zt/docs/architecture.md:983-987`).

## Principles

At a glance, ZenTerm mechanism → kitty equivalent this repo uses:

| ZenTerm | This kitty config |
|---|---|
| `TerminalSurface` seam, GhosttyKit below it | `kitty_workspaces/transports.py` `Transport` protocol (socket or in-process Boss); kitty internals isolated in `kitty_float/host.py`, `kitty_workspaces/kitty_objects.py` |
| `PaneTree` value + `PaneSurfaceRegistry` | kitty owns layout; this repo reads it (`kitty_remote/tree.py`) and serializes it (`kitty_workspaces/snapshot_writer.py`) |
| Drawers/floats as retained, detached surfaces | Drawer = separate `quick-access-terminal` kitty per group + private tmux server (`kitty_drawer/kitty_window.py`, `tmux_backend.py`); floats = re-laid-out kitty overlays (`kitty_float/host.py`) |
| Control socket + `zen` CLI | kitty remote control over `listen_on unix:/tmp/kitty` (`kitty.conf:2197`), spoken directly by `kitty_remote/client.py` instead of `kitten @` |
| zen-server (terminals outlive the app) | none in kitty; Drawers get it from tmux; ksession-rs/Workspace snapshots resume programs instead |
| `LayoutRecorder` → server document | Workspace snapshots written in-process by the watcher (ADR-0002) |
| Delegate events | kitty watchers (`kitty.conf:2282-2291`), run on kitty's main thread |

### 1. One load-bearing seam, enforced by the build and a linter, not by convention

- **Mechanism.** TerminalKit is the only target that depends on `GhosttyKit`, and it uses
  `internal import GhosttyKit`, so "no public `TerminalKit` API can expose a ghostty type"
  (`zt/docs/architecture.md:88-91`). The package graph alone cannot stop another target importing it, so two
  SwiftLint regex rules do: `ghostty_below_seam` bans `import GhosttyKit` outside TerminalKit, and
  `ghostty_names_above_seam` bans `GHOSTTY_`/`ghostty_` names in `Sources/ZenTerm`
  (`zt/.swiftlint.yml:31-43`). The rule for growing the protocol: "if only one backend can do a thing, it stays
  below the seam. The protocol grows only to hold what the chrome needs from any terminal"
  (`zt/docs/architecture.md:27-28`).
- **Evidence.** Target graph `zt/docs/architecture.md:71-86`; `zt/Package.swift` (PaneKit imports no AppKit,
  TabKit imports nothing). `SeamTests` proves the protocol is implementable without a backend
  (`zt/Tests/TerminalKitTests/SeamTests.swift:6-63`).
- **Why it is fast/lean.** Leaf modules (`PaneKit`, `TabKit`, `ControlProtocol`, `AppLog`) build and test
  without AppKit or libghostty. `zen` links only `ControlProtocol` + `AgentSetup` + swift-argument-parser
  (`zt/docs/architecture.md:85`), so the CLI starts without loading a terminal engine.
- **Cost/limit.** The protocol is wide (≈40 members). Contract notes that "are not decoration" pile up
  (`zt/docs/architecture.md:30-52`), e.g. `setFontSize` exists separately because `applyAppearance` "costs a
  write and parse per value".
- **Applies here.** This repo already has the pattern: `kitty_workspaces/transports.py` defines a `Transport`
  protocol with socket and in-process implementations, `kitty_remote/fake_kitty.py` fakes the socket, and
  kitty internals are confined to `kitty_float/host.py` / `spawn.py` (ADR-0003: "A changed shape raises
  `KittyInternalsMissing`"). What ZenTerm adds is *mechanical enforcement*. Candidate: ruff's
  `flake8-tidy-imports` banned-api (`TID251`) forbidding `kitty.*` imports outside the modules allowed to touch
  internals. Per the rules, measure the diagnostic count on the tree before adding it.

### 2. Surfaces survive restructure: value tree + diff + id-keyed registry + view reuse

- **Mechanism.** Layout is a value (`PaneTree`). A restructure computes a new tree, diffs leaf ids, and
  `PaneSurfaceRegistry.apply(diff)` terminates only removed leaves and creates only new ones.
  `PaneCanvasController.rebuildViews()` tears down container views but keeps `hostByLeaf: [PaneID:
  PanelHostView]`, so terminal hosts are *reparented*, not rebuilt
  (`zt/Sources/ZenTerm/Features/Panes/PaneCanvasController.swift:12`, `:279-300`, `:310`). Zoom only changes
  what `rebuildViews()` mounts at the root (`zt/docs/architecture.md:243-245`). A divider drag "sets the ratio
  in the tree, swaps one constraint in place".
- **Evidence.** `zt/Sources/PaneKit/PaneSurfaceRegistry.swift:22-35`; `zt/Sources/PaneKit/PaneDiff.swift`;
  tests in `zt/Tests/PaneKitTests/PaneDiffTests.swift`, `PaneSurfaceRegistryTests.swift`, `SpatialNavTests.swift`.
- **Why it is fast/lean.** No surface (threads, pty, scrollback) is ever recreated by a layout change. The
  only per-change work is O(leaves) tree rebuild and constraint swaps. Spatial nav (`nearestLeaf`,
  `zt/Sources/PaneKit/Direction.swift`) is a pure function over `[PaneID: CGRect]`, testable without a window.
- **Cost/limit.** A binary tree makes N-ary equal splits a chain of 0.5 ratios. Every op walks the whole
  tree (`contains` is O(n) and is called recursively, so close is O(n²) in the worst case), which is irrelevant
  at pane counts.
- **Applies here.** kitty owns window layout, so the registry half is not applicable. The diff half is: the
  snapshot pass already "finds which Workspaces changed by comparing every tab's shape with the last pass's"
  (`scripts/kitty_workspaces/change_tracker.py:7-9`). The Rust Picker can follow the same rule for its view
  state: keep rows and match state keyed by row index (protocol v4 already names rows "by its index in the row
  file, never by its place in the filtered view", `crates/picker/src/protocol.rs:10-11`).

### 3. Hidden means detached-but-retained and occluded: no drawing, but full memory

- **Mechanism.** Inactive tabs, inactive workspaces, closed drawers and dismissed persistent floats are
  removed from the view hierarchy but their surfaces are retained ("Inactive tabs and workspaces are detached
  but retained, so shells keep running", `zt/docs/architecture.md:398`). They are never `isHidden`: "a
  hidden view collapses to 0x0, resizing its PTY to 0 columns and crashing TUIs"
  (`zt/Sources/ZenTerm/Features/Tabs/TabController.swift:1077-1084`). Once detached, `window` is nil, so
  `syncOcclusion()` tells libghostty the surface is not visible
  (`zt/Sources/TerminalKit/GhosttyHostView.swift:145-150`: "Nothing else tells libghostty the view is hidden,
  so a covered window would keep drawing its shader at 120fps"). In ghostty's renderer thread, invisible
  means `drawFrame` returns early ("If we're invisible, we do not draw"), `renderCallback` skips
  `updateFrame`, and the thread QoS drops to `.utility`. Becoming visible rebuilds cells once
  (`reference/ghostty/src/renderer/Thread.zig:264-271`, `:306-330`, `:463`). A new surface is born
  "focused and visible" in libghostty, so ZenTerm syncs occlusion at birth
  (`zt/Sources/TerminalKit/GhosttySurface.swift:122`).
- **What stays alive, and how many.**
  - Per tab: a pane tree, up to two drawers (bottom, right), created on first open and `terminate()`d only on
    close (`TabController.swift:560-575`, `:1423-1443`), one Scratch float, and any number of float panes
    (`zt/docs/architecture.md:643-654`).
  - Per window, tool floats follow a user-chosen lifetime policy: `persist: none` terminates on dismiss,
    `dir` keeps one instance per float and re-spawns when the anchor directory changes, and `window` keeps one
    for the window (`zt/docs/config/config:324-330`,
    `zt/Sources/ZenTerm/Features/ToolFloats/ToolFloat.swift:15-19`, `ToolFloatController.swift:343-360`,
    `:470-478`).
  - There is **no cap and no eviction** of hidden surfaces. `prune` only drops floats whose spec left the
    config (`ToolFloatController.swift:366-373`).
  - "A workspace has no view … an inactive workspace costs nothing beyond an inactive tab"
    (`zt/docs/architecture.md:373-374`).
- **Why it is fast/lean.** CPU/GPU cost of hidden surfaces is near zero: no frames, low-QoS renderer thread.
  The IO thread keeps parsing output, so a reveal is one cell rebuild, not a replay. Drawers slide in "at
  their final size while the canvas resizes, so the terminal reflows once" (`zt/docs/architecture.md:569-570`),
  and size-sync holds freeze the grid during animations.
- **Cost/limit.** Memory is not reclaimed. Every hidden surface keeps renderer + IO threads, pty, screen and
  scrollback; a served one is bounded by its 10 MiB scrollback limit, a direct one by ghostty's default
  (`zt/docs/architecture.md:1567-1570`). Process-global state tied to teardown leaks when surfaces are hidden
  rather than terminated: "secure keyboard entry tied to teardown stays engaged and blocks input
  system-wide" (`zt/docs/swift-conventions.md:271-273`).
- **Applies here.** kitty has no detach primitive. [INFERENCE] kitty renders only the active tab of each OS
  window, and background windows keep parsing output, which is the same CPU profile as ZenTerm's occluded
  surfaces. The memory analogue is this repo's Drawer: a whole `quick-access-terminal` kitty process per
  Drawer group plus a private tmux server (`scripts/kitty_drawer/kitty_window.py:1-15`,
  `tmux_backend.py:1-5`). Per ADR-0003 a private kitty is "about 170 MB", so each extra Drawer group costs far
  more than a ZenTerm drawer. Borrow ZenTerm's *explicit per-float lifetime policy* (`none|dir|window`)
  instead of an implicit "keep everything": a Drawer group or float could declare whether its process
  survives dismissal, and the default should be the cheap one, as ZenTerm's is (`persist` defaults to `none`).

### 4. The control socket: line-delimited JSON, versioned, bounded, applied on main and answered off it

- **Mechanism.** `AF_UNIX` `SOCK_STREAM`, one socket per app instance, "Newline-delimited UTF-8 JSON: one
  request per line, one response per line … Responses come back in request order"
  (`zt/docs/control-protocol.md:9-21`). Each request carries `v`, `id`, `cmd`, `args` and optional `caller`.
  Unknown fields are ignored. Error codes are a closed set (`bad_request`, `unknown_command`,
  `unsupported_version`, `not_found`, `ambiguous`, `refused`, `failed`, `:87-95`). `refused` carries
  `details` saying what `force` would end, e.g. running panes (`:97-110`).
- **Threading.** Accept on a serial listener queue. Each connection gets a blocking read loop on a
  concurrent queue. Decoding happens on that thread, `DispatchQueue.main.async` applies the command, and the
  connection thread waits on a semaphore in `hangupCheck = 0.5` s slices. It writes the reply itself, "so a
  client that stops reading never stalls main" (`zt/docs/architecture.md:820-822`;
  `ControlServer.swift:96-136`). Hangup is detected as the *write side's* EOF via a one-shot kqueue
  `EVFILT_WRITE` probe, because "a read EOF and `POLLHUP` both fire on a client's `shutdown(SHUT_WR)`"
  (`ControlServer.swift:138-150`).
- **Deadlines.** `ControlWire.answerWait(for:_:)` is shared by server and CLI: 300 s by default, and the
  command's own `timeout` + 5 s for `pane.wait`/`pane.send --wait`. Hence "neither end gives up before the
  other" (`zt/docs/architecture.md:823`; `ControlWire.swift:33-52`). The `zen` client adds
  `answerMargin` on top (`zt/Sources/zen/ControlClient.swift:12-15`).
- **Versioning.** A request with `v` newer than the app gets `unsupported_version`, and the response's `v`
  names what the app speaks (`ControlRequest.swift` `decode`). `zen` refuses a response whose `v` is newer
  than its own "before its result is read" (`zt/docs/control-protocol.md:735-738`).
- **Bounds.** 64 KiB request line (overlong closes the connection), 30 s idle, 64 MiB max reply on the client
  (`ControlClient.swift:6`).
- **Evidence.** `zt/Sources/ControlProtocol/ControlWire.swift`, `ControlRequest.swift`, `UnixSocket.swift`;
  `zt/Sources/ZenTerm/Core/Control/ControlServer.swift`; `zt/Tests/ControlProtocolTests/`.
- **Why it is fast/lean.** Main does only the state change. Parsing, encoding and socket writes stay off it,
  and a slow or dead client costs one GCD thread, never the UI. `SO_NOSIGPIPE` turns a vanished peer into
  `EPIPE` instead of killing the app (`UnixSocket.swift:46-50`).
- **Cost/limit.** One blocking thread per open connection (bounded by GCD's pool). Responses are serial per
  connection, so a long `pane.wait` blocks that connection; `zen` opens one connection per command
  (`ControlClient.send`). There is no authentication beyond uid: "Any process of that user can send any
  command and claim any `caller.pane`" (`zt/docs/control-protocol.md:29-31`).
- **Applies here, compared with kitty RC.**
  - kitty frames JSON in a DCS (`ESC P @kitty-cmd … ESC \`) with a version tuple
    (`scripts/kitty_remote/client.py:1-35`). The repo's client speaks it directly to avoid a `kitten @`
    process per call.
  - [INFERENCE] kitty executes RC commands on its main thread, like ZenTerm, but has no per-command deadline
    contract, typed refusal-with-details, or hangup cancellation.
  - Better in ZenTerm: one shared module defines framing and deadlines for both ends, `refused`+`details`+
    `force` makes destructive commands safe to script, and an overlong line or idle connection is bounded.
  - Better in kitty: a rich `--match` language, and watchers run *in-process*, so there is no socket hop at
    all.
  - Concrete borrow: give `kitty_remote/client.py` a per-command timeout table shared with its callers, as
    `answerWait` is. Model every RC failure as a closed set of error kinds rather than free-text
    `RemoteControlError(error)`.

### 5. Socket ownership by lock, not by pid; identities never reused

- **Mechanism.** A build flavor's path (`control.<flavor>.sock`) belongs to whoever holds `flock` on
  `<prefix><flavor>.lock`, "held for the listener's life and dropped by the kernel on a crash". A second
  instance falls back to `control.<pid>.sock`. Binding uses a pid-named temporary and `renamex_np(...,
  RENAME_EXCL)`, so the final name exists only while something listens. `stop` unlinks only the file it bound,
  checked by device+inode (`zt/docs/architecture.md:806-816`; `SocketListener.swift:31-75`, `:236-245`).
- **Identities.** Pane tokens are minted above `HighestIssuedPaneToken.<flavor>`, so "a shell that reaches a
  relaunched app with its old `$ZEN_PANE` gets its own reattached pane or `not_found`, never another pane"
  (`zt/docs/architecture.md:816-819`; `zt/docs/control-protocol.md:123`). The same idea is enforced inside
  ghostty by `zt/patches/ghostty-surface-message-id.patch`: "a freed surface's address is reused by the next
  one, so a pointer alone would hand a closed pane's queued exit to a new pane"
  (`zt/docs/architecture.md:124-127`).
- **Why it is fast/lean.** Crash recovery is O(1): the kernel releases the lock, and the next launch reclaims
  the path without timeouts or pid scans. Stale sockets are cleaned with a cheap `connect` probe.
- **Cost/limit.** It is macOS-specific (`renamex_np`, `getpeereid`). The token high-water mark lives in
  user defaults.
- **Applies here.** `listen_on unix:/tmp/kitty` makes kitty append `-<pid>`, so every kitty leaves a
  pid-named socket and a crash leaves a stale one; session tools must probe. The Drawer already avoids this
  with abstract-namespace sockets keyed by uid (`kitty_drawer/kitty_window.py:8-12`), and the repo has a
  `flock` helper (`kitty_drawer/flock_lock.py`). The *Main kitty* concept (CONTEXT.md) is exactly ZenTerm's
  "flavor path owner". ZenTerm's lock-owns-the-path rule is a cleaner definition than any pid- or
  first-socket heuristic, because the kernel drops the lock on crash. The Lasting tab id (CONTEXT.md) is the
  analogue of a never-reused pane token.

### 6. The CLI is a thin client of the same wire types, discovered through the environment

- **Mechanism.** Every pane, drawer and float-pane shell gets `ZEN_CONTROL_SOCK` and `ZEN_PANE`
  (`zt/docs/control-protocol.md:38-48`). `zen` uses the inherited socket when it accepts a connect and sends
  `$ZEN_PANE` as `caller.pane`. Otherwise it scans `control.*.sock`, uses the only live one, and exits 3
  listing several (`zt/Sources/zen/SocketDiscovery.swift:6-24`). Commands without a target act on the caller's
  pane/tab/workspace (`zt/docs/control-protocol.md:129-133`). Exit codes are a contract: 0 ok, 1 app error, 2
  usage, 3 no instance, 4-6 wait outcomes (`:726-733`). The same `zen` binary doubles as `SSH_ASKPASS` with a
  per-login token (`:748-752`).
- **Evidence.** `zt/Sources/zen/` (`ControlClient.swift`, `SocketDiscovery.swift`, `PaneCommands.swift`); wire
  types in `zt/Sources/ControlProtocol/` imported by both app and CLI (`zt/docs/control-protocol.md:4-5`).
- **Why it is fast/lean.** One connect, one line out, one line in. No daemon, no shared state, and the binary
  links no UI or terminal code.
- **Cost/limit.** Each command is a process spawn. Fine for agents and scripts; too slow for a keypress path.
- **Applies here.** kitty sets `KITTY_LISTEN_ON` and `KITTY_WINDOW_ID` in children, which is the same
  caller-addressing design. ADR-0003/0004 show this repo's keypress paths cannot afford a process per action,
  so in-process kittens and watchers (or the direct socket client) stay preferred over a `zen`-style CLI. The
  part to copy is *shared wire types*. The Picker already does it across languages: `protocol.rs` is canonical
  and `scripts/pickers/protocol.py` "mirrors them, held to them by the fixtures in `tests/fixtures/`"
  (`crates/picker/src/protocol.rs:1-3`).

### 7. A separate terminal server makes terminals outlive the app; libghostty becomes a renderer

- **Process model.** One app process (all windows, surfaces, sockets). One `zen-server` per session, started
  by the first `hc connect` (through launchd) and holding the programs (`zt/docs/architecture.md:1283-1287`,
  `:1357-1359`). One `hc connect` child is the link. Local panes, drawers, float panes and Scratch run on the
  server; SSH host panes and tool floats run directly (`:1376-1380`). Quitting or closing the last window
  *detaches*, and closing a pane ends its terminal (`:1403-1414`). The app outlives its last window as a menu
  bar item, and the sockets keep answering (`:1421-1428`).
- **The patch that makes it possible.** `zt/patches/ghostty-external-io.patch` (636 lines) adds an
  `external` termio backend that "runs no command: the host pushes program output with
  `ghostty_surface_external_output`, and the surface's typed input, its query replies, its resizes … and its
  focus changes go to separate host callbacks on the IO thread" (`zt/docs/architecture.md:135-144`). The same
  patches are applied to the server's ghostty, "so the server's libghostty-vt and the surface's libghostty are
  the same patched ghostty" (`:104-112`).
- **Link.** The link has a reader thread and a serial write queue. Each attachment delivers events in order on
  its own queue and credits output after handling (`:1297-1299`). It reconnects with backoff and reattaches at
  the last size. Held keystrokes are capped at 1 MiB, and input for a *replaced* program is "dropped, never
  replayed into its replacement" (`:1300-1306`, `:1341-1345`). A protocol `generation` in `hello` makes a
  mismatched server fail fast (`ServerLink.swift` `helloResult`).
- **Every call has a deadline** set past the server's own for the same call, so a late reply is dropped,
  never mis-delivered (`zt/docs/architecture.md:1293-1296`; `zt/Sources/ServerKit/ServerCallDeadline.swift`).
- **Budgets, in CI.** `zt/Tests/ServerKitTests/ServerTerminalBudgetTests.swift:18-28` runs in every `swift
  test`. It requires served throughput ≤ 2.5× slower than direct, added echo ≤ 2 ms median / 5 ms p95, attach
  ≤ 0.3 s median, replay ≤ 1.25× the original bytes, idle server memory ≤ 4 MiB per terminal, and full
  scrollback ≤ 1.25× the 10 MiB limit.
- **Why it is fast/lean.** The server's memory per terminal is budgeted and enforced. Credit-based flow
  control keeps a flooding program from growing app memory without bound. A reattach paints from the
  server's own reflow at the attach size (`:1383-1389`).
- **Cost/limit.** Each served terminal's state exists twice: in the server and in the app's surface, both
  with 10 MiB scrollback (`:1567-1570`). Every keystroke pays a hop (budgeted at +2 ms median). Operating it
  needs version/skew handling: restarting a core whose executable differs by device+inode
  (`:1360-1375`), per-build sessions and launch-time sweeps of dead build sessions (`:1311-1328`).
- **Applies here.** kitty has no detachable terminals. This repo gets survival two other ways. Drawers run in
  a private tmux server (`kitty_drawer/tmux_backend.py`), which is the same process model with tmux as the
  server. Workspace snapshots *resume programs* rather than keep them (ADR-0002, Resumable program in
  CONTEXT.md). ZenTerm's rule that a replaced program never receives input typed for its predecessor applies
  directly to snapshot restore. The budget-test idea is the real borrow: the repo's measured latencies
  (ADR-0003's 16 ms first-frame budget, ADR-0004's 40-56 ms load stall) belong in a test that fails, not only
  in an ADR.

### 8. Persistence: debounced, deduplicated, versioned writes; restore before record

- **Mechanism.** The layout (windows → workspaces → tabs → pane trees, drawers, float panes, folders,
  terminal addresses) lives in the server's `zenterm` document. View state (frames, focus, sidebar, which
  drawer is open) stays in local defaults (`zt/docs/architecture.md:1475-1480`, `:1505-1511`). The recorder
  captures on main, "skips a layout equal to the last one written", and writes off main one write at a time,
  "a second after changes settle or five seconds into changes that never do" (`:1481-1483`;
  `LayoutRecorder.swift:36-66`, where each write `await`s the previous task, forming a serial chain).
- **Concurrency.** `saveDocument` writes at a named version and throws `DocumentConflict` if another writer
  moved it. On conflict, `LayoutMerge` reapplies this Mac's change since the base, up to five times
  (`:1484-1490`). A document with a newer schema is never written, and the recorder goes inert that launch
  (`LayoutRecorder.swift:20-21`, `:58-60`).
- **Restore order.** "Launch restores the layout before it records one … its first write never replaces a
  layout it has not read". A slow load opens a fresh window that the late layout replaces only if
  `isUntouched` (`:1495-1504`). A restored pane reattaches to its live terminal and keeps its token. An ended
  one closes; a lost one gets a shell in its saved folder (`:1512-1535`). Orphan terminals are adopted by
  their labels (`:1536-1555`).
- **Why it is fast/lean.** The write rate is bounded (≤1 per settle, ≥1 per 5 s under churn). An unchanged
  capture costs one `Equatable` compare. Encoding runs `@concurrent` off main
  (`zt/docs/swift-conventions.md:306-308`).
- **Cost/limit.** It depends on the server. "No document, an empty or unreadable one, or an unreachable
  server opens one fresh window" (`:1503-1504`).
- **Applies here.** ADR-0002 already uses the same shape: watcher events mark a Workspace dirty, one
  ~200 ms main-loop timer per burst, and "an unchanged Workspace gives the same text and is not written
  again" (`scripts/kitty_workspaces/snapshot_writer.py:7-9`). Worth borrowing:
  - a *max-wait* bound (ZenTerm's 5 s) so a never-settling burst (a spinner title) still persists;
  - a *schema number* in the snapshot index, with "never write a newer schema";
  - the explicit *restore-before-record* invariant for the Main kitty, so the first snapshot pass can't
    overwrite snapshots it hasn't resumed yet.

### 9. Patch the engine minimally, reproducibly, and refuse stale builds

- **Mechanism.** Seven patches in `zt/patches/` (1,891 lines total) are applied before each build and
  reversed after, so the checkout stays at its pin. A patch that no longer applies stops the build. The
  xcframework and server are stamped with their inputs (pin, patches, script), and `bin/run`, `bin/check` and
  `bin/release` "refuse one whose stamp differs" (`zt/docs/architecture.md:95-117`). Each patch exists for a
  capability the seam needs:
  - `external-io`: host-fed termio, the basis of principle 7.
  - `grid-access`: marks, row reads, selection set, search-mark under the renderer lock.
  - `program-status`: answers the OSC 7501 query and raises an action, because "Claude Code sends 7501 only to
    a terminal that answers its query". kitty 0.51.1 answers that query natively (features §16).
  - `surface-message-id`: a generation check against pointer reuse.
  - `surface-birth-overrides`: keeps command/env when the config is rebuilt for a colour scheme at birth.
  - `resize-scroll-report`: flags the first scrollbar report after a grid resize.
  - `reflow-prompt-start`: keeps a wrapped prompt's mark on its first row through reflow.

  (`zt/docs/architecture.md:118-147`.)
- **Why it is fast/lean.** Capabilities land where the data lives, inside the engine under its own locks,
  instead of being reconstructed above the seam by scraping text. Example: a `TerminalGridMark` follows reflow
  natively.
- **Cost/limit.** Each pin bump rebases seven patches. `BackendShadowSweepTests` must be re-run on a pin bump
  to re-verify the surviving keymap (`zt/docs/architecture.md:61-62`).
- **Applies here.** This repo cannot patch kitty, but it relies on kitty internals by monkey-patching
  (`kitty_float/host.py` replaces `Window.set_geometry`; ADR-0003/0004 swap `fast_data_types.spawn`). ZenTerm's
  discipline maps over: one module per internal, a loud failure naming the missing shape
  (`KittyInternalsMissing`), and a *stamp*: record the kitty version the shims were verified against and refuse
  or warn at startup when it differs, rather than discovering the drift at first use.

### 10. Main thread is the product: dedupe pushes, gate fan-out, push over poll, one clock

- **Mechanism.**
  - "Never block the main thread. No synchronous subprocess, filesystem walk, or blocking I/O on the main
    queue" (`zt/CLAUDE.md`, Swift conventions).
  - Config pushes to libghostty are synchronous write+parse on main, so they are deduped by generated text
    (`lastConfigText`) and per-surface configs are cached by text (`GhosttyApp.swift:102-122`, `:146-148`).
  - Reload broadcasts a `ConfigChange` bitset, and observers "gate on what a call chain reads"
    (`zt/docs/architecture.md:983-987`).
  - Titles update on push, with a 1.5 s poll only as a backstop (`WindowController.swift:4512`;
    `zt/docs/architecture.md:413-414`).
  - The git branch probe runs "only when the answer can have changed": the HEAD file's mtime moved
    (`:1606-1614`).
  - All spinners step on one shared main-thread timer, because a Core Animation keyframe animation "redraws
    the window far more often than its keyframes change" (`:730-733`).
  - libghostty's wakeup callback is a single `DispatchQueue.main.async { tick() }`
    (`GhosttyApp.swift:199-201`). Freeing a surface from inside `ghostty_app_tick` is deferred to the next
    turn (`zt/docs/architecture.md:189-190`).
  - `Subprocess` drains each pipe "on its own thread, never the global dispatch pool, which AppKit can
    saturate" (`:1219-1221`).
- **Why it is fast/lean.** Repeated identical work is skipped at the cheapest point (string compare before
  parse). Observers do no work for changes they can't see. The window redraws at the spinner's step rate
  however many spin.
- **Cost/limit.** Every cache and gate is a correctness risk ("Config read once, then frozen",
  `zt/docs/swift-conventions.md:245-257`). ZenTerm pays for it with differential tests
  (`ConfigFanOutDifferentialTests`).
- **Applies here.** kitty runs watchers and RC on its main thread, so the same discipline applies to every
  `scripts/*watcher*.py` and kitten:
  - dedupe before writing (the snapshot writer does);
  - gate on what changed (`change_tracker.py` already marks per Workspace);
  - prefer kitty's push events (`on_cwd_change`, `on_cmd_startstop`) over `/proc` reads, as ADR-0002 does;
  - spread long work across main-loop ticks (ADR-0004);
  - use one shared timer for any animated UI in the which-key or Sidebar kittens, rather than one per
    element.

### 11. Logging is cheap by construction, and privacy-bounded

- **Mechanism.** `Log.debug` takes an `@autoclosure` and returns before building the string unless verbose
  (`Log.swift:40-43`). All levels tee to `os.Logger` (`privacy: .public`) and to `LogFileSink.writeLine`,
  whose `@autoclosure @escaping` argument is evaluated *on the sink's serial queue*, so formatting the file
  line happens off the caller (`LogFileSink.swift:31-34`). Rotation is 5 MB × 2 files, no disk touched until
  the first write (`:18-24`). Each build flavor writes its own file, "so builds running together never
  interleave" (`zt/docs/architecture.md:149-153`). Diagnostics bundles carry no environment, config, command
  line, folder or typed input (`:152-160`), and askpass prompts are never logged
  (`zt/docs/control-protocol.md:33-34`).
- **Why it is fast/lean.** Disabled debug lines cost one locked bool read. Enabled lines cost the caller a
  string build plus an enqueue.
- **Cost/limit.** `info`/`warning`/`error` still interpolate their message on the caller. The sink opens,
  `stat`s, seeks, writes and closes the file *per line* (`LogFileSink.swift:60-75`), which is fine at
  ZenTerm's log rate but O(syscalls) per line. `Log` takes a `Mutex` per call for `isVerbose`, `fileSink` and
  the logger cache.
- **Applies here.** Kittens and watchers run inside kitty's process, so a log write on kitty's main thread is
  a frame-time cost. Copy the shape: lazily built messages (Python: pass a callable or use `logging`'s `%`
  args, which defer formatting), a verbose flag read once, and appends to a per-group file, as the Drawer
  already does (`kitty_drawer/kitty_window.py:13-14`). In the Rust picker, keep the existing `--trace=<ns>`
  opt-in (`crates/picker/src/protocol.rs:4-5`) as the only per-frame instrumentation.

### 12. Testing the seam: fakes at every boundary, injected clocks, leak checks, budgets

- **Mechanism.**
  - Seam fakes at three depths. `SpySurface` (minimal, `SeamTests.swift:6-27`). `FakeSurface` for the
    registry (`zt/Tests/PaneKitTests/PaneSurfaceRegistryTests.swift:7`). `RecordingSurface`, a shared fixture
    with `failOnStart` that fails *asynchronously*, mirroring the contract
    (`zt/Tests/ZenTermTestSupport/RecordingSurface.swift:41-58`). The factory's `makeOverride` swaps
    backends in DEBUG only.
  - Time: "No test waits on real time: never `Task.sleep`, and never a fixed delay". Product delays go through
    `MainClock`, and tests advance a `ManualClock` (`zt/docs/swift-conventions.md:347-353`).
  - Leaks: every suite is `@Suite(.leakChecked)`, which fails a test that leaves "a surface it made, a shell
    one of its surfaces started, or a process it launched"; lint enforces the trait (`:392-399`).
  - Cost ratchets: `bin/check` fails a branch that raises the count of window tests or of tests that start a
    zen-server, live surface or process (`zt/CLAUDE.md`, "Build / run / test"). Tests past a time limit fail.
  - Live backend sweeps: `BackendShadowSweepTests` walks every typeable chord against a real surface
    (`zt/docs/architecture.md:61-62`). Server tests run real `zen-server` instances, each with its own
    `HC_SESSION` under `/tmp` (`:1576-1578`).
  - Fakes for the outside world: `PowerAssertions`, `BatterySource` and `MainClock` so `KeepAwake` "is tested
    against fakes" (`:1246-1248`).
  - "Prove a new test can fail. Reinstate the bug and watch it go red" (`zt/CLAUDE.md`).
- **Why it is fast/lean.** Logic below the seam runs without windows, libghostty or processes. Expensive
  tests are counted and ratcheted down, so the suite's cost can't creep.
- **Cost/limit.** Fakes can model a path production never takes: "Recording that report unconditionally
  invents a push production never makes" (`zt/docs/swift-conventions.md:367-370`). Hence one real-window
  wiring test per control.
- **Applies here.**
  - Already present: `kitty_remote/fake_kitty.py` (a socket-level fake kitty), `kitty_workspaces/fakes.py`,
    `snapshot_fakes.py`, and pure "no I/O" domain modules (`change_tracker.py`, `snapshot_writer.py`,
    `kitty_drawer/domain.py`).
  - Gaps worth closing: a `ManualClock` seam for `change_tracker`'s burst timer and any watcher debounce; a
    leak check that fails a test leaving a kitty window, tmux session or child process; and ZenTerm's ratchet
    on how many tests start a real kitty (`kitty_remote/live_testing.py`).

### 13. Identity by id, never by object or position

- **Mechanism.**
  - "Closures capture by id, never by object" (`zt/docs/architecture.md:1582`).
  - libghostty userdata is a weak handle (`GhosttySurfaceHandle.swift:4-15`).
  - Grid positions are one-read `TerminalGridPoint`s; anything kept is a `TerminalGridMark` that reports
    `.gone` (`:15-22`).
  - Tab ids are minted per window and searched across every workspace, because "Reading the active workspace
    where a lookup belongs fails silently" (`:375-381`).
  - A control token resolves by walking windows (`ControlResponder.locate`), "not through a second registry"
    (`:866-867`).
  - Palette rows "never carry an index" because they are reused (`:1616-1617`).
- **Why it is fast/lean.** No retain cycles keep closed panes alive. No second index needs to stay coherent,
  so a lookup is one walk over a few windows.
- **Cost/limit.** A lookup is O(windows × tabs × panes). It is accepted because that product is small.
- **Applies here.**
  - kitty window and tab ids are kitty's own and change on restart, which is why CONTEXT.md defines the
    **Lasting tab id**.
  - Keep Picker replies index-into-row-file (already v4).
  - Have watchers store window ids, never `Window` objects, across events.
  - Resolve every stored address through one `ls` read, as ZenTerm's `locate` walks windows, rather than a
    side cache that can drift.

## Anti-patterns they avoid

- **Hiding terminal views with `isHidden`.** A 0x0 view resizes the PTY to zero columns and crashes TUIs.
  They detach instead (`zt/Sources/ZenTerm/Features/Tabs/TabController.swift:1077`).
- **Letting a covered or detached surface draw.** Occlusion is pushed explicitly, or a covered window "would
  keep drawing its shader at 120fps" (`zt/Sources/TerminalKit/GhosttyHostView.swift:145-150`).
- **Pid-based liveness and pointer identity.** Stale sockets are probed by `connect` because pid recycling
  could fool a pid check (`SocketListener.swift:30-31`). Surface messages carry an id because freed
  addresses are reused (`zt/patches/ghostty-surface-message-id.patch`). SSH masters are signalled only after
  checking the command line names that control path, "so a recycled pid is left alone"
  (`zt/docs/architecture.md:1076-1078`).
- **Loading the user's ghostty config.** Config comes only from generated files in `$TMPDIR`, so a user's
  `~/.config/ghostty` can't change the app's behaviour (`zt/docs/architecture.md:167-170`).
- **Unbounded buffers on untrusted input.** 64 KiB request lines, a 16 MiB frame payload cap, a 1 MiB held
  input cap and a 64 MiB reply cap (`ControlWire.swift`, `ServerFrame.swift`, `ServerAttachment.swift:20`,
  `zt/Sources/zen/ControlClient.swift:6`).
- **One side timing out before the other.** Deadlines come from one shared function on both ends
  (`ControlWire.answerWait`), and server-call deadlines are set past the server's own
  (`zt/docs/architecture.md:1293-1296`).
- **Writing unchanged state.** The layout recorder skips an equal document, and config pushes skip equal text
  (`LayoutRecorder.swift:52`, `GhosttyApp.swift:103-104`).
- **Guessed sleeps.** Process exit is a kqueue/dispatch exit source, and "A `DispatchGroup` drain reports
  done before work has started" (`zt/docs/swift-conventions.md:275-281`). Tests use `ManualClock`, never
  `Task.sleep` (`:347`).
- **Replaying input into a replacement program.** Input written for a lost program is dropped
  (`zt/docs/architecture.md:1343-1344`).
- **Per-element animation timers.** One shared spinner clock (`zt/docs/architecture.md:730-733`).
- **A file watcher on config.** "No file watcher. Hand edits apply on ⌘⇧," (`zt/docs/architecture.md:995`).
  Reload is explicit and gated by `ConfigChange`.
- **Silent no-ops.** "Every silent no-op is a toast, throttled at 3s per kind because held chords repeat"
  (`zt/docs/architecture.md:655`).

## Further reading

- `reference/zen-term/docs/architecture.md`: the whole design; read 6-52 (seam), 162-206 (backend), 224-249
  (pane tree), 398-411 (hidden surfaces), 798-872 (sockets), 1278-1578 (zen-server, persistence, restore).
- `reference/zen-term/docs/control-protocol.md`: transport, security, discovery, addressing, `zen` exit codes.
- `reference/zen-term/Sources/TerminalKit/TerminalSurface.swift`: the seam itself.
- `reference/zen-term/Sources/TerminalKit/GhosttyHostView.swift:41-160`: size-sync holds, occlusion, display
  id.
- `reference/zen-term/Sources/ZenTerm/Core/Control/ControlServer.swift` and `SocketListener.swift`: threading
  and socket ownership in ~440 lines.
- `reference/zen-term/Sources/ServerKit/ServerFrame.swift`, `ServerAttachment.swift`: framed multiplexing with
  credit.
- `reference/zen-term/Sources/ZenTerm/Core/Server/LayoutRecorder.swift`: a debounced, deduplicated, serial
  writer in 80 lines.
- `reference/zen-term/Tests/ServerKitTests/ServerTerminalBudgetTests.swift`: performance budgets enforced
  in the normal test run.
- `reference/zen-term/Tests/ZenTermTestSupport/` (`RecordingSurface.swift`, `ManualClock.swift`,
  `LeakCheck.swift`): test seams.
- `reference/zen-term/patches/ghostty-external-io.patch`: how a host-fed backend is added to ghostty's termio.
- `reference/zen-term/docs/swift-conventions.md:245-330`: config freezing, process-global state, main-thread
  isolation traps.
- `reference/ghostty/src/renderer/Thread.zig:258-330`, `:455-470`: what "occluded" actually stops in the
  renderer.
