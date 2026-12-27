//! The clock both binaries stamp their traces on: `CLOCK_MONOTONIC`, the clock the launchers stamp on inside kitty
//! (Python's `time.monotonic_ns`). It is one system-wide clock, ns since an unspecified point at boot and never
//! adjusted, so stamps of the launcher and of a binary compare directly. Also the launcher's stamp both binaries are
//! started with while traced ([`launcher_stamp`]).

use rustix::time::{ClockId, clock_gettime};

/// A clock read in ns: [`Monotonic`], or a test's fake.
pub trait Clock {
  /// Now, in ns.
  fn now(&mut self) -> u64;
}

/// `CLOCK_MONOTONIC`, read on each [`Clock::now`].
#[derive(Debug, Clone, Copy)]
pub struct Monotonic;

impl Clock for Monotonic {
  fn now(&mut self) -> u64 {
    monotonic_ns()
  }
}

/// Now on `CLOCK_MONOTONIC`, in ns.
#[must_use]
pub fn monotonic_ns() -> u64 {
  let time = clock_gettime(ClockId::Monotonic);
  // CLOCK_MONOTONIC counts up from boot: never negative, and its nanoseconds are below a second.
  let seconds = u64::try_from(time.tv_sec).unwrap_or_default();
  let nanoseconds = u64::try_from(time.tv_nsec).unwrap_or_default();
  seconds * 1_000_000_000 + nanoseconds
}

/// The launcher's `CLOCK_MONOTONIC` stamp of asking kitty for the overlay, from the argument `--trace=<ns>` both
/// binaries are started with while traced; `None` for any other argument.
#[must_use]
pub fn launcher_stamp(argument: &str) -> Option<u64> {
  argument.strip_prefix("--trace=")?.parse().ok()
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn the_launchers_stamp_is_read_off_trace_ns_and_nothing_else() {
    assert_eq!(launcher_stamp("--trace=5000000000"), Some(5_000_000_000));
    for argument in ["--trace=", "--trace=x", "--trace=-1", "--trace", "5000"] {
      assert_eq!(launcher_stamp(argument), None, "{argument}");
    }
  }
}
