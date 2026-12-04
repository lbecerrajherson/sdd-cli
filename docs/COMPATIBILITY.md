# SDD-CLI 3.0 — Compatibility and industry criteria

This document records the external behaviors SDD-CLI 3.0 deliberately aligns with. It is not a claim of binary or UI compatibility with another product.

## Kiro

SDD-CLI borrows workflow ideas that are publicly documented by Kiro: Feature Specs, Requirements-First/Design-First workflows, Quick Specs, Bugfix Specs, requirements analysis, correctness/property-based testing, steering and event-driven hooks. SDD-CLI keeps those concepts vendor-neutral in `.sdd/` rather than reproducing the Kiro IDE or its UI.

Primary references:

- https://kiro.dev/docs/specs/
- https://kiro.dev/docs/specs/feature-specs/
- https://kiro.dev/docs/specs/quick-spec/
- https://kiro.dev/docs/specs/bugfix-specs/
- https://kiro.dev/docs/specs/correctness/
- https://kiro.dev/docs/steering/
- https://kiro.dev/docs/hooks/

## OpenAI Codex

The Codex adapter uses the current project hook model, including SessionStart/PreToolUse/PostToolUse integration, Windows command overrides where applicable and the project-hook trust workflow. Project hooks remain guardrails rather than a security boundary.

Primary reference:

- https://developers.openai.com/codex/hooks

## Claude Code

The Claude adapter writes project-scoped `.claude/settings.json` hooks and a managed block in `CLAUDE.md`. It covers `Edit`, `Write`, `Bash` and the Windows-specific `PowerShell` tool and preserves unrelated user configuration on install/uninstall.

Primary reference:

- https://code.claude.com/docs/en/hooks

## OpenCode

The OpenCode adapter preserves the project config and installs a managed local plugin that maps SDD guardrails to plugin lifecycle events such as `tool.execute.before`, `tool.execute.after` and session creation.

Primary reference:

- https://opencode.ai/docs/plugins/

## Secure software development

Security steering and security quality gates follow the principle that secure practices belong throughout the SDLC, consistent with NIST SSDF. SDD-CLI does not claim certification or compliance merely because a project enables these gates.

Primary reference:

- https://csrc.nist.gov/publications/detail/sp/800-218/final

## Contract testing

`contracts.md` models integration expectations between a consumer and provider and records the test/evidence that verifies the contract. It is not a substitute for full functional, integration or E2E testing.

Primary reference:

- https://docs.pact.io/

## Observability

The observability steering template uses the logs/metrics/traces model commonly standardized through OpenTelemetry. A project may use another backend while preserving the same observability requirements.

Primary reference:

- https://opentelemetry.io/docs/

## Compatibility policy

A release should be updated when an external provider changes a schema or lifecycle event that the adapter relies on. SDD core artifacts remain intentionally provider-neutral so provider changes should normally require adapter changes rather than spec migration.
