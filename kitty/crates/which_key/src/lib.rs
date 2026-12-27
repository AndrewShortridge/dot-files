//! The Which-key popup's logic, with no terminal code (`tests/boundary.rs` fails the build of any terminal
//! dependency): the level message the launcher sends over the pipe, what the popup tells the float host, and the
//! framed box as cells. The `kitty-which-key` binary is a thin shell that feeds it levels and draws its lines.

pub mod float;
pub mod layout;
pub mod level;
pub mod report;
mod text;
