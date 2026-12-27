//! What `kitty-picker` and `kitty-which-key` share: the wait for kitty on the ready fd, and opening the fds the
//! float host names in their environment (`ready`).
//!
//! The clock their traces stamp on (`clock`).

pub mod clock;
pub mod ready;
