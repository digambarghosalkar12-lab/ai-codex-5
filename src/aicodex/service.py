from __future__ import annotations

import json
import os
import re
import secrets
import signal
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .agent import (
    cancel_task,
    list_tasks,
    pause_task,
    read_events,
    recover_interrupted_tasks,
    resume_agent_task,
    start_agent_task,
    task_status,
)
from .resources import resource_snapshot
from .approvals import decide_approval, list_approvals
from .change_tracking import review_file, review_hunk, rollback_task
from .doctor import run_checks
from .evals import latest_evaluation
from .image_generation import (
    generation_status,
    image_runtime_status,
    start_generation,
)
from .launchd import available as launchd_available
from .launchd import bootstrap as launchd_bootstrap
from .launchd import bootout as launchd_bootout
from .launchd import is_loaded as launchd_is_loaded
from .paths import ensure_app_dirs
from .project import git_status, inspect_project
from .safe_files import secure_read, secure_write
from .security import credential_status, service_token
from .state import atomic_write_json, read_json


DEFAULT_PORT = 5055
MAX_FILE_BYTES = 2_000_000
MAX_REQUEST_BYTES = 17_000_000
MAX_CONCURRENT_REQUESTS = 16
MAX_ACTIVE_TASKS = 2
MAX_AUTH_FAILURES = 12
AUTH_FAILURE_WINDOW_SECONDS = 10.0
_TASK_START_LOCK = threading.Lock()


def _runtime_files() -> tuple[Path, Path, Path]:
    runtime = ensure_app_dirs()["run"]
    return runtime / "service.json", runtime / "service.token", runtime / "service.log"


def _token() -> str:
    return service_token()


def service_info() -> dict[str, Any]:
    state_file, _, _ = _runtime_files()
    state = read_json(state_file, {})
    pid = int(state.get("pid", 0) or 0)
    port = int(state.get("port", DEFAULT_PORT) or DEFAULT_PORT)
    running = _owned_process(pid) and _health(port)
    if state and not running and _health(port):
        discovered_pid = _discover_service_pid(port)
        if discovered_pid:
            pid = discovered_pid
            running = True
            atomic_write_json(
                state_file,
                {
                    "pid": pid,
                    "port": port,
                    "owner": state.get("owner", "manual"),
                },
            )
    managed = launchd_is_loaded() if launchd_available() else False
    owner = _process_owner(pid) if running else None
    owner = owner or str(state.get("owner", "launchd" if managed else "manual"))
    if running and state.get("owner") != owner:
        atomic_write_json(state_file, {"pid": pid, "port": port, "owner": owner})
    return {
        "running": running,
        "pid": pid if running else None,
        "port": port,
        "managed": managed,
        "owner": owner,
    }


def _owned_process(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        result = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except OSError:
        return False
    command = result.stdout
    return result.returncode == 0 and "aicodex" in command and "service run" in command


def _process_owner(pid: int) -> str | None:
    if pid <= 1:
        return None
    try:
        result = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except OSError:
        return None
    match = re.search(r"--owner (desktop|manual|launchd)\b", result.stdout)
    return match.group(1) if match else None


def _discover_service_pid(port: int) -> int | None:
    try:
        result = subprocess.run(
            ["/bin/ps", "-axo", "pid=,command="],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except OSError:
        return None
    marker = f"service run --port {port}"
    for line in result.stdout.splitlines():
        if "aicodex" not in line or marker not in line:
            continue
        pid_text = line.strip().split(maxsplit=1)[0]
        if pid_text.isdigit() and _owned_process(int(pid_text)):
            return int(pid_text)
    return None


def _health(port: int) -> bool:
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": f"Bearer {_token()}"},
        )
        with urllib.request.urlopen(request, timeout=1) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def start_service(port: int = DEFAULT_PORT) -> dict[str, Any]:
    current = service_info()
    if current["running"]:
        return current
    if launchd_available() and not os.environ.get("AICODEX_NO_LAUNCHD"):
        launchd_bootstrap(port)
        for _ in range(60):
            if _health(port):
                return service_info()
            time.sleep(0.1)
        raise RuntimeError("AI Codex launchd service failed its health check")
    return _start_manual_service(port, owner="manual")


def _start_manual_service(port: int, *, owner: str) -> dict[str, Any]:
    state_file, _, log_file = _runtime_files()
    log_handle = log_file.open("a", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "aicodex.cli",
            "service",
            "run",
            "--port",
            str(port),
            "--owner",
            owner,
        ],
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
        env={**os.environ, "AICODEX_SERVICE_OWNER": owner},
    )
    log_handle.close()
    for _ in range(40):
        if process.poll() is None and _health(port):
            atomic_write_json(
                state_file,
                {"pid": process.pid, "port": port, "owner": owner},
            )
            return service_info()
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError(f"AI Codex service failed to start; see {log_file}")


