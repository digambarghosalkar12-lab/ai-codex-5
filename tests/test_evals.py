from pathlib import Path

from aicodex.evals import latest_evaluation, run_agent_evaluation


def test_deterministic_agent_quality_gate_passes(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path / "home"))
    report = run_agent_evaluation()
    assert report["gate_passed"] is True
    assert report["score"] == 100
    assert report["passed"] == report["total"] == 9
    assert latest_evaluation()["score"] == 100
