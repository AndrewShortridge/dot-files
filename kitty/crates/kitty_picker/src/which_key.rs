//! `kitty-which-key`: the Which-key popup in a kitty overlay the float host opened for the launcher's Leader chord.
//!
//! It waits until kitty has laid the overlay out (the ready fd, [`READY_ENV`]), then reads levels from the pipe the
//! launcher writes them on (the fd [`PIPE_ENV`] names), one JSON line each (`which_key::level`). Each level replaces
//! the one shown: the loop keeps only the level shown, to draw it again on a resize. For a level whose box (laid out
//! by the `which_key` library within the largest box the host offers, [`AREA_ENV`]) differs from the box last asked
//! for, it asks the float host for that box and draws it at that size in the same synchronized update (see
//! [`show`]); a level of the box asked already is drawn at the overlay's size. A resize (SIGWINCH) to a size other
//! than the one drawn draws the level again at the overlay's new size, anchored at its bottom right, except while box
//! requests wait for kitty: then a size the overlay passes through on its way to the box last asked draws nothing, and
//! once nothing has come for [`SETTLE`] the loop reads the overlay's size and draws the level again if it differs.
//! When the launcher closes its end of the pipe (the chord ended, however it ended) it restores the terminal and
//! exits.
//!
//! The library marks each run of a line with its role; [`pen`] alone turns a role into attributes:
//! keys bold magenta, headers bold, underlined and bright white, the title bold and bright white, the frame blue, the
//! rest in the terminal's default pen. The pen is back to the default after every styled run and before every clear,
//! since kitty fills cleared cells with the pen's attributes.
//!
//! It reads no key and never reads its terminal's input: kitty's keyboard mode takes every key while the chord is
//! pending. Its modes and size are read and set on stdout's terminal alone, never through `/dev/tty`. A level it
//! cannot read (another message version, or malformed) ends it with a failure, drawing nothing more: it reports why to
//! the launcher in the user var `REPORT_VAR` (`Report::Refused`), the one user var it sets besides its box size
//! request, then exits; the launcher ends the chord and kitty's error window says why.
//!
//! The pipe and the resizes reach the draw loop through one bounded queue, which the loop drains whole on each
//! wake-up into one [`Batch`]: it shows the batch's last level, or else draws the level shown again when the overlay's
//! size calls for it. The pipe's reader waits while the queue is full (the launcher never does: its end is
//! non-blocking); a resize finding it full is dropped, the event already queued redrawing at the overlay's size as it
//! is then.
//!
//! A panic restores the terminal before the process exits, non-zero: on the main thread the terminal's guard
//! ([`Terminal`]) restores it as the panic unwinds, a frame cut short included; in the pipe's reader the reader's
//! last word ([`LastWord`]) ends the draw loop as the panic unwinds it, so the loop returns, the guard restores the
//! terminal and the binary exits rather than wait for levels no one reads (kitty then closes the overlay, and the
//! launcher's error window says the binary exited). The default panic hook prints the panic to the overlay first.
//!
//! `kitty-which-key [--trace=<ns>]`: started traced, it reports its start, kitty being ready and its first frame to
//! the launcher, in the same user var (`Report::Trace`), after that frame (`popup_trace`). Untraced, no code of the
//! trace runs.

mod popup_trace;

use std::io::{self, BufRead as _, BufReader, BufWriter, Write};
use std::process::ExitCode;
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, SyncSender, TrySendError};
use std::thread;
use std::time::Duration;

use crossterm::cursor::{Hide, MoveTo, Show};
use crossterm::style::{Attribute, Print, ResetColor, SetAttribute};
use crossterm::terminal::{BeginSynchronizedUpdate, Clear, ClearType, EndSynchronizedUpdate};
use crossterm::{execute, queue};
use kitty_picker::clock::{Clock, Monotonic};
use kitty_picker::ready::{READY_ENV, named_fd, wait_for_kitty};
use popup_trace::{Ready, Started, first_frame};
use rustix::termios::{OptionalActions, Termios, tcgetattr, tcgetwinsize, tcsetattr};
use signal_hook::consts::SIGWINCH;
use signal_hook::iterator::Signals;
use which_key::float::{AREA_ENV, Size, box_request, parse_area};
use which_key::layout::{Frame, Role, frame};
use which_key::level::{Level, LevelError, PIPE_ENV, parse_level};
use which_key::report::Report;

const PROGRAM: &str = "kitty-which-key";
/// Events the queue holds: a level and the resizes that follow it fit with room to spare, since the loop drains
/// the whole queue on every wake-up.
const QUEUE: usize = 4;
/// How long the loop waits for the resize answering a box request before it reads the overlay's size again and
/// draws the level at it. The float host cuts
/// a box to the largest it offers and resizes nothing when that is the overlay's size already (the tab area shrank
/// below the area the popup opened with), so no SIGWINCH comes. The resize answers in 2 to 7 ms (measured for issue
/// 14), so this is never the common path; the limit it accepts is a box drawn too large for this long in that case.
const SETTLE: Duration = Duration::from_millis(150);
/// The buffer a frame is written through, so a frame up to this size reaches the terminal in one `write(2)`: stdout's
/// own writer passes on every 1024 bytes, and kitty parses a piece under 1024 bytes at once (`kitty/vt-parser.c`,
/// `SMALL_PENDING_INPUT_THRESHOLD`), so a box request could be parsed apart from the second begin after it. The real
/// root level is about 3.7 KB with its pens. A larger frame, or a short write, still reaches the terminal whole: the
/// flush writes the rest in more calls until every byte is written, and kitty may then parse it in pieces, a cleared
/// overlay showing for a moment between the request and the second begin.
const FRAME_BYTES: usize = 64 * 1024;

fn main() -> ExitCode {
  match start() {
    Ok(Ended::PipeClosed) => ExitCode::SUCCESS,
    // The launcher shows why: printed too, it would land on the popup's own screen as kitty closes it. So
    // `kitty-picker` replies its errors and prints nothing for them. The reader's panic was printed as it unwound.
    Ok(Ended::Refused | Ended::ReaderPanicked) => ExitCode::FAILURE,
    Err(message) => {
      eprintln!("{message}");
      ExitCode::FAILURE
    }
  }
}

