#!/bin/zsh
set -eu

REPOSITORY_DIR="${0:A:h:h}"
PYTHON_BIN="${AICODEX_VERIFY_PYTHON:-$REPOSITORY_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN=python3
fi

print "\n==> Python tests"
PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" -m pytest -q

print "\n==> Python bytecode compilation"
"$PYTHON_BIN" -m compileall -q "$REPOSITORY_DIR/src"

print "\n==> Shell syntax"
zsh -n \
  "$REPOSITORY_DIR/install-dev.sh" \
  "$REPOSITORY_DIR"/scripts/*.sh

print "\n==> Patch hygiene"
git -C "$REPOSITORY_DIR" diff --check

print "\n==> Native macOS build"
swift build --package-path "$REPOSITORY_DIR/apps/macos"

print "\nAI Codex verification passed."
