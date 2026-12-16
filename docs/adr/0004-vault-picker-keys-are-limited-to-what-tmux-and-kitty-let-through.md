# Vault picker keys are limited to what tmux and Kitty let through

A vault picker binds a key only if it reaches fzf inside tmux and Kitty, has no other meaning in that picker, and means the same in every vault picker that binds it. That is why "fix all" and "link all" are `M-a` and not `^a`, "link" is `^l` and not `^w`, delete is `^x` everywhere, and repair is `^r` with Enter only going to the link.

The rule is for the pickers the vault builds. Where the vault opens one of fzf-lua's own grep or file pickers, fzf-lua's keys stay fzf-lua's: `^q` sends to the quickfix list there and `^g` switches between grep and live grep. `^t` opens a tab there too, as in every vault picker.

The constraint is not visible in this repository. Four things take keys before a vault picker's action can (lists checked against the configs and by pressing the keys in a picker, 2026-11-28):

- **tmux.** `C-a` is the prefix (a root binding in `~/.config/tmux/tmux.conf`): a single `^a` delivers nothing to the picker and the next key runs a tmux command; `^a ^a` delivers one. Root bindings without a prefix: `M-h/j/k/l`, `M-H/J/K/L`, `M-w`, `M-x`, `M-z`, `M-T`, `M-X`, `M-[`, `M-]`, `M--`, `M-\`, `M-0…9` and `C-M-h/j/k/l/0`. `C-h/j/k/l` are root bindings too, passed on only while the pane runs Neovim or fzf, which is why `^l` reaches a picker.
- **Kitty.** The same Alt keys, `alt+shift+w`, `ctrl+space`, `ctrl+tab`, and everything on `ctrl+shift`.
- **This config's picker keymap and Neovim's maps in the picker's terminal.** `^n ^p ^j ^k ^d ^u ^s ^v ^t ^q` and Tab; and, in a picker with a Neovim preview window, `^/` (hides the preview), F1 to F9 and the shift and alt-shift arrows, which Neovim takes before fzf sees them.
- **fzf-lua's own key in the grep pickers.** `^g` switches between grep and live grep there, so a vault action on `^g` would give one key two meanings.
- **fzf's query editing.** `^e ^w ^b ^f ^h`, `M-b`, `M-f`, `M-d` and `M-Backspace`; `^c` closes the picker.

Before this decision the vault bound `^a`, `^w`, `^e`, `^j`, `^d`, `^/` and `^g` to actions. `^a` needed `^a ^a` inside tmux. `^j` ran its action in the picker without a preview and only scrolled the preview in the one with a preview. `^d` meant "delete" in a single picker and "page the preview" in every other. `^/` never ran its action wherever a preview was shown. `^g` meant "graph" in the advanced searches and "live grep" in the grep pickers.

What is left to bind: `^x ^o ^r ^l ^y ^z`, Alt with `a c e g i m n o p q r s t u v y` (lower case only), and `M-.` and `M-,`.

Bound so far: `^x` delete, `^l` link, `^r` repair, `^o` action menu, `^y` yank a Wikilink; `M-a` fix all or link all, `M-c` fold, `M-r` tree or filter, `M-s` syntax help, `M-g` graph, `M-.` and `M-,` next and previous tab; on a row, `M-p` pin, `M-n` rename, `M-t` add tag, `M-e` edit frontmatter, `M-m` set a task's state, `M-i` backlinks, `M-o` forward links, `M-u` heading backlinks. Outside the registry, the adapter binds `f12` to its own reload in every picker with a Picker row producer (PRD 01). It has no hint and is sent through fzf's socket, not pressed, and no guard reads it.

## Considered Options

- **Keep the mnemonic keys and document the tmux double-press.** Rejected: the key hints would show `^a` for a key that does nothing on the first press, and a destructive action behind an accidental double-press is not a design.
- **Change tmux and Kitty instead.** Rejected: those bindings are the pane and window navigation of the whole terminal, used far more often than any vault picker.

## Consequences

- Keys follow fzf-lua's own conventions where it has one (`^x` deletes in 16 of its pickers, `^y` yanks in its git pickers), not the vault's earlier choices.
- Enter never edits a note in a link-repair picker; repair is always `^r`.
- A spec reads the pickers' action registry and fails on a key that is not in the list of keys a vault picker may bind, or on one key with two meanings. It is a list of allowed keys because a list of forbidden ones was incomplete twice. Changing the tmux or Kitty bindings means updating that spec's list and this record.
- New actions take their key from the free Alt letters; `M-r` is the key fzf's own shell integration uses for the same switch.
