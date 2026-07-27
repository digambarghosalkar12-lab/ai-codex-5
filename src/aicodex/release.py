from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import platform
import tarfile
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .updater import canonical_payload


def _add_tree(
    archive: tarfile.TarFile,
    source: Path,
    archive_name: str,
    epoch: int,
) -> None:
    paths = [source, *sorted(source.rglob("*"))]
    for path in paths:
        relative = path.relative_to(source)
        name = Path(archive_name) / relative
        if path.is_symlink():
            raise RuntimeError(f"Release input contains a symlink: {path}")
        info = archive.gettarinfo(str(path), arcname=str(name))
        info.uid = 0
        info.gid = 0
        info.uname = ""
        info.gname = ""
        info.mtime = epoch
        if info.isfile():
            with path.open("rb") as handle:
                archive.addfile(info, handle)
        elif info.isdir():
            archive.addfile(info)
        else:
            raise RuntimeError(f"Unsupported release input: {path}")


def create_artifact(
    app: Path,
    wheelhouse: Path,
    output: Path,
    *,
    version: str,
    runtime_version: str,
    epoch: int | None = None,
) -> Path:
    if not app.is_dir() or not wheelhouse.is_dir():
        raise RuntimeError("Release app and wheelhouse must exist")
    timestamp = epoch if epoch is not None else int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = json.dumps(
        {
            "schema_version": 1,
            "version": version,
            "runtime_version": runtime_version,
            "architecture": platform.machine(),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=timestamp) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                info = tarfile.TarInfo("release.json")
                info.size = len(metadata)
                info.mode = 0o600
                info.mtime = timestamp
                archive.addfile(info, io.BytesIO(metadata))
                _add_tree(archive, app, "AI Codex.app", timestamp)
                _add_tree(archive, wheelhouse, "wheelhouse", timestamp)
    os.replace(temporary, output)
    return output


def sign_manifest(
    artifact: Path,
    output: Path,
    *,
    version: str,
    key_id: str,
    private_key_path: Path,
    artifact_url: str,
    minimum_macos: str = "13.0",
    channel: str = "stable",
    notes: str = "",
) -> dict[str, Any]:
    private = serialization.load_pem_private_key(
        private_key_path.read_bytes(),
        password=None,
    )
    if not isinstance(private, Ed25519PrivateKey):
        raise RuntimeError("Release private key must be Ed25519")
    payload = {
        "schema_version": 1,
        "key_id": key_id,
        "version": version,
        "channel": channel,
        "minimum_macos": minimum_macos,
        "notes": notes,
        "artifacts": {
            platform.machine(): {
                "url": artifact_url,
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                "size": artifact.stat().st_size,
            }
        },
    }
    signature = private.sign(canonical_payload(payload))
    envelope = {
        "payload": payload,
        "signature": base64.b64encode(signature).decode(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(envelope, indent=2, sort_keys=True) + "\n")
    return envelope


def generate_development_key(private_path: Path, public_path: Path) -> None:
    private = Ed25519PrivateKey.generate()
    private_path.write_bytes(
        private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    private_path.chmod(0o600)
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    public_path.write_text(base64.b64encode(public).decode() + "\n")


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python -m aicodex.release")
    commands = parser.add_subparsers(dest="command", required=True)
    artifact = commands.add_parser("artifact")
    artifact.add_argument("--app", type=Path, required=True)
    artifact.add_argument("--wheelhouse", type=Path, required=True)
    artifact.add_argument("--output", type=Path, required=True)
    artifact.add_argument("--version", required=True)
    artifact.add_argument("--runtime-version", required=True)
    manifest = commands.add_parser("manifest")
    manifest.add_argument("--artifact", type=Path, required=True)
    manifest.add_argument("--output", type=Path, required=True)
    manifest.add_argument("--version", required=True)
    manifest.add_argument("--key-id", required=True)
    manifest.add_argument("--private-key", type=Path, required=True)
    manifest.add_argument("--artifact-url", required=True)
    manifest.add_argument("--minimum-macos", default="13.0")
    manifest.add_argument("--channel", default="stable")
    manifest.add_argument("--notes", default="")
    key = commands.add_parser("generate-development-key")
    key.add_argument("--private-key", type=Path, required=True)
    key.add_argument("--public-key", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "artifact":
        create_artifact(
            args.app,
            args.wheelhouse,
            args.output,
            version=args.version,
            runtime_version=args.runtime_version,
        )
    elif args.command == "manifest":
        sign_manifest(
            args.artifact,
            args.output,
            version=args.version,
            key_id=args.key_id,
            private_key_path=args.private_key,
            artifact_url=args.artifact_url,
            minimum_macos=args.minimum_macos,
            channel=args.channel,
            notes=args.notes,
        )
    else:
        generate_development_key(args.private_key, args.public_key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
