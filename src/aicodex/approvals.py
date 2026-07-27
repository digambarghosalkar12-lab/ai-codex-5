from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import ensure_app_dirs
from .state import atomic_write_json, read_json


@dataclass(frozen=True)
class Approval:
    approval_id: str
    task_id: str
    operation: str
    reason: str
    detail: dict[str, Any]
    status: str
    created_at: str
    decided_at: str | None = None


def _path(task_id: str) -> Path:
    return ensure_app_dirs()["state"] / "tasks" / task_id / "approvals.json"


def list_approvals(task_id: str) -> list[Approval]:
    return [Approval(**value) for value in read_json(_path(task_id), [])]


def request_approval(
    task_id: str,
    operation: str,
    reason: str,
    detail: dict[str, Any],
) -> Approval:
    approvals = list_approvals(task_id)
    approval = Approval(
        approval_id=f"{task_id}-{len(approvals) + 1}",
        task_id=task_id,
        operation=operation,
        reason=reason,
        detail=detail,
        status="pending",
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    approvals.append(approval)
    atomic_write_json(_path(task_id), [asdict(item) for item in approvals])
    return approval


def decide_approval(task_id: str, approval_id: str, decision: str) -> Approval:
    if decision not in {"approved", "denied"}:
        raise ValueError("Decision must be approved or denied")
    values = read_json(_path(task_id), [])
    decided: Approval | None = None
    for value in values:
        if value["approval_id"] == approval_id:
            if value["status"] != "pending":
                raise ValueError("Approval was already decided")
            value["status"] = decision
            value["decided_at"] = datetime.now(timezone.utc).isoformat()
            decided = Approval(**value)
            break
    if decided is None:
        raise ValueError("Approval was not found")
    atomic_write_json(_path(task_id), values)
    return decided

