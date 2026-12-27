//! The box against the layout's rules, over random levels and areas: read column by column, every row of a level
//! appears exactly once, a group row's key marked `+`, under its section's header and in the same column, plain rows
//! before group rows, sections in order and empty ones dropped; no line is wider than the area, however small; the box
//! drawn once the host gives the size asked for keeps the layout asked with; and every drawn line takes, on kitty's
//! screen, the cells the layout gave it, its gutters and separators in one cell per column and its descriptions and
//! headers cut on a grapheme cluster, never past the box; and every run of every line has the role of what it shows,
//! the runs covering the line once, in order, as wide as it is.
//!
//! Levels have up to 6 sections with unique headers, at most one of them headerless, as the launcher's level builder
//! makes them, and up to 8 rows each; keys are unique across the level. Their text is arbitrary Unicode drawn from
//! atoms kitty measured (`fixtures/kitty-text-widths.json`: wide characters, combining and spacing marks, emoji with
//! VS15 and VS16, skin tones, ZWJ sequences, flags, Hangul jamo) with control characters and escape sequences between
//! them. Widths are kitty 0.51.1's, read off that fixture per grapheme cluster, not the library's own. Saturating
//! levels make one to four of those texts 65,533 to 140,000 cells wide, often ending in white space, around and past
//! the most cells a `u16` holds. The seed is printed; rerun one with `WHICH_KEY_SEED=<seed>`.

use std::cmp::Reverse;
use std::collections::HashMap;
use std::sync::LazyLock;

use serde::Deserialize;
use unicode_segmentation::UnicodeSegmentation as _;
use which_key::float::Size;
use which_key::layout::{Frame, GROUP_MARK, GUTTER, Line, Role, SEPARATOR, Span, frame};
use which_key::level::{Level, Row, Section, VERSION};

const DEFAULT_SEED: u64 = 0x5eed_0019;
const RUNS: usize = 500;
/// What descriptions are made of: texts of one grapheme cluster each, starting with a character that joins nothing
/// before it, so that each takes the cells kitty measured for it wherever it stands.
const ATOMS: &[&str] = &[
  "a",
  "b",
  "c",
  " ",
  "—",
  "日",
  "Ａ",
  "ｱ",
  "한",
  "e\u{301}",
  "a\u{308}",
  "\u{915}\u{93e}",
  "\u{e01}\u{e33}",
  "\u{1100}\u{1161}",
  "❤\u{fe0f}",
  "⚠",
  "1\u{fe0f}\u{20e3}",
  "😀",
  "⌚",
  "⌚\u{fe0e}",
  "✌",
  "\u{1f44d}\u{1f3fd}",
  "\u{1f468}\u{200d}\u{1f469}\u{200d}\u{1f467}",
  "\u{1f3f3}\u{fe0f}\u{200d}\u{1f308}",
  "\u{1f1e9}\u{1f1ea}",
  "\u{1f1eb}\u{1f1f7}",
];
/// What keys, headers and the title are made of after their ASCII start: no space, letter or digit, so that keys stay
/// unique and nothing is trimmed off them.
const NAME_ATOMS: &[&str] = &[
  "日",
  "Ａ",
  "e\u{301}",
  "\u{915}\u{93e}",
  "❤\u{fe0f}",
  "😀",
  "⌚\u{fe0e}",
  "\u{1f44d}\u{1f3fd}",
  "\u{1f468}\u{200d}\u{1f469}\u{200d}\u{1f467}",
  "\u{1f1e9}\u{1f1ea}",
];
/// Control characters and escape sequences: the box leaves them out.
const CONTROLS: &[&str] = &[
  "\t",
  "\n",
  "\r",
  "\u{0}",
  "\u{7}",
  "\u{7f}",
  "\u{85}",
  "\u{9b}",
  "\u{1b}[31m",
  "\u{1b}]0;title\u{7}",
];
/// Widths around 65,535 cells, the most a `u16` holds, and far past it.
const SATURATING_CELLS: [usize; 6] = [65_533, 65_534, 65_535, 65_536, 65_537, 131_072];
/// Levels holding a text of a width in or past [`SATURATING_CELLS`]: each frame of one takes about 0.1 s unoptimized,
/// measuring its texts, so the tests of `which_key` are optimized (`[profile.test.package.which_key]` in the
/// workspace's `Cargo.toml`).
const SATURATING_RUNS: usize = 40;
/// Lines enough for any random level in one column.
const TALL: u16 = 1000;
const FRAME_COLUMNS: u16 = 4;

