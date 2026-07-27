from pathlib import Path

import pytest

from aicodex.paths import resolve_inside


def test_resolve_inside_accepts_child(tmp_path: Path) -> None:
    assert resolve_inside(tmp_path, "src/app.py") == tmp_path / "src/app.py"


def test_resolve_inside_rejects_parent(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        resolve_inside(tmp_path, "../secret")


def test_resolve_inside_rejects_sibling_prefix(tmp_path: Path) -> None:
    project = tmp_path / "app"
    project.mkdir()
    sibling = tmp_path / "application-secret"
    sibling.mkdir()
    with pytest.raises(ValueError):
        resolve_inside(project, sibling)

