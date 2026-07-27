from pathlib import Path

import pytest

from aicodex.agent import start_agent_task
from aicodex.tasks import classify_task_mode, create_task


def test_create_task_persists_outside_project(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "aicodex-home"
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("AICODEX_HOME", str(home))

    task = create_task(project, "code", "Add a health check")

    assert (home / "state" / "tasks" / task.task_id / "task.json").exists()
    assert len(task.conversation_id) == 24
    assert list(project.iterdir()) == []


def test_create_task_validates_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        create_task(tmp_path, "unsafe", "Do something")


@pytest.mark.parametrize(
    ("objective", "expected"),
    [
        ("Hello", "ask"),
        ("Explain how authentication works", "ask"),
        ("What files handle updates?", "ask"),
        ("Plan a safer update architecture", "plan"),
        ("How would you refactor this without editing files?", "plan"),
        ("Fix the failing authentication tests", "code"),
        ("Please add a settings screen", "code"),
    ],
)
def test_automatic_intent_routing(objective: str, expected: str) -> None:
    assert classify_task_mode(objective) == expected


def test_auto_mode_is_resolved_before_task_is_persisted(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    task = create_task(tmp_path, "auto", "Update the README")
    assert task.mode == "code"


def test_invalid_image_is_rejected_before_task_creation(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("AICODEX_HOME", str(home))
    with pytest.raises(ValueError, match="base64"):
        start_agent_task(tmp_path, "auto", "Describe this", images=("not base64!",))
    tasks = home / "state" / "tasks"
    assert not tasks.exists() or not list(tasks.iterdir())
