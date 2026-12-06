---
# rust-blanket-allow: blocks lint-GROUP allows in Rust.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: an attribute (`#[` or `#![` opening a line, so comments, doc
#     comments, strings and `allow(..)` calls never fire) whose `allow`/`expect`
#     list, also a rustfmt multi-line one or one inside `cfg_attr(..)`, names a
#     group: clippy's (all, pedantic, ...), `rustdoc::all`, or one of rustc's
#     (`rustc -W help`: warnings, unused, keyword_idents, rust_2024_compatibility,
#     ...). The group must be followed by `,` or `)`, so `clippy::allow_attributes`
#     or `unused_imports` never match, half-streamed or not.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.rs '#![allow(clippy::all)]'
description: Rust allows must name single lints, never a lint group
scope: 'tool:edit(*.{[Rr][Ss]}), tool:write(*.{[Rr][Ss]})'
condition:
  - '(?m)^[ \t]*#!?\[[^\]]*?\b(?:allow|expect)\s*\(\s*(?:[^()]*?,\s*)?(?:clippy\s*::\s*(?:all|correctness|suspicious|style|complexity|perf|pedantic|restriction|nursery|cargo)|rustdoc\s*::\s*all|(?:r#)?(?:warnings|unused|nonstandard_style|future_incompatible|keyword_idents|let_underscore|refining_impl_trait|deprecated_safe|unknown_or_malformed_diagnostic_attributes|rust_2018_idioms|rust_20(?:18|21|24)_compatibility))\s*[,)]'
interruptMode: tool-only
repeatMode: always
---
A lint-group allow (`clippy::all`, `clippy::pedantic`, `warnings`, `unused`, `rust_2024_compatibility`, ...) silences every lint in the group, including ones nobody has seen yet. Do not add one.

1. Fix the cause clippy or rustc reports.
2. Only when one lint is a false positive you cannot fix in the code, allow exactly that lint on the smallest item and say why:
   `#[expect(clippy::<lint>, reason = "<why>")]` (it warns once the lint stops firing); `#[allow(clippy::<lint>, reason = "<why>")]` only where `expect` cannot be used.
3. Lint levels for a whole crate belong in the project's `[lints]` table in Cargo.toml, not in an attribute.

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
