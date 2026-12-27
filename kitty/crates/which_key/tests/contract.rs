//! The level message contract with the launcher (`scripts/leader_chord/level.py`), through fixtures each side writes
//! and the other reads: `level-v1.json` (the root) and `level-v1-nested.json` (a level below the root, titled with
//! the keys pressed) are the Python encoder's output, `refusal-v1.json` what this crate reports for `level-v0.json` (a
//! level of another version, written by hand), `constants-v1.json` the values both sides define.
//!
//! `trace-report-v1.json` is what this crate's binary reports, traced, once its first frame is written.
//! No test starts a process in the other language; `scripts/tests/which_key/test_level.py` is the other half.

use serde_json::json;
use which_key::float::{AREA_ENV, BOX_VAR, Size};
use which_key::layout::{Line, frame};
use which_key::level::{Level, LevelError, PIPE_ENV, Row, Section, VERSION, parse_level};
use which_key::report::{REPORT_VAR, Report, Stamps};

const LEVEL_V1: &str = include_str!("fixtures/level-v1.json");
const LEVEL_V1_NESTED: &str = include_str!("fixtures/level-v1-nested.json");
const LEVEL_V0: &str = include_str!("fixtures/level-v0.json");
const REFUSAL: &str = include_str!("fixtures/refusal-v1.json");
const CONSTANTS: &str = include_str!("fixtures/constants-v1.json");
const TRACE_REPORT: &str = include_str!("fixtures/trace-report-v1.json");

fn row(key: &str, desc: &str, group: bool) -> Row {
  Row {
    key: key.to_owned(),
    desc: desc.to_owned(),
    group,
  }
}

#[test]
fn the_launchers_level_parses() {
  let expected = Level {
    version: VERSION,
    title: "which-key".to_owned(),
    sections: vec![
      Section {
        header: Some("Windows".to_owned()),
        rows: vec![
          row("|", "split vertical", false),
          row("?", "日本語 ✓ \"quoted\"", false),
        ],
      },
      Section {
        header: Some("Workspaces".to_owned()),
        rows: vec![row("g", "+workspaces", true), row("w", "pick workspace", false)],
      },
      Section {
        header: None,
        rows: vec![row("H", "left", false)],
      },
    ],
  };
  assert_eq!(parse_level(LEVEL_V1), Ok(expected));
}

#[test]
fn the_launchers_nested_level_parses_with_the_keys_pressed_in_its_title() {
  let expected = Level {
    version: VERSION,
    title: "which-key g |".to_owned(),
    sections: vec![Section {
      header: None,
      rows: vec![row("?", "help", false), row("w", "pick workspace", false)],
    }],
  };
  assert_eq!(parse_level(LEVEL_V1_NESTED), Ok(expected));
}

#[test]
fn the_launchers_nested_level_shows_the_keys_pressed_in_its_top_edge() {
  let level = parse_level(LEVEL_V1_NESTED).expect("the launcher's nested level parses");
  let area = Size { columns: 80, lines: 24 };
  let framed = frame(&level, area, area);
  let top = framed.lines[0].text();
  assert!(top.starts_with("╭─ which-key g | ─") && top.ends_with('╮'), "{top:?}");
}

#[test]
fn the_launchers_levels_are_one_line_each() {
  for level in [LEVEL_V1, LEVEL_V1_NESTED] {
    assert_eq!(level.lines().count(), 1, "{level:?}");
    assert!(level.ends_with('\n'), "{level:?}");
  }
}

#[test]
fn the_shared_constants_are_the_launchers() {
  let constants: serde_json::Value = serde_json::from_str(CONSTANTS).expect("the constants fixture is JSON");
  assert_eq!(
    constants,
    json!({
      "version": VERSION,
      "pipe_env": PIPE_ENV,
      "box_var": BOX_VAR,
      "area_env": AREA_ENV,
      "report_var": REPORT_VAR,
    })
  );
}

#[test]
fn a_level_of_another_version_whose_other_fields_do_not_parse_is_refused_naming_both_versions() {
  assert_eq!(
    parse_level(LEVEL_V0),
    Err(LevelError::VersionMismatch {
      found: 0,
      expected: VERSION
    })
  );
}

#[test]
fn each_report_is_what_the_launcher_reads() {
  let refused = parse_level(LEVEL_V0).expect_err("a level of another version is refused");
  let stamps = Stamps {
    started_us: 1_800,
    ready_us: 20_900,
    first_frame_us: 22_700,
  };
  for (report, fixture) in [
    (Report::Refused(&refused), REFUSAL),
    (Report::Trace(stamps), TRACE_REPORT),
  ] {
    assert_eq!(report.json(), fixture.trim_end(), "{report:?}");
  }
}

#[test]
fn the_launchers_level_lays_out_its_sections_in_columns_with_group_rows_after_plain_rows() {
  let level = parse_level(LEVEL_V1).expect("the launcher's level parses");
  let area = Size { columns: 80, lines: 24 };
  assert_eq!(
    frame(&level, area, area)
      .lines
      .iter()
      .map(Line::text)
      .collect::<Vec<_>>(),
    [
      "╭─ which-key ─────────────────────────────────────╮",
      "│ Windows                 │ Workspaces            │",
      "│ |  →  split vertical    │ w   →  pick workspace │",
      "│ ?  →  日本語 ✓ \"quoted\" │ +g  →  +workspaces    │",
      "│                         │                       │",
      "│                         │ H   →  left           │",
      "╰─────────────────────────────────────────────────╯",
    ]
  );
}
