//! Text as kitty 0.51.1 draws it: what of a text reaches the terminal and how many cells it takes there, shown and
//! measured once ([`Shown`]), and a line built of such texts, cut to a width, as wide as the sum of its parts, each
//! run of it marked with what it shows ([`Line`], [`Role`]).
//!
//! Control characters and the escape sequences they start are left out, as kitty's `wcswidth` skips them
//! (`kitty/wcswidth.c` states `IN_ESC`, `IN_CSI`, `IN_ST_TERMINATED`): nothing of a level reaches the terminal as a
//! control, and a left-out character takes no cell. So is a prepended mark (Arabic number signs and the like) that
//! prepends nothing drawn: at a text's end, before white space or before a character it does not join, kitty would
//! fold it into the box's own next cell, which it would then not draw.
//!
//! The rest is measured per extended grapheme cluster, as kitty draws one cluster per cell run (`wcswidth_step`,
//! `kitty/wcswidth.c:17-77`; on screen `draw_combining_char`, `kitty/screen.c:1420-1457`): a cluster is as wide as its
//! first character, by `unicode-width`, a regional indicator and the emoji modifier bases `unicode-width` draws narrow
//! being 2; the characters after it add nothing, but VS16 after an emoji presentation base on a 1-wide cell makes it
//! 2, VS15 after one on a 2-wide cell makes it 1, and Thai or Lao SARA AM on a 1-wide cell makes it 2. Every text the
//! box draws follows a space or `+`, so a text starting with a character that joins a base (a combining mark, ZWJ,
//! VS16, a skin tone, a spacing mark) is measured as joined to a space before it, as kitty draws it.
//!
//! Why this rule and not `unicode-width`'s own: on the 5,244 sequences of Unicode's `emoji-test.txt` 18.0, summing
//! `unicode-width` per code point, as the box did before, is wrong for about 3,500 and `UnicodeWidthStr` per cluster
//! for about 1,000; measured against kitty 0.51.1's `wcswidth` in context (`wcswidth(" " + text) - 1`) this rule is
//! wrong for none of them, for none of 10,487 emoji glued to text and to each other, and, of 5,000 random strings of
//! emoji, CJK, combining marks, selectors, controls and escape sequences (kitty given the text as shown), only for
//! the 49 that put a regional indicator pair right after a zero width space, which kitty draws as two lone
//! indicators. The limit it accepts: of the 149,813 assigned code points alone (Unicode 15.1, private use left out)
//! it gets 285 otherwise than kitty, all in rare use: 232 lone Hangul medial and final jamo and fillers, 31 spacing
//! marks that join no base, 19 format characters (the 3 interlinear annotation characters and 16 Egyptian
//! hieroglyph format controls), Khmer QAA and BEYYAL and the Devanagari caret, no prepended mark; and of 200,000
//! random strings of 1-10 pieces with joiners in odd places and controls between, 8,238 (4.1%), in six rare classes:
//! VS15 after an emoji `unicode-width` lists no text presentation for (about 2,300), a zero width space, soft hyphen
//! or word joiner right before a flag (about 2,400) or before a spacing mark (about 1,080), a lone Thai SARA AM beside
//! a selector (about 1,900), a lone medial jamo (261), and a prepended mark before the character it prepends, counted
//! by its `unicode-width` where kitty counts it by its own. Closing them needs kitty's own character table. The tests
//! below hold the rule to kitty's widths.
//!
//! Printable ASCII takes a fast path that is the same rule: each such character is a grapheme cluster of its own,
//! joins nothing and takes 1 cell, so a printable ASCII text measures its length and cuts at any byte; inside other
//! text, such a character and the other standalone ones (Latin-1, kana, CJK ideographs, fullwidth forms) are taken
//! without segmenting ([`Clusters`]). Tests hold both fast paths to the general one, the segmentation of the whole
//! text.

use std::borrow::Cow;

use unicode_segmentation::UnicodeSegmentation as _;
use unicode_width::{UnicodeWidthChar as _, UnicodeWidthStr as _};

/// A width in cells: a text's, a line's, a column's. A `usize`, not the box's `u16`, so that widths are summed exactly
/// and are clamped to the box's type only where a box is sized (`layout::box_size`). Additions cannot overflow for any
/// input that fits in memory: every cell is at least one byte of a text held in memory (printable ASCII and the box's
/// own spaces and glyphs take 1 cell in 1 byte, `…` 1 in 3, every 2-cell cluster at least 3 bytes), and a sum adds
/// only a few of the box's cells per part (separator, gutter, group mark, frame) to such widths. A subtraction takes a
/// part from a width that holds it; each is a `saturating_sub` with the reason it is exact beside it. A `u16` sum that
/// saturated at 65,535 and then had a part taken from it drew a line wider than its box or cut a text past its end.
pub type Cells = usize;

/// What ends a cut text: 1 cell (a test holds [`Shown::ELLIPSIS`] to the rule).
const ELLIPSIS: &str = "…";

const ESCAPE: char = '\u{1b}';
const BELL: char = '\u{7}';
/// Text presentation selector: after an emoji presentation base drawn 2 wide, 1 wide.
const VS15: char = '\u{FE0E}';
/// Emoji presentation selector: after an emoji presentation base drawn 1 wide, 2 wide.
const VS16: char = '\u{FE0F}';
/// Thai and Lao SARA AM, the spacing marks kitty widens a 1-wide cell with.
const SARA_AM: [char; 2] = ['\u{0E33}', '\u{0EB3}'];
/// Regional indicators, each 2 wide in kitty, alone or paired into a flag.
const REGIONAL_INDICATORS: std::ops::RangeInclusive<char> = '\u{1F1E6}'..='\u{1F1FF}';
/// The emoji modifier bases `unicode-width` draws 1 wide and kitty 2.
const WIDE_MODIFIER_BASES: [char; 9] = [
  '\u{261D}',
  '\u{26F9}',
  '\u{270C}',
  '\u{270D}',
  '\u{1F3CB}',
  '\u{1F3CC}',
  '\u{1F574}',
  '\u{1F575}',
  '\u{1F590}',
];

/// kitty 0.51.1's 27 prepended marks (`Grapheme_Cluster_Break=Prepend`, read with its `split_into_graphemes`): each
/// joins the character after it into its cluster. Every one `unicode-segmentation` prepends is among them (a test
/// holds it), so no shown text ends in one by either.
const PREPENDED_MARKS: [std::ops::RangeInclusive<char>; 15] = [
  '\u{600}'..='\u{605}',
  '\u{6DD}'..='\u{6DD}',
  '\u{70F}'..='\u{70F}',
  '\u{890}'..='\u{891}',
  '\u{8E2}'..='\u{8E2}',
  '\u{D4E}'..='\u{D4E}',
  '\u{110BD}'..='\u{110BD}',
  '\u{110CD}'..='\u{110CD}',
  '\u{111C2}'..='\u{111C3}',
  '\u{113D1}'..='\u{113D1}',
  '\u{1193F}'..='\u{1193F}',
  '\u{11941}'..='\u{11941}',
  '\u{11A84}'..='\u{11A89}',
  '\u{11D46}'..='\u{11D46}',
  '\u{11F02}'..='\u{11F02}',
];

