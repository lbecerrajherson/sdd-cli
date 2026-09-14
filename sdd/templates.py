from __future__ import annotations

AGENTS_BEGIN = "<!-- SDD:BEGIN (generado por `sdd steering sync`; no editar manualmente) -->"
AGENTS_END = "<!-- SDD:END -->"
LOCK_MARK = "<!-- SDD:LOCKED -->"


def product_md() -> str:
    return """---
inclusion: always
---

# Product

## Purpose
_Describe the problem, users and value in concrete terms._

## Target users
_Define roles/personas that materially affect requirements._

## Key capabilities
_List the product capabilities that already exist._

## Business goals and non-goals
_State measurable goals and explicit non-goals._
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
_Authentication, authorization, secrets, validation, logging and privacy requirements._

## Quality Gates (Definition of Done)
<!-- Replace `...` with real commands. `sdd spec verify` runs every configured gate. -->
- Build: `...`
- Lint: `...`
- Typecheck: `...`
- Unit: `...`
- Integration: `...`
- E2E: `...`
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


def custom_steering_md(title: str, inclusion: str, pattern: str | None, description: str | None = None) -> str:
    front = ["---", f"inclusion: {inclusion}"]
    if inclusion == "fileMatch":
        front.append(f'fileMatchPattern: "{pattern or "**/*"}"')
    if inclusion == "auto":
        front.append(f"name: {title.lower().replace(' ', '-')}")
        front.append(f"description: {description or ('Guidance for ' + title)}")
    front.append("---")
    return "\n".join(front) + f"\n\n# {title}\n\n_Replace this text with focused, actionable guidance._\n"


def requirements_md(name: str) -> str:
    return f"""# Requirements Document: {name}

## Introduction
_Replace this paragraph with a concise statement of the user problem and scope._

## Requirements

### Requirement 1
**User Story:** Como [rol], quiero [funcionalidad], para [beneficio]

#### Acceptance Criteria
1. WHEN [evento] THEN THE SYSTEM SHALL [respuesta]
2. IF [condicion] THEN THE SYSTEM SHALL [respuesta]

## Non-functional Requirements
_Define security, performance, accessibility, auditability or compatibility requirements when relevant._

## Out of Scope
_State what this spec will deliberately not implement._

---
Before approval, remove every placeholder and make each criterion observable/testable.
Human approval command: `sdd spec approve requirements {name}`
"""


def design_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Design Document: {name}

Locked until requirements are current and explicitly approved by a human.
Do not replace this file manually. Run `sdd spec approve requirements {name}` after review.
"""


def design_md(name: str) -> str:
    return f"""# Design Document: {name}

## Overview
_Replace with the smallest design that satisfies the approved requirements._

## Architecture
_Describe boundaries, sequence/data flow and external integrations. Mermaid is welcome._

## Design Decisions

### D1. [Decision title]
_Explain the decision, alternatives considered and why this choice is appropriate._
_Requirements: 1.1_

## Components and Interfaces
_Define contracts, APIs/events and ownership boundaries._

## Data
_Models, migrations, invariants, retention and concurrency considerations._

## Security
_Threats, authn/authz, validation, secrets, abuse cases and audit logging._

## Error Handling and Observability
_Failure behavior, retries, logs, metrics and user-visible errors._

## Testing Strategy
_Map behavior to unit/integration/E2E/security tests._

## Rollout / Migration / Rollback
_Explain deployment and rollback when the change can affect existing users/data._

---
Every Dn decision must include `_Requirements: ..._` and cover approved acceptance criteria.
Human approval command: `sdd spec approve design {name}`
"""


def tasks_locked_md(name: str) -> str:
    return f"""{LOCK_MARK}
# Implementation Plan: {name}

Locked until the design is current and explicitly approved by a human.
Do not replace this file manually. Run `sdd spec approve design {name}` after review.
"""


def tasks_md(name: str) -> str:
    return f"""# Implementation Plan: {name}

<!--
Plan work as small vertical slices that can be implemented and verified end-to-end.
Each root checkbox MUST begin with `Slice:` and include Requirements, Design and Evidence metadata.
Subtasks should normally cover the minimum backend/domain change, API/integration test,
frontend/user-facing change when applicable, and slice-level verification/review.
Use `sdd task done {name} <id>` instead of editing checkboxes manually.
-->

- [ ] 1. Slice: [outcome]
  - [ ] 1.1 Implement the minimum domain/backend behavior
  - [ ] 1.2 Add or update API/integration tests
  - [ ] 1.3 Implement the minimum UI/client behavior when applicable
  - [ ] 1.4 Run slice verification and review acceptance criteria
  - _Requirements: 1.1_
  - _Design: D1_
  - _Evidence: tests/[ruta-o-comando]_
"""


def agents_block(steering_sections: list[str], specs_dir: str, hooks_enabled: bool) -> str:
    parts = [AGENTS_BEGIN, "", "# SDD workflow policy", ""]
    parts += [
        "This repository uses auditable Spec-Driven Development for non-trivial changes.",
        f"Specs live in `{specs_dir}/` and are versioned with the code.",
        "",
        "## Non-negotiable workflow",
        "1. Requirements first: make behavior testable and remove placeholders.",
        "2. A HUMAN reviews and runs `sdd spec approve requirements <name>`. The agent must never self-approve.",
        "3. Design is written only after current requirements are approved; each Dn decision traces to acceptance criteria.",
        "4. A HUMAN reviews and runs `sdd spec approve design <name>`. The agent must never self-approve.",
        "5. Tasks are planned as small vertical slices, not horizontal backend-then-frontend batches.",
        "6. Implement one slice at a time and mark tasks with `sdd task done <name> <id>`.",
        "7. `sdd spec verify <name>` is the closure gate: approvals current, strict traceability, all tasks done, and every configured quality gate passing.",
        "8. If requirements/design/code changes after verification, treat the verification as stale and re-run it.",
        "",
        "## Critical integrity rules",
        "- Never edit `.sdd/specs/*/spec.json`, `.codex/hooks.json`, or SDD-managed state directly.",
        "- Never remove lock markers or bypass phase gates. Fix the artifact and use the CLI transition.",
        "- Never execute `sdd spec approve ...` on behalf of the human.",
        "- Hooks are guardrails, not a security boundary; correctness also depends on review, tests and repository controls.",
    ]
    if hooks_enabled:
        parts += ["", "Codex project hooks are installed. If Codex reports untrusted hooks, the human must review them with `/hooks`."]
    parts += ["", "Useful commands: `sdd spec status`, `sdd spec validate --strict`, `sdd doctor`, `sdd task list <name>`. ", ""]
    if steering_sections:
        parts += ["## Project steering", ""] + steering_sections
    parts.append(AGENTS_END)
    return "\n".join(parts)
