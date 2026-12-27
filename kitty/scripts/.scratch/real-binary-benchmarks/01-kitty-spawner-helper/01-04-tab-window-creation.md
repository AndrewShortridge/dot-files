# Issue: Tab/window creation via RC socket

**Triage: ready-for-agent**

## Parent

[01-kitty-spawner-helper.md](../01-kitty-spawner-helper.md)

## What to build

Add methods to the spawner handle to programmatically create tabs and windows via Kitty's RC socket.

**Behavior:**
- Reuse existing `KittyRpc` client from `src/kitty/rpc.rs` 
- `create_tab()` - creates a new tab with optional title
- `create_window()` - creates a new window in a tab
- Wait for RC socket to be ready before returning from spawner

**API sketch:**
```rust
pub struct KittySpawner {
    // ... existing fields
}

impl KittySpawner {
    pub fn create_tab(&mut self, title: Option<&str>) -> Result<TabId, KError>;
    pub fn create_window(&mut self, tab: TabId, layout: &str) -> Result<WindowId, KError>;
}
```

## Acceptance criteria

- [ ] Can create a new tab
- [ ] Can create a window in a specific tab
- [ ] Uses existing KittyRpc client (no new RPC implementation)
- [ ] Methods return errors cleanly if RC communication fails

## Blocked by

- [01-02-basic-spawner](./01-02-basic-spawner.md)