/// A text as it reaches the terminal ([`shown`], less the prepended marks that prepend nothing drawn) and the cells
/// it takes there after a space, shown and measured once.
///
/// No shown text ends in a character that joins what follows it, and every text the box draws follows a space or the
/// group mark, so a line of shown texts, spaces and box glyphs ([`Line`]) takes the sum of their cells.
#[derive(Debug, PartialEq, Eq)]
pub struct Shown<'a> {
  text: Cow<'a, str>,
  cells: Cells,
}

impl<'a> Shown<'a> {
  /// What ends a cut text.
  pub const ELLIPSIS: Shown<'static> = Shown {
    text: Cow::Borrowed(ELLIPSIS),
    cells: 1,
  };

  /// `text` shown and measured: borrowed when nothing of it is left out.
  #[must_use]
  pub fn new(text: &'a str) -> Self {
    if is_printable_ascii(text) {
      return Self {
        text: Cow::Borrowed(text),
        cells: text.len(),
      };
    }
    let text = if text
      .chars()
      .any(|character| character.is_control() || is_prepended_mark(character))
    {
      without_lone_prepended_marks(shown(text))
    } else {
      Cow::Borrowed(text)
    };
    let cells = if text.is_ascii() {
      text.len()
    } else {
      clusters_cells(&text)
    };
    Self { text, cells }
  }

  pub fn text(&self) -> &str {
    &self.text
  }

  pub const fn cells(&self) -> Cells {
    self.cells
  }
}

/// What of a text a cut keeps: its first `end` bytes, taking `cells`, then `…` when `ellipsis`.
struct Kept {
  end: usize,
  cells: Cells,
  ellipsis: bool,
}

impl Kept {
  /// How much of `shown`, a text with nothing left to leave out taking `cells`, a cut to `columns` cells keeps: all of
  /// it when it fits, else its longest start of whole grapheme clusters that fits with `…` after it; nothing for no
  /// room.
  fn of(shown: &str, cells: Cells, columns: Cells) -> Self {
    if cells <= columns {
      return Self {
        end: shown.len(),
        cells,
        ellipsis: false,
      };
    }
    let Some(room) = columns.checked_sub(1) else {
      return Self {
        end: 0,
        cells: 0,
        ellipsis: false,
      };
    };
    let (end, cells) = if shown.is_ascii() {
      // A shown ASCII text is printable: as many cells as bytes, more than `room`.
      (room, room)
    } else {
      clusters_end(shown, room)
    };
    Self {
      end,
      cells,
      ellipsis: true,
    }
  }
  /// The cells kept, `…` included.
  fn cells(&self) -> Cells {
    self.cells + Cells::from(self.ellipsis) * Shown::ELLIPSIS.cells
  }

  /// The bytes kept, `…` included.
  fn bytes(&self) -> usize {
    self.end + usize::from(self.ellipsis) * ELLIPSIS.len()
  }

  /// What `text` keeps from byte `from` on, written after `line`.
  fn write(&self, text: &str, from: usize, line: &mut String) {
    line.push_str(&text[from..self.end]);
    if self.ellipsis {
      line.push_str(ELLIPSIS);
    }
  }
}

/// What a run of a line shows. The library marks every cell with one and draws none: the binary turns each into
/// attributes of its own, and every width is measured on the text alone, whatever its role.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
  /// The frame's edges and sides, and the spaces around the title in its top edge.
  Frame,
  /// The title, the path of the level shown included.
  Title,
  /// A section's header.
  Header,
  /// A row's key, a group row's mark included.
  Key,
  /// A row's description.
  Description,
  /// Every other cell: padding, the separator, the gutter, the spaces inside the frame's sides, the `…` line standing
  /// for the lines not shown, and blank lines.
  Plain,
}

/// One run of a line: its text and cells, all in one role.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Span<'a> {
  pub text: &'a str,
  pub cells: Cells,
  pub role: Role,
}

/// A run of a line: its bytes, its cells, and its role. Its length, not where it ends, so that a glyph put before
/// the line moves no run.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Run {
  bytes: usize,
  cells: Cells,
  role: Role,
}

/// A line of shown texts, spaces and 1-cell box glyphs: it takes the sum of their cells (see [`Shown`]), and each
/// part is marked with its role as it is added, one run per stretch of one role ([`Line::spans`]).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Line {
  text: String,
  cells: Cells,
  /// In order, their bytes adding up to the text's; none empty, no two neighbours of one role.
  runs: Vec<Run>,
}

impl Line {
  /// The empty line.
  pub(crate) const EMPTY: Self = Self {
    text: String::new(),
    cells: 0,
    runs: Vec::new(),
  };

  /// An empty line with room for `bytes` and `runs` before it grows.
  pub(crate) fn with_capacity(bytes: usize, runs: usize) -> Self {
    Self {
      text: String::with_capacity(bytes),
      cells: 0,
      runs: Vec::with_capacity(runs),
    }
  }

  #[must_use]
  pub fn text(&self) -> &str {
    &self.text
  }

  #[must_use]
  pub const fn cells(&self) -> Cells {
    self.cells
  }

