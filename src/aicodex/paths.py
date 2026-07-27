from __future__ import annotations

import os
from pathlib import Path


def app_home() -> Path:
    """Return the application data directory without creating it."""
    override = os.environ.get("AICODEX_HOME")
    return Path(override).expanduser() if override else Path.home() / ".aicodex"


def ensure_app_dirs() -> dict[str, Path]:
    home = app_home()
    paths = {
        "home": home,
        "state": home / "state",
        "logs": home / "logs",
        "cache": home / "cache",
        "projects": home / "projects",
        "run": home / "run",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return paths


def resolve_inside(root: Path, requested: str | Path) -> Path:
    """Resolve a path and reject traversal or sibling-prefix escapes."""
    resolved_root = root.expanduser().resolve()
    candidate = Path(requested).expanduser()
    if not candidate.is_absolute():
        candidate = resolved_root / candidate
    resolved_candidate = candidate.resolve()
    if not resolved_candidate.is_relative_to(resolved_root):
        raise ValueError(f"Path is outside project: {requested}")
    return resolved_candidate