/// How the draw loop ended.
#[derive(Debug, PartialEq, Eq)]
enum Ended {
  /// The launcher closed its end of the pipe.
  PipeClosed,
  /// It refused a level and reported why to the launcher (`Report::Refused`), drawing nothing.
  Refused,
  /// The pipe's reader panicked: no level can come.
  ReaderPanicked,
}

fn start() -> Result<Ended, String> {
  let started = popup_trace::started(std::env::args().skip(1), || Monotonic)?;
  wait_for_kitty(std::env::var_os(READY_ENV).as_deref(), PROGRAM)?;
  let mut trace = started.map(Started::ready);
  let pipe = std::env::var_os(PIPE_ENV)
    .ok_or_else(|| format!("{PROGRAM}: {PIPE_ENV} is not set: only the Leader chord's launcher starts it"))?;
  let pipe = named_fd(&pipe, PIPE_ENV, PROGRAM)?;
  let area = std::env::var(AREA_ENV).ok().and_then(|area| parse_area(&area));
  let (sender, events) = mpsc::sync_channel(QUEUE);
  // Registered before the first box request, so the host's resize answering it is never missed.
  let signals = Signals::new([SIGWINCH]).map_err(|error| format!("{PROGRAM} cannot hear resizes: {error}"))?;
  forward_resizes(signals, sender.clone());
  forward_levels(pipe, sender);
  let failure = |error: io::Error| format!("{PROGRAM}: terminal failed: {error}");
  let mut terminal = Terminal::enter(io::stdout().lock(), StdoutModes::new().map_err(failure)?).map_err(failure)?;
  run(wake(&events), terminal.out(), screen_size, area, &mut trace).map_err(failure)
}

/// What reaches the draw loop.
#[derive(Debug)]
enum Event {
  /// A line from the pipe: a level, or why it is none. Owned: the loop drops it once drawn.
  Level(Result<Level, LevelError>),
  /// The overlay changed size.
  Resize,
  /// The pipe's reader is gone, and how the loop ends for it: the launcher closed its end, or the reader panicked.
  End(Ended),
}

/// Everything the queue held at one wake-up, merged: the last level (a refused one kept, since it ends the loop),
/// whether the overlay resized, whether the wait for the resizes answering the box requests ran out with nothing
/// queued ([`SETTLE`]), and how the pipe's reader ended, if it did.
#[derive(Debug, Default)]
struct Batch {
  level: Option<Result<Level, LevelError>>,
  resize: bool,
  ran_out: bool,
  end: Option<Ended>,
}

impl Batch {
  fn merge(mut self, event: Event) -> Self {
    match event {
      Event::Level(level) => {
        if !matches!(self.level, Some(Err(_))) {
          self.level = Some(level);
        }
      }
      Event::Resize => self.resize = true,
      Event::End(ended) => self.end = Some(ended),
    }
    self
  }
}

/// The draw loop's wake-up on the queue `events`: called with how long to wait at most (`None`: until an event
/// comes), it yields the first event it waits for and every one ready after it as one batch, a batch that only ran
/// out when the wait runs out with nothing queued, and none once both senders are gone.
fn wake(events: &Receiver<Event>) -> impl FnMut(Option<Duration>) -> Option<Batch> + '_ {
  |timeout| {
    let first = match timeout {
      None => events.recv().ok()?,
      Some(timeout) => match events.recv_timeout(timeout) {
        Ok(event) => event,
        Err(RecvTimeoutError::Timeout) => {
          return Some(Batch {
            ran_out: true,
            ..Batch::default()
          });
        }
        Err(RecvTimeoutError::Disconnected) => return None,
      },
    };
    Some(events.try_iter().fold(Batch::default().merge(first), Batch::merge))
  }
}

/// Hear SIGWINCH on a thread of its own for the process's life, each as a resize. It stops when the draw loop is
/// gone; a resize finding the queue full is dropped (see the module docs).
fn forward_resizes(mut signals: Signals, sender: SyncSender<Event>) {
  thread::spawn(move || {
    // Runs until the process exits or the loop drops the queue.
    for _ in signals.forever() {
      if let Err(TrySendError::Disconnected(_)) = sender.try_send(Event::Resize) {
        return;
      }
    }
  });
}

/// Read the pipe's lines on a thread of its own, each as a level, then its end ([`LastWord`]). A read error ends it
/// as the end does: the launcher's end is gone either way.
fn forward_levels(pipe: impl io::Read + Send + 'static, sender: SyncSender<Event>) {
  thread::spawn(move || {
    let last_word = LastWord(sender);
    // Bounded by the pipe: it ends when the launcher closes its end.
    for line in BufReader::new(pipe).lines() {
      let Ok(line) = line else { break };
      if last_word.0.send(Event::Level(parse_level(&line))).is_err() {
        return;
      }
    }
  });
}

/// The pipe reader's sender, which tells the draw loop the reader is gone as it drops: as the reader ends, or as a
/// panic unwinds it. Without it a panicking reader would leave the loop waiting on the resizes' sender for ever, the
/// popup open over the Target window.
struct LastWord(SyncSender<Event>);

impl Drop for LastWord {
  fn drop(&mut self) {
    let ended = if thread::panicking() {
      Ended::ReaderPanicked
    } else {
      Ended::PipeClosed
    };
    // The loop may already be gone; nothing is left to tell.
    let _ = self.0.send(Event::End(ended));
  }
}

