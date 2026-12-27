//! The fds the float host hands a binary it started without forking kitty (`kitty_float/spawn.py`), each named in
//! its environment: the ready fd ([`READY_ENV`]), which reaches end-of-file once kitty has sized the overlay as the
//! box, and for the Which-key popup the pipe its levels arrive on.

use std::ffi::OsStr;
use std::fs::File;
use std::io;

pub use picker::protocol::READY_ENV;

/// Wait until the fd `ready` (the value of [`READY_ENV`]) names reaches end-of-file: kitty has sized the overlay as
/// the box. Whether there was one to wait on.
///
/// # Errors
///
/// A message, naming `program`, when `ready` names no fd or the fd cannot be read.
pub fn wait_for_kitty(ready: Option<&OsStr>, program: &str) -> Result<bool, String> {
  let Some(ready) = ready else {
    return Ok(false);
  };
  let mut pipe = named_fd(ready, READY_ENV, program)?;
  io::copy(&mut pipe, &mut io::sink())
    .map(|_| true)
    .map_err(|error| format!("{program} cannot wait for kitty on {READY_ENV}: {error}"))
}

/// The fd `value`, the value of the environment variable `variable`, names, opened for reading.
///
/// # Errors
///
/// A message, naming `program` and `variable`, when `value` is not an fd number or the fd cannot be opened.
pub fn named_fd(value: &OsStr, variable: &str, program: &str) -> Result<File, String> {
  let fd: u32 = value
    .to_str()
    .and_then(|fd| fd.parse().ok())
    .ok_or_else(|| format!("{program}: {variable} is not an fd: {}", value.display()))?;
  // `/dev/fd/<n>` opens the same pipe again: no unsafe adoption of a raw fd.
  File::open(format!("/dev/fd/{fd}")).map_err(|error| format!("{program} cannot open {variable} (fd {fd}): {error}"))
}

#[cfg(test)]
mod tests {
  use std::io::{Read as _, Write as _};
  use std::os::fd::AsRawFd as _;

  use super::*;

  #[test]
  fn waits_for_end_of_file_on_the_fd_kitty_names_and_not_without_one() {
    let (reader, writer) = io::pipe().expect("a pipe");
    drop(writer);
    let fd = reader.as_raw_fd().to_string();
    assert_eq!(wait_for_kitty(Some(OsStr::new(&fd)), "test"), Ok(true));
    assert_eq!(wait_for_kitty(None, "test"), Ok(false));
    assert_eq!(
      wait_for_kitty(Some(OsStr::new("stdin")), "test"),
      Err(format!("test: {READY_ENV} is not an fd: stdin"))
    );
  }

  #[test]
  fn a_named_fd_reads_what_was_written_to_its_pipe() {
    let (reader, mut writer) = io::pipe().expect("a pipe");
    writer.write_all(b"level\n").expect("the pipe takes a line");
    drop(writer);
    let fd = reader.as_raw_fd().to_string();
    let mut read = String::new();
    named_fd(OsStr::new(&fd), "PIPE", "test")
      .expect("the fd opens")
      .read_to_string(&mut read)
      .expect("the pipe reads");
    assert_eq!(read, "level\n");
  }
}
