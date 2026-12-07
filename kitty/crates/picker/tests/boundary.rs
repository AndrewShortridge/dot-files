//! The `picker` library stays pure: no terminal crate is reachable through its normal dependencies on the host
//! platform. Terminal code belongs to the `kitty-picker` binary; adding a terminal crate here fails this test.

use std::collections::HashSet;
use std::path::Path;
use std::process::{Command, Output};

use serde_json::Value;

const TERMINAL_CRATES: [&str; 6] = ["crossterm", "termion", "termwiz", "ratatui", "console", "termios"];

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
fn metadata() -> Value {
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

/// The names of the packages `root`'s normal dependencies reach, transitively.
fn normal_closure(metadata: &Value, root: &str) -> HashSet<String> {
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

#[test]
fn no_terminal_crate_is_reachable_from_the_library() {
  let metadata = metadata();
  let root = package_id(&metadata, "picker");
  let reached = normal_closure(&metadata, root);
  assert!(
    reached.contains("nucleo-matcher"),
    "the closure walk sees dependencies: {reached:?}"
  );
  let terminal: Vec<&str> = TERMINAL_CRATES
    .into_iter()
    .filter(|name| reached.contains(*name))
    .collect();
  assert!(
    terminal.is_empty(),
    "the picker library reaches terminal crates {terminal:?}"
  );
}

#[test]
fn the_check_sees_the_binarys_terminal_crate() {
  let metadata = metadata();
  let root = package_id(&metadata, "kitty_picker");
  assert!(normal_closure(&metadata, root).contains("crossterm"));
}
