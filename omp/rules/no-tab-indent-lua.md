---
# no-tab-indent-lua: blocks tab indentation in Lua.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
# Walks the snapshot from its start through strings ('', "", [[ ]], [=[ ]=],
# [==[ ]==]) and comments (--, --[[ ]]) and fires on a tab in the leading
# whitespace of a line that starts outside every string and long comment: a
# tab-led line of a long string never fires, and nothing after an unclosed one does.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.lua $'if x then\n\ty()\nend'
description: Indent Lua with spaces, never tabs
scope: 'tool:edit(*.{[Ll][Uu][Aa],[Rr][Oo][Cc][Kk][Ss][Pp][Ee][Cc]}), tool:write(*.{[Ll][Uu][Aa],[Rr][Oo][Cc][Kk][Ss][Pp][Ee][Cc]})'
condition:
  - '^(?:(?:[^-"''\[\n]|-[^-"''\[\n]|\[[^\["''=\n]|\[(?:"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*'')|"(?:[^"\\\n]|\\[\s\S])*"|''(?:[^''\\\n]|\\[\s\S])*''|--(?:\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])|\[\[[\s\S]*?\]\]|\[=\[[\s\S]*?\]=\]|\[==\[[\s\S]*?\]==\])*(?:-?\n|--(?:[^\[\n][^\n]*|\[[^\[=\n][^\n]*|\[)?\n))* *\t'
interruptMode: tool-only
repeatMode: always
---
Indent with spaces: 2 per level, unless the project's own config says otherwise (`.editorconfig`, `stylua.toml`/`.stylua.toml`, ...).

Write spaces even when the project's formatter config asks for tabs: the format hook runs stylua with the project's config right after the edit and converts the indentation itself.
