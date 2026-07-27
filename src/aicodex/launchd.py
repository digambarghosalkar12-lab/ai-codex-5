from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Any

from .paths import app_home, ensure_app_dirs


LABEL = "com.aicodex.local.service"


def launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def launch_domain() -> str:
    return f"gui/{os.getuid()}"


def launch_target() -> str:
    return f"{launch_domain()}/{LABEL}"


def definition(port: int) -> dict[str, Any]:
    paths = ensure_app_dirs()
    return {
        "Label": LABEL,
        "ProgramArguments": [
            sys.executable,
            "-m",
            "aicodex.cli",
            "service",
            "run",
            "--port",
            str(port),
        ],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Interactive",
        "ThrottleInterval": 5,
        "StandardOutPath": str(paths["logs"] / "service.log"),
        "StandardErrorPath": str(paths["logs"] / "service.log"),
        "WorkingDirectory": str(Path.home()),
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "AICODEX_HOME": str(app_home().resolve()),
        },
        "SoftResourceLimits": {"NumberOfFiles": 1024},
    }


def install(port: int) -> Path:
    path = launch_agent_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = plistlib.dumps(definition(port), fmt=plistlib.FMT_XML, sort_keys=True)
    temporary = path.with_suffix(".plist.tmp")
    temporary.write_bytes(payload)
    temporary.chmod(0o600)
    os.replace(temporary, path)
    return path


def available() -> bool:
    return sys.platform == "darwin" and Path("/bin/launchctl").is_file()


def _launchctl(*arguments: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/launchctl", *arguments],
        capture_output=True,
        text=True,
        timeout=10,
        check=check,
    )


def is_loaded() -> bool:
    if not available():
        return False
    return _launchctl("print", launch_target()).returncode == 0


def bootstrap(port: int) -> None:
    path = install(port)
    already_loaded = is_loaded()
    if not already_loaded:
        result = _launchctl("bootstrap", launch_domain(), str(path))
        if result.returncode != 0 and "already bootstrapped" not in result.stderr.lower():
            raise RuntimeError(result.stderr.strip() or "launchd bootstrap failed")
        return  # RunAtLoad starts a newly bootstrapped job.
    result = _launchctl("kickstart", "-k", launch_target())
    if result.returncode != 0:
        # launchd can transition to unloaded between print and kickstart.
        retry = _launchctl("bootstrap", launch_domain(), str(path))
        if retry.returncode != 0 and "already bootstrapped" not in retry.stderr.lower():
            raise RuntimeError(
                retry.stderr.strip() or result.stderr.strip() or "launchd start failed"
            )


def bootout() -> None:
    if not available() or not is_loaded():
        return
    result = _launchctl("bootout", launch_target())
    if result.returncode != 0 and "no such process" not in result.stderr.lower():
        raise RuntimeError(result.stderr.strip() or "launchd bootout failed")
