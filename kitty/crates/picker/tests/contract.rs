//! The protocol contract with the launcher (`scripts/pickers/protocol.py`), through fixtures each side writes and the
//! other reads: `rows-*.json` are the Python encoder's output (`rows-v3.json` one from the old protocol,
//! `rows-traced-v4.json` one with the trace on, `rows-deleting-v4.json` one whose Picker source deletes rows),
//! `reply-*.json` this crate's, and `constants-*.json` the values both sides define. No test starts a process in the
//! other language; `scripts/tests/picker/test_protocol.py` is the other half.

use picker::layout::CHROME_LINES;
use picker::protocol::{
  ACCENT_SLOT, BORDER_SLOT, Field, MATCH_SLOT, MUTED_SLOT, ProtocolError, READY_ENV, REPLY_VAR, Reply, Row, RowFile,
  SELECTED_SLOT, Trace, VERSION, parse_row_file,
};
use serde_json::json;

const ROWS_V3: &str = include_str!("fixtures/rows-v3.json");
const ROWS_V4: &str = include_str!("fixtures/rows-v4.json");
const ROWS_TRACED: &str = include_str!("fixtures/rows-traced-v4.json");
const ROWS_DELETING: &str = include_str!("fixtures/rows-deleting-v4.json");
const REPLY_RUN: &str = include_str!("fixtures/reply-run-v4.json");
const REPLY_DELETE: &str = include_str!("fixtures/reply-delete-v4.json");
const REPLY_ERROR: &str = include_str!("fixtures/reply-error-v4.json");
const CONSTANTS: &str = include_str!("fixtures/constants-v4.json");

fn field(text: &str, search: bool) -> Field {
  Field {
    text: text.to_owned(),
    search,
  }
}

fn sample(trace: Option<Trace>) -> RowFile {
  RowFile {
    version: VERSION,
    title: "Command palette".to_owned(),
    placeholder: "Run a command…".to_owned(),
    rows: vec![
      Row {
        title: "close window".to_owned(),
        cells: vec![field("⌥x ⌃⇧w ␣ c", false), field("Windows", true)],
        footer: vec![field("Close the active window", false), field("close_window", true)],
        frecency: 5,
      },
      Row {
        title: "日本語 ✓ \"quoted\"".to_owned(),
        ..Row::default()
      },
    ],
    deletes: false,
    trace,
  }
}

#[test]
fn the_launchers_row_file_parses() {
  assert_eq!(parse_row_file(ROWS_V4), Ok(sample(None)));
}

#[test]
fn the_launchers_traced_row_file_parses_with_its_stamps() {
  let trace = Trace {
    start: 1_234_567_890_123,
    ready: 1_234_569_012_345,
    log: "/run/user/1000/kitty-picker.trace".to_owned(),
  };
  assert_eq!(parse_row_file(ROWS_TRACED), Ok(sample(Some(trace))));
}

#[test]
fn the_launchers_row_file_of_a_source_that_deletes_says_so() {
  let deleting = RowFile {
    deletes: true,
    ..sample(None)
  };
  assert_eq!(parse_row_file(ROWS_DELETING), Ok(deleting));
}

#[test]
fn a_row_file_of_another_version_names_both_versions() {
  let error = parse_row_file(ROWS_V3).unwrap_err();
  assert_eq!(error, ProtocolError::VersionMismatch { found: 3, expected: 4 });
  assert_eq!(
    error.to_string(),
    "protocol version mismatch: row file v3, kitty-picker v4"
  );
}

#[test]
fn the_run_reply_is_what_the_launcher_reads() {
  assert_eq!(Reply::Run { row: 3 }.json(), REPLY_RUN.trim_end());
}

#[test]
fn the_delete_reply_is_what_the_launcher_reads() {
  assert_eq!(Reply::Delete { row: 3 }.json(), REPLY_DELETE.trim_end());
}

#[test]
fn the_error_reply_is_what_the_launcher_reads() {
  let message = parse_row_file(ROWS_V3).unwrap_err().to_string();
  assert_eq!(Reply::Error { message }.json(), REPLY_ERROR.trim_end());
}

#[test]
fn the_shared_constants_are_the_launchers() {
  let constants: serde_json::Value = serde_json::from_str(CONSTANTS).expect("the constants fixture is JSON");
  assert_eq!(
    constants,
    json!({
      "reply_var": REPLY_VAR,
      "ready_env": READY_ENV,
      "chrome_lines": CHROME_LINES,
      "border_slot": BORDER_SLOT,
      "accent_slot": ACCENT_SLOT,
      "muted_slot": MUTED_SLOT,
      "match_slot": MATCH_SLOT,
      "selected_slot": SELECTED_SLOT,
    })
  );
}
