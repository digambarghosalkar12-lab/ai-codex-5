from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CommandPolicy:
    executable: str
    allowed_prefixes: tuple[tuple[str, ...], ...]


POLICIES = {
    "git": CommandPolicy(
        "git",
        (
            ("status",),
            ("diff",),
            ("log",),
            ("branch", "--show-current"),
            ("rev-parse", "--show-toplevel"),
        ),
    ),
    "python": CommandPolicy("python", (("-m", "pytest"),)),
    "python3": CommandPolicy("python3", (("-m", "pytest"),)),
    "npm": CommandPolicy("npm", (("test",), ("run", "test"), ("run", "lint"))),
    "pnpm": CommandPolicy("pnpm", (("test",), ("lint",), ("typecheck",))),
    "pytest": CommandPolicy("pytest", ((),)),
    "shellcheck": CommandPolicy("shellcheck", ((),)),
}


def parse_allowed_command(command: str) -> list[str]:
    """Parse an allowlisted command without invoking a shell."""
    try:
        arguments = shlex.split(command)
    except ValueError as error:
        raise ValueError(f"Invalid command syntax: {error}") from error
    if not arguments:
        raise ValueError("Command cannot be empty")
    shell_operators = {";", "&&", "||", "|", ">", ">>", "<", "&"}
    if any(token in shell_operators for token in arguments):
        raise ValueError("Shell operators are not allowed")

    policy = POLICIES.get(arguments[0])
    if policy is None:
        raise ValueError(f"Executable is not allowed: {arguments[0]}")

    supplied = tuple(arguments[1:])
    if not any(supplied[: len(prefix)] == prefix for prefix in policy.allowed_prefixes):
        raise ValueError(f"Arguments are not allowed for {arguments[0]}")
    return arguments


def run_allowed_command(
    project: Path,
    command: str,
    *,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    arguments = parse_allowed_command(command)
    if timeout < 1 or timeout > 900:
        raise ValueError("Timeout must be between 1 and 900 seconds")
    return subprocess.run(
        arguments,
        cwd=project.resolve(),
        text=True,
        capture_output=True,
        timeout=timeout,
        shell=False,
        check=False,
    )
