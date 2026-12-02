#!/bin/bash
# ./run-canopy.sh [mock|live]
MODE="${1:-mock}"
if [ "$MODE" != "mock" ] && [ "$MODE" != "live" ]; then
  echo "Usage: $0 [mock|live]" >&2; exit 1
fi
cd "$(dirname "$0")"
export EMBER_MODE="$MODE"
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python run.py
else
  exec python3 run.py
fi
