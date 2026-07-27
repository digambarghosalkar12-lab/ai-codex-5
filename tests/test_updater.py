from __future__ import annotations

import base64
import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aicodex import updater


def _signed_manifest(artifact: Path, version: str = "6.1.0") -> tuple[dict, dict[str, str]]:
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    payload = {
        "schema_version": 1,
        "key_id": "release-1",
        "version": version,
        "channel": "stable",
        "minimum_macos": "13.0",
        "notes": "Security update",
        "artifacts": {
            "arm64": {
                "url": artifact.as_uri(),
                "sha256": updater.hashlib.sha256(artifact.read_bytes()).hexdigest(),
                "size": artifact.stat().st_size,
            }
        },
    }
    signature = private.sign(updater.canonical_payload(payload))
    envelope = {
        "payload": payload,
        "signature": base64.b64encode(signature).decode(),
    }
    return envelope, {"release-1": base64.b64encode(public).decode()}


def test_signed_manifest_verifies_and_tampering_is_rejected(tmp_path: Path) -> None:
    artifact = tmp_path / "release.tar.gz"
    artifact.write_bytes(b"release")
    envelope, keys = _signed_manifest(artifact)
    release = updater.verify_manifest(envelope, keys, architecture="arm64")
    assert release.version == "6.1.0"
    envelope["payload"]["version"] = "9.9.9"
    with pytest.raises(updater.UpdateError, match="signature is invalid"):
        updater.verify_manifest(envelope, keys, architecture="arm64")


def test_check_and_download_local_release_in_development_mode(tmp_path: Path) -> None:
    artifact = tmp_path / "release.tar.gz"
    artifact.write_bytes(b"signed artifact")
    envelope, keys = _signed_manifest(artifact)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(envelope))
    checked = updater.check_for_update(
        manifest.as_uri(),
        trusted_keys=keys,
        allow_file=True,
    )
    assert checked["update_available"] is True
    release = updater.VerifiedRelease(**checked["release"])
    downloaded = updater.download_artifact(
        release,
        tmp_path / "downloaded.tar.gz",
        allow_file=True,
    )
    assert downloaded.read_bytes() == b"signed artifact"


