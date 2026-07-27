from __future__ import annotations

import json
import platform
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import app_home


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    repair: str | None = None


def _command_check(name: str, command: str, required: bool = True) -> Check:
    path = shutil.which(command)
    if path:
        return Check(name, "ok", path)
    return Check(
        name,
        "error" if required else "warning",
        f"{command} was not found",
        f"Install {command} and run aicodex doctor again",
    )


def _ollama_check() -> Check:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:11434/api/tags",
            timeout=2,
        ) as response:
            if response.status == 200:
                return Check("Ollama service", "ok", "reachable on localhost")
    except (OSError, urllib.error.URLError):
        pass
    return Check(
        "Ollama service",
        "warning",
        "not reachable on localhost:11434",
        "Start Ollama; model features remain unavailable until it is running",
    )


def run_checks(project: Path | None = None) -> list[Check]:
    checks = [
        Check("macOS", "ok" if platform.system() == "Darwin" else "warning", platform.platform()),
        Check("Application home", "ok", str(app_home())),
        _command_check("Git", "git"),
        _command_check("Python", "python3"),
        _command_check("Ollama CLI", "ollama", required=False),
        _ollama_check(),
    ]
    if project is not None:
        root = project.expanduser().resolve()
        checks.append(
            Check(
                "Project directory",
                "ok" if root.is_dir() else "error",
                str(root),
                None if root.is_dir() else "Select an existing project directory",
            )
        )
        if root.is_dir():
            checks.append(
                Check(
                    "Project write access",
                    "ok" if os_access_write(root) else "error",
                    "writable" if os_access_write(root) else "read-only",
                )
            )
    return checks


def os_access_write(path: Path) -> bool:
    import os

    return os.access(path, os.W_OK)


def checks_as_json(checks: list[Check]) -> str:
    return json.dumps([asdict(check) for check in checks], indent=2)


def smoke_test() -> Check:
    result = subprocess.run(
        ["python3", "-c", "print('ok')"],
        capture_output=True,
        text=True,
        check=False,
    )
    return Check(
        "Runtime smoke test",
        "ok" if result.returncode == 0 and result.stdout.strip() == "ok" else "error",
        result.stderr.strip() or result.stdout.strip(),
    )

