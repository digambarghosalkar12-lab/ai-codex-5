from __future__ import annotations

import json
import platform
import tarfile
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .doctor import run_checks
from .paths import ensure_app_dirs
from .security import credential_status, redact


MAX_LOG_BYTES = 512_000


def create_support_bundle(destination: Path | None = None) -> Path:
    """Create a compact diagnostic archive that excludes source and credentials."""
    paths = ensure_app_dirs()
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    output = (destination or Path.cwd()) / f"aicodex-support-{timestamp}.tar.gz"
    credential_backend, _ = credential_status()
    summary = redact(
        {
            "version": __version__,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "credential_backend": credential_backend,
            "checks": [asdict(check) for check in run_checks()],
        }
    )
    with tempfile.TemporaryDirectory(prefix="aicodex-support-") as temporary:
        root = Path(temporary) / "aicodex-support"
        root.mkdir(mode=0o700)
        (root / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        for name in ("service.log",):
            source = paths["logs"] / name
            if not source.is_file():
                source = paths["run"] / name
            if source.is_file():
                raw = source.read_text(encoding="utf-8", errors="replace")
                safe = str(redact(raw[-MAX_LOG_BYTES:]))
                (root / name).write_text(safe, encoding="utf-8")
        state_source = paths["run"] / "service.json"
        if state_source.is_file():
            try:
                state = redact(json.loads(state_source.read_text(encoding="utf-8")))
                (root / "service-state.json").write_text(
                    json.dumps(state, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            except (OSError, json.JSONDecodeError):
                pass
        output.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(output, "w:gz") as archive:
            archive.add(root, arcname=root.name, recursive=True)
    output.chmod(0o600)
    return output
