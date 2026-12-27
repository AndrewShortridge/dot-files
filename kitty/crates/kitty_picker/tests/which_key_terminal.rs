//! The real `kitty-which-key` on a pty, started as the float host starts it: its ready fd and level pipe inherited
//! and named in its environment. It draws the level it is sent, draws each level sent after it in its place (one
//! synchronized update, the box asked for and drawn at that size in it), and once the pipe ends it restores the
//! terminal and exits; the only user var it sets in all that is its box size request (a level it refuses is the one
//! deliberate other, its report to the launcher: `which_key::report::REPORT_VAR`). The pty plays the float host by
//! hand: it takes a size, and a resize signal, only where the test sets them. Every run of the box is printed in
//! its role's pen, the pen reset after it, before every clear and at the end. The only test in this
//! file: the fds it hands the binary are inheritable, so no other test may start a process meanwhile.

mod screen;

use std::fs::{File, OpenOptions};
use std::io::{self, Read as _};
use std::os::fd::AsRawFd as _;
use std::os::unix::fs::OpenOptionsExt as _;
use std::process::{Child, Command, ExitStatus};
use std::sync::mpsc::{self, Receiver};
use std::thread;
use std::time::{Duration, Instant};

use kitty_picker::ready::READY_ENV;
use rustix::io::{FdFlags, fcntl_setfd};
use rustix::process::{Pid, Signal, kill_process};
use rustix::pty::{OpenptFlags, grantpt, openpt, ptsname, unlockpt};
use rustix::termios::{LocalModes, Termios, Winsize, tcgetattr, tcsetwinsize};
use which_key::float::{AREA_ENV, BOX_VAR, Size, box_request};
use which_key::layout::{Frame, frame};
use which_key::level::{PIPE_ENV, parse_level};

use crate::screen::{BEGIN, END, Pen, Step, box_at_bottom_right};

/// A level with a header, a plain row and a group row.
const LEVEL: &str = r#"{"version":1,"title":"which-key","sections":[{"header":"Windows","rows":[{"key":"z","desc":"zoom","group":false},{"key":"g","desc":"go","group":true}]}]}"#;
/// A level below the root (the launcher's encoder wrote it), its box another size than `LEVEL`'s.
const NESTED: &str = include_str!("../../which_key/tests/fixtures/level-v1-nested.json");
const AREA: Size = Size { columns: 40, lines: 10 };
/// How long the binary may take for each step.
const DEADLINE: Duration = Duration::from_secs(10);
/// How long the binary must write nothing to count as having written nothing more: past its 150 ms wait for a resize.
const QUIET: Duration = Duration::from_millis(500);
/// How long the binary waits for the resize answering a box request before it draws at the size it has (`SETTLE`).
const SETTLE: Duration = Duration::from_millis(150);
/// Raw mode's local modes: off while the popup shows, as before once it exits.
const COOKED: LocalModes = LocalModes::ECHO.union(LocalModes::ICANON);

/// The pty's output as it arrives, read on a thread of its own (test-only: it ends with the test process).
struct Output {
  chunks: Receiver<Vec<u8>>,
  text: String,
}

impl Output {
  fn read(mut master: File) -> Self {
    let (sender, chunks) = mpsc::channel();
    thread::spawn(move || {
      let mut buffer = [0; 4096];
      // Ends when the pty or the test goes.
      while let Ok(read @ 1..) = master.read(&mut buffer) {
        if sender.send(buffer[..read].to_vec()).is_err() {
          return;
        }
      }
    });
    Self {
      chunks,
      text: String::new(),
    }
  }

  /// Whatever arrives within `QUIET`, appended to what was read: what arrived.
  fn quiet(&mut self) -> String {
    let deadline = Instant::now() + QUIET;
    let mut arrived = String::new();
    // Bounded by the deadline.
    while let Ok(chunk) = self
      .chunks
      .recv_timeout(deadline.saturating_duration_since(Instant::now()))
    {
      arrived.push_str(&String::from_utf8_lossy(&chunk));
    }
    self.text.push_str(&arrived);
    arrived
  }

