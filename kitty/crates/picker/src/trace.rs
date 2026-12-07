//! The trace of one open (`KITTY_PICKER_TRACE=1`): where the 16 ms from key press to first frame go.
//!
//! The launcher stamps `CLOCK_MONOTONIC` when its handler starts and once the rows are built ([`Trace`], in the row
//! file), and once more right before it asks kitty for the overlay (in the binary's argv, written after the row
//! file); the binary stamps on the same clock when it starts, when its first frame is written and around each
//! event that redraws. A [`Recorder`] gathers the stamps, given to it as plain nanoseconds (the clock stays in the
//! shell), and turns the open into one JSON line, which the binary appends to the trace log [`Trace::log`] names:
//!
//! ```text
//! {"title":"Command palette","rows":210,"start_ns":…,"build_us":1400,"launcher_us":2100,"spawn_us":2300,
//!  "wait_us":1800,"exec_to_frame_us":2610,"first_frame_us":7010,"keys_us":[120,95,88],"end":"run"}
//! ```
//!
//! - `build_us`: the launcher's handler start to its rows built.
//! - `launcher_us`: the launcher's handler start to its asking kitty for the overlay, the row file written: all
//!   of the launcher's work (the budget is 3 ms, warm).
//! - `spawn_us`: kitty opening the overlay and starting the binary in it, to the binary's start.
//! - `wait_us`: the binary's start to kitty having sized the overlay as the box, when kitty started the binary
//!   before laying the overlay out (`kitty_float/spawn.py`); null when it did not.
//! - `exec_to_frame_us`: the binary's start to its first frame written, the wait included (the budget is 5 ms).
//! - `first_frame_us`: the launcher's handler start to the first frame written (the budget is 16 ms from the key
//!   press, which comes a little before the handler starts).
//! - `keys_us`: for each event that redrew, from the event read to its frame written (the budget is 1 ms at 200
//!   rows and 4 ms at 5,000).
//! - `start_ns`: the handler's start on `CLOCK_MONOTONIC`, so a caller holding its own stamp of the key press can
//!   add the time before it.
//!
//! The frame times are null when the binary failed before drawing.

use serde::Serialize;

use crate::protocol::Trace;

/// How an open ended.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum End {
  /// A row was run.
  Run,
  /// Closed with nothing run (Esc, focus loss).
  Close,
  /// The terminal failed; the launcher shows why.
  Failed,
}

/// One open's stamps, in `CLOCK_MONOTONIC` nanoseconds: the launcher's, then the binary's as it runs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Recorder {
  title: String,
  rows: usize,
  stamps: Trace,
  launched: u64,
  exec: u64,
  waited: Option<u64>,
  first_frame: Option<u64>,
  event: u64,
  /// From each redrawing event read to its frame written, in microseconds.
  keys: Vec<u64>,
}

/// The trace line on the wire.
#[derive(Serialize)]
struct Line<'a> {
  title: &'a str,
  rows: usize,
  start_ns: u64,
  build_us: u64,
  launcher_us: u64,
  spawn_us: u64,
  wait_us: Option<u64>,
  exec_to_frame_us: Option<u64>,
  first_frame_us: Option<u64>,
  keys_us: &'a [u64],
  end: End,
}

/// The microseconds from `earlier` to `later`, both in nanoseconds; 0 if `later` is not later.
fn micros(earlier: u64, later: u64) -> u64 {
  later.saturating_sub(earlier) / 1_000
}

impl Recorder {
  /// The trace of an open of the Picker `title` over `rows` rows: the launcher stamped `stamps` in the row file
  /// and `launched` in the binary's argv, and the binary started at `exec`.
  #[must_use]
  pub fn new(stamps: Trace, launched: u64, exec: u64, title: &str, rows: usize) -> Self {
    Self {
      title: title.to_owned(),
      rows,
      stamps,
      launched,
      exec,
      waited: None,
      first_frame: None,
      event: exec,
      keys: Vec::new(),
    }
  }

