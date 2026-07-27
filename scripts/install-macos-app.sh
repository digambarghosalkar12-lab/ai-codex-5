#!/bin/zsh
set -eu

REPOSITORY_DIR="${0:A:h:h}"
SOURCE_APP="$REPOSITORY_DIR/dist/AI Codex.app"
APPLICATIONS_DIR="$HOME/Applications"
INSTALLED_APP="$APPLICATIONS_DIR/AI Codex.app"

print "\n==> Installing the AI Codex local runtime"
"$REPOSITORY_DIR/install-dev.sh"

print "\n==> Building the AI Codex desktop app"
"$REPOSITORY_DIR/scripts/build-macos-app.sh"

print "\n==> Installing AI Codex.app"
mkdir -p "$APPLICATIONS_DIR"
if [ -d "$INSTALLED_APP" ]; then
  backup="$APPLICATIONS_DIR/AI Codex.previous.app"
  [ -d "$backup" ] && mv "$backup" "$APPLICATIONS_DIR/AI Codex.previous-$(date +%Y%m%d%H%M%S).app"
  mv "$INSTALLED_APP" "$backup"
fi
ditto "$SOURCE_APP" "$INSTALLED_APP"
codesign --verify --deep --strict "$INSTALLED_APP"

print "\nInstalled: $INSTALLED_APP"
print "The app will start and monitor its local service automatically."
print "Open with:"
print "open \"$INSTALLED_APP\""

