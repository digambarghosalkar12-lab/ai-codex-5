# AI Codex contributor guidance

## Repository direction

New product behavior belongs in `src/aicodex` as importable, testable modules.
The legacy `aicodex-install.sh` remains available during migration; do not add
new generated Python or application code to that installer.

## Safety

- Keep project data local by default.
- Never execute model-provided commands with a shell.
- Resolve filesystem paths and prove they remain inside the selected project.
- Do not stage, commit, reset, or overwrite user changes automatically.
- Require an explicit decision before network access or destructive operations.

## Verification

Create the contributor environment and run:

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

Before completing a change, also run:

```bash
python3 -m compileall -q src
zsh -n install-dev.sh
git diff --check
```

## Definition of done

- Relevant tests pass.
- Security boundaries remain covered by tests.
- User-facing commands and documentation match behavior.
- Existing unrelated changes are preserved.