/// kitty 0.51.1's cells for each text of one grapheme cluster in `fixtures/kitty-text-widths.json`.
static KITTY: LazyLock<HashMap<String, usize>> = LazyLock::new(|| {
  #[derive(Deserialize)]
  struct KittyWidths {
    widths: Vec<KittyWidth>,
  }
  #[derive(Deserialize)]
  struct KittyWidth {
    text: String,
    cells: usize,
  }
  let fixture: KittyWidths =
    serde_json::from_str(include_str!("fixtures/kitty-text-widths.json")).expect("the fixture parses");
  fixture
    .widths
    .into_iter()
    .filter(|width| width.text.graphemes(true).count() == 1)
    .map(|width| (width.text, width.cells))
    .collect()
});

/// The cells kitty draws `line` in: printable ASCII 1 each, every other grapheme cluster as kitty measured it.
fn kitty_cells(line: &str) -> usize {
  line
    .graphemes(true)
    .map(|cluster| {
      if cluster.len() == 1 && cluster.bytes().all(|byte| byte == b' ' || byte.is_ascii_graphic()) {
        1
      } else {
        *KITTY
          .get(cluster)
          .unwrap_or_else(|| panic!("{cluster:?} is not in kitty's widths"))
      }
    })
    .sum()
}

/// `text` with its control characters and escape sequences left out, as the box draws it.
fn shown(text: &str) -> String {
  let mut longest_first = CONTROLS.to_vec();
  longest_first.sort_by_key(|control| Reverse(control.len()));
  longest_first
    .into_iter()
    .fold(text.to_owned(), |text, control| text.replace(control, ""))
}

/// Up to `most - 1` of `atoms`, about one in six pieces a control instead.
fn random_text(rng: &mut fastrand::Rng, atoms: &[&str], most: usize) -> String {
  (0..rng.usize(0..most))
    .map(|_| {
      if rng.usize(..6) == 0 {
        CONTROLS[rng.usize(..CONTROLS.len())]
      } else {
        atoms[rng.usize(..atoms.len())]
      }
    })
    .collect()
}

fn random_level(rng: &mut fastrand::Rng) -> Level {
  let headerless = rng.usize(0..=6);
  let mut keys = 0..;
  let sections = (0..rng.usize(0..=6))
    .map(|index| Section {
      header: (index != headerless).then(|| format!("S{index}{}", random_text(rng, NAME_ATOMS, 4))),
      rows: (0..rng.usize(0..=8))
        .zip(&mut keys)
        .map(|(_, key)| Row {
          key: format!("k{key}{}", random_text(rng, NAME_ATOMS, 3)),
          desc: random_text(rng, ATOMS, 9),
          group: rng.bool(),
        })
        .collect(),
    })
    .collect();
  Level {
    version: VERSION,
    title: format!("which-key{}", random_text(rng, NAME_ATOMS, 3)),
    sections,
  }
}

/// A row's key as the box shows it: `+` before a group row's.
fn key_cell(row: &Row) -> String {
  let key = shown(&row.key);
  if row.group { format!("{GROUP_MARK}{key}") } else { key }
}

