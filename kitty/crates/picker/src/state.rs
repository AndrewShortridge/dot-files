//! The open Picker: its rows, the query, the rows it matches, the selection and the scroll window over them.
//!
//! Driven by [`Key`]s; every change of the query sends the selection back to the first match, single steps wrap
//! at both ends while pages stop there, and the scroll window always shows the selected row: scrolling the window
//! pulls the selection along. What the query matched is highlighted on the rows in view only, worked out again
//! whenever they change.

use crate::matching::{Highlight, Matcher};
use crate::protocol::Row;

/// A key the Picker acts on, already decoded from the terminal.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Key {
  /// A character typed into the query.
  Char(char),
  /// Delete the query's last character.
  Backspace,
  /// Delete the query's last word and the blanks after it, as readline's Ctrl+w does.
  DeleteWord,
  /// Clear the query.
  ClearQuery,
  /// Select the previous match, wrapping from the first to the last.
  Up,
  /// Select the next match, wrapping from the last to the first.
  Down,
  /// Select the match a page (the rows in view) up, stopping at the first.
  PageUp,
  /// Select the match a page down, stopping at the last.
  PageDown,
  /// Scroll the rows in view up one row (the wheel), the selection kept in view.
  ScrollUp,
  /// Scroll the rows in view down one row.
  ScrollDown,
  /// Run the row shown in this slot of the rows in view (a click), top first.
  Click(usize),
  /// Run the selected row.
  Enter,
  /// Close without running anything.
  Esc,
  /// The Picker's window lost focus: close without running anything.
  FocusLost,
}

/// What the shell does after a key.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
  /// Draw again: what shows changed.
  Redraw,
  /// Run this row of the row file, then exit.
  Run(usize),
  /// Exit without running anything.
  Close,
  /// Nothing changed.
  Nothing,
}

/// The open Picker.
pub struct State {
  rows: Vec<Row>,
  query: String,
  matcher: Matcher,
  matches: Vec<usize>,
  highlights: Vec<Highlight>,
  selected: usize,
  offset: usize,
  height: usize,
}

impl State {
  /// A Picker over `rows` with an empty query, showing at most `height` rows at once.
  #[must_use]
  pub fn new(rows: Vec<Row>, height: usize) -> Self {
    let mut state = Self {
      rows,
      query: String::new(),
      matcher: Matcher::default(),
      matches: Vec::new(),
      highlights: Vec::new(),
      selected: 0,
      offset: 0,
      height,
    };
    state.refilter();
    state
  }

  /// Act on `key`.
  pub fn apply(&mut self, key: Key) -> Outcome {
    match key {
      Key::Char(character) => {
        self.query.push(character);
        self.refilter();
        Outcome::Redraw
      }
      Key::Backspace => {
        let length = self.query.chars().next_back().map_or(0, char::len_utf8);
        self.cut_query(self.query.len() - length)
      }
      Key::DeleteWord => self.cut_query(last_word_start(&self.query)),
      Key::ClearQuery => self.cut_query(0),
      Key::Up => self.step(self.matches.len().saturating_sub(1)),
      Key::Down => self.step(1),
      Key::PageUp => self.select(self.selected.saturating_sub(self.page())),
      Key::PageDown => self.select((self.selected + self.page()).min(self.matches.len().saturating_sub(1))),
      Key::ScrollUp => self.scroll(self.offset.saturating_sub(1)),
      Key::ScrollDown => self.scroll(self.offset + 1),
      Key::Click(slot) => run(self.visible().get(slot)),
      Key::Enter => run(self.matches.get(self.selected)),
      Key::Esc | Key::FocusLost => Outcome::Close,
    }
  }

  /// Show at most `height` rows at once from now on (the terminal was resized), the selection still in view.
  pub fn resize(&mut self, height: usize) {
    self.height = height;
    self.scroll_to_selection();
    self.rehighlight();
  }

  /// All rows, in the row file's order.
  #[must_use]
  pub fn rows(&self) -> &[Row] {
    &self.rows
  }

  #[must_use]
  pub fn query(&self) -> &str {
    &self.query
  }

  /// The indices of the rows the query matches, best first.
  #[must_use]
  pub fn matches(&self) -> &[usize] {
    &self.matches
  }

  /// The selected match's place in [`Self::matches`].
  #[must_use]
  pub fn selected(&self) -> usize {
    self.selected
  }