  /// The line's runs, in order: their texts make up the line's text and their cells its cells.
  pub fn spans(&self) -> impl Iterator<Item = Span<'_>> {
    self.runs.iter().scan(0, |start, run| {
      let text = &self.text[*start..*start + run.bytes];
      *start += run.bytes;
      Some(Span {
        text,
        cells: run.cells,
        role: run.role,
      })
    })
  }

  /// How many runs the line has.
  pub(crate) const fn run_count(&self) -> usize {
    self.runs.len()
  }

  /// The bytes this line holds room for.
  #[cfg(test)]
  pub(crate) const fn capacity(&self) -> usize {
    self.text.capacity()
  }

  pub(crate) fn push(&mut self, role: Role, part: &Shown<'_>) {
    self.text.push_str(&part.text);
    self.mark(role, part.text.len(), part.cells);
  }

  /// `part` cut to `columns`: whole when it fits, else its longest start of whole grapheme clusters that fits with `…`
  /// after it, the `…` in `role` too; nothing for no room.
  pub(crate) fn push_cut(&mut self, role: Role, part: &Shown<'_>, columns: Cells) {
    let kept = Kept::of(&part.text, part.cells, columns);
    kept.write(&part.text, 0, &mut self.text);
    self.mark(role, kept.bytes(), kept.cells());
  }

  /// `count` of `glyph`, printable ASCII (a space, the group mark) or a box-drawing character: a grapheme cluster of
  /// its own, 1 cell.
  pub(crate) fn push_glyph(&mut self, role: Role, glyph: char, count: usize) {
    debug_assert!(matches!(glyph, ' '..='~' | '\u{2500}'..='\u{257F}'), "{glyph:?}");
    push_repeated(&mut self.text, glyph, count);
    self.mark(role, glyph.len_utf8() * count, count);
  }

  /// `glyph`, as [`Line::push_glyph`] takes it, before the line's text, in place.
  pub(crate) fn push_front_glyph(&mut self, role: Role, glyph: char) {
    debug_assert!(matches!(glyph, ' '..='~' | '\u{2500}'..='\u{257F}'), "{glyph:?}");
    let bytes = glyph.len_utf8();
    self.text.insert(0, glyph);
    self.cells += 1;
    match self.runs.first_mut() {
      Some(first) if first.role == role => {
        first.bytes += bytes;
        first.cells += 1;
      }
      Some(_) | None => self.runs.insert(0, Run { bytes, cells: 1, role }),
    }
  }

  /// `cells` spaces.
  pub(crate) fn pad(&mut self, cells: Cells) {
    self.push_glyph(Role::Plain, ' ', cells);
  }

  /// `line` cut as a text to at most `columns` cells, its runs keeping their roles and the `…` taking the role of the
  /// run it cuts, then padded to exactly `columns`.
  pub(crate) fn push_fit(&mut self, line: &Self, columns: Cells) {
    let kept = Kept::of(&line.text, line.cells, columns);
    let mut start = 0;
    let mut whole_cells: Cells = 0;
    for run in &line.runs {
      let end = start + run.bytes;
      if end <= kept.end {
        self.text.push_str(&line.text[start..end]);
        self.mark(run.role, run.bytes, run.cells);
        start = end;
        whole_cells += run.cells;
        continue;
      }
      // The cut falls in this run: its start that is kept, then `…` in its role.
      let before = self.text.len();
      kept.write(&line.text, start, &mut self.text);
      // Exact: the kept start's cells are the sum of its parts', the whole runs before this one among them.
      self.mark(
        run.role,
        self.text.len() - before,
        kept.cells().saturating_sub(whole_cells),
      );
      break;
    }
    // Exact: what a cut keeps takes at most `columns`.
    self.pad(columns.saturating_sub(kept.cells()));
  }

  /// `bytes` just appended to the text, taking `cells`, in `role`: the last run grown when it has that role, else a
  /// new run; nothing when nothing was appended.
  fn mark(&mut self, role: Role, bytes: usize, cells: Cells) {
    if bytes == 0 {
      return;
    }
    self.cells += cells;
    match self.runs.last_mut() {
      Some(last) if last.role == role => {
        last.bytes += bytes;
        last.cells += cells;
      }
      Some(_) | None => self.runs.push(Run { bytes, cells, role }),
    }
  }

  /// The line built, trailing white space dropped, and the runs holding only that white space with it. Each white
  /// space character there is a grapheme cluster of its own: white space joins nothing and nothing before it joins it,
  /// no shown text ending in a prepended mark.
  pub(crate) fn trimmed(mut self) -> Self {
    let kept = self.text.trim_end().len();
    let mut end = self.text.len();
    // Bounded by the runs: each turn drops the last run, or ends it at `kept` and the next turn stops.
    while let Some(last) = self.runs.last_mut() {
      if end <= kept {
        break;
      }
      let start = end - last.bytes;
      let from = start.max(kept);
      let dropped = white_space_cells(&self.text[from..end]);
      // Exact: the line's cells are the sum of its runs', and the dropped white space ends this run, each character a
      // cluster of its own counted there by the same rule.
      self.cells = self.cells.saturating_sub(dropped);
      if from == start {
        self.runs.pop();
      } else {
        last.bytes = kept - start;
        last.cells = last.cells.saturating_sub(dropped);
      }
      end = start;
    }
    self.text.truncate(kept);
    self
  }
}

/// 64 spaces and 64 of the frame's rule, the glyphs a box repeats most: padding and its edges.
const SPACES: &str = "                                                                ";
const RULES: &str = "────────────────────────────────────────────────────────────────";

/// `count` of `glyph` after `text`: spaces and the frame's rule copied from [`SPACES`] and [`RULES`], up to 64 at a
/// time, any other glyph one by one. The measured gain (release build, the Chord spec's root level at 200x60, best of 4 runs of
/// 40,000 frames): 5.3 µs a frame, against 5.8 µs pushing spaces one by one and 5.7 µs pushing the rule one by one.
fn push_repeated(text: &mut String, glyph: char, count: usize) {
  let run = match glyph {
    ' ' => SPACES,
    '─' => RULES,
    _ => {
      text.extend(std::iter::repeat_n(glyph, count));
      return;
    }
  };
  let unit = glyph.len_utf8();
  text.reserve(unit * count);
  let mut left = count;
  // Bounded by `count`: each turn takes up to 64 off it.
  while left > 0 {
    let taken = left.min(run.len() / unit);
    text.push_str(&run[..taken * unit]);
    left -= taken;
  }
}

/// The cells of `white_space`, each character a grapheme cluster of its own.
fn white_space_cells(white_space: &str) -> Cells {
  if is_printable_ascii(white_space) {
    white_space.len()
  } else {
    white_space
      .chars()
      .map(|space| cluster_cells(space.encode_utf8(&mut [0; 4])))
      .sum()
  }
}

/// Printable ASCII: each character a grapheme cluster of its own, 1 cell, joining nothing.
fn is_printable_ascii(text: &str) -> bool {
  text.bytes().all(|byte| (b' '..=b'~').contains(&byte))
}

/// The cells of `shown`, a text with nothing left to leave out, by its grapheme clusters: the general path.
fn clusters_cells(shown: &str) -> Cells {
  clusters(shown).map(|(_, cells)| cells).sum()
}

/// The bytes and cells of `shown`'s longest start of whole grapheme clusters within `room` cells: the general path.
fn clusters_end(shown: &str, room: Cells) -> (usize, Cells) {
  let mut used: Cells = 0;
  let mut end = 0;
  for (cluster, cells) in clusters(shown) {
    let next = used + cells;
    if next > room {
      break;
    }
    used = next;
    end += cluster.len();
  }
  (end, used)
}

/// Whether `character` is one of [`PREPENDED_MARKS`]: first within their span less its widest gap, which holds kana,
/// CJK and Hangul (emoji lie past its end).
fn is_prepended_mark(character: char) -> bool {
  ('\u{600}'..='\u{11F02}').contains(&character)
    && !('\u{D4F}'..='\u{110BC}').contains(&character)
    && PREPENDED_MARKS.iter().any(|marks| marks.contains(&character))
}

