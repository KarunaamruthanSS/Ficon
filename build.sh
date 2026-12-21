#!/usr/bin/env sh
# Builds dist/offconv, a single file for Linux that needs no Python installed.
# Uses offconv.spec to strip unused PyMuPDF 2.x ML models, onnxruntime,
# OpenCV's FFmpeg video codec library, debug symbols, and dev tools.
set -e

python3 -m pip install -e ".[heic,docs]" "pyinstaller>=6"
python3 -m PyInstaller --clean --noconfirm offconv.spec

echo
echo "Done. Your file is dist/offconv"
