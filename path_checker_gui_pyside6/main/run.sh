#!/bin/sh
set -eu

MAIN_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
GUI_DIR=$(CDPATH= cd -- "$MAIN_DIR/.." && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$GUI_DIR/.." && pwd)
PYTHON_BIN=${PYTHON_BIN:-python3}

cd "$PROJECT_DIR"
exec "$PYTHON_BIN" -m path_checker_gui_pyside6.main.main_launcher \
    --init "$GUI_DIR/init.ini" "$@"
