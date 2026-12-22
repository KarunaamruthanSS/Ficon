# PyInstaller build specification for the single-file ficon binary.
#
# Shared by build_exe.bat, build.sh, and .github/workflows/build.yml so
# every build strips the same unused weight:
#
# * PyMuPDF 2.x ships ~49 MB of .onnx layout/table ML models, .lib import
#   libraries, and pulls in onnxruntime/networkx/pymupdf4llm -- none of
#   which ficon uses (it only reads PDFs and extracts text/page counts).
# * opencv-python-headless ships a ~39 MB FFmpeg video codec DLL
#   (opencv_videoio_ffmpeg*.dll) that pdf2docx never touches.
# * Pillow's AVIF plugin (_avif), lxml.objectify, pdf2docx's fire CLI,
#   type stubs (.pyi), and dev/test packages are unused at runtime.

from __future__ import annotations

import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas: list[tuple[str, str]] = []
binaries: list[tuple[str, str]] = []
hiddenimports: list[str] = ["pymupdf", "fitz"]

# pillow-heif is small and needs its native libheif binary collected cleanly.
heif_datas, heif_binaries, heif_hidden = collect_all("pillow_heif")
datas += heif_datas
binaries += heif_binaries
hiddenimports += heif_hidden

# Collect pdf2docx submodules (excluding its unused Tkinter GUI).
hiddenimports += collect_submodules(
    "pdf2docx",
    filter=lambda name: not name.startswith("pdf2docx.gui"),
)

# Packages pulled in transitively or present in the build environment
# that ficon never imports at runtime.
EXCLUDES = [
    # PyMuPDF 2.x ML layout / LLM extras
    "onnxruntime",
    "networkx",
    "pymupdf4llm",
    "pymupdf_layout",
    "pymupdf.layout",
    "yaml",
    "psutil",
    "tabulate",
    "google",
    "protobuf",
    "flatbuffers",
    # pdf2docx GUI-only dependency
    "pdf2docx.gui",
    # Unused native extensions in Pillow and lxml
    "PIL._avif",
    "PIL.AvifImagePlugin",
    "lxml.objectify",
    "lxml.html",
    "lxml.isoschematron",
    "bs4",
    # Unused GUI, test, dev, and scientific packages
    "tkinter",
    "_tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "test",
    "pytest",
    "mypy",
    "ruff",
    "pip",
    "setuptools",
    "pkg_resources",
    "matplotlib",
    "scipy",
    "pandas",
    "torch",
    "torchaudio",
    "torchvision",
    "sklearn",
    "IPython",
    "jupyter",
    "PySide6",
    "PyQt5",
    "PyQt6",
]


def _drop_unused(entries: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """Strip unused models, link-time libs, video codecs, and stub/source files."""
    kept: list[tuple[str, str, str]] = []
    for dest, src, kind in entries:
        norm = dest.replace("\\", "/").lower()
        name = norm.rsplit("/", 1)[-1]
        if (
            # PyMuPDF 2.x ML models and C/C++ development headers/import libs
            norm.startswith("pymupdf/layout/")
            or norm.startswith("pymupdf/mupdf-devel/")
            or name.endswith((".onnx", ".lib", ".pdb", ".pyi"))
            # OpenCV FFmpeg video codec library (pdf2docx only uses 2D image ops)
            or name.startswith("opencv_videoio_ffmpeg")
            # Unused Pillow AVIF plugin binary if picked up via dynamic-lib scan
            or name.startswith("_avif.")
            # Unused fontTools C source files
            or (norm.startswith("fonttools/") and name.endswith(".c"))
        ):
            continue
        kept.append((dest, src, kind))
    return kept


a = Analysis(
    ["run.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    # Keep optimize=0 because pdf2docx uses `assert` inside a try/except
    # block for font filtering (pdf2docx/font/Fonts.py).
    optimize=0,
)

a.datas = _drop_unused(a.datas)
a.binaries = _drop_unused(a.binaries)
a.pure = [
    entry
    for entry in a.pure
    if not entry[0].startswith(("pymupdf.layout", "pymupdf4llm", "pymupdf_layout"))
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ficon",
    debug=False,
    bootloader_ignore_signals=False,
    # Strip debug symbols on Linux/macOS; leave off on Windows MSVC DLLs.
    strip=(sys.platform != "win32"),
    # Uses UPX automatically only when UPX is installed on PATH.
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version="windows_version.txt" if sys.platform == "win32" else None,
)
