# SDD-CLI 2.0 Architecture

## 1. Architectural goal

SDD-CLI separates **workflow truth** from **agent execution**.

The core owns deterministic invariants: state transitions, artifact hashes, approvals, validation, traceability, drift and verification evidence. Agents own semantic work: understanding a vague idea, challenging assumptions, researching current industry facts, comparing alternatives and implementing code.

This separation avoids two failure modes:

1. embedding one vendor's behavior inside the project methodology;
2. pretending heuristic linting is equivalent to semantic reasoning.

## 2. Core/adapters split

```text
Repository
|
+-- .sdd/                         durable project truth
|   +-- steering/
|   +-- specs/
|   +-- decisions/
|   +-- reports/
|
+-- AGENTS.md                     portable agent policy projection
+-- .codex/                       Codex adapter only
+-- .claude/ + CLAUDE.md          Claude Code adapter only
+-- .opencode/ + opencode.json    OpenCode adapter only
```

The dependency direction is one-way:

```text
adapter -> normalized hook event -> SDD core policy
```

The core must not import Codex/Claude/OpenCode runtime libraries.

## 3. Module responsibilities

- `sdd/core.py` - schema v2, state migration, atomic persistence, mutation lock, hashes, Git/code fingerprints and verification-current checks.
- `sdd/intelligence.py` - deterministic discovery/requirements/design analysis, structured research evidence and hash-bound semantic-analysis records.
- `sdd/parsers.py` - frontmatter, requirement/bugfix IDs, design decisions, tasks and metadata parsing.
- `sdd/validation.py` - Definition-of-Ready style structural validation and end-to-end traceability consistency.
- `sdd/planning.py` - dependency graph, cycle checks, conservative write-conflict analysis and runnable slices.
- `sdd/correctness.py` - property/correctness trace validation.
- `sdd/contracts.py` - integration-contract trace validation.
- `sdd/review.py` - independent review packets and hash/fingerprint-bound review records.
- `sdd/drift.py` - dependency and approval/verification drift reporting.
- `sdd/quality.py` - discovery/execution of real project quality gates.
- `sdd/hooks.py` - normalized portable guard/session/post-tool policy.
- `sdd/adapters/codex.py` - Codex hooks.json merge/remove and feature diagnostics.
- `sdd/adapters/claude.py` - non-destructive Claude settings/CLAUDE.md managed policy blocks.
- `sdd/adapters/opencode.py` - non-destructive OpenCode config + local plugin event normalization.
- `sdd/templates.py` - steering/spec/artifact templates.
- `sdd/cli.py` - command orchestration; domain invariants should remain in modules above rather than being reimplemented in adapters.

## 4. State model

Canonical state:

```text
.sdd/specs/<name>/spec.json
```

Schema version: **2**.

Main phase vocabulary:

```text
discovery
bugfix       (bugfix workflow only)
quick        (quick feature workflow only)
requirements
design
tasks
implementation
verified
```

Not every workflow visits every phase.

### Requirements-First feature

```text
discovery -> requirements -> design -> tasks -> implementation -> verified
```

### Design-First feature

```text
discovery -> design draft -> requirements -> design reconciliation/approval -> tasks -> implementation -> verified
```

### Quick feature

```text
discovery -> quick(requirements+design+tasks) -> tasks -> implementation -> verified
```

### Bugfix

```text
discovery -> bugfix analysis -> design -> tasks -> implementation -> verified
```

## 5. Intelligence model

There are two complementary analysis layers.

### Deterministic layer

The CLI can reliably detect things such as:

- missing required sections;
- unresolved placeholders;
- unresolved blocking questions;
- parseable acceptance criteria;
- certain vague words;
- missing error/NFR/out-of-scope sections;
- broken trace IDs;
- missing task evidence;
- dependency cycles;
- overlapping declared write ownership.

It cannot prove that a business requirement is semantically correct.

### Semantic agent layer

`sdd intelligence prompt` instructs the connected agent to:

- challenge assumptions rather than agree reflexively;
- distinguish facts/inferences/assumptions/risks/decisions;
- search current primary/official sources when a material decision depends on changing external facts;
- compare viable alternatives and trade-offs;
- inspect security/privacy/operability implications;
- ask one blocking clarification at a time only when evidence cannot resolve the issue;
- keep implementation incremental and vertically testable.

The agent records a verdict with `sdd intelligence record`. The record contains a **target hash**. Changing the reviewed artifact invalidates the prior semantic evidence.

This is the key coherence property: semantic evidence is not a timeless chat statement.

## 6. Research evidence

`research.md` records decision-relevant external evidence. Structured source rows contain:

```text
SRC-n | access-date | URL | authority-class | factual finding | impact on spec
```

Supported authority classes:

- `PRIMARY`
- `OFFICIAL`
- `STANDARD`
- `PEER-REVIEWED`

