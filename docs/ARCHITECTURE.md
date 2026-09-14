# Architecture

## Goal

Keep workflow semantics independent from any specific coding agent. Agent-specific integration belongs in adapters and hooks.

## Modules

- `sdd/core.py`: state schema, atomic persistence, locks, hashes, approval drift, code fingerprints, Git evidence.
- `sdd/parsers.py`: steering frontmatter, requirement IDs, design IDs, task blocks and traceability metadata.
- `sdd/validation.py`: Definition of Ready checks and strict end-to-end traceability validation.
- `sdd/quality.py`: project quality-gate discovery and execution.
- `sdd/hooks.py`: portable hook entry points and SDD guard policy.
- `sdd/adapters/codex.py`: Codex-specific `hooks.json` merge/remove/config diagnostics.
- `sdd/templates.py`: persistent steering/spec/AGENTS templates.
- `sdd/cli.py`: user-facing orchestration only.

## State model

The canonical state is `.sdd/specs/<name>/spec.json`, schema version 1. It is owned by the CLI, not by the agent or human editor.

Phase transitions:

1. `requirements`: only requirements are editable.
2. `design`: current human-approved requirements exist.
3. `tasks`: current human-approved design exists.
4. `implementation`: strict spec validation succeeded and work has begun.
5. `verified`: all tasks complete and all quality gates passed for the recorded artifacts/code fingerprint.

Approvals are content-addressed with SHA-256. Verification is evidence, not a boolean assertion.

## Drift rules

- change `requirements.md` -> requirements approval becomes stale; design/tasks cannot advance;
- reapprove requirements -> design approval resets; downstream files are preserved, not destroyed;
- change `design.md` -> design approval becomes stale;
- task mutation -> prior verification becomes stale;
- code change after verify -> `status` detects a different code fingerprint and reports stale verification.

## Concurrency and persistence

State/task mutations use a small cross-platform lock file and atomic `os.replace` writes. This reduces partial writes and accidental concurrent mutations; it is not a distributed lock.

## Agent adapters

The core has no Codex import or dependency. Codex integration lives under `sdd/adapters/`. Future Claude Code/OpenCode adapters should map their lifecycle mechanisms to the same core invariants rather than duplicating workflow logic.
