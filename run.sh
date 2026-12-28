#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PY=""
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python not found. Install Python 3.10+ and add to PATH."; exit 1
fi
if [ ! -d "venv" ]; then
  $PY -m venv venv
fi
source venv/bin/activate 2>/dev/null || . venv/Scripts/activate
pip install -r requirements.txt
python seed.py
python run.py