/// The reading order, the slow obvious way: per non-empty section its header, if any, then its plain
/// rows' and its group rows' key cells.
fn model(level: &Level) -> Vec<String> {
  let mut cells = Vec::new();
  for section in level.sections.iter().filter(|section| !section.rows.is_empty()) {
    cells.extend(section.header.as_deref().map(shown));
    for group in [false, true] {
      cells.extend(section.rows.iter().filter(|row| row.group == group).map(key_cell));
    }
  }
  cells
}

/// The framed box's content lines, between its frame's edges and sides.
fn content(framed: &Frame) -> impl Iterator<Item = &str> {
  framed.lines[1..framed.lines.len() - 1].iter().map(|line| {
    line
      .text()
      .strip_prefix("│ ")
      .and_then(|line| line.strip_suffix(" │"))
      .unwrap_or_else(|| panic!("{line:?} is framed"))
  })
}

/// The framed box's columns, each its cells top to bottom (a header, a row's key cell, or blank for a blank line or
/// a line the column does not reach).
fn columns(framed: &Frame) -> Vec<Vec<String>> {
  let mut columns: Vec<Vec<String>> = Vec::new();
  for inner in content(framed) {
    for (index, cell) in inner.split(GUTTER).enumerate() {
      if index == columns.len() {
        columns.push(Vec::new());
      }
      columns[index].push(cell.split_once('→').map_or(cell, |(key, _)| key).trim().to_owned());
    }
  }
  columns
}

fn seeded() -> fastrand::Rng {
  let seed = std::env::var("WHICH_KEY_SEED")
    .ok()
    .and_then(|text| text.parse().ok())
    .unwrap_or(DEFAULT_SEED);
  eprintln!("WHICH_KEY_SEED={seed}");
  fastrand::Rng::with_seed(seed)
}

/// The most cells a key cell of `level` takes, and the most a header takes.
fn widest_key_and_header(level: &Level) -> (usize, usize) {
  let rows = level.sections.iter().flat_map(|section| &section.rows);
  let key = rows.map(|row| kitty_cells(&key_cell(row))).max().unwrap_or(0);
  let header = level
    .sections
    .iter()
    .filter_map(|section| section.header.as_deref())
    .map(|header| kitty_cells(&shown(header)))
    .max()
    .unwrap_or(0);
  (key, header)
}

/// An area tall enough for `level` and wide enough for its keys and headers uncut, up to 200 columns.
fn roomy_area(rng: &mut fastrand::Rng, level: &Level) -> Size {
  let (key, header) = widest_key_and_header(level);
  let least =
    u16::try_from(key.max(header) + usize::from(FRAME_COLUMNS) + 1).expect("a random level's keys are narrow");
  Size {
    columns: rng.u16(least..=200.max(least)),
    lines: TALL,
  }
}

/// An area tall enough for `level`, wide enough for its keys, the separator and a cell of description, and often too
/// narrow for its descriptions and headers.
fn cutting_area(rng: &mut fastrand::Rng, level: &Level) -> Size {
  let (key, _) = widest_key_and_header(level);
  let least = u16::try_from(key + kitty_cells(SEPARATOR) + 1 + usize::from(FRAME_COLUMNS))
    .expect("a random level's keys are narrow");
  Size {
    columns: rng.u16(least..=least + 20),
    lines: TALL,
  }
}