/// `shown` without the prepended marks that prepend nothing drawn: a run of them at its end, before white space or
/// before a character the run's last mark does not join. `shown` itself when it holds none.
fn without_lone_prepended_marks(shown: Cow<'_, str>) -> Cow<'_, str> {
  if !shown.chars().any(is_prepended_mark) {
    return shown;
  }
  let mut kept = String::with_capacity(shown.len());
  let mut marks_from: Option<usize> = None;
  for character in shown.chars() {
    if is_prepended_mark(character) {
      marks_from.get_or_insert(kept.len());
    } else if let Some(from) = marks_from.take() {
      let prepends = kept[from..]
        .chars()
        .next_back()
        .is_some_and(|mark| !character.is_whitespace() && one_cluster(mark, character));
      if !prepends {
        kept.truncate(from);
      }
    }
    kept.push(character);
  }
  if let Some(from) = marks_from {
    kept.truncate(from);
  }
  Cow::Owned(kept)
}

/// `text` as it reaches the terminal: control characters and the escape sequences they start left out; `text` itself
/// when it holds no control character.
fn shown(text: &str) -> Cow<'_, str> {
  if !text.chars().any(char::is_control) {
    return Cow::Borrowed(text);
  }
  let mut kept = String::with_capacity(text.len());
  text
    .chars()
    .fold(Escape::Text, |escape, character| escape.step(character, &mut kept));
  Cow::Owned(kept)
}

/// Where in an escape sequence a text is, as kitty's `wcswidth` reads one.
#[derive(Clone, Copy)]
enum Escape {
  /// Outside any escape sequence.
  Text,
  /// After ESC.
  Started,
  /// After ESC `[`, until a final byte.
  ControlSequence,
  /// After ESC `P`, `]`, `X`, `^` or `_`, until BEL or ESC `\`.
  UntilTerminator { after_escape: bool },
}

impl Escape {
  /// The state after `character`, kept in `kept` when it reaches the terminal as text.
  fn step(self, character: char, kept: &mut String) -> Self {
    match self {
      Self::Text => Self::text(character, kept),
      Self::Started => Self::after_escape(character, kept),
      Self::ControlSequence if ('\u{40}'..='\u{7e}').contains(&character) => Self::Text,
      Self::ControlSequence => self,
      Self::UntilTerminator { after_escape } if character == BELL || (character == '\\' && after_escape) => Self::Text,
      Self::UntilTerminator { .. } => Self::UntilTerminator {
        after_escape: character == ESCAPE,
      },
    }
  }

  /// The state after ESC then `character`: a sequence started, a two-character one ended, or ESC alone left out.
  fn after_escape(character: char, kept: &mut String) -> Self {
    match character {
      '[' => Self::ControlSequence,
      'P' | ']' | 'X' | '^' | '_' => Self::UntilTerminator { after_escape: false },
      'D'
      | 'E'
      | 'H'
      | 'M'
      | 'N'
      | 'O'
      | 'Z'
      | '6'..='9'
      | '='
      | '>'
      | 'F'
      | 'c'
      | 'l'
      | 'm'
      | 'n'
      | 'o'
      | '|'
      | '}'
      | '~' => Self::Text,
      _ => Self::text(character, kept),
    }
  }

  fn text(character: char, kept: &mut String) -> Self {
    if character == ESCAPE {
      return Self::Started;
    }
    if !character.is_control() {
      kept.push(character);
    }
    Self::Text
  }
}

/// `shown`'s extended grapheme clusters, each with its cells: the first as joined to a space before it.
fn clusters(shown: &str) -> Clusters<'_> {
  Clusters {
    rest: shown,
    run: "".graphemes(true),
    first: true,
  }
}

/// Characters each a grapheme cluster of its own wherever they stand (`Grapheme_Cluster_Break=Other`, not extended
/// pictographic) and as wide as `unicode-width` says: printable ASCII, Latin-1 letters and signs, kana, CJK
/// ideographs and fullwidth forms. A test holds each to the segmentation.
fn is_standalone(character: char) -> bool {
  matches!(
    character,
    ' '..='~'
      | '\u{A0}'..='\u{A8}'
      | '\u{AA}'..='\u{AC}'
      | '\u{AF}'..='\u{FF}'
      | '\u{3041}'..='\u{3096}'
      | '\u{30A1}'..='\u{30FA}'
      | '\u{3400}'..='\u{4DBF}'
      | '\u{4E00}'..='\u{9FFF}'
      | '\u{FF01}'..='\u{FF60}'
  )
}

/// The walk over a text's grapheme clusters. A standalone character followed by another or by the end is a cluster
/// alone, measured without segmenting; the rest is segmented in runs that end before a standalone character, where
/// the segmentation always breaks unless a prepended mark comes before it. The measured gain (release build, one core,
/// median of 40 rounds, against the per-code-point rule before issue 20): 1,000 rows of CJK words frame in 0.54 ms
/// (0.63), of accented and combining words in 0.58 ms (0.66), of those mixed with emoji in 0.79 ms (0.83); in an
/// earlier run, segmenting every character, the mix took 0.85 ms against 0.89 ms. The limits it accepts: rows of
/// emoji sequences alone take 0.97 ms (0.84), segmented throughout and laid out in more columns than that rule's wider
/// count allows; and the standalone set is a list a test holds to `unicode-segmentation`, so a dependency update that
/// moves one of its characters fails that test rather than drawing wrong.
struct Clusters<'t> {
  /// The text after the run being segmented.
  rest: &'t str,
  run: unicode_segmentation::Graphemes<'t>,
  first: bool,
}

impl<'t> Iterator for Clusters<'t> {
  type Item = (&'t str, Cells);

  fn next(&mut self) -> Option<Self::Item> {
    let cluster = match self.run.next() {
      Some(cluster) => cluster,
      None => self.next_run()?,
    };
    let first = std::mem::take(&mut self.first);
    let cells = if cluster.len() == 1 {
      // Printable ASCII: nothing shown is a control.
      1
    } else if first {
      leading_cells(cluster)
    } else {
      cluster_cells(cluster)
    };
    Some((cluster, cells))
  }
}

impl<'t> Clusters<'t> {
  /// The next standalone character alone, or the first cluster of the next run to segment.
  fn next_run(&mut self) -> Option<&'t str> {
    let mut characters = self.rest.char_indices();
    let (_, first) = characters.next()?;
    let mut previous = first;
    let end = characters
      .find(|&(_, character)| {
        let breaks = is_standalone(character) && !is_prepended_mark(previous);
        previous = character;
        breaks
      })
      .map_or(self.rest.len(), |(at, _)| at);
    let (run, rest) = self.rest.split_at(end);
    self.rest = rest;
    if is_standalone(first) && run.len() == first.len_utf8() {
      return Some(run);
    }
    self.run = run.graphemes(true);
    self.run.next()
  }
}