def start_desktop_service(port: int = DEFAULT_PORT) -> dict[str, Any]:
    """Run the service in the desktop app's macOS responsibility chain.

    LaunchAgents do not reliably inherit the desktop app's user-selected-folder
    permissions. Re-spawning from the app keeps project access attributable to
    the app while retaining an independently running local service process.
    """
    current = service_info()
    if current["running"] and current.get("owner") == "desktop" and not current["managed"]:
        return current
    stop_service()
    return _start_manual_service(port, owner="desktop")


def stop_service() -> dict[str, Any]:
    current = service_info()
    pid = int(current.get("pid") or 0)
    if current.get("managed"):
        launchd_bootout()
        # A previous manual service can share the same state during migration.
        # Continue below and terminate that owned process if launchd did not.
        for _ in range(20):
            if not _owned_process(pid):
                break
            time.sleep(0.1)
    if not current["running"] or not _owned_process(pid):
        return {
            "running": False,
            "pid": None,
            "port": current["port"],
            "managed": False,
            "owner": current.get("owner", "manual"),
        }
    os.kill(pid, signal.SIGTERM)
    for _ in range(40):
        if not _owned_process(pid):
            break
        time.sleep(0.1)
    if _owned_process(pid):
        raise RuntimeError("AI Codex service did not stop gracefully")
    return {
        "running": False,
        "pid": None,
        "port": current["port"],
        "managed": False,
        "owner": current.get("owner", "manual"),
    }


class ServiceServer(ThreadingHTTPServer):
    token: str

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._request_slots = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)
        self._auth_lock = threading.Lock()
        self._auth_failures: dict[str, list[float]] = {}

    def auth_allowed(self, address: str) -> bool:
        now = time.monotonic()
        with self._auth_lock:
            recent = [
                timestamp
                for timestamp in self._auth_failures.get(address, [])
                if now - timestamp < AUTH_FAILURE_WINDOW_SECONDS
            ]
            self._auth_failures[address] = recent
            return len(recent) < MAX_AUTH_FAILURES

    def record_auth_failure(self, address: str) -> None:
        with self._auth_lock:
            self._auth_failures.setdefault(address, []).append(time.monotonic())

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._request_slots.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Connection: close\r\n"
                    b"Content-Length: 28\r\n\r\n"
                    b'{"error":"Service is busy"}'
                )
            finally:
                self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


