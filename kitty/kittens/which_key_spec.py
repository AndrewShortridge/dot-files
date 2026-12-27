# kittens/which_key_spec.py
# Declarative chord spec — single source of truth for the ctrl+space leader.
# Pure data, stdlib-only, importable under plain python3 and kitty's python.
#
# Each entry is a dict:
#   leaf   -> {"key", "action", "desc", "section"}
#   prefix -> {"key", "group", "children": [ ...entries... ], "section"}
#
# "section" is a DISPLAY-ONLY label: the popup groups rows under a header per
# section (chord_trie.sections -> the Which-key popup's level). It never
# changes a keystroke -- every chord here is still ctrl+space><key>. Rows with
# the same label are shown together under one header, in declared order.
#
# Declared order here IS the popup display order. The chord-trie preserves this
# order verbatim (groups-last sorting is the popup's layout's job,
# crates/which_key).
#
# ISSUE 08 — FULL CUTOVER. This is the complete migration of every
# ctrl+space>... chord that used to live natively in kitty.conf. Every
# MIGRATED chord stays a top-level leaf: the native chords were all flat
# (ctrl+space>h, never ctrl+space>w>h), and issue 08's acceptance criterion is
# "matching today's behavior exactly". Moving one into a `w`/`t` group would
# change its physical keystrokes (turning ctrl+space>h into ctrl+space>w>h), so
# regrouping the migrated chords stays a deliberate later relabel. The rule
# protects those keystrokes; it does not forbid NEW groups. A new group may
# claim an unbound top-level key for chords that never existed flat: `g`
# (Workspaces, workspaces-drawer issue 02) is the only one today, and every
# Workspace and Sidebar chord lives in it. The flat multi-column popup is fine
# — the popup's layout packs many flat entries into columns.
#
# Order mirrors kitty.conf's old leader section so the popup reads like the
# KEYBINDS table did. Action strings are stored as a kitty.conf `map` takes
# them: the launcher (scripts/leader_chord) runs the chosen leaf in kitty's
# process with `Boss.combine` against the Target window. The scrollback chord ('slash')
# stores the EXPANDED kitten invocation, NOT the `kitty_scrollback_nvim`
# action_alias: a leftover from dispatching through `kitty @ action`, which
# did not expand aliases. combine does, so either form runs.

# Absolute paths are built from the running user's home (os.path.expanduser)
# rather than hardcoded, so the spec works on every machine the dot-files are
# synced to. kitty @ action receives the expanded string verbatim.
import os

_HOME = os.path.expanduser("~")

# Pre-expanded form of the `kitty_scrollback_nvim` action_alias (kitty.conf):
#   action_alias kitty_scrollback_nvim kitten <path>
_SCROLLBACK_NVIM = f"kitten {_HOME}/.local/share/nvim/lazy/kitty-scrollback.nvim/python/kitty_scrollback_nvim.py"

# Copy mode (scripts/copy-mode.sh), the same launch as kitty.conf's
# ctrl+shift+f3: the window's scrollback + screen go to the script on stdin.
_COPY_MODE = (
    "launch --type=overlay --stdin-source=@screen_scrollback "
    "--stdin-add-formatting --stdin-add-line-wrap-markers "
    f"{_HOME}/.config/kitty/scripts/copy-mode.sh"
)

# The Command palette, the Workspace picker, the Window picker, the Tab picker,
# the Agent picker and the Session picker with its load mode
# (scripts/picker_kitten.py); the palette's and the Window picker's are the
# same kittens as kitty.conf's ctrl+shift+; and ctrl+shift+i, so the palette
# lists each pair as one Command. The Tab picker, the Agent picker and the
# Session picker have no direct key. Next waiting agent is the same kitten,
# opening the Agent picker only when no other Agent waits
# (pickers/next_waiting_agent.py), with no direct key either.
_PICKER_KITTEN = f"kitten {_HOME}/.config/kitty/scripts/picker_kitten.py"
_COMMAND_PALETTE = _PICKER_KITTEN + " commands"
_WORKSPACE_PICKER = _PICKER_KITTEN + " workspaces"
_WINDOW_PICKER = _PICKER_KITTEN + " windows"
_TAB_PICKER = _PICKER_KITTEN + " tabs"
_AGENT_PICKER = _PICKER_KITTEN + " agents"
_NEXT_WAITING_AGENT = _PICKER_KITTEN + " next-waiting-agent"
_SESSION_PICKER = _PICKER_KITTEN + " sessions"
_SESSION_LOADER = _PICKER_KITTEN + " load-session"

_WINDOWS = "Windows"
_NAVIGATE = "Navigate"
_TABS = "Tabs"
GOTO_TAB = "Go to tab"
_SESSIONS = "Sessions"
_TOOLS = "Tools"
_WORKSPACES = "Workspaces"
GOTO_WORKSPACE = "Go to Workspace"
_SIDEBAR = "Sidebar"

# The numbered sections are public: the popup trims them to the live tab /
# Workspace count (which_key_nav.filter_numbered_sections).

