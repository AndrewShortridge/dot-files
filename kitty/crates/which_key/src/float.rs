//! What the popup and the float host tell each other (`scripts/kitty_float/protocol.py` is the host's side): the
//! largest box the popup may grow to, in its environment, and the box it asks for, as a kitty user var.

use base64::Engine as _;
use base64::engine::general_purpose::STANDARD;

/// The environment variable holding the largest box the float host can place, as `<columns>x<lines>`.
pub const AREA_ENV: &str = "KITTY_FLOAT_AREA";

/// The kitty user var the popup asks for its box in; the host resizes the overlay to it and places it.
pub const BOX_VAR: &str = "kitty_float_box";

/// A size in cells.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Size {
  pub columns: u16,
  pub lines: u16,
}

/// The size in a `<columns>x<lines>` string, both at least 1; None for anything else.
#[must_use]
pub fn parse_area(text: &str) -> Option<Size> {
  let (columns, lines) = text.split_once('x')?;
  let digits = |part: &str| !part.is_empty() && part.bytes().all(|byte| byte.is_ascii_digit());
  if !digits(columns) || !digits(lines) {
    return None;
  }
  let size = Size {
    columns: columns.parse().ok()?,
    lines: lines.parse().ok()?,
  };
  (size.columns >= 1 && size.lines >= 1).then_some(size)
}

/// The escape asking the float host for a box of `size`: `OSC 1337 SetUserVar`, its value base64 as kitty requires.
#[must_use]
pub fn box_request(size: Size) -> String {
  set_user_var(BOX_VAR, &format!("{}x{}", size.columns, size.lines))
}

/// The escape setting the kitty user var `name` to `value` on the binary's terminal: `OSC 1337 SetUserVar`, its value
/// base64 as kitty requires.
pub(crate) fn set_user_var(name: &str, value: &str) -> String {
  format!("\x1b]1337;SetUserVar={name}={}\x07", STANDARD.encode(value))
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn the_area_is_columns_by_lines_each_at_least_one() {
    assert_eq!(parse_area("80x24"), Some(Size { columns: 80, lines: 24 }));
    for text in [
      "", "80", "80x", "x24", "0x24", "80x0", "-1x24", "+8x24", "80 x24", "80x24x1", "99999x1",
    ] {
      assert_eq!(parse_area(text), None, "{text:?}");
    }
  }

  #[test]
  fn the_box_request_is_the_size_as_the_host_reads_it() {
    let size = Size { columns: 40, lines: 12 };
    // base64 of "40x12", the form kitty_float.protocol.parse reads.
    assert_eq!(box_request(size), "\x1b]1337;SetUserVar=kitty_float_box=NDB4MTI=\x07");
  }
}
