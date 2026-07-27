from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .lifecycle import component_inventory, hardware_profile, repair


@dataclass(frozen=True)
class SetupStep:
    step_id: str
    title: str
    status: str
    detail: str
    action: str | None
    requires_confirmation: bool


_TITLES = {
    "desktop": "AI Codex application",
    "service": "Secure local service",
    "git": "Developer tools",
    "ollama": "Local model runtime",
    "coding_model": "Coding intelligence",
}


def setup_status() -> dict[str, Any]:
    hardware = hardware_profile()
    components = component_inventory()
    required = {"desktop", "service", "git", "ollama", "coding_model"}
    steps: list[SetupStep] = []
    for component in components:
        if component.component_id not in required:
            continue
        action = component.repair_action
        requires_confirmation = bool(
            action
            and (
                action.startswith("pull_")
                or action in {"install_git", "install_ollama"}
            )
        )
        steps.append(
            SetupStep(
                step_id=component.component_id,
                title=_TITLES.get(component.component_id, component.name),
                status=component.status,
                detail=component.detail,
                action=action,
                requires_confirmation=requires_confirmation,
            )
        )
    blockers = [
        step.step_id
        for step in steps
        if step.status == "error"
    ]
    missing_model = any(
        step.step_id == "coding_model" and step.status != "ok" for step in steps
    )
    return {
        "ready": not blockers and not missing_model,
        "can_open_workspace": not any(
            step.step_id in {"desktop", "service", "git"} and step.status == "error"
            for step in steps
        ),
        "recommended_profile": hardware.recommended_profile,
        "memory_gb": hardware.memory_gb,
        "free_disk_gb": hardware.free_disk_gb,
        "steps": [asdict(step) for step in steps],
        "next_action": _next_action(steps),
    }


def _next_action(steps: list[SetupStep]) -> str | None:
    priority = ("service", "git", "ollama", "coding_model")
    by_id = {step.step_id: step for step in steps}
    for step_id in priority:
        step = by_id.get(step_id)
        if step and step.status != "ok":
            return step.action
    return None


def apply_owned_setup() -> dict[str, Any]:
    repair_result = repair(apply=True)
    return {"repair": repair_result, "status": setup_status()}
