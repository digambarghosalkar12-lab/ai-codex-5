# AI Codex v6 Foundation

This directory describes the maintainable replacement for the legacy
self-generating installer. The original installer remains available during the
migration, but new behavior belongs in importable, testable source modules.

## Product contract

AI Codex is local-first. Project content does not leave the Mac unless a future
cloud provider is explicitly enabled and approved. Normal operation must be
available through a small command surface:

```text
aicodex init
aicodex project [path]
aicodex open [path]
aicodex status [path]
aicodex doctor [--json] [--smoke-test]
aicodex setup status [--json]
aicodex setup apply-owned [--json]
aicodex support-bundle [--output directory]
aicodex reset <target> --yes
```

The agent internally enforces three execution modes:

- Ask: read-only repository analysis.
- Plan: read-only investigation plus a persistent execution plan.
- Code: controlled patches, commands, tests, and final diff review.

The native app presents one Codex-style composer. It infers whether a request
needs conversation, read-only planning, or implementation and records that
routing decision in Activity. Developers do not have to select a mode.
Infrastructure settings and model names do not belong in the normal task flow.

The native SwiftUI application lives under `apps/macos`. It is the primary
developer experience; the browser GUI remains a lightweight fallback and API
development surface. Both clients use the same local agent service.

Local builds use an ad-hoc signature. Public distribution requires an Apple
Developer ID signature and notarization. The native app is connected to the
persistent inspect/patch/test/review service.

## Desktop service ownership

The installer registers the isolated `aicodex service` as a per-user launchd
agent, and the desktop checks its health every four seconds. launchd starts it
at login and restarts unexpected exits. Start, restart, stop, and status
operations target the named launchd job and only terminate a recorded process
after verifying its command. The service binds to `127.0.0.1`, requires a
generated 256-bit token stored in macOS Keychain, and exposes project-scoped
inspection and file operations.

The Files workspace omits common generated directories and limits editable
files to 2 MB. Reads and writes traverse the selected project using
descriptor-relative operations with no symlink following. Saves use atomic
replacement inside the already-open parent directory and reject modification
conflicts.

The HTTP service bounds simultaneous requests and active model tasks. Health
reports these limits, lifecycle ownership, and credential backend. Diagnostic
archives redact credentials and contain only bounded service logs and runtime
health—never source files, prompts, task journals, or repository indexes.

## First-run readiness and recovery

The CLI publishes a stable readiness document with required setup steps,
consent requirements, workspace usability, full task readiness, hardware-based
profile guidance, and one prioritized next action. The native onboarding guide
consumes this document directly.

Safe repair is limited to components AI Codex owns. External developer tools
and model downloads are labeled for manual action or explicit confirmation.
The guide can be skipped without claiming full readiness and can always be
reopened from Settings. Troubleshooting provides diagnostics, retry, service
log reveal, and redacted support-bundle creation without exposing the normal
Task page to infrastructure detail.

## Lifecycle management

The component manifest records the desktop version, service API version, and
hardware requirements and model names for Efficient, Balanced, and Maximum
Intelligence profiles. `aicodex lifecycle` reports hardware and installed
components, `aicodex repair` diagnoses owned components, and
`aicodex models install` performs explicit Ollama model downloads.

The native Settings window exposes component checks, repair, signed update
state, profile selection, and confirmed model installation. Updates fail closed
until a production HTTPS manifest and pinned Ed25519 key are configured.

The manifest signature binds the release version, channel, architecture,
minimum macOS version, notes, URL, byte size, and SHA-256 digest. Downloads are
size bounded, redirects may not downgrade HTTPS, and archive extraction rejects
absolute paths, traversal, links, devices, excessive entries, and expansion
bombs. Production validation requires Developer ID signing, Gatekeeper
acceptance, and a stapled notarization ticket.

The installer builds an offline runtime in staging and smoke-tests it before
changing the installation. It then snapshots and atomically replaces the app
and runtime, restarts the owned service, and rolls both components back if a
post-install health check fails. An explicit retained-snapshot rollback is
available from both CLI and Settings. Release packaging refuses production mode
without external signing, notarization, Ed25519-key, and HTTPS configuration.

