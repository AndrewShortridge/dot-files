//! Protocol v4 between the launcher inside kitty and `kitty-picker`. These types are canonical; the launcher's
//! `scripts/pickers/protocol.py` mirrors them, held to them by the fixtures in `tests/fixtures/`.
//!
//! - The launcher writes a [`RowFile`] as UTF-8 JSON and passes its path as the binary's last argument, after
//!   `--trace=<ns>` while the trace is on (the row file then carries the launcher's [`Trace`]; `crate::trace`).
//! - The binary answers with [`Reply`]s, each written to its terminal as [`Reply::osc`]: a kitty user var named
//!   [`REPLY_VAR`] whose value is the reply's JSON. Any number of [`Reply::Delete`]s (only when the row file
//!   [`RowFile::deletes`]) come first, then at most one [`Reply::Run`] or [`Reply::Error`]; exiting without one means
//!   nothing runs.
//! - A [`Reply::Run`] or [`Reply::Delete`] names a row by its index in the row file, never by its place in the
//!   filtered view: the Picker source decides what running or deleting that row means.

use std::fmt;

use base64::Engine as _;
use base64::engine::general_purpose::STANDARD;
use serde::{Deserialize, Serialize};

/// The protocol version both sides speak; a row file or reply with another one is refused, naming both.
pub const VERSION: u32 = 4;

/// The kitty user var the reply is sent in.
pub const REPLY_VAR: &str = "kitty_picker";

/// The environment variable naming the fd kitty closes once the overlay is the box's size: the float host sets it
/// when it starts the binary without forking kitty, before kitty lays the overlay out (`kitty_float/spawn.py`).
pub const READY_ENV: &str = "KITTY_FLOAT_READY_FD";

/// The palette slots `kitty-picker` draws the Picker's look in, one per colour that is not the overlay's default
/// foreground or background. The launcher sets each for the overlay alone (`launch --color colorN=…`,
/// `pickers/theme.py`), so only `kitty-picker` ever draws with them.
///
/// The frame and the divider.
pub const BORDER_SLOT: u8 = 232;
/// The prompt and the selected row's marker.
pub const ACCENT_SLOT: u8 = 233;
/// Cells, the footer, the placeholder, the match count and "No matches".
pub const MUTED_SLOT: u8 = 234;
/// Characters the query matched.
pub const MATCH_SLOT: u8 = 235;
/// The selected row's background.
pub const SELECTED_SLOT: u8 = 236;

/// One piece of text on a row, and whether the query matches it.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct Field {
  pub text: String,
  /// Whether the query matches this field (and its matches are highlighted); a field that is only shown is not.
  #[serde(default)]
  pub search: bool,
}

/// One row the Picker lists.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize, Serialize)]
pub struct Row {
  /// What the row shows on its left, and the first field the query matches.
  pub title: String,
  /// The muted cells on the row's right, left to right (for a Command: its keys, then its category). They stay
  /// whole while the title is cut.
  #[serde(default)]
  pub cells: Vec<Field>,
  /// The muted footer line shown while this row is selected, left to right (for a Command: its help, then its
  /// action). The last field stays whole while the ones before it are cut.
  #[serde(default)]
  pub footer: Vec<Field>,
  /// How frecent the row is: 0 when it was never run, higher when more frecent. Only breaks ties between equal
  /// match scores; the launcher orders the rows for an empty query itself.
  #[serde(default)]
  pub frecency: u32,
}

/// Everything the launcher hands the binary for one open.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct RowFile {
  pub version: u32,
  /// The Picker's name (for example `Command palette`).
  pub title: String,
  /// The muted hint on the input line while the query is empty (for example `Run a command…`).
  #[serde(default)]
  pub placeholder: String,
  pub rows: Vec<Row>,
  /// Whether the Picker source deletes rows: only then does `ctrl+d` ask to delete one and send [`Reply::Delete`].
  #[serde(default)]
  pub deletes: bool,
  /// The launcher's stamps when the trace is on (`KITTY_PICKER_TRACE=1`); absent, and not written, when it is off.
  /// Optional both ways, so it needs no new protocol version.
  #[serde(default, skip_serializing_if = "Option::is_none")]
  pub trace: Option<Trace>,
}

/// The launcher's part of one open's trace: its `CLOCK_MONOTONIC` stamps in nanoseconds, the clock the binary
/// stamps on too, and the trace log the binary appends the open's line to (`crate::trace`).
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct Trace {
  /// When the launcher's handler started: the earliest moment of the open the launcher can see.
  pub start: u64,
  /// When the rows were built, right before the row file was written.
  pub ready: u64,
  /// The trace log, under `$XDG_RUNTIME_DIR`; the binary's stderr goes there too while it is traced.
  pub log: String,
}

