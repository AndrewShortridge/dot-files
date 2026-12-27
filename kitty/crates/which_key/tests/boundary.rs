//! The `which_key` library stays pure: no terminal crate is reachable through its normal dependencies on the host
//! platform. Terminal code belongs to the `kitty-which-key` binary; adding a terminal crate here fails this test.

#[test]
fn no_terminal_crate_is_reachable_from_the_library() {
  crate_graph::assert_no_terminal_crate("which_key", "serde_json");
}
