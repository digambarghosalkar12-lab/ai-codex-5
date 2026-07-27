from __future__ import annotations

import difflib
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .paths import ensure_app_dirs, resolve_inside
from .state import atomic_write_json, read_json


@dataclass(frozen=True)
class TrackedChange:
    path: str
    original_hash: str
    task_hash: str
    baseline_file: str
    original_existed: bool = True


def _task_dir(task_id: str) -> Path:
    return ensure_app_dirs()["state"] / "tasks" / task_id


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest_path(task_id: str) -> Path:
    return _task_dir(task_id) / "changes.json"


def tracked_changes(task_id: str) -> list[TrackedChange]:
    values = read_json(_manifest_path(task_id), [])
    return [TrackedChange(**value) for value in values]


def record_before_edit(task_id: str, root: Path, target: Path) -> None:
    relative = str(target.relative_to(root))
    changes = tracked_changes(task_id)
    if any(item.path == relative for item in changes):
        return
    original = target.read_bytes() if target.exists() else b""
    baseline = _task_dir(task_id) / "baselines" / relative
    baseline.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    baseline.write_bytes(original)
    baseline.chmod(0o600)
    changes.append(
        TrackedChange(
            path=relative,
            original_hash=_hash(original),
            task_hash=_hash(original),
            baseline_file=str(baseline.relative_to(_task_dir(task_id))),
            original_existed=target.exists(),
        )
    )
    atomic_write_json(_manifest_path(task_id), [asdict(item) for item in changes])


def record_after_edit(task_id: str, root: Path, target: Path) -> None:
    relative = str(target.relative_to(root))
    values: list[dict[str, Any]] = read_json(_manifest_path(task_id), [])
    current = target.read_bytes()
    found = False
    for value in values:
        if value["path"] == relative:
            value["task_hash"] = _hash(current)
            found = True
            break
    if not found:
        raise RuntimeError("Edit baseline was not recorded")
    atomic_write_json(_manifest_path(task_id), values)


