from __future__ import annotations

import base64
import json
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .paths import app_home, ensure_app_dirs
from .state import atomic_write_json


COMFY_PORT = 8189
CHECKPOINT_NAME = "flux1-schnell-fp8.safetensors"
CHECKPOINT_BYTES = 17_236_328_572
MAX_GENERATION_PROMPT_CHARS = 3_500
MAX_GENERATED_IMAGE_BYTES = 12_000_000
GENERATION_TIMEOUT_SECONDS = 900
COMFY_MACOS_BOOTSTRAP = """
import runpy
import sys
import time
import psutil

_original_virtual_memory = psutil.virtual_memory
_last_virtual_memory = None
for _attempt in range(20):
    try:
        _last_virtual_memory = _original_virtual_memory()
        break
    except RuntimeError:
        time.sleep(0.05)

def _resilient_virtual_memory():
    global _last_virtual_memory
    try:
        _last_virtual_memory = _original_virtual_memory()
    except RuntimeError:
        if _last_virtual_memory is None:
            raise
    return _last_virtual_memory

psutil.virtual_memory = _resilient_virtual_memory
_main = sys.argv[1]
sys.argv = [_main, *sys.argv[2:]]
runpy.run_path(_main, run_name="__main__")
"""

_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()
_generation_lock = threading.Lock()


def image_runtime_status() -> dict[str, Any]:
    root = app_home() / "image-runtime"
    comfy = root / "ComfyUI"
    python = root / "venv/bin/python"
    checkpoint = comfy / "models/checkpoints" / CHECKPOINT_NAME
    checkpoint_size = checkpoint.stat().st_size if checkpoint.is_file() else 0
    return {
        "installed": comfy.is_dir() and python.is_file(),
        "model_ready": checkpoint_size == CHECKPOINT_BYTES,
        "checkpoint_bytes": checkpoint_size,
        "expected_checkpoint_bytes": CHECKPOINT_BYTES,
        "running": _comfy_health(),
        "engine": "ComfyUI",
        "model": "FLUX.1 Schnell FP8",
    }


def start_generation(prompt: str) -> dict[str, Any]:
    normalized = prompt.strip()
    if not normalized:
        raise ValueError("Image prompt cannot be empty")
    if len(normalized) > MAX_GENERATION_PROMPT_CHARS:
        raise ValueError("Image prompt is too long")
    status = image_runtime_status()
    if not status["installed"] or not status["model_ready"]:
        raise RuntimeError(
            "The local FLUX image runtime is not fully installed. "
            "Open Settings and finish Image Generation setup."
        )
    job_id = secrets.token_hex(12)
    with _jobs_lock:
        _jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "progress": "Waiting for the local image engine",
            "image": "",
            "error": "",
            "model": status["model"],
        }
    threading.Thread(
        target=_run_generation,
        args=(job_id, normalized),
        name=f"aicodex-image-{job_id}",
        daemon=True,
    ).start()
    return generation_status(job_id)


def generation_status(job_id: str) -> dict[str, Any]:
    if not job_id or len(job_id) != 24:
        raise ValueError("Invalid image job identifier")
    with _jobs_lock:
        value = _jobs.get(job_id)
        if value is None:
            raise ValueError("Image generation job was not found")
        return dict(value)


def _update_job(job_id: str, **changes: Any) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id].update(changes)


def _run_generation(job_id: str, prompt: str) -> None:
    try:
        with _generation_lock:
            _update_job(
                job_id,
                status="running",
                progress="Starting the local FLUX engine",
            )
            _ensure_comfy_running()
            _update_job(
                job_id,
                progress="Generating locally with FLUX.1 Schnell",
            )
            image = _generate_with_comfy(prompt, job_id)
            _update_job(
                job_id,
                status="completed",
                progress="Image ready",
                image=base64.b64encode(image).decode(),
            )
    except Exception as error:
        _update_job(
            job_id,
            status="failed",
            progress="Image generation failed",
            error=str(error),
        )


def _comfy_url(path: str) -> str:
    return f"http://127.0.0.1:{COMFY_PORT}{path}"


def _comfy_health() -> bool:
    try:
        with urllib.request.urlopen(_comfy_url("/queue"), timeout=1):
            return True
    except (OSError, urllib.error.URLError):
        return False


