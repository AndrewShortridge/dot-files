---
# shell-bare-suppression: blocks shellcheck directives that disable no SC code.
# An omp TTSR rule: matched against the lines an edit/write ADDS (hashline `+`
# bodies, write `content`; deletions are not in the snapshot), it interrupts
# the tool call before the file changes.
# Extensions are spelled [Pp][Yy]: omp matches scopes with Bun.Glob, which is
# case-sensitive, while omp's servers take A.PY as Python.
# Scope: the shell file types bash-language-server serves (extensions and
# dotfiles such as .bashrc, .zshrc, APKBUILD, PKGBUILD), minus history and non-shell files.
#   condition: a directive shellcheck honours (`#` opening a comment, outside
#     the quotes of its line, then `shellcheck`), whose `disable` (after any
#     other `key=value`, e.g. `enable=all disable=all`) lists `all` anywhere,
#     a range (`SC1000-SC9999`), nothing, or no `=`. `all` needs a following
#     space/`,`/line end/end of the snapshot (no code starts with `all`)
#     and a range its `-`, so a half-streamed `disable=SC20` never fires.
#     Every range is blocked, a one-code range (`SC2086-SC2086`) too: the
#     range fires on its `-`, before the second code has streamed;
#   astCondition: the bare directive as an exact comment node, which also covers
#     the last added line (no character follows it in the snapshot).
# Gap: extensionless scripts. omp has no shebang detection and an edit's
# snapshot never shows the shebang, so a rule cannot tell a script from a README.
# Test: omp ttsr test --rule <this file> --source tool --tool edit --path a.sh '# shellcheck disable=all'
description: shellcheck directives must disable named SC codes only
scope: 'tool:edit(*.{[Ss][Hh],[Bb][Aa][Ss][Hh],[Aa][Ss][Hh],[Dd][Aa][Ss][Hh],[Kk][Ss][Hh],[Mm][Kk][Ss][Hh],[Bb][Aa][Tt][Ss],[Zz][Ss][Hh],zshenv,zlogin,zlogout,zprofile,zshrc,eclass,ebuild,bashrc,bash_profile,bash_login,bash_logout,bash_aliases,profile,xprofile,xsession,xsessionrc,xinitrc,xserverrc,zimrc,yashrc,yash_profile}), tool:write(*.{[Ss][Hh],[Bb][Aa][Ss][Hh],[Aa][Ss][Hh],[Dd][Aa][Ss][Hh],[Kk][Ss][Hh],[Mm][Kk][Ss][Hh],[Bb][Aa][Tt][Ss],[Zz][Ss][Hh],zshenv,zlogin,zlogout,zprofile,zshrc,eclass,ebuild,bashrc,bash_profile,bash_login,bash_logout,bash_aliases,profile,xprofile,xsession,xsessionrc,xinitrc,xserverrc,zimrc,yashrc,yash_profile}), tool:edit(APKBUILD), tool:write(APKBUILD), tool:edit(PKGBUILD), tool:write(PKGBUILD), tool:edit(bash_completion), tool:write(bash_completion)'
condition:
  - '(?m)^(?:[^''"#\n]|[^\s''"#]#+|''[^''\n]*''|"(?:[^"\\\n]|\\.)*")*#[ \t]*shellcheck(?:[ \t]+[a-z]+[ \t]*=[ \t]*[^\s#]*)*[ \t]+disable(?:[ \t]*=[ \t]*(?:[\w-]*[ \t]*,[ \t]*)*(?:all(?:[\s,#]|$)|\w*\d[ \t]*-)|[ \t]*=[ \t]*\r?\n|[ \t]*(?:[^\s=]|\r?\n))'
astCondition:
  - '# shellcheck disable'
  - '#shellcheck disable'
  - '# shellcheck disable=all'
  - '#shellcheck disable=all'
interruptMode: tool-only
repeatMode: always
---
A shellcheck directive without an SC code, with `all` or with a code range silences every check it covers, including ones nobody has seen yet. Do not add one.

1. Fix the cause shellcheck reports (quote the expansion, declare and assign separately, ...).
2. Only when one check is a false positive you cannot fix in the code, disable exactly that code on the line above and say why:
   `# shellcheck disable=SC2086  # <why>`
3. Never `disable=all` or a range; project-wide choices belong in the project's `.shellcheckrc`.

Do not re-issue the same call: omp exempts the retry this message starts from the rule, so a repeated
violation would land unchecked.