/// The cells a text's first cluster takes after a space: a cluster whose first character joins a base widens the
/// space's cell or adds nothing.
fn leading_cells(cluster: &str) -> Cells {
  match cluster.chars().next() {
    // Exact: a space's cell run is never narrower than the space's 1 cell (only SARA AM widens it, to 2, and VS15
    // narrows only a run that is 2 to 1).
    Some(first) if joins_a_base(first) => Cell::of(' ').joined(cluster.chars()).saturating_sub(1),
    _ => cluster_cells(cluster),
  }
}

fn cluster_cells(cluster: &str) -> Cells {
  let mut characters = cluster.chars();
  characters.next().map_or(0, |base| Cell::of(base).joined(characters))
}

/// One cell run being drawn, as `wcswidth_step` keeps it: its cells so far, the width the next selector or mark acts
/// on (0 once one acted on nothing, else the run's cells) and the character before.
struct Cell {
  cells: Cells,
  open: Cells,
  previous: char,
}

impl Cell {
  fn of(base: char) -> Self {
    // The least of both sets is the first wide modifier base.
    let cells = if base >= WIDE_MODIFIER_BASES[0]
      && (REGIONAL_INDICATORS.contains(&base) || WIDE_MODIFIER_BASES.contains(&base))
    {
      2
    } else {
      base.width().unwrap_or(0)
    };
    Self {
      cells,
      open: cells,
      previous: base,
    }
  }

  /// The cells once `rest`, the characters joined to the base, are drawn into it.
  fn joined(mut self, rest: impl Iterator<Item = char>) -> Cells {
    for character in rest {
      self.join(character);
      self.previous = character;
    }
    self.cells
  }

  fn join(&mut self, character: char) {
    match character {
      VS16 if self.open == 1 && pair_cells(self.previous, VS16) == 2 => self.widen_to(2),
      VS15 if self.open == 2 && pair_cells(self.previous, VS15) == 1 => self.widen_to(1),
      VS15 | VS16 => self.open = 0,
      _ if self.open == 1 && SARA_AM.contains(&character) => self.widen_to(2),
      _ => {}
    }
  }

  /// The run made `open` wide: a selector or mark acts only on a run still open, which is as wide as its cells.
  fn widen_to(&mut self, open: Cells) {
    self.cells = open;
    self.open = open;
  }
}

/// Whether `character` joins a base before it into one grapheme cluster.
fn joins_a_base(character: char) -> bool {
  one_cluster('a', character)
}

/// Whether `first` then `second` make one grapheme cluster.
fn one_cluster(first: char, second: char) -> bool {
  pair(first, second, &mut [0; 8]).graphemes(true).nth(1).is_none()
}

/// `unicode-width`'s cells for `first` then `second`: how it draws a variation sequence.
fn pair_cells(first: char, second: char) -> usize {
  pair(first, second, &mut [0; 8]).width()
}

/// `first` then `second`, written into `buffer`.
fn pair(first: char, second: char, buffer: &mut [u8; 8]) -> &str {
  let first_length = first.encode_utf8(buffer).len();
  let length = first_length + second.encode_utf8(&mut buffer[first_length..]).len();
  std::str::from_utf8(&buffer[..length]).unwrap_or_default()
}

/// The rule against kitty's widths and the Python text-cells table (`scripts/text_cells.py`).
///
/// `tests/fixtures/kitty-text-widths.json` holds, for each of its texts, the cells kitty 0.51.1 draws it in after a
/// space: `wcswidth(" " + text) - 1`. `tests/property.rs` and the live test `test_live_which_key_text.py` read it too.
/// To add a text, put it in the fixture with any `cells`; then, from the repository root, write every text's cells
/// with the installed kitty (`+runpy` starts no window):
///
/// ```text
/// kitty +runpy '
/// import json, sys
/// from kitty.constants import str_version
/// from kitty.fast_data_types import wcswidth
/// path = sys.argv[1]
/// rows = []
/// for width in json.load(open(path))["widths"]:
///     rows.append("  " + json.dumps({"text": width["text"], "cells": wcswidth(" " + width["text"]) - 1}))
/// open(path, "w").write("{\"kitty\": \"" + str_version + "\", \"widths\": [\n" + ",\n".join(rows) + "\n]}\n")
/// ' crates/which_key/tests/fixtures/kitty-text-widths.json
/// ```
#[cfg(test)]
mod tests {
  use serde::Deserialize;
  use unicode_segmentation::UnicodeSegmentation as _;

  use super::*;

  const KITTY_WIDTHS: &str = include_str!("../tests/fixtures/kitty-text-widths.json");

  #[derive(Deserialize)]
  struct KittyWidths {
    kitty: String,
    widths: Vec<KittyWidth>,
  }

  #[derive(Deserialize)]
  struct KittyWidth {
    text: String,
    cells: Cells,
  }

  fn kitty_widths() -> KittyWidths {
    serde_json::from_str(KITTY_WIDTHS).expect("the fixture parses")
  }

  fn cells(text: &str) -> Cells {
    Shown::new(text).cells()
  }

  /// `part` cut to `columns` as a line holds it ([`Line::push_cut`]): its text and cells.
  fn cut_shown(part: &Shown<'_>, columns: Cells) -> (String, Cells) {
    let mut line = Line::EMPTY;
    line.push_cut(Role::Description, part, columns);
    (line.text, line.cells)
  }

  fn cut(text: &str, columns: Cells) -> String {
    cut_shown(&Shown::new(text), columns).0
  }

  /// `text` alone on a line, that line fitted to `columns` ([`Line::push_fit`]).
  fn fit(text: &str, columns: Cells) -> String {
    let mut part = Line::EMPTY;
    part.push(Role::Description, &Shown::new(text));
    let mut fitted = Line::EMPTY;
    fitted.push_fit(&part, columns);
    fitted.text
  }

  /// `line`'s runs: none empty, no two neighbours of one role, their texts making up the line's text in order, each
  /// taking the cells of its text by the general path, and their cells adding up to the line's.
  fn assert_runs_cover(line: &Line, context: &str) {
    let spans: Vec<Span<'_>> = line.spans().collect();
    assert!(spans.iter().all(|span| !span.text.is_empty()), "{context}: {spans:?}");
    assert!(
      spans.windows(2).all(|pair| pair[0].role != pair[1].role),
      "{context}: {spans:?}"
    );
    assert_eq!(
      spans.iter().map(|span| span.text).collect::<String>(),
      line.text(),
      "{context}"
    );
    for span in &spans {
      assert_eq!(span.cells, segmented_cells(span.text), "{context}: {span:?}");
    }
    assert_eq!(
      spans.iter().map(|span| span.cells).sum::<Cells>(),
      line.cells(),
      "{context}"
    );
  }