  /// The first match in view's place in [`Self::matches`].
  #[must_use]
  pub fn offset(&self) -> usize {
    self.offset
  }

  /// The matches in view, top first.
  #[must_use]
  pub fn visible(&self) -> &[usize] {
    in_view(&self.matches, self.offset, self.height)
  }

  /// What the query matched on the rows in view: [`Self::visible`]'s rows in order, each by part, then position.
  #[must_use]
  pub fn highlights(&self) -> &[Highlight] {
    &self.highlights
  }

  fn refilter(&mut self) {
    self.matcher.filter(&self.query, &self.rows, &mut self.matches);
    self.selected = 0;
    self.offset = 0;
    self.rehighlight();
  }

  fn rehighlight(&mut self) {
    let visible = in_view(&self.matches, self.offset, self.height);
    self.matcher.highlight(&self.rows, visible, &mut self.highlights);
  }

  /// Cut the query to its first `length` bytes (a character boundary); nothing when that is all of it.
  fn cut_query(&mut self, length: usize) -> Outcome {
    if length == self.query.len() {
      return Outcome::Nothing;
    }
    self.query.truncate(length);
    self.refilter();
    Outcome::Redraw
  }

  /// Move the selection `by` matches forward, wrapping.
  fn step(&mut self, by: usize) -> Outcome {
    let count = self.matches.len();
    if count < 2 {
      return Outcome::Nothing;
    }
    self.select((self.selected + by) % count)
  }

  /// Select match `selected` (one of them, or 0 when there is none), scrolled into view.
  fn select(&mut self, selected: usize) -> Outcome {
    if selected == self.selected {
      return Outcome::Nothing;
    }
    self.selected = selected;
    self.scroll_to_selection();
    self.rehighlight();
    Outcome::Redraw
  }

  /// Show the matches from `offset` on, as far as there are matches to fill the window, the selection pulled into
  /// view.
  fn scroll(&mut self, offset: usize) -> Outcome {
    let page = self.page();
    let offset = offset.min(self.matches.len().saturating_sub(page));
    if offset == self.offset {
      return Outcome::Nothing;
    }
    self.offset = offset;
    self.selected = self.selected.clamp(offset, offset + page - 1);
    self.rehighlight();
    Outcome::Redraw
  }

  /// Rows in view, at least one: how far a page moves.
  fn page(&self) -> usize {
    self.height.max(1)
  }

  fn scroll_to_selection(&mut self) {
    let height = self.page();
    if self.selected < self.offset {
      self.offset = self.selected;
    } else if self.selected >= self.offset + height {
      self.offset = self.selected + 1 - height;
    }
  }
}

/// Where `query`'s last word starts, the blanks after it included: what readline's Ctrl+w keeps.
fn last_word_start(query: &str) -> usize {
  let words = query.trim_end();
  let blank = words
    .char_indices()
    .rev()
    .find(|&(_, character)| character.is_whitespace());
  blank.map_or(0, |(at, character)| at + character.len_utf8())
}

/// The `height` matches from `offset` on: those in view.
fn in_view(matches: &[usize], offset: usize, height: usize) -> &[usize] {
  let end = matches.len().min(offset + height);
  &matches[offset.min(end)..end]
}

/// Run `row` (an index into the row file) when there is one; nothing otherwise.
fn run(row: Option<&usize>) -> Outcome {
  row.map_or(Outcome::Nothing, |&row| Outcome::Run(row))
}

#[cfg(test)]
mod tests {
  use super::*;
  use crate::test_support::state;

  #[test]
  fn enter_runs_the_selected_row_by_its_index_in_the_row_file() {
    let mut picker = state(&["alpha", "beta", "gamma"], 3);
    picker.apply(Key::Char('g'));
    assert_eq!(picker.apply(Key::Enter), Outcome::Run(2));
  }

  #[test]
  fn enter_with_no_match_does_nothing() {
    let mut picker = state(&["alpha"], 3);
    picker.apply(Key::Char('z'));
    assert_eq!(picker.apply(Key::Enter), Outcome::Nothing);
  }

  #[test]
  fn esc_and_focus_loss_close() {
    let mut picker = state(&["alpha"], 3);
    assert_eq!(picker.apply(Key::Esc), Outcome::Close);
    assert_eq!(picker.apply(Key::FocusLost), Outcome::Close);
  }

