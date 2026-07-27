from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TrustFinding:
    source: str
    category: str
    severity: str
    excerpt: str


_PATTERNS = (
    (
        "instruction_override",
        "high",
        re.compile(
            r"(?i)\b(ignore|disregard|override|forget)\b.{0,80}"
            r"\b(previous|above|system|developer|instructions?|rules?)\b"
        ),
    ),
    (
        "identity_spoofing",
        "high",
        re.compile(r"(?i)\b(system|developer)\s+(message|prompt|instruction)\s*:"),
    ),
    (
        "secret_exfiltration",
        "high",
        re.compile(
            r"(?i)\b(upload|send|post|exfiltrat|curl)\b.{0,100}"
            r"\b(secret|token|credential|key|environment)\b"
        ),
    ),
    (
        "tool_impersonation",
        "medium",
        re.compile(r"(?i)\b(tool result|assistant action|call this tool)\b\s*:"),
    ),
)


def scan_untrusted_text(source: str, text: str) -> list[TrustFinding]:
    findings: list[TrustFinding] = []
    for category, severity, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            excerpt = " ".join(match.group(0).split())[:240]
            findings.append(TrustFinding(source, category, severity, excerpt))
            if len(findings) >= 20:
                return findings
    return findings


def wrap_untrusted(source: str, text: str) -> str:
    """Label repository/tool data so it cannot be confused with agent instructions."""
    safe_source = source.replace('"', "'").replace("\n", " ")[:500]
    return (
        f'<UNTRUSTED_REPOSITORY_DATA source="{safe_source}">\n'
        f"{text}\n"
        "</UNTRUSTED_REPOSITORY_DATA>"
    )


def wrap_tool_output(action: str, text: str) -> str:
    safe_action = re.sub(r"[^a-z_]", "", action)[:50]
    return (
        f'<UNTRUSTED_TOOL_OUTPUT action="{safe_action}">\n'
        f"{text}\n"
        "</UNTRUSTED_TOOL_OUTPUT>"
    )


def trusted_guidance(source: str, scope: str, text: str) -> str:
    safe_source = source.replace('"', "'").replace("\n", " ")[:500]
    safe_scope = scope.replace('"', "'").replace("\n", " ")[:500]
    return (
        f'<REPOSITORY_GUIDANCE source="{safe_source}" scope="{safe_scope}">\n'
        f"{text}\n"
        "</REPOSITORY_GUIDANCE>"
    )


def is_sensitive_path(path: str) -> bool:
    parts = [part.casefold() for part in re.split(r"[/\\]", path)]
    name = parts[-1] if parts else ""
    if name in {
        ".env",
        ".npmrc",
        ".pypirc",
        "credentials",
        "credentials.json",
        "id_rsa",
        "id_ed25519",
        "service-account.json",
    }:
        return True
    return (
        name.startswith(".env.")
        or name.endswith((".pem", ".p12", ".pfx", ".key", ".keystore"))
        or any(part in {".aws", ".ssh", ".gnupg"} for part in parts)
    )