  #[test]
  fn every_text_takes_the_cells_kitty_draws_it_in() {
    let kitty = kitty_widths();
    assert_eq!(kitty.kitty, "0.51.1");
    let differ: Vec<(&str, Cells, Cells)> = kitty
      .widths
      .iter()
      .filter(|width| cells(&width.text) != width.cells)
      .map(|width| (width.text.as_str(), width.cells, cells(&width.text)))
      .collect();
    assert_eq!(differ, [], "(text, kitty's cells, the rule's cells)");
  }

  /// One measuring case of the Python text-cells table.
  struct Measured {
    python: &'static str,
    text: &'static str,
    cells: Cells,
  }

  /// `scripts/tests/which_key/test_text_cells.py`'s widths, each case kept: `char_width` of one character and
  /// `cell_width` of a text are both [`Shown::cells`] here.
  const TEXT_CELLS: &[Measured] = &[
    Measured {
      python: "CharWidthTest a",
      text: "a",
      cells: 1,
    },
    Measured {
      python: "CharWidthTest 你",
      text: "你",
      cells: 2,
    },
    Measured {
      python: "CharWidthTest →",
      text: "→",
      cells: 1,
    },
    Measured {
      python: "CharWidthTest Ａ",
      text: "Ａ",
      cells: 2,
    },
    Measured {
      python: "CharWidthTest \\x00, a control",
      text: "\u{0}",
      cells: 0,
    },
    Measured {
      python: "CharWidthTest \\x07, a control",
      text: "\u{7}",
      cells: 0,
    },
    Measured {
      python: "CharWidthTest \\x7f, a control",
      text: "\u{7f}",
      cells: 0,
    },
    Measured {
      python: "CharWidthTest \\u0301, combining acute (Mn)",
      text: "\u{301}",
      cells: 0,
    },
    Measured {
      python: "CharWidthTest \\u093e, Devanagari vowel sign aa (Mc)",
      text: "\u{93e}",
      cells: 0,
    },
    Measured {
      python: "CharWidthTest \\u200d, zero width joiner (Cf)",
      text: "\u{200d}",
      cells: 0,
    },
    Measured {
      python: "CellWidthTest abc",
      text: "abc",
      cells: 3,
    },
    Measured {
      python: "CellWidthTest 你好",
      text: "你好",
      cells: 4,
    },
    Measured {
      python: "CellWidthTest café, precomposed é",
      text: "café",
      cells: 4,
    },
    Measured {
      python: "CellWidthTest ＡＢ, fullwidth letters",
      text: "ＡＢ",
      cells: 4,
    },
    Measured {
      python: "CellWidthTest e\\u0301, decomposed é",
      text: "e\u{301}",
      cells: 1,
    },
    Measured {
      python: "CellWidthTest \\u0915\\u093e, Devanagari kaa: base and spacing mark",
      text: "\u{915}\u{93e}",
      cells: 1,
    },
    Measured {
      python: "CellWidthTest a\\u200db, joined by a zero width joiner",
      text: "a\u{200d}b",
      cells: 2,
    },
    Measured {
      python: "CellWidthTest the empty text",
      text: "",
      cells: 0,
    },
    Measured {
      python: "SGR escapes take no cells",
      text: "\u{1b}[1;35ma\u{1b}[22;39m  →  你",
      cells: 8,
    },
  ];

  /// One cutting case of the Python text-cells table: `text` cut ([`Shown::cut`]) or fitted (`pad`) to `columns`.
  struct Cut {
    python: &'static str,
    text: &'static str,
    columns: Cells,
    shown: &'static str,
  }

  /// `test_text_cells.py`'s `truncate` and `pad` cases, each kept. Its `truncate("x", -5)` has no case: a width here
  /// is unsigned, so a negative one cannot be asked for.
  const TRUNCATED: &[Cut] = &[
    Cut {
      python: "TruncateTest.test_keeps_text_that_fits, 10",
      text: "hello",
      columns: 10,
      shown: "hello",
    },
    Cut {
      python: "TruncateTest.test_keeps_text_that_fits, 5",
      text: "hello",
      columns: 5,
      shown: "hello",
    },
    Cut {
      python: "TruncateTest.test_cuts_with_an_ellipsis",
      text: "hello",
      columns: 3,
      shown: "he…",
    },
    Cut {
      python: "TruncateTest.test_never_cuts_a_wide_glyph_in_half",
      text: "你好世界",
      columns: 4,
      shown: "你…",
    },
    Cut {
      python: "TruncateTest.test_no_room_gives_nothing, x at 0",
      text: "x",
      columns: 0,
      shown: "",
    },
    Cut {
      python: "TruncateTest.test_no_room_gives_nothing, the empty text at 0",
      text: "",
      columns: 0,
      shown: "",
    },
  ];

  const PADDED: &[Cut] = &[
    Cut {
      python: "PadAndFitTest.test_pad_fills_to_the_width, 你 at 4",
      text: "你",
      columns: 4,
      shown: "你  ",
    },
    Cut {
      python: "PadAndFitTest.test_pad_fills_to_the_width, abc at 3",
      text: "abc",
      columns: 3,
      shown: "abc",
    },
  ];

  #[test]
  fn python_text_cells_widths_hold() {
    for case in TEXT_CELLS {
      assert_eq!(cells(case.text), case.cells, "{}", case.python);
    }
    // SGR escapes are left out of the text shown.
    assert_eq!(shown("\u{1b}[1;35ma\u{1b}[22;39m  →  你"), "a  →  你");
  }

  #[test]
  fn python_text_cells_cuts_and_pads_hold() {
    for case in TRUNCATED {
      assert_eq!(cut(case.text, case.columns), case.shown, "{}", case.python);
      assert!(cells(case.shown) <= case.columns, "{}", case.python);
    }
    assert_eq!(cells("你…"), 3, "TruncateTest.test_never_cuts_a_wide_glyph_in_half");
    for case in PADDED {
      assert_eq!(fit(case.text, case.columns), case.shown, "{}", case.python);
    }
  }

  #[test]
  fn python_text_cells_fit_is_exactly_the_width() {
    // PadAndFitTest.test_fit_is_exactly_the_width
    for text in ["", "ab", "你好世界", &"e\u{301}".repeat(6)] {
      for columns in 0..8 {
        assert_eq!(cells(&fit(text, columns)), columns, "{text:?} at {columns}");
      }
    }
  }

