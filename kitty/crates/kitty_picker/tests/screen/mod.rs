//! What a terminal makes of `kitty-which-key`'s output, for its tests (the unit tests and the pty test both include
//! this file): each character printed with the pen it is printed in, the pen each other escape sequence finds, and
//! the output without its pens; and the text a box drawn at the bottom right writes. SGR is read as kitty 0.51.1
//! stores it: `30`-`37` and `90`-`97` are the palette slots `38;5;0`-`38;5;15` name (`kitty/cursor.c`,
//! `cursor_from_sgr`).

use std::fmt::Write as _;

use which_key::float::Size;
use which_key::layout::{Frame, Line, Role};

/// The start of a synchronized update.
pub const BEGIN: &str = "\x1b[?2026h";
/// The end of a synchronized update.
pub const END: &str = "\x1b[?2026l";

/// The box `framed` drawn at the bottom right of a screen of size `screen`, its pens left out, then the synchronized
/// update's end.
pub fn box_at_bottom_right(framed: &Frame, screen: Size) -> String {
  let left = screen.columns - framed.size.columns;
  let top = screen.lines - framed.size.lines;
  let mut drawn = String::new();
  for (line, row) in framed.lines.iter().zip(top..) {
    write!(drawn, "\x1b[{};{}H{}", row + 1, left + 1, line.text()).expect("a String takes every write");
  }
  drawn + END
}

/// The attributes a character is printed with: the terminal's default pen is `Pen::default()`.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Pen {
  pub bold: bool,
  pub underline: bool,
  /// A palette slot; `None` for the default colour.
  pub foreground: Option<u8>,
}

/// One thing the terminal did with the output, in order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Step {
  /// A character printed in a pen.
  Printed(char, Pen),
  /// An escape sequence other than SGR (a cursor move, a clear, a mode, a user var), with the pen it found.
  Control(String, Pen),
}

/// The pen the popup draws `role` in: keys bold magenta, headers bold, underlined and bright white, the title bold and bright white, the frame blue, the rest in
/// the default pen.
pub const fn pen_of(role: Role) -> Pen {
  match role {
    Role::Frame => Pen {
      bold: false,
      underline: false,
      foreground: Some(4),
    },
    Role::Title => Pen {
      bold: true,
      underline: false,
      foreground: Some(15),
    },
    Role::Header => Pen {
      bold: true,
      underline: true,
      foreground: Some(15),
    },
    Role::Key => Pen {
      bold: true,
      underline: false,
      foreground: Some(5),
    },
    Role::Description | Role::Plain => Pen {
      bold: false,
      underline: false,
      foreground: None,
    },
  }
}

/// The characters `lines` print, each in the pen the popup draws its role in.
pub fn printed_in_pens(lines: &[Line]) -> Vec<(char, Pen)> {
  lines
    .iter()
    .flat_map(Line::spans)
    .flat_map(|span| span.text.chars().map(move |character| (character, pen_of(span.role))))
    .collect()
}

/// The characters `steps` print, each with its pen.
pub fn printed(steps: &[Step]) -> Vec<(char, Pen)> {
  steps
    .iter()
    .filter_map(|step| match step {
      Step::Printed(character, pen) => Some((*character, *pen)),
      Step::Control(..) => None,
    })
    .collect()
}

/// What a terminal does with `out`.
pub fn read(out: &str) -> Vec<Step> {
  let mut steps = Vec::new();
  let mut pen = Pen::default();
  let mut rest = out;
  // Bounded by `out`: each turn takes at least one character off `rest`.
  while let Some(character) = rest.chars().next() {
    if character != '\u{1b}' {
      steps.push(Step::Printed(character, pen));
      rest = &rest[character.len_utf8()..];
      continue;
    }
    let length = sequence_length(rest);
    let sequence = &rest[..length];
    match sequence.strip_prefix("\u{1b}[").and_then(|sgr| sgr.strip_suffix('m')) {
      Some(parameters) if !parameters.starts_with('?') => pen = after_sgr(pen, parameters),
      _ => steps.push(Step::Control(sequence.to_owned(), pen)),
    }
    rest = &rest[length..];
  }
  steps
}

/// `out` with its SGR sequences left out: its text and its other escape sequences.
pub fn plain(out: &str) -> String {
  read(out)
    .into_iter()
    .map(|step| match step {
      Step::Printed(character, _) => character.to_string(),
      Step::Control(sequence, _) => sequence,
    })
    .collect()
}

/// The bytes of the escape sequence `out` starts with: a CSI up to its final byte, an OSC up to BEL or ST, else ESC and
/// the character after it.
fn sequence_length(out: &str) -> usize {
  let body = &out[1..];
  let end = if let Some(csi) = body.strip_prefix('[') {
    csi
      .find(|final_byte: char| ('\u{40}'..='\u{7e}').contains(&final_byte))
      .map(|at| 2 + at + 1)
  } else if let Some(osc) = body.strip_prefix(']') {
    osc
      .find(['\u{7}', '\u{1b}'])
      .map(|at| 2 + at + if osc[at..].starts_with('\u{7}') { 1 } else { 2 })
  } else {
    body.chars().next().map(|character| 1 + character.len_utf8())
  };
  end.unwrap_or(out.len())
}

/// `pen` after the SGR `parameters`.
fn after_sgr(pen: Pen, parameters: &str) -> Pen {
  let mut pen = pen;
  // An empty parameter is 0.
  let mut parameters = parameters.split(';').map(|parameter| {
    if parameter.is_empty() {
      0
    } else {
      parameter
        .parse::<u8>()
        .unwrap_or_else(|_| panic!("an SGR parameter: {parameter:?}"))
    }
  });
  // Bounded by the parameters: each turn takes one, or three for `38;5;n`.
  while let Some(parameter) = parameters.next() {
    match parameter {
      0 => pen = Pen::default(),
      1 => pen.bold = true,
      22 => pen.bold = false,
      4 => pen.underline = true,
      24 => pen.underline = false,
      30..=37 => pen.foreground = Some(parameter - 30),
      90..=97 => pen.foreground = Some(parameter - 90 + 8),
      39 => pen.foreground = None,
      38 => {
        let (kind, slot) = (parameters.next(), parameters.next());
        assert_eq!(kind, Some(5), "only palette slots are drawn: 38;{kind:?};{slot:?}");
        pen.foreground = slot;
      }
      other => panic!("an SGR parameter the popup does not draw: {other}"),
    }
  }
  pen
}
