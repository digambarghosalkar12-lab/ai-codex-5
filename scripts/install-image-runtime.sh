#!/bin/zsh
set -eu

INSTALL_HOME="${AICODEX_HOME:-$HOME/.aicodex}"
IMAGE_ROOT="$INSTALL_HOME/image-runtime"
COMFY_DIR="$IMAGE_ROOT/ComfyUI"
VENV_DIR="$IMAGE_ROOT/venv"
CHECKPOINT="$COMFY_DIR/models/checkpoints/flux1-schnell-fp8.safetensors"
CHECKPOINT_URL="https://huggingface.co/Comfy-Org/flux1-schnell/resolve/main/flux1-schnell-fp8.safetensors?download=true"
COMFY_COMMIT="f49bdb655707b97952dcef40e12e5af1f08d2007"
EXPECTED_BYTES="17236328572"

print "\n==> Preparing the private local image runtime"
mkdir -p "$IMAGE_ROOT"
chmod 700 "$IMAGE_ROOT"

if [ ! -d "$COMFY_DIR/.git" ]; then
  git clone https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
fi
git -C "$COMFY_DIR" fetch --quiet origin "$COMFY_COMMIT"
git -C "$COMFY_DIR" checkout --quiet "$COMFY_COMMIT"

PYTHON_BIN="${AICODEX_IMAGE_PYTHON:-}"
if [ -z "$PYTHON_BIN" ]; then
  if command -v python3.12 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3.12)"
  else
    PYTHON_BIN="$(command -v python3)"
  fi
fi

print "\n==> Installing ComfyUI dependencies"
if command -v uv >/dev/null 2>&1; then
  uv venv --python "$PYTHON_BIN" "$VENV_DIR"
  uv pip install --python "$VENV_DIR/bin/python" -r "$COMFY_DIR/requirements.txt"
else
  "$PYTHON_BIN" -m venv "$VENV_DIR"
  "$VENV_DIR/bin/python" -m pip install --upgrade pip
  "$VENV_DIR/bin/python" -m pip install -r "$COMFY_DIR/requirements.txt"
fi

print "\n==> Downloading FLUX.1 Schnell FP8 (17.2 GB, resumable)"
mkdir -p "${CHECKPOINT:h}"
curl --fail --location --continue-at - \
  --output "$CHECKPOINT" \
  "$CHECKPOINT_URL"

ACTUAL_BYTES="$(stat -f %z "$CHECKPOINT")"
if [ "$ACTUAL_BYTES" != "$EXPECTED_BYTES" ]; then
  print -u2 "FLUX checkpoint validation failed: expected $EXPECTED_BYTES bytes, got $ACTUAL_BYTES."
  exit 1
fi

print "\nImage generation is ready."
print "Engine: ComfyUI"
print "Model: FLUX.1 Schnell FP8"
print "Storage: $IMAGE_ROOT"
