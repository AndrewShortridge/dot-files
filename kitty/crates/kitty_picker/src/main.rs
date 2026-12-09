//! `kitty-picker [--trace=<ns>] <row-file>`: the Picker in a kitty overlay the launcher has already sized and placed.
//!
//! Reads the row file, then draws the `picker` library's lines on every key until a row is run (the reply goes to
//! kitty as a user var, `picker::protocol::Reply::osc`) or the Picker is closed (Esc, focus loss: no reply). Each
//! row deleted on the way (`ctrl+d` twice, when the row file says its Picker source deletes) is sent as a delete
//! reply at once, the Picker staying open until no row is left. A row file it cannot use is answered with an error
//! reply, which the launcher shows in kitty's error window.
//!
//! The kitty keyboard protocol's disambiguate mode is required: without it Ctrl+j is the same byte as Enter. The
//! mouse is reported as presses and releases in SGR form, motion left out: a click runs its row on the release, so
//! no stray release reaches the Target window's program once the overlay has closed.
//!
//! Colours are the Picker's look, which the launcher sets for this overlay alone (`launch --color`,
//! `pickers/theme.py`): the default foreground and background, and the palette slots in `picker::protocol`. The
//! name in the top edge, the prompt and the query are bold.
//!
//! `--trace=<ns>` (the launcher passes it while `KITTY_PICKER_TRACE=1`, with its `CLOCK_MONOTONIC` stamp of asking
//! kitty for the overlay) stamps the same clock at the start, at the first frame and around each event that
//! redraws, sends stderr to the trace log the row file names, and appends the open's line there on exit
//! (`picker::trace`). Without it no clock is read.
//!
//! When [`READY_ENV`] names an fd (the float host started the binary without forking kitty, before kitty laid the
//! overlay out: `kitty_float/spawn.py`), the binary reads that fd to end-of-file before it touches the terminal:
//! kitty has then sized the overlay as the box, so the first frame is drawn at the box's size.

use std::ffi::OsString;
use std::fmt;
use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::os::unix::fs::OpenOptionsExt as _;
use std::process::ExitCode;

use crossterm::cursor::{Hide, MoveTo, Show};
use crossterm::event::{
  self, DisableFocusChange, EnableFocusChange, Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers,
  KeyboardEnhancementFlags, MouseButton, MouseEvent, MouseEventKind, PopKeyboardEnhancementFlags,
  PushKeyboardEnhancementFlags,
};
use crossterm::style::{Attribute, Color, Print, ResetColor, SetAttribute, SetBackgroundColor, SetForegroundColor};
use crossterm::terminal::{self, Clear, ClearType};
use crossterm::{Command, execute, queue};
use picker::layout::{Ink, Labels, Style, frame, row_slots, slot_at};
use picker::protocol::{
  ACCENT_SLOT, BORDER_SLOT, MATCH_SLOT, MUTED_SLOT, READY_ENV, Reply, RowFile, SELECTED_SLOT, parse_row_file,
};
use picker::state::{Key, Outcome, State};
use picker::trace::{End, Recorder};
use rustix::time::{ClockId, clock_gettime};

fn main() -> ExitCode {
  let Some((launched, path)) = arguments(std::env::args().skip(1)) else {
    eprintln!("usage: kitty-picker [--trace=<ns>] <row-file>");
    return ExitCode::from(2);
  };
  // When the launcher asked kitty for the overlay, and when this started, while traced.
  let started = launched.map(|launched| (launched, now()));
  let mut row_file = match read_row_file(&path) {
    Ok(row_file) => row_file,
    Err(message) => return reply_error(&message),
  };
  let mut tracer = match Tracer::start(started, &mut row_file) {
    Ok(tracer) => tracer,
    Err(message) => return reply_error(&message),
  };
  match wait_for_kitty(std::env::var_os(READY_ENV)) {
    Ok(true) => tracer.stamp(Recorder::waited),
    Ok(false) => {}
    Err(message) => {
      tracer.finish(End::Failed);
      return reply_error(&message);
    }
  }
  let (code, end) = match run(row_file, &mut tracer) {
    Ok(Some(reply)) => (send(&reply), End::Run),
    Ok(None) => (ExitCode::SUCCESS, End::Close),
    Err(error) => (
      reply_error(&format!("kitty-picker: terminal failed: {error}")),
      End::Failed,
    ),
  };
  tracer.finish(end);
  code
}