# Workspaces (scripts/kitty_workspaces): `g o` opens the Workspace picker
# (_WORKSPACE_PICKER: the open Workspaces, then the Workspace recipes);
# `g c` asks for a new Workspace's name in an overlay (_WORKSPACE_CREATE);
# saving, closing, navigation and the Sidebar run through the no-UI Workspace
# kitten (closing an Ad-hoc Workspace asks first, in an overlay of its own).
# Its path and subcommands are owned by kitty_workspaces.kitten_command;
# scripts/tests/workspaces/test_spec_kitten_actions.py checks the kitten
# accepts every action here that runs it (the `g` group and the tab moves
# `shift+n`/`shift+p`), and the overlay program.
_WORKSPACE_CREATE = f"{_HOME}/.config/kitty/scripts/workspace_create.py"
_WORKSPACE_KITTEN = f"kitten {_HOME}/.config/kitty/scripts/workspace_kitten.py"

SPEC = [
    # -- Windows: splits / close / maximize / pick / resize -------------------
    {"key": "bar", "action": "launch --location=vsplit --cwd=current", "desc": "split vertical", "section": _WINDOWS},
    {
        "key": "minus",
        "action": "launch --location=hsplit --cwd=current",
        "desc": "split horizontal",
        "section": _WINDOWS,
    },
    {"key": "c", "action": "close_window", "desc": "close window", "section": _WINDOWS},
    # maximize / unmaximize (stack layout toggle)
    {"key": "m", "action": "toggle_layout stack", "desc": "toggle maximize", "section": _WINDOWS},
    # pick a pane by overlay label (mirrors alt+w)
    {"key": "w", "action": "focus_visible_window", "desc": "pick window", "section": _WINDOWS},
    # interactive resize mode (arrows nudge, Enter commits, Esc cancels)
    {"key": "r", "action": "start_resizing_window", "desc": "resize mode", "section": _WINDOWS},
    # -- Navigate: focus (hjkl, mirrors alt+hjkl on the keyd Tab layer) and
    #    swap (shift+hjkl, mirrors bare ctrl+shift+hjkl) ----------------------
    {"key": "h", "action": "neighboring_window left", "desc": "focus left", "section": _NAVIGATE},
    {"key": "j", "action": "neighboring_window down", "desc": "focus down", "section": _NAVIGATE},
    {"key": "k", "action": "neighboring_window up", "desc": "focus up", "section": _NAVIGATE},
    {"key": "l", "action": "neighboring_window right", "desc": "focus right", "section": _NAVIGATE},
    {"key": "shift+h", "action": "move_window left", "desc": "swap left", "section": _NAVIGATE},
    {"key": "shift+j", "action": "move_window down", "desc": "swap down", "section": _NAVIGATE},
    {"key": "shift+k", "action": "move_window up", "desc": "swap up", "section": _NAVIGATE},
    {"key": "shift+l", "action": "move_window right", "desc": "swap right", "section": _NAVIGATE},
    # -- Tabs ----------------------------------------------------------------
    {"key": "t", "action": "new_tab_with_cwd", "desc": "new tab", "section": _TABS},
    {"key": "x", "action": "close_tab", "desc": "close tab", "section": _TABS},
    {"key": "n", "action": "next_tab", "desc": "next tab", "section": _TABS},
    {"key": "p", "action": "previous_tab", "desc": "previous tab", "section": _TABS},
    # Tab moves run through the Workspace kitten so they never change Workspace order.
    {
        "key": "shift+n",
        "action": _WORKSPACE_KITTEN + " move-tab-forward",
        "desc": "move tab forward",
        "section": _TABS,
    },
    {
        "key": "shift+p",
        "action": _WORKSPACE_KITTEN + " move-tab-backward",
        "desc": "move tab backward",
        "section": _TABS,
    },
    {"key": "shift+r", "action": "set_tab_title", "desc": "rename tab", "section": _TABS},
    # -- Go to tab N (mirrors alt+1..9 / alt+0 on the keyd Tab layer).
    #    Tab titles are prefixed "N:" so the target is visible in the bar.
    #    0 = last-visited tab (goto_tab -1), toggling between two tabs. The
    #    popup lists only the tabs goto_tab can reach under tab_bar_filter
    #    (which_key_nav.filter_numbered_sections).
    {"key": "1", "action": "goto_tab 1", "desc": "tab 1", "section": GOTO_TAB},
    {"key": "2", "action": "goto_tab 2", "desc": "tab 2", "section": GOTO_TAB},
    {"key": "3", "action": "goto_tab 3", "desc": "tab 3", "section": GOTO_TAB},
    {"key": "4", "action": "goto_tab 4", "desc": "tab 4", "section": GOTO_TAB},
    {"key": "5", "action": "goto_tab 5", "desc": "tab 5", "section": GOTO_TAB},
    {"key": "6", "action": "goto_tab 6", "desc": "tab 6", "section": GOTO_TAB},
    {"key": "7", "action": "goto_tab 7", "desc": "tab 7", "section": GOTO_TAB},
    {"key": "8", "action": "goto_tab 8", "desc": "tab 8", "section": GOTO_TAB},
    {"key": "9", "action": "goto_tab 9", "desc": "tab 9", "section": GOTO_TAB},
    {"key": "0", "action": "goto_tab -1", "desc": "last tab", "section": GOTO_TAB},
    # -- Sessions / pickers (the Session picker, its load mode, the Window, Tab and Agent pickers, Next waiting agent,
    #    helper-script overlays)
    {
        "key": "s",
        "action": _SESSION_PICKER,
        "desc": "session picker",
        "section": _SESSIONS,
    },
    {
        "key": "shift+s",
        "action": f"launch --type=overlay --cwd=current {_HOME}/.config/kitty/scripts/ksession-save-prompt.sh",
        "desc": "save session",
        "section": _SESSIONS,
    },
    {
        "key": "f",
        "action": _WINDOW_PICKER,
        "desc": "go to window",
        "section": _SESSIONS,
    },
    {
        "key": "shift+f",
        "action": _TAB_PICKER,
        "desc": "go to tab",
        "section": _SESSIONS,
    },
    {
        "key": "a",
        "action": _NEXT_WAITING_AGENT,
        "desc": "next waiting agent",
        "section": _SESSIONS,
    },
    {
        "key": "shift+a",
        "action": _AGENT_PICKER,
        "desc": "go to agent",
        "section": _SESSIONS,
    },
    {
        "key": "v",
        "action": f"launch --type=overlay --cwd=current {_HOME}/.config/kitty/scripts/scrollback-viewer.sh",
        "desc": "view saved scrollback",
        "section": _SESSIONS,
    },
    {
        "key": "o",
        "action": _SESSION_LOADER,
        "desc": "load session here",
        "section": _SESSIONS,
    },
    # -- Tools ---------------------------------------------------------------
    # scrollback in nvim (expanded alias -- see _SCROLLBACK_NVIM)
    {"key": "slash", "action": _SCROLLBACK_NVIM, "desc": "scrollback in nvim", "section": _TOOLS},
    # copy mode (tmux's prefix+[)
    {"key": "left_bracket", "action": _COPY_MODE, "desc": "copy mode", "section": _TOOLS},
    # command palette (leader+?): the Picker, not kitty's built-in palette
    {"key": "shift+slash", "action": _COMMAND_PALETTE, "desc": "command palette", "section": _TOOLS},
    # Drawer: toggle the OS-level throwaway terminal (scripts/drawer.py;
    # COSMIC Super+grave runs the same script). --cwd=current makes the first
    # toggle open in this window's cwd; --type=background creates no window.
    {
        "key": "d",
        "action": f"launch --type=background --cwd=current {_HOME}/.config/kitty/scripts/drawer.py toggle",
        "desc": "toggle drawer",
        "section": _TOOLS,
    },
    # -- Workspaces: the only prefix group (see the header). A Workspace is a
    #    kitty native session; `g o` opens the Workspace picker, which lists
    #    the open Workspaces and opens Workspace recipes, which are not
    #    ksession Sessions (`o` above loads those). `g c` creates a Workspace
    #    with no recipe, which `g s` saves as one (`g x` offers to first). `g 0` goes to the last
    #    Workspace by Workspace recency (mirrors `0` = last tab); `g n`/`g p` walk Workspace
    #    order instead. `g 1`..`g 9` list only the open Workspaces in the
    #    popup (which_key_nav.filter_numbered_sections).
    {
        "key": "g",
        "group": "+workspaces",
        "section": _WORKSPACES,
        "children": [
            {
                "key": "o",
                "action": _WORKSPACE_PICKER,
                "desc": "go to workspace",
                "section": _WORKSPACES,
            },
            {
                "key": "c",
                "action": "launch --type=overlay --cwd=current " + _WORKSPACE_CREATE,
                "desc": "create workspace",
                "section": _WORKSPACES,
            },
            {
                "key": "s",
                "action": _WORKSPACE_KITTEN + " save-recipe",
                "desc": "save workspace recipe",
                "section": _WORKSPACES,
            },
            {"key": "0", "action": _WORKSPACE_KITTEN + " last", "desc": "last workspace", "section": _WORKSPACES},
            {"key": "x", "action": _WORKSPACE_KITTEN + " close", "desc": "close workspace", "section": _WORKSPACES},
            {"key": "n", "action": _WORKSPACE_KITTEN + " next", "desc": "next workspace", "section": _WORKSPACES},
            {
                "key": "p",
                "action": _WORKSPACE_KITTEN + " previous",
                "desc": "previous workspace",
                "section": _WORKSPACES,
            },
            *[
                {
                    "key": str(n),
                    "action": f"{_WORKSPACE_KITTEN} select {n}",
                    "desc": f"workspace {n}",
                    "section": GOTO_WORKSPACE,
                }
                for n in range(1, 10)
            ],
            {
                "key": "b",
                "action": _WORKSPACE_KITTEN + " sidebar-toggle",
                "desc": "toggle sidebar",
                "section": _SIDEBAR,
            },
            {"key": "f", "action": _WORKSPACE_KITTEN + " sidebar-focus", "desc": "focus sidebar", "section": _SIDEBAR},
        ],
    },
]