def test_local_update_source_is_rejected_outside_development_mode(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    with pytest.raises(updater.UpdateError, match="development mode"):
        updater.check_for_update(manifest.as_uri(), trusted_keys={})


def test_download_rejects_artifact_changed_after_manifest_signing(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "release.tar.gz"
    artifact.write_bytes(b"original")
    envelope, keys = _signed_manifest(artifact)
    release = updater.verify_manifest(envelope, keys, architecture="arm64")
    artifact.write_bytes(b"tampered")
    with pytest.raises(updater.UpdateError, match="checksum"):
        updater.download_artifact(
            release,
            tmp_path / "download.tar.gz",
            allow_file=True,
        )


def test_safe_extract_rejects_traversal_and_symlinks(tmp_path: Path) -> None:
    traversal = tmp_path / "traversal.tar"
    with tarfile.open(traversal, "w") as archive:
        info = tarfile.TarInfo("../outside")
        payload = b"escape"
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    with pytest.raises(updater.UpdateError, match="Unsafe"):
        updater.safe_extract(traversal, tmp_path / "one")
    assert not (tmp_path / "outside").exists()

    linked = tmp_path / "linked.tar"
    with tarfile.open(linked, "w") as archive:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/tmp"
        archive.addfile(info)
    with pytest.raises(updater.UpdateError, match="Unsafe"):
        updater.safe_extract(linked, tmp_path / "two")


def test_transaction_restores_previous_install_after_failed_health_check(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    applications = tmp_path / "Applications"
    old_app = applications / "AI Codex.app"
    old_runtime = home / "runtime"
    old_app.mkdir(parents=True)
    old_runtime.mkdir(parents=True)
    (old_app / "old").write_text("app")
    (old_runtime / "old").write_text("runtime")
    archive = tmp_path / "release.tar.gz"
    archive.write_bytes(b"not used")
    release = updater.VerifiedRelease(
        "6.1.0",
        "stable",
        "",
        archive.as_uri(),
        "0" * 64,
        8,
        "arm64",
        "13.0",
        "release-1",
    )

    def fake_extract(_archive: Path, destination: Path) -> None:
        (destination / "AI Codex.app").mkdir(parents=True)
        (destination / "AI Codex.app" / "new").write_text("app")
        (destination / "wheelhouse").mkdir()

    def fake_validate(root: Path, _release, *, production: bool):
        return root / "AI Codex.app", root / "wheelhouse", "6.1.0"

    def fake_runtime(_wheelhouse: Path, destination: Path, _version: str) -> None:
        (destination / "bin").mkdir(parents=True)
        executable = destination / "bin/aicodex"
        executable.write_text("#!/bin/sh\n")
        executable.chmod(0o700)

    monkeypatch.setenv("AICODEX_HOME", str(home))
    monkeypatch.setattr(updater, "safe_extract", fake_extract)
    monkeypatch.setattr(updater, "validate_staged_release", fake_validate)
    monkeypatch.setattr(updater, "_build_runtime", fake_runtime)
    monkeypatch.setattr(updater, "stop_service", lambda: {})
    monkeypatch.setattr(
        updater.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    checks = iter((True, False))
    with pytest.raises(updater.UpdateError, match="rolled back"):
        updater.apply_release(
            release,
            archive,
            applications_dir=applications,
            production=False,
            health_check=lambda _path: next(checks),
        )
    assert (old_app / "old").read_text() == "app"
    assert (old_runtime / "old").read_text() == "runtime"
    state = json.loads((home / "state/update-rollback.json").read_text())
    assert state["status"] == "rolled_back"


def test_successful_transaction_can_be_rolled_back(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    applications = tmp_path / "Applications"
    target_app = applications / "AI Codex.app"
    target_runtime = home / "runtime"
    target_app.mkdir(parents=True)
    target_runtime.mkdir(parents=True)
    (target_app / "version").write_text("old")
    (target_runtime / "version").write_text("old")
    archive = tmp_path / "release.tar.gz"
    archive.write_bytes(b"unused")
    release = updater.VerifiedRelease(
        "6.1.0", "stable", "", archive.as_uri(), "0" * 64, 6,
        "arm64", "13.0", "release-1",
    )

    def fake_extract(_archive: Path, destination: Path) -> None:
        (destination / "AI Codex.app").mkdir(parents=True)
        (destination / "AI Codex.app" / "version").write_text("new")
        (destination / "wheelhouse").mkdir()

    def fake_runtime(_wheelhouse: Path, destination: Path, _version: str) -> None:
        (destination / "bin").mkdir(parents=True)
        executable = destination / "bin/aicodex"
        executable.write_text("#!/bin/sh\n")
        executable.chmod(0o700)
        (destination / "version").write_text("new")

    monkeypatch.setenv("AICODEX_HOME", str(home))
    monkeypatch.setattr(updater, "safe_extract", fake_extract)
    monkeypatch.setattr(
        updater,
        "validate_staged_release",
        lambda root, release, production: (
            root / "AI Codex.app",
            root / "wheelhouse",
            "6.1.0",
        ),
    )
    monkeypatch.setattr(updater, "_build_runtime", fake_runtime)
    monkeypatch.setattr(updater, "stop_service", lambda: {})
    monkeypatch.setattr(
        updater.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    result = updater.apply_release(
        release,
        archive,
        applications_dir=applications,
        production=False,
        health_check=lambda _path: True,
    )
    assert result["status"] == "installed"
    assert (target_app / "version").read_text() == "new"
    assert (target_runtime / "version").read_text() == "new"
    assert updater.rollback_available() is True
    rolled_back = updater.rollback_update()
    assert rolled_back["status"] == "rolled_back"
    assert (target_app / "version").read_text() == "old"
    assert (target_runtime / "version").read_text() == "old"


def test_release_artifact_is_reproducible(tmp_path: Path) -> None:
    app = tmp_path / "AI Codex.app"
    wheels = tmp_path / "wheelhouse"
    app.mkdir()
    wheels.mkdir()
    (app / "binary").write_bytes(b"app")
    (wheels / "aicodex_local-6.1.0-py3-none-any.whl").write_bytes(b"wheel")
    first = tmp_path / "first.tar.gz"
    second = tmp_path / "second.tar.gz"
    from aicodex.release import create_artifact

    create_artifact(
        app, wheels, first, version="6.1.0", runtime_version="6.1.0", epoch=0
    )
    create_artifact(
        app, wheels, second, version="6.1.0", runtime_version="6.1.0", epoch=0
    )
    assert first.read_bytes() == second.read_bytes()
