---
# no-tab-indent-python: blocks tab indentation in Python.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
# Walks the snapshot from its start through strings (', ", ''', """, escapes)
# and comments and fires on a tab in the leading whitespace of a line that
# starts outside every string: a tab-led line of a TSV in a triple-quoted
# string never fires, and nothing after an unclosed string does.
# Gap: an edit that adds lines inside an existing triple-quoted string does not
# show its opening quotes, so those lines are taken for code.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.py $'def f():\n\treturn 1'
description: Indent Python with spaces, never tabs
scope: 'tool:edit(*.{[Pp][Yy],[Pp][Yy][Ii],[Pp][Yy]3,[Pp][Yy][Ww],[Pp][Tt][Ll],[Rr][Pp][Yy],[Cc][Pp][Yy],[Ii][Pp][Yy],[Pp][Yy][Tt]}), tool:write(*.{[Pp][Yy],[Pp][Yy][Ii],[Pp][Yy]3,[Pp][Yy][Ww],[Pp][Tt][Ll],[Rr][Pp][Yy],[Cc][Pp][Yy],[Ii][Pp][Yy],[Pp][Yy][Tt]})'
condition:
  - '^(?:(?:[^"''#\n]|"""(?:"{0,2}(?:[^"\\]|\\[\s\S]))*"""|''''''(?:''{0,2}(?:[^''\\]|\\[\s\S]))*''''''|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')*(?:\n|#[^\n]*\n))* *\t'
interruptMode: tool-only
repeatMode: always
---
Indent with spaces: 2 per level, unless the project's own config says otherwise (`.editorconfig`, `ruff.toml`/`pyproject.toml`, ...).

Write spaces even when the project's formatter config asks for tabs: the format hook runs ruff with the project's config right after the edit and converts the indentation itself.
