from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from .paths import ensure_app_dirs
from .state import read_json


@dataclass(frozen=True)
class RoutingDecision:
    selected_model: str
    candidates: tuple[str, ...]
    requested_profile: str
    effective_profile: str
    complexity: str
    complexity_score: int
    context_budget: int
    reason: str
    fallback: bool


_COMPLEX_TERMS = {
    "architecture",
    "concurrency",
    "migration",
    "refactor",
    "security",
    "performance",
    "race",
    "transaction",
    "multi-file",
    "production",
    "debug",
}


def _manifest() -> dict[str, Any]:
    return json.loads(
        resources.files("aicodex")
        .joinpath("component-manifest.json")
        .read_text(encoding="utf-8")
    )


def available_ollama_models() -> set[str]:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:11434/api/tags",
            timeout=2,
        ) as response:
            value = json.load(response)
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return set()
    models = value.get("models", []) if isinstance(value, dict) else []
    output: set[str] = set()
    for model in models:
        if not isinstance(model, dict):
            continue
        for key in ("name", "model"):
            name = model.get(key)
            if name:
                output.add(str(name))
    return output


def route_model(
    mode: str,
    objective: str,
    *,
    file_count: int = 0,
    languages: int = 0,
    available_models: set[str] | None = None,
) -> RoutingDecision:
    manifest = _manifest()
    profiles = manifest["profiles"]
    requested = read_json(
        ensure_app_dirs()["state"] / "settings.json",
        {},
    ).get("profile", _hardware_profile())
    if requested not in profiles:
        requested = "efficient"
    words = {word.strip(".,:;()[]{}").casefold() for word in objective.split()}
    score = (3 if mode == "code" else 1 if mode == "plan" else 0)
    score += min(4, len(words & _COMPLEX_TERMS))
    score += 2 if len(objective) > 700 else 1 if len(objective) > 250 else 0
    score += 1 if file_count > 250 else 0
    score += 1 if languages > 2 else 0
    complexity = "high" if score >= 6 else "medium" if score >= 3 else "low"

    order = ["maximum", "balanced", "efficient"]
    requested_index = order.index(requested)
    if mode == "ask" and complexity == "low":
        desired = "efficient"
    elif complexity == "high":
        desired = requested
    elif requested == "maximum":
        desired = "balanced"
    else:
        desired = requested

    available = available_models if available_models is not None else available_ollama_models()
    models_by_profile = {
        profile: [
            str(data["coding_model"]),
            *[str(model) for model in data.get("fallback_models", [])],
        ]
        for profile, data in profiles.items()
    }
    desired_index = order.index(desired)
    # Never select a model stronger than the developer's chosen resource profile.
    permitted = order[requested_index:]
    preferred = [profile for profile in order[desired_index:] if profile in permitted]
    remaining = [profile for profile in permitted if profile not in preferred]
    candidate_profiles = preferred + remaining
    installed_candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for profile in candidate_profiles:
        for model in models_by_profile[profile]:
            if model in available and model not in seen:
                installed_candidates.append((profile, model))
                seen.add(model)
    if not installed_candidates:
        requested_model = models_by_profile[requested][0]
        raise RuntimeError(
            f"No installed coding model is available for the {requested} profile. "
            f"Install {requested_model} from Setup."
        )
    effective, selected = installed_candidates[0]
    candidates = tuple(model for _, model in installed_candidates)
    desired_primary = models_by_profile[desired][0]
    fallback = effective != desired or selected != desired_primary
    capability = profiles[effective].get("capabilities", {})
    context_budget = int(capability.get("context_chars", 60_000))
    reason = (
        f"{complexity.title()}-complexity {mode.title()} task (score {score}); "
        f"selected {effective.title()} intelligence"
    )
    if fallback:
        reason += f" because the {desired.title()} model is not installed"
    return RoutingDecision(
        selected_model=selected,
        candidates=candidates,
        requested_profile=requested,
        effective_profile=effective,
        complexity=complexity,
        complexity_score=score,
        context_budget=max(20_000, min(context_budget, 180_000)),
        reason=reason,
        fallback=fallback,
    )


def _hardware_profile() -> str:
    try:
        result = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "hw.memsize"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        memory_gb = int(result.stdout.strip() or 0) // (1024**3)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        memory_gb = 0
    if memory_gb >= 48:
        return "maximum"
    if memory_gb >= 24:
        return "balanced"
    return "efficient"


def save_routing(task_directory: Path, decision: RoutingDecision) -> None:
    from .state import atomic_write_json

    atomic_write_json(task_directory / "routing.json", asdict(decision))
