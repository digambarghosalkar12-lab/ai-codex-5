from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import ensure_app_dirs
from .state import atomic_write_json


@dataclass(frozen=True)
class ProjectProfile:
    project_id: str
    path: str
    name: str
    git_repository: bool
    languages: tuple[str, ...]
    package_manager: str | None
    test_commands: tuple[str, ...]


LANGUAGE_MARKERS = {
    "*.py": "Python",
    "*.ts": "TypeScript",
    "*.tsx": "TypeScript",
    "*.js": "JavaScript",
    "*.swift": "Swift",
    "*.go": "Go",
    "*.rs": "Rust",
}


def inspect_project(path: Path) -> ProjectProfile:
    root = path.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")

    languages = {
        language
        for pattern, language in LANGUAGE_MARKERS.items()
        if next(root.glob(pattern), None) or next(root.glob(f"**/{pattern}"), None)
    }

    package_manager = None
    tests: list[str] = []
    if (root / "pnpm-lock.yaml").exists():
        package_manager = "pnpm"
        tests.append("pnpm test")
    elif (root / "package-lock.json").exists():
        package_manager = "npm"
        tests.append("npm test")
    if (root / "pyproject.toml").exists():
        tests.append("python3 -m pytest")
    if (root / "Package.swift").exists():
        tests.append("swift test")

    project_id = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    return ProjectProfile(
        project_id=project_id,
        path=str(root),
        name=root.name,
        git_repository=(root / ".git").exists(),
        languages=tuple(sorted(languages)),
        package_manager=package_manager,
        test_commands=tuple(dict.fromkeys(tests)),
    )


def register_project(path: Path) -> ProjectProfile:
    profile = inspect_project(path)
    dirs = ensure_app_dirs()
    project_dir = dirs["projects"] / profile.project_id
    project_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    atomic_write_json(project_dir / "profile.json", asdict(profile))
    atomic_write_json(dirs["state"] / "current-project.json", asdict(profile))
    return profile


def git_status(path: Path) -> str | None:
    if not (path / ".git").exists():
        return None
    result = subprocess.run(
        ["git", "status", "--short"],
        cwd=path,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.rstrip()

