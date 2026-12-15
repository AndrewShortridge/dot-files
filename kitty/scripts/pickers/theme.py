"""The Picker's look: the user's One Dark, as Neovim's pickers draw it.

The colours are the ones the snacks and fzf-lua pickers resolve to under the
custom onedarkpro setup in ~/.config/nvim (lua/andrew/plugins/colorscheme.lua,
lua/andrew/utils/snacks_look.lua), so a Picker over kitty reads like a picker
in Neovim. Each colour names the highlight group it comes from; the muted grey
is also kitty's inactive tab foreground (kitty.conf, after the theme include).

The launcher passes them to the overlay alone with `launch --color`
(LAUNCH_COLOURS): the overlay's default foreground and background, and the
palette slots kitty-picker draws in (protocol.*_SLOT). kitty's own theme is
left as it is, so switching it does not restyle the Picker.
"""

from __future__ import annotations

from typing import Final

from pickers.protocol import ACCENT_SLOT, BORDER_SLOT, MATCH_SLOT, MUTED_SLOT, SELECTED_SLOT

BACKGROUND: Final = "#21252b"
"""SnacksPicker / TelescopeNormal background: a step darker than Neovim's Normal."""
FOREGROUND: Final = "#abb2bf"
"""SnacksPicker foreground: the query, the rows' titles and the Picker's name."""
BORDER: Final = "#5c6370"
"""SnacksPickerBorder: the frame and the divider."""
ACCENT: Final = "#c678dd"
"""SnacksPickerPrompt / TelescopeSelectionCaret: the prompt and the selected row's marker."""
MUTED: Final = "#7f848e"
"""Comment, and kitty's inactive tab foreground: cells, the footer, the placeholder, the match count."""
MATCH: Final = "#98c379"
"""SnacksPickerMatch / TelescopeMatching: what the query matched."""
SELECTED: Final = "#2d313b"
"""SnacksPickerListCursorLine / CursorLine: the selected row's background."""

LAUNCH_COLOURS: Final = (
    f"--color=foreground={FOREGROUND}",
    f"--color=background={BACKGROUND}",
    f"--color=color{BORDER_SLOT}={BORDER}",
    f"--color=color{ACCENT_SLOT}={ACCENT}",
    f"--color=color{MUTED_SLOT}={MUTED}",
    f"--color=color{MATCH_SLOT}={MATCH}",
    f"--color=color{SELECTED_SLOT}={SELECTED}",
)
"""The `launch` options that give the overlay the Picker's look."""
