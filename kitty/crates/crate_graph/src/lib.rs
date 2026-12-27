//! The crate graph walk the libraries' boundary tests share (`crates/picker/tests/boundary.rs`,
//! `crates/which_key/tests/boundary.rs`, each a dev-dependency on this crate): which packages a package's normal
//! dependencies reach on the host platform, and which of those are terminal crates. A pure library reaching one fails
//! its boundary test.

use std::collections::HashSet;
use std::hash::BuildHasher;
use std::path::Path;
use std::process::{Command, Output};

use serde_json::Value;

/// Crates that talk to a terminal: a pure library reaches none of them.
pub const TERMINAL_CRATES: [&str; 6] = ["crossterm", "termion", "termwiz", "ratatui", "console", "termios"];

fn succeeded(output: std::io::Result<Output>, what: &str) -> Vec<u8> {
  let output = output.unwrap_or_else(|error| panic!("{what} does not run: {error}"));
  assert!(
    output.status.success(),
    "{what} failed: {}",
    String::from_utf8_lossy(&output.stderr)
  );
  output.stdout
}

/// The host's target triple, from the rustc beside the cargo running the tests.
fn host() -> String {
  let rustc = Path::new(env!("CARGO")).with_file_name("rustc");
  let version = succeeded(Command::new(rustc).arg("-vV").output(), "rustc -vV");
  String::from_utf8_lossy(&version)
    .lines()
    .find_map(|line| line.strip_prefix("host: "))
    .expect("rustc -vV names the host")
    .to_owned()
}

/// The resolved crate graph for the host, without downloading other platforms' crates.
///
/// # Panics
///
/// When `rustc` or `cargo metadata` does not run or fails, or prints something other than JSON.
#[must_use]
pub fn metadata() -> Value {
  let output = Command::new(env!("CARGO"))
    .args(["metadata", "--format-version", "1", "--offline", "--filter-platform"])
    .arg(host())
    .arg("--manifest-path")
    .arg(concat!(env!("CARGO_MANIFEST_DIR"), "/Cargo.toml"))
    .output();
  serde_json::from_slice(&succeeded(output, "cargo metadata")).expect("cargo metadata prints JSON")
}

fn text<'a>(value: &'a Value, key: &str) -> &'a str {
  value[key].as_str().unwrap_or_else(|| panic!("{key} in {value}"))
}

fn array<'a>(value: &'a Value, key: &str) -> &'a [Value] {
  value[key]
    .as_array()
    .map_or_else(|| panic!("{key} in {value}"), Vec::as_slice)
}

/// Whether the dependency edge is a normal one (not dev or build) on some target.
fn is_normal(dependency: &Value) -> bool {
  array(dependency, "dep_kinds").iter().any(|kind| kind["kind"].is_null())
}

/// The id of package `name` in the crate graph.
fn package_id<'a>(metadata: &'a Value, name: &str) -> &'a str {
  let package = array(metadata, "packages")
    .iter()
    .find(|package| text(package, "name") == name)
    .unwrap_or_else(|| panic!("no {name} package in the crate graph"));
  text(package, "id")
}

/// The names of the packages package `name`'s normal dependencies reach, transitively.
///
/// # Panics
///
/// When `metadata` holds no package `name`, or is not the shape `cargo metadata` prints.
#[must_use]
pub fn normal_closure(metadata: &Value, name: &str) -> HashSet<String> {
  let root = package_id(metadata, name);
  let nodes = array(&metadata["resolve"], "nodes");
  let names: Vec<(&str, &str)> = array(metadata, "packages")
    .iter()
    .map(|package| (text(package, "id"), text(package, "name")))
    .collect();
  let name_of = |id: &str| {
    names
      .iter()
      .find(|&&(known, _)| known == id)
      .map(|&(_, name)| name.to_owned())
  };
  let mut seen = HashSet::new();
  let mut pending = vec![root.to_owned()];
  while let Some(id) = pending.pop() {
    let node = nodes
      .iter()
      .find(|node| text(node, "id") == id)
      .expect("every package is resolved");
    for dependency in array(node, "deps").iter().filter(|dependency| is_normal(dependency)) {
      let dependency_id = text(dependency, "pkg").to_owned();
      if seen.insert(dependency_id.clone()) {
        pending.push(dependency_id);
      }
    }
  }
  seen.iter().filter_map(|id| name_of(id)).collect()
}

/// The terminal crates among `reached`.
#[must_use]
pub fn terminal_crates<S: BuildHasher>(reached: &HashSet<String, S>) -> Vec<&'static str> {
  TERMINAL_CRATES
    .into_iter()
    .filter(|name| reached.contains(*name))
    .collect()
}

/// Asserts that library `package` reaches no terminal crate through its normal dependencies on the host platform;
/// `witness`, one of its dependencies, proves the walk sees something.
///
/// # Panics
///
/// When the walk misses `witness`, or `package` reaches a terminal crate.
#[track_caller]
pub fn assert_no_terminal_crate(package: &str, witness: &str) {
  let reached = normal_closure(&metadata(), package);
  assert!(
    reached.contains(witness),
    "the closure walk sees dependencies: {reached:?}"
  );
  let terminal = terminal_crates(&reached);
  assert!(
    terminal.is_empty(),
    "the {package} library reaches terminal crates {terminal:?}"
  );
}