fn check_once(rng: &mut fastrand::Rng, run: usize) {
  let level = random_level(rng);
  let area = roomy_area(rng, &level);
  let framed = frame(&level, area, area);
  let context = format!("run {run}, area {area:?}, level {level:?}, box {framed:#?}");
  let columns = columns(&framed);
  let shown_cells: Vec<&String> = columns.iter().flatten().filter(|cell| !cell.is_empty()).collect();
  assert_eq!(shown_cells, model(&level).iter().collect::<Vec<_>>(), "{context}");
  let column_of: HashMap<&str, usize> = columns
    .iter()
    .enumerate()
    .flat_map(|(index, column)| column.iter().map(move |cell| (cell.as_str(), index)))
    .filter(|(cell, _)| !cell.is_empty())
    .collect();
  for section in &level.sections {
    let Some(header) = section.header.as_deref().filter(|_| !section.rows.is_empty()) else {
      continue;
    };
    for row in &section.rows {
      assert_eq!(
        column_of.get(key_cell(row).as_str()),
        column_of.get(shown(header).as_str()),
        "{} under {header}, in its column: {context}",
        row.key
      );
    }
  }
  let mut times: HashMap<&str, usize> = HashMap::new();
  for cell in &shown_cells {
    *times.entry(cell.trim_start_matches(GROUP_MARK)).or_default() += 1;
  }
  for row in level.sections.iter().flat_map(|section| &section.rows) {
    assert_eq!(
      times.get(shown(&row.key).as_str()),
      Some(&1),
      "{} once: {context}",
      row.key
    );
  }
}

#[test]
fn every_row_of_a_level_appears_exactly_once_read_column_by_column() {
  let mut rng = seeded();
  for run in 0..RUNS {
    check_once(&mut rng, run);
  }
}

/// The box asked for within `area` and the box drawn on `screen`: no larger than they are, every line exactly the
/// box drawn's width on kitty's screen and holding no control character.
fn check_fits(level: &Level, area: Size, screen: Size, context: &str) -> Frame {
  let framed = frame(level, area, screen);
  // Formatted only for a failure: a saturating level's text is hundreds of kilobytes.
  let described = || format!("{context}, area {area:?}, screen {screen:?}, level {level:?}, box {framed:#?}");
  assert!(
    framed.wanted.columns <= area.columns && framed.wanted.lines <= area.lines,
    "{}",
    described()
  );
  assert!(
    framed.size.columns <= screen.columns && framed.size.lines <= screen.lines,
    "{}",
    described()
  );
  assert_eq!(framed.lines.len(), usize::from(framed.size.lines), "{}", described());
  for line in framed.lines.iter().map(Line::text) {
    assert_eq!(
      kitty_cells(line),
      usize::from(framed.size.columns),
      "{line:?}: {}",
      described()
    );
    assert!(!line.chars().any(char::is_control), "{line:?}: {}", described());
  }
  framed
}

#[test]
fn no_line_is_wider_than_the_area_or_the_overlay() {
  let mut rng = seeded();
  for run in 0..RUNS {
    let level = random_level(&mut rng);
    let area = Size {
      columns: rng.u16(1..=120),
      lines: rng.u16(1..=40),
    };
    let screen = Size {
      columns: rng.u16(1..=area.columns),
      lines: rng.u16(1..=area.lines),
    };
    check_fits(&level, area, screen, &format!("run {run}"));
  }
}

#[test]
fn an_area_too_small_for_any_row_yields_a_box_that_does_not_overflow_it() {
  let mut rng = seeded();
  for run in 0..RUNS {
    let level = random_level(&mut rng);
    for columns in 1..=8 {
      for lines in 1..=4 {
        let area = Size { columns, lines };
        check_fits(&level, area, area, &format!("run {run}"));
      }
    }
  }
}

#[test]
fn the_box_drawn_once_the_host_gives_the_size_asked_for_keeps_the_layout_asked_with() {
  let mut rng = seeded();
  for run in 0..RUNS {
    let level = random_level(&mut rng);
    // On a roomy area nothing is cut, so the box drawn shows every row in the reading order of the layout at the
    // area's width; laid out again at the box's own width, a level whose columns are narrower than its widest row
    // would pack fewer columns, and the `…` line would take rows.
    let roomy = roomy_area(&mut rng, &level);
    let asked = frame(&level, roomy, roomy);
    let drawn = frame(&level, roomy, asked.wanted);
    let context = format!("run {run}, area {roomy:?}, level {level:?}, box {drawn:#?}");
    let shown_cells: Vec<String> = columns(&drawn)
      .into_iter()
      .flatten()
      .filter(|cell| !cell.is_empty())
      .collect();
    assert_eq!(shown_cells, model(&level), "{context}");
    assert_eq!(drawn, asked, "{context}");
    // Clamped and cut areas too: the box drawn is the box asked for.
    let area = Size {
      columns: rng.u16(1..=200),
      lines: rng.u16(1..=60),
    };
    let asked = frame(&level, area, area);
    assert_eq!(
      frame(&level, area, asked.wanted),
      asked,
      "run {run}, area {area:?}, level {level:?}"
    );
  }
}

