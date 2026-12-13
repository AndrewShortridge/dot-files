//! Filtering rows with nucleo's `Pattern` syntax: space-separated atoms that must all match, in any order, fzf's operators
//! (`'exact`, `^prefix`, `suffix$`, `!not`), smart case and Unicode normalisation.
//!
//! A row's searched fields are its title and every cell and footer field marked `search` (for a Command: its title,
//! category and action). Each atom is matched field by field, never against the fields joined, so `^close` means "a
//! field starts with close" and `window$` "a field ends with window". A positive atom scores its best field and drops
//! the row when no field matches; a negative atom drops the row when any field matches.
//!
//! Highlights show why a row matched: each positive atom's characters in the field it scored best in (the earliest
//! field on a tie), so a match in the action name lights up the footer, not the title.

use std::cmp::Reverse;
use std::ops::Range;

use nucleo_matcher::pattern::{Atom, CaseMatching, Normalization, Pattern};
use nucleo_matcher::{Config, Utf32Str};
use unicode_segmentation::UnicodeSegmentation as _;

use crate::protocol::{Field, Row};

/// Where on a row a piece of text is: its title, or one of its cells or footer fields by index.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Part {
  Title,
  Cell(usize),
  Footer(usize),
}

/// Characters a query matched: bytes `bytes` of the text of `part` of row `row` (its index in the row file).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Highlight {
  pub row: usize,
  pub part: Part,
  pub bytes: Range<usize>,
}

/// Filters rows and finds what to highlight; holds the parsed query and the matcher's scratch memory across
/// keystrokes, so a filter allocates nothing per row.
pub struct Matcher {
  pattern: Pattern,
  work: Work,
  /// The sort key (best first) and row index of each match.
  scored: Vec<(Rank, usize)>,
  /// Every (part, index) the atoms matched on one row.
  hits: Vec<(Part, u32)>,
  /// Byte offsets of a field's graphemes.
  graphemes: Vec<usize>,
}

/// nucleo and the memory it matches one atom with.
struct Work {
  nucleo: nucleo_matcher::Matcher,
  haystack: Vec<char>,
  /// The indices of the field being tried and of the best field so far.
  indices: Vec<u32>,
  best: Vec<u32>,
}

/// How a match ranks, best first when sorted: higher score, then more frecent, then shorter title (in characters).
type Rank = (Reverse<u32>, Reverse<u32>, usize);

impl Default for Matcher {
  fn default() -> Self {
    Self {
      pattern: Pattern::default(),
      work: Work {
        nucleo: nucleo_matcher::Matcher::new(Config::DEFAULT),
        haystack: Vec::new(),
        indices: Vec::new(),
        best: Vec::new(),
      },
      scored: Vec::new(),
      hits: Vec::new(),
      graphemes: Vec::new(),
    }
  }
}

/// The fields of `row` the query matches, with where each is on the row.
fn searched(row: &Row) -> impl Iterator<Item = (Part, &str)> {
  std::iter::once((Part::Title, row.title.as_str()))
    .chain(searched_fields(&row.cells, Part::Cell))
    .chain(searched_fields(&row.footer, Part::Footer))
}

/// The fields of `fields` marked `search`, each with its `part` of the row.
fn searched_fields(fields: &[Field], part: fn(usize) -> Part) -> impl Iterator<Item = (Part, &str)> {
  fields
    .iter()
    .enumerate()
    .filter(|(_, field)| field.search)
    .map(move |(index, field)| (part(index), field.text.as_str()))
}

/// The text of `part` of `row`; empty when the row has no such part.
#[must_use]
pub fn part_text(row: &Row, part: Part) -> &str {
  let field = match part {
    Part::Title => return &row.title,
    Part::Cell(index) => row.cells.get(index),
    Part::Footer(index) => row.footer.get(index),
  };
  field.map_or("", |field| field.text.as_str())
}

