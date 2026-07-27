from __future__ import annotations

import shutil
from pathlib import Path

from .paths import app_home


RESET_TARGETS = {
    "cache": ("cache",),
    "state": ("state",),
    "logs": ("logs",),
    "projects": ("projects",),
    "runtime": ("run",),
    "all": ("cache", "state", "logs", "projects", "run"),
}


def reset(target: str) -> list[Path]:
    names = RESET_TARGETS.get(target)
    if names is None:
        raise ValueError(f"Unknown reset target: {target}")
    home = app_home().resolve()
    removed: list[Path] = []
    for name in names:
        candidate = (home / name).resolve()
        if candidate.parent != home:
            raise RuntimeError(f"Unsafe reset target: {candidate}")
        if candidate.exists():
            shutil.rmtree(candidate)
            removed.append(candidate)
    return removed