/// The launcher's stamp of asking kitty for the overlay while traced, and the row file's path:
/// `[--trace=<ns>] <row-file>`; None for anything else.
fn arguments(mut args: impl Iterator<Item = String>) -> Option<(Option<u64>, String)> {
  match (args.next(), args.next(), args.next()) {
    (Some(path), None, None) => Some((None, path)),
    (Some(flag), Some(path), None) => {
      let launched = flag.strip_prefix("--trace=")?.parse().ok()?;
      Some((Some(launched), path))
    }
    _ => None,
  }
}

fn read_row_file(path: &str) -> Result<RowFile, String> {
  let text = std::fs::read_to_string(path).map_err(|error| format!("kitty-picker cannot read {path}: {error}"))?;
  parse_row_file(&text).map_err(|error| error.to_string())
}

/// Wait until the fd `ready` names reaches end-of-file: kitty has sized the overlay as the box. Whether there was
/// one to wait on; an error names an fd that cannot be read.
fn wait_for_kitty(ready: Option<OsString>) -> Result<bool, String> {
  let Some(ready) = ready else {
    return Ok(false);
  };
  let fd: u32 = ready
    .to_str()
    .and_then(|fd| fd.parse().ok())
    .ok_or_else(|| format!("kitty-picker: {READY_ENV} is not an fd: {}", ready.display()))?;
  // `/dev/fd/<n>` opens the same pipe again: no unsafe adoption of a raw fd.
  File::open(format!("/dev/fd/{fd}"))
    .and_then(|mut pipe| io::copy(&mut pipe, &mut io::sink()))
    .map(|_| true)
    .map_err(|error| format!("kitty-picker cannot wait for kitty on fd {fd}: {error}"))
}

fn reply_error(message: &str) -> ExitCode {
  send(&Reply::Error {
    message: message.to_owned(),
  });
  ExitCode::FAILURE
}

fn send(reply: &Reply) -> ExitCode {
  match write_reply(&mut io::stdout().lock(), reply) {
    Ok(()) => ExitCode::SUCCESS,
    Err(error) => {
      eprintln!("kitty-picker: cannot reply: {error}");
      ExitCode::FAILURE
    }
  }
}

fn write_reply(out: &mut impl Write, reply: &Reply) -> io::Result<()> {
  out.write_all(reply.osc().as_bytes())?;
  out.flush()
}

/// Show the Picker until it is closed, sending a delete reply for each row deleted; the reply to send, if a row was
/// run. The terminal is restored first.
fn run(row_file: RowFile, tracer: &mut Tracer) -> io::Result<Option<Reply>> {
  let _terminal = Terminal::enter()?;
  let (width, height) = terminal::size()?;
  let mut screen = Screen {
    title: row_file.title,
    placeholder: row_file.placeholder,
    width,
    height,
  };
  let mut state = State::new(row_file.rows, screen.rows()).deleting(row_file.deletes);
  let mut out = io::stdout().lock();
  screen.draw(&mut out, &state, true)?;
  tracer.stamp(Recorder::first_frame);
  // The slot the left button went down on, if it is still down there.
  let mut pressed = None;
  loop {
    let event = event::read()?;
    tracer.stamp(Recorder::event);
    let outcome = match event {
      Event::Key(key_event) => key(key_event).map_or(Outcome::Nothing, |key| state.apply(key)),
      Event::Mouse(mouse_event) => {
        mouse(mouse_event, usize::from(screen.height), &mut pressed).map_or(Outcome::Nothing, |key| state.apply(key))
      }
      Event::FocusLost => state.apply(Key::FocusLost),
      Event::Resize(width, height) => {
        // The overlay may start at its pane's size and get the box's a moment later.
        screen.resize(width, height);
        state.resize(screen.rows());
        screen.draw(&mut out, &state, true)?;
        Outcome::Nothing
      }
      _ => Outcome::Nothing,
    };
    match outcome {
      Outcome::Redraw => {
        screen.draw(&mut out, &state, false)?;
        tracer.stamp(Recorder::frame);
      }
      Outcome::Run(row) => return Ok(Some(Reply::Run { row })),
      Outcome::Close => return Ok(None),
      Outcome::Delete { row, close } => {
        write_reply(&mut out, &Reply::Delete { row })?;
        if close {
          return Ok(None);
        }
        screen.draw(&mut out, &state, false)?;
        tracer.stamp(Recorder::frame);
      }
      Outcome::Nothing => {}
    }
  }
}

