# Changelog

## Unreleased

### Changed

- Renamed the Python package, CLI command, and built binaries from
  `offconv` to `ficon` (`ficon.exe`, `ficon`, `ficon.spec`).
- Embedded Windows PE version metadata (`windows_version.txt`) into
  `ficon.exe` and added an optional Authenticode signing step in CI
  when `WINDOWS_CERT_PFX` and `WINDOWS_CERT_PASSWORD` secrets are set.

### Fixed

- A conversion whose optional libraries are missing now names them. The
  install hint used to appear only when a format could convert to
  nothing at all, so a partial install got the terse message instead:
  with pymupdf but not pdf2docx, `--to docx` on a PDF said "cannot
  convert pdf to docx (can do: txt)", which reads as a conversion
  offconv does not support rather than one library away. The registry
  now records known conversions it has no library for, alongside the
  ones it can do, and `offconv formats` lists them under "Not
  installed" with what each one needs. A partial install is the case
  this was least visible in: pdf still appeared in the table with a
  target beside it.
- `tests/test_registry.py` filled the registry only as a side effect of
  another test module importing the converters, so running that file on
  its own, or one test from it, failed. It imports them itself now.
- A missing optional library no longer hides the tests for it. The 37
  document tests sat behind a module-level `importorskip`, which aborts
  the import before anything is collected, so pytest reported them as a
  single skip: `120 passed, 2 skipped` on a machine where a quarter of
  the suite never ran, indistinguishable from a healthy result. They are
  marked rather than skipped wholesale now, so all 158 tests are
  collected and the summary reads `120 passed, 38 skipped`. The run also
  says in its header, and again at the end, which extras are missing and
  how many tests that cost. The exit status is still zero, because the
  point is to let someone run the suite without every optional library,
  not to tell them off for it.

### Changed

- Everything about one file now goes to one stream. A result and the
  warning belonging to it used to be split across stdout and stderr,
  which meant that redirecting either one separated them, and that with
  both pointed at a terminal the unbuffered failures raced ahead of the
  buffered successes: a piped batch could list every failure before the
  first result. Successes and their notes go to stdout, failures and
  their reasons to stderr, each flushed in order.
- Results line up in columns, carry the size before and after, and end
  with a count and how long the batch took. Long paths lose their middle
  rather than the file name at the end; a single file keeps its path
  whole, since there is nothing to line it up against.
- Colour and the tick, cross and arrow glyphs when the output is a
  terminal that can take them. Redirected to a file or a pipe, the output
  is plain ASCII with no escape codes. `NO_COLOR` turns colour off and
  `FORCE_COLOR` turns it on, and a console on a legacy code page such as
  cp1252 falls back to `ok`, `FAIL` and `->` rather than failing to
  encode a glyph part way through a batch. Windows consoles that start
  with escape sequences switched off are asked to turn them on.
- A batch of more than one file shows a progress counter while it runs,
  on a line that is erased rather than left behind, and only when the
  output is a terminal.
- `offconv formats` groups its table by kind of file instead of printing
  one flat list, and says so when a whole family is unavailable because
  its optional libraries are not installed. An empty group previously
  just vanished, which read as a missing feature.
- `--quiet` still reports warnings. It silences the results, but a note
  means something was altered or dropped, and that was too easy to lose;
  those now go to stderr carrying their file name, leaving stdout empty.

## 1.1.0

### Added

- PDF to DOCX and DOCX to PDF, the two conversions this version is for,
  plus PDF to TXT, TXT to PDF and DOCX to TXT. Everything chains, so
  `--to docx` works from a photo as well: HEIC to PNG to PDF to DOCX.
- DOCX to PDF picks its engine when it runs. LibreOffice does it when
  `soffice` is on PATH or in the usual place on Windows or macOS, and the
  result is laid out the way Word would. Without it, python-docx and
  reportlab redraw the document: text, headings, bold and italic, bullet
  lists, tables and inline pictures survive, and the page layout is
  reflowed into one column. The result says which engine ran, because
  only the first is a faithful copy.
- A new `docs` extra holds the libraries for all of this. Like `heic`,
  it is optional: without it the conversions are not registered,
  `offconv formats` does not offer them, and the rest of the tool is
  unaffected.
- `--max-pages`, for documents with more pages than the default budget
  of 5,000.
- DOCX is detected by looking inside the zip for `word/document.xml`,
  rather than trusting the extension. A zip that is not a document it
  recognises is reported as unrecognised instead of being handed to a
  document parser, so a renamed .xlsx or .jar cannot get in that way.
- The pre-2007 .doc format is named when it is seen, so the refusal says
  what the file actually is instead of failing somewhere inside a parser.

### Safety

