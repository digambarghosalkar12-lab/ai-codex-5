from __future__ import annotations

from pathlib import Path

import pytest

from aicodex.safe_files import secure_read, secure_write


def test_secure_read_write_and_conflict(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    modified = secure_write(root, "src/app.py", "first")
    assert secure_read(root, "src/app.py", 100) == ("first", modified)
    with pytest.raises(ValueError, match="changed on disk"):
        secure_write(root, "src/app.py", "second", modified - 1)


def test_secure_io_rejects_symlink_components(tmp_path: Path) -> None:
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        secure_write(root, "linked/secret.txt", "blocked")
    assert not (outside / "secret.txt").exists()


def test_secure_read_rejects_file_symlink(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (root / "link.txt").symlink_to(outside)
    with pytest.raises(OSError):
        secure_read(root, "link.txt", 100)
