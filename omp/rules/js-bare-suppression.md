---
# js-bare-suppression: blocks blanket suppression comments in JS/TS.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: a directive where TypeScript and ESLint read one, at the start
#     of a comment (`//`, `/*`, `/**`, a `*` JSDoc line, `<!--` in .vue/.svelte),
#     and only when the code before it on its line has balanced quotes, so a
#     directive quoted in a string or mentioned inside a comment's text never
#     fires. `@ts-ignore`/`@ts-nocheck` fire as soon as they are complete;
#     `eslint-disable*` only when `*/`, `--` or a line end follows (no rule
#     named), so a half-streamed `// eslint-disable-next-line no-` never fires;
#   astCondition: the bare line-comment directives as exact comment nodes, which
#     also covers the last added line (no line end follows it).
# Gap: lines inside a multi-line template literal are read as code.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.ts '// @ts-ignore'
description: JS/TS suppression comments must name the rule they silence
scope: 'tool:edit(*.{[Tt][Ss],[Tt][Ss][Xx],[Mm][Tt][Ss],[Cc][Tt][Ss],[Jj][Ss],[Jj][Ss][Xx],[Mm][Jj][Ss],[Cc][Jj][Ss],[Gg][Jj][Ss],[Gg][Tt][Ss],[Ee][Ss]6,[Pp][Aa][Cc],[Rr][Uu][Ll][Ee][Ss],[Vv][Uu][Ee],[Ss][Vv][Ee][Ll][Tt][Ee]}), tool:write(*.{[Tt][Ss],[Tt][Ss][Xx],[Mm][Tt][Ss],[Cc][Tt][Ss],[Jj][Ss],[Jj][Ss][Xx],[Mm][Jj][Ss],[Cc][Jj][Ss],[Gg][Jj][Ss],[Gg][Tt][Ss],[Ee][Ss]6,[Pp][Aa][Cc],[Rr][Uu][Ll][Ee][Ss],[Vv][Uu][Ee],[Ss][Vv][Ee][Ll][Tt][Ee]}), tool:edit(jakefile), tool:write(jakefile), tool:edit(Jakefile), tool:write(Jakefile)'
condition:
  - '(?m)^(?:[^''"`/\n]|/[^/*''"`\n]|''(?:[^''\\\n]|\\.)*''|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\\n]|\\.)*`|/\*(?:[^*\n]|\*+[^*/\n])*\*+/)*?(?:/(?:/+|\*+)|^[ \t]*\*+)[ \t]*@ts-(?:ignore|nocheck)\b'
  - '(?m)^(?:[^''"`/\n]|/[^/*''"`\n]|''(?:[^''\\\n]|\\.)*''|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\\n]|\\.)*`|/\*(?:[^*\n]|\*+[^*/\n])*\*+/)*?(?://+|/\*+|<!--)[ \t]*eslint-disable(?:-next-line|-line)?[ \t]*(?:\*/|--|\r|\n)'
astCondition:
  - '// eslint-disable'
  - '//eslint-disable'
  - '// eslint-disable-line'
  - '//eslint-disable-line'
  - '// eslint-disable-next-line'
  - '//eslint-disable-next-line'
interruptMode: tool-only
repeatMode: always
---
A blanket suppression silences every diagnostic it covers, including ones nobody has seen yet. Do not add one.

1. Fix the cause the checker reports (the type error, the lint).
2. Only when the diagnostic is a false positive you cannot fix in the code, suppress exactly that rule and say why:
   - TypeScript: `// @ts-expect-error -- <why>` on the line above (it fails once the error is gone); never `@ts-ignore` or `@ts-nocheck`.
   - ESLint: `// eslint-disable-next-line <rule-name> -- <why>`; never a directive without a rule name, never a file-wide `/* eslint-disable */`.

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
