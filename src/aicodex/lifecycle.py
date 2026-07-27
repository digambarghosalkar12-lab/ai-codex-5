from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from . import __version__
from .paths import app_home, ensure_app_dirs
from .service import service_info, start_service
from .state import atomic_write_json, read_json


@dataclass(frozen=True)
class HardwareProfile:
    model: str
    architecture: str
    memory_gb: int
    free_disk_gb: int
    recommended_profile: str


@dataclass(frozen=True)
class Component:
    component_id: str
    name: str
    status: str
    installed_version: str | None
    expected_version: str | None
    detail: str
    repair_action: str | None = None


def load_manifest() -> dict[str, Any]:
    text = resources.files("aicodex").joinpath("component-manifest.json").read_text(
        encoding="utf-8"
    )
    return json.loads(text)


def _sysctl(name: str) -> str:
    try:
        return subprocess.run(
            ["/usr/sbin/sysctl", "-n", name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout.strip()
    except OSError:
        return ""


def hardware_profile() -> HardwareProfile:
    memory_bytes = int(_sysctl("hw.memsize") or 0)
    memory_gb = round(memory_bytes / (1024**3)) if memory_bytes else 0
    free_disk_gb = shutil.disk_usage(app_home().parent).free // (1024**3)
    if memory_gb >= 48:
        profile = "maximum"
    elif memory_gb >= 24:
        profile = "balanced"
    else:
        profile = "efficient"
    return HardwareProfile(
        model=_sysctl("hw.model") or platform.machine(),
        architecture=platform.machine(),
        memory_gb=memory_gb,
        free_disk_gb=free_disk_gb,
        recommended_profile=profile,
    )


def _command_version(command: str, arguments: list[str]) -> str | None:
    executable = shutil.which(command)
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, *arguments],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return (result.stdout or result.stderr).strip().splitlines()[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return None


def installed_ollama_models() -> set[str]:
    executable = shutil.which("ollama")
    if not executable:
        return set()
    try:
        result = subprocess.run(
            [executable, "list"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    lines = result.stdout.splitlines()
    return {
        line.split()[0]
        for line in lines[1:]
        if line.strip() and line.split()
    }


def component_inventory(profile: str | None = None) -> list[Component]:
    manifest = load_manifest()
    hardware = hardware_profile()
    selected = profile or read_json(
        ensure_app_dirs()["state"] / "settings.json",
        {},
    ).get("profile", hardware.recommended_profile)
    if selected not in manifest["profiles"]:
        selected = hardware.recommended_profile
    profile_data = manifest["profiles"][selected]
    service = service_info()
    ollama_version = _command_version("ollama", ["--version"])
    installed_models = installed_ollama_models()
    coding_model = profile_data["coding_model"]
    coding_candidates = [
        coding_model,
        *profile_data.get("fallback_models", []),
    ]
    active_coding_model = next(
        (model for model in coding_candidates if model in installed_models),
        None,
    )

    components = [
        Component(
            "desktop",
            "AI Codex application",
            "ok",
            __version__,
            manifest["application_version"],
            "Native desktop and CLI package",
        ),
        Component(
            "service",
            "Local agent service",
            "ok" if service["running"] else "error",
            str(manifest["service_api_version"]) if service["running"] else None,
            str(manifest["service_api_version"]),
            "Running" if service["running"] else "Stopped",
            None if service["running"] else "start_service",
        ),
        Component(
            "git",
            "Git",
            "ok" if shutil.which("git") else "error",
            _command_version("git", ["--version"]),
            None,
            shutil.which("git") or "Not installed",
            None if shutil.which("git") else "install_git",
        ),
        Component(
            "ollama",
            "Ollama",
            "ok" if ollama_version else "error",
            ollama_version,
            None,
            shutil.which("ollama") or "Not installed",
            None if ollama_version else "install_ollama",
        ),
        Component(
            "coding_model",
            "Coding model",
            "ok" if active_coding_model else "warning",
            active_coding_model,
            coding_model,
            (
                f"{selected.title()} profile"
                if active_coding_model == coding_model
                else (
                    f"{selected.title()} profile · compatible local alternative"
                    if active_coding_model
                    else f"{selected.title()} profile"
                )
            ),
            None if active_coding_model else "pull_coding_model",
        ),
    ]
    for model in profile_data["optional_models"]:
        components.append(
            Component(
                f"model:{model}",
                model,
                "ok" if model in installed_models else "optional",
                model if model in installed_models else None,
                model,
                "Optional specialist model",
                None if model in installed_models else f"pull_model:{model}",
            )
        )
    return components


def set_profile(profile: str) -> None:
    manifest = load_manifest()
    if profile not in manifest["profiles"]:
        raise ValueError(f"Unknown profile: {profile}")
    atomic_write_json(
        ensure_app_dirs()["state"] / "settings.json",
        {"profile": profile},
    )


def start_ollama() -> bool:
    if _ollama_reachable():
        return True
    if platform.system() == "Darwin":
        subprocess.run(
            ["/usr/bin/open", "-a", "Ollama"],
            capture_output=True,
            check=False,
        )
    elif shutil.which("ollama"):
        subprocess.Popen(
            [shutil.which("ollama") or "ollama", "serve"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    for _ in range(30):
        if _ollama_reachable():
            return True
        time.sleep(0.2)
    return False


def _ollama_reachable() -> bool:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:11434/api/tags",
            timeout=1,
        ) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def pull_models(profile: str, include_optional: bool = False) -> list[str]:
    manifest = load_manifest()
    if profile not in manifest["profiles"]:
        raise ValueError(f"Unknown profile: {profile}")
    executable = shutil.which("ollama")
    if not executable:
        raise RuntimeError("Ollama is not installed")
    if not start_ollama():
        raise RuntimeError("Ollama could not be started")
    data = manifest["profiles"][profile]
    models = [data["coding_model"]]
    if include_optional:
        models.extend(data["optional_models"])
    installed: list[str] = []
    for model in models:
        result = subprocess.run(
            [executable, "pull", model],
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Model download failed: {model}")
        installed.append(model)
    set_profile(profile)
    return installed


def repair(apply: bool = False) -> dict[str, Any]:
    ensure_app_dirs()
    actions: list[dict[str, str]] = []
    inventory = component_inventory()
    for component in inventory:
        if not component.repair_action:
            continue
        result = "recommended"
        if apply and component.repair_action == "start_service":
            start_service()
            result = "completed"
        elif apply and component.repair_action == "install_git":
            result = "manual: install Apple Command Line Tools"
        elif apply and component.repair_action == "install_ollama":
            result = "manual: install the signed Ollama application"
        elif apply and component.repair_action.startswith("pull_"):
            result = "manual: approve model download in Model Manager"
        actions.append(
            {
                "component": component.component_id,
                "action": component.repair_action,
                "result": result,
            }
        )
    return {
        "status": "ok" if not actions else "attention",
        "applied": apply,
        "actions": actions,
        "inventory": [asdict(item) for item in component_inventory()],
    }


def update_readiness() -> dict[str, Any]:
    """Report update safety prerequisites without trusting a remote source."""
    hardware = hardware_profile()
    return {
        "current_version": __version__,
        "remote_update_source": None,
        "automatic_updates_enabled": False,
        "reason": "A signed update manifest URL has not been configured",
        "ready": hardware.free_disk_gb >= 10,
        "free_disk_gb": hardware.free_disk_gb,
        "requirements": [
            "HTTPS update manifest",
            "Ed25519 manifest signature",
            "SHA-256 artifact checksums",
            "Developer ID application signature",
            "Apple notarization",
            "automatic rollback snapshot",
        ],
    }
