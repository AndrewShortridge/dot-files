//! What one keystroke costs the library: the state applies the key (matching and ranking every row when the query
//! changes), then the visible rows are laid out as the box's lines. Budgets: 1 ms at 200 rows, 4 ms at 5,000.
//!
//! The rows are Command-like (a title of a few words, a keys cell and a searched category, a help text and a
//! searched action in the footer), generated from a fixed seed before anything is timed. Each sample starts from a
//! fresh Picker that has already taken the keys before the measured one, and times the measured key and its frame
//! in a full box (100 columns, 17 lines). Run with `cargo bench -p picker`, on the release profile.

use std::hint::black_box;

use criterion::{BatchSize, BenchmarkId, Criterion, criterion_group, criterion_main};
use picker::layout::{Labels, frame, row_slots};
use picker::protocol::{Field, Row};
use picker::state::{Key, State};

const SEED: u64 = 0x5eed_0004;
const WIDTH: usize = 100;
const HEIGHT: usize = 17;
const LABELS: Labels<'static> = Labels {
  title: "Command palette",
  placeholder: "Run a command…",
};
const VERBS: [&str; 12] = [
  "close", "new", "copy", "paste", "move", "focus", "toggle", "scroll", "resize", "detach", "goto", "set",
];
const NOUNS: [&str; 12] = [
  "window",
  "tab",
  "layout",
  "selection",
  "clipboard",
  "font size",
  "background",
  "opacity",
  "screen",
  "line",
  "page",
  "marker",
];
const CATEGORIES: [&str; 8] = [
  "Windows",
  "Tab management",
  "Layouts",
  "Copy/paste",
  "Scrolling",
  "Fonts",
  "Miscellaneous",
  "Mouse actions",
];
const KEYS: [&str; 6] = ["⌃⇧w", "⌥x ⌃⇧w ␣ c", "␣ t", "⌃⇧]", "—", "⌘⇧p"];

/// `count` Command-like rows from the fixed seed.
fn rows(count: usize) -> Vec<Row> {
  let mut rng = fastrand::Rng::with_seed(SEED);
  (0..count)
    .map(|_| {
      let title = format!(
        "{} {}",
        rng.choice(VERBS).unwrap_or("close"),
        rng.choice(NOUNS).unwrap_or("window")
      );
      let action = title.replace(' ', "_");
      Row {
        cells: vec![
          field(rng.choice(KEYS).unwrap_or("—"), false),
          field(rng.choice(CATEGORIES).unwrap_or("Windows"), true),
        ],
        footer: vec![
          field(&format!("{title} in the active window"), false),
          field(&action, true),
        ],
        frecency: rng.u32(0..4),
        title,
      }
    })
    .collect()
}

fn field(text: &str, search: bool) -> Field {
  Field {
    text: text.to_owned(),
    search,
  }
}

/// A keystroke to time: the keys typed before it, then it.
struct Case {
  name: &'static str,
  before: &'static str,
  key: Key,
}

const CASES: [Case; 4] = [
  Case {
    name: "type into an empty query",
    before: "",
    key: Key::Char('c'),
  },
  Case {
    name: "extend a query",
    before: "clo",
    key: Key::Char('s'),
  },
  Case {
    name: "backspace",
    before: "close w",
    key: Key::Backspace,
  },
  Case {
    name: "down",
    before: "",
    key: Key::Down,
  },
];

/// A fresh Picker over `rows` that has taken `before`.
fn picker(rows: &[Row], before: &str) -> State {
  let mut state = State::new(rows.to_vec(), row_slots(HEIGHT));
  for typed in before.chars() {
    state.apply(Key::Char(typed));
  }
  state
}

fn keystroke(criterion: &mut Criterion) {
  for count in [200, 5_000] {
    let rows = rows(count);
    let mut group = criterion.benchmark_group(format!("keystroke/{count} rows"));
    for case in &CASES {
      group.bench_function(BenchmarkId::from_parameter(case.name), |bencher| {
        bencher.iter_batched_ref(
          || picker(&rows, case.before),
          |state| {
            state.apply(case.key);
            black_box(frame(state, &LABELS, WIDTH, HEIGHT))
          },
          BatchSize::PerIteration,
        );
      });
    }
    group.finish();
  }
}

criterion_group!(benches, keystroke);
criterion_main!(benches);
