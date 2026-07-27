from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .paths import ensure_app_dirs
from .state import atomic_write_json


VALID_MODES = {"ask", "plan", "code"}


def classify_task_mode(objective: str) -> str:
    """Infer whether a request needs conversation, planning, or file changes."""
    text = " ".join(objective.casefold().split())
    if not text:
        return "ask"
    if re.search(
        r"\b(plan|proposal|strategy|roadmap)\b|"
        r"\b(before|without)\b.*\b(coding|editing|implementing)\b|"
        r"\b(do not|don't|dont)\b.*\b(edit|change|modify|write)\b|"
        r"^(how|what)\s+(would|should|could)\b",
        text,
    ):
        return "plan"
    if re.search(
        r"^(hi|hello|hey|thanks|thank you|why|what|where|when|who|which)\b|"
        r"^how\s+(does|do|is|are|can i)\b|"
        r"^(explain|describe|analyze|analyse|review|inspect|investigate)\b",
        text,
    ):
        return "ask"
    if re.search(
        r"\b(add|build|change|create|delete|edit|fix|implement|improve|"
        r"migrate|modify|remove|refactor|rename|replace|update|write)\b",
        text,
    ):
        return "code"
    return "ask"


@dataclass(frozen=True)
class Task:
    task_id: str
    project: str
    mode: str
    objective: str
    status: str
    created_at: str
    conversation_id: str = ""


def create_task(
    project: Path,
    mode: str,
    objective: str,
    conversation_id: str = "",
) -> Task:
    normalized_objective = objective.strip()
    requested_mode = mode.strip().lower()
    normalized_mode = (
        classify_task_mode(normalized_objective)
        if requested_mode == "auto"
        else requested_mode
    )
    if normalized_mode not in VALID_MODES:
        raise ValueError(f"Invalid task mode: {mode}")
    if not normalized_objective:
        raise ValueError("Task objective cannot be empty")
    if len(normalized_objective) > 20_000:
        raise ValueError("Task objective is too long")
    resolved_project = project.expanduser().resolve()
    normalized_conversation = conversation_id.strip()
    if normalized_conversation and not re.fullmatch(
        r"[A-Za-z0-9_-]{8,80}", normalized_conversation
    ):
        raise ValueError("Invalid conversation identifier")
    if not normalized_conversation:
        normalized_conversation = hashlib.sha256(
            str(resolved_project).encode()
        ).hexdigest()[:24]

    task = Task(
        task_id=secrets.token_hex(8),
        project=str(resolved_project),
        mode=normalized_mode,
        objective=normalized_objective,
        status="queued",
        created_at=datetime.now(timezone.utc).isoformat(),
        conversation_id=normalized_conversation,
    )
    task_dir = ensure_app_dirs()["state"] / "tasks" / task.task_id
    atomic_write_json(task_dir / "task.json", asdict(task))
    return task