impl Matcher {
  /// Into `matches`, the indices of the rows `query` matches, best first: higher score, then more frecent, then
  /// shorter title, then the rows' order. An empty query matches every row in order. The query is kept for
  /// [`Self::highlight`].
  pub fn filter(&mut self, query: &str, rows: &[Row], matches: &mut Vec<usize>) {
    matches.clear();
    self.pattern.reparse(query, CaseMatching::Smart, Normalization::Smart);
    if self.pattern.atoms.is_empty() {
      matches.extend(0..rows.len());
      return;
    }
    self.scored.clear();
    for (index, row) in rows.iter().enumerate() {
      if let Some(score) = self.work.score(&self.pattern.atoms, row) {
        let rank = (Reverse(score), Reverse(row.frecency), row.title.chars().count());
        self.scored.push((rank, index));
      }
    }
    // A fuzzy score has no length penalty: "close window" and "close other windows in tab" score the same for
    // `close window`, and the shorter title is the closer match; the Command run more often wins before that.
    // Stable, so the rest keep the launcher's order.
    self.scored.sort_by_key(|&(rank, _)| rank);
    matches.extend(self.scored.iter().map(|&(_, index)| index));
  }

  /// Into `highlights`, what the last filtered query matched on each of `shown` (indices into `rows`), in that
  /// order, each row's highlights by part, then by position. Only the rows shown are worked on.
  pub fn highlight(&mut self, rows: &[Row], shown: &[usize], highlights: &mut Vec<Highlight>) {
    highlights.clear();
    for &index in shown {
      self.hits.clear();
      for atom in self.pattern.atoms.iter().filter(|atom| !atom.negative) {
        if let Some(part) = self.work.best_indices(atom, &rows[index]) {
          self.hits.extend(self.work.best.iter().map(|&at| (part, at)));
        }
      }
      self.hits.sort_unstable();
      self.hits.dedup();
      for run in self.hits.chunk_by(|a, b| a.0 == b.0) {
        let part = run[0].0;
        let text = part_text(&rows[index], part);
        let start = highlights.len();
        byte_ranges(
          text,
          run.iter().map(|&(_, at)| at),
          &mut self.graphemes,
          highlights,
          |bytes| Highlight {
            row: index,
            part,
            bytes,
          },
        );
        debug_assert!(highlights.len() > start, "a matched index always names a character");
      }
    }
  }
}

impl Work {
  /// The row's score: the sum of each positive atom's best field; None when an atom rules the row out.
  fn score(&mut self, atoms: &[Atom], row: &Row) -> Option<u32> {
    let mut total = 0;
    for atom in atoms {
      let fields = searched(row).map(|(_, field)| field);
      if atom.negative {
        for field in fields {
          atom.score(Utf32Str::new(field, &mut self.haystack), &mut self.nucleo)?;
        }
      } else {
        let best = fields
          .filter_map(|field| atom.score(Utf32Str::new(field, &mut self.haystack), &mut self.nucleo))
          .max()?;
        total += u32::from(best);
      }
    }
    Some(total)
  }

  /// Into `self.best`, the indices of `atom` in its best field of `row` (the earliest on a tie); that field.
  fn best_indices(&mut self, atom: &Atom, row: &Row) -> Option<Part> {
    let mut best: Option<(u16, Part)> = None;
    for (part, field) in searched(row) {
      self.indices.clear();
      let haystack = Utf32Str::new(field, &mut self.haystack);
      let Some(score) = atom.indices(haystack, &mut self.nucleo, &mut self.indices) else {
        continue;
      };
      if best.is_none_or(|(top, _)| score > top) {
        best = Some((score, part));
        std::mem::swap(&mut self.indices, &mut self.best);
      }
    }
    best.map(|(_, part)| part)
  }
}

/// Push, as `make(bytes)`, the byte ranges of `text` that `indices` (sorted, into `Utf32Str::new(text)`) name,
/// adjacent ones merged.
///
/// `Utf32Str::new` counts in one of three units, and so does this: an ASCII text in bytes; any other text in
/// graphemes (it keeps each grapheme's first character), unless every grapheme starts with an ASCII character,
/// when it falls back to the raw bytes again (`"e\u{301}"`). A character is always highlighted with its whole
/// grapheme, so a combining mark keeps its base's style.
fn byte_ranges<T>(
  text: &str,
  indices: impl Iterator<Item = u32>,
  graphemes: &mut Vec<usize>,
  out: &mut Vec<T>,
  make: impl Fn(Range<usize>) -> T,
) {
  let ascii = text.is_ascii();
  graphemes.clear();
  if !ascii {
    graphemes.extend(text.grapheme_indices(true).map(|(start, _)| start));
  }
  let by_byte = ascii || graphemes.iter().all(|&start| text.as_bytes()[start].is_ascii());
  let mut pending: Option<Range<usize>> = None;
  for index in indices {
    let Ok(index) = usize::try_from(index) else {
      continue;
    };
    let range = if ascii {
      index..index + 1
    } else {
      let grapheme = if by_byte {
        graphemes.partition_point(|&start| start <= index).saturating_sub(1)
      } else {
        index
      };
      let Some(&start) = graphemes.get(grapheme) else {
        continue;
      };
      start..graphemes.get(grapheme + 1).copied().unwrap_or(text.len())
    };
    pending = match pending {
      Some(open) if range.start <= open.end => Some(open.start..open.end.max(range.end)),
      Some(open) => {
        out.push(make(open));
        Some(range)
      }
      None => Some(range),
    };
  }
  out.extend(pending.map(make));
}

