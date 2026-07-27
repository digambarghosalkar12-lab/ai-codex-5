from pathlib import Path

from aicodex.model_router import route_model
from aicodex.state import atomic_write_json


EFFICIENT = "qwen2.5-coder:14b"
BALANCED = "hf.co/unsloth/Qwen3-Coder-Next-GGUF:UD-Q2_K_XL"
MAXIMUM = "hf.co/unsloth/Qwen3-Coder-Next-GGUF:UD-Q4_K_M"


def test_router_uses_strong_selected_model_for_complex_code(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    atomic_write_json(tmp_path / "state/settings.json", {"profile": "maximum"})
    decision = route_model(
        "code",
        "Refactor the security architecture and fix a concurrency race in production",
        file_count=500,
        languages=4,
        available_models={MAXIMUM, BALANCED, EFFICIENT},
    )
    assert decision.selected_model == MAXIMUM
    assert decision.complexity == "high"
    assert decision.fallback is False


def test_router_falls_back_only_to_installed_permitted_model(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    atomic_write_json(tmp_path / "state/settings.json", {"profile": "maximum"})
    decision = route_model(
        "code",
        "Perform a production security migration and multi-file architecture refactor",
        file_count=700,
        languages=5,
        available_models={BALANCED, EFFICIENT},
    )
    assert decision.selected_model == BALANCED
    assert decision.fallback is True
    assert "not installed" in decision.reason


def test_router_uses_efficient_model_for_simple_question(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    atomic_write_json(tmp_path / "state/settings.json", {"profile": "maximum"})
    decision = route_model(
        "ask",
        "Where is the app entry point?",
        available_models={MAXIMUM, BALANCED, EFFICIENT},
    )
    assert decision.selected_model == EFFICIENT
    assert decision.complexity == "low"
