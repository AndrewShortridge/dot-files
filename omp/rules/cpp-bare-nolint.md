---
# cpp-bare-nolint: blocks clang-tidy NOLINT comments that name no check.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: NOLINT / NOLINTNEXTLINE / NOLINTBEGIN followed by anything but
#     `(` (a half-streamed `// NOLINT(` never fires), or a check list holding
#     the wildcard `*` (`NOLINT(*)` silences every check). clang-tidy finds
#     NOLINT anywhere on the line, in a string literal too (measured: `"NOLINT"`
#     suppressed readability-braces-around-statements), so strings fire as well.
#   astCondition: the bare comments as exact comment nodes, which also covers
#     the last added line (no character follows it in the snapshot).
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.cpp $'f(); // NOLINT\n'
description: clang-tidy NOLINT comments must name the check they silence
scope: 'tool:edit(*.{[Cc],[Hh],[Cc][Cc],[Cc][Pp][Pp],[Cc][Xx][Xx],[Cc]++,[Hh][Hh],[Hh][Pp][Pp],[Hh][Xx][Xx],[Hh]++,[Ii][Pp][Pp],[Tt][Pp][Pp],[Tt][Xx][Xx],[Ii][Nn][Ll],[Ii][Ii],[Cc][Uu],[Cc][Uu][Hh],[Cc][Ll],[Cc][Pp][Pp][Mm],[Ii][Xx][Xx],[Ii][Nn][Oo],[Hh][Pp][Pp].[Ii][Nn],[Hh].[Ii][Nn]}), tool:write(*.{[Cc],[Hh],[Cc][Cc],[Cc][Pp][Pp],[Cc][Xx][Xx],[Cc]++,[Hh][Hh],[Hh][Pp][Pp],[Hh][Xx][Xx],[Hh]++,[Ii][Pp][Pp],[Tt][Pp][Pp],[Tt][Xx][Xx],[Ii][Nn][Ll],[Ii][Ii],[Cc][Uu],[Cc][Uu][Hh],[Cc][Ll],[Cc][Pp][Pp][Mm],[Ii][Xx][Xx],[Ii][Nn][Oo],[Hh][Pp][Pp].[Ii][Nn],[Hh].[Ii][Nn]})'
condition:
  - '\bNOLINT(?:NEXTLINE|BEGIN)?(?:[^(\w]|\([ \t]*(?:[^)\n]*,[ \t]*)?\*[ \t]*[,)])'
astCondition:
  - '// NOLINT'
  - '//NOLINT'
  - '// NOLINTNEXTLINE'
  - '//NOLINTNEXTLINE'
  - '// NOLINTBEGIN'
  - '//NOLINTBEGIN'
  - '/* NOLINT */'
interruptMode: tool-only
repeatMode: always
---
A bare `NOLINT` or `NOLINT(*)` silences every clang-tidy check on the line (or block), including ones nobody has seen yet. clang-tidy reads `NOLINT` anywhere on the line, string literals included. Do not add one.

1. Fix the cause clang-tidy reports.
2. Only when one check is a false positive you cannot fix in the code, name exactly that check and say why:
   `// NOLINTNEXTLINE(<check-name>): <why>` or `// NOLINT(<check-name>): <why>`.
3. Project-wide choices belong in the project's `.clang-tidy`, not in comments. A string that must contain the word: split it (`"NO" "LINT"`).

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
