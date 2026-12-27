//! The popup's box as cells: a level, the largest box the float host offers and the overlay's size go in; the box to
//! ask the host for and the box to draw come out ([`frame`]).
//!
//! The level is laid out at the content width of the largest box: each non-empty
//! section, in the Chord spec's order, is its header, if it has one, then its plain rows and after them its group
//! rows. A row is `key  →  desc`, a group row's key marked `+`. As many columns as the widest row allows fit side by
//! side, joined by a ` │ ` gutter, and the sections fill them column first: a section with a header moves whole to
//! the next column when it does not fit below what is there, a blank line between two sections in one column, while
//! headerless rows flow one by one. Each column is as wide as its own rows; descriptions too long for the width are
//! cut with `…`, never wrapped; with no room for any description a row is its key alone.
//!
//! The box asked for is the laid-out lines in a rounded frame whose top edge holds the title (`╭─ which-key ───╮`,
//! `│ … │`, `╰───╯`), as small as the lines allow and no larger than the largest box. The box drawn is that box cut
//! to the overlay: the same lines while the overlay is as wide as the box, laid out again at the overlay's width when
//! it is narrower, so that a resize never packs fewer columns into a box sized for more. Lines that do not fit in
//! height end in a `…` line; a line wider than the box, the title included, is cut with `…`. A box too small for its
//! frame shows its lines unframed.
//!
//! Every key, description, header and title is shown and measured once, as kitty draws it ([`Shown`]): by grapheme
//! cluster, never split, its control characters and escape sequences left out. A line is built of those texts and the
//! box's own spaces and glyphs ([`Line`]) and takes the sum of their cells; no line is measured again.
//!
//! Each part is marked with its [`Role`] as it is added to its line: a key with its
//! group mark, a header and its `…`, a description and its `…`, the title and its `…`, the frame with the spaces
//! around the title, and everything else plain. A line cut to the box gives its `…` the role of the run it cuts. The
//! library draws no role: the binary turns each into attributes, and the roles change no width, no cut and no layout.
//!
//! The steps: [`blocks`] are the layout's units, [`ColumnLine`] its line kinds, [`geometry`] its column count,
//! [`pack`] its packing, [`widths`] its per-column widths, both through the one width step [`Widths::of`], [`draw`]
//! its drawing of each line, [`box_size`] and [`render`] the box.

use std::sync::LazyLock;

use crate::float::Size;
use crate::level::{Level, Row};
use crate::text::{Cells, Shown};
pub use crate::text::{Line, Role, Span};

/// Between a key and its description.
pub const SEPARATOR: &str = "  →  ";
/// Before a group row's key: the key leads into a prefix.
pub const GROUP_MARK: char = '+';
/// Between two columns: a vertical rule that runs on past a short column.
pub const GUTTER: &str = " │ ";
/// The frame's share of a line: `│ ` before the content and ` │` after it.
const FRAME_COLUMNS: u16 = 4;
/// The frame's share of the box: its top and bottom edges.
const FRAME_LINES: u16 = 2;
/// The frame's bytes on a line: `│ ` and ` │`, 4 bytes each.
const FRAME_BYTES: usize = 8;
/// The top edge's cells around the title: `╭─ ` before it, then ` `, at least one `─` and `╮` after it.
const TITLE_EDGE: u16 = 6;
/// [`SEPARATOR`] and [`GUTTER`], measured once.
static SEPARATOR_SHOWN: LazyLock<Shown<'static>> = LazyLock::new(|| Shown::new(SEPARATOR));
static GUTTER_SHOWN: LazyLock<Shown<'static>> = LazyLock::new(|| Shown::new(GUTTER));

/// The box for a level: the size to ask the float host for, and the box to draw on the overlay.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Frame {
  /// The box the level asks for, within the largest box the host offers.
  pub wanted: Size,
  /// The box drawn: `wanted` cut to the overlay.
  pub size: Size,
  /// Exactly `size.lines` lines, each `size.columns` cells wide, each run of it marked with its role.
  pub lines: Vec<Line>,
}

/// The box for `level` within `area`, the largest box the float host offers, drawn on an overlay of size `screen`.
///
/// The level is laid out at `area`'s width; the box drawn keeps that layout unless the overlay is narrower than the
/// box asked for, then lays the level out again at the overlay's width, building only the lines the box drawn can
/// show and one more to tell that more follow. The measured gain (release build, the Chord spec's root level at 200x60 on a
/// 90x40 overlay, 4 alternating runs, best of 4 rounds of 40,000 frames each): 10.8-11.0 µs and 153 allocations a
/// frame, against 13.2-13.6 µs and 185 building every line of the second layout.
#[must_use]
pub fn frame(level: &Level, area: Size, screen: Size) -> Frame {
  let blocks = blocks(level);
  let title = Shown::new(&level.title);
  // Every line of the first layout counts for the box's width and height.
  let asked = lay_out(&blocks, content_width(area), usize::MAX);
  let wanted = box_size(&asked, &title, area);
  let size = Size {
    columns: wanted.columns.min(screen.columns),
    lines: wanted.lines.min(screen.lines),
  };
  let lines = if size.columns == wanted.columns {
    asked
  } else {
    lay_out(&blocks, content_width(size), usize::from(size.lines) + 1)
  };
  Frame {
    wanted,
    size,
    lines: render(lines, &title, size),
  }
}

/// A non-empty section as drawn: its header, if any, and its rows, the plain ones before the group ones, each kind
/// in declared order.
struct Block<'a> {
  header: Option<Shown<'a>>,
  rows: Vec<ShownRow<'a>>,
}

/// A row as drawn: its key and description as they reach the terminal, each with its cells ([`Shown`]).
struct ShownRow<'a> {
  key: Shown<'a>,
  desc: Shown<'a>,
  group: bool,
}

impl<'a> ShownRow<'a> {
  fn of(row: &'a Row) -> Self {
    Self {
      key: Shown::new(&row.key),
      desc: Shown::new(&row.desc),
      group: row.group,
    }
  }
}

/// One line of a column of blocks.
#[derive(Clone, Copy)]
enum ColumnLine<'a> {
  Header(&'a Shown<'a>),
  Row(&'a ShownRow<'a>),
  /// Between two blocks in one column.
  Blank,
}

/// How a level's rows share a width: the cells of the widest description shown, how many columns fit side by side,
/// and the width itself.
struct Geometry {
  /// 0 when no description shows: a row is its key alone.
  desc: Cells,
  columns: usize,
  width: Cells,
}

/// One column's widths: its widest key, its widest description shown, and the column itself.
#[derive(Clone, Copy)]
struct Widths {
  key: Cells,
  desc: Cells,
  column: Cells,
}

/// The level's non-empty sections, in order.
fn blocks(level: &Level) -> Vec<Block<'_>> {
  level
    .sections
    .iter()
    .filter(|section| !section.rows.is_empty())
    .map(|section| {
      let plain = section.rows.iter().filter(|row| !row.group);
      let groups = section.rows.iter().filter(|row| row.group);
      Block {
        header: section.header.as_deref().map(Shown::new),
        rows: plain.chain(groups).map(ShownRow::of).collect(),
      }
    })
    .collect()
}

