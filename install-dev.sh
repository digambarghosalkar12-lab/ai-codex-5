#!/bin/zsh
set -eu

REPOSITORY_DIR="${0:A:h}"
INSTALL_HOME="${AICODEX_HOME:-$HOME/.aicodex}"
VENV_DIR="$INSTALL_HOME/runtime"
USER_BIN="$HOME/.local/bin"

say() {
  print "\n==> $1"
}

command -v python3 >/dev/null 2>&1 || {
  print -u2 "Python 3.9 or newer is required."
  exit 1
}

say "Creating the isolated AI Codex runtime"
mkdir -p "$INSTALL_HOME" "$USER_BIN"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install "$REPOSITORY_DIR"

ln -sfn "$VENV_DIR/bin/aicodex" "$USER_BIN/aicodex"

say "Validating the installation"
"$USER_BIN/aicodex" init
"$USER_BIN/aicodex" doctor --smoke-test
"$USER_BIN/aicodex" service restart

print "\nInstalled: $USER_BIN/aicodex"
print "If necessary, add $USER_BIN to PATH."
print "Run: aicodex project /path/to/project"
print "The launchd service is installed, running, and configured for crash recovery."
