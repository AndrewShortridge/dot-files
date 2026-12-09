//! Selection movement, scrolling, query editing and deleting rows against a naive model, over random key sequences.
//!
//! The rows and queries use only `a`, `b`, `c` and spaces, so every query is plain fuzzy words: a row matches when
//! each word is a subsequence of its title or of one of its fields marked `search`, and was not deleted. The
//! viewport is 1 to 3 rows, so wrapping, paging and scrolling reach both ends within a few keys. Half the runs are
//! of a Picker source that deletes rows. The model checks which rows match, not their order; it takes the order from
//! the Picker to check what Enter, a click and a delete act on, and after a delete it looks up in the Picker's new
//! order the row that should now be selected, the window judged by its invariants alone. The seed is printed; rerun
//! one with `PICKER_SEED=<seed>`.

use picker::matching::part_text;
use picker::protocol::{Field, Row};
use picker::state::{Key, Notice, Outcome, State};

const DEFAULT_SEED: u64 = 0x5eed_0001;
const RUNS: usize = 200;
const KEYS_PER_RUN: usize = 60;
const ALPHABET: [char; 4] = ['a', 'b', 'c', ' '];

/// The Picker as the PRD describes it, the slow obvious way.
#[derive(Clone, PartialEq, Eq)]
struct Model {
  query: String,
  selected: usize,
  offset: usize,
  height: usize,
  deletes: bool,
  /// Per row, whether it was deleted.
  deleted: Vec<bool>,
  /// The row the last key, a Delete, asked to delete: the next Delete on it deletes it.
  pending: Option<usize>,
  /// Whether the last key was a Delete in a Picker that deletes nothing.
  told_nothing: bool,
}

impl Model {
  fn new(rows: usize, height: usize, deletes: bool) -> Self {
    Self {
      query: String::new(),
      selected: 0,
      offset: 0,
      height,
      deletes,
      deleted: vec![false; rows],
      pending: None,
      told_nothing: false,
    }
  }

  fn matches(&self, rows: &[Row]) -> Vec<usize> {
    let words: Vec<&str> = self.query.split_whitespace().collect();
    (0..rows.len())
      .filter(|&index| {
        let row = &rows[index];
        let searched = row.cells.iter().chain(&row.footer).filter(|field| field.search);
        let fields: Vec<&str> = std::iter::once(row.title.as_str())
          .chain(searched.map(|field| field.text.as_str()))
          .collect();
        !self.deleted[index]
          && words
            .iter()
            .all(|word| fields.iter().any(|field| is_subsequence(word, field)))
      })
      .collect()
  }

  fn remaining(&self) -> usize {
    self.deleted.iter().filter(|&&deleted| !deleted).count()
  }

  /// What the footer shows instead of the selected row's footer.
  fn notice(&self) -> Option<Notice> {
    if self.told_nothing {
      Some(Notice::NothingToDelete)
    } else {
      self.pending.map(Notice::ConfirmDelete)
    }
  }

  /// Act on `key` over the matches `ordered`, best first; what the Picker should answer. Every key forgets the row
  /// asked about; a changed footer is a change to draw.
  fn apply(&mut self, key: Key, ordered: &[usize]) -> Outcome {
    let shown = self.notice();
    let pending = self.pending.take();
    self.told_nothing = false;
    let outcome = if key == Key::Delete {
      self.delete(pending, ordered)
    } else {
      self.act(key, ordered)
    };
    match outcome {
      Outcome::Nothing if self.notice() != shown => Outcome::Redraw,
      outcome => outcome,
    }
  }

  /// A Delete: in a Picker that deletes nothing it says so; else it deletes the selected row when the key before
  /// asked about that row, and asks about it otherwise.
  fn delete(&mut self, pending: Option<usize>, ordered: &[usize]) -> Outcome {
    if !self.deletes {
      self.told_nothing = true;
      return Outcome::Nothing;
    }
    let Some(&row) = ordered.get(self.selected) else {
      return Outcome::Nothing;
    };
    if pending == Some(row) {
      self.deleted[row] = true;
      return Outcome::Delete {
        row,
        close: self.remaining() == 0,
      };
    }
    self.pending = Some(row);
    Outcome::Nothing
  }

