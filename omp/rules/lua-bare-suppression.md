---
# lua-bare-suppression: blocks Lua suppression comments that name no code.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
#   condition: walks the snapshot from its start through strings ('', "",
#     [[ ]], [=[ ]=]) and comments, and fires on a directive opening a real
#     comment:
#     - lua-language-server `---@diagnostic disable`, `disable-next-line` or
#       `disable-line` without `: <code>` (also an empty `:`);
#     - luacheck `-- luacheck: ignore` naming no warning code (only variable
#       names, or nothing), or any `no <option>` (`no unused`), also after
#       `push` or other options. luacheck reads the directive only at the start
#       of a `--` comment (measured: `-- see luacheck: ignore` and
#       `--[[ luacheck: ignore ]]` suppress nothing), so those never fire.
#     A following character must prove the directive bare, so a half-streamed
#     `---@diagnostic disable-next-line: unu` never fires;
#   astCondition: the bare directives as exact comment nodes, which also covers
#     the last added line (no character follows it in the snapshot).
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.lua $'---@diagnostic disable\nx = 1'
description: Lua suppression comments must name the diagnostic they silence
scope: 'tool:edit(*.{[Ll][Uu][Aa],[Rr][Oo][Cc][Kk][Ss][Pp][Ee][Cc]}), tool:write(*.{[Ll][Uu][Aa],[Rr][Oo][Cc][Kk][Ss][Pp][Ee][Cc]})'
condition:
  - '^(?:(?:[^-"''\[\n]|-[^-"''\[\n]|\[[^\["''=\n]|\[(?:"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*''|--(?:\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])|\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])*(?:-?\n|--(?:[^\[\n][^\n]*|\[[^\[=\n][^\n]*|\[)?\n))*(?:[^-"''\[\n]|-[^-"''\[\n]|\[[^\["''=\n]|\[(?:"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*''|--(?:\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])|\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])*(?:---@diagnostic[ \t]+disable(?:-next-line|-line)?(?:[ \t]*:?[ \t]*\r?\n|[ \t]*[^-:\s]|[ \t]+-)|--[ \t]*luacheck[ \t]*:(?:[^\n,]*,)*[ \t]*(?:push[ \t]+)?(?:ignore(?:[ \t]+[A-Za-z_][\w.*]*)*[ \t]*(?:,|\r?\n)|no[ \t]+[a-z]))'
astCondition:
  - '---@diagnostic disable'
  - '---@diagnostic disable-next-line'
  - '---@diagnostic disable-line'
  - '-- luacheck: ignore'
  - '--luacheck: ignore'
  - '-- luacheck:ignore'
  - '--luacheck:ignore'
interruptMode: tool-only
repeatMode: always
---
A suppression without a code silences every diagnostic it covers, including ones nobody has seen yet. Do not add one.

1. Fix the cause lua-language-server or luacheck reports.
2. Only when one diagnostic is a false positive you cannot fix in the code, name exactly that code and say why:
   - lua-language-server: `---@diagnostic disable-next-line: <code> -- <why>` (e.g. `unused-local`)
   - luacheck: `-- luacheck: ignore <code> -- <why>` (e.g. `ignore 211`), never a bare `ignore` or `no <option>`
3. Project-wide choices belong in the project's `.luarc.json` / `.luacheckrc`.

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
