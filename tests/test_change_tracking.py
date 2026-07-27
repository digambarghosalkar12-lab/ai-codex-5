from pathlib import Path

from aicodex.change_tracking import (
    record_after_edit,
    record_before_edit,
    rollback_task,
    task_diff,
    review_hunk,
    review_file,
)


def test_task_diff_and_rollback_preserve_pre_task_content(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text("developer state\n")
    task_id = "0123456789abcdef"

    record_before_edit(task_id, project, target)
    target.write_text("agent state\n")
    record_after_edit(task_id, project, target)

    changes = task_diff(task_id, project)
    assert changes["files"][0]["status"] == "task_version"
    assert "-developer state" in changes["diff"]
    assert "+agent state" in changes["diff"]

    result = rollback_task(task_id, project)
    assert result == {"restored": ["app.py"], "conflicts": []}
    assert target.read_text() == "developer state\n"


def test_rollback_removes_file_created_by_task(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    target = project / "new.py"
    task_id = "0123456789abcdef"

    record_before_edit(task_id, project, target)
    target.write_text("created by agent\n")
    record_after_edit(task_id, project, target)

    result = rollback_task(task_id, project)

    assert result == {"restored": ["new.py"], "conflicts": []}
    assert not target.exists()


def test_rollback_refuses_to_overwrite_later_developer_edit(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text("before")
    task_id = "0123456789abcdef"
    record_before_edit(task_id, project, target)
    target.write_text("agent")
    record_after_edit(task_id, project, target)
    target.write_text("developer changed after agent")

    result = rollback_task(task_id, project)

    assert result == {"restored": [], "conflicts": ["app.py"]}
    assert target.read_text() == "developer changed after agent"


def test_reject_single_hunk_preserves_other_task_change(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    before = "top\nold one\n" + ("middle\n" * 10) + "old two\nbottom\n"
    after = "top\nnew one\n" + ("middle\n" * 10) + "new two\nbottom\n"
    target.write_text(before)
    task_id = "0123456789abcdef"
    record_before_edit(task_id, project, target)
    target.write_text(after)
    record_after_edit(task_id, project, target)

    changes = task_diff(task_id, project)
    assert len(changes["files"][0]["hunks"]) == 2
    first_hunk = changes["files"][0]["hunks"][0]["hunk_id"]

    review_hunk(task_id, project, "app.py", first_hunk, "rejected")

    assert "old one" in target.read_text()
    assert "new two" in target.read_text()


def test_reject_file_removes_it_from_task_diff(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    target = project / "app.py"
    target.write_text("before")
    task_id = "0123456789abcdef"
    record_before_edit(task_id, project, target)
    target.write_text("after")
    record_after_edit(task_id, project, target)

    review_file(task_id, project, "app.py", "rejected")

    assert target.read_text() == "before"
    assert task_diff(task_id, project)["files"] == []