/// The draw loop: for each batch `wake` yields (handed how long to wait at most), show a new level ([`show`]), or
/// draw the level shown again once the overlay has another size than the one it was drawn at, until the pipe ends. A
/// level it cannot read stops it, its refusal reported (`Report::Refused`) and nothing drawn. `screen` reads the
/// overlay's size; `area` is the largest box the host offers (the overlay's size when the level came, when it offers
/// none). The library lays the level out; the loop only asks for and draws the box it returns.
///
/// `trace`, while traced, sends its report once the first level is shown ([`first_frame`]).
fn run(
  mut wake: impl FnMut(Option<Duration>) -> Option<Batch>,
  out: &mut impl Write,
  mut screen: impl FnMut() -> io::Result<Size>,
  area: Option<Size>,
  trace: &mut Option<Ready<impl Clock>>,
) -> io::Result<Ended> {
  let mut shown: Option<Shown> = None;
  // The box last asked for: the float host acts only on a value it has not had.
  let mut asked: Option<Size> = None;
  // The sizes the overlay may pass through until kitty has parsed every box request written: its size as the first
  // was written, then each box asked. Empty when no request waits; else the loop waits for them until `SETTLE` passes
  // with nothing coming. Bounded by the sizes there are: each is held once, and every one is the overlay's size or a
  // level's box within `area`; the wait running out empties it.
  let mut passing: Vec<Size> = Vec::new();
  while let Some(batch) = wake((!passing.is_empty()).then_some(SETTLE)) {
    if let Some(ended) = batch.end {
      return Ok(ended);
    }
    if batch.ran_out {
      passing.clear();
    }
    match batch.level {
      Some(Err(refused)) => return report(out, &refused),
      Some(Ok(level)) => {
        let overlay = expected(screen()?, asked, &passing);
        let (next, resizing) = show(out, level, area.unwrap_or(overlay), overlay, &mut asked)?;
        if resizing {
          for size in [overlay, next.drawn] {
            if !passing.contains(&size) {
              passing.push(size);
            }
          }
        }
        shown = Some(next);
        first_frame(trace, out)?;
      }
      None if batch.resize || batch.ran_out => {
        if let Some(shown) = &mut shown {
          let now = screen()?;
          // A size the overlay passes through on its way to the box last asked is not drawn: a later resize, or the
          // wait running out, follows it.
          if now != shown.drawn && (Some(now) == asked || !passing.contains(&now)) {
            shown.redraw(out, now)?;
          }
        }
      }
      None => {}
    }
  }
  Ok(Ended::PipeClosed)
}

/// The overlay's size once kitty has parsed everything written: the box last `asked` for while the overlay's size
/// `screen` is one it passes through on the way there (`passing`), else `screen`.
fn expected(screen: Size, asked: Option<Size>, passing: &[Size]) -> Size {
  match asked {
    Some(asked) if passing.contains(&screen) => asked,
    _ => screen,
  }
}

/// The level shown: all the loop keeps of it, to draw it again at another overlay size.
struct Shown {
  level: Level,
  /// The largest box the level was laid out within.
  area: Size,
  /// The overlay size it was last drawn at.
  drawn: Size,
}

impl Shown {
  /// Draw the level again at the bottom right of an overlay of size `now`, in one synchronized update.
  fn redraw(&mut self, out: &mut impl Write, now: Size) -> io::Result<()> {
    paint(out, Ask::Nothing, &frame(&self.level, self.area, now), now)?;
    self.drawn = now;
    Ok(())
  }
}

/// What a frame asks of the float host before its box ([`paint`]).
#[derive(Clone, Copy)]
enum Ask {
  Nothing,
  /// The box of this size, the overlay's size already.
  Box(Size),
  /// The box of this size, which the overlay resizes to: a second begin follows the request.
  Resize(Size),
}

/// Show `level`, laid out within `area`, on an overlay of size `now`, in one write: cleared, then, when its box
/// differs from the box last `asked` for, the request for its box, then the box. Whether the write asked for a resize
/// the loop then waits for ([`SETTLE`]), with the level shown.
///
/// kitty resizes the overlay as it parses the request, and its resize ends the synchronized update. So when the box
/// asked for is not the overlay's size the write begins a second update after the request and draws the box at the
/// size asked for: no frame shows the overlay cleared at its new size, the update's end finds an update to end (else
/// kitty logs a `Pending mode change`), and the resize answering the request finds the box drawn. Otherwise the box
/// is drawn at the overlay's size, in one update.
fn show(
  out: &mut impl Write,
  level: Level,
  area: Size,
  now: Size,
  asked: &mut Option<Size>,
) -> io::Result<(Shown, bool)> {
  // Laid out as asked: within `area` its box is `wanted`, so it is also the box drawn at that size.
  let laid_out = frame(&level, area, area);
  let wanted = laid_out.wanted;
  let (ask, drawn) = if *asked == Some(wanted) {
    (Ask::Nothing, now)
  } else {
    *asked = Some(wanted);
    if wanted == now {
      (Ask::Box(wanted), now)
    } else {
      (Ask::Resize(wanted), wanted)
    }
  };
  let framed = if drawn == wanted {
    laid_out
  } else {
    frame(&level, area, drawn)
  };
  paint(out, ask, &framed, drawn)?;
  Ok((Shown { level, area, drawn }, drawn != now))
}

/// Report the level `refused` to the launcher (`Report::Refused`), drawing nothing; why the loop stops.
fn report(out: &mut impl Write, refused: &LevelError) -> io::Result<Ended> {
  out.write_all(Report::Refused(refused).osc().as_bytes())?;
  out.flush()?;
  Ok(Ended::Refused)
}

/// Write one frame, flushed as one write ([`FRAME_BYTES`]): a synchronized update that resets the pen and clears the
/// screen, then what it asks (`ask`), then the box `framed` anchored at the bottom right of a screen of size `screen`,
/// each run of a line in its role's [`pen`] and the pen reset after it, then the update's end.
fn paint(out: &mut impl Write, ask: Ask, framed: &Frame, screen: Size) -> io::Result<()> {
  // kitty fills cleared cells with the pen's attributes (`kitty/screen.c` `screen_erase_in_display`): a header's
  // underline left on would underline them.
  queue!(
    out,
    BeginSynchronizedUpdate,
    SetAttribute(Attribute::Reset),
    Clear(ClearType::All)
  )?;
  match ask {
    Ask::Nothing => {}
    Ask::Box(size) => queue!(out, Print(box_request(size)))?,
    Ask::Resize(size) => queue!(out, Print(box_request(size)), BeginSynchronizedUpdate)?,
  }
  let left = screen.columns.saturating_sub(framed.size.columns);
  let top = screen.lines.saturating_sub(framed.size.lines);
  for (line, row) in framed.lines.iter().zip(top..) {
    queue!(out, MoveTo(left, row))?;
    for span in line.spans() {
      match pen(span.role) {
        Some(pen) => queue!(out, Print(pen), Print(span.text), SetAttribute(Attribute::Reset))?,
        None => queue!(out, Print(span.text))?,
      }
    }
  }
  queue!(out, EndSynchronizedUpdate)?;
  out.flush()
}

