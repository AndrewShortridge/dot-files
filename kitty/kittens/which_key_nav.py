# kittens/which_key_nav.py
# The Leader chord's navigation reducer and numbered-row filters.
#
# `nav_step` is a pure function over an explicit path-stack: what a key does at
# the current level of the chord trie (descend, run a leaf, go up, end the
# chord, or nothing). The numbered-row filters trim a level's "Go to tab" and
# "Go to Workspace" rows to the live counts. The launcher (scripts/leader_chord,
# chord_code.py) loads this file by path beside the Chord spec; the unit tests
# import it directly.
#
# PURE: no kitty imports, no terminal, no I/O. Stdlib only, plus chord_keys
# from <config>/scripts (on sys.path in the launcher's load and the tests
# alike), so it imports under plain python3 and the unit tests run with zero
# third-party deps.

# Re-exported, not used here: the launcher's level builder reads display_key
# from this module (chord_code.py), so a level shows keys through the
# chord_keys copy the reducer imported.
from chord_keys import display_key as display_key

# Top-level when loaded by path beside the Chord spec, package-qualified under
# the test sys.path.
try:
    from chord_trie import navigate, Leaf, Prefix
    from which_key_spec import GOTO_TAB, GOTO_WORKSPACE
except ImportError:  # imported as kittens.* under the test sys.path
    from kittens.chord_trie import navigate, Leaf, Prefix
    from kittens.which_key_spec import GOTO_TAB, GOTO_WORKSPACE


# --- normalized control-key tokens -----------------------------------------
# The launcher hands Esc and Backspace to the reducer as these tokens, distinct
# from any printable trie key name. They are intentionally not valid trie keys.
KEY_ESC = "<esc>"
KEY_BACKSPACE = "<backspace>"


# --- result tags -----------------------------------------------------------
# Distinct from chord_trie's Prefix/Leaf so the launcher branches on INTENT
# (descend / run / go up / end / nothing), not on raw trie shape.


class Descend:
    """nav_step result: key led into a sub-prefix; the chord goes one level down."""

    __slots__ = ("node",)

    def __init__(self, node):
        self.node = node


class Dispatch:
    """nav_step result: key chose a leaf; the chord ends running its action."""

    __slots__ = ("action",)

    def __init__(self, action):
        self.action = action


class Pop:
    """nav_step result: Backspace below the root; the chord goes up to `node`."""

    __slots__ = ("node",)

    def __init__(self, node):
        self.node = node


class _Cancel:
    """Singleton: Esc, or Backspace at the root -> the chord ends running nothing."""

    __slots__ = ()

    def __repr__(self):
        return "CANCEL"


class _Stay:
    """Singleton: unbound key -> ignored, the chord stays pending."""

    __slots__ = ()

    def __repr__(self):
        return "STAY"


CANCEL = _Cancel()
STAY = _Stay()


# --- nav_step (the reducer) --------------------------------------------------


def nav_step(stack, key):
    """Pure state transition.

    `stack` is a non-empty list of trie Nodes: stack[0] is the root and
    stack[-1] is the current node. `key` is a normalized token — a trie key
    name (kitty's name for the key), KEY_ESC, or KEY_BACKSPACE.

    Returns one of: Descend(child) / Dispatch(action) / Pop(parent) / CANCEL /
    STAY. PURE — it does NOT mutate `stack`; the launcher applies the push/pop
    based on the result.
    """
    if key == KEY_ESC:
        return CANCEL
    if key == KEY_BACKSPACE:
        if len(stack) == 1:
            return CANCEL  # Backspace at root cancels
        return Pop(stack[-2])  # pop one level back to the parent

    result = navigate(stack[-1], key)
    if isinstance(result, Prefix):
        return Descend(result.node)
    if isinstance(result, Leaf):
        return Dispatch(result.action)
    # NO_MATCH: unbound key — the chord stays pending, nothing happens.
    return STAY


# --- numbered-row filters (the popup shows only targets that exist) --------
# The spec binds `1`..`9` -> goto_tab N and `0` -> goto_tab -1 (last-visited
# tab) at the root, and `g 1`..`g 9` -> select Workspace N, unconditionally;
# the trie is static, so those chords always run. The Which-key popup,
# however, should only list targets that really exist. These are pure display
# filters over chord_trie.sections() output, each scoped to its own section so
# a count never hides another node's digits (`g 0` stays regardless of tabs).
# The launcher feeds the live counts (leader_chord.live_counts): the tabs
# `goto_tab N` can reach under tab_bar_filter, and the open Workspaces.
# Unknown count (None: the active tab is in no Workspace, where kitty also
# shows the tabs of the Workspace switched to last) -> show everything rather
# than hide valid chords.

_DIGITS = frozenset("123456789")


def _target_exists(key, count):
    """A `1`..`9` key targets an existing item iff int(key) <= count."""
    return key not in _DIGITS or int(key) <= count


def filter_tab_entries(rows, tab_count):
    """Pure: drop numbered-tab rows that cannot target a reachable tab.

    `rows` is chord_trie.entries() output ([(key, desc, is_group), ...]).
    A `1`..`9` row survives iff int(key) <= tab_count; the `0` (last-visited
    tab) row survives iff tab_count >= 2 (with one tab there is nothing to
    toggle to). Every other row is kept verbatim, in order. tab_count None
    -> rows unchanged.
    """
    if tab_count is None:
        return list(rows)
    return [row for row in rows if _target_exists(row[0], tab_count) and (row[0] != "0" or tab_count >= 2)]


def filter_workspace_entries(rows, workspace_count):
    """Pure: drop `1`..`9` rows beyond the open Workspace count.

    Every other row (`0` = last Workspace included) is kept verbatim, in
    order. workspace_count None -> rows unchanged.
    """
    if workspace_count is None:
        return list(rows)
    return [row for row in rows if _target_exists(row[0], workspace_count)]


def filter_numbered_sections(secs, tab_count, workspace_count):
    """Pure: trim chord_trie.sections() output to the live targets.

    The "Go to tab" section goes through filter_tab_entries(tab_count), the
    "Go to Workspace" section through filter_workspace_entries
    (workspace_count); every other section is kept verbatim, in order.
    """
    out = []
    for label, rows in secs:
        if label == GOTO_TAB:
            rows = filter_tab_entries(rows, tab_count)
        elif label == GOTO_WORKSPACE:
            rows = filter_workspace_entries(rows, workspace_count)
        out.append((label, rows))
    return out
