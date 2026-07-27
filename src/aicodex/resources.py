from __future__ import annotations

import subprocess
from typing import Any

def _process_metrics(pid: int | None) -> dict[str, Any]:
    if not pid:
        return {"pid": None, "cpu_percent": 0.0, "memory_mb": 0}
    result = subprocess.run(
        ["/bin/ps", "-p", str(pid), "-o", "%cpu=,rss="],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    fields = result.stdout.split()
    if len(fields) < 2:
        return {"pid": pid, "cpu_percent": 0.0, "memory_mb": 0}
    return {
        "pid": pid,
        "cpu_percent": float(fields[0]),
        "memory_mb": round(int(fields[1]) / 1024),
    }


def resource_snapshot(service_pid: int | None = None) -> dict[str, Any]:
    ollama = subprocess.run(
        ["/usr/bin/pgrep", "-f", "ollama serve"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    ollama_pid = next(
        (int(line) for line in ollama.stdout.splitlines() if line.isdigit()),
        None,
    )
    return {
        "service": _process_metrics(service_pid),
        "ollama": _process_metrics(ollama_pid),
    }