/// Now on `CLOCK_MONOTONIC`, in nanoseconds: the clock the launcher stamps on (Python's `time.monotonic_ns`).
fn now() -> u64 {
  let time = clock_gettime(ClockId::Monotonic);
  // CLOCK_MONOTONIC counts up from boot: never negative, and its nanoseconds are below a second.
  let seconds = u64::try_from(time.tv_sec).unwrap_or_default();
  let nanoseconds = u64::try_from(time.tv_nsec).unwrap_or_default();
  seconds * 1_000_000_000 + nanoseconds
}

/// The open's trace, while traced: its stamps, and the trace log the line goes to. Untraced, every call does
/// nothing and reads no clock.
struct Tracer(Option<(Recorder, File)>);

impl Tracer {
  /// The trace of this open: on when the binary was asked to trace, `started` holding the launcher's stamp of
  /// asking kitty for the overlay and the binary's own start, and `row_file` carries the launcher's other stamps
  /// (taken out of it). Once on, stderr goes to the trace log.
  fn start(started: Option<(u64, u64)>, row_file: &mut RowFile) -> Result<Self, String> {
    let (Some((launched, exec)), Some(stamps)) = (started, row_file.trace.take()) else {
      return Ok(Self(None));
    };
    let recorder = Recorder::new(stamps, launched, exec, &row_file.title, row_file.rows.len());
    let log = OpenOptions::new()
      .append(true)
      .create(true)
      .mode(0o600)
      .open(recorder.log())
      .and_then(|log| rustix::stdio::dup2_stderr(&log).map(|()| log).map_err(io::Error::from))
      .map_err(|error| format!("kitty-picker cannot trace to {}: {error}", recorder.log()))?;
    Ok(Self(Some((recorder, log))))
  }

  /// Stamp `mark` now, while traced; untraced, no clock is read.
  fn stamp(&mut self, mark: fn(&mut Recorder, u64)) {
    if let Some((recorder, _)) = &mut self.0 {
      mark(recorder, now());
    }
  }

  /// Append the open's line, the open having ended with `end`, in one write: lines of opens that overlap stay
  /// whole.
  fn finish(self, end: End) {
    if let Some((recorder, mut log)) = self.0
      && let Err(error) = log.write_all(recorder.line(end).as_bytes())
    {
      eprintln!("kitty-picker: cannot append to the trace log: {error}");
    }
  }
}

