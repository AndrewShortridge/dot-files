//! The Picker as cells, styled like Zed's and Ghostty's palettes:
//!
//! ```text
//! ╭─ Command palette ──────────────────────╮
//! │› clos                             2/203 │
//! ├────────────────────────────────────────┤
//! │▌ close window        ⌥x ␣ c   Windows  │
//! │  close tab           ␣ x      Tabs     │
//! │  Close the active window  close_window │
//! ╰────────────────────────────────────────╯
//! ```
//!
//! A rounded frame with the Picker's name in its top edge; the input line (prompt, query or a muted placeholder,
//! a muted count of the matches out of the rows left); a divider; the rows in view, the selected one marked `▌`,
//! each title on the left and the row's muted cells on the right, aligned in columns; the selected row's muted
//! footer, or the state's notice in its place (`press ctrl+d again to delete <title>`, `nothing to delete here`);
//! the bottom edge. A row with nothing to show says "No matches".
//!
//! Every line is exactly the box's width in display columns (wide characters take two, combining marks none), so
//! the shell draws each line over the last one without clearing. A title is cut with `…` before the cells beside
//! it are, down to a few columns; only then are the cells cut. Control characters show as `�`, never reaching the
//! terminal. What the query matched is drawn as [`Ink::Match`].

use std::ops::Range;

use unicode_width::UnicodeWidthChar as _;

use crate::matching::{Part, part_text};
use crate::state::{Notice, State};

/// Lines of a full box that are not rows: the top edge, the input line, the divider, the footer, the bottom edge.
pub const CHROME_LINES: usize = 5;

/// How many rows fit in a box `height` lines tall. Below a full box, the footer gives way first, then the divider,
/// so one row still shows; then the rows go.
#[must_use]
pub fn row_slots(height: usize) -> usize {
  match height {
    0..=3 => 0,
    4 | 5 => 1,
    _ => height - CHROME_LINES,
  }
}

/// Whether a box `height` lines tall draws the divider under the input line: only a full box does.
fn has_divider(height: usize) -> bool {
  height >= CHROME_LINES
}

/// The row slot (0 at the top) drawn on line `line` of a box `height` lines tall; None on the chrome.
#[must_use]
pub fn slot_at(line: usize, height: usize) -> Option<usize> {
  // The top edge and the input line, then the divider.
  let first = 2 + usize::from(has_divider(height));
  line.checked_sub(first).filter(|&slot| slot < row_slots(height))
}

const PROMPT: &str = "› ";
const MARKER: &str = "▌";
const NO_MATCHES: &str = "No matches";
/// Before the title of the row the next `ctrl+d` deletes, in the footer.
const CONFIRM_DELETE: &str = "press ctrl+d again to delete ";
const NOTHING_TO_DELETE: &str = "nothing to delete here";
/// Columns before a row's title (the marker and a space) and after the last cell.
const LEAD: usize = 2;
const TRAIL: usize = 1;
/// The lead of a line with no marker: `LEAD` blank columns.
const NO_MARKER: &[(&str, Ink)] = &[("  ", Ink::Text)];
/// Columns between the title and the cells, and between two cells.
const GAP_TEXT: &str = "  ";
const GAP: usize = GAP_TEXT.len();
/// A title is cut down to this many columns before the cells beside it are cut.
const TITLE_FLOOR: usize = 8;
/// The match count gives way before the query would get fewer columns than this.
const QUERY_FLOOR: usize = 8;

/// The colour role of a span; the shell picks the colours.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Ink {
  /// The frame and the divider.
  Border,
  /// The prompt and the selected row's marker.
  Accent,
  /// The Picker's name in the top edge.
  Title,
  /// The typed query.
  Query,
  /// The rows' titles.
  Text,
  /// Cells, the footer, the placeholder, the match count and "No matches".
  Muted,
  /// Characters the query matched.
  Match,
}

/// How a span is drawn: its ink, on the selected row's background or not.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Style {
  pub ink: Ink,
  pub selected: bool,
}

/// Text drawn in one style.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Span {
  pub text: String,
  pub style: Style,
}

/// One line of the box, left to right.
pub type Line = Vec<Span>;

/// The box at one size: its lines top to bottom, and where the terminal cursor goes (column, line).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Frame {
  pub lines: Vec<Line>,
  pub cursor: Option<(usize, usize)>,
}

/// The words the box shows beside the rows.
#[derive(Debug, Clone, Copy)]
pub struct Labels<'a> {
  /// The Picker's name, in the top edge.
  pub title: &'a str,
  /// The input line's hint while the query is empty.
  pub placeholder: &'a str,
}

