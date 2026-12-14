; Scopes for config.toml's bracket `not_in`: quotes do not auto-close in a
; comment (`! don't`) or a string. `.inclusive` keeps the scope at a comment's
; end, where the cursor sits while typing it.
(comment) @comment.inclusive

(string_literal) @string