/// The Picker's key for a key press; None for releases and keys the Picker ignores.
fn key(event: KeyEvent) -> Option<Key> {
  if event.kind == KeyEventKind::Release {
    return None;
  }
  let control = event.modifiers.contains(KeyModifiers::CONTROL);
  let other = event
    .modifiers
    .intersects(!(KeyModifiers::CONTROL | KeyModifiers::SHIFT));
  match (event.code, control, other) {
    (KeyCode::Esc, false, false) | (KeyCode::Char('c'), true, false) => Some(Key::Esc),
    (KeyCode::Enter, false, false) => Some(Key::Enter),
    (KeyCode::Backspace, false, false) => Some(Key::Backspace),
    (KeyCode::Char('w'), true, false) => Some(Key::DeleteWord),
    (KeyCode::Char('u'), true, false) => Some(Key::ClearQuery),
    (KeyCode::Up, false, false) | (KeyCode::Char('k' | 'p'), true, false) => Some(Key::Up),
    (KeyCode::Down, false, false) | (KeyCode::Char('j' | 'n'), true, false) => Some(Key::Down),
    (KeyCode::PageUp, false, false) => Some(Key::PageUp),
    (KeyCode::PageDown, false, false) => Some(Key::PageDown),
    (KeyCode::Char('d'), true, false) => Some(Key::Delete),
    (KeyCode::Char(character), false, false) => Some(Key::Char(character)),
    _ => None,
  }
}

/// The Picker's key for a mouse event in a box `height` lines tall: the wheel scrolls, and a left click (the
/// button going down and up again on one row) runs that row. `pressed` keeps the row slot of a press until its
/// release.
fn mouse(event: MouseEvent, height: usize, pressed: &mut Option<usize>) -> Option<Key> {
  match event.kind {
    MouseEventKind::ScrollUp => Some(Key::ScrollUp),
    MouseEventKind::ScrollDown => Some(Key::ScrollDown),
    MouseEventKind::Down(MouseButton::Left) => {
      *pressed = slot_at(usize::from(event.row), height);
      None
    }
    MouseEventKind::Up(MouseButton::Left) => {
      let slot = pressed.take()?;
      (slot_at(usize::from(event.row), height) == Some(slot)).then_some(Key::Click(slot))
    }
    _ => None,
  }
}

/// The terminal's size in cells, as crossterm reports it, and the Picker's words: what drawing needs beyond the state.
struct Screen {
  title: String,
  placeholder: String,
  width: u16,
  height: u16,
}

impl Screen {
  fn resize(&mut self, width: u16, height: u16) {
    self.width = width;
    self.height = height;
  }

  /// How many rows fit under the input line.
  fn rows(&self) -> usize {
    row_slots(usize::from(self.height))
  }

  /// Draw the box, each line over the last one; `clear` first after a resize.
  fn draw(&self, out: &mut impl Write, state: &State, clear: bool) -> io::Result<()> {
    let labels = Labels {
      title: &self.title,
      placeholder: &self.placeholder,
    };
    let frame = frame(state, &labels, usize::from(self.width), usize::from(self.height));
    queue!(out, Hide)?;
    if clear {
      queue!(out, Clear(ClearType::All))?;
    }
    for (y, line) in (0u16..).zip(&frame.lines) {
      queue!(out, MoveTo(0, y))?;
      for span in line {
        paint(out, span.style)?;
        queue!(out, Print(&span.text))?;
      }
    }
    queue!(out, ResetColor, SetAttribute(Attribute::NormalIntensity))?;
    if let Some((column, line)) = frame.cursor {
      let place = |value: usize| u16::try_from(value).unwrap_or(u16::MAX);
      queue!(out, MoveTo(place(column), place(line)), Show)?;
    }
    out.flush()
  }
}

/// Set the terminal's pen to `style`.
fn paint(out: &mut impl Write, style: Style) -> io::Result<()> {
  let (foreground, bold) = match style.ink {
    Ink::Border => (Color::AnsiValue(BORDER_SLOT), false),
    Ink::Accent => (Color::AnsiValue(ACCENT_SLOT), true),
    Ink::Title | Ink::Query => (Color::Reset, true),
    Ink::Text => (Color::Reset, false),
    Ink::Muted => (Color::AnsiValue(MUTED_SLOT), false),
    Ink::Match => (Color::AnsiValue(MATCH_SLOT), false),
  };
  let background = if style.selected {
    Color::AnsiValue(SELECTED_SLOT)
  } else {
    Color::Reset
  };
  let weight = if bold {
    Attribute::Bold
  } else {
    Attribute::NormalIntensity
  };
  queue!(
    out,
    SetForegroundColor(foreground),
    SetBackgroundColor(background),
    SetAttribute(weight)
  )
}

