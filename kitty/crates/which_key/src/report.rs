//! What the binary reports to the launcher. The pipe runs one way, so the binary reports through a kitty user var on
//! its terminal, [`REPORT_VAR`], as the Picker's binary replies: one line of JSON with the binary's [`VERSION`] first,
//! then one of two kinds ([`Report`]):
//!
//! - a level it refused, why in its words: `{"version":1,"error":"…"}`;
//! - started traced (`--trace=<ns>`, the launcher's `CLOCK_MONOTONIC` stamp of asking kitty for the overlay), its
//!   stamps once its first frame is written, so the chord's one trace line (`scripts/leader_chord/trace.py`) carries
//!   them beside the launcher's: `{"version":1,"trace":{…}}`.
//!
//! The launcher reads the version before anything else (`leader_chord.level.read_report`), so a binary of another
//! version is named as such whatever else its report holds.

use serde::Serialize;

use crate::float::set_user_var;
use crate::level::{LevelError, VERSION};

/// The kitty user var the binary reports in: a level it refused, or its trace stamps. Beside the float host's box
/// size request, the one other user var it sets; the launcher hears it from the popup's overlay.
pub const REPORT_VAR: &str = "kitty_which_key";

/// The binary's trace stamps, each in µs after the launcher's stamp on its command line, on the same clock.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Stamps {
  /// The binary started: its arguments read.
  pub started_us: u64,
  /// kitty had laid the overlay out: the ready fd at end-of-file.
  pub ready_us: u64,
  /// The first frame written to the terminal.
  pub first_frame_us: u64,
}

impl Stamps {
  /// The stamps of a binary the launcher stamped at `asked`, which started at `started`, found kitty ready at `ready`
  /// and wrote its first frame at `first_frame`, all ns on `CLOCK_MONOTONIC`. A stamp before `asked`, which one clock
  /// never gives, counts as `asked`.
  #[must_use]
  pub fn since(asked: u64, started: u64, ready: u64, first_frame: u64) -> Self {
    let micros = |at: u64| at.saturating_sub(asked) / 1_000;
    Self {
      started_us: micros(started),
      ready_us: micros(ready),
      first_frame_us: micros(first_frame),
    }
  }
}

/// What the binary reports to the launcher in [`REPORT_VAR`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Report<'a> {
  /// It refused a level: why, in its words. The launcher ends the chord, failed, with kitty's error window saying
  /// why.
  Refused(&'a LevelError),
  /// Traced, its stamps, once its first frame is written.
  Trace(Stamps),
}

/// A report on the wire: the binary's version first, then its one kind.
#[derive(Serialize)]
struct Wire {
  version: u32,
  #[serde(skip_serializing_if = "Option::is_none")]
  error: Option<String>,
  #[serde(skip_serializing_if = "Option::is_none")]
  trace: Option<Stamps>,
}

impl Report<'_> {
  /// The report as the launcher reads it: one line of JSON, the binary's [`VERSION`] first.
  #[must_use]
  pub fn json(&self) -> String {
    let (error, trace) = match self {
      Self::Refused(refused) => (Some(refused.to_string()), None),
      Self::Trace(stamps) => (None, Some(*stamps)),
    };
    let wire = Wire {
      version: VERSION,
      error,
      trace,
    };
    serde_json::to_string(&wire).unwrap_or_else(|error| unreachable!("a report always serialises: {error}"))
  }

  /// The escape that sends the report to the launcher: [`REPORT_VAR`] set to [`Self::json`].
  #[must_use]
  pub fn osc(&self) -> String {
    set_user_var(REPORT_VAR, &self.json())
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  use base64::Engine as _;
  use base64::engine::general_purpose::STANDARD;

  #[test]
  fn each_stamp_is_whole_microseconds_after_the_launchers_and_none_before_it() {
    let asked = 81_234_567_890_123;
    assert_eq!(
      Stamps::since(asked, asked + 1_800_999, asked + 20_900_000, asked + 22_700_001),
      Stamps {
        started_us: 1_800,
        ready_us: 20_900,
        first_frame_us: 22_700
      }
    );
    assert_eq!(Stamps::since(asked, asked - 1, asked, asked).started_us, 0);
  }

  #[test]
  fn each_report_is_set_in_the_report_var_as_json_the_binarys_version_first() {
    let refused = LevelError::Malformed("missing field `title` at line 1 column 13".to_owned());
    let stamps = Stamps {
      started_us: 1,
      ready_us: 2,
      first_frame_us: 3,
    };
    for (report, json) in [
      (
        Report::Refused(&refused),
        format!(r#"{{"version":{VERSION},"error":"malformed level: missing field `title` at line 1 column 13"}}"#),
      ),
      (
        Report::Trace(stamps),
        format!(r#"{{"version":{VERSION},"trace":{{"started_us":1,"ready_us":2,"first_frame_us":3}}}}"#),
      ),
    ] {
      assert_eq!(report.json(), json);
      let osc = report.osc();
      let value = osc
        .strip_prefix(&format!("\x1b]1337;SetUserVar={REPORT_VAR}="))
        .and_then(|rest| rest.strip_suffix('\x07'))
        .expect("one SetUserVar");
      assert_eq!(STANDARD.decode(value).expect("base64"), json.into_bytes(), "{report:?}");
    }
  }
}
