//! The level message v1 between the launcher inside kitty and `kitty-which-key`. These types are canonical; the
//! launcher's `scripts/leader_chord/level.py` mirrors them, held to them by the fixtures in `tests/fixtures/`.
//!
//! The launcher writes each level to show as one line of UTF-8 JSON on the pipe the float host hands the binary
//! (the fd [`PIPE_ENV`] names), open for the popup's life; closing its end is the close. A level carries its title
//! and its sections of rows, keys already in display form: the binary knows nothing of tries or key names.
//!
//! The pipe runs one way, so a level the binary refuses is reported back through a kitty user var on its terminal
//! (`crate::report::Report::Refused`).

use std::fmt;

use serde::Deserialize;

/// The message version both sides speak; a level with another one is refused, naming both.
pub const VERSION: u32 = 1;

/// The environment variable naming the fd the launcher's levels arrive on: the float host sets it, beside the ready
/// fd, when it starts the binary without forking kitty (`kitty_float/spawn.py`).
pub const PIPE_ENV: &str = "KITTY_FLOAT_PIPE_FD";

/// One level of the Leader chord to show.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Level {
  pub version: u32,
  /// `which-key`, then the keys pressed so far.
  pub title: String,
  /// In the Chord spec's order.
  pub sections: Vec<Section>,
}

/// Rows the Chord spec puts in one section.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Section {
  /// None for rows declared without a section.
  pub header: Option<String>,
  pub rows: Vec<Row>,
}

/// One key of the level.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Row {
  /// In display form (`|`, `?`, `H`), without the `+` a group row shows.
  pub key: String,
  /// What the key runs, or a group row's group label.
  pub desc: String,
  /// Whether the key leads into a prefix rather than running an action.
  pub group: bool,
}

/// The one field read before the rest, so a level from another version is named as such even when the rest of it
/// no longer parses.
#[derive(Deserialize)]
struct Header {
  version: u32,
}

/// Why a level was refused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LevelError {
  /// The level speaks another message version than this binary.
  VersionMismatch { found: u32, expected: u32 },
  /// The line is not a level of this version; the message says what is wrong with it.
  Malformed(String),
}

impl fmt::Display for LevelError {
  fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
    match self {
      Self::VersionMismatch { found, expected } => {
        write!(
          f,
          "level message version mismatch: level v{found}, kitty-which-key v{expected}"
        )
      }
      Self::Malformed(reason) => write!(f, "malformed level: {reason}"),
    }
  }
}

impl std::error::Error for LevelError {}

impl From<serde_json::Error> for LevelError {
  fn from(error: serde_json::Error) -> Self {
    Self::Malformed(error.to_string())
  }
}

/// The level in the line `text`.
///
/// # Errors
///
/// [`LevelError::VersionMismatch`] when it has another version than [`VERSION`], read before anything else, so
/// whatever its other fields hold; [`LevelError::Malformed`] when it is not a level, saying what is wrong, also when
/// it is not JSON at all, whatever version it starts with: the launcher writes whole lines of JSON.
pub fn parse_level(text: &str) -> Result<Level, LevelError> {
  let header: Header = serde_json::from_str(text)?;
  if header.version != VERSION {
    return Err(LevelError::VersionMismatch {
      found: header.version,
      expected: VERSION,
    });
  }
  Ok(serde_json::from_str(text)?)
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn another_version_is_refused_naming_both_even_when_the_rest_no_longer_parses() {
    let other = VERSION + 1;
    for line in [
      format!(r#"{{"version":{other},"title":7}}"#),
      format!(r#"{{"title":7,"version":{other}}}"#),
      format!(r#"{{"version":{other},"sections":"none","unknown":[]}}"#),
    ] {
      assert_eq!(
        parse_level(&line),
        Err(LevelError::VersionMismatch {
          found: other,
          expected: VERSION
        }),
        "{line}"
      );
    }
    let refused = LevelError::VersionMismatch {
      found: other,
      expected: VERSION,
    };
    assert_eq!(
      refused.to_string(),
      format!("level message version mismatch: level v{other}, kitty-which-key v{VERSION}")
    );
  }

  #[test]
  fn a_line_that_is_no_level_of_this_version_is_malformed_saying_what_is_wrong() {
    let (this, other) = (VERSION, VERSION + 1);
    for (line, reason) in [
      (String::new(), "EOF while parsing a value"),
      (format!(r#"{{"version":"{this}"}}"#), "invalid type: string"),
      (format!(r#"{{"version":{this}}}"#), "missing field `title`"),
      (
        format!(r#"{{"version":{this},"title":7,"sections":[]}}"#),
        "invalid type: integer `7`, expected a string",
      ),
      (
        format!(r#"{{"version":{this},"title":"which-key","sections":[{{"header":null,"rows":[{{"key":"z"}}]}}]}}"#),
        "missing field `desc`",
      ),
      // Not JSON at all: no version can be read, whatever it starts with.
      (format!(r#"{{"version":{other},"title":"#), "EOF while parsing a value"),
      ("not json".to_owned(), "expected ident"),
    ] {
      let refused = parse_level(&line).expect_err(&line);
      assert!(matches!(refused, LevelError::Malformed(_)), "{line:?}: {refused:?}");
      let said = refused.to_string();
      assert!(
        said.starts_with(&format!("malformed level: {reason}")),
        "{line:?}: {said}"
      );
    }
  }
}