#[cfg(test)]
mod tests {
  use super::*;
  use crate::test_support::{command, row};

  fn rows() -> Vec<Row> {
    vec![
      row("close window", &["close_window"]),
      row("new tab", &["new_tab"]),
      row("close tab", &["close_tab"]),
      row("new window", &["new_window"]),
      row("Toggle Fullscreen", &["toggle_fullscreen"]),
      row("copy and clear or interrupt", &["copy_and_clear_or_interrupt"]),
    ]
  }

  fn titles(query: &str) -> Vec<String> {
    titles_of(&rows(), query)
  }

  fn titles_of(rows: &[Row], query: &str) -> Vec<String> {
    let mut matches = Vec::new();
    Matcher::default().filter(query, rows, &mut matches);
    matches.into_iter().map(|index| rows[index].title.clone()).collect()
  }

  fn sorted(mut titles: Vec<String>) -> Vec<String> {
    titles.sort();
    titles
  }

  /// The highlighted text of each part of `rows[0]` for `query`.
  fn highlighted(rows: &[Row], query: &str) -> Vec<(Part, String)> {
    let mut matcher = Matcher::default();
    let mut found = Vec::new();
    matcher.filter(query, rows, &mut found);
    let mut highlights = Vec::new();
    matcher.highlight(rows, &[0], &mut highlights);
    highlights
      .into_iter()
      .map(|highlight| {
        (
          highlight.part,
          part_text(&rows[0], highlight.part)[highlight.bytes].to_owned(),
        )
      })
      .collect()
  }

  #[test]
  fn an_empty_query_keeps_every_row_in_order() {
    let all: Vec<String> = rows().into_iter().map(|row| row.title).collect();
    assert_eq!(titles(""), all);
    assert_eq!(titles("   "), all);
  }

  #[test]
  fn words_are_anded_in_any_order() {
    assert_eq!(titles("close window"), ["close window"]);
    assert_eq!(titles("window close"), ["close window"]);
    assert_eq!(sorted(titles("window")), ["close window", "new window"]);
  }

  #[test]
  fn fuzzy_atoms_match_a_subsequence() {
    assert_eq!(titles("nwtb"), ["new tab"]);
  }

  #[test]
  fn exact_prefix_and_suffix_atoms_apply_per_field() {
    assert_eq!(titles("'ose tab"), ["close tab"]);
    assert_eq!(sorted(titles("^new")), ["new tab", "new window"]);
    assert_eq!(sorted(titles("tab$")), ["close tab", "new tab"]);
    // `^tab` would match "close tab" if the fields were joined: no field starts with tab.
    assert!(titles("^tab").is_empty());
  }

  #[test]
  fn a_negative_atom_drops_rows_any_field_matches() {
    assert_eq!(sorted(titles("close !tab")), ["close window"]);
    assert_eq!(titles("close !_window"), ["close tab"]);
  }

  #[test]
  fn case_is_smart() {
    assert_eq!(titles("toggle"), ["Toggle Fullscreen"]);
    assert_eq!(titles("Toggle"), ["Toggle Fullscreen"]);
    assert!(titles("TOGGLE").is_empty());
  }

  #[test]
  fn a_match_only_in_the_action_name_counts() {
    assert_eq!(titles("'_or_"), ["copy and clear or interrupt"]);
  }

