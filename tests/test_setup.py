from __future__ import annotations

from aicodex.lifecycle import Component, HardwareProfile
from aicodex import setup


def test_setup_status_distinguishes_workspace_and_model_readiness(monkeypatch) -> None:
    monkeypatch.setattr(
        setup,
        "hardware_profile",
        lambda: HardwareProfile("Mac", "arm64", 32, 100, "balanced"),
    )
    monkeypatch.setattr(
        setup,
        "component_inventory",
        lambda: [
            Component("desktop", "App", "ok", "1", "1", "Installed"),
            Component("service", "Service", "ok", "1", "1", "Running"),
            Component("git", "Git", "ok", "1", None, "Installed"),
            Component("ollama", "Ollama", "ok", "1", None, "Installed"),
            Component(
                "coding_model",
                "Model",
                "warning",
                None,
                "model",
                "Balanced profile",
                "pull_coding_model",
            ),
        ],
    )
    result = setup.setup_status()
    assert result["ready"] is False
    assert result["can_open_workspace"] is True
    assert result["next_action"] == "pull_coding_model"
    model = result["steps"][-1]
    assert model["requires_confirmation"] is True


def test_setup_status_blocks_workspace_when_service_is_broken(monkeypatch) -> None:
    monkeypatch.setattr(
        setup,
        "hardware_profile",
        lambda: HardwareProfile("Mac", "arm64", 16, 50, "efficient"),
    )
    monkeypatch.setattr(
        setup,
        "component_inventory",
        lambda: [
            Component(
                "service",
                "Service",
                "error",
                None,
                "1",
                "Stopped",
                "start_service",
            )
        ],
    )
    result = setup.setup_status()
    assert result["ready"] is False
    assert result["can_open_workspace"] is False
    assert result["next_action"] == "start_service"