  #[test]
  fn controls_and_escape_sequences_are_left_out_and_clean_text_is_not_copied() {
    for (text, kept) in [
      ("tab\there", "tabhere"),
      ("cr\rx nl\nx", "crx nlx"),
      ("bell\u{7}x", "bellx"),
      ("esc\u{1b}[31mred", "escred"),
      ("\u{1b}]0;title\u{7}osc", "osc"),
      ("\u{1b}]8;;https://x\u{1b}\\link\u{1b}]8;;\u{1b}\\", "link"),
      ("\u{1b}cx \u{1b}7y", "x y"),
      ("c1 \u{9b}31m \u{85}nel", "c1 31m nel"),
      ("an escape at the end \u{1b}", "an escape at the end "),
      ("an unended \u{1b}[31", "an unended "),
      ("\u{1b}a", "a"),
    ] {
      assert_eq!(shown(text), kept, "{text:?}");
    }
    assert!(matches!(shown("日本語 e\u{301} ❤\u{fe0f}"), Cow::Borrowed(_)));
    assert!(matches!(Shown::new("日本語 e\u{301} ❤\u{fe0f}").text, Cow::Borrowed(_)));
  }

  #[test]
  fn the_ellipsis_and_the_empty_text_take_the_cells_of_the_rule() {
    assert_eq!(Shown::new(ELLIPSIS), Shown::ELLIPSIS);
    assert_eq!(Shown::new("").cells(), 0);
  }

  #[test]
  fn a_prepended_mark_that_prepends_nothing_drawn_is_left_out() {
    for (text, kept, cells) in [
      ("page \u{600}", "page ", 5),
      ("a\u{600} b", "a b", 3),
      ("a\u{600}\u{200b}x", "a\u{200b}x", 2),
      ("a\u{600}\u{600}", "a", 1),
      ("\u{600}", "", 0),
      ("\u{d4e} ", " ", 1),
      ("\u{70f}\u{11d46}", "", 0),
      ("a\u{600}\t", "a", 1),
      ("\u{600}1", "\u{600}1", 1),
      ("\u{600}\u{600}1", "\u{600}\u{600}1", 1),
      ("x \u{6dd}\u{663}", "x \u{6dd}\u{663}", 3),
    ] {
      let shown = Shown::new(text);
      assert_eq!((shown.text(), shown.cells()), (kept, cells), "{text:?}");
    }
  }

  #[test]
  fn every_character_the_segmentation_prepends_is_a_prepended_mark() {
    let prepends: Vec<char> = (char::MIN..=char::MAX)
      .filter(|&character| !character.is_control() && one_cluster(character, 'a'))
      .filter(|&character| !is_prepended_mark(character))
      .collect();
    assert_eq!(prepends, [], "join `a` after them but are not in PREPENDED_MARKS");
  }

  /// The general path alone: `shown`'s clusters, each by the segmentation and measured by the cluster rule, no
  /// character taken as standalone and no text as printable ASCII.
  fn segmented(shown: &str) -> Vec<(&str, Cells)> {
    shown
      .graphemes(true)
      .enumerate()
      .map(|(index, cluster)| {
        let cells = if index == 0 {
          leading_cells(cluster)
        } else {
          cluster_cells(cluster)
        };
        (cluster, cells)
      })
      .collect()
  }

  fn segmented_cells(shown: &str) -> Cells {
    segmented(shown).iter().map(|&(_, cells)| cells).sum()
  }

  /// The general path's cut of `shown`: its longest start of whole clusters within `columns` and `…`.
  fn segmented_cut(shown: &str, columns: Cells) -> (String, Cells) {
    let cells = segmented_cells(shown);
    if cells <= columns {
      return (shown.to_owned(), cells);
    }
    let Some(room) = columns.checked_sub(1) else {
      return (String::new(), 0);
    };
    let mut used = 0;
    let kept: String = segmented(shown)
      .into_iter()
      .take_while(|&(_, cells)| {
        used += cells;
        used <= room
      })
      .map(|(cluster, _)| cluster)
      .collect();
    let kept_cells = segmented_cells(&kept);
    (format!("{kept}{ELLIPSIS}"), kept_cells + 1)
  }

  #[test]
  fn printable_ascii_takes_a_fast_path_that_is_the_general_rule() {
    let printable: Vec<char> = (' '..='~').collect();
    let texts = std::iter::once(String::new())
      .chain(printable.iter().map(char::to_string))
      .chain(
        printable
          .iter()
          .flat_map(|&first| printable.iter().map(move |&second| format!("{first}{second}"))),
      );
    for text in texts {
      let shown = Shown::new(&text);
      assert_eq!(shown.cells(), segmented_cells(&text), "{text:?}");
      for columns in 0..=3 {
        assert_eq!(
          cut_shown(&shown, columns),
          segmented_cut(&text, columns),
          "{text:?} at {columns}"
        );
      }
    }
    for width in &kitty_widths().widths {
      let text = Shown::new(&width.text);
      for &ascii in &printable {
        let mixed = format!("{}{ascii}", text.text());
        assert_eq!(segmented_cells(&mixed), text.cells() + 1, "{mixed:?}");
      }
    }
  }

  #[test]
  fn every_standalone_character_is_a_cluster_of_its_own_wherever_it_stands() {
    // Before each: a base it could extend, an emoji and ZWJ, a Hangul leading jamo and syllable, a regional indicator;
    // after each: a base it could prepend, Hangul vowel and trailing jamo, a regional indicator.
    let before = ["a", "\u{1f600}\u{200d}", "\u{1100}", "\u{ac00}", "\u{1f1e9}"];
    let after = ['a', '\u{1161}', '\u{11a8}', '\u{1f1ea}'];
    let joined: Vec<char> = (char::MIN..=char::MAX)
      .filter(|&character| is_standalone(character))
      .filter(|&character| {
        before
          .iter()
          .any(|start| format!("{start}{character}").graphemes(true).count() == start.graphemes(true).count())
          || after.iter().any(|&end| one_cluster(character, end))
          || character.width().unwrap_or(0) != cluster_cells(character.encode_utf8(&mut [0; 4]))
      })
      .collect();
    assert_eq!(joined, [], "standalone, but joined or widened");
  }

  #[test]
  fn the_cluster_walk_is_the_segmentation() {
    let mut pieces: Vec<String> = kitty_widths().widths.into_iter().map(|width| width.text).collect();
    pieces.extend(
      [
        "a",
        "Z",
        " ",
        "~",
        "é",
        "\u{a0}",
        "日",
        "ｱ",
        "ア",
        "Ａ",
        "\u{600}",
        "\u{600}1",
        "\u{d4e}",
        "\u{e33}",
        "\u{301}",
        "\u{200d}",
        "\u{fe0f}",
        "\u{1f3fd}",
        "\u{1f1e9}",
      ]
      .map(String::from),
    );
    for first in &pieces {
      for second in &pieces {
        let text = format!("{first}{second}");
        let shown = without_lone_prepended_marks(shown(&text));
        assert_eq!(clusters(&shown).collect::<Vec<_>>(), segmented(&shown), "{shown:?}");
      }
    }
  }