/// The box for `state` at `width` x `height` cells.
#[must_use]
pub fn frame(state: &State, labels: &Labels<'_>, width: usize, height: usize) -> Frame {
  let inner = width.saturating_sub(2);
  let (input, column) = input_line(state, labels.placeholder, inner);
  let mut lines = Vec::with_capacity(height.max(2));
  lines.push(top_edge(labels.title, inner));
  lines.push(input);
  if has_divider(height) {
    lines.push(rule('├', '┤', inner));
  }
  let columns = cell_columns(state);
  let selected = state.selected().checked_sub(state.offset());
  for slot in 0..row_slots(height) {
    lines.push(match state.visible().get(slot) {
      Some(&row) => row_line(state, row, &columns, inner, selected == Some(slot)),
      None if slot == 0 => note(NO_MATCHES, inner),
      None => bordered(blank(inner, false)),
    });
  }
  if height > CHROME_LINES {
    lines.push(footer_line(state, inner));
  }
  lines.push(rule('╰', '╯', inner));
  lines.truncate(height);
  for line in &mut lines {
    clip(line, width);
  }
  let cursor = (height >= 2 && column < width.saturating_sub(1)).then_some((column, 1));
  Frame { lines, cursor }
}

/// Text in one ink, or blank columns, before it is fitted to its columns.
#[derive(Clone, Copy)]
enum Piece<'a> {
  Text(&'a str, Ink),
  Blank(usize),
}

impl Piece<'_> {
  fn width(self) -> usize {
    match self {
      Self::Text(text, _) => text_width(text),
      Self::Blank(columns) => columns,
    }
  }
}

/// A line's two sides in the columns between its lead and trail: `lead` on the left, cut first, down to `floor`
/// columns (or its width, when narrower); `right` flush right, `GAP` away, cut only then.
struct Sides<'p, 'a> {
  lead: &'p [Piece<'a>],
  right: &'p [Piece<'a>],
  floor: usize,
  /// Whether `right`, when cut, keeps its end (a long action's script name) instead of its start.
  right_keeps_end: bool,
}

fn top_edge(title: &str, inner: usize) -> Line {
  let mut line = Vec::new();
  let border = style(Ink::Border, false);
  // "╭─ " and " " around the name, and at least one "─" after it.
  if inner < 5 {
    push(&mut line, &format!("╭{}╮", "─".repeat(inner)), border);
    return line;
  }
  push(&mut line, "╭─ ", border);
  let used = cut_pieces(&[Piece::Text(title, Ink::Title)], inner - 4, false, &mut line);
  push(&mut line, &format!(" {}╮", "─".repeat(inner - 3 - used)), border);
  line
}

/// A horizontal rule from `left` to `right` across the box.
fn rule(left: char, right: char, inner: usize) -> Line {
  vec![span(
    format!("{left}{}{right}", "─".repeat(inner)),
    style(Ink::Border, false),
  )]
}

/// The input line, and the column of the cursor at the query's end. A cell is kept free for the cursor.
fn input_line(state: &State, placeholder: &str, inner: usize) -> (Line, usize) {
  let mut column = 1;
  let line = inner_line(inner, false, &[(PROMPT, Ink::Accent)], |avail, interior| {
    let count = format!("{}/{}", state.matches().len(), state.remaining());
    let count_width = text_width(&count);
    // The count shows while the query keeps room for a few characters and the cursor.
    let shows_count = count_width + GAP + QUERY_FLOOR < avail;
    let room = if shows_count { avail - count_width - GAP } else { avail };
    let used = if state.query().is_empty() {
      fit_pieces(&[Piece::Text(placeholder, Ink::Muted)], room, false, interior);
      0
    } else {
      let (shown, used) = tail(state.query(), room.saturating_sub(1));
      push(interior, &shown, style(Ink::Query, false));
      push(interior, &" ".repeat(room - used), style(Ink::Text, false));
      used
    };
    if shows_count {
      push(interior, GAP_TEXT, style(Ink::Text, false));
      push(interior, &count, style(Ink::Muted, false));
    }
    column = 1 + LEAD + used;
  });
  (line, column)
}

/// Per cell index, the widest text of that cell on the rows in view, so the cells line up in columns.
fn cell_columns(state: &State) -> Vec<usize> {
  let mut columns: Vec<usize> = Vec::new();
  for &row in state.visible() {
    for (index, cell) in state.rows()[row].cells.iter().enumerate() {
      let width = text_width(&cell.text);
      match columns.get_mut(index) {
        Some(column) => *column = (*column).max(width),
        None => columns.push(width),
      }
    }
  }
  columns
}

