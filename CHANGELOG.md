# Changelog

## 3.0.0 - 2026-09-15

### Project profiles and steering governance

- Added `prototype`, `standard`, `production` and `high-assurance` profiles.
- Separated optional domain context from engineering rigor; domains inform analysis but never select architecture.
- Added steering status/analyze/refine/validate/diff/confirm lifecycle with human-confirmed baselines.
- Added per-file steering state and aggregate folder state for IDE/CI projections.

### Regression safety

- Made no-regression a first-class engineering invariant.
- Added regression baselines, slice snapshots, freshness checks and `sdd regression baseline|check|status`.
- `task check`, spec verification and release readiness can require current regression evidence based on profile/policy.
- Added scope/write ownership checks to prevent agents from silently editing outside the active slice.

### Project intelligence and governance

- Added project health, coherence, impact, related/why/context commands.
- Added ADR decision lifecycle, risks, integrations/source-of-truth, assumptions, debt and expiring waivers.
- Added research freshness checks and refresh workflow.
- Intelligence guidance now explicitly separates INFER, ASK, RESEARCH, CHALLENGE and CONTINUE.

### Human/CLI experience

- Commands remain English while human-facing output is Spanish by default.
- Added Rich semantic colors: green success, orange warning/stale, red invalid/blocked, gray not-started/historical, cyan progress/actions and purple headings.
- Added ordered next actions with blocking/required/current/recommended/optional priority semantics.
- Added `--json`, `--quiet` and `--no-color` global modes.
- Localized CLI help headings to Spanish while keeping command identifiers English.
- Added `.sdd/status.json` as a derived, non-authoritative visual state projection.

### IDE Companion

- Added optional VS Code/Kiro-compatible SDD IDE Companion source.
- Added Explorer file/folder decorations and a status-bar summary sourced from `.sdd/status.json`.
- The IDE layer never approves or mutates engineering gates.

### Compatibility and quality

- Preserved compatible SDD-CLI v2 lifecycle/adapters while enforcing v3 regression gates.
- Added explicit v3 decision record (`docs/V3_DECISIONS.md`) documenting accepted and rejected design choices.
- Expanded automated suite from 105 v2 cases to 157 v3/v2 regression cases before release packaging, with 85.03% statement coverage.

## 2.0.0 - 2026-09-14

### Intelligence and discovery

- Added a first-class `discovery` phase before specification authoring.
- Added deterministic readiness/coherence analysis plus hash-bound semantic agent analysis.
- Added an intelligence research packet that explicitly challenges assumptions and separates FACT, INFERENCE, ASSUMPTION, RISK and DECISION.
- Added configurable research policy and structured, freshness-checked `research.md` evidence.
- Added `sdd research add|list` to record industry evidence without direct manipulation of managed state.

### Workflows

- Added Requirements-First, Design-First and Quick Feature Specs.
- Added Bugfix Specs with reproduction, current/expected/unchanged behavior, root-cause design and regression strategy.
- Added spec sizing guidance.

### Traceability, correctness and quality

- Extended traceability through design, vertical slices, evidence, correctness properties and integration contracts.
- Added correctness/property-test trace artifacts.
- Added contract-test trace artifacts.
- Added explicit Definition of Done.
- Added independent implementation-review policy with code-fingerprint binding.
- Expanded quality-gate vocabulary for build, lint, typecheck, unit, integration, contract, E2E, property and security checks.

### Planning and execution

- Added `_Depends`, `_Writes` and `_Reads` task metadata.
- Added DAG/cycle validation, conservative write-conflict analysis, parallel waves and runnable-slice selection.
- Added `task next` and `task affected`.
- Added Git-native checkpoints.
- Added ADR creation/listing.
- Added local HTML spec report.

### Drift and evidence

- Added dependency fingerprints in verification.
- Added drift reporting across approvals, implementation and dependencies.
- Protected semantic-analysis and review evidence from direct agent editing through managed hooks.

### Multi-agent adapters

- Kept `.sdd/` vendor-neutral and added adapters for Codex, Claude Code and OpenCode.
- Claude adapter now covers Bash/PowerShell/Edit/Write hooks and merges existing settings/CLAUDE.md non-destructively.
- OpenCode adapter merges existing config and installs a local `tool.execute.before/after` guard plugin.
- Added reversible `sdd adapter uninstall` flows that preserve unrelated config where possible.
- Retained Codex hook trust workflow and current `commandWindows` support.

### Quality engineering

- Upgraded state schema to version 2 with migration from legacy state.
- Expanded automated coverage and adversarial hook tests.
- Split hook subprocess tests from the core coverage job for reproducible CI process behavior.
- Added package-build smoke job.
- Generated HTML reports are excluded from implementation fingerprints so `sdd report` cannot create false code drift; steering changes remain fingerprinted.
- Release validation now covers 105 reproducible automated cases with 86.16% core/CLI statement coverage.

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
