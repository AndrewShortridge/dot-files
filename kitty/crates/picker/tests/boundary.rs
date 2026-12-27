//! The `picker` library stays pure: no terminal crate is reachable through its normal dependencies on the host
//! platform. Terminal code belongs to the `kitty-picker` binary; adding a terminal crate here fails this test.

use crate_graph::{assert_no_terminal_crate, metadata, normal_closure, terminal_crates};

#[test]
fn no_terminal_crate_is_reachable_from_the_library() {
  assert_no_terminal_crate("picker", "nucleo-matcher");
}

#[test]
fn the_check_sees_the_binarys_terminal_crate() {
  let reached = normal_closure(&metadata(), "kitty_picker");
  assert_eq!(terminal_crates(&reached), ["crossterm"]);
}