/// The SGR sequence that sets the pen `role` is drawn in: palette slots so that the theme picks the colours; `None`
/// for the terminal's default pen. Written as they are, not through crossterm's colours, which `NO_COLOR` turns off:
/// the popup draws its colours whatever `NO_COLOR` says.
const fn pen(role: Role) -> Option<&'static str> {
  match role {
    // Blue.
    Role::Frame => Some("\x1b[34m"),
    // Bold, bright white.
    Role::Title => Some("\x1b[1;97m"),
    // Bold, underlined, bright white.
    Role::Header => Some("\x1b[1;4;97m"),
    // Bold magenta.
    Role::Key => Some("\x1b[1;35m"),
    Role::Description | Role::Plain => None,
  }
}

/// The overlay's size, read off stdout's terminal.
fn screen_size() -> io::Result<Size> {
  let size = tcgetwinsize(rustix::stdio::stdout())?;
  Ok(Size {
    columns: size.ws_col,
    lines: size.ws_row,
  })
}

/// Switching the terminal's raw mode (no echo, no line editing, no output processing) on and off.
trait Modes {
  fn set_raw(&mut self, raw: bool) -> io::Result<()>;
}

/// Stdout's terminal modes, as they were before the popup changed them.
struct StdoutModes {
  saved: Termios,
}

impl StdoutModes {
  fn new() -> io::Result<Self> {
    Ok(Self {
      saved: tcgetattr(rustix::stdio::stdout())?,
    })
  }
}

impl Modes for StdoutModes {
  fn set_raw(&mut self, raw: bool) -> io::Result<()> {
    let mut modes = self.saved.clone();
    if raw {
      modes.make_raw();
    }
    Ok(tcsetattr(rustix::stdio::stdout(), OptionalActions::Now, &modes)?)
  }
}

/// The terminal in the popup's modes while this lives: raw, the cursor hidden, written through a frame's buffer
/// ([`FRAME_BYTES`]). Dropping it (also while a panic unwinds) writes a frame cut short with its update's end, resets
/// the colours, shows the cursor and leaves raw mode. A frame written whole left no update open, so the end is
/// written only for one cut short: an end with no update open, kitty logs as a `Pending mode change`.
struct Terminal<W: Write, M: Modes> {
  out: BufWriter<W>,
  modes: M,
}

impl<W: Write, M: Modes> Terminal<W, M> {
  fn enter(out: W, mut modes: M) -> io::Result<Self> {
    modes.set_raw(true)?;
    let mut terminal = Self {
      out: BufWriter::with_capacity(FRAME_BYTES, out),
      modes,
    };
    execute!(terminal.out, Hide)?;
    Ok(terminal)
  }

  fn out(&mut self) -> &mut BufWriter<W> {
    &mut self.out
  }
}

impl<W: Write, M: Modes> Drop for Terminal<W, M> {
  fn drop(&mut self) {
    // Restoring is best effort: the overlay is closing anyway, and a failure has nowhere to be reported. Every frame,
    // and the trace report after the first, is flushed as written, so bytes still buffered are a frame cut short,
    // which holds its update's begin.
    if !self.out.buffer().is_empty() {
      let _ = queue!(self.out, EndSynchronizedUpdate);
    }
    let _ = execute!(self.out, ResetColor, Show);
    let _ = self.modes.set_raw(false);
  }
}

#[cfg(test)]
#[path = "../tests/screen/mod.rs"]
mod screen;

#[cfg(test)]
mod tests {
  use std::cell::Cell;
  use std::panic::{AssertUnwindSafe, catch_unwind};
  use std::rc::Rc;
  use std::sync::atomic::{AtomicBool, Ordering};
  use std::sync::{Arc, Mutex, PoisonError};

  use which_key::level::{Row, Section, VERSION};
  use which_key::report::Stamps;

  use super::popup_trace::tests::{ASKED, Counting};
  use super::screen::{self, BEGIN, END, Pen, Step, box_at_bottom_right};
  use super::*;

  fn level(title: &str) -> Level {
    Level {
      version: VERSION,
      title: title.to_owned(),
      sections: vec![Section {
        header: None,
        rows: vec![Row {
          key: "z".to_owned(),
          desc: "zoom".to_owned(),
          group: false,
        }],
      }],
    }
  }

  fn batch(events: impl IntoIterator<Item = Event>) -> Batch {
    events.into_iter().fold(Batch::default(), Batch::merge)
  }

  /// What `wake` yields when its wait runs out with nothing queued.
  fn ran_out() -> Batch {
    Batch {
      ran_out: true,
      ..Batch::default()
    }
  }

  /// What `run` writes for `batches`, the overlay's size read from `sizes` in turn, its pens left out.
  fn drawn(batches: Vec<Batch>, sizes: &[Size], area: Option<Size>) -> (Result<Ended, String>, String) {
    let (result, out, _) = drawn_waiting(batches, sizes, area);
    (result, out)
  }

  /// `drawn`, with how long the loop waited at most before each batch.
  fn drawn_waiting(
    batches: Vec<Batch>,
    sizes: &[Size],
    area: Option<Size>,
  ) -> (Result<Ended, String>, String, Vec<Option<Duration>>) {
    let mut out = Vec::new();
    let mut sizes = sizes.iter().copied();
    let mut batches = batches.into_iter();
    let mut waits = Vec::new();
    let wake = |timeout| {
      waits.push(timeout);
      batches.next()
    };
    let result = run(
      wake,
      &mut out,
      || Ok(sizes.next().expect("a size read")),
      area,
      &mut None::<Ready<Counting>>,
    );
    (
      result.map_err(|error| error.to_string()),
      screen::plain(&String::from_utf8(out).expect("UTF-8")),
      waits,
    )
  }

