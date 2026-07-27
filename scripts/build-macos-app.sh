#!/bin/zsh
set -eu

REPOSITORY_DIR="${0:A:h:h}"
MACOS_DIR="$REPOSITORY_DIR/apps/macos"
OUTPUT_DIR="$REPOSITORY_DIR/dist"
APP_DIR="$OUTPUT_DIR/AI Codex.app"
CONTENTS_DIR="$APP_DIR/Contents"
SIGNING_IDENTITY="${AICODEX_CODESIGN_IDENTITY:--}"

print "\n==> Building AI Codex for macOS"
swift build \
  --package-path "$MACOS_DIR" \
  --configuration release

BINARY_PATH="$(swift build \
  --package-path "$MACOS_DIR" \
  --configuration release \
  --show-bin-path)/AI Codex"

test -x "$BINARY_PATH" || {
  print -u2 "Built application executable was not found."
  exit 1
}

print "\n==> Creating AI Codex.app"
mkdir -p "$CONTENTS_DIR/MacOS" "$CONTENTS_DIR/Resources"
cp "$BINARY_PATH" "$CONTENTS_DIR/MacOS/AI Codex"
cp "$MACOS_DIR/Info.plist" "$CONTENTS_DIR/Info.plist"
chmod +x "$CONTENTS_DIR/MacOS/AI Codex"

ICON_SOURCE="$MACOS_DIR/Resources/AppIcon.png"
if [ -f "$ICON_SOURCE" ]; then
  ICONSET_DIR="$OUTPUT_DIR/AppIcon.iconset"
  mkdir -p "$ICONSET_DIR"
  sips -z 16 16 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_16x16.png" >/dev/null
  sips -z 32 32 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_16x16@2x.png" >/dev/null
  sips -z 32 32 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_32x32.png" >/dev/null
  sips -z 64 64 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_32x32@2x.png" >/dev/null
  sips -z 128 128 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_128x128.png" >/dev/null
  sips -z 256 256 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_128x128@2x.png" >/dev/null
  sips -z 256 256 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_256x256.png" >/dev/null
  sips -z 512 512 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_256x256@2x.png" >/dev/null
  sips -z 512 512 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_512x512.png" >/dev/null
  sips -z 1024 1024 "$ICON_SOURCE" --out "$ICONSET_DIR/icon_512x512@2x.png" >/dev/null
  iconutil -c icns "$ICONSET_DIR" -o "$CONTENTS_DIR/Resources/AppIcon.icns"
fi

plutil -lint "$CONTENTS_DIR/Info.plist"
if [ "$SIGNING_IDENTITY" = "-" ]; then
  codesign --force --deep --sign - "$APP_DIR"
else
  codesign \
    --force \
    --deep \
    --options runtime \
    --timestamp \
    --sign "$SIGNING_IDENTITY" \
    "$APP_DIR"
fi
codesign --verify --deep --strict "$APP_DIR"

print "\nBuilt: $APP_DIR"
print "Open with:"
print "open \"$APP_DIR\""
