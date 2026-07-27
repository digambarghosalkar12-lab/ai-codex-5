from __future__ import annotations

import getpass
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from typing import Any

from .paths import ensure_app_dirs


KEYCHAIN_SERVICE = "com.aicodex.local.service-token"
_SECRET_KEYS = re.compile(
    r"(authorization|token|secret|password|api[_-]?key|access[_-]?key|credential)",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_cached_redaction_token: str | None = None


def _security_tool() -> str | None:
    tool = Path("/usr/bin/security")
    return str(tool) if tool.is_file() else None


def _keychain_read() -> str | None:
    tool = _security_tool()
    if not tool:
        return None
    result = subprocess.run(
        [
            tool,
            "find-generic-password",
            "-a",
            getpass.getuser(),
            "-s",
            KEYCHAIN_SERVICE,
            "-w",
        ],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    value = result.stdout.strip()
    return value if result.returncode == 0 and value else None


def _keychain_write(value: str) -> bool:
    tool = _security_tool()
    if not tool:
        return False
    result = subprocess.run(
        [
            tool,
            "add-generic-password",
            "-U",
            "-a",
            getpass.getuser(),
            "-s",
            KEYCHAIN_SERVICE,
            "-w",
            value,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
    )
    return result.returncode == 0


def service_token() -> str:
    """Return the service credential, preferring the user's macOS Keychain."""
    _, fallback = credential_status()
    keychain_value = _keychain_read()
    if keychain_value:
        fallback.unlink(missing_ok=True)
        _remember_token(keychain_value)
        return keychain_value

    legacy = fallback.read_text(encoding="utf-8").strip() if fallback.exists() else ""
    value = legacy or secrets.token_urlsafe(32)
    if _keychain_write(value):
        fallback.unlink(missing_ok=True)
        _remember_token(value)
        return value

    # Non-macOS and isolated test environments use a permissions-restricted fallback.
    fallback.write_text(value, encoding="utf-8")
    fallback.chmod(0o600)
    _remember_token(value)
    return value


def _remember_token(value: str) -> None:
    global _cached_redaction_token
    _cached_redaction_token = value


def credential_status() -> tuple[str, Path]:
    fallback = ensure_app_dirs()["run"] / "service.token"
    if _keychain_read():
        return "keychain", fallback
    return ("restricted_file" if fallback.exists() else "uninitialized"), fallback


def delete_service_token() -> None:
    global _cached_redaction_token
    tool = _security_tool()
    if tool:
        subprocess.run(
            [
                tool,
                "delete-generic-password",
                "-a",
                getpass.getuser(),
                "-s",
                KEYCHAIN_SERVICE,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    fallback = ensure_app_dirs()["run"] / "service.token"
    fallback.unlink(missing_ok=True)
    _cached_redaction_token = None


def redact(value: Any) -> Any:
    """Recursively remove common credentials from diagnostic and log data."""
    if isinstance(value, dict):
        return {
            str(key): "***REDACTED***" if _SECRET_KEYS.search(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, str):
        text = _BEARER.sub("Bearer ***REDACTED***", value)
        token = _cached_redaction_token
        if token:
            text = text.replace(token, "***REDACTED***")
        return text
    return value


def redacted_json(value: Any) -> str:
    return json.dumps(redact(value), indent=2, sort_keys=True)