/// Within the framed box, each column's gutter at one cell of kitty's screen on every line that reaches it, and each
/// column's separator at one cell on every row of the column.
fn check_aligned(framed: &Frame, context: &str) {
  let mut gutters: Vec<usize> = Vec::new();
  let mut separators: HashMap<usize, usize> = HashMap::new();
  for inner in content(framed) {
    for (index, (at, _)) in inner.match_indices(GUTTER).enumerate() {
      let cells = kitty_cells(&inner[..at]);
      if index == gutters.len() {
        gutters.push(cells);
      }
      assert_eq!(gutters[index], cells, "gutter {index} of {inner:?}: {context}");
    }
    for (index, cell) in inner.split(GUTTER).enumerate() {
      if let Some(at) = cell.find(SEPARATOR) {
        let cells = kitty_cells(&cell[..at]);
        assert_eq!(
          *separators.entry(index).or_insert(cells),
          cells,
          "separator in column {index} of {inner:?}: {context}"
        );
      }
    }
  }
}

/// Whether `drawn` is one of `wholes` as shown, or the start of one cut on a grapheme cluster with `…` after it.
fn whole_or_cut(drawn: &str, wholes: &[String]) -> bool {
  wholes.iter().any(|whole| whole.trim_end() == drawn)
    || drawn.strip_suffix('…').is_some_and(|start| {
      wholes
        .iter()
        .any(|whole| whole.starts_with(start) && whole.grapheme_indices(true).any(|(at, _)| at == start.len()))
    })
}

/// Every key, description and header the framed box draws is the level's, as shown, its descriptions and headers
/// whole or cut on a grapheme cluster.
fn check_cut_on_clusters(level: &Level, framed: &Frame, context: &str) {
  let rows: Vec<&Row> = level.sections.iter().flat_map(|section| &section.rows).collect();
  let keys: Vec<String> = rows.iter().map(|row| key_cell(row)).collect();
  let descs: Vec<String> = rows.iter().map(|row| shown(&row.desc)).collect();
  let headers: Vec<String> = level
    .sections
    .iter()
    .filter_map(|section| section.header.as_deref().map(shown))
    .collect();
  for inner in content(framed) {
    for cell in inner.split(GUTTER).map(str::trim_end) {
      let row = cell
        .split_once(SEPARATOR)
        .or_else(|| cell.strip_suffix(SEPARATOR.trim_end()).map(|key| (key, "")));
      let ok = match row {
        Some((key, desc)) => keys.contains(&key.trim_end().to_owned()) && whole_or_cut(desc, &descs),
        None => cell.is_empty() || cell == "…" || keys.contains(&cell.to_owned()) || whole_or_cut(cell, &headers),
      };
      assert!(ok, "{cell:?} in {inner:?}: {context}");
    }
  }
}

/// A width in [`SATURATING_CELLS`] or past it.
fn saturating_cells(rng: &mut fastrand::Rng) -> usize {
  if rng.usize(..4) == 0 {
    rng.usize(65_536..=140_000)
  } else {
    SATURATING_CELLS[rng.usize(..SATURATING_CELLS.len())]
  }
}