fn row_line(state: &State, index: usize, columns: &[usize], inner: usize, selected: bool) -> Line {
  let marker = if selected { MARKER } else { " " };
  let lead = [(marker, Ink::Accent), (" ", Ink::Text)];
  inner_line(inner, selected, &lead, |avail, interior| {
    let row = &state.rows()[index];
    let mut title = Vec::new();
    highlighted(state, index, Part::Title, Ink::Text, &mut title);
    let mut cells = Vec::new();
    for (cell, &column) in (0..row.cells.len()).zip(columns).filter(|&(_, &column)| column > 0) {
      if !cells.is_empty() {
        cells.push(Piece::Blank(GAP));
      }
      highlighted(state, index, Part::Cell(cell), Ink::Muted, &mut cells);
      cells.push(Piece::Blank(column - text_width(&row.cells[cell].text)));
    }
    let sides = Sides {
      lead: &title,
      right: &cells,
      floor: TITLE_FLOOR,
      right_keeps_end: false,
    };
    split(&sides, avail, selected, interior);
  })
}

/// The selected row's footer: its first field on the left, cut first and as far as needed, the rest on the right.
/// The state's notice takes its place.
fn footer_line(state: &State, inner: usize) -> Line {
  match state.notice() {
    Some(Notice::ConfirmDelete(row)) => {
      let title = &state.rows()[row].title;
      return pieces_line(
        &[Piece::Text(CONFIRM_DELETE, Ink::Accent), Piece::Text(title, Ink::Text)],
        inner,
      );
    }
    Some(Notice::NothingToDelete) => return note(NOTHING_TO_DELETE, inner),
    None => {}
  }
  let Some(&index) = state.matches().get(state.selected()) else {
    return bordered(blank(inner, false));
  };
  inner_line(inner, false, NO_MARKER, |avail, interior| {
    let row = &state.rows()[index];
    let mut lead = Vec::new();
    let mut right = Vec::new();
    for field in 0..row.footer.len() {
      let pieces = if field == 0 { &mut lead } else { &mut right };
      if field > 1 {
        pieces.push(Piece::Blank(GAP));
      }
      highlighted(state, index, Part::Footer(field), Ink::Muted, pieces);
    }
    let sides = Sides {
      lead: &lead,
      right: &right,
      floor: 0,
      right_keeps_end: true,
    };
    split(&sides, avail, false, interior);
  })
}

/// `sides` in exactly `avail` columns, into `line`.
fn split(sides: &Sides<'_, '_>, avail: usize, selected: bool, line: &mut Line) {
  let lead_width = pieces_width(sides.lead);
  let right_width = pieces_width(sides.right);
  let lead_room = avail.saturating_sub(GAP + right_width).max(lead_width.min(sides.floor));
  let right_room = avail.saturating_sub(lead_room + GAP);
  if right_width == 0 || right_room == 0 {
    fit_pieces(sides.lead, avail, selected, line);
    return;
  }
  // A lead cut to nothing leaves its gap to the right side too.
  let right_room = if lead_room == 0 {
    avail
  } else {
    fit_pieces(sides.lead, lead_room, selected, line);
    push(line, GAP_TEXT, style(Ink::Text, selected));
    right_room
  };
  if sides.right_keeps_end {
    tail_pieces(sides.right, right_room, selected, line);
  } else {
    fit_pieces(sides.right, right_room, selected, line);
  }
}

/// A muted note where the first row would be, or in the footer.
fn note(text: &str, inner: usize) -> Line {
  pieces_line(&[Piece::Text(text, Ink::Muted)], inner)
}

