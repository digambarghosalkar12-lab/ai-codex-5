from __future__ import annotations

from aicodex.security import redact


def test_redact_removes_nested_secrets_and_bearer_values() -> None:
    value = {
        "Authorization": "Bearer abc.def",
        "nested": {"api_key": "private", "message": "Bearer another-token"},
    }
    redacted = redact(value)
    assert redacted["Authorization"] == "***REDACTED***"
    assert redacted["nested"]["api_key"] == "***REDACTED***"
    assert redacted["nested"]["message"] == "Bearer ***REDACTED***"