def _ensure_comfy_running() -> None:
    if _comfy_health():
        return
    root = app_home() / "image-runtime"
    comfy = root / "ComfyUI"
    python = root / "venv/bin/python"
    if not python.is_file() or not comfy.is_dir():
        raise RuntimeError("ComfyUI runtime is not installed")
    logs = ensure_app_dirs()["logs"]
    log_path = logs / "image-generation.log"
    log_handle = log_path.open("ab")
    process = subprocess.Popen(
        [
            str(python),
            "-c",
            COMFY_MACOS_BOOTSTRAP,
            str(comfy / "main.py"),
            "--listen",
            "127.0.0.1",
            "--port",
            str(COMFY_PORT),
            "--disable-auto-launch",
            "--cache-classic",
        ],
        cwd=comfy,
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_handle.close()
    atomic_write_json(
        ensure_app_dirs()["run"] / "image-service.json",
        {"pid": process.pid, "port": COMFY_PORT, "started_at": time.time()},
    )
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if _comfy_health():
            return
        if process.poll() is not None:
            break
        time.sleep(1)
    raise RuntimeError(
        "The local image engine did not start. Check image-generation.log."
    )


def _workflow(prompt: str, job_id: str) -> dict[str, Any]:
    return {
        "6": {
            "inputs": {"text": prompt, "clip": ["30", 1]},
            "class_type": "CLIPTextEncode",
        },
        "8": {
            "inputs": {"samples": ["31", 0], "vae": ["30", 2]},
            "class_type": "VAEDecode",
        },
        "9": {
            "inputs": {
                "filename_prefix": f"AICodex/{job_id}",
                "images": ["8", 0],
            },
            "class_type": "SaveImage",
        },
        "27": {
            "inputs": {"width": 768, "height": 768, "batch_size": 1},
            "class_type": "EmptySD3LatentImage",
        },
        "30": {
            "inputs": {"ckpt_name": CHECKPOINT_NAME},
            "class_type": "CheckpointLoaderSimple",
        },
        "31": {
            "inputs": {
                "seed": secrets.randbelow(2**63),
                "steps": 4,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["30", 0],
                "positive": ["35", 0],
                "negative": ["33", 0],
                "latent_image": ["27", 0],
            },
            "class_type": "KSampler",
        },
        "33": {
            "inputs": {"text": "", "clip": ["30", 1]},
            "class_type": "CLIPTextEncode",
        },
        "35": {
            "inputs": {"guidance": 3.5, "conditioning": ["6", 0]},
            "class_type": "FluxGuidance",
        },
    }


def _generate_with_comfy(prompt: str, job_id: str) -> bytes:
    payload = json.dumps(
        {
            "prompt": _workflow(prompt, job_id),
            "client_id": f"aicodex-{job_id}",
        }
    ).encode()
    request = urllib.request.Request(
        _comfy_url("/prompt"),
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            submitted = json.load(response)
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Unable to submit image workflow: {error}") from error
    prompt_id = str(submitted.get("prompt_id", ""))
    if not prompt_id:
        raise RuntimeError(f"Image workflow was rejected: {submitted}")
    deadline = time.monotonic() + GENERATION_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(
                _comfy_url(f"/history/{prompt_id}"),
                timeout=10,
            ) as response:
                history = json.load(response)
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            time.sleep(1)
            continue
        record = history.get(prompt_id, {})
        outputs = record.get("outputs", {})
        images = outputs.get("9", {}).get("images", [])
        if images:
            item = images[0]
            output = (
                app_home()
                / "image-runtime/ComfyUI/output"
                / str(item.get("subfolder", ""))
                / str(item.get("filename", ""))
            ).resolve()
            output_root = (
                app_home() / "image-runtime/ComfyUI/output"
            ).resolve()
            if output_root not in output.parents or not output.is_file():
                raise RuntimeError("Generated image path is unsafe or missing")
            data = output.read_bytes()
            if not data or len(data) > MAX_GENERATED_IMAGE_BYTES:
                raise RuntimeError("Generated image has an invalid size")
            return data
        status = record.get("status", {})
        if status.get("status_str") == "error":
            raise RuntimeError(f"FLUX workflow failed: {status}")
        time.sleep(1)
    raise RuntimeError("Local image generation timed out")
