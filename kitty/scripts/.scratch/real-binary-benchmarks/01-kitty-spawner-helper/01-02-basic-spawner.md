# Issue: Basic Kitty process spawner with socket readiness

**Triage: ready-for-agent**

## Parent

[01-kitty-spawner-helper.md](../01-kitty-spawner-helper.md)

## What to build

Create the core spawner that launches a real Kitty process with controlled arguments and waits for the RC socket to become ready.

**Behavior:**
- Spawn Kitty with `--start-as-hidden --config NONE --listen-on unix:<temp_path>`
- Wait for the RC socket file to appear (polling with backoff)
- Return a handle that can be used for RC communication and cleanup
- Support custom instance-group for test isolation

**Implementation note:** Model after the spawning logic in `tests/real_kitty_roundtrip.rs` lines 73-120, but extract into a reusable helper.

## Acceptance criteria

- [ ] Kitty process spawns with nearly-headless config
- [ ] RC socket appears within configurable timeout
- [ ] Spawner returns a handle with socket path information
- [ ] Process is isolated via instance-group

## Blocked by

- [01-01-availability-detection](./01-01-availability-detection.md)
