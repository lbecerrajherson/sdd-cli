from __future__ import annotations

AGENTS_BEGIN = "<!-- SDD:BEGIN (generado por `sdd steering sync`; no editar manualmente) -->"
AGENTS_END = "<!-- SDD:END -->"
LOCK_MARK = "<!-- SDD:LOCKED -->"


def product_md() -> str:
    return """---
inclusion: always
---

# Product

## Problem
_Describe the real problem this product solves._

## Users
_Define actors/roles that materially affect behavior._

## Outcomes
_Define measurable user/business outcomes._

## Scope
_List stable product capabilities and boundaries._

## Out of Scope
_State explicit non-goals and systems that remain authoritative elsewhere._

## Domain Language
_Define terms whose meaning must stay consistent across specs and code._
"""

def tech_md() -> str:
    return """---
inclusion: always
---

# Technology and Engineering Standards

## Stack
_Programming languages, frameworks, runtime versions and persistence._

## Architecture constraints
_Boundaries, integrations, prohibited shortcuts and compatibility constraints._

## Security baseline
_Authentication, authorization, secrets, input validation, audit, privacy and dependency policy._

## Observability baseline
_Logs, metrics, traces, alerting and correlation conventions when relevant._

## Quality Gates (Definition of Done)
<!-- Replace `...` with real commands. `sdd spec verify` runs every configured gate. -->
- Build: `...`
- Lint: `...`
- Typecheck: `...`
- Unit: `...`
- Integration: `...`
- Contract: `...`
- E2E: `...`
- Property: `...`
- Security: `...`

## Local development
- Run: `...`
"""


def structure_md() -> str:
    return """---
inclusion: always
---

# Project Structure

## Directories
_Explain the responsibility of each important directory._

## Naming conventions
_Identifiers, files, modules, tests and migrations._

## Architectural boundaries
_What may depend on what; define module/domain boundaries._

## Change policy
_Where new code should go and which generated/vendor files must not be edited._
"""


def security_md() -> str:
    return """---
inclusion: auto
name: secure-development
description: Apply when work touches authentication, authorization, personal data, secrets, network boundaries, dependencies or privileged operations.
---

# Secure Development

## Identity
_Define identity sources, proofing/verification and institutional identity lifecycle._

## Authentication
_Define authentication mechanisms, recovery, sessions, MFA/SSO requirements and failure behavior._

## Authorization
_Define authorization authority, RBAC/ABAC rules, protected/system permissions and server-side enforcement._

## Data Protection
_Define data classification, minimization, retention, privacy and audit expectations._

## Secrets
_Define secret storage, rotation, exposure prevention and logging restrictions._

## Threat and Abuse Baseline
_Define recurring trust boundaries/abuse cases that apply across features. Feature-specific threats stay in specs._
"""

def observability_md() -> str:
    return """---
inclusion: auto
name: observability
description: Apply to production behavior, APIs, asynchronous processing, external integrations and reliability-sensitive work.
---

# Observability

## Logging
_Define structured logging, correlation and sensitive-data restrictions._

## Metrics
_Define health/business/technical metrics and cardinality policy._

## Audit
_Define which privileged/business actions require durable audit evidence._

## Tracing
_Define trace/correlation expectations for APIs, jobs and integrations when applicable._

## Alerts and Operations
_Define actionable alerting rules, ownership and links to runbooks for critical capabilities._
"""

def custom_steering_md(title: str, inclusion: str, pattern: str | None, description: str | None = None) -> str:
    front = ["---", f"inclusion: {inclusion}"]
    if inclusion == "fileMatch":
        front.append(f'fileMatchPattern: "{pattern or "**/*"}"')
    if inclusion == "auto":
        front.append(f"name: {title.lower().replace(' ', '-')}")
        front.append(f"description: {description or ('Guidance for ' + title)}")
    front.append("---")
    return "\n".join(front) + f"\n\n# {title}\n\n_Replace this text with focused, actionable guidance._\n"


