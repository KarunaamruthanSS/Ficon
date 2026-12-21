@echo off
rem Builds dist\offconv.exe, a single file that needs no Python installed.
rem Run this on Windows from the project folder.
rem
rem Uses offconv.spec to strip unused PyMuPDF 2.x ML models, onnxruntime,
rem OpenCV's FFmpeg video DLL, and dev tools, bringing the single-file .exe
rem from ~170MB down to ~85-95MB (or ~65-75MB if UPX is on PATH).

python -m pip install --upgrade pip
python -m pip install -e ".[heic,docs]" "pyinstaller>=6"
python -m PyInstaller --clean --noconfirm offconv.spec

echo.
echo Done. Your file is dist\offconv.exe
