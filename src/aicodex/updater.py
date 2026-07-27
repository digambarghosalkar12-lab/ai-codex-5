from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import __version__
from .paths import app_home, ensure_app_dirs
from .security import service_token
from .service import start_service, stop_service
from .state import atomic_write_json, read_json


MAX_MANIFEST_BYTES = 1_000_000
MAX_ARCHIVE_ENTRIES = 20_000
MAX_EXTRACTED_BYTES = 4_000_000_000
UPDATE_SCHEMA_VERSION = 1


class UpdateError(RuntimeError):
    pass


@dataclass(frozen=True)
class VerifiedRelease:
    version: str
    channel: str
    notes: str
    artifact_url: str
    artifact_sha256: str
    artifact_size: int
    architecture: str
    minimum_macos: str
    key_id: str


def canonical_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def load_update_config() -> dict[str, Any]:
    text = resources.files("aicodex").joinpath("update-config.json").read_text(
        encoding="utf-8"
    )
    value = json.loads(text)
    override = os.environ.get("AICODEX_UPDATE_MANIFEST_URL")
    if override:
        value["manifest_url"] = override
    return value


def verify_manifest(
    envelope: dict[str, Any],
    trusted_keys: dict[str, str],
    *,
    architecture: str | None = None,
) -> VerifiedRelease:
    if set(envelope) != {"payload", "signature"}:
        raise UpdateError("Signed manifest must contain only payload and signature")
    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        raise UpdateError("Signed manifest payload is invalid")
    if payload.get("schema_version") != UPDATE_SCHEMA_VERSION:
        raise UpdateError("Unsupported update manifest schema")
    key_id = str(payload.get("key_id", ""))
    encoded_key = trusted_keys.get(key_id)
    if not encoded_key:
        raise UpdateError(f"Update signing key is not trusted: {key_id or 'missing'}")
    try:
        public_key = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(encoded_key, validate=True)
        )
        signature = base64.b64decode(str(envelope["signature"]), validate=True)
        public_key.verify(signature, canonical_payload(payload))
    except (ValueError, InvalidSignature) as error:
        raise UpdateError("Update manifest signature is invalid") from error

    target_architecture = architecture or platform.machine()
    artifacts = payload.get("artifacts")
    artifact = artifacts.get(target_architecture) if isinstance(artifacts, dict) else None
    if not isinstance(artifact, dict):
        raise UpdateError(f"No update artifact supports {target_architecture}")
    url = str(artifact.get("url", ""))
    digest = str(artifact.get("sha256", "")).lower()
    size = int(artifact.get("size", 0) or 0)
    if not url or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise UpdateError("Update artifact metadata is invalid")
    if size <= 0 or size > MAX_EXTRACTED_BYTES:
        raise UpdateError("Update artifact size is invalid")
    version = str(payload.get("version", ""))
    _version_tuple(version)
    minimum_macos = str(payload.get("minimum_macos", "13.0"))
    _version_tuple(minimum_macos)
    return VerifiedRelease(
        version=version,
        channel=str(payload.get("channel", "stable")),
        notes=str(payload.get("notes", "")),
        artifact_url=url,
        artifact_sha256=digest,
        artifact_size=size,
        architecture=target_architecture,
        minimum_macos=minimum_macos,
        key_id=key_id,
    )


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.fullmatch(r"(\d+(?:\.\d+)*)(?:[.-]?(?:dev|a|b|rc)\d*)?(?:\+[-.\w]+)?", value)
    if not match:
        raise UpdateError(f"Invalid version: {value}")
    result = tuple(int(part) for part in match.group(1).split("."))
    if not result or any(part < 0 for part in result):
        raise UpdateError(f"Invalid version: {value}")
    return result


def is_newer(candidate: str, current: str = __version__) -> bool:
    left = _version_tuple(candidate)
    right = _version_tuple(current)
    length = max(len(left), len(right))
    normalized_left = left + (0,) * (length - len(left))
    normalized_right = right + (0,) * (length - len(right))
    if normalized_left != normalized_right:
        return normalized_left > normalized_right
    candidate_prerelease = bool(re.search(r"(?:dev|a|b|rc)\d*", candidate))
    current_prerelease = bool(re.search(r"(?:dev|a|b|rc)\d*", current))
    return current_prerelease and not candidate_prerelease


