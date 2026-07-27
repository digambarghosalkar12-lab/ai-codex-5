from __future__ import annotations

import sys
from pathlib import Path

from aicodex.launchd import LABEL, definition


def test_launchd_definition_is_restartable_and_scoped(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    value = definition(5055)
    assert value["Label"] == LABEL
    assert value["RunAtLoad"] is True
    assert value["KeepAlive"] == {"SuccessfulExit": False}
    assert value["ProgramArguments"] == [
        sys.executable,
        "-m",
        "aicodex.cli",
        "service",
        "run",
        "--port",
        "5055",
    ]
    assert str(tmp_path) in value["StandardOutPath"]
    assert value["EnvironmentVariables"]["AICODEX_HOME"] == str(tmp_path)