def discovery_md(name: str, idea: str = "") -> str:
    return f"""# Discovery: {name}

## Idea
{idea.strip() if idea.strip() else '[describe the initial idea in the user\'s own terms]'}

## Problem
[describe the observable problem, not a solution]

## Users
- [user/actor and why they matter]

## Outcomes
- [measurable user/business outcome]

## Scope
### In
- [scope item]

### Out
- [explicit non-goal]

## Assumptions
- A1 [open] [assumption that must be validated or rejected]

## Constraints
- C1 [technical/business/legal/operational constraint]

## Risks
- R1 [risk] | Mitigation: [planned mitigation]

## Open Questions
- [ ] Q1 [one blocking question]

## Industry Research
<!-- Use current primary/official sources when a decision depends on external facts. -->
<!-- Format: SRC-n | YYYY-MM-DD | https://official-source | OFFICIAL|PRIMARY|STANDARD|PEER-REVIEWED | factual finding | impact on this spec -->

## Decisions
- DEC-1 [decision] | Rationale: [why] | Alternatives: [what was rejected and trade-off]

---
Use `sdd intelligence prompt {name} --phase discovery` to guide an agent review/research.
Run `sdd spec readiness {name}` before advancing.
"""



def research_md(name: str) -> str:
    return f"""# Industry Research: {name}

Use this artifact only for material decisions that depend on current external facts, standards, APIs, security guidance, regulation or industry practice. Prefer primary/official sources.

## Research Questions
- RQ1 [decision-relevant question]

## Sources and Findings
<!-- Exact format consumed by readiness/analyze: -->
<!-- - SRC-n | YYYY-MM-DD | https://official-source | OFFICIAL|PRIMARY|STANDARD|PEER-REVIEWED | factual finding | impact on this spec -->

## Alternatives
### ALT-1 [option]
- Benefits: [evidence-backed]
- Costs/Risks: [evidence-backed]
- Fit: [contextual applicability]

### ALT-2 [option]
- Benefits: [evidence-backed]
- Costs/Risks: [evidence-backed]
- Fit: [contextual applicability]

## Recommendation
[INFERENCE/DECISION derived from facts above; state uncertainty and why it fits this project]

## Freshness / Revalidation
[what facts may go stale and when they should be checked again]
"""

def requirements_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Requirements Document: {name}

Locked until discovery readiness passes. Use `sdd spec advance {name}`.
"""


def requirements_md(name: str) -> str:
    return f"""# Requirements Document: {name}

## Introduction
_Replace with a concise statement of the approved problem, scope and intended outcome._

## Requirements

### Requirement 1
**User Story:** Como [rol], quiero [funcionalidad], para [beneficio]

#### Acceptance Criteria
1. WHEN [evento] THEN THE SYSTEM SHALL [respuesta observable]
2. IF [condicion/error] THEN THE SYSTEM SHALL [respuesta observable]

## Non-functional Requirements
_Define only applicable measurable security, privacy, performance, accessibility, reliability, auditability or compatibility requirements._

## Out of Scope
_State what this spec deliberately does not implement._

---
Before approval, remove placeholders and make each criterion observable/testable.
Run `sdd spec analyze {name} --phase requirements` before human review.
Human approval: `sdd spec approve requirements {name}`
"""



def bugfix_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Bugfix Analysis: {name}

Locked until discovery readiness passes. Use `sdd spec advance {name}`.
"""

def bugfix_md(name: str) -> str:
    return f"""# Bugfix Analysis: {name}

## Reproduction
_List deterministic reproduction steps, environment and evidence._

## Current Behavior
1. WHEN [condition] THEN THE SYSTEM [incorrect behavior]

## Expected Behavior
1. WHEN [condition] THEN THE SYSTEM SHALL [correct behavior]

## Unchanged Behavior
1. WHEN [condition] THEN THE SYSTEM SHALL CONTINUE TO [existing behavior that must not regress]

## Scope and Constraints
_What may change, what must not change, compatibility constraints._

## Evidence
_Links/commands/logs/tests that demonstrate the defect without exposing secrets._

---
Do not approve until the defect is reproducible or the uncertainty is explicitly documented.
Human approval: `sdd spec approve bugfix {name}`
"""


