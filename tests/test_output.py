"""Tests for terminal output.

What matters here is not how pretty a line is but that decoration never
reaches something that cannot read it: a redirected file, a legacy code
page, or a user who asked for no colour.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from offconv import output


class Stream(io.StringIO):
    """A StringIO that can claim an encoding and a terminal, as a console does."""

    def __init__(self, encoding: str = "utf-8", tty: bool = False) -> None:
        super().__init__()
        self._encoding = encoding
        self._tty = tty

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return self._encoding

    def isatty(self) -> bool:
        return self._tty


@pytest.fixture(autouse=True)
def no_colour_env(monkeypatch):
    """Keep the test run's own environment out of the colour decision."""
    for name in ("NO_COLOR", "FORCE_COLOR", "TERM"):
        monkeypatch.delenv(name, raising=False)


def printer(**kwargs) -> tuple[output.Printer, Stream, Stream]:
    out = Stream(**kwargs)
    err = Stream(**kwargs)
    return output.Printer(out=out, err=err), out, err


@pytest.mark.parametrize(
    "count, expected",
    [
        (0, "0 B"),
        (999, "999 B"),
        (1024, "1.0 KB"),
        (10 * 1024, "10 KB"),
        (1536 * 1024, "1.5 MB"),
    ],
)
def test_sizes_read_as_sizes(count: int, expected: str):
    assert output.human_size(count) == expected


def test_no_escape_codes_when_not_a_terminal():
    """Redirected into a file, the output has to be plain text."""
    report, out, _ = printer(tty=False)
    report.success(Path("a.png"), Path("a.jpg"), (2048, 1024), [])
    assert "\x1b" not in out.getvalue()


def test_colour_when_a_terminal():
    report, out, _ = printer(tty=True)
    report.success(Path("a.png"), Path("a.jpg"), None, [])
    assert "\x1b[32m" in out.getvalue()


def test_no_color_env_wins_over_a_terminal(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "")  # set to anything at all, per no-color.org
    report, out, _ = printer(tty=True)
    report.success(Path("a.png"), Path("a.jpg"), None, [])
    assert "\x1b" not in out.getvalue()


def test_force_color_env_wins_over_a_pipe(monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    report, out, _ = printer(tty=False)
    report.success(Path("a.png"), Path("a.jpg"), None, [])
    assert "\x1b[32m" in out.getvalue()


def test_dumb_terminal_gets_no_colour(monkeypatch):
    monkeypatch.setenv("TERM", "dumb")
    report, out, _ = printer(tty=True)
    report.success(Path("a.png"), Path("a.jpg"), None, [])
    assert "\x1b" not in out.getvalue()


def test_legacy_code_page_falls_back_to_ascii():
    """A console that cannot encode the glyphs must not be sent them.

    cp1252 is still what a Windows console can be left on, and encoding a
    tick to it raises rather than printing something approximate.
    """
    report, out, _ = printer(encoding="cp1252")
    assert not report.fancy
    report.success(Path("a.png"), Path("a.jpg"), (2048, 1024), [])
    text = out.getvalue()
    assert "ok" in text and "->" in text
    text.encode("cp1252")  # the real test: this must not raise


def test_utf8_console_gets_the_glyphs():
    report, out, _ = printer(encoding="utf-8")
    assert report.fancy
    report.success(Path("a.png"), Path("a.jpg"), None, [])
    assert "✓" in out.getvalue()


def test_a_note_stays_with_the_file_it_belongs_to():
    """One file's result and its warning go to one stream, in order."""
    report, out, err = printer()
    report.success(Path("a.gif"), Path("a.png"), None, ["kept frame 1 of 3"])
    lines = out.getvalue().splitlines()
    assert "a.gif" in lines[0]
    assert "kept frame 1 of 3" in lines[1]
    assert err.getvalue() == ""


def test_a_failure_and_its_reason_go_to_stderr():
    report, out, err = printer()
    report.failure(Path("broken.png"), "not a readable image")
    lines = err.getvalue().splitlines()
    assert "broken.png" in lines[0]
    assert "not a readable image" in lines[1]
    assert out.getvalue() == ""


def test_quiet_keeps_warnings_but_names_their_file():
    """With no result line above it, a note has to carry its own name."""
    report, out, err = printer()
    report.quiet = True
    report.success(Path("holiday/a.gif"), Path("a.png"), None, ["EXIF GPS dropped"])
    assert out.getvalue() == ""
    assert "a.gif" in err.getvalue()
    assert "EXIF GPS dropped" in err.getvalue()


def test_one_file_keeps_its_whole_path():
    """There is nothing to align a single record against, so nothing is cut."""
    report, out, _ = printer()
    long_path = Path("some/quite/deeply/nested/folder/structure/photograph.png")
    report.plan([long_path], "jpg")
    report.success(long_path, Path("photograph.jpg"), None, [])
    assert str(long_path) in out.getvalue()


def test_a_batch_lines_up_on_one_column():
    report, out, _ = printer()
    files = [Path("short.png"), Path("a/much/longer/name.png")]
    report.plan(files, "jpg")
    for src in files:
        report.success(src, src.with_suffix(".jpg"), None, [])
    # The arrow is the column, so it has to land in the same place.
    lines = out.getvalue().splitlines()
    arrows = [line.index(report.arrow) for line in lines if report.arrow in line]
    assert len(set(arrows)) == 1


def test_shorten_keeps_the_file_name_visible():
    report, _, _ = printer()
    short = report.shorten("a/very/long/path/to/a/particular/photograph.png", 24)
    assert len(short) == 24
    assert short.endswith("photograph.png")


def test_an_empty_family_says_how_to_get_it():
    """A missing group reads as a missing feature unless explained."""
    report, out, _ = printer()
    report.formats(
        [("Images", [("png", ["jpg"])]), ("Documents", [])],
        [("pdf", "docx", "pymupdf, pdf2docx")],
    )
    text = out.getvalue()
    assert "png" in text
    assert "Documents: none available" in text
    assert "pdf" in text and "docx" in text
    assert "needs pymupdf, pdf2docx" in text
    assert "offconv[docs]" in text


def test_a_partial_install_still_lists_what_is_missing():
    """The case the old table hid: the family is present but incomplete.

    With pymupdf alone, pdf has a target beside it and the group is not
    empty, so nothing used to hint that pdf to docx exists at all.
    """
    report, out, _ = printer()
    report.formats(
        [("Images", [("png", ["jpg"])]), ("Documents", [("pdf", ["txt"])])],
        [("pdf", "docx", "pdf2docx")],
    )
    text = out.getvalue()
    assert "none available" not in text
    assert "Not installed" in text
    assert "needs pdf2docx" in text


def test_no_conversions_at_all_is_said_plainly():
    report, out, _ = printer()
    report.formats([("Images", []), ("Documents", [])])
    assert "No conversions available." in out.getvalue()


def test_progress_is_only_for_a_terminal():
    """A progress line redrawn into a log file would just be noise."""
    report, _, err = printer(tty=False)
    report.progress(1, 10, "a.png")
    assert err.getvalue() == ""


def test_progress_is_erased_before_anything_lasting():
    report, _, err = printer(tty=True)
    report.progress(1, 10, "a.png")
    assert "[1/10]" in err.getvalue()
    report.failure(Path("b.png"), "nope")
    # The record must start on a clean line, not beside the counter.
    assert err.getvalue().rindex("\x1b[2K") < err.getvalue().rindex("b.png")
