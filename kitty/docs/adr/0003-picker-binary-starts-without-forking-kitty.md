# The Picker's binary starts without forking kitty

kitty 0.51.1 starts every window's program by forking its whole process: `Child.fork` calls the C `fast_data_types.spawn`, whose child waits for kitty's "ready" and then execs, and kitty moves the child into a systemd scope before it lays the window out. In a private kitty of about 170 MB that cost 15-25 ms per open (fork to the program's first output 18 ms, the scope call 1.5-4.5 ms), so the 16 ms from key press to first frame was missed before the binary ran a line. Around the one launch of a Picker's overlay, the launcher now swaps kitty's `fast_data_types.spawn` for `os.posix_spawn` (`setsid`, the pty opened as the controlling terminal, kitty's handled signals reset) and runs kitty's scope call 50 ms later, off the first frame's path; both are kitty's own again when the launch returns or raises (`scripts/kitty_float/spawn.py`). The binary then starts before kitty has sized its overlay, so it gets one more fd, named in `KITTY_FLOAT_READY_FD`, and reads it to end-of-file before it reads its size; the write end closes once the float host has installed the box. Measured on the first open after a traced kitty starts: the handler's start to the first frame 5.0-5.7 ms, where kitty's fork made it 17-27 ms; the remote-control request to the first frame 7.1-8.2 ms.

The cost is a dependence on a kitty internal: the 14-argument call shape of `fast_data_types.spawn` and the module-level lookups of it and `systemd_move_pid_into_new_scope` in `Child.fork`. A changed shape raises `KittyInternalsMissing` naming it, as the float host does for every internal it relies on. Not copied from kitty's child: its `chdir` to the window's cwd (`posix_spawn` cannot; the binary uses absolute paths), stdin data and `pass_fds` (a Picker's launch has neither), and `forward_stdio`.

## Considered Options

- **kitty's fork, as it is:** misses the 16 ms budget by itself.
- **Resident overlay that is shown and hidden** (rejected in ADR-0001): kitty cannot hide an overlay window.
- **A pre-started binary waiting for the next open:** still needs a window per open, which is the fork this avoids.