## Transparent agent execution

Agent tasks use a bounded local loop with at most thirty model/tool steps. The
model returns one typed JSON action at a time. Supported operations are
project-contained file reads, repository search, exact single-match atomic
replacement, and detected validation commands. Ask and Plan reject write
operations at the tool boundary.

Every phase, model request, search, file read, edit, command, command result,
error, and completion is persisted as an ordered JSONL event journal. The
desktop Task page remains intentionally quiet, while Activity shows the full
journal and the currently running service and Ollama models.

Explicitly attached images are bounded to four files of 4 MB each and sent only
to the local `qwen2.5vl:7b` endpoint. Its visual analysis is trust-labeled
before entering the coding-model context. When `nomic-embed-text` is available,
bounded semantic file ranking complements lexical and symbol retrieval; model
use is recorded as an embedding Activity event.

## Safe change ownership

Before a task's first edit to a file, AI Codex stores its exact current content
and hash outside the repository. After each task write, it records the resulting
hash. This distinguishes task-owned work from changes that already belonged to
the developer.

The service exposes task diff, cancellation, pause/resume, privileged-operation
approval, and rollback operations.
Rollback compares the current file with the last task hash and refuses to
overwrite later edits. Routine project edits apply immediately and are
recoverable through Undo All, Undo File, and Undo Hunk. Approval decisions are
reserved for privileged network, dependency, deletion, and Git operations;
they are durable, auditable, and single-decision.

Transactional `apply_patch` actions require the current SHA-256 for every file
and validate all requested exact replacements before writing any target. Review
data contains structured diff hunks. File and hunk undo use the same task-hash
conflict protection as full rollback.

For repositories with a detected validation command, a Code task that edited
files is prevented from finishing until validation returns exit code zero. A
failed or omitted validation keeps the task in its repair loop and ultimately
fails rather than presenting unverified work as complete.

## Recovery and indexing

Pause and cancellation are durable control files checked at model and command
boundaries. Service startup finds tasks left in Running or Queued state, marks
them Interrupted, and writes a recovery event. Resume re-inspects the current
repository rather than assuming the filesystem remained unchanged.

The local repository index uses SQLite WAL storage under the AI Codex project
data directory. It incrementally records supported source files, symbols,
imports, modification times, sizes, and hashes. Generated dependency and build
directories are excluded.

Nested `AGENTS.md` instructions are labeled with the directory subtree they
govern. Context compaction is bounded and observable: authoritative rules and
the original task stay intact, recent interactions remain verbatim, and older
tool traffic is summarized into a marked context entry.

## Native activity delivery

The service publishes task events over an authenticated SSE endpoint with
ordered event IDs, keep-alive comments, terminal markers, and clean disconnect
handling. The app de-duplicates streamed and recovery-polled events by sequence.

Persistent task history can be searched without loading source content into the
UI search index. Resource snapshots expose only owned service and Ollama PID,
CPU, and memory metrics. The native Terminal view filters command events from
the complete Activity journal, and local notifications are de-duplicated by
task and terminal status.

## Safety boundary

The model never executes a raw shell string. It requests typed tools. Command
execution uses argument arrays, exact executable policies, bounded timeouts, and
`shell=False`. Filesystem requests are resolved before use and must be relative
to the selected project.

Project state, indexes, logs, and task journals live under `~/.aicodex`, not in
the selected repository. Selecting a repository must not create files or Git
commits inside it.

## Task completion contract

A Code task is complete only after:

1. The relevant repository instructions have been loaded.
2. The requested change has been implemented.
3. Relevant tests or checks have run, or the reason they could not run is shown.
4. The complete task diff is available for review and granular undo.
5. Unrelated pre-existing changes remain intact.
6. Remaining risks are reported.

## Distribution status

The native application, isolated runtime, transactional updater, rollback, and
development release pipeline are implemented. Production distribution remains
an operator configuration step requiring an Apple Developer ID, notarytool
profile, permanent offline Ed25519 release key, and HTTPS update host. The
production packaging preflight refuses to proceed until the bundled client
trust configuration matches those release inputs.
