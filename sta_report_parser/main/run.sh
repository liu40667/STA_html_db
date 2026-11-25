#!/bin/sh
set -eu

MAIN_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$MAIN_DIR/../.." && pwd)
PYTHON_BIN=${PYTHON_BIN:-python3}

cd "$PROJECT_DIR"
exec "$PYTHON_BIN" "$MAIN_DIR/main_launcher.py" "$@"
