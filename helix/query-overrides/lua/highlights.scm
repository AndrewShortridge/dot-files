; Lua highlights: the fork's query, with a function's `function` and `end` as
; plain keywords. onedarkpro.nvim styles them like every other Lua keyword
; (italic), while Rust's `fn` keeps the bold of `keyword.function`. The later
; pattern wins when two match one node, so these override the fork's capture.
; Installed by ~/.config/helix/link-runtime.sh.

; inherits: fork-lua

(function_declaration ["function" "end"] @keyword)
(function_definition ["function" "end"] @keyword)
