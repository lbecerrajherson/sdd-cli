# Release 2.0 verification - 2026-09-14

## Automated quality

- Core/CLI partition: 85 tests passed.
- Hook/subprocess partition: 20 tests passed.
- Total release cases across reproducible CI partitions: 105 passed.
- Total statement coverage on the core/CLI partition: 86.16%.
- CI coverage threshold: 85% minimum.
- Templates: 100% statement coverage.
- Parsers: 94% statement coverage.
- Review module: 96% statement coverage.
- Quality module: 95% statement coverage.

The suite is intentionally split in CI because hook tests launch many fresh Python subprocesses. In the release harness, the two partitions are stable while one monolithic process can be throttled by the container. Release evidence therefore reports the reproducible partitions rather than claiming a monolithic run that was not stable in this environment.

## V2 flows covered

- Discovery readiness and deterministic coherence analysis.
- Hash-bound semantic intelligence records and stale-analysis detection.
- Structured industry research evidence and source validation.
- Requirements-First, Design-First, Quick and Bugfix workflows.
- Human approvals bound to artifact hashes.
- Vertical slices, dependency DAGs, write ownership and parallel-wave planning.
- Correctness/property artifacts and requirement traceability.
- Integration-contract artifacts and requirement traceability.
- Independent implementation review bound to the code fingerprint.
- Build/lint/typecheck/unit/integration/contract/E2E/property/security quality gates.
- Definition of Done and verification evidence.
- Requirement/design/code/dependency drift detection.
- ADRs, checkpoints and local HTML reports.
- Codex, Claude Code and OpenCode adapter install/uninstall behavior.
- Non-destructive adapter configuration merging.

## Adversarial guard cases covered

- direct design write before requirements approval;
- direct tasks write before design approval;
- shell redirection to locked artifacts;
- `cp`/`mv` direct replacement attempts;
- PowerShell write and auto-approval attempts;
- common Python direct-write attempts;
- direct `spec.json` edit attempts;
- direct semantic-analysis/review evidence edits;
- direct agent attempt to run human approval commands;
- approval drift after artifact changes;
- review drift after code changes;
- verification drift after code/dependency changes;
- invalid/duplicate traceability;
- dependency cycles and parallel write conflicts;
- quality-gate failure and incomplete Definition of Done.

## Packaging smoke test

Before publication, the 2.0 wheel must be built, installed into a fresh virtual environment, and exercised only through the installed `sdd` executable. The release smoke flow is:

`init -> steering init -> spec new -> research -> intelligence -> readiness -> advance -> approve -> design -> approve -> validate --strict -> plan -> start -> correctness -> contract -> task done -> independent review -> verify -> dod -> drift -> report -> doctor`

Installed-wheel smoke result: **PASS** on 2026-09-14. After `verify`, running `report`, `doctor`, `status`, `drift` and `dod` leaves verification current; generated `.sdd/reports/` output does not create code drift.

The final release artifact should only be published after this installed-wheel smoke passes.

## Security boundary

Agent hooks are deterministic guardrails around tool calls. They are not a sandbox, an operating-system permission boundary, or proof that an untrusted process cannot alter the repository. High-assurance use still requires repository protection, least-privilege credentials, CI, branch protection, dependency/security controls and human review.
