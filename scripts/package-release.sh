#!/bin/zsh
set -eu
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-0}"

REPOSITORY_DIR="${0:A:h:h}"
DEVELOPMENT=0
if [ "${1:-}" = "--development" ]; then
  DEVELOPMENT=1
  shift
fi

OUTPUT_DIR="${1:-$REPOSITORY_DIR/dist/release}"
DEFAULT_PYTHON="${AICODEX_HOME:-$HOME/.aicodex}/runtime/bin/python"
if [ ! -x "$DEFAULT_PYTHON" ]; then
  DEFAULT_PYTHON=python3
fi
PYTHON_BIN="${AICODEX_RELEASE_PYTHON:-$DEFAULT_PYTHON}"
APP_DIR="$REPOSITORY_DIR/dist/AI Codex.app"
APP_VERSION=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$REPOSITORY_DIR/apps/macos/Info.plist")
RUNTIME_VERSION=$(PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" -c 'from aicodex import __version__; print(__version__)')
ARCHITECTURE=$(uname -m)
ARTIFACT_NAME="aicodex-$APP_VERSION-$ARCHITECTURE.tar.gz"
ARTIFACT="$OUTPUT_DIR/$ARTIFACT_NAME"
MANIFEST="$OUTPUT_DIR/manifest.json"
KEY_ID="${AICODEX_RELEASE_KEY_ID:-development-local}"
PRIVATE_KEY="${AICODEX_RELEASE_PRIVATE_KEY:-}"
PUBLIC_KEY="$OUTPUT_DIR/development-public-key.txt"
BASE_URL="${AICODEX_RELEASE_BASE_URL:-file://$OUTPUT_DIR}"
NOTES="${AICODEX_RELEASE_NOTES:-AI Codex $APP_VERSION}"

mkdir -p "$OUTPUT_DIR"

if [ "$DEVELOPMENT" -eq 0 ]; then
  : "${AICODEX_CODESIGN_IDENTITY:?Set AICODEX_CODESIGN_IDENTITY for a production release}"
  : "${AICODEX_NOTARY_PROFILE:?Set AICODEX_NOTARY_PROFILE for a production release}"
  : "${AICODEX_RELEASE_PRIVATE_KEY:?Set AICODEX_RELEASE_PRIVATE_KEY for a production release}"
  : "${AICODEX_RELEASE_KEY_ID:?Set AICODEX_RELEASE_KEY_ID for a production release}"
  case "$BASE_URL" in
    https://*) ;;
    *)
      print -u2 "A production release URL must use HTTPS."
      exit 1
      ;;
  esac
  [ -r "$PRIVATE_KEY" ] || {
    print -u2 "The production release private key is not readable: $PRIVATE_KEY"
    exit 1
  }
  [ "$KEY_ID" != "development-local" ] || {
    print -u2 "Production releases cannot use the development signing key ID."
    exit 1
  }
  security find-identity -v -p codesigning |
    grep -F "$AICODEX_CODESIGN_IDENTITY" >/dev/null || {
      print -u2 "The configured Developer ID signing identity was not found."
      exit 1
    }
  AICODEX_EXPECTED_KEY_ID="$KEY_ID" \
  AICODEX_EXPECTED_MANIFEST_URL="$BASE_URL/manifest.json" \
  AICODEX_RELEASE_PRIVATE_KEY="$PRIVATE_KEY" \
  AICODEX_UPDATE_CONFIG="$REPOSITORY_DIR/src/aicodex/update-config.json" \
  PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" - <<'PY'
import base64
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

config = json.loads(
    Path(os.environ["AICODEX_UPDATE_CONFIG"]).read_text(encoding="utf-8")
)
key_id = os.environ["AICODEX_EXPECTED_KEY_ID"]
manifest_url = os.environ["AICODEX_EXPECTED_MANIFEST_URL"]
if config.get("manifest_url") != manifest_url:
    raise SystemExit(
        "Bundled update-config.json manifest_url must equal " + manifest_url
    )
