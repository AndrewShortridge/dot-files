//! `kitty-which-key`'s trace, on only when the launcher starts it with `--trace=<ns>` (the chord traced:
//! `KITTY_PICKER_TRACE=1`), that ns its `CLOCK_MONOTONIC` stamp of asking kitty for the overlay, as `kitty-picker`
//! takes it. Traced, the binary stamps the same clock as it starts, as kitty has laid the overlay out and as its first
//! frame is written, then sends the launcher one report of them (`which_key::report::Report::Trace`) in a write of
//! its own after that frame's, so the report never delays the frame. Untraced, the binary holds no trace and so no
//! clock: no code of the trace runs and the trace reads no clock.

use std::io::{self, Write};

use kitty_picker::clock::{Clock, launcher_stamp};
use which_key::report::{Report, Stamps};

/// What the binary says when its arguments are not `[--trace=<ns>]`.
pub(crate) const USAGE: &str = "usage: kitty-which-key [--trace=<ns>]";

/// A traced binary that has started: the launcher's stamp, its own start, and the clock it stamps on.
pub(crate) struct Started<C: Clock> {
  clock: C,
  asked: u64,
  /// When the binary started.
  at: u64,
}

/// A traced binary that has found kitty ready, until its first frame is written ([`first_frame`]).
pub(crate) struct Ready<C: Clock> {
  started: Started<C>,
  ready: u64,
}

/// The binary's trace from its arguments `args`: `Some` when traced (`--trace=<ns>`), the clock `clock` makes read
/// once as it starts; `None` when untraced (no argument), `clock` never called.
///
/// # Errors
///
/// [`USAGE`] for any other arguments.
pub(crate) fn started<C: Clock>(
  mut args: impl Iterator<Item = String>,
  clock: impl FnOnce() -> C,
) -> Result<Option<Started<C>>, String> {
  let asked = match (args.next(), args.next()) {
    (None, _) => return Ok(None),
    (Some(flag), None) => launcher_stamp(&flag).ok_or(USAGE)?,
    (Some(_), Some(_)) => return Err(USAGE.to_owned()),
  };
  let mut clock = clock();
  let at = clock.now();
  Ok(Some(Started { clock, asked, at }))
}

impl<C: Clock> Started<C> {
  /// Stamp kitty having laid the overlay out.
  pub(crate) fn ready(mut self) -> Ready<C> {
    let ready = self.clock.now();
    Ready { started: self, ready }
  }
}

/// Once a frame has been written to `out`: the first, while traced, stamps it and sends the report in a write of its
/// own; every later one, and every one untraced, does nothing and reads no clock.
///
/// # Errors
///
/// What writing the report to `out` raises.
pub(crate) fn first_frame<C: Clock>(trace: &mut Option<Ready<C>>, out: &mut impl Write) -> io::Result<()> {
  let Some(Ready {
    started: Started { mut clock, asked, at },
    ready,
  }) = trace.take()
  else {
    return Ok(());
  };
  let report = Report::Trace(Stamps::since(asked, at, ready, clock.now()));
  out.write_all(report.osc().as_bytes())?;
  out.flush()
}

#[cfg(test)]
pub(crate) mod tests {
  use std::cell::Cell;
  use std::rc::Rc;

  use super::*;

  /// A clock 1 ms later at every read, from 1 ms after `ASKED`, counting its reads.
  pub(crate) struct Counting(pub(crate) Rc<Cell<u64>>);

  pub(crate) const ASKED: u64 = 5_000_000_000;

  impl Clock for Counting {
    fn now(&mut self) -> u64 {
      let reads = self.0.get() + 1;
      self.0.set(reads);
      ASKED + reads * 1_000_000
    }
  }

  fn args(args: &[&str]) -> impl Iterator<Item = String> {
    args.iter().map(|&arg| arg.to_owned()).collect::<Vec<_>>().into_iter()
  }

  #[test]
  fn untraced_no_clock_is_made_and_none_read() {
    let made = Cell::new(0);
    let trace = started(args(&[]), || {
      made.set(made.get() + 1);
      Counting(Rc::default())
    })
    .expect("no argument is untraced");
    assert!(trace.is_none());
    assert_eq!(made.get(), 0, "a clock was made untraced");
  }

  #[test]
  fn traced_the_launchers_stamp_is_read_off_the_argument_and_the_start_stamped() {
    let reads = Rc::new(Cell::new(0));
    let trace = started(args(&["--trace=5000000000"]), || Counting(Rc::clone(&reads)))
      .expect("the trace argument")
      .expect("traced");
    assert_eq!((trace.asked, trace.at, reads.get()), (ASKED, ASKED + 1_000_000, 1));
  }

  #[test]
  fn any_other_arguments_are_a_usage_error_with_no_clock_made() {
    for given in [
      &["--trace="][..],
      &["--trace=x"],
      &["--trace=-1"],
      &["5000"],
      &["--trace=1", "extra"],
    ] {
      let made = Cell::new(false);
      let result = started(args(given), || {
        made.set(true);
        Counting(Rc::default())
      });
      assert_eq!(result.err().as_deref(), Some(USAGE), "{given:?}");
      assert!(!made.get(), "{given:?}");
    }
  }
}