  const AREA: Size = Size { columns: 60, lines: 20 };

  fn box_size() -> Size {
    frame(&level("which-key"), AREA, AREA).wanted
  }

  /// A level with headers, plain rows and a group row, under a title with a path.
  fn headed() -> Level {
    let row = |key: &str, desc: &str, group: bool| Row {
      key: key.to_owned(),
      desc: desc.to_owned(),
      group,
    };
    Level {
      version: VERSION,
      title: "which-key g".to_owned(),
      sections: vec![
        Section {
          header: Some("Tools".to_owned()),
          rows: vec![row("/", "scrollback in nvim", false), row("d", "diff", false)],
        },
        Section {
          header: Some("Workspaces".to_owned()),
          rows: vec![row("g", "workspaces", true)],
        },
      ],
    }
  }

  /// What `paint` writes for `framed`, at the box's own size, asking for nothing.
  fn painted(framed: &Frame) -> String {
    let mut out = Vec::new();
    paint(&mut out, Ask::Nothing, framed, framed.size).expect("a Vec takes every write");
    String::from_utf8(out).expect("UTF-8")
  }

  #[test]
  fn keys_are_bold_magenta_headers_bold_underlined_bright_white_and_the_frame_and_title_in_their_pens() {
    for area in [AREA, Size { columns: 24, lines: 6 }, Size { columns: 6, lines: 3 }] {
      let framed = frame(&headed(), area, area);
      let steps = screen::read(&painted(&framed));
      assert_eq!(
        screen::printed(&steps),
        screen::printed_in_pens(&framed.lines),
        "{area:?}"
      );
    }
    let printed = screen::printed(&screen::read(&painted(&frame(&headed(), AREA, AREA))));
    let pen_of = |text: &str| -> Vec<Pen> {
      let chars: Vec<char> = text.chars().collect();
      let at = printed
        .windows(chars.len())
        .position(|window| window.iter().map(|&(character, _)| character).eq(chars.iter().copied()))
        .unwrap_or_else(|| panic!("{text:?} printed"));
      printed[at..at + chars.len()].iter().map(|&(_, pen)| pen).collect()
    };
    let key = Pen {
      bold: true,
      underline: false,
      foreground: Some(5),
    };
    assert_eq!(pen_of("+g"), [key, key], "a group row's mark and key");
    let header = Pen {
      bold: true,
      underline: true,
      foreground: Some(15),
    };
    assert_eq!(pen_of("Workspaces"), [header; 10]);
    assert_eq!(pen_of("diff"), [Pen::default(); 4]);
    let frame_pen = Pen {
      bold: false,
      underline: false,
      foreground: Some(4),
    };
    let title = Pen {
      bold: true,
      underline: false,
      foreground: Some(15),
    };
    let top: Vec<Pen> = [frame_pen; 3]
      .into_iter()
      .chain([title; 11])
      .chain([frame_pen; 2])
      .collect();
    assert_eq!(
      pen_of("╭─ which-key g ─"),
      top,
      "the frame, the spaces around the title and the title with its path"
    );
  }

  #[test]
  fn the_pen_is_reset_after_every_styled_run_and_before_every_clear_and_left_as_the_default() {
    let out = painted(&frame(&headed(), AREA, AREA));
    let steps = screen::read(&out);
    let styled_controls: Vec<&Step> = steps
      .iter()
      .filter(|step| matches!(step, Step::Control(_, pen) if *pen != Pen::default()))
      .collect();
    assert_eq!(
      styled_controls,
      Vec::<&Step>::new(),
      "every cursor move, clear and update end finds the default pen"
    );
    assert!(out.starts_with(&format!("{BEGIN}\x1b[0m\x1b[2J")), "{out:?}");
    let last_printed_styled = steps.iter().rev().find_map(|step| match step {
      Step::Printed(_, pen) => Some(*pen != Pen::default()),
      Step::Control(..) => None,
    });
    assert_eq!(last_printed_styled, Some(true), "the frame's last corner is styled");
    let ends = out.rsplit_once("╯").expect("the bottom edge").1;
    assert_eq!(ends, format!("\x1b[0m{END}"), "the pen reset right after the frame");
  }

  /// A level of five rows, its box larger than `level`'s.
  fn five_rows() -> Level {
    Level {
      version: VERSION,
      title: "which-key g".to_owned(),
      sections: vec![Section {
        header: None,
        rows: (0..5)
          .map(|index| Row {
            key: format!("k{index}"),
            desc: format!("row {index}"),
            group: false,
          })
          .collect(),
      }],
    }
  }

  #[test]
  fn a_level_of_another_box_size_asks_for_its_box_and_draws_it_at_that_size_behind_a_second_begin_in_one_write() {
    let (result, out, waits) = drawn_waiting(vec![batch([Event::Level(Ok(level("which-key")))])], &[AREA], Some(AREA));
    assert_eq!(result, Ok(Ended::PipeClosed));
    let asked = frame(&level("which-key"), AREA, AREA);
    assert_eq!(
      out,
      format!(
        "{BEGIN}\x1b[2J{}{BEGIN}{}",
        box_request(asked.wanted),
        box_at_bottom_right(&asked, asked.wanted)
      )
    );
    assert_eq!(waits, [None, Some(SETTLE)], "it waits a bounded time for the resize");
  }