def design_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Design Document: {name}

Locked until the preceding workflow gate is current. Use the appropriate `sdd spec approve ...` transition.
"""


def design_md(name: str) -> str:
    return f"""# Design Document: {name}

## Overview
_Use the smallest design that satisfies the approved behavior._

## Architecture
_Describe boundaries, sequence/data flow and external integrations. Mermaid is welcome._

## Design Decisions

### D1. [Decision title]
_Explain the decision, alternatives considered, trade-offs and why this choice is appropriate._
_Requirements: 1.1_

## Components and Interfaces
_Define contracts, APIs/events, ownership boundaries and compatibility._

## Data
_Models, migrations, invariants, retention, idempotency and concurrency considerations._

## Security
_Threats, trust boundaries, authn/authz, validation, secrets, abuse cases, privacy and audit logging._

## Error Handling and Observability
_Failure behavior, retries, logs, metrics, traces, alerts and user-visible errors._

## Testing Strategy
_Map behavior to unit/integration/contract/E2E/property/security tests. Explain what each level proves._

## Rollout / Migration / Rollback
_Explain deployment, compatibility and rollback when existing users/data can be affected._

---
Every Dn decision must trace to approved behavior.
Run `sdd spec analyze {name} --phase design` before human review.
Human approval: `sdd spec approve design {name}`
"""



def bugfix_design_md(name: str) -> str:
    return f"""# Bugfix Design: {name}

## Root Cause
[confirmed root cause, evidence and why competing hypotheses were rejected]

## Architecture
[smallest safe change and affected boundaries]

## Design Decisions

### D1. [Fix decision]
[alternatives and trade-offs]
_Requirements: E1, U1_

## Components and Interfaces
[affected contracts and compatibility]

## Data
[invariants, migration/concurrency impact if any]

## Security
[security/regression implications]

## Error Handling and Observability
[how the bug/fix will be observable]

## Testing Strategy
[reproduction test first, regression tests for expected + unchanged behavior, property/contract tests if appropriate]

## Rollout / Migration / Rollback
[deployment and rollback]

Human approval: `sdd spec approve design {name}`
"""

def tasks_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Implementation Plan: {name}

Locked until requirements/design gates for this workflow are current.
"""


def tasks_md(name: str) -> str:
    return f"""# Implementation Plan: {name}

<!--
Plan small vertical slices that can be demonstrated and verified end-to-end.
Each root task MUST declare Type, Requirements, Design, Evidence, Depends and Writes. Prefer Type: slice; use enabling/migration/operational only when they deliver independently verifiable support work.
Writes enables safe conflict analysis for parallel scheduling. Use `none` if a slice is read-only.
Use `sdd task plan {name}` before parallel work and `sdd task done {name} <id>` for completion.
-->

- [ ] 1. Slice: [user-visible or operable outcome]
  - [ ] 1.1 Implement the minimum domain/backend behavior
  - [ ] 1.2 Add/update integration or contract tests
  - [ ] 1.3 Implement the minimum UI/client/consumer behavior when applicable
  - [ ] 1.4 Run slice verification and independent review of acceptance criteria
  - _Type: slice_
  - _Requirements: 1.1_
  - _Design: D1_
  - _Evidence: tests/[route-or-command]_
  - _Depends: none_
  - _Writes: apps/api/**, apps/web/**_
  - _Reads: packages/contracts/**_
"""


def regression_md(name: str) -> str:
    return f"""# Regression Safety: {name}

## New Behavior
- [describe behavior newly introduced by this spec]

## Changed Behavior
- [describe existing behavior intentionally changed by this spec]

## Unchanged Behavior
- U1 [existing behavior that MUST continue to work]
  - Evidence: [test/contract/check that proves preservation]

## Regression Surfaces
- Functional: [related capabilities]
- Contract: [APIs/events/schemas]
- Security: [authn/authz/data]
- Architecture: [boundaries/dependencies]
- Data: [migrations/invariants]
- Operational: [logs/metrics/runbooks]

This artifact is not a promise that tests catch everything. `sdd regression check {name}` combines this declaration with baseline/current evidence.
"""


