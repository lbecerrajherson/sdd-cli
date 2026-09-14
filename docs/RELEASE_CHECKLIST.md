# Release 1.0 verification - 2026-09-13

## Automated quality

- 78 tests passed.
- Total statement coverage: 83.31%.
- CI threshold: 80% minimum.
- Codex hook guard coverage: 88%.
- Parser coverage: 92%.
- Template coverage: 100%.

## Adversarial cases covered

- direct design write before requirements approval;
- direct tasks write before design approval;
- shell redirection to locked artifacts;
- `cp`/`mv` direct replacement attempts;
- PowerShell `Set-Content` attempt;
- common Python `open(..., 'w')` attempt;
- direct `spec.json` edit attempt;
- direct `.codex/hooks.json` edit attempt;
- Codex agent attempt to call `sdd spec approve ... --human-ack`;
- approval drift after artifact changes;
- verification drift after code changes;
- invalid/duplicate traceability and non-vertical root tasks;
- quality-gate failure and missing-gate closure.

## Packaging smoke test

A wheel was built and installed into a clean virtual environment. The installed CLI completed this flow successfully:

`init --with-hooks -> steering init -> spec new -> approve requirements -> approve design -> validate --strict -> start -> verify -> status -> hooks test -> doctor`

## Known intentional boundary

Codex tool hooks are guardrails, not a complete security/enforcement boundary. High-assurance deployments still require repository/OS permissions, CI and human review controls.