/// The terminal in the Picker's modes while this lives: raw, the kitty keyboard protocol, focus reports, mouse
/// presses and releases. Dropping it (also while a panic unwinds) restores the terminal.
struct Terminal;

impl Terminal {
  fn enter() -> io::Result<Self> {
    terminal::enable_raw_mode()?;
    let terminal = Self;
    execute!(
      io::stdout(),
      PushKeyboardEnhancementFlags(KeyboardEnhancementFlags::DISAMBIGUATE_ESCAPE_CODES),
      EnableFocusChange,
      ReportClicks(true)
    )?;
    Ok(terminal)
  }
}

impl Drop for Terminal {
  fn drop(&mut self) {
    // Restoring is best effort: the overlay is closing anyway, and a failure has nowhere to be reported.
    let _ = execute!(
      io::stdout(),
      ReportClicks(false),
      DisableFocusChange,
      PopKeyboardEnhancementFlags,
      Show
    );
    let _ = terminal::disable_raw_mode();
  }
}

/// Turn mouse reporting on (`true`) or off: button presses and releases, the wheel included (mode 1000), in SGR
/// form (mode 1006). Not crossterm's `EnableMouseCapture`, which also reports every motion (modes 1002 and 1003)
/// for the Picker to wake on and ignore.
struct ReportClicks(bool);

