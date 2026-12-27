//! Builders the unit tests share.

use crate::protocol::{Field, Row};
use crate::state::State;

fn field(text: &str, search: bool) -> Field {
  Field {
    text: text.to_owned(),
    search,
  }
}

/// A row titled `title` that the query also matches on `search`, footer fields it shows when selected.
pub(crate) fn row(title: &str, search: &[&str]) -> Row {
  Row {
    title: title.to_owned(),
    footer: search.iter().map(|&text| field(text, true)).collect(),
    ..Row::default()
  }
}

/// A row titled `x` whose footer shows `fields`, none of them searched, as the Agent picker writes them.
pub(crate) fn footed(fields: &[&str]) -> Row {
  Row {
    title: "x".to_owned(),
    footer: fields.iter().map(|&text| field(text, false)).collect(),
    ..Row::default()
  }
}

/// A Command's row as the launcher writes it: its keys and (searched) category on the right, its help and
/// (searched) action in the footer.
pub(crate) fn command(title: &str, keys: &str, category: &str, action: &str) -> Row {
  Row {
    title: title.to_owned(),
    cells: vec![field(keys, false), field(category, true)],
    footer: vec![field("help", false), field(action, true)],
    ..Row::default()
  }
}

/// A fresh Picker over rows titled `titles`, `height` rows in view.
pub(crate) fn state(titles: &[&str], height: usize) -> State {
  State::new(titles.iter().map(|&title| row(title, &[])).collect(), height)
}