  #[test]
  fn the_category_is_searched_and_the_keys_are_not() {
    let rows = vec![
      command("new tab", "⌃⇧t ␣ t", "Tabs", "new_tab_with_cwd"),
      command("session picker", "␣ s", "Sessions", "kitten picker_kitten.py sessions"),
    ];
    assert_eq!(titles_of(&rows, "sessions"), ["session picker"]);
    assert_eq!(titles_of(&rows, "tabs"), ["new tab"]);
    assert!(titles_of(&rows, "'⌃⇧t").is_empty());
    // The footer's help is shown, never searched; its action is searched.
    assert!(titles_of(&rows, "'help").is_empty());
    assert_eq!(titles_of(&rows, "'_with_"), ["new tab"]);
  }

  #[test]
  fn better_matches_come_first() {
    assert_eq!(titles("cltb").first().map(String::as_str), Some("close tab"));
  }

  #[test]
  fn equal_scores_put_the_shorter_title_first_then_keep_the_rows_order() {
    let rows = vec![
      row("close other windows in tab", &[]),
      row("close os window", &[]),
      row("close window", &[]),
      row("close wind0w", &[]),
    ];
    let mut matches = Vec::new();
    Matcher::default().filter("close", &rows, &mut matches);
    assert_eq!(matches, [2, 3, 1, 0]);
  }

  #[test]
  fn equal_scores_put_the_more_frecent_first_then_the_shorter_title() {
    let rows = vec![
      Row {
        frecency: 1,
        ..row("close other windows in tab", &[])
      },
      row("close os window", &[]),
      row("close window", &[]),
      Row {
        frecency: 1,
        ..row("close wind0w", &[])
      },
    ];
    let mut matches = Vec::new();
    Matcher::default().filter("close", &rows, &mut matches);
    assert_eq!(matches, [3, 0, 2, 1]);
  }

  #[test]
  fn a_strong_unused_match_ranks_above_a_weak_used_one() {
    let rows = vec![
      Row {
        frecency: 9,
        ..row("clear other sessions in tab", &[])
      },
      row("close tab", &[]),
    ];
    assert_eq!(
      titles_of(&rows, "close tab"),
      ["close tab", "clear other sessions in tab"]
    );
  }

  #[test]
  fn each_atom_is_highlighted_in_the_field_it_matched_best() {
    let rows = [command("new tab", "⌃⇧t ␣ t", "Tabs", "new_tab_with_cwd")];
    assert_eq!(
      highlighted(&rows, "new tabs"),
      [(Part::Title, "new".to_owned()), (Part::Cell(1), "Tabs".to_owned())]
    );
    // On a tie the title wins; a match only in the action name lights up the footer.
    assert_eq!(highlighted(&rows, "'tab"), [(Part::Title, "tab".to_owned())]);
    assert_eq!(highlighted(&rows, "cwd"), [(Part::Footer(1), "cwd".to_owned())]);
  }

  #[test]
  fn fuzzy_highlights_are_the_matched_characters_and_negative_atoms_none() {
    let rows = [row("new tab", &[])];
    assert_eq!(
      highlighted(&rows, "nwtb !zzz"),
      [
        (Part::Title, "n".to_owned()),
        (Part::Title, "w".to_owned()),
        (Part::Title, "t".to_owned()),
        (Part::Title, "b".to_owned()),
      ]
    );
    assert!(highlighted(&rows, "").is_empty());
  }

  #[test]
  fn highlights_cover_whole_graphemes_in_every_unicode_mode() {
    // All graphemes start with ASCII: nucleo counts bytes; the accent goes with its `e`.
    assert_eq!(
      highlighted(&[row("cafe\u{301} bar", &[])], "'cafe"),
      [(Part::Title, "cafe\u{301}".to_owned())]
    );
    // Wide characters: nucleo counts graphemes.
    assert_eq!(
      highlighted(&[row("日本語 tab", &[])], "'本語"),
      [(Part::Title, "本語".to_owned())]
    );
    // nucleo's substring atoms miss ASCII in a non-ASCII field, so these are fuzzy.
    assert_eq!(
      highlighted(&[row("日本語 tab", &[])], "tab"),
      [(Part::Title, "tab".to_owned())]
    );
    // A combining mark on a non-ASCII base, past a wide character.
    assert_eq!(
      highlighted(&[row("語 ü\u{308}xy", &[])], "üx"),
      [(Part::Title, "ü\u{308}x".to_owned())]
    );
  }
}
