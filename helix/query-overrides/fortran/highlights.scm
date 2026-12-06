; Fortran highlights: the fork's query, with `function`, `subroutine` and the
; rest as plain keywords. The nvim config links `@keyword.function.fortran` to
; `@keyword` (italic), while Rust's `fn` keeps the bold of `keyword.function`.
; The later pattern wins when two match one node, so this overrides the fork's
; capture. A function's `result(y)` is coloured as nvim colours it (its
; queries/fortran/highlights.scm): a builtin, italic because it is a keyword
; (`function.builtin.statement` in themes/onedarkpro.toml). Installed by
; ~/.config/helix/link-runtime.sh.

; inherits: fork-fortran

[
  "endfunction"
  "endprogram"
  "endsubroutine"
  "function"
  "procedure"
  "subroutine"
] @keyword

"result" @function.builtin.statement
