from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .doctor import checks_as_json, run_checks, smoke_test
from .diagnostics import create_support_bundle
from .evals import run_agent_evaluation
from .gui import serve
from .lifecycle import (
    component_inventory,
    hardware_profile,
    pull_models,
    repair as lifecycle_repair,
    set_profile,
)
from .paths import ensure_app_dirs
from .project import git_status, register_project
from .reset import RESET_TARGETS, reset
from .service import (
    DEFAULT_PORT,
    run_service,
    service_info,
    start_desktop_service,
    start_service,
    stop_service,
)
from .security import delete_service_token, service_token
from .setup import apply_owned_setup, setup_status
from .updater import (
    UpdateError,
    VerifiedRelease,
    apply_release,
    check_for_update,
    download_artifact,
    load_update_config,
    rollback_update,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aicodex")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="Diagnose the local runtime")
    doctor.add_argument("--project", type=Path)
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--smoke-test", action="store_true")

    project = commands.add_parser("project", help="Inspect and register a project")
    project.add_argument("path", type=Path, nargs="?", default=Path.cwd())

    status = commands.add_parser("status", help="Show project and runtime status")
    status.add_argument("path", type=Path, nargs="?", default=Path.cwd())

    open_gui = commands.add_parser("open", help="Open the local project GUI")
    open_gui.add_argument("path", type=Path, nargs="?", default=Path.cwd())
    open_gui.add_argument("--port", type=int, default=0)
    open_gui.add_argument("--no-browser", action="store_true")

    reset_parser = commands.add_parser("reset", help="Reset local AI Codex data")
    reset_parser.add_argument("target", choices=RESET_TARGETS)
    reset_parser.add_argument("--yes", action="store_true")

    commands.add_parser("init", help="Create the local application directories")

    service = commands.add_parser("service", help="Manage the local background service")
    service_commands = service.add_subparsers(dest="service_command", required=True)
    for name in ("start", "restart", "desktop-start", "desktop-restart", "run"):
        subcommand = service_commands.add_parser(name)
        subcommand.add_argument("--port", type=int, default=DEFAULT_PORT)
        if name == "run":
            subcommand.add_argument(
                "--owner",
                choices=("launchd", "desktop", "manual"),
                default="launchd",
            )
    service_commands.add_parser("stop")
    service_commands.add_parser("status")
    service_commands.add_parser("credential", help=argparse.SUPPRESS)

    support = commands.add_parser(
        "support-bundle",
        help="Create a redacted local diagnostic archive",
    )
    support.add_argument("--output", type=Path)

    setup = commands.add_parser("setup", help="Inspect or repair first-run readiness")
    setup_commands = setup.add_subparsers(dest="setup_command", required=True)
    setup_status_parser = setup_commands.add_parser("status")
    setup_status_parser.add_argument("--json", action="store_true")
    setup_apply = setup_commands.add_parser("apply-owned")
    setup_apply.add_argument("--json", action="store_true")

    evaluate = commands.add_parser(
        "evaluate",
        help="Run deterministic agent quality and safety evaluations",
    )
    evaluate.add_argument("--json", action="store_true")
    evaluate.add_argument("--live-model", action="store_true")

    lifecycle = commands.add_parser("lifecycle", help="Inspect managed components")
    lifecycle.add_argument("--json", action="store_true")

    repair_parser = commands.add_parser("repair", help="Diagnose or repair the installation")
    repair_parser.add_argument("--apply", action="store_true")
    repair_parser.add_argument("--json", action="store_true")

    update = commands.add_parser("update", help="Check update readiness")
    update.add_argument("--json", action="store_true")
    update.add_argument("--manifest")
    update.add_argument(
        "--trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64_PUBLIC_KEY",
    )
    update.add_argument("--download", action="store_true")
    update.add_argument("--apply", action="store_true")
    update.add_argument("--rollback", action="store_true")
    update.add_argument("--yes", action="store_true")
    update.add_argument("--development", action="store_true", help=argparse.SUPPRESS)

    models = commands.add_parser("models", help="Manage local model profiles")
    model_commands = models.add_subparsers(dest="models_command", required=True)
    models_status = model_commands.add_parser("status")
    models_status.add_argument("--json", action="store_true")
    models_profile = model_commands.add_parser("profile")
    models_profile.add_argument("profile", choices=("efficient", "balanced", "maximum"))
    models_pull = model_commands.add_parser("install")
    models_pull.add_argument("profile", choices=("efficient", "balanced", "maximum"))
    models_pull.add_argument("--include-optional", action="store_true")
    return parser


def _print_checks(checks) -> int:
    symbols = {"ok": "✓", "warning": "!", "error": "✗"}
    for check in checks:
        print(f"{symbols[check.status]} {check.name}: {check.detail}")
        if check.repair:
            print(f"  Repair: {check.repair}")
    return 1 if any(check.status == "error" for check in checks) else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "init":
        paths = ensure_app_dirs()
        print(f"AI Codex initialized at {paths['home']}")
        return 0

    if args.command == "doctor":
        checks = run_checks(args.project)
        if args.smoke_test:
            checks.append(smoke_test())
        if args.json:
            print(checks_as_json(checks))
            return 1 if any(check.status == "error" for check in checks) else 0
        return _print_checks(checks)

    if args.command == "project":
        profile = register_project(args.path)
        print(f"Project: {profile.path}")
        print(f"Languages: {', '.join(profile.languages) or 'not detected'}")
        print(f"Package manager: {profile.package_manager or 'not detected'}")
        print(f"Tests: {', '.join(profile.test_commands) or 'not detected'}")
        return 0

    if args.command == "status":
        profile = register_project(args.path)
        status = git_status(Path(profile.path))
        print(f"AI Codex {__version__}")
        print(f"Project: {profile.path}")
        print("Git: not a repository" if status is None else f"Git: {status or 'clean'}")
        return 0

    if args.command == "open":
        register_project(args.path)
        serve(args.path, port=args.port, launch_browser=not args.no_browser)
        return 0

    if args.command == "reset":
        targets = ", ".join(RESET_TARGETS[args.target])
        if not args.yes:
            print(f"Refusing non-interactive reset of: {targets}", file=sys.stderr)
            print("Run again with --yes after reviewing the target.", file=sys.stderr)
            return 2
        if args.target in {"runtime", "all"}:
            stop_service()
            delete_service_token()
        removed = reset(args.target)
        print("Nothing to remove." if not removed else "Removed:\n" + "\n".join(map(str, removed)))
        return 0

    if args.command == "service":
        try:
            if args.service_command == "run":
                run_service(args.port, args.owner)
                return 0
            if args.service_command == "credential":
                print(service_token())
                return 0
            if args.service_command == "start":
                result = start_service(args.port)
            elif args.service_command == "restart":
                stop_service()
                result = start_service(args.port)
            elif args.service_command == "desktop-start":
                result = start_desktop_service(args.port)
            elif args.service_command == "desktop-restart":
                stop_service()
                result = start_desktop_service(args.port)
            elif args.service_command == "stop":
                result = stop_service()
            else:
                result = service_info()
            print(f"AI Codex service: {'running' if result['running'] else 'stopped'}")
            if result.get("pid"):
                print(f"PID: {result['pid']}")
            print(f"Port: {result['port']}")
            owner = result.get("owner")
            lifecycle = "launchd" if result.get("managed") else (
                "desktop-owned" if owner == "desktop" else "manual"
            )
            print(f"Lifecycle: {lifecycle}")
            return 0 if result["running"] or args.service_command == "stop" else 1
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 1

    if args.command == "support-bundle":
        destination = args.output.expanduser().resolve() if args.output else None
        bundle = create_support_bundle(destination)
        print(f"Created redacted support bundle: {bundle}")
        return 0

    if args.command == "setup":
        result = (
            apply_owned_setup()
            if args.setup_command == "apply-owned"
            else setup_status()
        )
        status = result.get("status", result)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(
                "AI Codex setup: "
                + ("ready" if status["ready"] else "attention required")
            )
            for step in status["steps"]:
                symbol = "✓" if step["status"] == "ok" else "!"
                print(f"{symbol} {step['title']}: {step['detail']}")
            if status.get("next_action"):
                print(f"Next action: {status['next_action']}")
        return 0 if status["can_open_workspace"] else 1

    if args.command == "evaluate":
        result = run_agent_evaluation(live_model=args.live_model)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(
                f"Agent quality: {result['score']}% "
                f"({result['passed']}/{result['total']})"
            )
            for case in result["cases"]:
                symbol = "✓" if case["passed"] else "✗"
                print(f"{symbol} {case['case_id']}: {case['detail']}")
        return 0 if result["gate_passed"] else 1

    if args.command == "lifecycle":
        hardware = asdict(hardware_profile())
        inventory = [asdict(item) for item in component_inventory()]
        if args.json:
            print(json.dumps({"hardware": hardware, "components": inventory}, indent=2))
        else:
            print(
                f"Mac: {hardware['model']} · {hardware['memory_gb']} GB memory · "
                f"{hardware['free_disk_gb']} GB free"
            )
            print(f"Recommended profile: {hardware['recommended_profile']}")
            for item in inventory:
                symbol = "✓" if item["status"] == "ok" else "!" if item["status"] in {"warning", "optional"} else "✗"
                print(f"{symbol} {item['name']}: {item['detail']}")
        return 1 if any(item["status"] == "error" for item in inventory) else 0

    if args.command == "repair":
        result = lifecycle_repair(args.apply)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"Repair status: {result['status']}")
            for action in result["actions"]:
                print(f"- {action['component']}: {action['result']}")
            if not result["actions"]:
                print("No repair actions are required.")
        return 0

    if args.command == "update":
        try:
            if args.rollback:
                if not args.yes:
                    print(
                        "Refusing rollback without --yes after review.",
                        file=sys.stderr,
                    )
                    return 2
                result = rollback_update()
            else:
                if args.apply and not args.yes:
                    print(
                        "Refusing update installation without --yes after review.",
                        file=sys.stderr,
                    )
                    return 2
                config = load_update_config()
                keys = dict(config.get("trusted_keys", {}))
                for item in args.trusted_key:
                    if "=" not in item:
                        raise UpdateError("--trusted-key must use KEY_ID=BASE64 format")
                    key_id, encoded = item.split("=", 1)
                    keys[key_id] = encoded
                result = check_for_update(
                    args.manifest,
                    trusted_keys=keys,
                    allow_file=args.development,
                )
                if (args.download or args.apply) and result.get("configured"):
                    if not result.get("update_available"):
                        raise UpdateError("The signed release is not newer than this version")
                    release = VerifiedRelease(**result["release"])
                    artifact = (
                        ensure_app_dirs()["home"]
                        / "updates"
                        / f"aicodex-{release.version}-{release.architecture}.tar.gz"
                    )
                    download_artifact(
                        release,
                        artifact,
                        allow_file=args.development,
                    )
                    result["downloaded_to"] = str(artifact)
                    if args.apply:
                        result["installation"] = apply_release(
                            release,
                            artifact,
                            production=not args.development,
                        )
            if args.json:
                print(json.dumps(result, indent=2))
            elif result.get("status") == "rolled_back":
                print(f"Rolled back to AI Codex {result.get('version', 'previous')}")
            elif not result.get("configured", True):
                print(f"Current version: {result['current_version']}")
                print(f"Updates unavailable: {result['reason']}")
            else:
                print(f"Current version: {result['current_version']}")
                release = result.get("release", {})
                if result.get("update_available"):
                    print(f"Verified update available: {release.get('version')}")
                    print(release.get("notes", ""))
                else:
                    print("AI Codex is up to date.")
                if result.get("downloaded_to"):
                    print(f"Downloaded and verified: {result['downloaded_to']}")
                if result.get("installation"):
                    print("Update installed. Restart AI Codex to use the new app.")
            return 0
        except UpdateError as error:
            if args.json:
                print(json.dumps({"error": str(error)}, indent=2))
            else:
                print(f"Update blocked: {error}", file=sys.stderr)
            return 1

    if args.command == "models":
        if args.models_command == "profile":
            set_profile(args.profile)
            print(f"Model profile set to: {args.profile}")
            return 0
        if args.models_command == "install":
            installed = pull_models(args.profile, args.include_optional)
            print("Installed models:")
            for model in installed:
                print(f"- {model}")
            return 0
        inventory = [
            asdict(item)
            for item in component_inventory()
            if item.component_id == "coding_model" or item.component_id.startswith("model:")
        ]
        if args.json:
            print(json.dumps(inventory, indent=2))
        else:
            for item in inventory:
                print(f"{item['name']}: {item['status']}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