  #[test]
  fn the_resize_answering_the_request_draws_nothing_more_and_the_wait_running_out_after_it_neither() {
    let size = box_size();
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Resize]),
      ran_out(),
    ];
    let (_, out, waits) = drawn_waiting(batches, &[AREA, size, size], Some(AREA));
    assert_eq!(out.matches(END).count(), 1, "{out:?}");
    assert!(out.ends_with(&box_at_bottom_right(&frame(&level("which-key"), AREA, size), size)));
    assert_eq!(waits, [None, Some(SETTLE), Some(SETTLE), None]);
  }

  #[test]
  fn a_level_before_kitty_answers_the_last_request_is_drawn_against_the_box_asked_not_the_stale_size() {
    // `g` then the root in one turn of kitty's main loop: the root comes while the overlay still has its own size.
    let root = box_size();
    assert_ne!(frame(&five_rows(), AREA, AREA).wanted, root);
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Ok(five_rows()))]),
      batch([Event::Level(Ok(level("which-key")))]),
    ];
    let (_, out) = drawn(batches, &[root, root, root], Some(AREA));
    let updates: Vec<&str> = out.split_inclusive(END).collect();
    assert_eq!(updates.len(), 3, "{out:?}");
    assert_eq!(
      updates[2],
      format!(
        "{BEGIN}\x1b[2J{}{BEGIN}{}",
        box_request(root),
        box_at_bottom_right(&frame(&level("which-key"), AREA, root), root)
      )
    );
  }

  #[test]
  fn a_resize_to_a_size_the_overlay_passes_through_draws_nothing_and_one_to_another_size_draws_at_once() {
    let root = box_size();
    let nested = frame(&five_rows(), AREA, AREA).wanted;
    let other = Size {
      columns: root.columns + 3,
      lines: root.lines + 1,
    };
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Ok(five_rows()))]),
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Resize]), // the late answer to the nested level's request
      batch([Event::Resize]), // the user's resize
    ];
    let (_, out) = drawn(batches, &[root, root, root, nested, other], Some(AREA));
    assert_eq!(out.matches(END).count(), 4, "{out:?}");
    assert!(
      draws_at_bottom_right(
        out.rsplit_once(BEGIN).expect("a redraw").1,
        &frame(&level("which-key"), AREA, other),
        other
      ),
      "{out:?}"
    );
  }

  #[test]
  fn with_no_resize_within_the_wait_the_level_is_drawn_again_at_the_overlays_size() {
    // The float host cut the box to the overlay's size already: it resizes nothing, so no SIGWINCH comes.
    let asked = frame(&five_rows(), AREA, AREA);
    let small = Size {
      columns: asked.wanted.columns - 4,
      lines: asked.wanted.lines - 1,
    };
    let batches = vec![batch([Event::Level(Ok(five_rows()))]), ran_out()];
    let (_, out, waits) = drawn_waiting(batches, &[small, small], Some(AREA));
    let redraw = out.split_once(END).expect("two updates").1;
    assert_eq!(
      redraw,
      format!(
        "{BEGIN}\x1b[2J{}",
        box_at_bottom_right(&frame(&five_rows(), AREA, small), small)
      )
    );
    assert_eq!(waits, [None, Some(SETTLE), None]);
  }

  #[test]
  fn traced_the_report_follows_the_first_frame_whole_and_later_frames_send_none_nor_read_the_clock() {
    let size = box_size();
    let reads = Rc::new(Cell::new(0));
    let mut trace = popup_trace::started([format!("--trace={ASKED}")].into_iter(), || Counting(Rc::clone(&reads)))
      .expect("the trace argument")
      .map(Started::ready);
    let mut batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Ok(five_rows()))]),
      batch([Event::Resize]),
    ]
    .into_iter();
    let mut sizes = [size, size, AREA].into_iter();
    let mut out = Vec::new();
    let result = run(
      |_| batches.next(),
      &mut out,
      || Ok(sizes.next().expect("a size read")),
      Some(AREA),
      &mut trace,
    );
    assert_eq!(result.map_err(|error| error.to_string()), Ok(Ended::PipeClosed));
    let out = String::from_utf8(out).expect("UTF-8");
    let report = Report::Trace(Stamps {
      started_us: 1_000,
      ready_us: 2_000,
      first_frame_us: 3_000,
    })
    .osc();
    let (first, later) = out.split_once(END).expect("the first frame");
    assert!(!first.contains(&report), "the report came before the first frame's end");
    assert!(later.starts_with(&report), "{later:?}");
    assert_eq!(out.matches(&report).count(), 1, "{out:?}");
    assert_eq!(out.matches(END).count(), 3, "both levels and the resize drawn");
    assert_eq!(reads.get(), 3, "the start, kitty ready, the first frame: nothing more");
  }

  #[test]
  fn traced_a_refused_first_level_sends_its_refusal_alone_and_reads_no_clock_for_a_frame() {
    let reads = Rc::new(Cell::new(0));
    let mut trace = popup_trace::started([format!("--trace={ASKED}")].into_iter(), || Counting(Rc::clone(&reads)))
      .expect("the trace argument")
      .map(Started::ready);
    let refused = LevelError::Malformed("missing field `title` at line 1 column 13".to_owned());
    let mut batches = vec![batch([Event::Level(Err(refused.clone()))])].into_iter();
    let mut out = Vec::new();
    let result = run(
      |_| batches.next(),
      &mut out,
      || unreachable!("no level drawn"),
      None,
      &mut trace,
    );
    assert_eq!(result.map_err(|error| error.to_string()), Ok(Ended::Refused));
    assert_eq!(String::from_utf8(out).expect("UTF-8"), Report::Refused(&refused).osc());
    assert_eq!(reads.get(), 2, "the start and kitty ready: no frame was stamped");
  }

  #[test]
  fn a_level_whose_box_is_the_overlays_size_already_draws_at_once_in_one_update_with_no_wait() {
    let size = box_size();
    let (_, out, waits) = drawn_waiting(vec![batch([Event::Level(Ok(level("which-key")))])], &[size], Some(AREA));
    assert_eq!(
      out,
      format!(
        "{BEGIN}\x1b[2J{}{}",
        box_request(size),
        box_at_bottom_right(&frame(&level("which-key"), AREA, size), size)
      )
    );
    assert_eq!(waits, [None, None]);
  }

  #[test]
  fn a_level_change_to_another_box_size_is_one_update_with_the_request_holding_nothing_of_the_level_before() {
    let first = box_size();
    let next = frame(&five_rows(), AREA, AREA);
    assert_ne!(next.wanted, first);
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Ok(five_rows()))]),
    ];
    let (_, out) = drawn(batches, &[first, first], Some(AREA));
    let change = out.split_once(END).expect("two updates").1;
    assert_eq!(
      change,
      format!(
        "{BEGIN}\x1b[2J{}{BEGIN}{}",
        box_request(next.wanted),
        box_at_bottom_right(&next, next.wanted)
      )
    );
    assert!(!change.contains("zoom"), "{change:?}");
  }

  #[test]
  fn a_level_of_the_box_asked_already_is_drawn_at_the_overlays_size_with_no_request() {
    let size = box_size();
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Ok(level("which-key")))]),
    ];
    let (_, out, waits) = drawn_waiting(batches, &[size, size], Some(AREA));
    let again = out.split_once(END).expect("two updates").1;
    assert_eq!(
      again,
      format!(
        "{BEGIN}\x1b[2J{}",
        box_at_bottom_right(&frame(&level("which-key"), AREA, size), size)
      )
    );
    assert_eq!(waits, [None, None, None]);
  }

  #[test]
  fn a_wake_up_with_nothing_queued_within_its_wait_asks_for_the_overlays_size_and_none_comes_once_the_pipe_is_gone() {
    let (sender, events) = mpsc::sync_channel(QUEUE);
    let mut wake = wake(&events);
    let ran_out = wake(Some(Duration::from_millis(1))).expect("a batch while a sender lives");
    assert!(ran_out.ran_out && !ran_out.resize && ran_out.level.is_none() && ran_out.end.is_none());
    drop(sender);
    assert!(wake(Some(Duration::from_millis(1))).is_none());
    assert!(wake(None).is_none());
  }

  #[test]
  fn a_box_smaller_than_the_overlay_sits_at_its_bottom_right() {
    let size = box_size();
    let bigger = Size {
      columns: size.columns + 5,
      lines: size.lines + 2,
    };
    let batches = vec![batch([Event::Level(Ok(level("which-key")))]), batch([Event::Resize])];
    let (_, out) = drawn(batches, &[AREA, bigger], Some(AREA));
    assert!(
      draws_at_bottom_right(&out, &frame(&level("which-key"), AREA, bigger), bigger),
      "{out:?}"
    );
  }

  #[test]
  fn the_pipes_end_ends_the_loop_with_nothing_more_drawn() {
    let batches = vec![
      batch([Event::Level(Ok(level("which-key"))), Event::End(Ended::PipeClosed)]),
      batch([Event::Resize]),
    ];
    let (result, out) = drawn(batches, &[], Some(AREA));
    assert_eq!((result, out), (Ok(Ended::PipeClosed), String::new()));
  }

  #[test]
  fn a_resize_before_any_level_draws_nothing() {
    assert_eq!(
      drawn(vec![batch([Event::Resize])], &[], None),
      (Ok(Ended::PipeClosed), String::new())
    );
  }

  #[test]
  fn a_refused_level_is_reported_and_ends_the_loop_drawing_nothing_and_a_later_level_in_its_batch_does_not_hide_it() {
    for refused in [
      LevelError::VersionMismatch {
        found: VERSION + 1,
        expected: VERSION,
      },
      LevelError::Malformed("missing field `title` at line 1 column 13".to_owned()),
    ] {
      let batches = vec![batch([
        Event::Level(Err(refused.clone())),
        Event::Level(Ok(level("which-key"))),
      ])];
      assert_eq!(
        drawn(batches, &[], None),
        (Ok(Ended::Refused), Report::Refused(&refused).osc()),
        "{refused:?}"
      );
    }
  }

  #[test]
  fn a_refused_level_after_a_drawn_one_is_reported_with_no_frame_after_it() {
    let refused = LevelError::Malformed("missing field `desc` at line 1 column 79".to_owned());
    let size = box_size();
    let batches = vec![
      batch([Event::Level(Ok(level("which-key")))]),
      batch([Event::Level(Err(refused.clone())), Event::Resize]),
    ];
    let (result, out) = drawn(batches, &[size], Some(AREA));
    assert_eq!(result, Ok(Ended::Refused));
    let after_the_frame = out.rsplit_once(END).expect("the first level drawn").1;
    assert_eq!(after_the_frame, Report::Refused(&refused).osc());
  }

  #[test]
  fn a_batch_keeps_the_last_level_and_merges_resizes() {
    let merged = batch([
      Event::Level(Ok(level("first"))),
      Event::Resize,
      Event::Level(Ok(level("second"))),
      Event::Resize,
    ]);
    assert_eq!(merged.level, Some(Ok(level("second"))));
    assert!(merged.resize && merged.end.is_none());
  }

  #[test]
  fn the_queue_is_drained_whole_on_each_wake_up() {
    let (sender, events) = mpsc::sync_channel(QUEUE);
    for event in [Event::Level(Ok(level("which-key"))), Event::Resize, Event::Resize] {
      sender.send(event).expect("room in the queue");
    }
    drop(sender);
    let mut wake = wake(&events);
    let first = wake(None).expect("a batch");
    assert!(first.resize && first.level.is_some());
    assert!(wake(None).is_none());
  }

  /// The terminal as a test sees it: what was written, and whether it is in raw mode.
  #[derive(Clone, Default)]
  struct Recorded {
    written: Arc<Mutex<Vec<u8>>>,
    raw: Arc<AtomicBool>,
  }

  impl Write for Recorded {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
      self
        .written
        .lock()
        .unwrap_or_else(PoisonError::into_inner)
        .extend_from_slice(bytes);
      Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
      Ok(())
    }
  }

  impl Modes for Recorded {
    fn set_raw(&mut self, raw: bool) -> io::Result<()> {
      self.raw.store(raw, Ordering::SeqCst);
      Ok(())
    }
  }

  impl Recorded {
    fn text(&self) -> String {
      String::from_utf8(self.written.lock().unwrap_or_else(PoisonError::into_inner).clone()).expect("UTF-8")
    }
  }

  #[test]
  fn a_panic_mid_frame_still_restores_the_terminal() {
    let terminal = Recorded::default();
    let (out, modes) = (terminal.clone(), terminal.clone());
    let panicked = catch_unwind(AssertUnwindSafe(move || {
      let mut entered = Terminal::enter(out, modes).expect("the terminal enters its modes");
      queue!(entered.out(), BeginSynchronizedUpdate, Print("│ z  →  zo")).expect("a frame starts");
      panic!("a bug mid-frame");
    }));
    assert!(panicked.is_err());
    assert!(!terminal.raw.load(Ordering::SeqCst), "raw mode left on");
    assert!(
      terminal.text().ends_with("\x1b[?2026l\x1b[0m\x1b[?25h"),
      "{:?}",
      terminal.text()
    );
  }

  #[test]
  fn entering_hides_the_cursor_in_raw_mode() {
    let terminal = Recorded::default();
    let entered = Terminal::enter(terminal.clone(), terminal.clone()).expect("the terminal enters its modes");
    assert!(terminal.raw.load(Ordering::SeqCst));
    assert_eq!(terminal.text(), "\x1b[?25l");
    drop(entered);
    assert!(!terminal.raw.load(Ordering::SeqCst));
  }

  #[test]
  fn a_frame_written_whole_then_the_end_writes_no_second_end_of_update() {
    let terminal = Recorded::default();
    let mut entered = Terminal::enter(terminal.clone(), terminal.clone()).expect("the terminal enters its modes");
    let size = box_size();
    paint(
      entered.out(),
      Ask::Nothing,
      &frame(&level("which-key"), AREA, size),
      size,
    )
    .expect("the frame is written");
    drop(entered);
    let text = terminal.text();
    assert_eq!(text.matches(END).count(), 1, "{text:?}");
    assert!(text.ends_with(&format!("{END}\x1b[0m\x1b[?25h")), "{text:?}");
  }

  /// A pipe whose reader panics at its first read, as a bug in the reader would.
  struct PanickingPipe;

  impl io::Read for PanickingPipe {
    fn read(&mut self, _buffer: &mut [u8]) -> io::Result<usize> {
      panic!("a bug in the pipe's reader (this test's own panic)");
    }
  }

  #[test]
  fn a_panic_in_the_pipes_reader_ends_the_loop_and_the_terminal_is_restored() {
    let (sender, events) = mpsc::sync_channel(QUEUE);
    // The resizes' sender lives on, as in the binary: the loop must not wait on it.
    let resizes = sender.clone();
    forward_levels(PanickingPipe, sender);
    let terminal = Recorded::default();
    let (out, modes) = (terminal.clone(), terminal.clone());
    let (ended, ending) = mpsc::channel();
    // Bounded below: a loop that waits for ever fails the test instead of hanging it.
    thread::spawn(move || {
      let mut entered = Terminal::enter(out, modes).expect("the terminal enters its modes");
      let result = run(
        wake(&events),
        entered.out(),
        || unreachable!("no level came"),
        None,
        &mut None::<Ready<Counting>>,
      );
      drop(entered);
      let _ = ended.send(result.map_err(|error| error.to_string()));
    });
    let result = ending
      .recv_timeout(Duration::from_secs(10))
      .expect("the draw loop never ended after its reader panicked");
    drop(resizes);
    assert_eq!(result, Ok(Ended::ReaderPanicked));
    assert!(!terminal.raw.load(Ordering::SeqCst), "raw mode left on");
    assert_eq!(terminal.text(), "\x1b[?25l\x1b[0m\x1b[?25h");
  }

  /// Nine rows that pack into nine columns at `WIDE`, and into eight laid out again at the width of their own box.
  fn many_rows() -> Level {
    Level {
      version: VERSION,
      title: "which-key".to_owned(),
      sections: vec![Section {
        header: None,
        rows: (0..9)
          .map(|index| Row {
            key: format!("k{index}"),
            desc: format!("desc {index}"),
            group: index % 3 == 0,
          })
          .collect(),
      }],
    }
  }

  const WIDE: Size = Size {
    columns: 204,
    lines: 100,
  };

  /// Whether `out` draws each line of `framed` at the bottom right of a screen of size `screen`.
  fn draws_at_bottom_right(out: &str, framed: &Frame, screen: Size) -> bool {
    let left = screen.columns - framed.size.columns;
    let top = screen.lines - framed.size.lines;
    framed
      .lines
      .iter()
      .zip(top..)
      .all(|(line, row)| out.contains(&format!("\x1b[{};{}H{}", row + 1, left + 1, line.text())))
  }

  #[test]
  fn the_asking_write_draws_the_layout_the_box_was_asked_with() {
    let asked = frame(&many_rows(), WIDE, WIDE);
    assert_ne!(frame(&many_rows(), asked.wanted, asked.wanted).lines, asked.lines);
    let batches = vec![batch([Event::Level(Ok(many_rows()))]), batch([Event::Resize])];
    let (_, out) = drawn(batches, &[WIDE, asked.wanted], Some(WIDE));
    assert_eq!(
      out.matches(END).count(),
      1,
      "the resize answering the request draws nothing more"
    );
    assert!(draws_at_bottom_right(&out, &asked, asked.wanted), "{out:?}");
  }

  #[test]
  fn a_resize_to_an_overlay_narrower_than_the_box_draws_the_level_laid_out_again_to_fit_at_its_bottom_right() {
    let narrower = Size { columns: 40, lines: 10 };
    let batches = vec![batch([Event::Level(Ok(many_rows()))]), batch([Event::Resize])];
    let (_, out) = drawn(batches, &[WIDE, narrower], Some(WIDE));
    let redraw = out.split_once(END).expect("two updates").1;
    let fitted = frame(&many_rows(), WIDE, narrower);
    assert_eq!(fitted.size.columns, narrower.columns);
    assert!(draws_at_bottom_right(redraw, &fitted, narrower), "{redraw:?}");
    assert!(
      redraw.starts_with(&format!("{BEGIN}\x1b[2J")),
      "the screen is cleared first: {redraw:?}"
    );
  }
}
