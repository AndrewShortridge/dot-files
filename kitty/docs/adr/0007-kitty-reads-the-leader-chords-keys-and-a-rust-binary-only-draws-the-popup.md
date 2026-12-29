# kitty reads the Leader chord's keys, and a Rust binary only draws the which-key popup

> Partly superseded, accepted 2026-12-29 (proposed 2026-12-28): the 100 ms wait before the popup by [ADR-0009](0009-the-which-key-popup-opens-on-the-turn-after-the-press.md), and the first consequence (a leaf run while the popup shows would run against its overlay) by [ADR-0008](0008-a-closing-float-hands-its-window-back-at-once.md).

The Leader chord ran in a Python kitten in an overlay that read every key from its pty. A chord typed at once had its action running 179 ms after the press, and the popup's first frame came at 236 ms; 130 ms of each was the kitten starting (medians of 30 runs, 2026-12-21, `.scratch/which-key-rust/PRD.md`). The port first drafted swapped the kitten for a Rust binary that still read the keys. Instead, kitty reads them. `ctrl+space` runs a no-UI launcher in kitty's process, which pushes a keyboard mode built from the Chord spec's trie; kitty's own key dispatch then matches each key and hands it to the launcher, which runs the leaf against the Target window. A Rust binary starts only when 100 ms pass with the mode still active and no key pressed: it draws the popup and reads no key. A chord typed fast starts no process and opens no window, and the Target window keeps focus. Navigation and the 100 ms timing stay in kitty's process; the Rust side holds layout, box sizing and drawing.

This is Ghostty's split (`reference/ghostty` at `67dd25c`). Its Surface owns the pending key sequence and the stack of key tables and does one lookup per key (`src/Surface.zig:3027-3072`). The view is told with a small message (`key_sequence`, `src/apprt/action.zig:848-864`) and never reads a key (`src/apprt/gtk/class/key_state_overlay.zig`). It was chosen for how the cost grows with features. With the binary reading keys, every press pays for a window, a process and whatever kitty state the popup might show, shown or not. With kitty reading them, a press pays for one push of a mode, and the rest is paid only when the popup shows.

What it relies on in kitty 0.51.1:

- `Mappings._push_keyboard_mode` takes a `KeyboardMode` object, so the mode needs no `kitty.conf` lines (`kitty/keys.py`).
- `Mappings.dispatch_possible_special_key` matches a key against the top mode before any window sees it, and runs the match through `combine` (`kitty/keys.py`).
- A no-UI kitten's handler runs inside the key's own dispatch (`Boss.run_kitten_with_metadata`, `kitty/boss.py`), so no key arrives between `ctrl+space` and the mode.

Modal maps are a documented kitty feature (`map --new-mode`), but these names are internals. A changed shape raises `KittyInternalsMissing` naming it, as the float host does for every internal it relies on.

Decided before it was run; step 1 of the PRD's build order has now run it (2026-12-22, `scripts/tests/float/bench_which_key_latency.py`, 30 rounds, kitty 0.51.1, private kitty of 182-199 MB, Ryzen 7 4800H, Wayland). A fast chord (`ctrl+shift+space z` on the launcher's temporary map then, `ctrl+space` since the flip; both keys handed to kitty's own key dispatch at once) has its action running a median 4.55 ms after the press (p10 3.80, p90 6.05), against 176.03 ms for the Python kitten in the same session (the estimate had been about 5 ms). No key arrives between the press and the mode (issue 01's live test). With step 2 built, and before the flip deleted the Python kitten, the same bench on the same machine measured both paths again in three sessions of 30 rounds (issue 30, 2026-12-23; the conditions and every figure are in the PRD's after table): a fast chord has its action running a median 5.0-5.8 ms after the press, against 182-201 ms for the Python kitten in the same sessions, and the popup's first frame is written 5.4-5.6 ms after the 100 ms wait ends (budget 16 ms, met), 108 ms after the press against 239-258 ms. One estimate was wrong: each key costs kitty's main thread a median 1.91-2.75 ms, not the 0.3-0.5 ms the PRD expected, about half of it kitty compiling the kitten's file afresh on every call (the after table has the rest of what it is made of). The 1 ms budget is missed, unchanged; the decision on it is the human's, open in issue 11. Still an estimate, because that design was never built: a binary that read the keys would run a fast chord in roughly 10-25 ms and draw the popup near 105 ms after the press. Against the measured 5-6 ms and 108 ms, the gain over the other port is small on the clock; the case rests on the growth argument above.

## Considered Options

- **A Rust binary that reads the keys** (the PRD's first draft): it removes the 130 ms start too. But it costs a window and a process per chord, the Target window's program loses and regains focus on every chord, kitty's key matching has to be reproduced in Rust and held to a fixture of kitty's key names, and keys typed before the binary is ready reach its pty in legacy encoding.
- **The no-fork launch (ADR-0003) on the Python kitten:** measured at −3 ms to the action and +7 ms to the first frame, both inside the noise (same PRD).
- **`map ctrl+space>…` lines in `kitty.conf`:** kitty's native sequences are as fast, but a `map` cannot make `ctrl+space` both an action and a prefix, so nothing could start the popup's timer (`.scratch/archive/which-key-kitten/PRD.md`).

## Consequences

- While the popup shows, its overlay is kitty's active window, so a leaf that kitty ran straight from the mode would run against the overlay. Every key of the chord therefore goes through the launcher, which runs a leaf against the Target window; there is no second path where kitty runs a leaf itself.
- kitty has to tell the binary about each level change, since the binary reads no key.
- The first draft's Rust key resolution, the press stamp handed to the binary, and the counts read on every press are not needed. The counts are read only when the popup shows.
- A missing or outdated binary costs the popup, not the chords.