def _read_url(
    url: str,
    max_bytes: int,
    *,
    allow_file: bool = False,
) -> bytes:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "file":
        if not allow_file:
            raise UpdateError("Local update sources require development mode")
        path = Path(urllib.request.url2pathname(parsed.path))
        if path.stat().st_size > max_bytes:
            raise UpdateError("Update response exceeds its size limit")
        return path.read_bytes()
    if parsed.scheme != "https":
        raise UpdateError("Update sources must use HTTPS")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"AI-Codex-Updater/{__version__}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if urllib.parse.urlparse(response.geturl()).scheme != "https":
                raise UpdateError("Update redirect downgraded HTTPS")
            declared = int(response.headers.get("Content-Length", "0") or 0)
            if declared > max_bytes:
                raise UpdateError("Update response exceeds its size limit")
            data = response.read(max_bytes + 1)
    except (OSError, urllib.error.URLError) as error:
        raise UpdateError(f"Update download failed: {error}") from error
    if len(data) > max_bytes:
        raise UpdateError("Update response exceeds its size limit")
    return data


def check_for_update(
    manifest_url: str | None = None,
    *,
    trusted_keys: dict[str, str] | None = None,
    allow_file: bool = False,
) -> dict[str, Any]:
    config = load_update_config()
    url = manifest_url or config.get("manifest_url")
    keys = trusted_keys if trusted_keys is not None else config.get("trusted_keys", {})
    if not url:
        return {
            "configured": False,
            "current_version": __version__,
            "update_available": False,
            "reason": "No signed update manifest URL is configured",
            "rollback_available": rollback_available(),
        }
    raw = _read_url(str(url), MAX_MANIFEST_BYTES, allow_file=allow_file)
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError as error:
        raise UpdateError("Update manifest is not valid JSON") from error
    release = verify_manifest(envelope, keys)
    if _version_tuple(platform.mac_ver()[0] or "0") < _version_tuple(
        release.minimum_macos
    ):
        raise UpdateError(
            f"AI Codex {release.version} requires macOS {release.minimum_macos} or newer"
        )
    return {
        "configured": True,
        "current_version": __version__,
        "update_available": is_newer(release.version),
        "release": release.__dict__,
        "rollback_available": rollback_available(),
    }


def rollback_available() -> bool:
    record = read_json(ensure_app_dirs()["state"] / "update-rollback.json", {})
    return (
        record.get("status") == "installed"
        and Path(str(record.get("backup_app", ""))).exists()
        and Path(str(record.get("backup_runtime", ""))).exists()
    )


def download_artifact(
    release: VerifiedRelease,
    destination: Path,
    *,
    allow_file: bool = False,
) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = _read_url(
        release.artifact_url,
        release.artifact_size,
        allow_file=allow_file,
    )
    if len(data) != release.artifact_size:
        raise UpdateError("Downloaded update size does not match the signed manifest")
    digest = hashlib.sha256(data).hexdigest()
    if digest != release.artifact_sha256:
        raise UpdateError("Downloaded update checksum does not match the signed manifest")
    descriptor, temporary = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".download",
    )
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)
    return destination


