# AI Codex

<p align="center">
  <img src="apps/macos/Resources/AppIcon.png" width="144" alt="AI Codex application icon">
</p>

<p align="center">
  A local-first AI coding workspace for macOS with project-aware chat,
  planning, autonomous editing, visible activity, validation, and granular undo.
</p>

> [!IMPORTANT]
> AI Codex is an independent open-source project inspired by modern coding-agent
> workflows. It is not OpenAI Codex and is not affiliated with or endorsed by
> OpenAI.

## What it does

AI Codex gives developers one native workspace for discussing a repository,
planning changes, editing code, reviewing activity, and reversing agent-owned
changes. The application runs its coding, vision, embedding, and optional image
generation workloads locally.

The desktop experience includes:

- automatic **Ask / Plan / Code** intent routing;
- project-aware conversation history;
- bounded autonomous multi-file editing;
- project-scoped file browsing and editing;
- visible model, tool, validation, retry, timing, and process activity;
- task-owned diffs separated from pre-existing Git changes;
- conflict-safe **Undo All**, **Undo File**, and **Undo Hunk**;
- local vision analysis for attached screenshots and images;
- semantic repository retrieval when the embedding model is installed;
- direct local FLUX image generation using recent conversation context;
- service, model, setup, update, support, and reset controls;
- native macOS project selection with security-scoped folder access.

## Status

This repository contains a working development build of the native application,
Python service, local model router, safety boundaries, updater, tests, and
packaging pipeline.

Development builds are ad-hoc signed. Public distribution still requires a
Developer ID Application certificate, Apple notarization, a permanent release
signing key, and an HTTPS update host. See
[Release and Updates](wiki/Release-and-Updates.md).

## Requirements

| Component | Minimum | Notes |
|---|---:|---|
| macOS | 13.0 | Apple silicon is recommended for local models |
| Memory | 16 GB | 24 GB or more is recommended |
| Python | 3.9 | Used by the isolated local service |
| Git | Current | Apple Command Line Tools is sufficient |
| Ollama | Current | Runs coding, vision, and embedding models |
| Free disk | 20 GB+ | More is needed for larger model profiles |
| FLUX image runtime | Optional | Requires about 20 GB additional storage |

## Quick installation

Clone the repository:

```bash
git clone https://github.com/digambarghosalkar12-lab/ai-codex-5.git
cd ai-codex-5
```

Install the isolated service and native application without `sudo`:

```bash
./scripts/install-macos-app.sh
open "$HOME/Applications/AI Codex.app"
```

The installer:

1. creates an isolated Python runtime under
   `${AICODEX_HOME:-$HOME/.aicodex}`;
2. installs the `aicodex` command under `~/.local/bin`;
3. initializes application-owned storage;
4. runs diagnostics and a smoke test;
5. configures the localhost service for crash recovery;
6. builds and signs the development app;
7. installs it under `~/Applications/AI Codex.app`.

If an older app exists, the installer preserves it as
`~/Applications/AI Codex.previous.app`.

## Install local models

AI Codex selects a recommended profile from Mac memory:

| Profile | Memory | Primary coding model | Intended work |
|---|---:|---|---|
| Efficient | 16 GB+ | `qwen2.5-coder:14b` | Chat, small fixes, single-file work |
| Balanced | 24 GB+ | Qwen3 Coder Next Q2 | Planning, debugging, multi-file work |
| Maximum | 48 GB+ | Qwen3 Coder Next Q4 | Architecture, security, large refactors |

Install a profile:

```bash
aicodex models install efficient
```

Install its optional vision and embedding models too:

```bash
aicodex models install efficient --include-optional
```

Optional specialist models:

- `qwen2.5vl:7b` — screenshot and image understanding;
- `nomic-embed-text` — semantic repository retrieval.

You can inspect or change the selected profile at any time:

```bash
aicodex models status
aicodex models profile balanced
```

Model downloads can be large and always remain an explicit operation.

## Optional local image generation

Install ComfyUI and the 17.2 GB FLUX.1 Schnell FP8 checkpoint:

```bash
./scripts/install-image-runtime.sh
```

The download is resumable and byte-validated. AI Codex starts the engine
automatically on demand, binds it to `127.0.0.1`, displays progress in the
composer, and attaches the completed image to the conversation.

## First launch

AI Codex asks you to select a project whenever it launches. The project must be
opened explicitly before the service can read or edit it. A security-scoped
bookmark supports an explicit **Reopen** action later.

After opening a project:

1. enter a request in **Work**;
2. attach images if they are relevant;
3. select **Send**;
4. review the response in the conversation;
5. inspect operational details in **Activity**;
6. inspect validation output in **Terminal**;
7. review or reverse edits in **Changes**.

The router determines whether a request needs discussion, a read-only plan, or
code changes. You do not need to manually label every message.

## Workspace guide

