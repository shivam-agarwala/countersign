#!/bin/sh
# Starts Countersign on this computer: sh start.sh
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3.13 || command -v python3.12 || command -v python3) || { echo "Install Python 3.12 or later from python.org first."; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "This needs Python 3.12 or later. You have $("$PY" --version). Get it from python.org."; exit 1; }
command -v tesseract >/dev/null || echo "Note: Tesseract is missing, so scans and photos cannot be read. Mac: brew install tesseract. Linux: sudo apt install tesseract-ocr"
[ -d .venv ] || { echo "First start: setting up, about a minute."; "$PY" -m venv .venv || exit 1; }
.venv/bin/pip install -q -r requirements.txt || exit 1
echo "Vendor portal:  http://localhost:${PORT:-8000}
Team dashboard: http://localhost:${PORT:-8000}/team   (press Ctrl+C to stop)"
exec .venv/bin/uvicorn app.main:app --port "${PORT:-8000}" --log-level warning