  /// Everything read once `done` holds of it; panics naming `what` past the deadline.
  fn until(&mut self, what: &str, done: impl Fn(&str) -> bool) -> &str {
    let deadline = Instant::now() + DEADLINE;
    while !done(&self.text) {
      let left = deadline.saturating_duration_since(Instant::now());
      let chunk = self
        .chunks
        .recv_timeout(left)
        .unwrap_or_else(|_| panic!("never {what}: {:?}", self.text));
      self.text.push_str(&String::from_utf8_lossy(&chunk));
    }
    &self.text
  }
}

fn modes(termios: &Termios) -> String {
  format!(
    "{:?} {:?} {:?} {:?}",
    termios.input_modes, termios.output_modes, termios.control_modes, termios.local_modes
  )
}

/// `out` printed each run of `framed` in its role's pen and found the default pen at every other
/// sequence (cursor moves, clears, the update's end): the pen reset after every styled run; and reset right before
/// every clear.
fn assert_drawn_in_role_pens(out: &str, framed: &Frame) {
  let steps = screen::read(out);
  assert_eq!(
    screen::printed(&steps),
    screen::printed_in_pens(&framed.lines),
    "{out:?}"
  );
  assert_pen_reset(out);
}

/// Every sequence of `out` other than SGR found the default pen, and the pen was reset right before every clear.
fn assert_pen_reset(out: &str) {
  let styled: Vec<Step> = screen::read(out)
    .into_iter()
    .filter(|step| matches!(step, Step::Control(_, pen) if *pen != Pen::default()))
    .collect();
  assert_eq!(styled, [], "{out:?}");
  assert_eq!(
    out.matches("\x1b[2J").count(),
    out.matches("\x1b[0m\x1b[2J").count(),
    "{out:?}"
  );
}

/// `line` sent on the pipe `pipe_end`: what the binary wrote once `done` holds of it, panicking naming `what` past the
/// deadline.
fn after_sending(
  output: &mut Output,
  pipe_end: &mut impl io::Write,
  line: &str,
  what: &str,
  done: impl Fn(&str) -> bool,
) -> io::Result<String> {
  let mark = output.text.len();
  pipe_end.write_all(line.as_bytes())?;
  Ok(output.until(what, |text| done(&text[mark..]))[mark..].to_owned())
}

/// With `LEVEL` drawn on the pty `master` at its box's size `size`, the nested level and `LEVEL` again sent to the
/// binary `child` on `pipe_end`: each drawn in the place of the level before, in one synchronized update.
fn draws_each_later_level_in_its_place(
  output: &mut Output,
  pipe_end: &mut impl io::Write,
  master: &File,
  child: &Child,
  size: Size,
) -> io::Result<()> {
  let nested = parse_level(NESTED).expect("the nested level parses");
  let asked = frame(&nested, AREA, AREA);
  assert_ne!(asked.wanted, size);

  // A level of another box size: one write asks for its box and draws it at that size behind a second begin (kitty
  // ends the first as it resizes), with nothing of the level before. The pty keeps its size and sends no resize, as
  // a float host that cut the box to the overlay's size already: once its wait runs out it draws at the pty's size.
  let sent = Instant::now();
  let changed = after_sending(output, pipe_end, NESTED, "drew the level at the pty's size", |text| {
    text.matches(END).count() == 2
  })?;
  let waited = sent.elapsed();
  assert!(
    waited >= SETTLE,
    "drew at the pty's size before its wait for a resize ran out"
  );
  // QUIET bounds it: every "nothing more" check below waits QUIET, so a longer wait would hide a late redraw.
  assert!(waited < QUIET, "drew at the pty's size only after {waited:?}");
  let fallback = box_at_bottom_right(&frame(&nested, AREA, size), size);
  let request = box_request(asked.wanted);
  let at_asked = box_at_bottom_right(&asked, asked.wanted);
  assert_eq!(
    screen::plain(&changed),
    format!("{BEGIN}\x1b[2J{request}{BEGIN}{at_asked}{BEGIN}\x1b[2J{fallback}")
  );
  assert!(!changed.contains("zoom"), "{changed:?}");
  let (asking, fallen_back) = changed.split_at(changed.find(END).expect("the asking update ends") + END.len());
  assert_drawn_in_role_pens(asking, &asked);
  assert_drawn_in_role_pens(fallen_back, &frame(&nested, AREA, size));

  // Back to the first level, whose box is the pty's size: one update, asking for it and drawing it at once.
  let back = after_sending(
    output,
    pipe_end,
    &format!("{LEVEL}\n"),
    "drew the first level again",
    |text| text.ends_with(END),
  )?;
  assert_eq!(back.matches(BEGIN).count(), 1, "{back:?}");
  assert!(back.contains(&box_request(size)), "{back:?}");
  assert!(screen::plain(&back).contains("│ z   →  zoom"), "{back:?}");

  // The nested level again, the pty then resized to its box as the float host resizes it: the resize answering the
  // request draws nothing more, the box already drawn at that size.
  after_sending(output, pipe_end, NESTED, "asked for the nested box again", |text| {
    text.ends_with(END)
  })?;
  tcsetwinsize(master, winsize(asked.wanted))?;
  kill_process(Pid::from_child(child), Signal::WINCH)?;
  assert_eq!(output.quiet(), "", "the resize answering the request drew again");
  Ok(())
}

