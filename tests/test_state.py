from pathlib import Path

from aicodex.state import atomic_write_json, read_json


def test_atomic_json_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "state" / "task.json"
    atomic_write_json(target, {"status": "planning"})
    assert read_json(target, {}) == {"status": "planning"}


def test_invalid_json_returns_default(tmp_path: Path) -> None:
    target = tmp_path / "broken.json"
    target.write_text("{")
    assert read_json(target, {"safe": True}) == {"safe": True}

