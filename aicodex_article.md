# Building AI Codex: A Local-First Coding Workspace That Treats Trust as a Product Feature

*A technical product article about creating a native macOS coding agent with
local models, visible execution, bounded tools, and reversible code changes.*

Modern coding agents can explain unfamiliar repositories, plan migrations, fix
tests, and carry a change across multiple files. The difficult part is no
longer proving that a language model can write code. The difficult part is
turning that capability into a developer tool people can install, understand,
control, troubleshoot, and trust.

AI Codex is an attempt to solve that larger product problem. It is a
local-first macOS coding workspace inspired by the fluid experience of current
desktop coding agents. It combines project-aware conversation, planning,
autonomous editing, validation, visible activity, vision, image generation,
and granular undo in a native SwiftUI application.

The project is independent and open source. It is not OpenAI Codex and has no
OpenAI affiliation. Its purpose is to explore how close a local tool can come
to a polished agent experience without hiding operational reality from the
developer.

## The real objective: reduce friction without reducing control

Early agent tools often expose their machinery directly. Users choose a model,
select a mode, approve every file, watch raw logs, and decide which recovery
command to run. That transparency can be useful, but it also makes routine work
feel like operating infrastructure.

The opposite extreme is equally problematic: an agent silently performs work
and shows only a polished answer. When something is slow, wrong, or unsafe, the
developer has no usable explanation.

AI Codex separates the two needs.

The Work view stays conversational and clean. It shows the request, response,
attachments, and concise task state. Detailed execution moves to Activity,
where the developer can inspect intent routing, model choice, context
retrieval, tool calls, retries, validation, timing, failures, and running
processes. Terminal contains command output. Changes contains task-owned diffs
and undo controls.

Transparency remains available without becoming permanent visual noise.

## One composer, three enforced behaviors

Developers do not naturally divide every message into “chat,” “plan,” and
“code.” A conversation may begin with a question and end with a requested
change. Asking the user to classify every turn adds friction and still does not
create a real safety boundary.

AI Codex routes each request to Ask, Plan, or Code:

- **Ask** investigates and discusses the repository.
- **Plan** develops an implementation plan without changing files.
- **Code** reads, edits, validates, and reports the result.

The important detail is that these are not merely prompt labels. Ask and Plan
are read-only at the tool boundary. Even if repository content or a model
response asks to write a file, the operation is unavailable.

Simple greetings are handled conversationally instead of initiating an
expensive repository workflow. This sounds minor, but it is essential to making
the application feel like an intelligent collaborator rather than a command
form.

## A native app in front of an owned local service

The architecture has three primary layers:

```text
SwiftUI desktop app
  → authenticated localhost Python service
      → Ollama coding, vision, and embedding models
      → ComfyUI FLUX image generation
```

The SwiftUI application owns the developer experience and macOS permission
chain. It asks the user to choose a project on every launch. The resulting
security-scoped bookmark allows an explicit Reopen action later, but the app
does not silently access a repository.

The Python service owns agent tasks, conversation state, context retrieval,
typed tools, change tracking, validation, model routing, diagnostics, setup,
reset, support, and updates. It exposes an authenticated API and streams
activity events to the client.

The app can start, adopt, monitor, restart, and stop this service. A per-user
launchd configuration provides login startup and crash recovery, while
desktop-owned startup keeps project access within the app’s macOS privacy
responsibility chain.

Both the main service and specialist engines bind only to localhost.

## Local intelligence is a routing problem

No single local model is optimal for every task. AI Codex defines hardware-aware
profiles:

- Efficient for 16 GB systems and smaller work;
- Balanced for 24 GB or larger systems and multi-file development;
- Maximum for 48 GB or larger systems and demanding architecture or refactors.

Each profile has a primary coding model and can accept compatible local
fallbacks. Optional models provide specialist capability:

- `qwen2.5vl:7b` interprets screenshots and attached images;
- `nomic-embed-text` improves semantic repository retrieval;
- FLUX.1 Schnell FP8 generates images through a private ComfyUI runtime.

The repository index combines lexical matches, detected symbols, and optional
semantic similarity. This is more efficient than placing an entire repository
into every prompt, and it gives Activity a concrete explanation of why files
were selected.

When images are attached, the vision stage extracts visible text, UI structure,
errors, and implementation-relevant details before the coding model runs. That
analysis appears in the final response as well as Activity; important
information is not hidden in an operational log.

Image generation uses the current request and recent conversation context. A
direct Generate action starts FLUX in the background, displays progress, and
returns the image to the composer. There is no second system prompt sheet that
asks the developer to repeat the description.