/// With the nested level drawn on the pty `master` at its box's size, `LEVEL` (its box `size`) and the nested level
/// sent to the binary `child` on `pipe_end` before the float host answers the first request, as two level changes in
/// one turn of kitty's main loop reach it: the second is drawn against the box asked for first, not the pty's stale
/// size, and the resizes answering both requests draw nothing.
fn draws_two_level_changes_in_one_turn_only_against_the_box_last_asked(
  output: &mut Output,
  pipe_end: &mut impl io::Write,
  master: &File,
  child: &Child,
  size: Size,
) -> io::Result<()> {
  let nested = frame(&parse_level(NESTED).expect("the nested level parses"), AREA, AREA);
  after_sending(
    output,
    pipe_end,
    &format!("{LEVEL}\n"),
    "asked for the first level's box",
    |text| text.ends_with(END),
  )?;
  // The pty still has the nested box's size: a level drawn at it would end the update before kitty resizes again.
  let second = after_sending(output, pipe_end, NESTED, "drew the nested level again", |text| {
    text.ends_with(END)
  })?;
  assert_eq!(
    screen::plain(&second),
    format!(
      "{BEGIN}\x1b[2J{}{BEGIN}{}",
      box_request(nested.wanted),
      box_at_bottom_right(&nested, nested.wanted)
    )
  );
  // kitty answers both requests in turn: first the stale one, a size the overlay passes through, then the last.
  for answer in [size, nested.wanted] {
    tcsetwinsize(master, winsize(answer))?;
    kill_process(Pid::from_child(child), Signal::WINCH)?;
    thread::sleep(Duration::from_millis(20)); // read apart, well within the binary's wait
  }
  assert_eq!(output.quiet(), "", "a resize on the way to the box last asked drew");
  Ok(())
}

fn winsize(size: Size) -> Winsize {
  Winsize {
    ws_row: size.lines,
    ws_col: size.columns,
    ws_xpixel: 0,
    ws_ypixel: 0,
  }
}

/// Every frame in `restored` ended its own update, and the exit restored the terminal writing no second end, which
/// kitty would log as a `Pending mode change`.
fn assert_restored_with_no_second_end(restored: &str) {
  assert!(restored.ends_with(&format!("{END}\x1b[0m\x1b[?25h")), "{restored:?}");
  assert!(!restored.contains(&format!("{END}{END}")), "{restored:?}");
}

