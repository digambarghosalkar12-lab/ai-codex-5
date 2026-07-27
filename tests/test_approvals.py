from pathlib import Path

import pytest

from aicodex.approvals import decide_approval, request_approval


def test_approval_is_persistent_and_single_decision(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("AICODEX_HOME", str(tmp_path))
    approval = request_approval(
        "0123456789abcdef",
        "network",
        "Download a dependency",
        {"host": "example.com"},
    )
    decided = decide_approval(
        "0123456789abcdef",
        approval.approval_id,
        "approved",
    )
    assert decided.status == "approved"
    with pytest.raises(ValueError, match="already decided"):
        decide_approval(
            "0123456789abcdef",
            approval.approval_id,
            "denied",
        )

