//! The Picker's logic, with no terminal code (`tests/boundary.rs` fails the build of any terminal dependency):
//! the protocol with the launcher, matching, the open Picker's state, its layout as cells, and an open's trace.
//! The `kitty-picker` binary is a thin shell that feeds it keys and draws its lines.

pub mod layout;
pub mod matching;
pub mod protocol;
pub mod state;
#[cfg(test)]
mod test_support;
pub mod trace;
