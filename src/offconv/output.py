"""How the tool talks to a terminal: colour, alignment and progress.

Kept apart from cli.py because what offconv says is a separate concern
from what it does, and because a GUI or another program using offconv as
a library has no use for any of it.

Two rules shape everything here:

* Everything about one file goes to one stream. A result on stdout and
  its warning on stderr look unrelated the moment either is redirected,
  and interleave unpredictably when both are the terminal.
* Decoration is for terminals only. Piped into a file or another program,
  the output is plain ASCII-safe text with no escape codes, because that
  is what anything reading it can parse.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import TextIO

# Written to stderr to wipe the transient progress line.
_CLEAR = "\r\x1b[2K"

_CODES = {
    "green": "\x1b[32m",
    "red": "\x1b[31m",
    "yellow": "\x1b[33m",
    "cyan": "\x1b[36m",
    "dim": "\x1b[2m",
    "bold": "\x1b[1m",
}
_RESET = "\x1b[0m"

# Probed together: a console that cannot encode one of these cannot be
# trusted with any of them, and a half-ASCII table is worse than a plain
# one.
_FANCY = "✓✗→·…"

_vt_enabled = False


def _enable_windows_vt() -> None:
    """Ask a Windows console to interpret ANSI escapes rather than print them.

    Windows Terminal does this already, but conhost.exe -- still what a
    double-clicked program gets -- starts with it off, and without this
    the colour codes show up literally as garbage like <-[32m.
    """
    global _vt_enabled
    if _vt_enabled or sys.platform != "win32":
        return
    _vt_enabled = True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        for handle_id in (-11, -12):  # stdout, stderr
            handle = kernel32.GetStdHandle(handle_id)
            mode = ctypes.c_uint()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:  # noqa: S110 - no console, no ctypes, an unusual host
        # Nothing to report and nowhere to report it: failing to turn
        # on escape codes just means the output goes out undecorated.
        pass


def _is_tty(stream: TextIO) -> bool:
    try:
        return bool(stream.isatty())
    except Exception:  # a stand-in stream with no isatty, as in tests
        return False


def supports_colour(stream: TextIO) -> bool:
    """Whether to colour this particular stream.

    Asked per stream, because `offconv convert ... > log.txt` leaves
    stderr a terminal while stdout is a file, and each should get what
    suits it. NO_COLOR and FORCE_COLOR follow the informal convention at
    no-color.org: set to anything at all, including the empty string.
    """
    if "NO_COLOR" in os.environ:
        return False
    if "FORCE_COLOR" in os.environ:
        return True
    if os.environ.get("TERM") == "dumb":
        return False
    return _is_tty(stream)


def supports_fancy(stream: TextIO) -> bool:
    """Whether this stream's encoding can carry the tick and arrow glyphs.

    A Windows console still running a legacy code page raises on these
    rather than printing them, which would turn a cosmetic touch into a
    crash in the middle of a batch.
    """
    encoding = getattr(stream, "encoding", None)
    if not encoding:
        return False
    try:
        _FANCY.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def human_size(count: int) -> str:
    """A byte count as something readable: 310 KB, 1.2 MB."""
    if count < 1000:
        return f"{count} B"
    size = float(count)
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1024
        if size < 1000:
            # One decimal below 10 (1.2 MB), none above (310 KB), so the
            # column stays narrow without losing the useful digit.
            return f"{size:.1f} {unit}" if size < 10 else f"{size:.0f} {unit}"
    return f"{size:.0f} PB"


class Printer:
    """Writes the running account of a conversion batch."""

    def __init__(
        self,
        out: TextIO | None = None,
        err: TextIO | None = None,
        quiet: bool = False,
    ) -> None:
        self.out = out if out is not None else sys.stdout
        self.err = err if err is not None else sys.stderr
        self.quiet = quiet
        _enable_windows_vt()
        self._colour = {
            id(self.out): supports_colour(self.out),
            id(self.err): supports_colour(self.err),
        }
        self.fancy = supports_fancy(self.out) and supports_fancy(self.err)
        self.width = shutil.get_terminal_size(fallback=(80, 24)).columns
        # Progress needs somewhere it can also erase, and it must not
        # scribble over output being read on the same screen.
        self.show_progress = not quiet and _is_tty(self.err) and self._colour[id(self.err)]
        self._progress_shown = False
        self._column = 0
        self._result = 0

        self.tick = "✓" if self.fancy else "ok"
        self.cross = "✗" if self.fancy else "FAIL"
        self.warn = "!" if self.fancy else "note"
        self.arrow = "→" if self.fancy else "->"
        self.dot = "·" if self.fancy else "-"
        self.ellipsis = "…" if self.fancy else "..."
        # The ASCII words differ in length ("ok" against "FAIL"), and an
        # unpadded marker would shunt every path along by two columns and
        # undo the alignment. The glyphs are all one wide, so this is a
        # no-op for them.
        self._marker = max(len(self.tick), len(self.cross), len(self.warn))

    # -- plumbing ---------------------------------------------------

    def _paint(self, text: str, colour: str, stream: TextIO) -> str:
        if not self._colour.get(id(stream)):
            return text
        return f"{_CODES[colour]}{text}{_RESET}"

    def _write(self, text: str, stream: TextIO) -> None:
        self._clear_progress()
        stream.write(text + "\n")
        # Flushed per record so that stdout and stderr stay in the order
        # they were written when both are pointed at one terminal.
        stream.flush()

    def shorten(self, text: str, limit: int) -> str:
        """Trim the middle out of an overlong path, keeping the file name.

        The name is the part being looked for; the folders above it are
        what can be guessed from context.
        """
        if limit <= 0 or len(text) <= limit:
            return text
        room = limit - len(self.ellipsis)
        if room < 2:
            return text[-limit:]
        head = room // 3
        return f"{text[:head]}{self.ellipsis}{text[-(room - head):]}"

    # -- the batch --------------------------------------------------

    def plan(self, sources: list[Path], target: str, out_dir: Path | None = None) -> None:
        """Fix the column the records line up on, and say what is coming."""
        # One file has nothing to line up with, so it keeps its path
        # whole; a column exists only to make a list scannable. Zero
        # means no padding and no trimming.
        if len(sources) < 2:
            self._column = 0
            self._result = 0
            return
        longest = max(len(str(path)) for path in sources)
        # Capped so the source never crowds out the result and the sizes
        # to its right, but given the room a wide terminal offers.
        self._column = min(longest, max(20, self.width - 40))
        # The result names are not known yet, so the width is taken from
        # what they will be called, written the same way success() will
        # write them. A name already taken gains a "(2)" and overruns it,
        # which only costs that one row its padding.
        def planned(path: Path) -> int:
            name = f"{path.stem}.{target}"
            if out_dir is not None and out_dir != path.parent:
                name = str(out_dir / name)
            return len(name)

        self._result = min(max(planned(path) for path in sources), 32)
        if self.quiet:
            return
        count = self._paint(str(len(sources)), "bold", self.out)
        self._write(f"Converting {count} files to {target}\n", self.out)

    def progress(self, done: int, total: int, name: str) -> None:
        if not self.show_progress or total < 2:
            return
        label = self.shorten(name, max(10, self.width - 20))
        self.err.write(f"{_CLEAR}[{done}/{total}] {label}")
        self.err.flush()
        self._progress_shown = True

    def finish(self) -> None:
        """Take the progress line down, so nothing transient is left behind."""
        self._clear_progress()

    def _clear_progress(self) -> None:
        if self._progress_shown:
            self.err.write(_CLEAR)
            self.err.flush()
            self._progress_shown = False

    def success(
        self,
        src: Path,
        dst: Path,
        sizes: tuple[int, int] | None,
        notes: list[str],
    ) -> None:
        """One converted file, with its notes kept underneath it."""
        if self.quiet:
            # Nothing is printed on success, but a note means something
            # was altered or dropped, and that should not vanish just
            # because the user asked for less chatter. It goes to stderr
            # carrying its file name, since there is no line above it to
            # belong to.
            for note in notes:
                self._write(f"{self.warn} {src}: {note}", self.err)
            return

        glyph = (self.warn if notes else self.tick).ljust(self._marker)
        colour = "yellow" if notes else "green"
        # Shown as a bare name when the result landed beside the
        # original, because then the folder is already on the line.
        shown = dst.name if dst.parent == src.parent else str(dst)
        left = self.shorten(str(src), self._column).ljust(self._column)
        line = f"  {self._paint(glyph, colour, self.out)}  {left}  {self.arrow}  {shown}"
        if sizes:
            before, after = sizes
            change = f"{human_size(before)} {self.arrow} {human_size(after)}"
            # Padded here rather than above so that a row without sizes
            # does not carry a stretch of trailing blanks.
            line += " " * max(1, self._result - len(shown)) + "   "
            line += self._paint(change, "dim", self.out)
        self._write(line, self.out)
        for note in notes:
            self._write(self._paint(f"        {note}", "dim", self.out), self.out)

    def failure(self, src: Path, error: str) -> None:
        """One file that could not be converted, with its reason underneath."""
        glyph = self._paint(self.cross.ljust(self._marker), "red", self.err)
        left = self.shorten(str(src), self._column)
        self._write(f"  {glyph}  {left}", self.err)
        self._write(self._paint(f"        {error}", "dim", self.err), self.err)

    def summary(self, done: int, failed: int, seconds: float) -> None:
        if self.quiet or done + failed < 2:
            return
        parts = [self._paint(f"{done} converted", "green" if done else "dim", self.out)]
        if failed:
            parts.append(self._paint(f"{failed} failed", "red", self.out))
        parts.append(f"{seconds:.1f}s")
        self._write(f"\n  {f' {self.dot} '.join(parts)}", self.out)

    def error(self, text: str) -> None:
        """A problem with the request itself, not with any one file."""
        self._write(f"offconv: {text}", self.err)

    # -- the formats table ------------------------------------------

    def formats(
        self,
        groups: list[tuple[str, list[tuple[str, list[str]]]]],
        unavailable: list[tuple[str, str, str]] | None = None,
    ) -> None:
        """What converts into what, grouped by kind of file."""
        rows = [row for _, group in groups for row in group]
        if not rows:
            self._write("No conversions available.", self.out)
            self._unavailable(unavailable or [])
            return
        missing = [title for title, group in groups if not group and title != "Other"]
        column = max(len(name) for name, _ in rows)
        first = True
        for title, group in groups:
            if not group:
                continue
            if not first:
                self._write("", self.out)
            first = False
            self._write(self._paint(title, "bold", self.out), self.out)
            for name, targets in group:
                shown = self._paint(name.ljust(column), "cyan", self.out)
                self._write(f"  {shown}  {self.arrow}  {', '.join(targets)}", self.out)
        # A whole family missing reads as a feature offconv does not have,
        # when in fact the optional libraries for it are simply absent.
        for title in missing:
            hint = f"\n{title}: none available."
            self._write(self._paint(hint, "dim", self.out), self.out)
        self._unavailable(unavailable or [])

    def _unavailable(self, rows: list[tuple[str, str, str]]) -> None:
        """Conversions offconv knows about but has no library for.

        Listed rather than left out, because a partial install is the
        case where this is least obvious: with pymupdf alone, pdf appears
        in the table above with a target beside it, and nothing says that
        the conversion someone came for is a pip command away.
        """
        if not rows:
            return
        self._write(self._paint("\nNot installed", "bold", self.out), self.out)
        column = max(len(f"{src} {self.arrow} {dst}") for src, dst, _ in rows)
        for src, dst, needs in rows:
            pair = f"{src} {self.arrow} {dst}".ljust(column)
            self._write(f"  {pair}   {self._paint(f'needs {needs}', 'dim', self.out)}", self.out)
        self._write(
            self._paint('\nGet them all with: pip install "offconv[docs]"', "dim", self.out),
            self.out,
        )
