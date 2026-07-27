from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path


def _relative_parts(root: Path, requested: str | Path) -> tuple[Path, tuple[str, ...]]:
    resolved_root = root.expanduser().resolve(strict=True)
    requested_path = Path(requested)
    if requested_path.is_absolute():
        try:
            requested_path = requested_path.relative_to(resolved_root)
        except ValueError as error:
            raise ValueError(f"Path is outside project: {requested}") from error
    if not requested_path.parts or any(part in {"", ".", ".."} for part in requested_path.parts):
        raise ValueError(f"Invalid project path: {requested}")
    return resolved_root, requested_path.parts


def _open_parent(root: Path, requested: str | Path, *, create: bool) -> tuple[int, str]:
    resolved_root, parts = _relative_parts(root, requested)
    descriptor = os.open(resolved_root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, mode=0o755, dir_fd=descriptor)
                except FileExistsError:
                    pass
            next_descriptor = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=descriptor,
            )
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor, parts[-1]
    except Exception:
        os.close(descriptor)
        raise


def secure_read(root: Path, requested: str | Path, max_bytes: int) -> tuple[str, int]:
    parent, name = _open_parent(root, requested, create=False)
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=parent,
        )
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("Project path is not a regular file")
            if metadata.st_size > max_bytes:
                raise ValueError("File is too large to edit")
            with os.fdopen(descriptor, "r", encoding="utf-8", errors="replace") as handle:
                return handle.read(max_bytes + 1), metadata.st_mtime_ns
        except Exception:
            try:
                os.close(descriptor)
            except OSError:
                pass
            raise
    finally:
        os.close(parent)


def secure_write(
    root: Path,
    requested: str | Path,
    content: str,
    expected_modified: int = 0,
) -> int:
    parent, name = _open_parent(root, requested, create=True)
    temporary = f".{name}.aicodex-{secrets.token_hex(6)}"
    descriptor: int | None = None
    try:
        if expected_modified:
            try:
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError as error:
                raise ValueError("File changed on disk; reload before saving") from error
            if current.st_mtime_ns != expected_modified:
                raise ValueError("File changed on disk; reload before saving")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(temporary, flags, 0o600, dir_fd=parent)
        data = content.encode("utf-8")
        offset = 0
        while offset < len(data):
            offset += os.write(descriptor, data[offset:])
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = None
        os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
        os.fsync(parent)
        return os.stat(name, dir_fd=parent, follow_symlinks=False).st_mtime_ns
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass
        os.close(parent)
