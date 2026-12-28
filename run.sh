#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PY="/c/Users/SamsulArifin/AppData/Local/Programs/Python/Python312/python.exe"
if [ ! -x "$PY" ]; then
  for c in python3 python py; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ] || [ ! -x "$PY" ] && ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python not found. Add Python to PATH."; exit 1
fi
cd "$(dirname "$0")"
if [ ! -d "venv" ]; then
  "$PY" -m venv venv
fi
if [ -f "venv/Scripts/activate" ]; then
  source venv/Scripts/activate
elif [ -f "venv/bin/activate" ]; then
  source venv/bin/activate
fi
python -m pip install -r requirements.txt
python seed.py
python run.py