  /// The selected match of `ordered` was deleted, leaving the Picker's matches `now` and window `offset`: select the
  /// match after it, or the one before when it was the last, wherever `now` has it; take the window as it is.
  fn follow_delete(&mut self, ordered: &[usize], now: &[usize], offset: usize, context: &str) {
    let next = ordered
      .get(self.selected + 1)
      .or_else(|| self.selected.checked_sub(1).and_then(|before| ordered.get(before)));
    self.selected = next.map_or(0, |row| {
      now
        .iter()
        .position(|match_row| match_row == row)
        .unwrap_or_else(|| panic!("row {row} is no longer a match: {context}"))
    });
    self.offset = offset;
  }

  fn act(&mut self, key: Key, ordered: &[usize]) -> Outcome {
    let before = self.clone();
    match key {
      Key::Enter => {
        return ordered
          .get(self.selected)
          .map_or(Outcome::Nothing, |&row| Outcome::Run(row));
      }
      Key::Click(slot) if slot < self.height => {
        return ordered
          .get(self.offset + slot)
          .map_or(Outcome::Nothing, |&row| Outcome::Run(row));
      }
      Key::Esc | Key::FocusLost => return Outcome::Close,
      Key::Char(_) | Key::Backspace | Key::DeleteWord | Key::ClearQuery => self.edit(key),
      _ => self.navigate(key, ordered.len()),
    }
    if *self == before {
      Outcome::Nothing
    } else {
      Outcome::Redraw
    }
  }

  fn edit(&mut self, key: Key) {
    let before = self.query.clone();
    match key {
      Key::Char(character) => self.query.push(character),
      Key::Backspace => {
        self.query.pop();
      }
      Key::DeleteWord => {
        while self.query.ends_with(' ') {
          self.query.pop();
        }
        while self.query.chars().last().is_some_and(|character| character != ' ') {
          self.query.pop();
        }
      }
      _ => self.query.clear(),
    }
    if self.query != before || matches!(key, Key::Char(_)) {
      self.selected = 0;
      self.offset = 0;
    }
  }

  fn navigate(&mut self, key: Key, count: usize) {
    let height = self.height;
    match key {
      Key::Up if count > 1 => self.selected = (self.selected + count - 1) % count,
      Key::Down if count > 1 => self.selected = (self.selected + 1) % count,
      Key::PageUp if count > 0 => self.selected = self.selected.saturating_sub(height),
      Key::PageDown if count > 0 => self.selected = (self.selected + height).min(count - 1),
      Key::ScrollUp if self.offset > 0 => {
        self.offset -= 1;
        self.selected = self.selected.min(self.offset + height - 1);
        return;
      }
      Key::ScrollDown if self.offset + height < count => {
        self.offset += 1;
        self.selected = self.selected.max(self.offset);
        return;
      }
      _ => return,
    }
    self.follow_selection();
  }

  /// Scroll the window as little as it takes to show the selection.
  fn follow_selection(&mut self) {
    if self.selected < self.offset {
      self.offset = self.selected;
    }
    if self.selected >= self.offset + self.height {
      self.offset = self.selected + 1 - self.height;
    }
  }
}

fn is_subsequence(needle: &str, haystack: &str) -> bool {
  let mut rest = haystack.chars();
  needle.chars().all(|wanted| rest.any(|character| character == wanted))
}

fn random_text(rng: &mut fastrand::Rng, max: usize) -> String {
  let length = rng.usize(1..max);
  (0..length).map(|_| ALPHABET[rng.usize(..ALPHABET.len())]).collect()
}

fn random_fields(rng: &mut fastrand::Rng) -> Vec<Field> {
  (0..rng.usize(0..3))
    .map(|_| Field {
      text: random_text(rng, 6),
      search: rng.bool(),
    })
    .collect()
}