/// `start` then 1- and 2-cell characters to `target` cells, half the time its last stretch white space of 1 and 2
/// cells.
fn saturating_text(rng: &mut fastrand::Rng, start: &str, target: usize) -> String {
  let mut text = start.to_owned();
  let mut cells = kitty_cells(&shown(start));
  let white_space = if rng.bool() { rng.usize(1..=target) } else { 0 };
  fill(
    rng,
    &mut text,
    &mut cells,
    target - white_space,
    &["a", "日", "😀", " "],
  );
  fill(rng, &mut text, &mut cells, target, &[" ", "\u{3000}"]);
  text
}

/// Runs of `atoms` after `text`, which takes `cells`, until it takes `until`; the first atom, 1 cell, where a wider
/// one has no room. Each run adds at least a cell.
fn fill(rng: &mut fastrand::Rng, text: &mut String, cells: &mut usize, until: usize, atoms: &[&str]) {
  while *cells < until {
    let mut atom = atoms[rng.usize(..atoms.len())];
    let mut width = kitty_cells(atom);
    if until - *cells < width {
      atom = atoms[0];
      width = 1;
    }
    let count = rng.usize(1..=((until - *cells) / width).min(5_000));
    text.push_str(&atom.repeat(count));
    *cells += count * width;
  }
}

/// A random level with one to four of its texts (a key, a description, a header, the title) made saturating, and the
/// most cells one of them takes.
fn saturating_level(rng: &mut fastrand::Rng) -> (Level, usize) {
  let mut level = random_level(rng);
  let mut widest = 0;
  for _ in 0..rng.usize(1..=4) {
    let Level { title, sections, .. } = &mut level;
    let mut texts: Vec<&mut String> = match rng.usize(..4) {
      0 => sections
        .iter_mut()
        .flat_map(|section| &mut section.rows)
        .map(|row| &mut row.key)
        .collect(),
      1 => sections
        .iter_mut()
        .flat_map(|section| &mut section.rows)
        .map(|row| &mut row.desc)
        .collect(),
      2 => sections
        .iter_mut()
        .filter_map(|section| section.header.as_mut())
        .collect(),
      _ => Vec::new(),
    };
    let text = if texts.is_empty() {
      title
    } else {
      let at = rng.usize(..texts.len());
      texts.swap_remove(at)
    };
    let target = saturating_cells(rng);
    *text = saturating_text(rng, text, target);
    widest = widest.max(target);
  }
  (level, widest)
}

#[test]
fn a_text_past_65535_cells_never_overflows_the_box_and_every_line_takes_the_cells_the_layout_gave_it() {
  let mut rng = seeded();
  let (mut saturating, mut at_the_edge) = (0, 0);
  for run in 0..SATURATING_RUNS {
    let (level, widest) = saturating_level(&mut rng);
    saturating += usize::from(widest >= usize::from(u16::MAX));
    at_the_edge += usize::from((65_534..=65_536).contains(&widest));
    let area = if rng.usize(..8) == 0 {
      Size {
        columns: rng.u16(65_000..=u16::MAX),
        lines: rng.u16(1..=4),
      }
    } else {
      Size {
        columns: rng.u16(1..=200),
        lines: rng.u16(1..=40),
      }
    };
    let screen = Size {
      columns: rng.u16(1..=area.columns),
      lines: rng.u16(1..=area.lines),
    };
    let context = format!("run {run}");
    for screen in [area, screen] {
      let framed = check_fits(&level, area, screen, &context);
      if framed.size.columns > FRAME_COLUMNS && framed.size.lines > 2 {
        check_aligned(&framed, &context);
      }
    }
  }
  eprintln!(
    "{saturating} of {SATURATING_RUNS} levels hold a text of 65,535 cells or more, {at_the_edge} of 65,534 to 65,536"
  );
  assert!(
    saturating >= SATURATING_RUNS / 2 && at_the_edge > 0,
    "{saturating}, {at_the_edge}"
  );
}

/// The texts of `level` a box draws, as shown: the key cells, the descriptions, the headers and the title.
struct Drawn {
  keys: Vec<String>,
  descs: Vec<String>,
  headers: Vec<String>,
  title: Vec<String>,
}