- A .docx is a zip, and a zip can claim to expand to far more than it
  contains. The central directory is read and the claimed sizes added up
  before anything is extracted, and an archive over 1GiB unpacked, over
  200x its packed size, or holding more than 10,000 parts is refused.
- PDFs are refused on their page count, read from the document index
  before any page is parsed or rendered.
- A password-protected PDF is refused rather than being probed.
- Plain text is read whole, so it has a ceiling of its own at 64MB.
- LibreOffice is run with a throwaway user profile, with the document
  staged under a fixed plain name so that a file called `--convert-to`
  cannot be read as an option, and with a timeout, so a soffice that
  hangs does not hang offconv with it.

### Fixed

- Bullet lists came out of DOCX to PDF empty. reportlab's `ListFlowable`
  keeps the list it is handed rather than copying it, so clearing that
  list to start the next group silently emptied the finished one.
- pdf2docx's progress log and PyMuPDF's `fitz` deprecation notice no
  longer appear in offconv's output. pdf2docx logs through the root
  logger, so it is filtered by the module its records come from, which
  leaves a host application's own logging alone.

### Internal

- CI installs the `docs` extra, so the document conversions are actually
  exercised rather than skipped, and each built binary is made to convert
  a file as well as print its help — the document libraries are the ones
  most likely to be missed by a bundle, and `--help` would not notice.
- The Linux single file is built in CI alongside the Windows .exe, which
  the README had been describing for a while before it was true. Both are
  attested and attached to a tagged release.
- The release job publishes with the GitHub CLI instead of a third-party
  action, so the only actions holding `contents: write` are first-party
  ones, and `.github/dependabot.yml` now exists to watch the decoders and
  the actions. Both were described in the 1.0.0 notes below before they
  were configured.

## 1.0.0

### Safety

- Images are now measured from their header and refused if they claim
  more pixels than the budget allows, before any pixel data is read.
  Pillow on its own only warns across part of that range and decodes the
  file anyway, so a 68-byte PNG claiming 40000x40000 could commit
  gigabytes of memory. `--max-pixels` raises the budget for genuinely
  large scans, and moves Pillow's own limits with it.
- Only the formats offconv claims to read are offered to a decoder, so a
  hostile file cannot reach an unrelated Pillow plugin.
- `--overwrite` refuses a destination that is a symlink or has a second
  name on disk, rather than writing through it to a file elsewhere.
- Output names are claimed with an exclusive create instead of an
  `exists()` check followed by a write, so a file that appears in between
  cannot be destroyed.
- EXIF, including GPS position and camera serial number, is dropped
  unless `--keep-metadata` is passed.
- `--jobs` is capped, since each worker may hold a whole decoded image.
- File type detection no longer calls anything starting with `BM` a
  bitmap; the declared header length is checked too.

### Fixed

- A file named twice, or named alongside the folder containing it, was
  converted once per mention and produced `photo.jpg`, `photo (1).jpg`
  and `photo (2).jpg` from a single original.
- `--jobs 0` crashed with a stack trace. `--quality 9999` was accepted
  silently. `--resize 0x0` failed with "division by zero". All bad
  arguments are now a usage message and exit code 2.
- A failed conversion no longer leaves an empty file where the result
  would have gone.
- Converting a multi-frame GIF or TIFF into a single-image format kept
  frame one silently; it now says so.
- Icon sizes are chosen from the shorter side of the image, so a wide,
  short picture is no longer stretched into a square.
- The image file handle is closed even when EXIF rotation replaced the
  image object.
- `--quiet` was documented but did not exist.
- `--to photo.png` reported "cannot convert jpg to photo.png", echoing a
  file name back as though it were an unknown format. It now says `--to`
  takes a format, suggests the one from the extension, and points at
  `--out` for choosing a folder. Spellings like `.PNG`, `JPEG` and `tif`
  are still accepted.
- Double-clicking the .exe opened a console window that closed before
  anything could be read. It now says what the program is, shows the
  help, and waits for a key — but only when Explorer gave it the window,
  so a terminal, a pipe or a test runner is never made to wait.

### Internal

- Route finding walks an adjacency index instead of rescanning every
  registered pair for every node.
- `Options` validates itself, so a GUI or library caller cannot reach a
  converter with nonsense values.
- Per-file conversion notes no longer share one mutable `extra` dict
  across every worker in a batch.
- `registry.isolated()` lets a test register a format without leaving it
  in the global table for every later test.
- Tests split by subject, and raised from 15 to 76.
- Ruff and mypy configured, and run in CI ahead of the build.
- CI is read-only by default; write access is scoped to the tag-triggered
  release job. Releases are published with the GitHub CLI rather than a
  third-party action, carry SHA-256 checksums, and are attested.
- Dependabot watches Pillow and the CI actions.
