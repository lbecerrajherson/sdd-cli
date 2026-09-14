# Changelog

## 1.0.0 - 2026-09-13

- Replaced permissive v0.1 state with a schema-versioned phase machine.
- Added content-addressed human approvals and drift detection.
- Added strict Definition of Ready checks for requirements, design and tasks.
- Added Requirement -> Design -> Task -> Evidence traceability.
- Made vertical slices a first-class task policy.
- Reworked verification to require current approvals, strict validation, all tasks complete and configured quality gates passing.
- Added verification evidence: artifact hashes, code fingerprint, Git commit/dirty state and gate results.
- Added atomic state writes and best-effort cross-platform mutation locking.
- Reworked Codex hooks for current schema, `commandWindows`, trust workflow, stable `sdd hook ...` entry points and non-destructive hook merging.
- Expanded guard coverage for common POSIX/PowerShell/Python write paths and protected managed state.
- Added steering `fileMatchPattern` and `auto` support.
- Added `sdd doctor`, `sdd spec start`, stricter archiving and hook self-test.
- Added Windows/Linux CI matrix and coverage gate.
- Added architecture/security documentation and MIT license.