impl Drawn {
  fn of(level: &Level) -> Self {
    let rows = || level.sections.iter().flat_map(|section| &section.rows);
    Self {
      keys: rows().map(key_cell).collect(),
      descs: rows().map(|row| shown(&row.desc)).collect(),
      headers: level
        .sections
        .iter()
        .filter_map(|section| section.header.as_deref().map(shown))
        .collect(),
      title: vec![shown(&level.title)],
    }
  }

  /// Whether `span`, on a line at `place` in its box, shows what its role says: on the frame's top and bottom edges
  /// only the frame and, on the top one, the title; between them the frame's sides alone, and keys, descriptions and
  /// headers (each whole or cut on a grapheme cluster), the rest plain spaces, separators, gutters and the `…` of a
  /// cut or of lines not shown; in an unframed box no frame and no title.
  fn shows(&self, span: &Span<'_>, place: Place) -> bool {
    let text = span.text.trim_end();
    match (span.role, place) {
      (Role::Frame, Place::Top | Place::Bottom) => span.text.chars().all(|glyph| "╭╮╰╯─ ".contains(glyph)),
      (Role::Frame, Place::Inside) => span.text == "│",
      (Role::Title, Place::Top) => whole_or_cut(text, &self.title),
      (Role::Header, Place::Inside | Place::Unframed) => whole_or_cut(text, &self.headers),
      (Role::Key, Place::Inside | Place::Unframed) => whole_or_cut(text, &self.keys),
      (Role::Description, Place::Inside | Place::Unframed) => whole_or_cut(text, &self.descs),
      (Role::Plain, Place::Inside | Place::Unframed) => span.text.chars().all(|glyph| " │→…".contains(glyph)),
      (Role::Frame, Place::Unframed)
      | (Role::Title, Place::Bottom | Place::Inside | Place::Unframed)
      | (Role::Header | Role::Key | Role::Description | Role::Plain, Place::Top | Place::Bottom) => false,
    }
  }
}

/// Where a line is in its box.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Place {
  /// The frame's top edge.
  Top,
  /// The frame's bottom edge.
  Bottom,
  /// Between the frame's edges.
  Inside,
  /// In a box too small for its frame.
  Unframed,
}

impl Place {
  /// Where `framed`'s line `index` is.
  fn of(framed: &Frame, index: usize) -> Self {
    if framed.size.columns <= FRAME_COLUMNS || framed.size.lines <= 2 {
      Self::Unframed
    } else if index == 0 {
      Self::Top
    } else if index + 1 == framed.lines.len() {
      Self::Bottom
    } else {
      Self::Inside
    }
  }
}

/// `line` is its runs, in order, once each, none empty and no two neighbours of one role, each run taking on kitty's
/// screen the cells it says and all together `columns`.
fn check_cover(line: &Line, columns: u16, context: &str) {
  let spans: Vec<Span<'_>> = line.spans().collect();
  let context = format!("{spans:?}: {context}");
  assert_eq!(
    spans.iter().map(|span| span.text).collect::<String>(),
    line.text(),
    "{context}"
  );
  assert!(spans.iter().all(|span| !span.text.is_empty()), "{context}");
  assert!(spans.windows(2).all(|pair| pair[0].role != pair[1].role), "{context}");
  for span in &spans {
    assert_eq!(span.cells, kitty_cells(span.text), "{span:?}: {context}");
  }
  assert_eq!(
    spans.iter().map(|span| span.cells).sum::<usize>(),
    usize::from(columns),
    "{context}"
  );
}