The CLI validates structure, HTTPS, future dates and staleness warnings. It deliberately does **not** claim a URL is authoritative merely because the user labeled it `OFFICIAL`; the semantic reviewer must evaluate provenance/applicability.

## 7. Approval model

Human approval and AI analysis are different controls.

Human approvals are hash-bound:

```text
approval.hash == SHA256(current artifact)
```

If the file changes, approval becomes stale.

Quick Spec approval uses an aggregate plan hash where task completion checkmarks are normalized out, so performing the approved tasks does not invalidate the plan approval.

`--human-ack` is an explicit assertion by the operator that a human reviewed the exact artifact. It is not biometric/cryptographic proof of human presence.

## 8. Traceability model

Feature trace:

```text
Requirement -> Acceptance Criterion -> Design Decision -> Vertical Slice -> Evidence/Test
```

Bugfix trace:

```text
Current/Expected/Unchanged Behavior -> Fix Design -> Vertical Slice -> Regression Evidence
```

Optional extensions:

```text
Criterion -> Property -> PBT implementation
Criterion -> Integration Contract -> contract verification
Design Decision -> ADR -> external evidence
```

Strict validation rejects missing criterion coverage, nonexistent IDs, duplicate task IDs and invalid vertical-slice metadata.

## 9. Vertical slicing and planning

Root tasks are user-visible/operable outcomes. Children are implementation steps.

Each root slice declares:

- `_Requirements`
- `_Design`
- `_Evidence`
- `_Depends`
- `_Writes`
- optional `_Reads`

`_Depends` forms a DAG. Cycles are rejected.

`_Writes` is a conservative ownership declaration. If two runnable slices declare overlapping writes, they are not proposed as simultaneous runnable work. This does not magically prevent all merge conflicts; undeclared/incorrect ownership remains a human/agent responsibility.

## 10. Correctness

`properties.md` describes general invariants linked back to requirements/bugfix behavior and to the project's actual property/fuzz test implementation.

SDD-CLI validates traceability; it does not embed a generative-testing engine. This preserves stack independence:

- Python projects may use Hypothesis;
- TypeScript projects may use fast-check;
- Rust projects may use proptest;
- JVM projects may use jqwik or equivalents.

## 11. Contracts

`contracts.md` exists for independently evolving integration boundaries. Each contract declares consumer, provider, interaction, observable success/error behavior, compatibility rule, requirement references and verification evidence.

Contract tests do not replace provider functional tests or end-to-end tests.

## 12. Review model

A review record has:

- reviewer identity string;
- verdict;
- timestamp;
- target hash/fingerprint;
- findings.

Implementation review targets the current code fingerprint. A code change after approval makes the implementation review stale.

This enables an author/implementer/reviewer separation even when different roles are executed by separate agent sessions rather than separate people.

## 13. Verification model

`verify` is closure, not merely "tests returned zero".

It requires, as applicable:

1. current approvals;
2. strict structural/traceability validation;
3. valid correctness/contract artifacts when present;
4. valid dependency plan;
5. all tasks complete;
6. current required independent review;
7. at least one real quality gate;
8. every executed gate passes;
9. clean Git worktree when `--require-clean` is requested.

Recorded evidence includes artifact hashes, code fingerprint, dependency fingerprint, Git commit/dirty state and gate results.

## 14. Drift model

Drift compares current truth with recorded approvals/verification.

Classes include:

- requirements/bugfix/design approval drift;
- spec artifact drift;
- implementation/code drift;
- dependency lock/manifest drift.

A stale result is surfaced; it is not silently upgraded to current.

## 15. Persistence and concurrency

State writes use temp files + `os.replace` for atomic replacement.

Mutating operations use a small cross-platform lock file with timeout/stale-lock recovery. This protects common local concurrent CLI mutations; it is **not** a distributed lock and does not coordinate independent clones/machines.

## 16. Adapter design

### Codex

Project-local `.codex/hooks.json` is merged non-destructively. SDD handlers use portable `sdd hook ...` commands and include `commandWindows`. Codex trust/review remains a user action.

### Claude Code

`.claude/settings.json` is merged non-destructively. SDD uses `SessionStart`, `PreToolUse` and `PostToolUse`; the matcher covers `Bash`, `PowerShell`, `Edit` and `Write`. `CLAUDE.md` receives an SDD-managed block rather than replacing unrelated content.

### OpenCode

`opencode.json` keeps unrelated configuration while adding SDD instruction paths. `.opencode/plugins/sdd-guard.js` maps `tool.execute.before`, `tool.execute.after` and `session.created` into the same portable SDD hook entry points.

## 17. Guardrail boundary

Hooks prevent/flag many normal agent-tool bypasses, including direct state edits, locked artifact writes and agent-driven approval commands. They are not a security boundary against a process with arbitrary filesystem/repository authority.

Hard assurance belongs to repository permissions, protected branches, CI, deployment controls and organizational review policy.
