from pathlib import Path

import pytest

from aicodex import image_generation


def test_runtime_status_requires_exact_checkpoint(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    comfy = tmp_path / "image-runtime/ComfyUI"
    (comfy / "models/checkpoints").mkdir(parents=True)
    python = tmp_path / "image-runtime/venv/bin/python"
    python.parent.mkdir(parents=True)
    python.touch()
    checkpoint = comfy / "models/checkpoints" / image_generation.CHECKPOINT_NAME
    checkpoint.write_bytes(b"incomplete")
    monkeypatch.setattr(image_generation, "_comfy_health", lambda: False)

    status = image_generation.image_runtime_status()

    assert status["installed"] is True
    assert status["model_ready"] is False
    assert status["checkpoint_bytes"] == len(b"incomplete")


def test_flux_workflow_uses_fast_local_defaults() -> None:
    workflow = image_generation._workflow("A useful developer diagram", "a" * 24)

    assert workflow["30"]["inputs"]["ckpt_name"] == image_generation.CHECKPOINT_NAME
    assert workflow["31"]["inputs"]["steps"] == 4
    assert workflow["31"]["inputs"]["cfg"] == 1.0
    assert workflow["27"]["inputs"] == {
        "width": 768,
        "height": 768,
        "batch_size": 1,
    }
    assert workflow["6"]["inputs"]["text"] == "A useful developer diagram"


def test_start_generation_rejects_missing_runtime(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    monkeypatch.setattr(image_generation, "_comfy_health", lambda: False)

    with pytest.raises(RuntimeError, match="not fully installed"):
        image_generation.start_generation("Draw a local coding assistant")


def test_generation_status_rejects_unknown_identifier() -> None:
    with pytest.raises(ValueError, match="Invalid"):
        image_generation.generation_status("../unsafe")
    with pytest.raises(ValueError, match="not found"):
        image_generation.generation_status("a" * 24)
