from pathlib import Path

from aicodex.service import service_info


def test_service_info_is_stopped_without_state(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    info = service_info()
    assert info["running"] is False
    assert info["pid"] is None
    assert info["port"] == 5055
    assert isinstance(info["managed"], bool)
    assert info["owner"] == ("launchd" if info["managed"] else "manual")
