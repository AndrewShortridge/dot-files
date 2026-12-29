---
status: accepted
---

# A closing float hands its window back at once

Pickers and the Which-key popup are kitty `--type=overlay` windows floated by `scripts/kitty_float`. kitty removes a window it marked for close only on a later tick of its main thread: `Boss.mark_window_for_close` only flags the child, the I/O thread hangs up its pty, and `Boss.on_child_death` removes the window afterwards (issue 34 measured 2.4-3.6 ms warm on an idle machine, up to 94-206 ms on the first press after kitty starts with every CPU busy). Until then the overlay is still kitty's active window, so an action run then acts on the overlay (issue 15), and a key typed then goes to the overlay's closing pty and is lost (issue 34). So whatever closes a float first undoes the float's patches, then moves the window under it back to the top of its window group, as `launch --keep-focus` does, all in one call. Only then does it mark the overlay for close and run any pending action, straight away. The patches go first: moved while they are still on, the window takes its layout visibility through them and stays undrawn until kitty removes the overlay. kitty removes the now hidden overlay later without moving focus. This applies to everything that runs an action after a float closes (a Leader chord leaf, Esc, a root shortcut or a failure with the popup showing, and a Picker running its result), to a Picker that gives way to the Leader chord at the press, to a Picker that gives way to another float opening in its tab (the switch), the new float opening over the handed-back window in the same call, and to a Picker closed by its own key (the toggle).

What it relies on in kitty 0.51.1:

- A window group's active window and the window it draws are the same one, the last in its list (`WindowGroup.active_window_id`, `WindowList.iter_windows_with_visibility`, `kitty/window_list.py`).
- `Boss.set_active_window(window, for_keep_focus=...)` reaches `Tab.set_active_window`, which moves the window to the end of its group's list (`WindowGroup.move_window_to_top_of_group`). This is only a list reorder, and the focus changes fire in the same call (`kitty/tabs.py`, `kitty/window_list.py`).
- `Boss.on_child_death` removes a window with focus change events suppressed, and fires a focus change only when the active window changed (`kitty/boss.py`). Removing an overlay that is no longer the top of its group changes nothing.

These are internals. If their shape changes, `KittyInternalsMissing` is raised naming the missing piece, as it is for every other internal the float host relies on.

Accepted 2026-12-29 (which-key zero wait, issue 07). Issue 01's live probe (`scripts/tests/float/test_live_demoted_float.py`: `DemotionTest`, `ActionInTheDemotingCallTest`, `FirstFrameTest`) showed the Target window active and drawn, and receiving the next key, in the call that closes the float, the later removal moving no focus, and no stale frame of the overlay in the first frame kitty draws after the demotion; what the compositor shows after kitty swaps that buffer cannot be seen from kitty. The bench then measured a leaf pressed with the popup showing (the table in the PRD's Further Notes, `.scratch/archive/which-key-zero-wait/PRD.md`): its action ran inside its key's own dispatch in 30 of 30 rounds, a median 2.55 ms after the key (p10 1.46, p90 3.05), against 5.09 ms (p10 3.51, p90 6.79) and 0 of 30 rounds on 617a19e, which ran it once kitty had removed the overlay. It ran inside its key in 30 of 30 rounds, below 617a19e's median, in each of the three repeats and of the five sessions before issue 07's fix to the Leader chord kitten as well. The hand-back now runs inside that key, so kitty's main thread spends a median 2.85 ms on it, against 1.80 ms.

## Considered Options

- **Run the action once kitty has removed the overlay** (`RunAfterClose`, as built). Every action waits 2.4-206 ms plus one more tick, and keys typed in that gap are lost.
- **Hold the keys typed in the gap and replay them afterwards**, by wrapping `Boss.dispatch_possible_special_key` and `Boss.on_shortcut_key_release` and replaying with `inject_key`. No key is lost, but the action still waits for the removal. IME commits and mouse clicks are not covered, and the hold needs a deadline and a cap.
- **Remove the overlay synchronously** (`Tab.remove_window`, `Window.destroy`). Unsupported: the I/O thread still polls the child's pty, so kitty's C table of children would go out of sync with its windows.
- **Keep the overlay drawn while the Target window takes the keys.** Impossible: a group draws and focuses the same window.

## Consequences

- A float counts as gone once its patches are undone (`FLOAT_MARK` is off the tab), not once its window has left kitty's window map. The overlay stays in the map for a few milliseconds after the float is released, so a test that counts windows sees it.
- The demotion's own focus change must reach no focus-loss hook: the Leader chord takes its hook off the popup before closing it, and builds the Target window's hook only after a Picker has given way.
- A Picker that gives way at the press is released at the press, so the popup can open on the next tick and no key typed after the chord is lost. This fixes issue 34.
- The tests that pin "runs only after kitty removed the overlay" (`RunAfterCloseTest`, `LeafAfterCloseTest`, `ShortcutAfterCloseTest`) instead pin that the action runs at once against the active Target window.