/// `pieces` after a blank lead, cut with `…` when they are wider than the line.
fn pieces_line(pieces: &[Piece<'_>], inner: usize) -> Line {
  inner_line(inner, false, NO_MARKER, |avail, interior| {
    fit_pieces(pieces, avail, false, interior);
  })
}

/// A line between the frame's sides: `lead`, each text in its ink, in the first `LEAD` columns, then what `body`
/// draws in the columns it is given, then the trail; blank when the box is too narrow for the lead and trail.
fn inner_line(inner: usize, selected: bool, lead: &[(&str, Ink)], body: impl FnOnce(usize, &mut Line)) -> Line {
  if inner < LEAD + TRAIL {
    return bordered(blank(inner, selected));
  }
  let mut interior = Vec::new();
  for &(text, ink) in lead {
    push(&mut interior, text, style(ink, selected));
  }
  body(inner - LEAD - TRAIL, &mut interior);
  push(&mut interior, " ", style(Ink::Text, selected));
  bordered(interior)
}

fn blank(inner: usize, selected: bool) -> Line {
  vec![span(" ".repeat(inner), style(Ink::Text, selected))]
}

/// Into `out`, the text of `part` of row `index` in `ink`, what the query matched in it as [`Ink::Match`].
fn highlighted<'a>(state: &'a State, index: usize, part: Part, ink: Ink, out: &mut Vec<Piece<'a>>) {
  let text = part_text(&state.rows()[index], part);
  let mut at = 0;
  let marks = state
    .highlights()
    .iter()
    .filter(|highlight| highlight.row == index && highlight.part == part);
  for Range { start, end } in marks.map(|highlight| highlight.bytes.clone()) {
    if start > at {
      out.push(Piece::Text(&text[at..start], ink));
    }
    out.push(Piece::Text(&text[start..end], Ink::Match));
    at = end;
  }
  if at < text.len() {
    out.push(Piece::Text(&text[at..], ink));
  }
}

/// `interior` between the frame's sides.
fn bordered(interior: Line) -> Line {
  let side = style(Ink::Border, false);
  let mut line = Vec::with_capacity(interior.len() + 2);
  line.push(span("│".into(), side));
  line.extend(interior);
  line.push(span("│".into(), side));
  line
}

fn span(text: String, style: Style) -> Span {
  Span { text, style }
}

fn style(ink: Ink, selected: bool) -> Style {
  Style { ink, selected }
}

/// Append `text` to `line`, into its last span when that has the same style.
fn push(line: &mut Line, text: &str, style: Style) {
  if text.is_empty() {
    return;
  }
  match line.last_mut() {
    Some(last) if last.style == style => last.text.push_str(text),
    _ => line.push(span(text.to_owned(), style)),
  }
}