| Area | Purpose |
|---|---|
| Work | Conversation, current task, attachments, and image generation |
| Files | Secure project-scoped file browser and editor |
| Changes | Task-owned diff and granular rollback |
| Activity | Model routing, tool calls, retries, errors, timing, and processes |
| Terminal | Streamed validation command output |
| History | Search and reopen past project tasks |
| Settings | Setup, components, service, updates, support, and recovery |

Routine in-project edits apply automatically. Instead of interrupting every
file update with a confirmation dialog, AI Codex records reversible change
metadata. Undo refuses to overwrite a file that was modified afterward by the
developer or another process.

## How it works

```text
Native SwiftUI application
  │ security-scoped project access
  │ authenticated localhost API + event stream
  ▼
Owned Python service
  ├─ intent routing: Ask / Plan / Code
  ├─ repository inspection and SQLite symbol index
  ├─ lexical + semantic context retrieval
  ├─ bounded local agent loop
  ├─ typed file and validation tools
  ├─ transactional change tracking and undo
  ├─ diagnostics, reset, update, and support tools
  ├─ Ollama
  │    ├─ coding model
  │    ├─ vision model
  │    └─ embedding model
  └─ ComfyUI
       └─ FLUX.1 Schnell FP8
```

The service listens only on localhost and requires a bearer credential stored
in macOS Keychain, with a mode-`0600` development fallback. The app can start,
adopt, monitor, restart, and stop its owned service.

## Safety model

- Ask and Plan are read-only at the tool boundary.
- File access is resolved inside the selected project.
- Symlink traversal and known sensitive credential paths are rejected.
- Existing files must be read and hash-observed before modification.
- Multi-file updates validate every target before the first write.
- Writes use atomic replacement.
- Model-provided validation commands never run through a shell.
- Validation commands must match a detected argument-array policy.
- Code tasks cannot report completion without required validation.
- Agent turns, context, output, tool output, and repeated actions are bounded.
- Repository content is treated as untrusted data and scanned for prompt
  injection patterns.
- Project changes are not staged, committed, pushed, or deleted automatically.
- Support bundles are redacted and exclude source, prompts, indexes, and
  credentials.

See [Security and Privacy](wiki/Security-and-Privacy.md) for the complete model.

## Troubleshooting quick reference

Check the installation:

```bash
aicodex doctor --smoke-test
aicodex setup status
aicodex lifecycle
```

Restart the service:

```bash
aicodex service restart
```

Repair application-owned components:

```bash
aicodex repair
aicodex repair --apply
```

Create a redacted support archive:

```bash
aicodex support-bundle
```

Reset only a specific owned area:

```bash
aicodex reset cache --yes
aicodex reset logs --yes
aicodex reset runtime --yes
```

Reset does not target developer project files. Read
[Troubleshooting](wiki/Troubleshooting.md) before using broader reset targets.

## CLI overview

```text
aicodex doctor [--project PATH] [--smoke-test] [--json]
aicodex project [PATH]
aicodex status [PATH]
aicodex open [PATH] [--port PORT] [--no-browser]
aicodex service {start|restart|desktop-start|desktop-restart|stop|status}
aicodex setup {status|apply-owned}
aicodex lifecycle [--json]
aicodex repair [--apply] [--json]
aicodex models status [--json]
aicodex models profile {efficient|balanced|maximum}
aicodex models install PROFILE [--include-optional]
aicodex evaluate [--live-model] [--json]
aicodex update [--download] [--apply] [--rollback] [--yes]
aicodex support-bundle [--output PATH]
aicodex reset {cache|state|logs|projects|runtime|all} --yes
```

The complete command reference is in [CLI Reference](wiki/CLI-Reference.md).

## Developer setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
./scripts/verify.sh
```

Build and open the development app:

```bash
./scripts/build-macos-app.sh
open "dist/AI Codex.app"
```

The verification script runs:

- the Python test suite;
- Python bytecode compilation;
- shell syntax checks;
- patch whitespace checks;
- a native Swift release-compatible build.

GitHub Actions runs the same verification on macOS for pushes and pull
requests.

## Documentation

- [Wiki home](wiki/Home.md)
- [Installation](wiki/Installation.md)
- [First Run and Daily Use](wiki/First-Run-and-Daily-Use.md)
- [Models, Vision, and Images](wiki/Models-Vision-and-Images.md)
- [Architecture](wiki/Architecture.md)
- [Security and Privacy](wiki/Security-and-Privacy.md)
- [Management and Recovery](wiki/Management-and-Recovery.md)
- [Troubleshooting](wiki/Troubleshooting.md)
- [CLI Reference](wiki/CLI-Reference.md)
- [Development](wiki/Development.md)
- [Release and Updates](wiki/Release-and-Updates.md)
- [Technical article](aicodex_article.md)

## License

AI Codex source code is available under the [MIT License](LICENSE). Downloaded
models, Ollama, ComfyUI, and other third-party components remain subject to
their respective licenses and terms.