encoded_public_key = config.get("trusted_keys", {}).get(key_id)
if not encoded_public_key:
    raise SystemExit(
        f"Bundled update-config.json must trust release key ID {key_id}"
    )
try:
    configured_public_key = base64.b64decode(
        encoded_public_key, validate=True
    )
    private_key = serialization.load_pem_private_key(
        Path(os.environ["AICODEX_RELEASE_PRIVATE_KEY"]).read_bytes(),
        password=None,
    )
except (OSError, ValueError, TypeError) as error:
    raise SystemExit(f"Invalid release signing key configuration: {error}")
if not isinstance(private_key, Ed25519PrivateKey):
    raise SystemExit("The release signing key must be an Ed25519 private key")
actual_public_key = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)
if configured_public_key != actual_public_key:
    raise SystemExit(
        "The bundled trusted public key does not match the release private key"
    )
print("Production update trust configuration: verified")
PY
fi

print "\n==> Building and signing the desktop application"
"$REPOSITORY_DIR/scripts/build-macos-app.sh"

if [ "$DEVELOPMENT" -eq 0 ]; then
  NOTARY_ZIP="$OUTPUT_DIR/aicodex-notarization.zip"
  ditto -c -k --keepParent "$APP_DIR" "$NOTARY_ZIP"
  xcrun notarytool submit \
    "$NOTARY_ZIP" \
    --keychain-profile "$AICODEX_NOTARY_PROFILE" \
    --wait
  xcrun stapler staple "$APP_DIR"
  xcrun stapler validate "$APP_DIR"
  unlink "$NOTARY_ZIP"
fi

TEMPORARY_DIR=$(mktemp -d)
cleanup() {
  find "$TEMPORARY_DIR" -type f -exec unlink {} \; 2>/dev/null || true
  find "$TEMPORARY_DIR" -depth -type d -exec rmdir {} \; 2>/dev/null || true
}
trap cleanup EXIT
WHEELHOUSE="$TEMPORARY_DIR/wheelhouse"
mkdir -p "$WHEELHOUSE"
if [ "$DEVELOPMENT" -eq 1 ] && [ -z "$PRIVATE_KEY" ]; then
  PRIVATE_KEY="$TEMPORARY_DIR/development-private.pem"
fi

print "\n==> Building offline runtime wheelhouse"
"$PYTHON_BIN" -m pip wheel "$REPOSITORY_DIR" --wheel-dir "$WHEELHOUSE"

if [ "$DEVELOPMENT" -eq 1 ] && [ ! -f "$PRIVATE_KEY" ]; then
  print "\n==> Generating an ephemeral development release key"
  PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" -m aicodex.release \
    generate-development-key \
    --private-key "$PRIVATE_KEY" \
    --public-key "$PUBLIC_KEY"
fi

print "\n==> Creating deterministic update artifact"
PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" -m aicodex.release artifact \
  --app "$APP_DIR" \
  --wheelhouse "$WHEELHOUSE" \
  --output "$ARTIFACT" \
  --version "$APP_VERSION" \
  --runtime-version "$RUNTIME_VERSION"

print "\n==> Signing release manifest"
PYTHONPATH="$REPOSITORY_DIR/src" "$PYTHON_BIN" -m aicodex.release manifest \
  --artifact "$ARTIFACT" \
  --output "$MANIFEST" \
  --version "$APP_VERSION" \
  --key-id "$KEY_ID" \
  --private-key "$PRIVATE_KEY" \
  --artifact-url "$BASE_URL/$ARTIFACT_NAME" \
  --notes "$NOTES"

print "\nRelease artifact: $ARTIFACT"
print "Signed manifest: $MANIFEST"
if [ "$DEVELOPMENT" -eq 1 ]; then
  print "Development public key: $PUBLIC_KEY"
  print "Development artifacts are not accepted by production update policy."
fi