def safe_extract(archive_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False, mode=0o700)
    total = 0
    with tarfile.open(archive_path, "r:*") as archive:
        members = archive.getmembers()
        if len(members) > MAX_ARCHIVE_ENTRIES:
            raise UpdateError("Update archive contains too many entries")
        for member in members:
            path = PurePosixPath(member.name)
            if (
                not path.parts
                or path.is_absolute()
                or ".." in path.parts
                or member.issym()
                or member.islnk()
                or member.isdev()
            ):
                raise UpdateError(f"Unsafe update archive entry: {member.name}")
            total += max(0, member.size)
            if total > MAX_EXTRACTED_BYTES:
                raise UpdateError("Update archive expands beyond its safety limit")
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o755)
                continue
            if not member.isfile():
                raise UpdateError(f"Unsupported update archive entry: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            source = archive.extractfile(member)
            if source is None:
                raise UpdateError(f"Unreadable update archive entry: {member.name}")
            descriptor = os.open(
                target,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                member.mode & 0o755 or 0o600,
            )
            with os.fdopen(descriptor, "wb") as output:
                shutil.copyfileobj(source, output)
                output.flush()
                os.fsync(output.fileno())


def validate_staged_release(
    root: Path,
    release: VerifiedRelease,
    *,
    production: bool,
) -> tuple[Path, Path, str]:
    metadata_path = root / "release.json"
    app = root / "AI Codex.app"
    wheelhouse = root / "wheelhouse"
    if not metadata_path.is_file() or not app.is_dir() or not wheelhouse.is_dir():
        raise UpdateError("Update artifact is missing required release components")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if metadata.get("version") != release.version:
        raise UpdateError("Update artifact version does not match its signed manifest")
    plist_path = app / "Contents/Info.plist"
    try:
        plist = plistlib.loads(plist_path.read_bytes())
    except (OSError, plistlib.InvalidFileException) as error:
        raise UpdateError("Update application metadata is invalid") from error
    if plist.get("CFBundleIdentifier") != "local.aicodex.desktop":
        raise UpdateError("Update application has an unexpected bundle identifier")
    if str(plist.get("CFBundleShortVersionString")) != release.version:
        raise UpdateError("Update application version does not match the release")
    _run_gate(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)])
    if production:
        details = _run_gate(
            ["/usr/bin/codesign", "-dv", "--verbose=4", str(app)],
            combine_output=True,
        )
        if "Authority=Developer ID Application:" not in details:
            raise UpdateError("Update is not signed with a Developer ID Application identity")
        _run_gate(["/usr/sbin/spctl", "-a", "-t", "exec", "-vv", str(app)])
        _run_gate(["/usr/bin/xcrun", "stapler", "validate", str(app)])
    wheels = list(wheelhouse.glob("aicodex_local-*.whl"))
    if len(wheels) != 1:
        raise UpdateError("Update wheelhouse must contain exactly one AI Codex wheel")
    runtime_version = str(metadata.get("runtime_version", release.version))
    _version_tuple(runtime_version)
    return app, wheelhouse, runtime_version