/// `blocks` laid out `content` cells wide, as content lines, none wider than `content` unless no description shows
/// and a key is wider; at most `most` of them: the most lines a box of this layout shows, and one to tell that more
/// follow.
fn lay_out(blocks: &[Block<'_>], content: Cells, most: usize) -> Vec<Line> {
  if blocks.is_empty() {
    return Vec::new();
  }
  let geometry = geometry(blocks, content.max(1));
  let columns = pack(blocks, geometry.columns);
  let widths: Vec<Widths> = columns.iter().map(|column| widths(column, &geometry)).collect();
  draw(&columns, &widths, geometry.desc > 0, most)
}

/// How `blocks` share `content` cells: the which-key.nvim count of columns as wide as the widest row (or header)
/// that fit with a gutter between them, at most one per row; one column of keys alone when no description fits.
fn geometry(blocks: &[Block<'_>], content: Cells) -> Geometry {
  let rows = || blocks.iter().flat_map(|block| block.rows.iter());
  let fixed = rows().map(key_width).max().unwrap_or(0) + SEPARATOR_SHOWN.cells();
  let Some(room) = content.checked_sub(fixed).filter(|&room| room > 0) else {
    return Geometry {
      desc: 0,
      columns: 1,
      width: content,
    };
  };
  let widest = Widths::of(
    rows(),
    blocks.iter().filter_map(|block| block.header.as_ref()),
    room,
    content,
  );
  let gutter = GUTTER_SHOWN.cells();
  let fit = (content + gutter) / (widest.column + gutter);
  Geometry {
    desc: widest.desc,
    columns: fit.clamp(1, rows().count()),
    width: content,
  }
}

/// `blocks` packed into at most `count` columns, column first, as short as they pack: the shortest column height,
/// from the most lines a column must hold up to all of them in one column, at which they fit.
fn pack<'a>(blocks: &'a [Block<'_>], count: usize) -> Vec<Vec<ColumnLine<'a>>> {
  let total: usize = blocks
    .iter()
    .map(|block| block.rows.len() + usize::from(block.header.is_some()))
    .sum();
  let tallest = blocks
    .iter()
    .filter(|block| block.header.is_some())
    .map(|block| block.rows.len() + 1)
    .max()
    .unwrap_or(0);
  let lowest = total.div_ceil(count).max(tallest).max(1);
  let one_column = total + blocks.len() - 1;
  (lowest..one_column)
    .map(|height| columns(blocks, height))
    .find(|columns| columns.len() <= count)
    .unwrap_or_else(|| columns(blocks, one_column))
}

/// `blocks` filled into columns of `height` lines, column first: a block with a header moves whole to a new column
/// when it does not fit below what the column holds; headerless rows flow one by one; a blank line goes before a
/// block that starts below another in the same column.
fn columns<'a>(blocks: &'a [Block<'_>], height: usize) -> Vec<Vec<ColumnLine<'a>>> {
  let mut filled = Filled {
    full: Vec::new(),
    last: Vec::new(),
    height,
  };
  for block in blocks {
    if let Some(header) = block.header.as_ref() {
      if !filled.last.is_empty() && filled.last.len() + 2 + block.rows.len() > height {
        filled.next_column();
      }
      filled.put(ColumnLine::Header(header), true);
      for row in &block.rows {
        filled.put(ColumnLine::Row(row), false);
      }
    } else {
      for (index, row) in block.rows.iter().enumerate() {
        filled.put(ColumnLine::Row(row), index == 0);
      }
    }
  }
  filled.full.push(filled.last);
  filled.full
}

/// Columns being filled: the full ones, the last one, and the height each may reach.
struct Filled<'a> {
  full: Vec<Vec<ColumnLine<'a>>>,
  last: Vec<ColumnLine<'a>>,
  height: usize,
}

impl<'a> Filled<'a> {
  fn next_column(&mut self) {
    self.full.push(std::mem::take(&mut self.last));
  }

  /// `line` at the end of the last column, a blank line before it when it starts a block below another, or at the
  /// top of a new column when it does not fit.
  fn put(&mut self, line: ColumnLine<'a>, starts_block: bool) {
    let gap = usize::from(starts_block && !self.last.is_empty());
    if !self.last.is_empty() && self.last.len() + gap + 1 > self.height {
      self.next_column();
    } else if gap == 1 {
      self.last.push(ColumnLine::Blank);
    }
    self.last.push(line);
  }
}

/// `column`'s widths: as wide as its own rows, its descriptions no wider than `geometry` shows them, and at least as
/// wide as its widest header within the width.
fn widths(column: &[ColumnLine<'_>], geometry: &Geometry) -> Widths {
  let rows = column.iter().filter_map(|line| match line {
    ColumnLine::Row(row) => Some(*row),
    ColumnLine::Header(_) | ColumnLine::Blank => None,
  });
  let headers = column.iter().filter_map(|line| match line {
    ColumnLine::Header(header) => Some(*header),
    ColumnLine::Row(_) | ColumnLine::Blank => None,
  });
  Widths::of(rows, headers, geometry.desc, geometry.width)
}

impl Widths {
  /// The widths of `rows` under `headers`: the widest key, the widest description cut to `desc_cap`, and the column
  /// as wide as `key  →  desc` (the key alone when `desc_cap` is 0) and at least as wide as its widest header within
  /// `width_cap`.
  fn of<'r, 'a: 'r>(
    rows: impl Iterator<Item = &'r ShownRow<'a>> + Clone,
    headers: impl Iterator<Item = &'r Shown<'a>>,
    desc_cap: Cells,
    width_cap: Cells,
  ) -> Self {
    let key = rows.clone().map(key_width).max().unwrap_or(0);
    let (desc, boxed) = if desc_cap > 0 {
      let desc = rows.map(|row| row.desc.cells()).max().unwrap_or(0).min(desc_cap);
      (desc, key + SEPARATOR_SHOWN.cells() + desc)
    } else {
      (0, key)
    };
    let header = headers.map(Shown::cells).max().unwrap_or(0);
    Self {
      key,
      desc,
      column: boxed.max(header.min(width_cap)),
    }
  }
}

/// The lines of `columns` side by side, each column's line padded to its width and followed by the gutter, but for
/// the last column the line reaches, and trailing spaces dropped; the first `most` lines only.
fn draw(columns: &[Vec<ColumnLine<'_>>], widths: &[Widths], descriptions: bool, most: usize) -> Vec<Line> {
  let height = columns.iter().map(Vec::len).max().unwrap_or(0).min(most);
  // A cell takes at least a byte. With no description shown nothing is reserved: the rows are keys alone and their
  // widest may be far wider than the box, so a reserve of it on every line would cost the rows times that key (3,000
  // rows beside a key of 1,000,000 cells: 2.9 GB and 8 s, against 6 MB and 0.01 s); such a line grows as its parts
  // come, mostly one key pushed whole.
  // Room for the frame too, which [`fitted`] adds in place, and for the separator's bytes.
  let least_bytes: usize = FRAME_BYTES
    + if descriptions {
      widths
        .iter()
        .map(|column_widths| column_widths.column + GUTTER.len() + SEPARATOR.len())
        .sum()
    } else {
      0
    };
  (0..height)
    .map(|index| {
      // Every line below the tallest column's height is reached by some column.
      let reached = columns.iter().rposition(|column| index < column.len()).unwrap_or(0);
      // A column's share of a line is at most four runs: a key, then plain, a description, then plain; and the frame
      // adds four.
      let mut text = Line::with_capacity(least_bytes, 4 * (reached + 1) + 4);
      for (position, (column, column_widths)) in columns.iter().zip(widths).enumerate().take(reached + 1) {
        let before = text.cells();
        if let Some(line) = column.get(index) {
          push_cell(&mut text, *line, *column_widths, descriptions);
        }
        if position < reached {
          // Exact: a column's share of a line takes at most its width (a header cut to it; a row's key, or with
          // descriptions shown the key padded to the widest key, the separator and a description cut to the widest
          // shown).
          text.pad((before + column_widths.column).saturating_sub(text.cells()));
          text.push(Role::Plain, &GUTTER_SHOWN);
        }
      }
      text.trimmed()
    })
    .collect()
}

/// One column's share of a line: a header cut to the column, a row, or nothing.
fn push_cell(text: &mut Line, line: ColumnLine<'_>, widths: Widths, descriptions: bool) {
  match line {
    ColumnLine::Header(header) => text.push_cut(Role::Header, header, widths.column),
    ColumnLine::Row(row) => push_row(text, row, widths, descriptions),
    ColumnLine::Blank => {}
  }
}

/// The cells `row`'s key takes, its group mark included.
fn key_width(row: &ShownRow<'_>) -> Cells {
  row.key.cells() + Cells::from(row.group)
}

/// `+key  →  desc` for a group row, `key  →  desc` for another, the key padded to the column's widest and the
/// description cut to the column's; the key alone, unpadded, when no description shows: [`draw`] pads a column's
/// share of a line to its width when a gutter follows, and trims the line's end.
fn push_row(text: &mut Line, row: &ShownRow<'_>, widths: Widths, descriptions: bool) {
  if row.group {
    text.push_glyph(Role::Key, GROUP_MARK, 1);
  }
  text.push(Role::Key, &row.key);
  if descriptions {
    // Exact: `widths.key` is the widest key of the row's column.
    text.pad(widths.key.saturating_sub(key_width(row)));
    text.push(Role::Plain, &SEPARATOR_SHOWN);
    text.push_cut(Role::Description, &row.desc, widths.desc);
  }
}

/// Whether a box of `size` has room for its frame around at least one cell.
const fn has_frame(size: Size) -> bool {
  size.columns > FRAME_COLUMNS && size.lines > FRAME_LINES
}

/// The columns the lines get in a box of `size`.
fn content_width(size: Size) -> Cells {
  Cells::from(if has_frame(size) {
    size.columns - FRAME_COLUMNS
  } else {
    size.columns
  })
}

/// The box `lines` need under `title`: the widest line and the frame, or the title and its edge, by the lines and
/// the frame; no larger than `area`. Here alone widths meet the box's type, clamped to `area`.
fn box_size(lines: &[Line], title: &Shown<'_>, area: Size) -> Size {
  let widest = lines.iter().map(Line::cells).max().unwrap_or(0);
  let needed_columns = (widest + Cells::from(FRAME_COLUMNS)).max(title.cells() + Cells::from(TITLE_EDGE));
  let needed_lines = lines.len().max(1) + usize::from(FRAME_LINES);
  Size {
    columns: u16::try_from(needed_columns).map_or(area.columns, |needed| needed.min(area.columns)),
    lines: u16::try_from(needed_lines).map_or(area.lines, |needed| needed.min(area.lines)),
  }
}

/// The box of `size` showing `lines` under `title`: framed when it has room, else the lines alone; each line cut or
/// padded to the box, the last one that fits a `…` when more lines follow.
fn render(lines: Vec<Line>, title: &Shown<'_>, size: Size) -> Vec<Line> {
  if !has_frame(size) {
    return body(lines, content_width(size), size.lines, false).collect();
  }
  let mut boxed = Vec::with_capacity(usize::from(size.lines));
  boxed.push(top_edge(title, size.columns));
  boxed.extend(body(lines, content_width(size), size.lines - FRAME_LINES, true));
  boxed.push(edge(('╰', '╯'), size.columns));
  boxed
}

/// The `…` line standing for the lines a box has no room for.
static MORE: LazyLock<Line> = LazyLock::new(|| {
  let mut more = Line::with_capacity(Shown::ELLIPSIS.text().len(), 1);
  more.push(Role::Plain, &Shown::ELLIPSIS);
  more
});

/// `count` lines of `columns` cells, each between the frame's sides when `framed`: `lines`, each cut with `…` or
/// padded to fit, then blank lines; when `lines` are more than `count`, the first `count - 1` of them and a `…` line.
fn body(mut lines: Vec<Line>, columns: Cells, count: u16, framed: bool) -> impl Iterator<Item = Line> {
  let count = usize::from(count);
  let more = lines.len() > count;
  let shown = if more { count.saturating_sub(1) } else { lines.len() };
  lines.truncate(shown);
  lines
    .into_iter()
    .map(move |line| fitted(line, columns, framed))
    .chain(more.then(|| fitted(copied(&MORE, columns), columns, framed)))
    .chain(std::iter::repeat_with(move || {
      fitted(copied(&Line::EMPTY, columns), columns, framed)
    }))
    .take(count)
}

/// `line` padded to `columns` cells in place, its text and runs not copied, or cut with `…` into a new line
/// ([`copied`]) when it is wider; then between the frame's sides when `framed`, the one place that draws them. The
/// measured gain (release build, the Chord spec's root level at 200x60, best of 4 runs of 40,000 frames): 5.3 µs a frame,
/// against 6.5 µs copying every framed line into a new one.
fn fitted(mut line: Line, columns: Cells, framed: bool) -> Line {
  match columns.checked_sub(line.cells()) {
    Some(padding) => line.pad(padding),
    None => line = copied(&line, columns),
  }
  if framed {
    line.push_front_glyph(Role::Plain, ' ');
    line.push_front_glyph(Role::Frame, '│');
    line.pad(1);
    line.push_glyph(Role::Frame, '│', 1);
  }
  line
}

/// `line` cut with `…` or padded to `columns` cells ([`Line::push_fit`]) into a new line with room for the frame's
/// sides, which [`fitted`] adds.
fn copied(line: &Line, columns: Cells) -> Line {
  let mut drawn = Line::with_capacity(line.text().len() + columns + FRAME_BYTES, line.run_count() + 4);
  drawn.push_fit(line, columns);
  drawn
}

/// `╭─ <title> ───╮`, the title cut with `…` to fit; without it when nothing of it fits. All of it but the title is
/// the frame's, the spaces around the title too.
fn top_edge(title: &Shown<'_>, columns: u16) -> Line {
  let room = Cells::from(columns.saturating_sub(TITLE_EDGE));
  if room == 0 {
    return edge(('╭', '╮'), columns);
  }
  // Each box-drawing character takes 3 bytes.
  let mut top = Line::with_capacity(title.text().len() + 3 * usize::from(columns), 3);
  top.push_glyph(Role::Frame, '╭', 1);
  top.push_glyph(Role::Frame, '─', 1);
  top.push_glyph(Role::Frame, ' ', 1);
  let before = top.cells();
  top.push_cut(Role::Title, title, room);
  // Exact: the title cut to `room` takes at most `room`.
  let fill = (before + room + 1).saturating_sub(top.cells());
  top.push_glyph(Role::Frame, ' ', 1);
  top.push_glyph(Role::Frame, '─', fill);
  top.push_glyph(Role::Frame, '╮', 1);
  top
}

/// An edge of the frame `columns` cells wide between its `corners`, with no title: all of it the frame's.
fn edge(corners: (char, char), columns: u16) -> Line {
  let (left, right) = corners;
  let mut edge = Line::with_capacity(3 * usize::from(columns), 1);
  edge.push_glyph(Role::Frame, left, 1);
  edge.push_glyph(Role::Frame, '─', usize::from(columns - 2));
  edge.push_glyph(Role::Frame, right, 1);
  edge
}

#[cfg(test)]
mod tests {
  use super::*;
  use crate::level::{Row, Section, VERSION, parse_level};

  /// A section's rows as `(key, desc, group)`.
  type Rows = &'static [(&'static str, &'static str, bool)];
  /// A level's sections, each as `(header, rows)`.
  type Sections = &'static [(Option<&'static str>, Rows)];

  /// The cells `text` takes on kitty's screen, by the rule ([`Shown`]).
  fn cells(text: &str) -> u16 {
    u16::try_from(Shown::new(text).cells()).expect("a drawn line fits a box")
  }

  /// A level titled `title` of `sections`, each as `(header, rows)`.
  fn titled(title: &str, sections: &[(Option<&str>, Rows)]) -> Level {
    Level {
      version: VERSION,
      title: title.to_owned(),
      sections: sections
        .iter()
        .map(|&(header, rows)| Section {
          header: header.map(str::to_owned),
          rows: rows
            .iter()
            .map(|&(key, desc, group)| Row {
              key: key.to_owned(),
              desc: desc.to_owned(),
              group,
            })
            .collect(),
        })
        .collect(),
    }
  }

  /// A level titled `which-key` of `sections`, each as `(header, rows)`.
  fn level_of(sections: &[(Option<&str>, Rows)]) -> Level {
    titled("which-key", sections)
  }

  fn sample() -> Level {
    level_of(&[(
      None,
      &[
        ("|", "split vertical", false),
        ("x", "close tab", false),
        ("gt", "+tools", false),
      ],
    )])
  }

  const AREA: Size = Size { columns: 80, lines: 24 };

  /// The box for `level` in `area` on an overlay of the box's own size, as the float host gives it.
  fn asked(level: &Level, area: Size) -> Frame {
    frame(level, area, area)
  }

  /// The texts of `framed`'s lines, their roles left out.
  fn texts(framed: &Frame) -> Vec<&str> {
    framed.lines.iter().map(Line::text).collect()
  }

  /// `line`'s roles as it takes the screen, one letter per cell: `f`rame, `t`itle, `h`eader, `k`ey, `d`escription,
  /// `p`lain.
  fn roles(line: &Line) -> String {
    line
      .spans()
      .map(|span| {
        let letter = match span.role {
          Role::Frame => "f",
          Role::Title => "t",
          Role::Header => "h",
          Role::Key => "k",
          Role::Description => "d",
          Role::Plain => "p",
        };
        letter.repeat(span.cells)
      })
      .collect()
  }

  /// Every line of `framed` as its roles.
  fn box_roles(framed: &Frame) -> Vec<String> {
    framed.lines.iter().map(roles).collect()
  }

  /// Roles spelled as runs of one letter each.
  fn spelled(runs: &[(char, usize)]) -> String {
    runs
      .iter()
      .map(|&(letter, cells)| letter.to_string().repeat(cells))
      .collect()
  }

  #[test]
  fn a_level_that_fits_packs_its_rows_into_columns_in_a_box_as_small_as_they_are() {
    let size = Size { columns: 58, lines: 3 };
    let framed = asked(&sample(), AREA);
    assert_eq!((framed.wanted, framed.size), (size, size));
    assert_eq!(
      texts(&framed),
      [
        "╭─ which-key ────────────────────────────────────────────╮",
        "│ |  →  split vertical │ x  →  close tab │ gt  →  +tools │",
        "╰────────────────────────────────────────────────────────╯",
      ]
    );
  }

  #[test]
  fn a_short_level_is_as_wide_as_its_title_needs() {
    // A box wider than its lines (here by the title) pads them.
    let framed = asked(&level_of(&[(None, &[("z", "z", false)])]), AREA);
    assert_eq!(framed.size, Size { columns: 15, lines: 3 });
    assert_eq!(framed.lines[0].text(), "╭─ which-key ─╮");
    assert_eq!(framed.lines[1].text(), "│ z  →  z     │");
  }

  #[test]
  fn rows_that_do_not_fit_the_area_end_in_an_ellipsis_line_and_their_descriptions_are_cut() {
    let framed = asked(&sample(), Size { columns: 16, lines: 4 });
    assert_eq!(
      texts(&framed),
      [
        "╭─ which-key ──╮",
        "│ |   →  spli… │",
        "│ …            │",
        "╰──────────────╯"
      ]
    );
    // The cut description keeps its `…`; the line standing for the lines not shown is plain.
    assert_eq!(
      box_roles(&framed),
      [
        spelled(&[('f', 3), ('t', 9), ('f', 4)]),
        spelled(&[('f', 1), ('p', 1), ('k', 1), ('p', 6), ('d', 5), ('p', 1), ('f', 1)]),
        spelled(&[('f', 1), ('p', 14), ('f', 1)]),
        spelled(&[('f', 16)]),
      ]
    );
  }

  #[test]
  fn the_title_is_cut_with_an_ellipsis_and_left_out_when_none_of_it_fits() {
    let cut_title = asked(&sample(), Size { columns: 10, lines: 5 });
    assert_eq!(cut_title.lines[0].text(), "╭─ whi… ─╮");
    assert_eq!(roles(&cut_title.lines[0]), spelled(&[('f', 3), ('t', 4), ('f', 3)]));
    let no_title = asked(&sample(), Size { columns: 6, lines: 5 });
    assert_eq!(no_title.lines[0].text(), "╭────╮");
    assert_eq!(roles(&no_title.lines[0]), spelled(&[('f', 6)]));
  }

  #[test]
  fn a_box_too_small_for_its_frame_shows_its_rows_unframed() {
    let unframed = asked(&sample(), Size { columns: 5, lines: 2 });
    assert_eq!(texts(&unframed), ["|    ", "…    "]);
    assert_eq!(box_roles(&unframed), ["kpppp", "ppppp"]);
  }

  #[test]
  fn wide_characters_are_counted_by_their_cells() {
    let framed = asked(
      &level_of(&[(None, &[("日", "本語 text", false)])]),
      Size { columns: 14, lines: 3 },
    );
    assert_eq!(framed.lines[0].text(), "╭─ which-k… ─╮");
    assert_eq!(framed.lines[1].text(), "│ 日  →  本… │");
    assert_eq!(
      roles(&framed.lines[1]),
      spelled(&[('f', 1), ('p', 1), ('k', 2), ('p', 5), ('d', 3), ('p', 1), ('f', 1)])
    );
    let every_line_fills_the_box = framed
      .lines
      .iter()
      .all(|line| cells(line.text()) == framed.size.columns);
    assert!(every_line_fills_the_box, "{framed:?}");
  }

  #[test]
  fn the_box_widens_for_a_title_longer_than_its_rows() {
    let framed = asked(
      &titled("which-key g w x", &[(None, &[("a", "", false)])]),
      Size {
        columns: 200,
        lines: 60,
      },
    );
    assert_eq!(
      texts(&framed),
      [
        "╭─ which-key g w x ─╮",
        "│ a                 │",
        "╰───────────────────╯"
      ]
    );
  }

  #[test]
  fn the_title_is_cut_to_the_box() {
    let framed = asked(
      &titled("which-key g w", &[(None, &[("a", "", false)])]),
      Size { columns: 10, lines: 3 },
    );
    assert_eq!(texts(&framed), ["╭─ whi… ─╮", "│ a      │", "╰────────╯"]);
  }

  #[test]
  fn the_box_is_clamped_to_the_area_its_descriptions_cut_and_its_last_line_an_ellipsis() {
    let desc = "x".repeat(300);
    let level = Level {
      version: VERSION,
      title: "which-key".to_owned(),
      sections: vec![Section {
        header: None,
        rows: (0..100)
          .map(|index| Row {
            key: format!("k{index}"),
            desc: desc.clone(),
            group: false,
          })
          .collect(),
      }],
    };
    let area = Size { columns: 80, lines: 20 };
    let framed = asked(&level, area);
    assert_eq!((framed.wanted, framed.size), (area, area));
    assert_eq!(framed.lines[1].text(), format!("│ k0   →  {}… │", "x".repeat(67)));
    assert_eq!(framed.lines[17].text(), format!("│ k16  →  {}… │", "x".repeat(67)));
    assert_eq!(framed.lines[18].text(), format!("│ …{} │", " ".repeat(75)));
  }

  #[test]
  fn the_box_is_its_lines_and_the_frame() {
    let framed = asked(
      &titled("t", &[(None, &[("a", "one", false), ("bb", "two", false)])]),
      Size { columns: 20, lines: 60 },
    );
    assert_eq!(
      framed.size,
      Size {
        columns: 10 + FRAME_COLUMNS,
        lines: 2 + FRAME_LINES
      }
    );
    assert_eq!(
      texts(&framed),
      ["╭─ t ────────╮", "│ a   →  one │", "│ bb  →  two │", "╰────────────╯"]
    );
  }

  /// Two rows that pack into two columns in a box 26 columns wide.
  fn two_rows() -> Level {
    level_of(&[(None, &[("a", "one", false), ("bb", "two", false)])])
  }

  #[test]
  fn an_overlay_narrower_than_the_box_asked_for_gets_the_level_laid_out_again_at_its_width() {
    // The lines laid out again are cut and padded to the box drawn, which keeps the height asked for.
    let area = Size {
      columns: 200,
      lines: 60,
    };
    let framed = frame(&two_rows(), area, Size { columns: 20, lines: 8 });
    assert_eq!(framed.wanted, Size { columns: 26, lines: 3 });
    assert_eq!(framed.size, Size { columns: 20, lines: 3 });
    assert_eq!(
      texts(&framed),
      ["╭─ which-key ──────╮", "│ …                │", "╰──────────────────╯"]
    );
  }

  #[test]
  fn an_unframed_box_laid_out_again_keeps_its_last_line_for_the_lines_not_shown() {
    // Unframed, no frame's lines hide a second layout one line short: the `…` line would be lost.
    let level = level_of(&[(
      None,
      &[("a", "one", false), ("bb", "two", false), ("c", "three", false)],
    )]);
    let area = Size {
      columns: 200,
      lines: 60,
    };
    let framed = frame(&level, area, Size { columns: 20, lines: 2 });
    assert_eq!(framed.size, Size { columns: 20, lines: 2 });
    assert_eq!(texts(&framed), ["a   →  one          ", "…                   "]);
  }

  #[test]
  fn a_line_past_the_areas_height_still_counts_for_the_box_asked_for() {
    // The box is as wide as the level's widest line, shown or not.
    let level = level_of(&[(
      None,
      &[
        ("a", "one", false),
        ("b", "two", false),
        ("c", "a far longer description", false),
      ],
    )]);
    let area = Size { columns: 40, lines: 1 };
    assert_eq!(asked(&level, area).wanted, Size { columns: 34, lines: 1 });
  }

  #[test]
  fn an_overlay_as_wide_as_the_box_asked_for_keeps_its_layout() {
    let area = Size {
      columns: 200,
      lines: 60,
    };
    let framed = frame(&two_rows(), area, Size { columns: 26, lines: 2 });
    assert_eq!(
      texts(&framed),
      ["a  →  one │ bb  →  two    ", "                          "]
    );
  }

  #[test]
  fn laid_out_again_at_its_own_box_width_a_level_can_pack_fewer_columns() {
    // What makes the table's row at 204 columns tell a box drawn in the layout asked with from one laid out again.
    let area = Size {
      columns: 204,
      lines: 100,
    };
    let level = level_of(&[(None, FLAT)]);
    let first = asked(&level, area);
    assert_ne!(asked(&level, first.wanted).lines, first.lines);
  }

  /// A level like the Chord spec's root (`kittens/which_key_spec.py` when issue 19 was built, through the launcher's level
  /// encoder): a copy, not held equal to the Chord spec.
  const ROOT_AT_ISSUE_19: &str = include_str!("../tests/fixtures/root-level-at-issue-19.json");

  #[test]
  fn the_box_asked_for_holds_the_whole_of_a_level_like_the_chord_specs_root() {
    let level = parse_level(ROOT_AT_ISSUE_19).expect("the fixture parses");
    for (area, size) in [((200, 60), (147, 13)), ((120, 40), (83, 22)), ((80, 40), (58, 32))] {
      let area = Size {
        columns: area.0,
        lines: area.1,
      };
      let framed = asked(&level, area);
      assert_eq!(
        framed.size,
        Size {
          columns: size.0,
          lines: size.1
        },
        "{area:?}"
      );
      assert!(
        framed.lines.iter().all(|line| !line.text().starts_with("│ … ")),
        "the level was cut at {area:?}: {framed:#?}"
      );
    }
  }

  /// One input of the layout and box table, as the box Rust draws for it.
  struct Case {
    /// What the case checks of this input's layout or box.
    checks: &'static [&'static str],
    sections: Sections,
    /// The largest box the float host offers: the layout width and the frame's 4 columns.
    area: Size,
    /// The box asked for and drawn, every line.
    lines: &'static [&'static str],
  }

  /// A test Chord spec's root, keys in display form: three plain rows in a
  /// deliberately non-alphabetical order, then the group `w`.
  const FIXTURE: Rows = &[
    ("c", "close window", false),
    ("|", "split vertical", false),
    ("-", "split horizontal", false),
    ("w", "window", true),
  ];

  /// A headerless flat layout: nine rows, every third a group.
  const FLAT: Rows = &[
    ("k0", "desc 0", true),
    ("k1", "desc 1", false),
    ("k2", "desc 2", false),
    ("k3", "desc 3", true),
    ("k4", "desc 4", false),
    ("k5", "desc 5", false),
    ("k6", "desc 6", true),
    ("k7", "desc 7", false),
    ("k8", "desc 8", false),
  ];

  /// Six rows, for the threshold from one column to two.
  const PACKED_SIX: Rows = &[
    ("k0", "desc", false),
    ("k1", "desc", false),
    ("k2", "desc", false),
    ("k3", "desc", false),
    ("k4", "desc", false),
    ("k5", "desc", false),
  ];

  /// Twelve rows, for the column count.
  const PACKED_TWELVE: Rows = &[
    ("k0", "desc", false),
    ("k1", "desc", false),
    ("k2", "desc", false),
    ("k3", "desc", false),
    ("k4", "desc", false),
    ("k5", "desc", false),
    ("k6", "desc", false),
    ("k7", "desc", false),
    ("k8", "desc", false),
    ("k9", "desc", false),
    ("k10", "desc", false),
    ("k11", "desc", false),
  ];

  /// Three headed sections of three, two and four rows.
  const HEADED: Sections = &[
    (Some("A"), &[("a0", "d", false), ("a1", "d", false), ("a2", "d", false)]),
    (Some("B"), &[("b0", "d", false), ("b1", "d", false)]),
    (
      Some("C"),
      &[
        ("c0", "d", false),
        ("c1", "d", false),
        ("c2", "d", false),
        ("c3", "d", false),
      ],
    ),
  ];

  /// Five headerless rows before a headed section.
  const BESIDE_SECTIONS: Sections = &[
    (
      None,
      &[
        ("f0", "d", false),
        ("f1", "d", false),
        ("f2", "d", false),
        ("f3", "d", false),
        ("f4", "d", false),
      ],
    ),
    (Some("A"), &[("a0", "d", false), ("a1", "d", false), ("a2", "d", false)]),
  ];

  /// A header longer than any row, over two rows, then a short section.
  const LONG_HEADER: Sections = &[
    (
      Some("A header longer than any row"),
      &[("a0", "d", false), ("a1", "d", false)],
    ),
    (Some("B"), &[("b0", "d", false)]),
  ];

  const CASES: &[Case] = &[
    Case {
      checks: &[
        "declared order within classes",
        "groups sorted after plain order preserved",
        "key column aligned",
        "group label prefixed and named",
        "leaf shows description",
      ],
      sections: &[(None, FIXTURE)],
      area: Size {
        columns: 44,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────────╮",
        "│ c   →  close window     │",
        "│ |   →  split vertical   │",
        "│ -   →  split horizontal │",
        "│ +w  →  window           │",
        "╰─────────────────────────╯",
      ],
    },
    Case {
      checks: &[
        "separator aligned wide width",
        "group row last in reading order",
        "declared order in traversal",
      ],
      sections: &[(None, FIXTURE)],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────────────────────╮",
        "│ c  →  close window   │ -   →  split horizontal │",
        "│ |  →  split vertical │ +w  →  window           │",
        "╰────────────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &[
        "group declared first lands after plain",
        "groups after plain with interleaved input",
      ],
      sections: &[(
        None,
        &[
          ("w", "window", true),
          ("c", "close window", false),
          ("|", "split vertical", false),
        ],
      )],
      area: Size {
        columns: 44,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ───────────╮",
        "│ c   →  close window   │",
        "│ |   →  split vertical │",
        "│ +w  →  window         │",
        "╰───────────────────────╯",
      ],
    },
    Case {
      checks: &["separator aligned wide width, two sections at 80"],
      sections: &[(Some("Windows"), FIXTURE), (Some("Tabs"), &[("x", "close tab", false)])],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ───────────────────────────────╮",
        "│ Windows                 │ Tabs            │",
        "│ c   →  close window     │ x  →  close tab │",
        "│ |   →  split vertical                     │",
        "│ -   →  split horizontal                   │",
        "│ +w  →  window                             │",
        "╰───────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["separator aligned wide width, two sections at 40"],
      sections: &[(Some("Windows"), FIXTURE), (Some("Tabs"), &[("x", "close tab", false)])],
      area: Size {
        columns: 44,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────────╮",
        "│ Windows                 │",
        "│ c   →  close window     │",
        "│ |   →  split vertical   │",
        "│ -   →  split horizontal │",
        "│ +w  →  window           │",
        "│                         │",
        "│ Tabs                    │",
        "│ x   →  close tab        │",
        "╰─────────────────────────╯",
      ],
    },
    Case {
      checks: &["groups last even when multicolumn"],
      sections: &[(
        None,
        &[
          ("p0", "d", false),
          ("p1", "d", false),
          ("p2", "d", false),
          ("p3", "d", false),
          ("g0", "grp", true),
          ("g1", "grp", true),
        ],
      )],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ───────────────────────╮",
        "│ p0  →  d │ p2  →  d │ +g0  →  grp │",
        "│ p1  →  d │ p3  →  d │ +g1  →  grp │",
        "╰───────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["empty", "empty sections dropped, no sections"],
      sections: &[],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &["╭─ which-key ─╮", "│             │", "╰─────────────╯"],
    },
    Case {
      checks: &["group prefix and display key"],
      sections: &[(None, &[("|", "split vertical", false), ("w", "window", true)])],
      area: Size {
        columns: 44,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ───────────╮",
        "│ |   →  split vertical │",
        "│ +w  →  window         │",
        "╰───────────────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 5"],
      sections: &[(None, FLAT)],
      area: Size { columns: 9, lines: 100 },
      lines: &[
        "╭─ wh… ─╮",
        "│ k1    │",
        "│ k2    │",
        "│ k4    │",
        "│ k5    │",
        "│ k7    │",
        "│ k8    │",
        "│ +k0   │",
        "│ +k3   │",
        "│ +k6   │",
        "╰───────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 12"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 16,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ──╮",
        "│ k1   →  des… │",
        "│ k2   →  des… │",
        "│ k4   →  des… │",
        "│ k5   →  des… │",
        "│ k7   →  des… │",
        "│ k8   →  des… │",
        "│ +k0  →  des… │",
        "│ +k3  →  des… │",
        "│ +k6  →  des… │",
        "╰──────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 20"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 24,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────╮",
        "│ k1   →  desc 1 │",
        "│ k2   →  desc 2 │",
        "│ k4   →  desc 4 │",
        "│ k5   →  desc 5 │",
        "│ k7   →  desc 7 │",
        "│ k8   →  desc 8 │",
        "│ +k0  →  desc 0 │",
        "│ +k3  →  desc 3 │",
        "│ +k6  →  desc 6 │",
        "╰────────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 33"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 37,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────╮",
        "│ k1  →  desc 1 │ k8   →  desc 8 │",
        "│ k2  →  desc 2 │ +k0  →  desc 0 │",
        "│ k4  →  desc 4 │ +k3  →  desc 3 │",
        "│ k5  →  desc 5 │ +k6  →  desc 6 │",
        "│ k7  →  desc 7                  │",
        "╰────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 40"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 44,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────╮",
        "│ k1  →  desc 1 │ k8   →  desc 8 │",
        "│ k2  →  desc 2 │ +k0  →  desc 0 │",
        "│ k4  →  desc 4 │ +k3  →  desc 3 │",
        "│ k5  →  desc 5 │ +k6  →  desc 6 │",
        "│ k7  →  desc 7                  │",
        "╰────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 80"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────────────────────╮",
        "│ k1  →  desc 1 │ k5  →  desc 5 │ +k0  →  desc 0 │",
        "│ k2  →  desc 2 │ k7  →  desc 7 │ +k3  →  desc 3 │",
        "│ k4  →  desc 4 │ k8  →  desc 8 │ +k6  →  desc 6 │",
        "╰────────────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["flat layout is the headerless special case, width 200"],
      sections: &[(None, FLAT)],
      area: Size {
        columns: 204,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮",
        "│ k1  →  desc 1 │ k2  →  desc 2 │ k4  →  desc 4 │ k5  →  desc 5 │ k7  →  desc 7 │ k8  →  desc 8 │ +k0  →  desc 0 │ +k3  →  desc 3 │ +k6  →  desc 6 │",
        "╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["single column when only one fits"],
      sections: &[(
        None,
        &[
          ("k0", "desc", false),
          ("k1", "desc", false),
          ("k2", "desc", false),
          ("k3", "desc", false),
          ("k4", "desc", false),
        ],
      )],
      area: Size {
        columns: 15,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─╮",
        "│ k0  →  desc │",
        "│ k1  →  desc │",
        "│ k2  →  desc │",
        "│ k3  →  desc │",
        "│ k4  →  desc │",
        "╰─────────────╯",
      ],
    },
    Case {
      checks: &["packing threshold, just below two boxes"],
      sections: &[(None, PACKED_SIX)],
      area: Size {
        columns: 28,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─╮",
        "│ k0  →  desc │",
        "│ k1  →  desc │",
        "│ k2  →  desc │",
        "│ k3  →  desc │",
        "│ k4  →  desc │",
        "│ k5  →  desc │",
        "╰─────────────╯",
      ],
    },
    Case {
      checks: &["packing threshold, exactly two boxes", "column first fill order"],
      sections: &[(None, PACKED_SIX)],
      area: Size {
        columns: 29,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ───────────────╮",
        "│ k0  →  desc │ k3  →  desc │",
        "│ k1  →  desc │ k4  →  desc │",
        "│ k2  →  desc │ k5  →  desc │",
        "╰───────────────────────────╯",
      ],
    },
    Case {
      checks: &["box count formula, box_count=1"],
      sections: &[(None, PACKED_TWELVE)],
      area: Size {
        columns: 16,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ──╮",
        "│ k0   →  desc │",
        "│ k1   →  desc │",
        "│ k2   →  desc │",
        "│ k3   →  desc │",
        "│ k4   →  desc │",
        "│ k5   →  desc │",
        "│ k6   →  desc │",
        "│ k7   →  desc │",
        "│ k8   →  desc │",
        "│ k9   →  desc │",
        "│ k10  →  desc │",
        "│ k11  →  desc │",
        "╰──────────────╯",
      ],
    },
    Case {
      checks: &["box count formula, box_count=2"],
      sections: &[(None, PACKED_TWELVE)],
      area: Size {
        columns: 31,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────╮",
        "│ k0  →  desc │ k6   →  desc │",
        "│ k1  →  desc │ k7   →  desc │",
        "│ k2  →  desc │ k8   →  desc │",
        "│ k3  →  desc │ k9   →  desc │",
        "│ k4  →  desc │ k10  →  desc │",
        "│ k5  →  desc │ k11  →  desc │",
        "╰────────────────────────────╯",
      ],
    },
    Case {
      checks: &["box count formula, box_count=3"],
      sections: &[(None, PACKED_TWELVE)],
      area: Size {
        columns: 46,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ──────────────────────────────╮",
        "│ k0  →  desc │ k4  →  desc │ k8   →  desc │",
        "│ k1  →  desc │ k5  →  desc │ k9   →  desc │",
        "│ k2  →  desc │ k6  →  desc │ k10  →  desc │",
        "│ k3  →  desc │ k7  →  desc │ k11  →  desc │",
        "╰──────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["box count formula, box_count=4"],
      sections: &[(None, PACKED_TWELVE)],
      area: Size {
        columns: 61,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────────────────────────────╮",
        "│ k0  →  desc │ k3  →  desc │ k6  →  desc │ k9   →  desc │",
        "│ k1  →  desc │ k4  →  desc │ k7  →  desc │ k10  →  desc │",
        "│ k2  →  desc │ k5  →  desc │ k8  →  desc │ k11  →  desc │",
        "╰────────────────────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["narrow terminal truncates not wraps"],
      sections: &[(None, FIXTURE)],
      area: Size {
        columns: 16,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ──╮",
        "│ c   →  clos… │",
        "│ |   →  spli… │",
        "│ -   →  spli… │",
        "│ +w  →  wind… │",
        "╰──────────────╯",
      ],
    },
    Case {
      checks: &["extreme narrow floors to keys, width 2"],
      sections: &[(None, FIXTURE)],
      area: Size { columns: 6, lines: 100 },
      lines: &["╭────╮", "│ c  │", "│ |  │", "│ -  │", "│ +w │", "╰────╯"],
    },
    Case {
      checks: &["extreme narrow floors to keys, width 1: the key `+w` cut, never past the box"],
      sections: &[(None, FIXTURE)],
      area: Size { columns: 5, lines: 100 },
      lines: &["╭───╮", "│ c │", "│ | │", "│ - │", "│ … │", "╰───╯"],
    },
    Case {
      checks: &[
        "each section gets its own column when room",
        "header sgr wraps labels only and is width neutral, its layout",
      ],
      sections: HEADED,
      area: Size {
        columns: 204,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────────────────────╮",
        "│ A        │ B        │ C        │",
        "│ a0  →  d │ b0  →  d │ c0  →  d │",
        "│ a1  →  d │ b1  →  d │ c1  →  d │",
        "│ a2  →  d │          │ c2  →  d │",
        "│          │          │ c3  →  d │",
        "╰────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["labeled section never splits across columns"],
      sections: HEADED,
      area: Size {
        columns: 23,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────╮",
        "│ A        │ C        │",
        "│ a0  →  d │ c0  →  d │",
        "│ a1  →  d │ c1  →  d │",
        "│ a2  →  d │ c2  →  d │",
        "│          │ c3  →  d │",
        "│ B                   │",
        "│ b0  →  d            │",
        "│ b1  →  d            │",
        "╰─────────────────────╯",
      ],
    },
    Case {
      checks: &["labeled section never splits across columns, one column"],
      sections: HEADED,
      area: Size {
        columns: 14,
        lines: 100,
      },
      lines: &[
        "╭─ which-k… ─╮",
        "│ A          │",
        "│ a0  →  d   │",
        "│ a1  →  d   │",
        "│ a2  →  d   │",
        "│            │",
        "│ B          │",
        "│ b0  →  d   │",
        "│ b1  →  d   │",
        "│            │",
        "│ C          │",
        "│ c0  →  d   │",
        "│ c1  →  d   │",
        "│ c2  →  d   │",
        "│ c3  →  d   │",
        "╰────────────╯",
      ],
    },
    Case {
      checks: &["unlabeled rows flow column first beside sections"],
      sections: BESIDE_SECTIONS,
      area: Size {
        columns: 23,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────╮",
        "│ f0  →  d │ A        │",
        "│ f1  →  d │ a0  →  d │",
        "│ f2  →  d │ a1  →  d │",
        "│ f3  →  d │ a2  →  d │",
        "│ f4  →  d            │",
        "╰─────────────────────╯",
      ],
    },
    Case {
      checks: &["unlabeled rows flow column first beside sections, one column"],
      sections: BESIDE_SECTIONS,
      area: Size {
        columns: 14,
        lines: 100,
      },
      lines: &[
        "╭─ which-k… ─╮",
        "│ f0  →  d   │",
        "│ f1  →  d   │",
        "│ f2  →  d   │",
        "│ f3  →  d   │",
        "│ f4  →  d   │",
        "│            │",
        "│ A          │",
        "│ a0  →  d   │",
        "│ a1  →  d   │",
        "│ a2  →  d   │",
        "╰────────────╯",
      ],
    },
    Case {
      checks: &["columns are only as wide as their own rows"],
      sections: &[
        (
          Some("A"),
          &[
            ("a0", "a much longer description", false),
            ("a1", "a much longer description", false),
          ],
        ),
        (Some("B"), &[("b0", "d", false), ("b1", "d", false)]),
      ],
      area: Size {
        columns: 204,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────────────────────────────╮",
        "│ A                                │ B        │",
        "│ a0  →  a much longer description │ b0  →  d │",
        "│ a1  →  a much longer description │ b1  →  d │",
        "╰─────────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["header wider than rows sets column width and truncates, wide"],
      sections: LONG_HEADER,
      area: Size {
        columns: 204,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────────────────────────╮",
        "│ A header longer than any row │ B        │",
        "│ a0  →  d                     │ b0  →  d │",
        "│ a1  →  d                                │",
        "╰─────────────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["header wider than rows sets column width and truncates, narrow"],
      sections: LONG_HEADER,
      area: Size {
        columns: 18,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ────╮",
        "│ A header long… │",
        "│ a0  →  d       │",
        "│ a1  →  d       │",
        "│                │",
        "│ B              │",
        "│ b0  →  d       │",
        "╰────────────────╯",
      ],
    },
    Case {
      checks: &["empty sections dropped, only empty sections", "empty entries"],
      sections: &[(Some("A"), &[]), (None, &[])],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &["╭─ which-key ─╮", "│             │", "╰─────────────╯"],
    },
    Case {
      checks: &["empty sections dropped, an empty section before a single row"],
      sections: &[(Some("A"), &[]), (Some("B"), &[("b0", "d", false)])],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─╮",
        "│ B           │",
        "│ b0  →  d    │",
        "╰─────────────╯",
      ],
    },
    Case {
      checks: &["every description empty: no separator"],
      sections: &[(None, &[("a", "", false), ("b", "", true)])],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &["╭─ which-key ─╮", "│ a │ +b      │", "╰─────────────╯"],
    },
    Case {
      checks: &["separator aligned with wide keys"],
      sections: &[(None, &[("你", "宽字符描述", false), ("a", "ascii", false)])],
      area: Size {
        columns: 84,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─────────────────────╮",
        "│ 你  →  宽字符描述 │ a  →  ascii │",
        "╰─────────────────────────────────╯",
      ],
    },
    Case {
      checks: &["fills the box exactly with a rounded frame"],
      sections: &[(None, &[("a", "one", false), ("bb", "two", false)])],
      area: Size {
        columns: 20,
        lines: 100,
      },
      lines: &[
        "╭─ which-key ─╮",
        "│ a   →  one  │",
        "│ bb  →  two  │",
        "╰─────────────╯",
      ],
    },
    Case {
      checks: &["cuts content taller than the box with an ellipsis"],
      sections: &[(
        None,
        &[
          ("0", "d", false),
          ("1", "d", false),
          ("2", "d", false),
          ("3", "d", false),
          ("4", "d", false),
          ("5", "d", false),
          ("6", "d", false),
          ("7", "d", false),
          ("8", "d", false),
          ("9", "d", false),
        ],
      )],
      area: Size { columns: 20, lines: 5 },
      lines: &[
        "╭─ which-key ─╮",
        "│ 0  →  d     │",
        "│ 1  →  d     │",
        "│ …           │",
        "╰─────────────╯",
      ],
    },
    Case {
      checks: &["a box too small for a frame shows the content alone"],
      sections: &[(None, &[("ab", "", false)])],
      area: Size { columns: 4, lines: 2 },
      lines: &["ab  ", "    "],
    },
    Case {
      checks: &["a key wider than an unframed box is cut, never past the box"],
      sections: &[(None, &[("verylongkey", "d", false)])],
      area: Size { columns: 3, lines: 5 },
      lines: &["ve…", "   ", "   "],
    },
    Case {
      checks: &["a key wider than a framed box is cut, never past the box"],
      sections: &[(None, &[("verylongkey", "d", false)])],
      area: Size { columns: 8, lines: 5 },
      lines: &["╭─ w… ─╮", "│ ver… │", "╰──────╯"],
    },
    Case {
      checks: &["a box of one cell"],
      sections: &[(None, FIXTURE)],
      area: Size { columns: 1, lines: 1 },
      lines: &["…"],
    },
  ];

  /// The framed box's content lines, between the frame's edges and sides.
  fn content(lines: &[Line]) -> Vec<&str> {
    lines[1..lines.len() - 1]
      .iter()
      .map(|line| {
        line
          .text()
          .strip_prefix("│ ")
          .and_then(|line| line.strip_suffix(" │"))
          .unwrap_or_else(|| panic!("{line:?} is framed"))
      })
      .collect()
  }

  /// Within each column of `content`, every row's separator at the same cell.
  fn assert_separators_aligned(content: &[&str], case: &Case) {
    let mut at: Vec<Option<u16>> = Vec::new();
    for line in content {
      for (index, cell) in line.split(GUTTER).enumerate() {
        if index == at.len() {
          at.push(None);
        }
        if let Some(found) = cell.find(SEPARATOR).map(|end| cells(&cell[..end])) {
          assert_eq!(
            *at[index].get_or_insert(found),
            found,
            "{:?}: {content:#?}",
            case.checks
          );
        }
      }
    }
  }

  /// A level titled `title` of one section under `header` holding one plain row.
  fn one_row(title: &str, header: Option<&str>, key: &str, desc: &str) -> Level {
    Level {
      version: VERSION,
      title: title.to_owned(),
      sections: vec![Section {
        header: header.map(str::to_owned),
        rows: vec![Row {
          key: key.to_owned(),
          desc: desc.to_owned(),
          group: false,
        }],
      }],
    }
  }

  /// One row of the robustness table: text the launcher may send, and the box drawn for it.
  struct Robust {
    name: &'static str,
    level: Level,
    area: Size,
    lines: &'static [&'static str],
  }

  const ROOMY: Size = Size {
    columns: 84,
    lines: 100,
  };

  /// The robustness table, of text the launcher may send: empty text, control characters and escape
  /// sequences, prepended marks that prepend nothing drawn, text of only zero-width characters, very long text and
  /// text wider than the most cells a `u16` holds.
  fn robustness() -> impl Iterator<Item = Robust> {
    empty_text()
      .into_iter()
      .chain(control_text())
      .chain(very_long_text())
      .chain(past_65535_cells())
  }

  /// Keys, descriptions, headers and titles around and past 65,535 cells, ending in white space or wide characters.
  fn past_65535_cells() -> Vec<Robust> {
    let mut cases = keys_past_65535_cells();
    cases.extend(texts_past_65535_cells());
    cases
  }

  fn keys_past_65535_cells() -> Vec<Robust> {
    const KEY_ALONE: &[&str] = &["╭─ which-key ─╮", "│ a           │", "╰─────────────╯"];
    const WIDE_KEY: &[&str] = &["╭─ which… ─╮", "│ 日日日…  │", "╰──────────╯"];
    let ideographic = "\u{3000}";
    let wide_keys = [
      ("a key of 65,534 cells of wide characters", "日".repeat(32_767)),
      (
        "a key of 65,535 cells, wide characters and `a`",
        format!("{}a", "日".repeat(32_767)),
      ),
      ("a key of 65,536 cells of wide characters", "日".repeat(32_768)),
    ];
    [
      (
        "a key of `a` and 32,768 ideographic spaces",
        format!("a{}", ideographic.repeat(32_768)),
      ),
      (
        "a key of `a` and 40,000 ideographic spaces",
        format!("a{}", ideographic.repeat(40_000)),
      ),
      ("a key of `a` and 65,534 spaces", format!("a{}", " ".repeat(65_534))),
      ("a key of `a` and 65,535 spaces", format!("a{}", " ".repeat(65_535))),
      ("a key of `a` and 65,536 spaces", format!("a{}", " ".repeat(65_536))),
      ("a key of `a` and 200,000 spaces", format!("a{}", " ".repeat(200_000))),
    ]
    .into_iter()
    .map(|(name, key)| Robust {
      name,
      level: one_row("which-key", None, &key, "one"),
      area: Size { columns: 20, lines: 10 },
      lines: KEY_ALONE,
    })
    .chain(wide_keys.into_iter().map(|(name, key)| Robust {
      name,
      level: one_row("which-key", None, &key, "d"),
      area: Size { columns: 12, lines: 5 },
      lines: WIDE_KEY,
    }))
    .collect()
  }

  fn texts_past_65535_cells() -> Vec<Robust> {
    let ideographic = "\u{3000}";
    let cutting = Size { columns: 20, lines: 5 };
    let headed = Size { columns: 21, lines: 6 };
    vec![
      Robust {
        name: "a description of 65,537 cells of wide characters and `x`",
        level: one_row("which-key", None, "a", &format!("{}x", "日".repeat(32_768))),
        area: cutting,
        lines: &["╭─ which-key ─────╮", "│ a  →  日日日日… │", "╰─────────────────╯"],
      },
      Robust {
        name: "a description ending in 65,536 spaces",
        level: one_row("which-key", None, "a", &format!("one{}", " ".repeat(65_536))),
        area: cutting,
        lines: &["╭─ which-key ──────╮", "│ a  →  one      … │", "╰──────────────────╯"],
      },
      Robust {
        name: "a description ending in 32,768 ideographic spaces",
        level: one_row("which-key", None, "a", &format!("one{}", ideographic.repeat(32_768))),
        area: cutting,
        lines: &[
          "╭─ which-key ──────╮",
          "│ a  →  one\u{3000}\u{3000}\u{3000}… │",
          "╰──────────────────╯",
        ],
      },
      Robust {
        name: "a header of 65,536 cells of wide characters",
        level: one_row("which-key", Some(&"日".repeat(32_768)), "a", "one"),
        area: headed,
        lines: &[
          "╭─ which-key ───────╮",
          "│ 日日日日日日日日… │",
          "│ a  →  one         │",
          "╰───────────────────╯",
        ],
      },
      Robust {
        name: "a header ending in 65,535 spaces",
        level: one_row("which-key", Some(&format!("H{}", " ".repeat(65_535))), "a", "one"),
        area: headed,
        lines: &[
          "╭─ which-key ───────╮",
          "│ H               … │",
          "│ a  →  one         │",
          "╰───────────────────╯",
        ],
      },
      Robust {
        name: "a title of 65,546 cells, ending in wide characters",
        level: one_row(&format!("which-key {}", "語".repeat(32_768)), None, "a", "one"),
        area: headed,
        lines: &[
          "╭─ which-key 語語… ─╮",
          "│ a  →  one         │",
          "╰───────────────────╯",
        ],
      },
      Robust {
        name: "a title ending in 65,536 spaces",
        level: one_row(&format!("which-key{}", " ".repeat(65_536)), None, "a", "one"),
        area: headed,
        lines: &[
          "╭─ which-key     … ─╮",
          "│ a  →  one         │",
          "╰───────────────────╯",
        ],
      },
    ]
  }

  #[test]
  fn a_line_past_65535_cells_takes_the_sum_of_its_parts_and_a_box_as_wide_as_can_be_is_filled() {
    let widest = Size {
      columns: u16::MAX,
      lines: 6,
    };
    for case in past_65535_cells() {
      let blocks = blocks(&case.level);
      for content in [1, 11, 16, 200, usize::from(u16::MAX) - 4, usize::from(u16::MAX)] {
        for line in lay_out(&blocks, content, usize::MAX) {
          assert_eq!(
            line.cells(),
            Shown::new(line.text()).cells(),
            "{} at {content}: {:?}…",
            case.name,
            line.text().get(..40)
          );
        }
      }
      let framed = asked(&case.level, widest);
      assert!(
        framed
          .lines
          .iter()
          .all(|line| cells(line.text()) == framed.size.columns),
        "{}",
        case.name
      );
    }
  }

  #[test]
  fn a_key_past_the_box_is_not_copied_once_per_row() {
    // 200 short rows beside one key of 100,000 cells: keys alone at every content width below, the key wider than
    // all of them.
    let mut level = level_of(&[(None, &[])]);
    level.sections[0].rows = (0..200)
      .map(|index| format!("k{index}"))
      .chain(std::iter::once("x".repeat(100_000)))
      .map(|key| Row {
        key,
        desc: "a description".to_owned(),
        group: false,
      })
      .collect();
    let blocks = blocks(&level);
    for content in [20, 200, usize::from(u16::MAX)] {
      let lines = lay_out(&blocks, content, usize::MAX);
      assert_eq!(lines.len(), 201, "at {content}");
      for line in &lines {
        // Each line holds room for its own bytes, as a string grows, not for the widest key.
        assert!(
          line.capacity() <= 2 * line.text().len().max(8),
          "at {content}: {} bytes held for {:?}…",
          line.capacity(),
          line.text().get(..20)
        );
      }
    }
  }

  #[test]
  fn a_level_past_65535_lines_asks_for_the_whole_area_s_height_and_no_more() {
    // 70,000 rows of keys alone in one column, 70,002 lines framed: past what a `u16` holds, and not a multiple of it.
    let mut level = level_of(&[(None, &[])]);
    level.sections[0].rows = (0..70_000)
      .map(|index| Row {
        key: format!("{index:x}"),
        desc: "a description".to_owned(),
        group: false,
      })
      .collect();
    for lines in [30, u16::MAX] {
      let area = Size { columns: 12, lines };
      let framed = asked(&level, area);
      assert_eq!(framed.wanted, area, "{lines} lines");
      assert_eq!(framed.lines.len(), usize::from(lines), "{lines} lines");
      assert_eq!(
        framed.lines[usize::from(lines) - 2].text(),
        "│ …        │",
        "{lines} lines"
      );
    }
  }

  fn empty_text() -> Vec<Robust> {
    vec![
      Robust {
        name: "one description empty among others",
        level: level_of(&[(None, &[("a", "", false), ("b", "two", false)])]),
        area: ROOMY,
        lines: &[
          "╭─ which-key ────────╮",
          "│ a  →   │ b  →  two │",
          "╰────────────────────╯",
        ],
      },
      Robust {
        name: "an empty key",
        level: level_of(&[(None, &[("", "no key", false), ("a", "one", false)])]),
        area: ROOMY,
        lines: &[
          "╭─ which-key ─────────────╮",
          "│   →  no key │ a  →  one │",
          "╰─────────────────────────╯",
        ],
      },
      Robust {
        name: "an empty header",
        level: level_of(&[(Some(""), &[("a", "one", false)])]),
        area: ROOMY,
        lines: &[
          "╭─ which-key ─╮",
          "│             │",
          "│ a  →  one   │",
          "╰─────────────╯",
        ],
      },
      Robust {
        name: "an empty title",
        level: titled("", &[(None, &[("a", "one", false)])]),
        area: ROOMY,
        lines: &["╭─  ────────╮", "│ a  →  one │", "╰───────────╯"],
      },
    ]
  }

  fn control_text() -> Vec<Robust> {
    vec![
      Robust {
        name: "control characters and escape sequences in descriptions, left out",
        level: level_of(&[(
          None,
          &[
            ("a", "tab\there", false),
            ("b", "cr\rx nl\nx", false),
            ("c", "esc\u{1b}[31mred\u{1b}[0m", false),
            ("d", "bell\u{7} del\u{7f} nul\u{0}", false),
            ("e", "\u{1b}]0;title\u{7}osc", false),
            ("f", "c1 \u{9b}31m \u{85}nel", false),
          ],
        )]),
        area: Size {
          columns: 30,
          lines: 100,
        },
        lines: &[
          "╭─ which-key ────────╮",
          "│ a  →  tabhere      │",
          "│ b  →  crx nlx      │",
          "│ c  →  escred       │",
          "│ d  →  bell del nul │",
          "│ e  →  osc          │",
          "│ f  →  c1 31m nel   │",
          "╰────────────────────╯",
        ],
      },
      Robust {
        name: "control characters and escape sequences in a key, a header and the title, left out",
        level: titled(
          "which-key\u{7}\u{1b}[1m",
          &[(
            Some("Win\u{1b}[1mdows\u{1b}[0m"),
            &[("\u{1b}[31ma", "one", false), ("\t", "tab key", false)],
          )],
        ),
        area: ROOMY,
        lines: &[
          "╭─ which-key ───╮",
          "│ Windows       │",
          "│ a  →  one     │",
          "│    →  tab key │",
          "╰───────────────╯",
        ],
      },
      Robust {
        name: "prepended marks that prepend nothing drawn, in a key, a header, a description and the title, left out",
        level: titled(
          "which-key\u{600}",
          &[(
            Some("Win\u{600}"),
            &[("a\u{600}", "page \u{600}", false), ("b\u{d4e}", "x\u{600} y", false)],
          )],
        ),
        area: Size {
          columns: 20,
          lines: 100,
        },
        lines: &[
          "╭─ which-key ─╮",
          "│ Win         │",
          "│ a  →  page  │",
          "│ b  →  x y   │",
          "╰─────────────╯",
        ],
      },
      Robust {
        name: "a description of only zero-width characters",
        level: level_of(&[(None, &[("a", "\u{200b}\u{200d}\u{301}", false), ("b", "", false)])]),
        area: ROOMY,
        lines: &["╭─ which-key ─╮", "│ a │ b       │", "╰─────────────╯"],
      },
    ]
  }

  fn very_long_text() -> Vec<Robust> {
    vec![
      Robust {
        name: "a very long description of wide characters",
        level: one_row("which-key", None, "a", &format!("{}x", "日本語 ".repeat(2500))),
        area: Size { columns: 20, lines: 5 },
        lines: &["╭─ which-key ──────╮", "│ a  →  日本語 日… │", "╰──────────────────╯"],
      },
      Robust {
        name: "a key of wide characters wider than the area",
        level: level_of(&[(None, &[("日本語日本語日本語", "d", false)])]),
        area: Size { columns: 12, lines: 5 },
        lines: &["╭─ which… ─╮", "│ 日本語…  │", "╰──────────╯"],
      },
      Robust {
        name: "a header and a title of wide characters longer than the area",
        level: one_row(
          &format!("which-key {}", "語".repeat(100)),
          Some(&"日".repeat(100)),
          "a",
          "one",
        ),
        area: Size { columns: 21, lines: 6 },
        lines: &[
          "╭─ which-key 語語… ─╮",
          "│ 日日日日日日日日… │",
          "│ a  →  one         │",
          "╰───────────────────╯",
        ],
      },
      Robust {
        name: "a thousand rows",
        level: Level {
          version: VERSION,
          title: "which-key".to_owned(),
          sections: vec![Section {
            header: None,
            rows: (0..1000)
              .map(|index| Row {
                key: format!("k{index}"),
                desc: "d".to_owned(),
                group: false,
              })
              .collect(),
          }],
        },
        area: Size { columns: 30, lines: 6 },
        lines: &[
          "╭─ which-key ─────────────╮",
          "│ k0    →  d │ k500  →  d │",
          "│ k1    →  d │ k501  →  d │",
          "│ k2    →  d │ k502  →  d │",
          "│ …                       │",
          "╰─────────────────────────╯",
        ],
      },
    ]
  }

  #[test]
  fn empty_control_zero_width_and_very_long_text_draws_a_whole_box() {
    for case in robustness() {
      let framed = asked(&case.level, case.area);
      assert_eq!(texts(&framed), case.lines, "{}", case.name);
      for line in texts(&framed) {
        assert_eq!(cells(line), framed.size.columns, "{}: {line:?}", case.name);
        assert!(!line.chars().any(char::is_control), "{}: {line:?}", case.name);
      }
    }
  }

  #[test]
  fn columns_truncation_and_box_size_lay_out_as_each_case_says() {
    for case in CASES {
      let level = level_of(case.sections);
      let framed = asked(&level, case.area);
      let size = Size {
        columns: case.lines.first().map_or(0, |line| cells(line)),
        lines: u16::try_from(case.lines.len()).expect("a short case"),
      };
      assert_eq!(texts(&framed), case.lines, "{:?}", case.checks);
      assert_eq!((framed.wanted, framed.size), (size, size), "{:?}", case.checks);
      assert_eq!(
        texts(&frame(&level, case.area, size)),
        case.lines,
        "{:?}: drawn once the host gives the size asked for",
        case.checks
      );
      assert!(
        size.columns <= case.area.columns && size.lines <= case.area.lines,
        "{:?}",
        case.checks
      );
      assert!(
        framed.lines.iter().all(|line| cells(line.text()) == size.columns),
        "{:?}: every line fills the box",
        case.checks
      );
      if !has_frame(size) {
        continue;
      }
      let content = content(&framed.lines);
      assert_separators_aligned(&content, case);
      let widest = content.iter().map(|line| cells(line.trim_end())).max().unwrap_or(0);
      if size.columns < case.area.columns {
        assert_eq!(
          size.columns,
          (widest + FRAME_COLUMNS).max(cells("which-key") + TITLE_EDGE),
          "{:?}: the box is as wide as its widest line or its title",
          case.checks
        );
      }
    }
  }

  #[test]
  fn keys_with_their_group_mark_headers_and_descriptions_are_marked_in_every_column_and_the_frame_around_the_title() {
    // On this level the key and a group row's `+` in the key's attributes, the header label alone in the header's, the padding,
    // separator and gutter in none, the frame's glyphs and the spaces around the title in the frame's.
    let level = level_of(&[
      (Some("Tools"), &[("/", "scrollback in nvim", false)]),
      (Some("Workspaces"), &[("g", "workspaces", true)]),
    ]);
    let framed = asked(&level, AREA);
    assert_eq!(
      texts(&framed),
      [
        "╭─ which-key ──────────────────────────────────╮",
        "│ Tools                    │ Workspaces        │",
        "│ /  →  scrollback in nvim │ +g  →  workspaces │",
        "╰──────────────────────────────────────────────╯",
      ]
    );
    assert_eq!(
      box_roles(&framed),
      [
        spelled(&[('f', 3), ('t', 9), ('f', 36)]),
        spelled(&[('f', 1), ('p', 1), ('h', 5), ('p', 22), ('h', 10), ('p', 8), ('f', 1)]),
        spelled(&[
          ('f', 1),
          ('p', 1),
          ('k', 1),
          ('p', 5),
          ('d', 18),
          ('p', 3),
          ('k', 2),
          ('p', 5),
          ('d', 10),
          ('p', 1),
          ('f', 1),
        ]),
        spelled(&[('f', 48)]),
      ]
    );
  }

  #[test]
  fn a_key_cut_to_the_box_keeps_its_ellipsis_framed_or_not() {
    let level = level_of(&[(None, &[("verylongkey", "d", false)])]);
    let framed = asked(&level, Size { columns: 8, lines: 5 });
    assert_eq!(framed.lines[1].text(), "│ ver… │");
    assert_eq!(
      roles(&framed.lines[1]),
      spelled(&[('f', 1), ('p', 1), ('k', 4), ('p', 1), ('f', 1)])
    );
    let unframed = asked(&level, Size { columns: 3, lines: 5 });
    assert_eq!(texts(&unframed), ["ve…", "   ", "   "]);
    assert_eq!(box_roles(&unframed), ["kkk", "ppp", "ppp"]);
  }

  #[test]
  fn a_cut_header_keeps_its_ellipsis_in_the_headers_role() {
    let headed = asked(
      &one_row("which-key", Some(&"日".repeat(100)), "a", "one"),
      Size { columns: 21, lines: 6 },
    );
    assert_eq!(headed.lines[1].text(), "│ 日日日日日日日日… │");
    assert_eq!(
      roles(&headed.lines[1]),
      spelled(&[('f', 1), ('p', 1), ('h', 17), ('p', 1), ('f', 1)])
    );
  }
}
