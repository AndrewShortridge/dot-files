# Unified Session Restore System

**Status:** ready-for-agent

## Problem Statement

Users have two keybinds for session management:
- `ctrl+space>s` (session-picker): Spawns a new kitty process with the session
- `ctrl+space>o` (project-loader): Loads session into the existing kitty instance

These two paths behave inconsistently:
1. **Focus not working**: When loading a session into the current instance, the active tab/split focus is not restored (the session file contains `focus_matching_window` directives that are ignored)
2. **Scrollback errors/missing**: The project-loader has no scrollback handling, while the spawn path naturally preserves terminal output
3. **Code duplication**: Both paths implement similar functionality but in different languages (bash vs direct kitty invocation)

## Solution

Create a unified Rust binary (`ksession restore`) with two modes:
1. **Spawn-new mode** (`ksession restore <name>`): Uses existing `.conf` directly (fastest path)
2. **Into-current mode** (`ksession restore --into-current <name>`): Parses `.conf`, executes via `kitty @` APIs, handles focus and scrollback

The system is designed for modularity and performance:
- Both entry points share the same restore logic
- Parallel window creation within tabs
- Native scrollback replay via tiny injector binary

## User Stories

1. As a user, I want to restore a session into the current kitty instance with `ctrl+space>o`, so that I can continue working without spawning a new window
2. As a user, I want my active tab and split focus to be restored when loading a session, so that I'm immediately in the right place
3. As a user, I want my terminal scrollback (shell, nvim, raw) to be visible when restoring a session, so that I can reference prior output
4. As a user, I want both keybinds (`ctrl+space>s` and `ctrl+space>o`) to behave consistently, so that I can trust the restore behavior
5. As a developer, I want the restore logic in one place, so that changes (like parallelization) benefit both entry points
6. As a user, I want the fastest possible restore time, so that session switching feels snappy
7. As a user, I want clear error messages when something goes wrong, so that I can troubleshoot issues
8. As a user, I want old tabs to be closed when loading into current instance, so that only the restored session tabs remain

## Implementation Decisions

### CLI Interface

```
ksession restore <name>                  # spawn new kitty (current behavior)
ksession restore --into-current <name>   # load into existing instance
ksession restore --help                  # show usage
```

### Module Architecture

**New modules to build:**

1. **conf_parser** - Rust parser for kitty `.conf` files
   - Parses directives: `new_tab`, `cd`, `layout`, `launch`, `focus_matching_window`, `focus_tab`
   - Extracts `--var ksession_idx=N` and `--var ksession_win=N` from launch lines
   - Emits structured representation: Tab → Windows with metadata

2. **scrollback_injector** - Tiny binary for scrollback replay
   - Reads `$SCROLLBACK_FILE` env var
   - Outputs scrollback content to stdout
   - Exec's remaining arguments
   - Built alongside main binary

3. **restore_executor** - Orchestrates session restore
   - Determines mode: spawn-new vs into-current
   - For spawn-new: passes `.conf` to `kitty --detach --session`
   - For into-current: uses `kitty @` APIs with parallel execution

4. **focus_tracker** - Tracks and applies focus
   - Maintains `ksession_idx` → `kitty_window_id` mapping
   - Applies `focus_matching_window` after concurrent launches complete
   - Applies `focus_tab` for tab-level focus

### Into-Current Execution Flow

1. Validate session exists in sessions dir
2. Verify running within kitty (check `KITTY_WINDOW_ID`)
3. Query current instance state via `kitty @ ls`
4. Identify current OS window and tab
5. Collect tab IDs to close (all except current tab)
6. Parse `.conf` file via conf_parser
7. For each tab in session:
   a. Launch all windows in parallel using KittyPool
   b. Track ksession_idx → window_id mapping
   c. Apply layout after parallel launches complete
   d. Apply focus_matching_window if present
8. Close old tabs
9. Handle errors gracefully with warnings

### Scrollback Handling

- Uses env var approach: `--env SCROLLBACK_FILE=/path/to/scrollback.ansi`
- Injector binary reads file and cats to stdout before exec
- Path reconstruction: `$SESSIONS_DIR/<name>.state/scrollback/win-<id>.ansi`
- Works uniformly for shell, nvim, raw programs
- Tmux handled by its own restore.sh (existing mechanism)

### Parallel Execution Design

- **Within-tab parallelism**: All windows in a tab launch concurrently using existing KittyPool
- **Tab-by-tab sequential**: Tabs created sequentially (kitty limitation)
- **Focus after completion**: Focus directives applied after all parallel launches in a tab finish

### Error Handling

1. **Session not found**: Error "Session '<name>' not found in $SESSIONS_DIR", exit non-zero
2. **Not in kitty**: Error "Must be run from within a kitty instance for --into-current", exit non-zero
3. **Partial failure**: Warn about failures, exit with partial success code, restore what possible

### Performance Decisions

- Spawn-new: Use existing `.conf` directly (zero reconstruction overhead)
- Into-current: Parse `.conf` once, execute with parallel `kitty @` calls
- Scrollback: Disk read + pipe to terminal (minimal overhead)
- No shell escaping issues via env var approach

### Key Behaviors

- When using `--into-current`, close all existing tabs except the picker tab
- Use existing `.conf` for spawn-new (fastest path)
- Parse `.conf` in Rust for into-current (not bash)
- Both modes benefit from parallel execution improvements

## Testing Decisions

**Good test characteristics:**
- Test external behavior only (CLI flags, final state, not internal parsing)
- Use fixtures for `.conf` files and session state
- Test error paths (missing session, invalid mode)

**Modules to test:**
1. **conf_parser**: Parse valid .conf, handle edge cases (malformed directives, missing vars)
2. **scrollback_injector**: File exists/not exists, correct output, exec works
3. **restore_executor**: Integration tests with fixtures

**Prior art:**
- Existing tests in `ksession-rs/src/session/` for save logic
- manifest parsing tests as reference for conf parsing tests

## Out of Scope

- Modifying save behavior (only restore is being unified)
- Shell history replay (ADR 0007 describes this separately)
- Tmux scrollback (handled by tmux restore.sh)
- Scroll position restoration (always starts at bottom - ADR 0007)

## Further Notes

This PRD replaces the current bash-based `project-loader.sh` with Rust implementation. The goal is eventual removal of all bash components for session management.

The unified system ensures:
- Consistent behavior between spawn-new and into-current modes
- Performance through parallel execution
- Reliability through comprehensive error handling
- Maintainability through shared code