  /// The trace log the line goes to.
  #[must_use]
  pub fn log(&self) -> &str {
    &self.stamps.log
  }

  /// kitty had sized the overlay as the box at `now`, the binary having waited for it.
  pub fn waited(&mut self, now: u64) {
    self.waited = Some(now);
  }

  /// The first frame was written at `now`; later calls change nothing.
  pub fn first_frame(&mut self, now: u64) {
    self.first_frame.get_or_insert(now);
  }

  /// An event (a key, a click) was read at `now`.
  pub fn event(&mut self, now: u64) {
    self.event = now;
  }

  /// The frame for the last event read was written at `now`.
  pub fn frame(&mut self, now: u64) {
    self.keys.push(micros(self.event, now));
  }

  /// The open as one line of JSON, newline included, the open having ended with `end`.
  #[must_use]
  pub fn line(&self, end: End) -> String {
    let Trace { start, ready, .. } = self.stamps;
    let line = Line {
      title: &self.title,
      rows: self.rows,
      start_ns: start,
      build_us: micros(start, ready),
      launcher_us: micros(start, self.launched),
      spawn_us: micros(self.launched, self.exec),
      wait_us: self.waited.map(|waited| micros(self.exec, waited)),
      exec_to_frame_us: self.first_frame.map(|frame| micros(self.exec, frame)),
      first_frame_us: self.first_frame.map(|frame| micros(start, frame)),
      keys_us: &self.keys,
      end,
    };
    let json = serde_json::to_string(&line).unwrap_or_else(|error| unreachable!("a trace line serialises: {error}"));
    json + "\n"
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  const MS: u64 = 1_000_000;

  fn recorder() -> Recorder {
    let stamps = Trace {
      start: 1_000 * MS,
      ready: 1_002 * MS,
      log: "/run/user/1000/kitty-picker.trace".to_owned(),
    };
    Recorder::new(stamps, 1_003 * MS, 1_006 * MS, "Command palette", 210)
  }

  #[test]
  fn a_traced_open_is_one_line_of_its_times_in_microseconds() {
    let mut recorder = recorder();
    recorder.waited(1_006 * MS + 800_000);
    recorder.first_frame(1_007 * MS + 500_000);
    recorder.event(1_100 * MS);
    recorder.frame(1_100 * MS + 120_400);
    recorder.event(1_200 * MS);
    recorder.frame(1_200 * MS + 95_999);
    assert_eq!(
      recorder.line(End::Run),
      concat!(
        r#"{"title":"Command palette","rows":210,"start_ns":1000000000,"build_us":2000,"launcher_us":3000,"#,
        r#""spawn_us":3000,"wait_us":800,"exec_to_frame_us":1500,"first_frame_us":7500,"keys_us":[120,95],"#,
        r#""end":"run"}"#,
        "\n"
      )
    );
  }

  #[test]
  fn only_the_first_frame_counts_as_the_first() {
    let mut recorder = recorder();
    recorder.first_frame(1_007 * MS);
    recorder.first_frame(1_009 * MS);
    assert!(recorder.line(End::Close).contains(r#""first_frame_us":7000,"#));
  }

  #[test]
  fn an_open_that_failed_before_drawing_has_no_frame_times() {
    let line = recorder().line(End::Failed);
    assert!(
      line.ends_with(concat!(
        r#""wait_us":null,"exec_to_frame_us":null,"first_frame_us":null,"keys_us":[],"end":"failed"}"#,
        "\n"
      )),
      "{line}"
    );
  }

  #[test]
  fn a_clock_running_backwards_reads_as_zero_not_as_a_wrapped_time() {
    let stamps = Trace {
      start: 5 * MS,
      ready: 4 * MS,
      log: String::new(),
    };
    let line = Recorder::new(stamps, 2 * MS, MS, "x", 0).line(End::Close);
    assert!(line.contains(r#""build_us":0,"launcher_us":0,"spawn_us":0,"#), "{line}");
  }
}