class ServiceHandler(BaseHTTPRequestHandler):
    server: ServiceServer

    def log_message(self, format: str, *args) -> None:
        print(f"{self.log_date_time_string()} {format % args}", flush=True)

    def _authorized(self) -> bool:
        expected = f"Bearer {self.server.token}"
        return secrets.compare_digest(self.headers.get("Authorization", ""), expected)

    def _json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > MAX_REQUEST_BYTES:
            raise ValueError("Invalid request size")
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError("JSON object required")
        return value

    def _require_auth(self) -> bool:
        address = self.client_address[0]
        if self._authorized():
            return True
        if not self.server.auth_allowed(address):
            self._json(
                {"error": "Too many authentication failures; retry shortly"},
                HTTPStatus.TOO_MANY_REQUESTS,
            )
            return False
        self.server.record_auth_failure(address)
        self._json({"error": "Unauthorized"}, HTTPStatus.UNAUTHORIZED)
        return False

    def do_GET(self) -> None:
        if not self._require_auth():
            return
        parsed = urlparse(self.path)
        route = parsed.path
        if route == "/health":
            backend, _ = credential_status()
            self._json(
                {
                    "status": "ok",
                    "version": __version__,
                    "pid": os.getpid(),
                    "managed": launchd_is_loaded() if launchd_available() else False,
                    "credential_backend": backend,
                    "limits": {
                        "requests": MAX_CONCURRENT_REQUESTS,
                        "active_tasks": MAX_ACTIVE_TASKS,
                        "auth_failures_per_window": MAX_AUTH_FAILURES,
                    },
                    "checks": [asdict(check) for check in run_checks()],
                }
            )
        elif route == "/api/service":
            self._json(service_info())
        elif route == "/api/processes":
            models: list[dict[str, str]] = []
            ollama = shutil.which("ollama")
            if ollama:
                result = subprocess.run(
                    [ollama, "ps"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                for line in result.stdout.splitlines()[1:]:
                    fields = line.split()
                    if fields:
                        models.append({"name": fields[0], "detail": " ".join(fields[1:])})
            info = service_info()
            self._json(
                {
                    "service": {
                        "name": "AI Codex service",
                        "pid": info.get("pid"),
                        "status": "running" if info["running"] else "stopped",
                    },
                    "models": models,
                }
            )
        elif route == "/api/resources":
            info = service_info()
            self._json(resource_snapshot(info.get("pid")))
        elif route == "/api/quality":
            self._json(latest_evaluation())
        elif route == "/api/images/status":
            self._json(image_runtime_status())
        elif route.startswith("/api/images/"):
            job_id = route.split("/")[3]
            self._json(generation_status(job_id))
        elif route == "/api/tasks":
            parameters = parse_qs(parsed.query)
            query = parameters.get("query", [""])[0]
            limit = int(parameters.get("limit", ["100"])[0])
            self._json(
                list_tasks(
                    query,
                    limit,
                    project=parameters.get("project", [""])[0],
                    conversation_id=parameters.get("conversation_id", [""])[0],
                )
            )
        elif route.startswith("/api/tasks/") and route.endswith("/stream"):
            task_id = route.split("/")[3]
            after = int(parse_qs(parsed.query).get("after", ["0"])[0])
            self._event_stream(task_id, after)
        elif route.startswith("/api/tasks/") and route.endswith("/events"):
            task_id = route.split("/")[3]
            after = int(parse_qs(parsed.query).get("after", ["0"])[0])
            self._json([asdict(event) for event in read_events(task_id, after)])
        elif route.startswith("/api/tasks/") and route.endswith("/approvals"):
            task_id = route.split("/")[3]
            self._json([asdict(item) for item in list_approvals(task_id)])
        elif route.startswith("/api/tasks/"):
            task_id = route.split("/")[3]
            self._json(task_status(task_id))
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _event_stream(self, task_id: str, after: int) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        sequence = after
        terminal_seen = 0
        try:
            while True:
                events = read_events(task_id, sequence)
                for event in events:
                    payload = json.dumps(asdict(event), ensure_ascii=False)
                    self.wfile.write(f"id: {event.sequence}\n".encode())
                    self.wfile.write(b"event: activity\n")
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    sequence = event.sequence
                if events:
                    self.wfile.flush()
                status = task_status(task_id)["task"].get("status")
                if status in {"completed", "failed", "cancelled", "paused", "interrupted"}:
                    terminal_seen += 1
                    if terminal_seen >= 2:
                        self.wfile.write(b"event: end\ndata: {}\n\n")
                        self.wfile.flush()
                        self.close_connection = True
                        return
                else:
                    terminal_seen = 0
                if not events:
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_POST(self) -> None:
        if not self._require_auth():
            return
        try:
            body = self._body()
            route = self.path.split("?", 1)[0]
            if route == "/api/images":
                self._json(
                    start_generation(str(body.get("prompt", ""))),
                    HTTPStatus.ACCEPTED,
                )
            elif route == "/api/tasks":
                root = Path(str(body.get("project", ""))).expanduser().resolve()
                with _TASK_START_LOCK:
                    active = [
                        task
                        for task in list_tasks("", 1000)
                        if task.get("status") in {"queued", "running"}
                    ]
                    if len(active) >= MAX_ACTIVE_TASKS:
                        self._json(
                            {
                                "error": (
                                    f"At most {MAX_ACTIVE_TASKS} agent tasks may run at once"
                                )
                            },
                            HTTPStatus.TOO_MANY_REQUESTS,
                        )
                        return
                    task = start_agent_task(
                        root,
                        str(body.get("mode", "")),
                        str(body.get("objective", "")),
                        str(body.get("conversation_id", "")),
                        tuple(
                            str(image)
                            for image in body.get("images", [])
                            if isinstance(image, str)
                        )
                        if isinstance(body.get("images"), list)
                        else (),
                    )
                self._json(asdict(task), HTTPStatus.CREATED)
            elif route.startswith("/api/tasks/") and route.endswith("/cancel"):
                task_id = route.split("/")[3]
                cancel_task(task_id)
                self._json({"status": "cancellation_requested"})
            elif route.startswith("/api/tasks/") and route.endswith("/pause"):
                task_id = route.split("/")[3]
                pause_task(task_id)
                self._json({"status": "pause_requested"})
            elif route.startswith("/api/tasks/") and route.endswith("/resume"):
                task_id = route.split("/")[3]
                task = resume_agent_task(task_id)
                self._json(asdict(task))
            elif route.startswith("/api/tasks/") and route.endswith("/rollback"):
                task_id = route.split("/")[3]
                status = task_status(task_id)
                project = Path(str(status["task"].get("project", ""))).resolve()
                result = rollback_task(task_id, project)
                self._json(result)
            elif route.startswith("/api/tasks/") and route.endswith("/review/file"):
                task_id = route.split("/")[3]
                status = task_status(task_id)
                project = Path(str(status["task"].get("project", ""))).resolve()
                result = review_file(
                    task_id,
                    project,
                    str(body.get("path", "")),
                    str(body.get("decision", "")),
                )
                self._json(result)
            elif route.startswith("/api/tasks/") and route.endswith("/review/hunk"):
                task_id = route.split("/")[3]
                status = task_status(task_id)
                project = Path(str(status["task"].get("project", ""))).resolve()
                result = review_hunk(
                    task_id,
                    project,
                    str(body.get("path", "")),
                    str(body.get("hunk_id", "")),
                    str(body.get("decision", "")),
                )
                self._json(result)
            elif route.startswith("/api/tasks/") and "/approvals/" in route:
                parts = route.split("/")
                task_id = parts[3]
                approval_id = parts[5]
                approval = decide_approval(
                    task_id,
                    approval_id,
                    str(body.get("decision", "")),
                )
                self._json(asdict(approval))
            elif route == "/api/project/inspect":
                root = Path(str(body.get("project", ""))).expanduser().resolve()
                profile = inspect_project(root)
                self._json(
                    {
                        "profile": asdict(profile),
                        "git_status": git_status(root),
                    }
                )
            elif route == "/api/file/read":
                root = Path(str(body.get("project", ""))).expanduser().resolve()
                requested = str(body.get("path", ""))
                content, modified = secure_read(root, requested, MAX_FILE_BYTES)
                self._json(
                    {
                        "path": requested,
                        "content": content,
                        "modified": modified,
                    }
                )
            elif route == "/api/file/write":
                root = Path(str(body.get("project", ""))).expanduser().resolve()
                requested = str(body.get("path", ""))
                content = str(body.get("content", ""))
                expected = int(body.get("expected_modified", 0) or 0)
                if len(content.encode()) > MAX_FILE_BYTES:
                    raise ValueError("File is too large to edit")
                try:
                    modified = secure_write(root, requested, content, expected)
                except ValueError as error:
                    if "changed on disk" in str(error):
                        self._json({"error": str(error)}, HTTPStatus.CONFLICT)
                        return
                    raise
                self._json(
                    {
                        "status": "saved",
                        "path": requested,
                        "modified": modified,
                    }
                )
            else:
                self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)


def run_service(port: int = DEFAULT_PORT, owner: str = "launchd") -> None:
    recovered = recover_interrupted_tasks()
    if recovered:
        print(f"Recovered {len(recovered)} interrupted task(s)", flush=True)
    server = ServiceServer(("127.0.0.1", port), ServiceHandler)
    server.token = _token()
    state_file, _, _ = _runtime_files()
    atomic_write_json(
        state_file,
        {
            "pid": os.getpid(),
            "port": port,
            "owner": owner,
        },
    )
    print(f"AI Codex service listening on 127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
