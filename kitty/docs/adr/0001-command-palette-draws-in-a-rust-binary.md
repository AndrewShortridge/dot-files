# The Command palette draws in a Rust binary, fed by a launcher inside kitty

The Command palette replaces kitty's built-in one, so its Command table needs kitty's action registry and live keymap, which only exist inside the kitty process. A Python no-UI launcher builds that table in kitty's process and opens a floating overlay. A separate Rust binary in that overlay reads keys, filters and draws. Rust was chosen over a kitty Python kitten because startup dominates the palette's latency. Medians measured on this machine: about 2 ms for a native binary, 12 ms for plain `python3 -I -S`, 31 ms for kitty's Go `kitten`, and 84 ms for a kitty Python kitten that only imports the TUI (about 150 ms with its event loop, per `kittens/which_key_timing.py`). Rust also gives Helix's `nucleo` matcher. The cost is a second language and a build step in a Python config repo.

## Considered Options

- **kitty Python kitten** (what which-key uses): reuses kitty's TUI loop, but about 150 ms before the first frame.
- **Plain python3 script without kitty imports**: about 12 ms, but needs a hand-written key parser and depends on a `python3` outside kitty.
- **Resident overlay that is shown and hidden**: rejected because kitty cannot hide an overlay window.
