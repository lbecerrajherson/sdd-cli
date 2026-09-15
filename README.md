# sdd-cli

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-1.0.0-orange)

`sdd-cli` is a small, auditable **Spec-Driven Development (SDD)** workflow engine — a vendor-neutral alternative to Kiro's persistent steering + spec workflow, with a built-in adapter for **Codex**. The core is independent of any single AI agent; the Codex adapter adds project hooks as **guardrails**, not as a security boundary.

## Quick install (recommended)

Download the latest `.whl` from [Releases](../../releases), then:

```bash
python -m pip install --user pipx
python -m pipx ensurepath
# open a new terminal
pipx install sdd_cli-1.0.0-py3-none-any.whl
sdd --version
```

## Install for development

## What 1.0 guarantees

For the normal CLI workflow, a spec moves through:

`requirements -> design -> tasks -> implementation -> verified`

A transition is rejected when its prerequisites are not current. Approvals store artifact hashes. `verify` is allowed only when:

- requirements and design are still identical to the human-approved versions;
- requirements/design/tasks pass structural and traceability checks;
- all implementation tasks are complete;
- every configured quality gate passes;
- verification evidence records artifact hashes, code fingerprint, Git commit/dirty state and gate results.

If an approved artifact or verified code later changes, `sdd spec status` reports the verification/approval as stale.

## Important security model

Codex hooks help prevent accidental or agent-driven bypasses such as direct writes to locked `design.md`, `tasks.md`, `spec.json`, or `.codex/hooks.json`, and they reject an agent command that tries to run `sdd spec approve ...`.

They are **not** a sandbox, IAM system, or cryptographic proof that only a human can approve. Repository permissions, code review, branch protection and CI remain the hard controls for high-assurance environments.

## Install for development

Python 3.10+ is required.

```bash
python -m pip install -e .[dev]
sdd --version
```

For a global tool, install the package with your preferred isolated Python CLI manager (for example `pipx`) so `sdd` is on `PATH` for Codex hooks.

## Start a project

```bash
cd your-project
sdd init --with-hooks
sdd steering init
```

Complete:

- `.sdd/steering/product.md`
- `.sdd/steering/tech.md`
- `.sdd/steering/structure.md`

Then:

```bash
sdd steering sync
sdd doctor
```

If using Codex project hooks, open `/hooks` in Codex and review/trust the current hook definitions.

## Quality gates

Configure real commands in `.sdd/steering/tech.md`:

```md
## Quality Gates (Definition of Done)
- Build: `npm run build`
- Lint: `npm run lint`
- Typecheck: `npm run typecheck`
- Unit: `npm run test:unit`
- Integration: `npm run test:integration`
- E2E: `npm run test:e2e`
- Security: `npm audit --audit-level=high`
```

Entries with `...`, `N/A`, `none`, or `-` are ignored. `verify` requires at least one real gate.

## Standard feature workflow

```bash
sdd spec new reserva-aip
# Edit requirements.md; remove placeholders and make criteria testable.
sdd spec approve requirements reserva-aip
# Human approval only.

# Edit design.md. Each Dn decision must trace to criteria.
sdd spec approve design reserva-aip
# Human approval only.

# Edit tasks.md as vertical slices with Requirements, Design and Evidence metadata.
sdd spec validate reserva-aip --strict
sdd spec start reserva-aip

sdd task done reserva-aip 1.1
# ...finish children, then parent slice...
sdd task done reserva-aip 1

sdd spec verify reserva-aip
sdd spec status reserva-aip
sdd spec archive reserva-aip
```

Non-interactive human approval requires the explicit `--human-ack` flag. The Codex `PreToolUse` guard rejects agent-driven approval commands even if that flag is supplied.

## Traceability format

Requirements use numbered acceptance criteria (`1.1`, `1.2`, ...).

Design decisions use stable IDs:

```md
### D1. Transactional reservation
...
_Requirements: 1.1, 1.2_
```

Root tasks are vertical slices:

```md
- [ ] 1. Slice: reserve an AIP room
  - [ ] 1.1 Implement minimum domain behavior
  - [ ] 1.2 Add integration test
  - [ ] 1.3 Add minimum UI
  - [ ] 1.4 Verify acceptance criteria
  - _Requirements: 1.1, 1.2_
  - _Design: D1_
  - _Evidence: tests/reservation-api.test.ts, tests/reservation-e2e.test.ts_
```

Strict validation rejects missing coverage, invalid IDs, duplicate task IDs, root tasks that are not vertical slices, and slices without evidence metadata.

## Steering modes

`sdd steering add` supports the current Kiro-style modes:

```bash
sdd steering add api-standards --inclusion always
sdd steering add typescript --inclusion fileMatch --pattern "**/*.ts"
sdd steering add migration-runbook --inclusion manual
sdd steering add api-design --inclusion auto --description "REST endpoint design work"
sdd steering sync
```

`always` content is compiled into the managed `AGENTS.md` block. Other modes are represented as explicit instructions because `AGENTS.md` itself has no native conditional-loading semantics.

## Codex hook integration

`sdd hooks install` merges SDD handlers without deleting unrelated project hooks. Handlers call the portable CLI entry point:

- `sdd hook session-start`
- `sdd hook guard`
- `sdd hook post-tool`

Both `command` and `commandWindows` are emitted. The installer does not write deprecated `[features].codex_hooks`; hooks are enabled by default in current Codex, and `sdd doctor` warns if project config explicitly sets `[features] hooks = false`.

Common direct-write patterns blocked by the guard include shell redirection, `tee`, `sed -i`, `cp`, `mv`, `rm`, PowerShell content/file commands, and common Python write forms when a protected SDD path is targeted.

## Commands

```text
sdd init [--with-hooks]
sdd doctor [--strict]

sdd steering init
sdd steering add NAME [--inclusion always|fileMatch|manual|auto]
sdd steering sync

sdd spec new NAME
sdd spec list [--archived]
sdd spec status [NAME]
sdd spec approve requirements NAME [--human-ack]
sdd spec approve design NAME [--human-ack]
sdd spec validate NAME [--strict]
sdd spec start NAME
sdd spec verify NAME [--gate NAME=COMMAND] [--require-clean]
sdd spec archive NAME [--force]
sdd spec restore NAME
sdd spec delete NAME [-y]

sdd task list NAME
sdd task done NAME ID
sdd task undo NAME ID

sdd hooks install
sdd hooks uninstall
sdd hooks test [NAME]
```

## Test the tool

```bash
python -m pytest -q --cov=sdd --cov-report=term-missing --cov-fail-under=80
```

Release 1.0 ships with adversarial tests for phase bypasses, state tampering, approval drift, verification drift, Codex hook merging, vertical-slice validation and quality-gate closure.

## Architecture

See `docs/ARCHITECTURE.md` for the core/adapters split and `SECURITY.md` for the trust model.

## License

MIT. See `LICENSE`.
