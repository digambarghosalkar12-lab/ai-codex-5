from pathlib import Path

from aicodex.lifecycle import load_manifest, set_profile, update_readiness
from aicodex.state import read_json


def test_component_manifest_has_supported_profiles() -> None:
    manifest = load_manifest()
    assert set(manifest["profiles"]) == {"efficient", "balanced", "maximum"}
    assert manifest["service_api_version"] == 1


def test_set_profile_persists_valid_choice(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    set_profile("balanced")
    assert read_json(tmp_path / "state" / "settings.json", {}) == {
        "profile": "balanced"
    }


def test_update_check_refuses_unsigned_remote_updates(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    result = update_readiness()
    assert result["automatic_updates_enabled"] is False
    assert result["remote_update_source"] is None
    assert "signature" in " ".join(result["requirements"]).lower()