impl Command for ReportClicks {
  fn write_ansi(&self, f: &mut impl fmt::Write) -> fmt::Result {
    if self.0 {
      f.write_str("\x1b[?1000h\x1b[?1006h")
    } else {
      f.write_str("\x1b[?1006l\x1b[?1000l")
    }
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  fn press(code: KeyCode, modifiers: KeyModifiers) -> Option<Key> {
    key(KeyEvent::new(code, modifiers))
  }

  #[test]
  fn control_j_moves_down_and_enter_runs() {
    assert_eq!(press(KeyCode::Char('j'), KeyModifiers::CONTROL), Some(Key::Down));
    assert_eq!(press(KeyCode::Enter, KeyModifiers::NONE), Some(Key::Enter));
  }

  #[test]
  fn control_d_deletes() {
    assert_eq!(press(KeyCode::Char('d'), KeyModifiers::CONTROL), Some(Key::Delete));
    assert_eq!(press(KeyCode::Char('d'), KeyModifiers::NONE), Some(Key::Char('d')));
  }

  #[test]
  fn readline_and_fzf_keys_move_the_selection() {
    for (code, expected) in [('k', Key::Up), ('p', Key::Up), ('n', Key::Down)] {
      assert_eq!(press(KeyCode::Char(code), KeyModifiers::CONTROL), Some(expected));
    }
    assert_eq!(press(KeyCode::Up, KeyModifiers::NONE), Some(Key::Up));
    assert_eq!(press(KeyCode::Down, KeyModifiers::NONE), Some(Key::Down));
  }

  #[test]
  fn shifted_characters_are_typed_and_other_modified_keys_ignored() {
    assert_eq!(press(KeyCode::Char('W'), KeyModifiers::SHIFT), Some(Key::Char('W')));
    assert_eq!(press(KeyCode::Char('x'), KeyModifiers::CONTROL), None);
    assert_eq!(press(KeyCode::Char('x'), KeyModifiers::ALT), None);
  }

  #[test]
  fn releases_are_ignored() {
    let mut release = KeyEvent::new(KeyCode::Enter, KeyModifiers::NONE);
    release.kind = KeyEventKind::Release;
    assert_eq!(key(release), None);
  }

  #[test]
  fn pages_and_readline_editing_keys() {
    assert_eq!(press(KeyCode::PageUp, KeyModifiers::NONE), Some(Key::PageUp));
    assert_eq!(press(KeyCode::PageDown, KeyModifiers::NONE), Some(Key::PageDown));
    assert_eq!(press(KeyCode::Char('u'), KeyModifiers::CONTROL), Some(Key::ClearQuery));
    assert_eq!(press(KeyCode::Char('w'), KeyModifiers::CONTROL), Some(Key::DeleteWord));
    assert_eq!(press(KeyCode::Backspace, KeyModifiers::NONE), Some(Key::Backspace));
  }

  /// A mouse event of `kind` on line `row` of the box.
  fn at(kind: MouseEventKind, row: u16) -> MouseEvent {
    MouseEvent {
      kind,
      column: 5,
      row,
      modifiers: KeyModifiers::NONE,
    }
  }

  #[test]
  fn the_wheel_scrolls_wherever_it_turns() {
    let mut pressed = None;
    assert_eq!(
      mouse(at(MouseEventKind::ScrollUp, 0), 17, &mut pressed),
      Some(Key::ScrollUp)
    );
    assert_eq!(
      mouse(at(MouseEventKind::ScrollDown, 16), 17, &mut pressed),
      Some(Key::ScrollDown)
    );
  }

  #[test]
  fn a_left_click_on_a_row_runs_it_on_the_release() {
    let mut pressed = None;
    let left = MouseButton::Left;
    assert_eq!(mouse(at(MouseEventKind::Down(left), 4), 17, &mut pressed), None);
    assert_eq!(
      mouse(at(MouseEventKind::Up(left), 4), 17, &mut pressed),
      Some(Key::Click(1))
    );
    assert_eq!(
      mouse(at(MouseEventKind::Up(left), 4), 17, &mut pressed),
      None,
      "one click, one run"
    );
  }

  #[test]
  fn a_click_moved_off_its_row_or_on_the_chrome_or_with_another_button_runs_nothing() {
    let mut pressed = None;
    let left = MouseButton::Left;
    mouse(at(MouseEventKind::Down(left), 4), 17, &mut pressed);
    assert_eq!(mouse(at(MouseEventKind::Up(left), 5), 17, &mut pressed), None);
    mouse(at(MouseEventKind::Down(left), 1), 17, &mut pressed);
    assert_eq!(
      mouse(at(MouseEventKind::Up(left), 1), 17, &mut pressed),
      None,
      "the input line"
    );
    let right = MouseButton::Right;
    mouse(at(MouseEventKind::Down(right), 4), 17, &mut pressed);
    assert_eq!(mouse(at(MouseEventKind::Up(right), 4), 17, &mut pressed), None);
  }

  fn parsed(args: &[&str]) -> Option<(Option<u64>, String)> {
    arguments(args.iter().map(|&arg| arg.to_owned()))
  }

  #[test]
  fn the_row_file_alone_is_untraced_and_after_a_trace_stamp_traced() {
    assert_eq!(parsed(&["/run/rows.json"]), Some((None, "/run/rows.json".to_owned())));
    assert_eq!(
      parsed(&["--trace=1234567", "/run/rows.json"]),
      Some((Some(1_234_567), "/run/rows.json".to_owned()))
    );
  }

  #[test]
  fn waits_for_end_of_file_on_the_fd_kitty_names_and_not_without_one() {
    use std::os::fd::AsRawFd as _;
    let (reader, writer) = io::pipe().expect("a pipe");
    drop(writer);
    let fd = reader.as_raw_fd().to_string();
    assert_eq!(wait_for_kitty(Some(fd.into())), Ok(true));
    assert_eq!(wait_for_kitty(None), Ok(false));
    assert!(wait_for_kitty(Some("stdin".into())).is_err());
  }

  #[test]
  fn anything_else_is_a_usage_error() {
    for args in [
      &[][..],
      &["--verbose", "rows.json"],
      &["rows.json", "--trace=1"],
      &["--trace", "rows.json"],
      &["--trace=-1", "rows.json"],
      &["--trace=1", "a", "b"],
    ] {
      assert_eq!(parsed(args), None, "{args:?}");
    }
  }
}
