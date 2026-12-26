#!/bin/sh
# Panther Clip : installe ce qu'il faut au premier lancement, puis ouvre l'outil.
cd "$(dirname "$0")" || exit 1
PY=""
for p in python3.13 python3.12 python3.11 python3.14 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then echo "Python 3.11 ou plus récent est nécessaire : https://www.python.org/downloads/"; exit 1; fi
[ -d .venv ] || "$PY" -m venv .venv || exit 1
if ! cmp -s requirements.txt .venv/installe.txt; then
  echo "Installation (quelques minutes, une seule fois)..."
  .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r requirements.txt || exit 1
  cp requirements.txt .venv/installe.txt
fi
exec .venv/bin/python -m pantherclip "$@"