fn pieces_width(pieces: &[Piece<'_>]) -> usize {
  pieces.iter().map(|&piece| piece.width()).sum()
}

/// `pieces` in exactly `width` columns, into `line`: padded, or cut with `…` (in the ink of the piece it cuts) when
/// they are wider.
fn fit_pieces(pieces: &[Piece<'_>], width: usize, selected: bool, line: &mut Line) {
  let used = cut_pieces(pieces, width, selected, line);
  push(line, &" ".repeat(width - used), style(Ink::Text, selected));
}

/// `pieces` in at most `width` columns, into `line`, and the columns they take: cut with `…` (in the ink of the
/// piece it cuts) when they are wider.
fn cut_pieces(pieces: &[Piece<'_>], width: usize, selected: bool, line: &mut Line) -> usize {
  let wider = pieces_width(pieces) > width;
  let limit = if wider { width.saturating_sub(1) } else { width };
  let mut used = 0;
  let mut cut_ink = Ink::Text;
  let mut text = String::new();
  for &piece in pieces {
    text.clear();
    let (ink, cut) = match piece {
      Piece::Text(source, ink) => (ink, take(source, limit, &mut used, &mut text)),
      Piece::Blank(columns) => {
        let kept = columns.min(limit - used);
        pad(&mut text, kept);
        used += kept;
        (Ink::Text, kept < columns)
      }
    };
    push(line, &text, style(ink, selected));
    if cut {
      cut_ink = ink;
      break;
    }
  }
  if wider && width > 0 {
    push(line, "…", style(cut_ink, selected));
    used += 1;
  }
  used
}

/// `pieces` in exactly `width` columns, into `line`: as [`fit_pieces`] when they fit, else their start cut to `…` (in
/// the ink of the first character kept), so their end stays in view.
fn tail_pieces(pieces: &[Piece<'_>], width: usize, selected: bool, line: &mut Line) {
  if pieces_width(pieces) <= width || width == 0 {
    fit_pieces(pieces, width, selected, line);
    return;
  }
  let drawn = drawn(pieces);
  let (start, used) = kept_end(&drawn, width - 1);
  let ink = drawn.get(start).map_or(Ink::Text, |&(_, ink)| ink);
  push(line, "…", style(ink, selected));
  push(line, &" ".repeat(width - 1 - used), style(Ink::Text, selected));
  let mut buffer = [0; 4];
  for &(character, ink) in &drawn[start..] {
    push(line, character.encode_utf8(&mut buffer), style(ink, selected));
  }
}

/// The characters of `pieces` as drawn, each in its ink.
fn drawn(pieces: &[Piece<'_>]) -> Vec<(char, Ink)> {
  let mut drawn = Vec::new();
  for &piece in pieces {
    match piece {
      Piece::Text(text, ink) => drawn.extend(text.chars().map(|character| (shown(character), ink))),
      Piece::Blank(columns) => drawn.extend(std::iter::repeat_n((' ', Ink::Text), columns)),
    }
  }
  drawn
}

/// Where the end of `drawn` that fits in `width` columns starts, and the columns it takes. A combining mark whose
/// base was cut goes with it.
fn kept_end(drawn: &[(char, Ink)], width: usize) -> (usize, usize) {
  let mut start = drawn.len();
  let mut used = 0;
  while let Some(&(character, _)) = start.checked_sub(1).and_then(|before| drawn.get(before)) {
    let next = used + char_width(character);
    if next > width {
      break;
    }
    used = next;
    start -= 1;
  }
  while drawn
    .get(start)
    .is_some_and(|&(character, _)| char_width(character) == 0)
  {
    start += 1;
  }
  (start, used)
}

/// Into `out`, the characters of `source` that fit before `used` passes `limit`, counting them in `used`; whether
/// some were left out.
fn take(source: &str, limit: usize, used: &mut usize, out: &mut String) -> bool {
  for character in source.chars() {
    let next = *used + char_width(character);
    if next > limit {
      return true;
    }
    out.push(shown(character));
    *used = next;
  }
  false
}

/// The end of `text` in at most `width` columns, and the columns it takes: its start cut to `…` when it is wider,
/// so what was typed last stays in view.
fn tail(text: &str, width: usize) -> (String, usize) {
  let total = text_width(text);
  if total <= width {
    return (text.chars().map(shown).collect(), total);
  }
  if width == 0 {
    return (String::new(), 0);
  }
  let drawn = drawn(&[Piece::Text(text, Ink::Text)]);
  let (start, used) = kept_end(&drawn, width - 1);
  let mut out = String::from("…");
  out.extend(drawn[start..].iter().map(|&(character, _)| character));
  (out, 1 + used)
}

/// Cut `line` to `width` columns (only lines of a box narrower than its frame are wider).
fn clip(line: &mut Line, width: usize) {
  let mut room = width;
  for span in line.iter_mut() {
    let mut used = 0;
    let end = span
      .text
      .char_indices()
      .find(|&(_, character)| {
        used += char_width(character);
        used > room
      })
      .map_or(span.text.len(), |(index, _)| index);
    span.text.truncate(end);
    room -= text_width(&span.text);
  }
  line.retain(|span| !span.text.is_empty());
}

fn pad(out: &mut String, columns: usize) {
  out.extend(std::iter::repeat_n(' ', columns));
}

/// Display columns of `text` as drawn.
#[must_use]
pub fn text_width(text: &str) -> usize {
  text.chars().map(char_width).sum()
}

fn char_width(character: char) -> usize {
  shown(character).width().unwrap_or(0)
}

/// What is drawn for `character`: control characters would drive the terminal, so they show as `�`.
fn shown(character: char) -> char {
  if character.is_control() {
    char::REPLACEMENT_CHARACTER
  } else {
    character
  }
}

#[cfg(test)]
mod tests {
  use super::*;
  use crate::protocol::Row;
  use crate::state::Key;
  use crate::test_support::{command, footed, state};

  const LABELS: Labels<'static> = Labels {
    title: "Palette",
    placeholder: "Run a command…",
  };

  fn text(line: &Line) -> String {
    line.iter().map(|span| span.text.as_str()).collect()
  }

  fn texts(frame: &Frame) -> Vec<String> {
    frame.lines.iter().map(text).collect()
  }

  /// `source` fitted to `width` columns, as a line draws it.
  fn fitted(source: &str, width: usize) -> String {
    let mut line = Vec::new();
    fit_pieces(&[Piece::Text(source, Ink::Text)], width, false, &mut line);
    text(&line)
  }

  /// The text drawn in `ink` on `line`, span by span.
  fn inked(line: &Line, ink: Ink) -> Vec<&str> {
    line
      .iter()
      .filter(|span| span.style.ink == ink)
      .map(|span| span.text.as_str())
      .collect()
  }

  fn commands() -> Vec<Row> {
    vec![
      command("close window", "⌥x ␣ c", "Windows", "close_window"),
      command("new tab", "⌃⇧t ␣ t", "Tabs", "new_tab_with_cwd"),
    ]
  }

  fn typed(rows: Vec<Row>, query: &str, height: usize) -> State {
    let mut picker = State::new(rows, height);
    for character in query.chars() {
      picker.apply(Key::Char(character));
    }
    picker
  }

  #[test]
  fn a_rounded_frame_around_the_input_line_the_rows_and_the_footer() {
    let picker = State::new(commands(), row_slots(8));
    let drawn = frame(&picker, &LABELS, 40, 8);
    assert_eq!(
      texts(&drawn),
      [
        "╭─ Palette ────────────────────────────╮",
        "│› Run a command…                  2/2 │",
        "├──────────────────────────────────────┤",
        "│▌ close window       ⌥x ␣ c   Windows │",
        "│  new tab            ⌃⇧t ␣ t  Tabs    │",
        "│                                      │",
        "│  help                   close_window │",
        "╰──────────────────────────────────────╯",
      ]
    );
    assert_eq!(drawn.cursor, Some((3, 1)));
  }

  #[test]
  fn a_line_names_the_row_slot_drawn_on_it_and_none_on_the_chrome() {
    let cases: [(usize, &[Option<usize>]); 4] = [
      (4, &[None, None, Some(0), None]),
      (5, &[None, None, None, Some(0), None]),
      (8, &[None, None, None, Some(0), Some(1), Some(2), None, None]),
      (3, &[None, None, None]),
    ];
    for (height, slots) in cases {
      let lines: Vec<Option<usize>> = (0..height).map(|line| slot_at(line, height)).collect();
      assert_eq!(lines, slots, "height {height}");
      let drawn = texts(&frame(&State::new(commands(), row_slots(height)), &LABELS, 40, height));
      for (line, slot) in slots.iter().enumerate() {
        assert_eq!(
          drawn[line].contains("close window"),
          *slot == Some(0),
          "height {height}, line {line}"
        );
      }
    }
    assert_eq!(slot_at(14, 17), Some(11));
    assert_eq!(slot_at(15, 17), None, "the footer");
  }

  #[test]
  fn the_frame_and_divider_are_border_the_name_title() {
    let picker = State::new(commands(), 2);
    let drawn = frame(&picker, &LABELS, 40, 8);
    assert_eq!(inked(&drawn.lines[0], Ink::Title), ["Palette"]);
    assert_eq!(
      inked(&drawn.lines[0], Ink::Border).len(),
      2,
      "the top edge around the name"
    );
    assert_eq!(inked(&drawn.lines[1], Ink::Border), ["│", "│"]);
    assert_eq!(inked(&drawn.lines[2], Ink::Border).len(), 1, "the divider");
    assert_eq!(inked(&drawn.lines[3], Ink::Border), ["│", "│"]);
  }

  #[test]
  fn the_prompt_and_marker_are_accent_the_rest_muted() {
    let picker = State::new(commands(), 2);
    let drawn = frame(&picker, &LABELS, 40, 8);
    assert_eq!(inked(&drawn.lines[1], Ink::Accent), ["› "]);
    assert_eq!(inked(&drawn.lines[1], Ink::Muted), ["Run a command…", "2/2"]);
    assert_eq!(inked(&drawn.lines[3], Ink::Accent), ["▌"]);
    assert_eq!(inked(&drawn.lines[4], Ink::Muted), ["⌃⇧t ␣ t", "Tabs"]);
    assert_eq!(inked(&drawn.lines[6], Ink::Muted), ["help", "close_window"]);
  }

  #[test]
  fn the_selected_row_has_the_marker_and_the_selected_background_inside_the_frame() {
    let mut picker = State::new(commands(), 2);
    picker.apply(Key::Down);
    let drawn = frame(&picker, &LABELS, 40, 7);
    let selected = |line: &Line| line.iter().map(|span| span.style.selected).collect::<Vec<_>>();
    assert!(!text(&drawn.lines[3]).contains(MARKER));
    assert!(selected(&drawn.lines[3]).iter().all(|&on| !on));
    assert!(text(&drawn.lines[4]).starts_with("│▌ new tab"));
    let row = selected(&drawn.lines[4]);
    assert!(!row[0] && !row[row.len() - 1], "the sides are frame");
    assert!(row[1..row.len() - 1].iter().all(|&on| on), "{:?}", drawn.lines[4]);
    assert_eq!(text(&drawn.lines[5]), "│  help               new_tab_with_cwd │");
  }

  #[test]
  fn a_query_shows_with_its_count_and_the_cursor_after_it() {
    let picker = typed(commands(), "tab", 2);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(text(&drawn.lines[1]), "│› tab                             1/2 │");
    assert_eq!(inked(&drawn.lines[1], Ink::Query), ["tab"]);
    assert_eq!(drawn.cursor, Some((6, 1)));
  }

  #[test]
  fn matches_are_highlighted_in_the_title_the_category_and_the_footers_action() {
    let picker = typed(commands(), "new tabs", 2);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(inked(&drawn.lines[3], Ink::Match), ["new", "Tabs"]);
    let picker = typed(commands(), "cwd", 2);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(inked(&drawn.lines[3], Ink::Match), Vec::<&str>::new());
    assert_eq!(inked(&drawn.lines[5], Ink::Match), ["cwd"]);
  }

  #[test]
  fn nothing_matched_shows_a_muted_no_matches_row_and_an_empty_footer() {
    let picker = typed(commands(), "zzz", 2);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(
      texts(&drawn)[1..6],
      [
        "│› zzz                             0/2 │",
        "├──────────────────────────────────────┤",
        "│  No matches                          │",
        "│                                      │",
        "│                                      │",
      ]
    );
    assert_eq!(inked(&drawn.lines[3], Ink::Muted), ["No matches"]);
  }

  #[test]
  fn at_30_percent_titles_are_cut_by_display_width_and_the_cells_stay_whole() {
    // 44 columns leave 39 for a row; the cells take 24 of them and the gap 2, so the title has 13 (33%).
    let rows = vec![
      command("日本語のタイトル e\u{301}x", "⌃⇧t ␣ t", "Go to Workspace", "a"),
      command(&"e\u{301}".repeat(14), "␣ s", "Sessions", "b"),
      command("short", "—", "Tabs", "c"),
    ];
    let picker = State::new(rows, 3);
    let lines = texts(&frame(&picker, &LABELS, 44, 8));
    assert_eq!(lines[3], "│▌ 日本語のタイ…  ⌃⇧t ␣ t  Go to Workspace │");
    assert_eq!(
      lines[4],
      format!("│  {}…  ␣ s      Sessions        │", "e\u{301}".repeat(12))
    );
    assert_eq!(lines[5], "│  short          —        Tabs            │");
    for line in &lines {
      assert_eq!(text_width(line), 44, "{line}");
    }
  }

  #[test]
  fn cells_are_cut_only_once_the_title_is_down_to_its_floor() {
    let rows = vec![command("close window", "⌥x ⌃⇧w ␣ c", "Window management", "a")];
    let picker = State::new(rows, 1);
    let lines = texts(&frame(&picker, &LABELS, 30, 6));
    assert_eq!(lines[3], "│▌ close w…  ⌥x ⌃⇧w ␣ c  Wi… │");
  }

  #[test]
  fn a_long_footer_cuts_its_help_before_its_action() {
    let mut row = command("x", "", "", "launch --type=overlay fuzzy-launcher.sh");
    row.footer[0].text = "Launch the specified program in a new window".to_owned();
    let picker = State::new(vec![row], 1);
    let lines = texts(&frame(&picker, &LABELS, 50, 6));
    assert_eq!(lines[4], "│  Lau…  launch --type=overlay fuzzy-launcher.sh │");
  }

  #[test]
  fn an_action_too_long_for_the_footer_keeps_its_end() {
    let row = command(
      "x",
      "",
      "",
      "launch --type=overlay --cwd=current /home/me/scripts/fuzzy-launcher.sh",
    );
    let picker = State::new(vec![row], 1);
    let lines = texts(&frame(&picker, &LABELS, 40, 6));
    assert_eq!(lines[4], "│  …/home/me/scripts/fuzzy-launcher.sh │");
    assert_eq!(text_width(&lines[4]), 40);
  }

  #[test]
  fn an_agents_footer_cuts_its_message_first_and_keeps_its_directory_whole() {
    let row = footed(&[
      "permission · Allow tool: Bash Command: rm -rf build",
      "omp",
      "window 41",
      "/home/me/.config/kitty",
    ]);
    let picker = State::new(vec![row], 1);
    let lines = texts(&frame(&picker, &LABELS, 60, 6));
    assert_eq!(lines[4], "│  permission · A…  omp  window 41  /home/me/.config/kitty │");
    let lines = texts(&frame(&picker, &LABELS, 30, 6));
    assert_eq!(lines[4], "│  …  /home/me/.config/kitty │");
    for width in [60, 30] {
      assert_eq!(text_width(&texts(&frame(&picker, &LABELS, width, 6))[4]), width);
    }
  }

  #[test]
  fn control_characters_in_a_footer_never_reach_the_terminal() {
    let picker = State::new(vec![footed(&["a\x1b[2Jb", "\x07", "c\u{9b}d"])], 1);
    for width in [30, 8] {
      let lines = texts(&frame(&picker, &LABELS, width, 6));
      assert!(
        lines[4].contains('�') && !lines[4].contains(['\x1b', '\x07', '\u{9b}']),
        "{width}: {lines:?}"
      );
    }
  }

  #[test]
  fn the_chrome_gives_way_footer_first_then_the_divider_then_the_rows() {
    let picker = State::new(commands(), 2);
    let shape = |height| {
      texts(&frame(&picker, &LABELS, 20, height))
        .iter()
        .map(|line| line.chars().next().unwrap_or(' '))
        .collect::<String>()
    };
    assert_eq!(shape(6), "╭│├││╰");
    assert_eq!(shape(5), "╭│├│╰");
    assert_eq!(shape(4), "╭││╰");
    assert_eq!(shape(3), "╭│╰");
    assert_eq!((row_slots(6), row_slots(5), row_slots(4), row_slots(3)), (1, 1, 1, 0));
  }

  #[test]
  fn wide_characters_take_two_columns_and_never_straddle_the_cut() {
    assert_eq!(fitted("日本語", 6), "日本語");
    assert_eq!(fitted("日本語", 5), "日本…");
    assert_eq!(fitted("日本語", 4), "日… ");
    assert_eq!(fitted("e\u{301}", 2), "e\u{301} ");
  }

  #[test]
  fn control_characters_never_reach_the_terminal() {
    assert_eq!(fitted("a\x1b[2Jb", 6), "a�[2Jb");
    let picker = State::new(vec![command("a\x1b[2Jb", "\x07", "c\x1b", "d")], 1);
    let lines = texts(&frame(&picker, &LABELS, 30, 6));
    assert!(lines.iter().all(|line| !line.contains(['\x1b', '\x07'])), "{lines:?}");
  }

  #[test]
  fn a_long_query_keeps_its_end_in_view() {
    let picker = typed(Vec::new(), "abcdefghij", 0);
    let drawn = frame(&picker, &LABELS, 12, 3);
    assert_eq!(texts(&drawn)[1], "│› …fghij  │");
    assert_eq!(drawn.cursor, Some((9, 1)));
    // A combining mark whose base was cut goes with it, never onto the `…`.
    let picker = typed(Vec::new(), "a日\u{301}", 0);
    let drawn = frame(&picker, &LABELS, 8, 3);
    assert_eq!(texts(&drawn)[1], "│› …   │");
    assert_eq!(drawn.cursor, Some((4, 1)));
  }

  #[test]
  fn every_line_is_the_box_width_even_when_tiny() {
    let picker = state(&["日本語のタイトル"], 1);
    let commands = State::new(commands(), 1);
    for width in 0..12 {
      for height in 0..8 {
        for picker in [&picker, &commands] {
          let drawn = frame(picker, &LABELS, width, height);
          assert_eq!(drawn.lines.len(), height, "{width}x{height}");
          for line in &drawn.lines {
            assert!(text_width(&text(line)) <= width, "{width}x{height}: {line:?}");
          }
        }
      }
    }
  }

  #[test]
  fn the_footer_asks_to_confirm_a_delete_the_title_cut_before_the_question() {
    let mut picker = State::new(commands(), 2).deleting(true);
    picker.apply(Key::Delete);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(text(&drawn.lines[5]), "│  press ctrl+d again to delete close… │");
    assert_eq!(inked(&drawn.lines[5], Ink::Accent), ["press ctrl+d again to delete "]);
  }

  #[test]
  fn a_deleted_row_leaves_the_count_and_the_rows() {
    let mut picker = State::new(commands(), 2).deleting(true);
    picker.apply(Key::Delete);
    picker.apply(Key::Delete);
    let lines = texts(&frame(&picker, &LABELS, 40, 7));
    assert_eq!(lines[1], "│› Run a command…                  1/1 │");
    assert_eq!(lines[3], "│▌ new tab               ⌃⇧t ␣ t  Tabs │");
    assert_eq!(
      lines[5], "│  help               new_tab_with_cwd │",
      "the footer is the row's again"
    );
  }

  #[test]
  fn the_footer_says_when_the_picker_deletes_nothing() {
    let mut picker = State::new(commands(), 2);
    picker.apply(Key::Delete);
    let drawn = frame(&picker, &LABELS, 40, 7);
    assert_eq!(
      text(&drawn.lines[5]),
      format!("│  nothing to delete here{}│", " ".repeat(14))
    );
    assert_eq!(inked(&drawn.lines[5], Ink::Muted), ["nothing to delete here"]);
  }
}