/// The one field read before the rest, so a row file from another version is named as such even when the rest of
/// it no longer parses.
#[derive(Deserialize)]
struct Header {
  version: u32,
}

/// Why a row file was refused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ProtocolError {
  /// The row file speaks another protocol version than this binary.
  VersionMismatch { found: u32, expected: u32 },
  /// The row file is not a row file of this version; the message says what is wrong with it.
  Malformed(String),
}

impl fmt::Display for ProtocolError {
  fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
    match self {
      Self::VersionMismatch { found, expected } => {
        write!(
          f,
          "protocol version mismatch: row file v{found}, kitty-picker v{expected}"
        )
      }
      Self::Malformed(reason) => write!(f, "malformed row file: {reason}"),
    }
  }
}

impl std::error::Error for ProtocolError {}

/// The row file in `text`.
///
/// # Errors
///
/// [`ProtocolError::VersionMismatch`] when it has another version than [`VERSION`], [`ProtocolError::Malformed`]
/// when it is not a row file.
pub fn parse_row_file(text: &str) -> Result<RowFile, ProtocolError> {
  let header: Header = serde_json::from_str(text)?;
  if header.version != VERSION {
    return Err(ProtocolError::VersionMismatch {
      found: header.version,
      expected: VERSION,
    });
  }
  Ok(serde_json::from_str(text)?)
}

impl From<serde_json::Error> for ProtocolError {
  fn from(error: serde_json::Error) -> Self {
    Self::Malformed(error.to_string())
  }
}

/// What the binary tells the launcher when it exits.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Reply {
  /// Run row `row` of the row file.
  Run { row: usize },
  /// Delete row `row` of the row file; the Picker stays open unless it was the last row.
  Delete { row: usize },
  /// The binary could not show the Picker; the launcher shows `message` in kitty's error window.
  Error { message: String },
}

/// A reply on the wire: `{"version":4,"run":3}`, `{"version":4,"delete":3}` or `{"version":4,"error":"…"}`.
#[derive(Serialize)]
struct Wire<'a> {
  version: u32,
  #[serde(skip_serializing_if = "Option::is_none")]
  run: Option<usize>,
  #[serde(skip_serializing_if = "Option::is_none")]
  delete: Option<usize>,
  #[serde(skip_serializing_if = "Option::is_none")]
  error: Option<&'a str>,
}

impl Reply {
  /// The reply as the launcher reads it: one line of JSON.
  #[must_use]
  pub fn json(&self) -> String {
    let (run, delete, error) = match self {
      Self::Run { row } => (Some(*row), None, None),
      Self::Delete { row } => (None, Some(*row), None),
      Self::Error { message } => (None, None, Some(message.as_str())),
    };
    let wire = Wire {
      version: VERSION,
      run,
      delete,
      error,
    };
    serde_json::to_string(&wire).unwrap_or_else(|error| unreachable!("a reply always serialises: {error}"))
  }

  /// The escape that sends the reply to kitty: `OSC 1337 SetUserVar`, its value base64 as kitty requires.
  #[must_use]
  pub fn osc(&self) -> String {
    format!("\x1b]1337;SetUserVar={REPLY_VAR}={}\x07", STANDARD.encode(self.json()))
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn a_header_that_does_not_parse_is_malformed() {
    assert!(matches!(parse_row_file("[]"), Err(ProtocolError::Malformed(_))));
    assert!(matches!(
      parse_row_file(r#"{"version":"1"}"#),
      Err(ProtocolError::Malformed(_))
    ));
  }

  #[test]
  fn a_row_file_missing_its_rows_is_malformed() {
    let error = parse_row_file(&format!(r#"{{"version":{VERSION},"title":"x"}}"#)).unwrap_err();
    assert!(
      error
        .to_string()
        .starts_with("malformed row file: missing field `rows`"),
      "{error}"
    );
  }

  #[test]
  fn the_osc_carries_the_json_in_base64() {
    let osc = Reply::Run { row: 3 }.osc();
    let encoded = osc
      .strip_prefix("\x1b]1337;SetUserVar=kitty_picker=")
      .and_then(|rest| rest.strip_suffix('\x07'));
    let decoded = STANDARD
      .decode(encoded.expect("an OSC 1337 SetUserVar"))
      .expect("base64");
    assert_eq!(decoded, format!(r#"{{"version":{VERSION},"run":3}}"#).as_bytes());
  }
}