def properties_md(name: str) -> str:
    return f"""# Correctness Properties: {name}

<!-- Use properties for invariants/general rules that benefit from generative/property-based testing. -->

### P1. [Invariant title]
_For all valid generated inputs, state the property that must always hold and what constitutes a counterexample._
_Requirements: 1.1_
_Test: tests/property/[test-file-or-command]_

## Notes
Passing property-based tests increases confidence; it is not formal proof.
"""


def contracts_md(name: str) -> str:
    return f"""# Integration Contracts: {name}

## Contract C1
- Consumer: [consumer]
- Provider: [provider]
- Interaction: [request/event]
- Success: [observable contract]
- Errors: [observable error contract]
- Compatibility: [backward/forward compatibility rule]
- Requirements: [1.1]
- Verification: [Pact/OpenAPI/schema/provider test command or path]

Document only boundaries whose independent evolution can create integration failures.
"""


def agents_block(steering_sections: list[str], specs_dir: str, hooks_enabled: bool) -> str:
    parts = [AGENTS_BEGIN, "", "# SDD workflow policy", ""]
    parts += [
        "This repository uses auditable Spec-Driven Development for non-trivial changes.",
        f"Specs live in `{specs_dir}/` and are versioned with the code.",
        "",
        "## Intelligence before implementation",
        "- Do not convert a vague idea directly into code. For non-trivial work, inspect discovery first.",
        "- Challenge assumptions instead of automatically agreeing with the user.",
        "- Separate FACT, INFERENCE, ASSUMPTION, RISK and DECISION.",
        "- When a material decision depends on current external facts, standards, security guidance, framework/API behavior, regulation or industry practice, research current primary/official sources and record them in discovery before recommending the decision.",
        "- Ask one blocking clarification at a time only when repository evidence/research cannot safely resolve it.",
        "- Prefer the smallest coherent scope and vertical increments that can be tested end-to-end.",
        "- Classify unknowns: infer from project evidence when safe; ask only blocking business/design decisions; research changing external facts; challenge unjustified risky choices; otherwise continue.",
        "",
        "## Non-negotiable workflow",
        "1. Discovery/readiness for new non-trivial specs; analyze coherence before requirements/design.",
        "2. Requirements must be observable/testable and free of unresolved placeholders/ambiguity.",
        "3. A HUMAN runs approval commands. The agent must never self-approve.",
        "4. Design must trace to behavior and cover data invariants, security, failures, observability, testing and rollback where applicable.",
        "5. Tasks are vertical slices, with dependencies, evidence and declared write ownership.",
        "6. Run `sdd task plan <name>` before parallel work; never parallelize write-conflicting slices.",
        "7. `sdd spec verify <name>` is closure: current approvals, strict traceability, all tasks done, correctness/contracts when configured, and quality gates passing.",
        "8. Drift after verification requires re-evaluation/re-verification.",
        "9. No-regression is global: every change must prove intended new/changed behavior without silently breaking preserved behavior.",
        "10. Commands are English; human-facing explanations should be Spanish when interacting with the user.",
        "",
        "## Integrity rules",
        "- Never edit `.sdd/specs/*/spec.json`, adapter hook files, or SDD-managed state directly.",
        "- Never remove lock markers or bypass phase gates.",
        "- Hooks are guardrails, not a security boundary; correctness depends on review, tests, CI and repository controls.",
    ]
    if hooks_enabled:
        parts += ["", "Codex project hooks are installed. If Codex reports untrusted hooks, the human must review them with `/hooks`."]
    parts += ["", "Useful: `sdd spec status`, `sdd spec readiness`, `sdd spec analyze`, `sdd intelligence prompt`, `sdd task plan`, `sdd drift`, `sdd spec verify`, `sdd doctor`.", ""]
    if steering_sections:
        parts += ["## Project steering", ""] + steering_sections
    parts.append(AGENTS_END)
    return "\n".join(parts)
