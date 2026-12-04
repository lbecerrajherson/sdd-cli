# Release 3.0 verification — 2026-09-15

Este archivo describe la evidencia técnica mínima antes de publicar SDD-CLI 3.0. No sustituye el manual de usuario.

## Automated quality

Release candidate baseline before packaging:

- V2 regression suite preserved: 105 historical cases.
- V3-specific coverage added for profiles, steering state/baselines, visual semantics, ordered next actions, regression safety, governance, coherence/impact, release readiness and IDE-state synchronization.
- Monolithic suite result: **157 tests PASS**.
- Statement coverage result: **85.03%** (threshold: >= 85%).

El release solo se considera válido si la suite vuelve a pasar sobre la misma fuente que se empaqueta.

## V3 flows required

- Profiles: prototype/standard/production/high-assurance.
- Optional domain context without architectural assumptions.
- Steering: status/analyze/refine/validate/diff/confirm.
- Steering baseline stale detection.
- Spec lifecycle and v2-compatible workflows.
- Vertical task planning, DAG, ownership and waves.
- Task start/check/complete with regression safety.
- Regression baseline/status/check and evidence freshness.
- ADR lifecycle.
- Risk/integration/assumption/debt/waiver registries.
- Coherence and impact analysis.
- Ordered Spanish next-action UX with English commands.
- `.sdd/status.json` derived state refresh.
- Codex/Claude/OpenCode adapter compatibility.
- Release readiness and release baseline.

## Decisions that must remain absent

The release must not reintroduce:

- mandatory beginner wizard/guided mode;
- `regulated` as the primary rigor profile;
- domain-driven automatic architecture selection;
- red color for merely required/not-started items;
- automatic human approvals;
- automatic start of the next slice;
- mandatory `refine` before expert direct editing;
- `.sdd/status.json` as a source of truth.

See `docs/V3_DECISIONS.md`.

## Packaging smoke

After building the wheel, install it into a fresh virtual environment and exercise the installed `sdd` executable:

```text
--version
--help
init production project
status / project health
steering init/status
adapter list
IDE state generation
```

The installed package must pass `pip check` in the smoke environment.

## IDE package

The optional VS Code/Kiro companion package must contain:

- `extension.vsixmanifest`
- `[Content_Types].xml`
- `extension/package.json`
- `extension/extension.js`
- `extension/README.md`

It must consume `.sdd/status.json` only as a derived projection and perform no approvals/mutations.

## Artifact integrity

Final artifacts:

- source ZIP;
- Python wheel;
- VS Code/Kiro companion VSIX;
- SHA-256 manifest.

The SHA file is generated after final artifacts and includes their final bytes.

## Security boundary

Agent hooks and IDE decorations are engineering guardrails, not an operating-system sandbox. High-assurance deployments still need repository protection, least-privilege credentials, branch protection, CI, dependency/security controls and independent review.

## Final release execution

- Full suite: **157 PASS**.
- Statement coverage: **85.03%**.
- Installed-wheel clean-venv smoke: **PASS**.
- `pip check`: **PASS**.
- VSIX structural validation: **PASS**.
- NEXT dependency ordering smoke: **PASS**.