/// Every line of `framed` is covered by its runs ([`check_cover`]), each run shows what its role says
/// ([`Drawn::shows`]), and a line between the frame's edges starts and ends with a side of the frame.
fn check_runs(level: &Level, framed: &Frame, context: &str) {
  let drawn = Drawn::of(level);
  for (index, line) in framed.lines.iter().enumerate() {
    let context = format!("line {index} {:?}: {context}", line.text());
    check_cover(line, framed.size.columns, &context);
    let place = Place::of(framed, index);
    let spans: Vec<Span<'_>> = line.spans().collect();
    for span in &spans {
      assert!(drawn.shows(span, place), "{span:?}, {place:?}: {context}");
    }
    if place == Place::Inside {
      let sides = [spans.first(), spans.last()].map(|span| span.map(|span| span.role));
      assert_eq!(sides, [Some(Role::Frame); 2], "{context}");
    }
  }
}

/// Read cell by cell, every key, header and description the framed box's content shows is a run of its role: the
/// key cells, headers and descriptions found by splitting each line at its gutters and separators (a cell without one
/// a key alone when it is a key cell of `level`) are, in order, the line's key, header and description runs.
fn check_every_text_in_its_role(level: &Level, framed: &Frame, context: &str) {
  let level_keys = Drawn::of(level).keys;
  for (line, inner) in framed.lines[1..framed.lines.len() - 1].iter().zip(content(framed)) {
    let (mut keys, mut headers, mut descs) = (Vec::new(), Vec::new(), Vec::new());
    for cell in inner.split(GUTTER).map(str::trim_end) {
      let row = cell
        .split_once(SEPARATOR)
        .or_else(|| cell.strip_suffix(SEPARATOR.trim_end()).map(|key| (key, "")));
      match row {
        Some((key, desc)) => {
          keys.push(key.trim_end());
          descs.push(desc);
        }
        None if level_keys.iter().any(|key| key == cell) => keys.push(cell),
        None if !cell.is_empty() && cell != "…" => headers.push(cell),
        None => {}
      }
    }
    let of_role = |role: Role| -> Vec<&str> {
      line
        .spans()
        .filter(|span| span.role == role)
        .map(|span| span.text.trim_end())
        .filter(|text| !text.is_empty())
        .collect()
    };
    descs.retain(|desc| !desc.is_empty());
    let context = format!("{:?}: {context}", line.text());
    assert_eq!(of_role(Role::Key), keys, "{context}");
    assert_eq!(of_role(Role::Header), headers, "{context}");
    assert_eq!(of_role(Role::Description), descs, "{context}");
  }
}

#[test]
fn every_run_of_every_line_has_the_role_of_what_it_shows_and_the_runs_cover_the_line_once_as_wide_as_it_is() {
  let mut rng = seeded();
  for run in 0..RUNS {
    let level = random_level(&mut rng);
    let roomy = roomy_area(&mut rng, &level);
    let cutting = cutting_area(&mut rng, &level);
    for area in [roomy, cutting] {
      let framed = frame(&level, area, area);
      let context = format!("run {run}, area {area:?}, level {level:?}");
      check_runs(&level, &framed, &context);
      check_every_text_in_its_role(&level, &framed, &context);
    }
    let area = Size {
      columns: rng.u16(1..=120),
      lines: rng.u16(1..=40),
    };
    let screen = Size {
      columns: rng.u16(1..=area.columns),
      lines: rng.u16(1..=area.lines),
    };
    check_runs(
      &level,
      &frame(&level, area, screen),
      &format!("run {run}, area {area:?}, screen {screen:?}, level {level:?}"),
    );
  }
}

#[test]
fn every_drawn_line_takes_on_kittys_screen_the_cells_the_layout_gave_it() {
  let mut rng = seeded();
  for run in 0..RUNS {
    let level = random_level(&mut rng);
    let area = cutting_area(&mut rng, &level);
    let context = format!("run {run}");
    let framed = check_fits(&level, area, area, &context);
    let context = format!("run {run}, area {area:?}, level {level:?}, box {framed:#?}");
    check_aligned(&framed, &context);
    check_cut_on_clusters(&level, &framed, &context);
  }
}