fn random_rows(rng: &mut fastrand::Rng) -> Vec<Row> {
  (0..rng.usize(0..8))
    .map(|_| Row {
      title: random_text(rng, 8),
      cells: random_fields(rng),
      footer: random_fields(rng),
      frecency: rng.u32(0..3),
    })
    .collect()
}

fn random_key(rng: &mut fastrand::Rng, height: usize) -> Key {
  match rng.usize(0..24) {
    0..=5 => Key::Char(ALPHABET[rng.usize(..ALPHABET.len())]),
    6 | 7 => Key::Backspace,
    8 => Key::DeleteWord,
    9 => Key::ClearQuery,
    10 | 11 => Key::Up,
    12 | 13 => Key::Down,
    14 => Key::PageUp,
    15 => Key::PageDown,
    16 => Key::ScrollUp,
    17 => Key::ScrollDown,
    18 => Key::Click(rng.usize(0..=height)),
    19 => Key::Enter,
    _ => Key::Delete,
  }
}

fn check_run(rng: &mut fastrand::Rng, run: usize) {
  let rows = random_rows(rng);
  let height = rng.usize(1..=3);
  let deletes = rng.bool();
  let mut picker = State::new(rows.clone(), height).deleting(deletes);
  let mut model = Model::new(rows.len(), height, deletes);
  for step in 0..KEYS_PER_RUN {
    let key = random_key(rng, height);
    let ordered = picker.matches().to_vec();
    let expected = model.apply(key, &ordered);
    let outcome = picker.apply(key);
    let context = format!(
      "run {run} step {step} after {key:?}, query {:?}, rows {rows:?}",
      model.query
    );
    assert_eq!(outcome, expected, "{context}");
    if matches!(outcome, Outcome::Delete { .. }) {
      model.follow_delete(&ordered, picker.matches(), picker.offset(), &context);
    }
    check_state(&picker, &model, &rows, &context);
  }
}

/// The Picker matches what the model does, and its view is sound.
fn check_state(picker: &State, model: &Model, rows: &[Row], context: &str) {
  let mut matched = picker.matches().to_vec();
  matched.sort_unstable();
  assert_eq!(matched, model.matches(rows), "{context}");
  assert_eq!(picker.query(), model.query, "{context}");
  assert_eq!(picker.selected(), model.selected, "{context}");
  assert_eq!(picker.offset(), model.offset, "{context}");
  assert_eq!(picker.notice(), model.notice(), "{context}");
  assert_eq!(picker.remaining(), model.remaining(), "{context}");
  check_view(picker, model.height, context);
  check_highlights(picker, rows, context);
}

/// The selection is in view, and the window of `height` rows is full while there are matches to fill it.
fn check_view(picker: &State, height: usize, context: &str) {
  if !picker.matches().is_empty() {
    let selected = picker.matches()[picker.selected()];
    assert!(picker.visible().contains(&selected), "{context}");
  }
  assert!(picker.visible().len() <= height, "{context}");
  assert!(
    picker.offset() <= picker.matches().len().saturating_sub(height),
    "a blank slot while there are matches to fill it: {context}"
  );
}

/// Highlights are only on the rows in view, and each names whole characters of its part's text.
fn check_highlights(picker: &State, rows: &[Row], context: &str) {
  for highlight in picker.highlights() {
    assert!(picker.visible().contains(&highlight.row), "{context}: {highlight:?}");
    let text = part_text(&rows[highlight.row], highlight.part);
    assert!(text.get(highlight.bytes.clone()).is_some(), "{context}: {highlight:?}");
  }
}

#[test]
fn selection_scrolling_and_query_editing_follow_the_model() {
  let seed = std::env::var("PICKER_SEED")
    .ok()
    .and_then(|text| text.parse().ok())
    .unwrap_or(DEFAULT_SEED);
  eprintln!("PICKER_SEED={seed}");
  let mut rng = fastrand::Rng::with_seed(seed);
  for run in 0..RUNS {
    check_run(&mut rng, run);
  }
}