def _run_gate(arguments: list[str], *, combine_output: bool = False) -> str:
    result = subprocess.run(
        arguments,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        raise UpdateError(output or f"Release validation failed: {arguments[0]}")
    return output if combine_output else result.stdout.strip()


def _build_runtime(wheelhouse: Path, destination: Path, version: str) -> None:
    result = subprocess.run(
        ["/usr/bin/python3", "-m", "venv", str(destination)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        raise UpdateError(result.stderr.strip() or "Could not create staged runtime")
    pip = destination / "bin/pip"
    result = subprocess.run(
        [
            str(pip),
            "install",
            "--no-index",
            "--find-links",
            str(wheelhouse),
            f"aicodex-local=={version}",
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if result.returncode != 0:
        raise UpdateError(result.stderr.strip() or "Could not install staged runtime")
    smoke = subprocess.run(
        [str(destination / "bin/aicodex"), "--version"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if smoke.returncode != 0 or version not in smoke.stdout:
        raise UpdateError("Staged runtime failed its version smoke test")


def _wait_for_service_version(expected_version: str, port: int = 5055) -> bool:
    token = service_token()
    for _ in range(50):
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/health",
                headers={"Authorization": f"Bearer {token}"},
            )
            with urllib.request.urlopen(request, timeout=1) as response:
                value = json.load(response)
                if response.status == 200 and value.get("version") == expected_version:
                    return True
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            pass
        time.sleep(0.1)
    return False


def apply_release(
    release: VerifiedRelease,
    archive_path: Path,
    *,
    applications_dir: Path | None = None,
    production: bool = True,
    health_check: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    paths = ensure_app_dirs()
    updates = paths["home"] / "updates"
    updates.mkdir(parents=True, exist_ok=True, mode=0o700)
    application_root = applications_dir or (Path.home() / "Applications")
    application_root.mkdir(parents=True, exist_ok=True)
    target_app = application_root / "AI Codex.app"
    target_runtime = paths["home"] / "runtime"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_root = paths["home"] / "backups" / f"{__version__}-{stamp}"
    backup_root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.TemporaryDirectory(dir=updates, prefix="stage-") as temporary:
        extracted = Path(temporary) / "release"
        safe_extract(archive_path, extracted)
        staged_app, wheelhouse, runtime_version = validate_staged_release(
            extracted,
            release,
            production=production,
        )
        staged_runtime = Path(temporary) / "runtime"
        _build_runtime(wheelhouse, staged_runtime, runtime_version)
        if health_check is not None and not health_check(str(staged_runtime / "bin/aicodex")):
            raise UpdateError("Staged runtime failed its pre-install health check")

        backup_root.mkdir(mode=0o700)
        record = {
            "from_version": __version__,
            "to_version": release.version,
            "created_at": stamp,
            "target_app": str(target_app),
            "target_runtime": str(target_runtime),
            "backup_app": str(backup_root / "AI Codex.app"),
            "backup_runtime": str(backup_root / "runtime"),
            "status": "installing",
        }
        atomic_write_json(paths["state"] / "update-rollback.json", record)
        stop_service()
        installed_app = False
        installed_runtime = False
        try:
            if target_app.exists():
                os.replace(target_app, backup_root / "AI Codex.app")
            if target_runtime.exists():
                os.replace(target_runtime, backup_root / "runtime")
            os.replace(staged_app, target_app)
            installed_app = True
            os.replace(staged_runtime, target_runtime)
            installed_runtime = True
            result = subprocess.run(
                [str(target_runtime / "bin/aicodex"), "service", "start"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                env={**os.environ, "AICODEX_HOME": str(paths["home"])},
            )
            if result.returncode != 0:
                raise UpdateError(result.stderr.strip() or "Updated service failed to start")
            post_install_healthy = (
                health_check(str(target_runtime / "bin/aicodex"))
                if health_check is not None
                else _wait_for_service_version(runtime_version)
            )
            if not post_install_healthy:
                raise UpdateError("Updated runtime failed its post-install health check")
            record["status"] = "installed"
            atomic_write_json(paths["state"] / "update-rollback.json", record)
            return {
                "status": "installed",
                "version": release.version,
                "restart_required": True,
                "rollback": str(backup_root),
            }
        except Exception as error:
            try:
                stop_service()
            except Exception:
                pass
            if installed_app and target_app.exists():
                shutil.move(str(target_app), str(Path(temporary) / "failed.app"))
            if installed_runtime and target_runtime.exists():
                shutil.move(str(target_runtime), str(Path(temporary) / "failed-runtime"))
            if (backup_root / "AI Codex.app").exists():
                os.replace(backup_root / "AI Codex.app", target_app)
            if (backup_root / "runtime").exists():
                os.replace(backup_root / "runtime", target_runtime)
            record["status"] = "rolled_back"
            record["error"] = str(error)
            atomic_write_json(paths["state"] / "update-rollback.json", record)
            if target_runtime.exists():
                subprocess.run(
                    [str(target_runtime / "bin/aicodex"), "service", "start"],
                    capture_output=True,
                    timeout=30,
                    check=False,
                    env={**os.environ, "AICODEX_HOME": str(paths["home"])},
                )
            raise UpdateError(f"Update failed and was rolled back: {error}") from error


def rollback_update() -> dict[str, Any]:
    state_file = ensure_app_dirs()["state"] / "update-rollback.json"
    record = read_json(state_file, {})
    if record.get("status") != "installed":
        raise UpdateError("No installed update has an available rollback")
    target_app = Path(record["target_app"])
    target_runtime = Path(record["target_runtime"])
    backup_app = Path(record["backup_app"])
    backup_runtime = Path(record["backup_runtime"])
    if not backup_app.exists() or not backup_runtime.exists():
        raise UpdateError("Rollback snapshot is incomplete")
    failed_root = backup_app.parent / f"replaced-{time.strftime('%Y%m%d-%H%M%S')}"
    failed_root.mkdir(mode=0o700)
    stop_service()
    os.replace(target_app, failed_root / "AI Codex.app")
    os.replace(target_runtime, failed_root / "runtime")
    os.replace(backup_app, target_app)
    os.replace(backup_runtime, target_runtime)
    record["status"] = "rolled_back_by_user"
    atomic_write_json(state_file, record)
    subprocess.run(
        [str(target_runtime / "bin/aicodex"), "service", "start"],
        capture_output=True,
        timeout=30,
        check=False,
        env={**os.environ, "AICODEX_HOME": str(app_home())},
    )
    return {"status": "rolled_back", "version": record.get("from_version")}
