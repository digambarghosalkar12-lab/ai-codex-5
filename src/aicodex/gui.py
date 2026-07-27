from __future__ import annotations

import json
import threading
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import __version__
from .doctor import run_checks
from .project import git_status, inspect_project
from .tasks import create_task


STATIC_DIR = Path(__file__).parent / "web"


class AppServer(ThreadingHTTPServer):
    project: Path


class AppHandler(BaseHTTPRequestHandler):
    server: AppServer

    def log_message(self, format: str, *args) -> None:
        return

    def _json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(encoded)

    def _file(self, name: str, content_type: str) -> None:
        target = STATIC_DIR / name
        encoded = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        route = urlparse(self.path).path
        if route == "/":
            self._file("index.html", "text/html; charset=utf-8")
        elif route == "/app.css":
            self._file("app.css", "text/css; charset=utf-8")
        elif route == "/app.js":
            self._file("app.js", "text/javascript; charset=utf-8")
        elif route == "/api/status":
            profile = inspect_project(self.server.project)
            checks = run_checks(self.server.project)
            self._json(
                {
                    "version": __version__,
                    "project": asdict(profile),
                    "git_status": git_status(self.server.project),
                    "health": [asdict(check) for check in checks],
                }
            )
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/tasks":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 25_000:
                raise ValueError("Invalid request size")
            body = json.loads(self.rfile.read(length))
            task = create_task(
                self.server.project,
                str(body.get("mode", "")),
                str(body.get("objective", "")),
            )
            self._json(asdict(task), HTTPStatus.CREATED)
        except (ValueError, json.JSONDecodeError) as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)


def serve(project: Path, *, port: int = 0, launch_browser: bool = True) -> None:
    root = project.expanduser().resolve()
    inspect_project(root)
    server = AppServer(("127.0.0.1", port), AppHandler)
    server.project = root
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"AI Codex GUI: {url}")
    print(f"Project: {root}")
    print("Press Control-C to stop.")
    if launch_browser:
        threading.Timer(0.2, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAI Codex GUI stopped.")
    finally:
        server.server_close()

