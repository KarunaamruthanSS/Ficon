"""Shared fixtures.

The converter registry is global, so every test runs inside a snapshot of
it. Without that, a test that registers a made-up format leaves it in the
table and the next test sees it in `offconv formats`.
"""

import importlib.util
from pathlib import Path

import pytest
from PIL import Image

from offconv import registry


@pytest.fixture(autouse=True)
def clean_registry():
    with registry.isolated():
        yield


@pytest.fixture(autouse=True)
def restore_pillow_limit():
    """Pillow's pixel limit is global, and --max-pixels moves it."""
    saved = Image.MAX_IMAGE_PIXELS
    try:
        yield
    finally:
        Image.MAX_IMAGE_PIXELS = saved


@pytest.fixture
def png(tmp_path: Path) -> Path:
    """A small half-transparent PNG."""
    path = tmp_path / "sample.png"
    Image.new("RGBA", (120, 80), (200, 30, 30, 128)).save(path)
    return path


@pytest.fixture
def animated_gif(tmp_path: Path) -> Path:
    path = tmp_path / "moving.gif"
    frames = [
        Image.new("RGB", (20, 20), colour).convert("P")
        for colour in ((255, 0, 0), (0, 255, 0), (0, 0, 255))
    ]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    return path


@pytest.fixture
def geotagged_jpg(tmp_path: Path) -> Path:
    """A JPEG carrying the kind of EXIF a phone camera writes."""
    path = tmp_path / "holiday.jpg"
    image = Image.new("RGB", (60, 40), (10, 20, 30))
    exif = image.getexif()
    exif[0x010F] = "ACME"  # Make
    exif[0x8825] = {}  # GPS IFD
    image.save(path, exif=exif)
    return path


# --------------------------------------------------------------------------
# Making a missing optional library impossible to miss.
#
# Every library behind the document and HEIC conversions is optional, and
# the tests for them skip rather than fail so that a contributor without
# them can still run the suite. The cost is that a skip is quiet: pytest
# prints one "s" per test and a summary line that says "passed" in green,
# so a suite with a quarter of its tests inert looks indistinguishable
# from a healthy one. This reports what did not run, and why, every time.

# The optional modules each extra brings in, by import name.
OPTIONAL_EXTRAS = {
    "heic": ("pillow_heif",),
    "docs": ("pymupdf", "pdf2docx", "docx", "reportlab"),
}

# Written into the skip reasons of tests that need an extra, so they can
# be told apart from skips with an unrelated cause.
EXTRA_SKIP_MARKER = "extra"


def _absent(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is None
    except (ImportError, ValueError):  # a broken or namespace-shadowed install
        return True


def missing_extras() -> dict[str, list[str]]:
    """Which extras are not fully installed, and what each is missing."""
    found = {}
    for extra, modules in OPTIONAL_EXTRAS.items():
        absent = [name for name in modules if _absent(name)]
        if absent:
            found[extra] = absent
    return found


def pytest_report_header(config):
    """Say up front what will not be exercised."""
    missing = missing_extras()
    if not missing:
        return "optional extras: all installed"
    return [
        "optional extras MISSING: " + ", ".join(sorted(missing)),
        "  tests needing them will be skipped, not run",
    ]


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Repeat it at the end, where the pass count is read."""
    missing = missing_extras()
    if not missing:
        return

    skipped = [
        report
        for report in terminalreporter.stats.get("skipped", [])
        if EXTRA_SKIP_MARKER in str(getattr(report, "longrepr", ""))
    ]
    terminalreporter.write_sep("=", "NOT RUN: optional extras missing", red=True, bold=True)
    count = len(skipped)
    terminalreporter.write_line(
        f"{count} test{'' if count == 1 else 's'} did not run. "
        "The summary below counts only what did.",
        red=True,
    )
    for extra, absent in sorted(missing.items()):
        terminalreporter.write_line(f"  [{extra}] missing: {', '.join(absent)}")
    terminalreporter.write_line("")
    terminalreporter.write_line('  pip install -e ".[heic,docs,dev]"')