fn exited(child: &mut Child) -> ExitStatus {
  let deadline = Instant::now() + DEADLINE;
  loop {
    if let Some(status) = child.try_wait().expect("the binary can be waited for") {
      return status;
    }
    assert!(Instant::now() < deadline, "kitty-which-key never exited");
    thread::sleep(Duration::from_millis(10));
  }
}

#[test]
fn draws_the_level_sent_and_each_later_level_in_one_update_then_restores_the_terminal_and_exits_once_the_pipe_ends()
-> io::Result<()> {
  let size = frame(&parse_level(LEVEL).expect("the level parses"), AREA, AREA).wanted;
  let master = openpt(OpenptFlags::RDWR | OpenptFlags::NOCTTY | OpenptFlags::CLOEXEC)?;
  grantpt(&master)?;
  unlockpt(&master)?;
  // The pty is the box's size already, as the float host makes it: the binary draws at once.
  tcsetwinsize(&master, winsize(size))?;
  let name = ptsname(&master, Vec::new())?;
  let slave = OpenOptions::new()
    .read(true)
    .write(true)
    .custom_flags(rustix::fs::OFlags::NOCTTY.bits().cast_signed())
    .open(name.to_str().expect("a UTF-8 pty name"))?;
  let before = tcgetattr(&slave)?;
  assert!(before.local_modes.contains(COOKED));

  let (ready, ready_end) = io::pipe()?;
  let (pipe, mut pipe_end) = io::pipe()?;
  fcntl_setfd(&ready, FdFlags::empty())?;
  fcntl_setfd(&pipe, FdFlags::empty())?;
  let mut child = Command::new(env!("CARGO_BIN_EXE_kitty-which-key"))
    .stdin(slave.try_clone()?)
    .stdout(slave.try_clone()?)
    .stderr(slave.try_clone()?)
    .env(READY_ENV, ready.as_raw_fd().to_string())
    .env(PIPE_ENV, pipe.as_raw_fd().to_string())
    .env(AREA_ENV, format!("{}x{}", AREA.columns, AREA.lines))
    .spawn()?;
  drop((ready, pipe));
  let master = File::from(master);
  let mut output = Output::read(master.try_clone()?);

  drop(ready_end); // kitty has laid the overlay out
  let drawn = after_sending(
    &mut output,
    &mut pipe_end,
    &format!("{LEVEL}\n"),
    "drew the level",
    |text| screen::plain(text).contains("│ z   →  zoom") && text.ends_with(END),
  )?;
  assert!(drawn.contains(&box_request(size)), "{drawn:?}");
  assert!(screen::plain(&drawn).contains("╭─ which-key "), "{drawn:?}");
  assert_drawn_in_role_pens(
    &drawn,
    &frame(&parse_level(LEVEL).expect("the level parses"), AREA, size),
  );
  assert!(!tcgetattr(&slave)?.local_modes.intersects(COOKED), "not in raw mode");
  draws_each_later_level_in_its_place(&mut output, &mut pipe_end, &master, &child, size)?;
  draws_two_level_changes_in_one_turn_only_against_the_box_last_asked(
    &mut output,
    &mut pipe_end,
    &master,
    &child,
    size,
  )?;

  drop(pipe_end); // the chord ended
  assert!(exited(&mut child).success());
  let restored = output.until("showed the cursor", |text| text.ends_with("\x1b[?25h"));
  assert_restored_with_no_second_end(restored);
  // Nothing styled is left: every sequence, the last ones at exit too, found the default pen.
  assert_pen_reset(restored);
  // For a level it reads the box size is its only user var, nothing else. A refused level's
  // report is the one deliberate other (`REPORT_VAR`), set on no good level.
  let user_vars: Vec<&str> = restored
    .split("\x1b]1337;SetUserVar=")
    .skip(1)
    .map(|set| set.split_once('=').map_or(set, |(name, _value)| name))
    .collect();
  assert!(!user_vars.is_empty(), "{restored:?}");
  assert!(user_vars.iter().all(|name| *name == BOX_VAR), "{user_vars:?}");
  assert_eq!(modes(&tcgetattr(&slave)?), modes(&before));
  Ok(())
}