  /// Texts a line may hold: kitty's measured ones, texts with prepended marks around them and texts ending in white
  /// space.
  fn line_parts() -> Vec<String> {
    let mut parts: Vec<String> = kitty_widths().widths.into_iter().map(|width| width.text).collect();
    let measured = parts.clone();
    for text in measured.iter().take(40) {
      parts.push(format!("{text}\u{600}"));
      parts.push(format!("\u{600}{text}"));
      parts.push(format!("{text}\u{d4e}\u{200b}"));
      parts.push(format!("{text}\u{3000}"));
    }
    parts.extend(
      [
        "a\u{600}",
        "\u{110bd}",
        "\u{11f02} x",
        "tab\t",
        "ideographic\u{3000}",
        "nbsp\u{a0}",
      ]
      .map(String::from),
    );
    parts
  }

  #[test]
  fn a_line_takes_the_cells_of_its_parts() {
    let separator = Shown::new("  →  ");
    let texts = line_parts();
    let parts: Vec<Shown<'_>> = texts.iter().map(|text| Shown::new(text)).collect();
    for (index, first) in parts.iter().enumerate() {
      for (offset, second) in parts.iter().enumerate().skip(index % 7).step_by(7) {
        for columns in [0, 1, 2, 3, first.cells(), usize::from(u16::MAX), Cells::MAX] {
          let mut line = Line::with_capacity(0, 0);
          if offset % 2 == 0 {
            line.push_glyph(Role::Key, '+', 1);
          }
          line.push_cut(Role::Key, first, columns);
          line.pad(offset % 3);
          line.push(Role::Plain, &separator);
          line.push(Role::Description, second);
          line.pad(offset % 2);
          let built = line.trimmed();
          let context = format!("{:?} then {:?} cut to {columns}", first.text(), second.text());
          assert_eq!(built.cells(), segmented_cells(built.text()), "{context}");
          assert_runs_cover(&built, &context);
          // Cut by up to 3 cells, or padded by 1.
          let width = (built.cells() + 1).saturating_sub(offset % 5);
          let mut fitted = Line::with_capacity(0, 0);
          fitted.push_fit(&built, width);
          assert_eq!(fitted.cells(), width, "{context}, the line fitted to {width}");
          assert_runs_cover(&fitted, &format!("{context}, the line fitted to {width}"));
        }
      }
    }
  }

  #[test]
  fn a_cut_ends_on_a_cluster_boundary_and_never_splits_a_wide_character() {
    for (text, columns, expected) in [
      ("日本語", 6, "日本語"),
      ("日本語", 5, "日本…"),
      ("日本語", 4, "日…"),
      ("日本語", 3, "日…"),
      ("日本語", 2, "…"),
      ("日本語", 1, "…"),
      (
        "\u{1f468}\u{200d}\u{1f469}\u{200d}\u{1f467} family",
        3,
        "\u{1f468}\u{200d}\u{1f469}\u{200d}\u{1f467}…",
      ),
      ("\u{1f468}\u{200d}\u{1f469}\u{200d}\u{1f467} family", 2, "…"),
      ("❤\u{fe0f}xy", 3, "❤\u{fe0f}…"),
      ("❤\u{fe0f}xy", 2, "…"),
      ("\u{1f1e9}\u{1f1ea}\u{1f1eb}\u{1f1f7}", 3, "\u{1f1e9}\u{1f1ea}…"),
      ("\u{1f1e9}\u{1f1ea}\u{1f1eb}\u{1f1f7}", 2, "…"),
      ("\u{1f44d}\u{1f3fd} ok", 3, "\u{1f44d}\u{1f3fd}…"),
      ("\u{915}\u{93e} x", 2, "\u{915}\u{93e}…"),
      ("e\u{301}e\u{301}e\u{301}", 2, "e\u{301}…"),
    ] {
      assert_eq!(cut(text, columns), expected, "{text:?} at {columns}");
    }
  }

  /// `text` cut to `columns`: within them, and the text whole, nothing for no room, or a start of whole clusters and
  /// `…`.
  fn assert_cut_on_a_cluster(text: &str, columns: Cells) {
    let whole = Shown::new(text);
    let (cut, cut_cells) = cut_shown(&whole, columns);
    let cut = cut.as_str();
    let context = format!("{text:?} at {columns}: {cut:?}");
    assert!(cut_cells <= columns, "{context}");
    assert_eq!(cut_cells, cells(cut), "{context}: the cut's own count");
    let mut part = Line::EMPTY;
    part.push(Role::Key, &whole);
    let mut fitted = Line::EMPTY;
    fitted.push_fit(&part, columns);
    let roles: Vec<(&str, Role)> = fitted.spans().map(|span| (span.text, span.role)).collect();
    let padding = " ".repeat(columns - cut_cells);
    let expected: Vec<(&str, Role)> = [(cut, Role::Key), (padding.as_str(), Role::Plain)]
      .into_iter()
      .filter(|(text, _)| !text.is_empty())
      .collect();
    assert_eq!(
      roles, expected,
      "{context}: a line holding it fitted to {columns}, its `…` in its role"
    );
    if cut == whole.text() || (columns == 0 && cut.is_empty()) {
      return;
    }
    let start = cut
      .strip_suffix(ELLIPSIS)
      .unwrap_or_else(|| panic!("{context}: cut without …"));
    assert!(whole.text().starts_with(start), "{context}");
    assert!(
      whole.text().grapheme_indices(true).any(|(at, _)| at == start.len()),
      "{context}"
    );
  }

  #[test]
  fn a_text_past_65535_cells_is_measured_cut_and_trimmed_exactly() {
    for count in [32_767, 32_768, 65_534, 65_535, 65_536, 200_000] {
      for (space, space_cells) in [(" ", 1), ("\u{3000}", 2)] {
        let text = format!("a{}", space.repeat(count));
        let shown = Shown::new(&text);
        assert_eq!(shown.cells(), 1 + count * space_cells, "`a` and {count} of {space:?}");
        let mut line = Line::with_capacity(0, 0);
        line.push_glyph(Role::Key, '+', 1);
        line.push(Role::Key, &shown);
        line.pad(count);
        let trimmed = line.trimmed();
        assert_eq!(
          (trimmed.text(), trimmed.cells()),
          ("+a", 2),
          "`a` and {count} of {space:?}"
        );
      }
    }
    for wide in [
      "日".repeat(32_767),
      format!("{}a", "日".repeat(32_767)),
      "日".repeat(32_768),
    ] {
      for columns in [65_533, 65_534, 65_535, 65_536, 65_537] {
        assert_cut_on_a_cluster(&wide, columns);
        assert_eq!(
          cells(&fit(&wide, columns)),
          columns,
          "{} cells at {columns}",
          cells(&wide)
        );
      }
    }
  }

  #[test]
  fn every_text_kitty_measured_is_cut_on_a_cluster_at_every_width() {
    for width in &kitty_widths().widths {
      for columns in 0..=width.cells + 1 {
        assert_cut_on_a_cluster(&width.text, columns);
      }
    }
  }
}
