import pytest

from aicodex.commands import parse_allowed_command, run_allowed_command


@pytest.mark.parametrize(
    "command",
    ["git status --short", "git diff", "python3 -m pytest", "npm run lint"],
)
def test_allowed_commands(command: str) -> None:
    assert parse_allowed_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "ls",
        "git push",
        "git status; rm -rf important",
        "npm install package",
        "python3 script.py",
        "",
    ],
)
def test_rejects_unapproved_or_injected_commands(command: str) -> None:
    with pytest.raises(ValueError):
        parse_allowed_command(command)


def test_runs_without_shell(tmp_path) -> None:
    result = run_allowed_command(tmp_path, "git status --short")
    assert result.returncode != 0
    assert "not a git repository" in result.stderr