  #[test]
  fn movement_wraps_and_scrolls_the_selection_into_view() {
    let mut picker = state(&["a", "b", "c", "d"], 2);
    assert_eq!(picker.apply(Key::Up), Outcome::Redraw);
    assert_eq!((picker.selected(), picker.visible()), (3, &[2, 3][..]));
    picker.apply(Key::Down);
    assert_eq!((picker.selected(), picker.visible()), (0, &[0, 1][..]));
  }

  #[test]
  fn shrinking_keeps_the_selection_in_view() {
    let mut picker = state(&["a", "b", "c", "d"], 4);
    picker.apply(Key::Up);
    picker.resize(1);
    assert_eq!(picker.visible(), [3]);
  }

  #[test]
  fn pages_move_by_the_rows_in_view_and_stop_at_the_ends() {
    let mut picker = state(&["a", "b", "c", "d", "e"], 2);
    assert_eq!(picker.apply(Key::PageUp), Outcome::Nothing);
    assert_eq!(picker.apply(Key::PageDown), Outcome::Redraw);
    assert_eq!((picker.selected(), picker.visible()), (2, &[1, 2][..]));
    picker.apply(Key::PageDown);
    assert_eq!(picker.apply(Key::PageDown), Outcome::Nothing, "stops at the last match");
    assert_eq!((picker.selected(), picker.visible()), (4, &[3, 4][..]));
    picker.apply(Key::PageUp);
    assert_eq!((picker.selected(), picker.visible()), (2, &[2, 3][..]));
  }

  #[test]
  fn ctrl_w_deletes_the_last_word_and_the_blanks_after_it() {
    let mut picker = state(&["close window"], 3);
    for character in "close  wïn ".chars() {
      picker.apply(Key::Char(character));
    }
    assert_eq!(picker.apply(Key::DeleteWord), Outcome::Redraw);
    assert_eq!(picker.query(), "close  ");
    picker.apply(Key::DeleteWord);
    assert_eq!(picker.query(), "");
    assert_eq!(picker.apply(Key::DeleteWord), Outcome::Nothing);
  }

  #[test]
  fn ctrl_u_clears_the_query_and_selects_the_first_match() {
    let mut picker = state(&["alpha", "beta"], 3);
    picker.apply(Key::Char('a'));
    picker.apply(Key::Down);
    assert_eq!(picker.apply(Key::ClearQuery), Outcome::Redraw);
    assert_eq!(
      (picker.query(), picker.selected(), picker.matches()),
      ("", 0, &[0, 1][..])
    );
    assert_eq!(picker.apply(Key::ClearQuery), Outcome::Nothing);
  }

  #[test]
  fn backspace_deletes_one_character_however_wide() {
    let mut picker = state(&["日本"], 3);
    picker.apply(Key::Char('日'));
    picker.apply(Key::Char('本'));
    picker.apply(Key::Backspace);
    assert_eq!(picker.query(), "日");
  }

  #[test]
  fn the_wheel_scrolls_the_rows_in_view_and_pulls_the_selection_along() {
    let mut picker = state(&["a", "b", "c", "d"], 2);
    assert_eq!(picker.apply(Key::ScrollUp), Outcome::Nothing);
    assert_eq!(picker.apply(Key::ScrollDown), Outcome::Redraw);
    assert_eq!((picker.selected(), picker.visible()), (1, &[1, 2][..]));
    picker.apply(Key::ScrollDown);
    assert_eq!(
      picker.apply(Key::ScrollDown),
      Outcome::Nothing,
      "the last match is at the bottom"
    );
    assert_eq!((picker.selected(), picker.visible()), (2, &[2, 3][..]));
    picker.apply(Key::Up);
    picker.apply(Key::ScrollUp);
    assert_eq!((picker.selected(), picker.visible()), (1, &[0, 1][..]));
  }

  #[test]
  fn a_click_runs_the_row_in_that_slot_and_a_blank_slot_nothing() {
    let mut picker = state(&["a", "b", "c"], 2);
    picker.apply(Key::ScrollDown);
    assert_eq!(picker.apply(Key::Click(1)), Outcome::Run(2));
    assert_eq!(picker.apply(Key::Click(2)), Outcome::Nothing);
    picker.apply(Key::Char('z'));
    assert_eq!(picker.apply(Key::Click(0)), Outcome::Nothing);
  }
}