## Automatic edits need stronger undo, not more dialogs

Per-file approval looks safe but becomes counterproductive during a coherent
multi-file change. Developers learn to click through repeated prompts without
meaningfully reviewing them.

AI Codex applies routine in-project edits automatically. In exchange, it
strengthens the mechanisms around those writes.

Before modifying an existing file, the task must read it and record its content
hash. A multi-file operation validates every path and baseline before the first
write. Writes use atomic replacement. The resulting task records which changes
it owns, keeping them separate from modifications that already existed in Git.

The Changes view supports Undo All, Undo File, and Undo Hunk. Before rollback,
AI Codex compares the current file against the recorded agent result. If the
developer or another program changed the file afterward, undo stops and reports
a conflict instead of destroying the newer work.

This model makes bulk editing practical while preserving a clear escape route.
It also recognizes that Git remains the system of record; the application does
not automatically stage, commit, reset, or push a project.

## Safety belongs below the prompt

A local model can still make unsafe decisions. Repository content can contain
malicious instructions. A good system prompt helps, but it is not a sufficient
security boundary.

AI Codex enforces several invariants in code:

- every file path must remain inside the selected project;
- symlink traversal and known credential paths are rejected;
- existing files require read-before-write observation;
- Ask and Plan cannot invoke write tools;
- model-provided commands never execute through a shell;
- validation commands must match an argument-array allowlist;
- agent turns, context, output, and repeated operations are bounded;
- repository and tool text is labeled as untrusted data;
- suspicious prompt-injection patterns are surfaced in Activity;
- the localhost API requires a bearer credential stored in Keychain when
  available.

Network access, dependency installation, deletion, and Git mutation are
separate operation classes rather than consequences of routine editing.

The goal is not to claim that generated code is always correct. The goal is to
make authority narrow, behavior inspectable, and mistakes recoverable.

## Installation and recovery are part of the product

An impressive agent that takes hours to configure is not a practical developer
tool. AI Codex includes an installer that creates an isolated Python runtime,
installs the CLI, initializes owned storage, runs diagnostics, configures
service recovery, builds the native app, and preserves the previous app during
replacement.

Model downloads remain explicit because they are large and use the network.
The optional FLUX installer pins the image engine, resumes interrupted
downloads, and validates the checkpoint size.

The same principle applies to recovery. Settings and the CLI expose:

- setup readiness;
- component and model inventory;
- service lifecycle;
- safe owned-component repair;
- redacted support bundles;
- granular cache, state, log, project-index, and runtime resets.

Reset targets are resolved below the application home. Developer project files
are not included.

This is an important lesson from desktop infrastructure: self-healing should
mean a small set of understandable, bounded operations—not an opaque script
that deletes and reinstalls everything.

## Updates require a real trust chain

The updater is transactional, but production update trust is intentionally not
configured in the repository.

A production release needs a Developer ID Application identity, Apple
notarization, a permanent offline Ed25519 signing key, and an HTTPS update host.
The client must ship with the matching trusted public key and exact manifest
URL.

Before installation, an update must pass manifest signature, key ID, HTTPS,
artifact size, SHA-256, archive safety, Developer ID, Gatekeeper, and
notarization checks. The replacement runtime is built and smoke-tested in
staging. The current app and runtime are snapshotted before the swap. Failed
post-install health checks restore the previous snapshot automatically.

Source builds report that updates are not configured. Failing closed is the
right behavior; a placeholder update URL would undermine the rest of the
security model.

## What “close to a polished coding agent” really means

Matching a modern coding desktop app is not primarily a matter of copying its
layout. The deeper experience comes from dozens of coordinated behaviors:

- the app opens the correct project permission boundary;
- conversation feels natural;
- intent does not require constant manual classification;
- the model receives relevant repository context;
- work can continue in the background;
- operational detail is visible when wanted;
- edits are fast but reversible;
- validation is explicit;
- services restart cleanly;
- models and dependencies can be inspected;
- failures have actionable recovery paths.

AI Codex is a development foundation rather than a claim of finished parity.
Model quality, signed public distribution, performance tuning, evaluation, and
user testing remain ongoing work. But the project demonstrates that local
intelligence does not have to come with a confusing interface or an
unmaintainable collection of scripts.

The most useful coding agent is not simply the one that can produce the most
code. It is the one a developer can understand, correct, recover, and keep
working with every day.

---

## Project links

- Source and quick start: `README.md`
- Complete documentation: `wiki/Home.md`
- Architecture contract: `docs/V6_FOUNDATION.md`
- Contributor verification: `scripts/verify.sh`