def task_diff(task_id: str, root: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    combined: list[str] = []
    for change in tracked_changes(task_id):
        target = resolve_inside(root, change.path)
        baseline = _task_dir(task_id) / change.baseline_file
        before = baseline.read_text(encoding="utf-8", errors="replace").splitlines(
            keepends=True
        )
        after_text = (
            target.read_text(encoding="utf-8", errors="replace")
            if target.exists()
            else ""
        )
        after = after_text.splitlines(keepends=True)
        diff = "".join(
            difflib.unified_diff(
                before,
                after,
                fromfile=f"a/{change.path}",
                tofile=f"b/{change.path}",
            )
        )
        matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
        hunks: list[dict[str, Any]] = []
        for index, group in enumerate(matcher.get_grouped_opcodes(n=3), start=1):
            group = list(group)
            old_start = group[0][1]
            old_end = group[-1][2]
            new_start = group[0][3]
            new_end = group[-1][4]
            hunk_diff = "".join(
                difflib.unified_diff(
                    before[old_start:old_end],
                    after[new_start:new_end],
                    fromfile=f"a/{change.path}",
                    tofile=f"b/{change.path}",
                    n=3,
                )
            )
            hunks.append(
                {
                    "hunk_id": f"{change.path}:{index}",
                    "old_start": old_start,
                    "old_count": old_end - old_start,
                    "new_start": new_start,
                    "new_count": new_end - new_start,
                    "diff": hunk_diff,
                }
            )
        current_hash = _hash(target.read_bytes()) if target.exists() else _hash(b"")
        status = "task_version" if current_hash == change.task_hash else "changed_externally"
        files.append(
            {
                "path": change.path,
                "status": status,
                "diff": diff,
                "original_hash": change.original_hash,
                "task_hash": change.task_hash,
                "current_hash": current_hash,
                "hunks": hunks,
            }
        )
        if diff:
            combined.append(diff)
    return {"files": files, "diff": "\n".join(combined)}


def rollback_task(task_id: str, root: Path) -> dict[str, Any]:
    restored: list[str] = []
    conflicts: list[str] = []
    for change in tracked_changes(task_id):
        target = resolve_inside(root, change.path)
        current = target.read_bytes() if target.exists() else b""
        if _hash(current) != change.task_hash:
            conflicts.append(change.path)
            continue
        baseline = _task_dir(task_id) / change.baseline_file
        if not change.original_existed:
            target.unlink(missing_ok=True)
            restored.append(change.path)
            continue
        original = baseline.read_bytes()
        temporary = target.with_name(f".{target.name}.aicodex-rollback")
        try:
            temporary.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(original)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        restored.append(change.path)
    if restored:
        remaining = [
            value
            for value in read_json(_manifest_path(task_id), [])
            if value["path"] not in set(restored)
        ]
        atomic_write_json(_manifest_path(task_id), remaining)
    return {"restored": restored, "conflicts": conflicts}


def review_file(
    task_id: str,
    root: Path,
    path: str,
    decision: str,
) -> dict[str, Any]:
    if decision not in {"accepted", "rejected"}:
        raise ValueError("Review decision must be accepted or rejected")
    change = next(
        (item for item in tracked_changes(task_id) if item.path == path),
        None,
    )
    if change is None:
        raise ValueError("Task file was not found")
    result: dict[str, Any] = {"path": path, "decision": decision}
    if decision == "rejected":
        rollback = rollback_files(task_id, root, [path])
        result.update(rollback)
        if path in rollback["restored"]:
            remaining = [
                item
                for item in read_json(_manifest_path(task_id), [])
                if item["path"] != path
            ]
            atomic_write_json(_manifest_path(task_id), remaining)
    _record_review(task_id, f"file:{path}", decision)
    return result


def review_hunk(
    task_id: str,
    root: Path,
    path: str,
    hunk_id: str,
    decision: str,
) -> dict[str, Any]:
    if decision not in {"accepted", "rejected"}:
        raise ValueError("Review decision must be accepted or rejected")
    diff_data = task_diff(task_id, root)
    file_data = next(
        (item for item in diff_data["files"] if item["path"] == path),
        None,
    )
    if file_data is None:
        raise ValueError("Task file was not found")
    hunk = next(
        (item for item in file_data["hunks"] if item["hunk_id"] == hunk_id),
        None,
    )
    if hunk is None:
        raise ValueError("Diff hunk was not found")
    if decision == "rejected":
        if file_data["status"] != "task_version":
            raise ValueError("File changed externally; hunk rejection is unsafe")
        change = next(item for item in tracked_changes(task_id) if item.path == path)
        target = resolve_inside(root, path)
        baseline = (_task_dir(task_id) / change.baseline_file).read_text(
            encoding="utf-8",
            errors="replace",
        ).splitlines(keepends=True)
        current = target.read_text(
            encoding="utf-8",
            errors="replace",
        ).splitlines(keepends=True)
        replacement = baseline[
            hunk["old_start"] : hunk["old_start"] + hunk["old_count"]
        ]
        start = hunk["new_start"]
        end = start + hunk["new_count"]
        updated = current[:start] + replacement + current[end:]
        temporary = target.with_name(f".{target.name}.aicodex-hunk-review")
        try:
            temporary.write_text("".join(updated), encoding="utf-8")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        record_after_edit(task_id, root, target)
    _record_review(task_id, f"hunk:{hunk_id}", decision)
    return {"path": path, "hunk_id": hunk_id, "decision": decision}


def rollback_files(
    task_id: str,
    root: Path,
    paths: list[str],
) -> dict[str, Any]:
    selected = set(paths)
    restored: list[str] = []
    conflicts: list[str] = []
    for change in tracked_changes(task_id):
        if change.path not in selected:
            continue
        target = resolve_inside(root, change.path)
        current = target.read_bytes() if target.exists() else b""
        if _hash(current) != change.task_hash:
            conflicts.append(change.path)
            continue
        if not change.original_existed:
            target.unlink(missing_ok=True)
            restored.append(change.path)
            continue
        baseline = _task_dir(task_id) / change.baseline_file
        temporary = target.with_name(f".{target.name}.aicodex-file-review")
        try:
            temporary.write_bytes(baseline.read_bytes())
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        restored.append(change.path)
    return {"restored": restored, "conflicts": conflicts}


def _record_review(task_id: str, item_id: str, decision: str) -> None:
    path = _task_dir(task_id) / "review.json"
    values = read_json(path, {})
    values[item_id] = decision
    atomic_write_json(path, values)
