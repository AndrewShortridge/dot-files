---
# python-bare-suppression: blocks blanket suppression comments in Python.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: walks the snapshot from its start through strings (', ", ''', """,
#     escapes) and comments, and fires on a directive in a real comment: a `#`
#     outside every string, then (after an optional `# text `) the directive.
#     ruff and ty honour a directive anywhere in a comment (`# see # noqa` is a
#     blanket noqa), so comment mentions fire; strings and docstrings do not.
#     The directive must be followed by a character proving it is bare (not
#     `[`/`:`, `\r` counts), so a half-streamed `# type: ignore[` never fires,
#     and an unclosed string stops the walk (nothing after it fires).
#   astCondition: the bare comments as exact comment nodes, which covers the
#     last added line (no character follows it in the snapshot). ast-grep
#     matches a comment's exact text, so only the listed spellings are covered
#     there; `#  noqa` (two spaces) as the very last added line is the gap.
# Gap: an edit that adds lines inside an existing docstring does not show its
# opening quotes, so a directive in those lines is taken for a comment.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.py 'x = f()  # noqa'
description: Python suppression comments must name the rule they silence
scope: 'tool:edit(*.{[Pp][Yy],[Pp][Yy][Ii],[Pp][Yy]3,[Pp][Yy][Ww],[Pp][Tt][Ll],[Rr][Pp][Yy],[Cc][Pp][Yy],[Ii][Pp][Yy],[Pp][Yy][Tt]}), tool:write(*.{[Pp][Yy],[Pp][Yy][Ii],[Pp][Yy]3,[Pp][Yy][Ww],[Pp][Tt][Ll],[Rr][Pp][Yy],[Cc][Pp][Yy],[Ii][Pp][Yy],[Pp][Yy][Tt]})'
condition:
  - '(?i)^(?:(?:[^"''#\n]|"""(?:"{0,2}(?:[^"\\]|\\[\s\S]))*"""|''''''(?:''{0,2}(?:[^''\\]|\\[\s\S]))*''''''|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')*(?:\n|#[^\n]*\n))*(?:[^"''#\n]|"""(?:"{0,2}(?:[^"\\]|\\[\s\S]))*"""|''''''(?:''{0,2}(?:[^''\\]|\\[\s\S]))*''''''|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')*#(?:[^\n]*#)?[ \t]*(?:(?:type|pyright|ty)[ \t]*:[ \t]*ignore[ \t]*[^ \t\[]|(?:(?:ruff|flake8)[ \t]*:[ \t]*)?noqa[ \t]*[^ \t:]|mypy[ \t]*:[ \t]*ignore-errors\b)'
astCondition:
  - '# type: ignore'
  - '# type:ignore'
  - '#type: ignore'
  - '#type:ignore'
  - '# pyright: ignore'
  - '# ty: ignore'
  - '# noqa'
  - '# NOQA'
  - '#noqa'
  - '# ruff: noqa'
  - '# flake8: noqa'
interruptMode: tool-only
repeatMode: always
---
A blanket suppression comment silences every diagnostic on the line (or file), including the ones nobody has seen yet. Do not add one.

1. Fix the cause the checker reports: the type error (ty), the lint (ruff), the basedpyright-only check.
2. Only when the diagnostic is a false positive you cannot fix in the code, suppress exactly that rule and say why:
   - ty / mypy: `# type: ignore[<rule>]`, ty: `# ty: ignore[<rule>]`
   - basedpyright: `# pyright: ignore[<rule>]`
   - ruff: `# noqa: <CODE>` (file level: `# ruff: noqa: <CODE>`)
3. Never `# mypy: ignore-errors` or a file-level bare `# ruff: noqa`. ruff and ty read a directive anywhere in a comment, so do not write one in prose comments either (`# never add # noqa` is a bare noqa).

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
