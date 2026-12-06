; Python highlights: the fork's query, with `def` and `lambda` as plain keywords.
; onedarkpro.nvim styles Python's function keywords like every other keyword
; (italic), while Rust's `fn` keeps the bold of `keyword.function`. A Helix theme
; is the same for every language, so the split lives here. The later pattern
; wins when two match one node, so the line below overrides the fork's capture.
; Installed by ~/.config/helix/link-runtime.sh.

; inherits: fork-python

["def" "lambda"] @keyword
