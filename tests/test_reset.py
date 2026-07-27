from pathlib import Path

from aicodex.reset import reset


def test_reset_only_removes_selected_app_directory(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    cache = tmp_path / "home" / "cache"
    state = tmp_path / "home" / "state"
    cache.mkdir(parents=True)
    state.mkdir()
    (cache / "item").write_text("cached")
    (state / "important").write_text("preserve")

    removed = reset("cache")

    assert removed == [cache]
    assert not cache.exists()
    assert state.exists()

