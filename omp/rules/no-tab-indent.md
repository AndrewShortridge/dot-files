---
# no-tab-indent: blocks tab indentation in Rust, free-form Fortran and YAML.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
# Fires on a tab inside a line's leading whitespace; tabs after code
# (alignment, string escapes) are left alone. Fortran: tabs are not in its
# character set; YAML: tabs are illegal indentation. Python and Lua have their
# own string-aware rules (no-tab-indent-python, no-tab-indent-lua). Not JS/TS,
# C/C++, Go, shell or Makefiles: tabs are a project style or a requirement there.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.rs $'fn f() {\n\t1\n}'
description: Indent with spaces, never tabs, in Rust, Fortran and YAML
scope: 'tool:edit(*.{[Rr][Ss],[Ff]90,[Ff]95,[Ff]03,[Ff]08,[Ff]18,[Yy][Mm][Ll],[Yy][Aa][Mm][Ll]}), tool:write(*.{[Rr][Ss],[Ff]90,[Ff]95,[Ff]03,[Ff]08,[Ff]18,[Yy][Mm][Ll],[Yy][Aa][Mm][Ll]})'
condition:
  - '(?m)^ *\t'
interruptMode: tool-only
repeatMode: always
---
Indent with spaces: 2 per level, unless the project's own config says otherwise (`.editorconfig`, `rustfmt.toml`, `.fprettify.rc`, ...).

Write spaces even when the project's formatter config asks for tabs: for Fortran the format hook runs fprettify right after the edit; for Rust the project's formatter (`cargo fmt`) converts the indentation.

A tab that must be in the data (a TSV fixture in a string) goes in as an escape (`\t`), not as a literal leading tab.
