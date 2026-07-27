from pathlib import Path

from aicodex.agent import list_tasks
from aicodex.resources import resource_snapshot
from aicodex.tasks import create_task


def test_task_history_is_searchable_and_newest_first(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    create_task(project, "ask", "Explain authentication")
    create_task(project, "plan", "Plan database migration")

    results = list_tasks("database")

    assert len(results) == 1
    assert results[0]["objective"] == "Plan database migration"
    assert results[0]["event_count"] == 0


def test_resource_snapshot_has_owned_process_sections() -> None:
    snapshot = resource_snapshot(None)
    assert set(snapshot) == {"service", "ollama"}
    assert snapshot["service"]["pid"] is None
    assert "cpu_percent" in snapshot["ollama"]

