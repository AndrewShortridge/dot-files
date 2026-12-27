Run: `bash scripts/tests/which_key/run.sh` from the repo root (or execute the
script directly; `pytest scripts/tests/which_key` also works). This is the
repo's first Python test suite — `test_chord_trie.py` is a fixture-table
unittest (one `subTest` per row, in the spirit of `modal_fsm/transitions.tsv`)
covering the pure chord-trie module (`kittens/chord_trie.py`): `build()` shape
via `entries()`, `navigate()` hit/partial/miss, declared-order preservation,
sub-prefix group flagging, malformed-entry skip (build never aborts; each
skip is recorded on `root.warnings`), and `sections()` — `entries()` rows
grouped by the display-only `"section"` label (same label merges, first-
appearance order, `None` for unsectioned, never affects `navigate()`).

`test_nav.py` covers the pure navigation reducer (`nav_step`:
Descend/Dispatch/Pop/CANCEL/STAY, root-aware Backspace, stack purity), the
`display_key` names the Command palette shows each chord key by, and the
numbered-row filters (`filter_tab_entries`, `filter_workspace_entries`,
`filter_numbered_sections`) that hide a Go to tab or Go to Workspace row with
no tab or Workspace behind it.

`test_text_cells.py` covers the one display-width owner every Sidebar line is
laid out by (`scripts/text_cells.py`): widths as kitty draws them (expected
values from kitty's own `wcswidth` — abc/CJK/fullwidth, combining and spacing
marks, zero width joiner, controls), `truncate` with a trailing `…` that never
half-emits a wide glyph, and `pad`/`fit` to an exact width.

`test_robustness.py` covers the trie builder's hardening contract through the
public interface (`build`/`navigate`/`entries`), never by poking Node fields: a
spec interleaving good entries with every malformed shape (not-a-dict,
missing/empty `key`, neither-leaf-nor-prefix, empty `action`, an all-bad-children
prefix, a bad child inside a good group) still `build()`s without raising, and
EVERY good entry — including a nested group declared *after* a malformed entry —
stays reachable and dispatchable while the bad keys are `NO_MATCH`, the all-bad
prefix is absent and each skip is recorded as a warning.

`test_cutover.py` pins the Chord spec (`kittens/which_key_spec.py`) against the
native `ctrl+space>…` chords it replaced: `build(which_key_spec.SPEC)` produces
no warnings, the migration is the expected size, and the `CONF_CHORDS` table —
every native chord from the old kitty.conf, and each Workspace chord, as
`(key_path, expected_action)` —
walks the trie via `navigate()` and asserts the terminal `Leaf.action` equals
the expected action string exactly. A dedicated case asserts the `slash` chord
stores the **expanded** `kitten …` scrollback invocation, NOT the
`kitty_scrollback_nvim` action_alias, another asserts every migrated chord is
still a top-level leaf and `g` (Workspaces) is the only prefix (no synthetic
group that would change a migrated keystroke), and two more pin each chord's
popup section. The expected actions of the Workspace chords come from
`kitty_workspaces.kitten_command`, which builds its kitten path from its own
file, while the Chord spec writes `~/.config/kitty/…` (its home expanded): in a
checkout at any other path those subtests fail on the path alone.

The Leader chord's launcher (`scripts/leader_chord`, on `ctrl+space`) has these
suites here. `test_launcher.py` runs the
launcher against a fake kitty (`leader_chord_fakes.py`: kitty's mode stack and
its key dispatch against the top mode, on `float_fakes`, which `run.sh` puts on
`PYTHONPATH`), with chords loaded from a test Chord spec the way the kitten
loads them: the press pushes one mode holding every chord key of every level,
a prefix key moves the chord one level down with the mode kept on kitty's
stack, Backspace below the root moves it one level up, a leaf at any depth runs
against the Target window once the mode is off, the key after it reaches the
program, a kitty shortcut ends the chord and then runs (a chord key or a key
that ends a chord wins where the two share a key, and the copy of kitty's
shortcuts is made once per build), the Target window losing focus
(`move_focus`, `os_window_focus`) or closing ends the chord at once with nothing
left hooked on it, and each missing kitty internal or unreadable chord key
pushes nothing. `test_launcher_popup.py` runs the Which-key popup's wait, open,
level changes and close against the same fake kitty; `test_popup_wait.py`,
`test_level.py` and `test_live_counts.py` cover the wait, the level message and
the numbered rows' counts. `test_leader_chord_kitten.py` drives the kitten as
kitty calls it, with a fake `kitty.options.utils`: each missing or changed mode
internal shows in kitty's error window and leaves the stack empty, and a kitty
shortcut's action reaches kitty unchanged. `test_mode_keys.py` runs
`mode_keys_driver.py` under kitty's own interpreter (`kitty +launch`, skipped
without kitty on `PATH`): kitty's real parser reads every key name of the whole
Chord spec as its own key, and each key's character typed on a US keyboard
(`H`, `/`, `?`, `|` as `shift+\` among them) hits it through kitty's real
matcher, never a copy of one of `kitty.conf`'s shortcuts; each of those copies
hands back its own action, and a multi-key one is walked by kitty itself.

The live tests, keys handed to kitty's key dispatch in a private kitty's
process, are `scripts/tests/float/test_live_leader_chord.py` and the Which-key
popup's text and emphasis modules beside it:
`WHICH_KEY_LIVE=1 bash scripts/tests/float/run.sh`. The `g s` recipe chord
stays with the Workspaces live suite:
`WORKSPACES_LIVE=1 bash scripts/tests/workspaces/run.sh`
(`test_live_which_key.py`).
