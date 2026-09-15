# SDD-CLI 2.0

SDD-CLI is an **intelligent, auditable, multi-agent Spec-Driven Development workflow engine**. It keeps the project specification independent from any single coding agent, while adapters integrate the same workflow with Codex, Claude Code and OpenCode.

The core idea is simple:

```text
vague idea
   -> discovery + current industry research when material
   -> semantic/deterministic analysis
   -> requirements or bugfix analysis
   -> design
   -> vertical-slice task graph
   -> implementation
   -> correctness/contracts/review/quality gates
   -> verified evidence
```

SDD-CLI does **not** pretend a regex linter is artificial intelligence. Deterministic checks belong to the CLI; semantic judgment and current web research belong to the connected agent. The CLI turns that reasoning into versioned, hash-bound evidence so it can be audited and invalidated when artifacts change.

## 2.0 highlights

- Discovery/idea refinement before requirements.
- Research policy (`required`, `recommended`, `off`) with structured evidence and source freshness checks.
- Semantic analysis records bound by hash to the artifact reviewed.
- Requirements-First, Design-First and Quick Feature Specs.
- Bugfix Specs with current/expected/unchanged behavior and regression strategy.
- Deterministic requirement/design coherence checks plus deep agent review packets.
- Requirement -> Design -> Slice -> Evidence traceability.
- Vertical slices with dependency DAG, `_Depends`, `_Writes`, `_Reads`, runnable-slice selection and conservative parallel waves.
- Property-based/correctness artifact (`properties.md`).
- Integration-contract artifact (`contracts.md`).
- Definition of Ready and Definition of Done.
- Human approvals separated from AI analysis/review.
- Independent implementation review policy.
- Drift detection for artifacts, implementation and dependency lockfiles.
- ADRs, security steering, observability steering and configurable quality gates.
- Git-native checkpoints.
- Local HTML status report.
- Non-destructive adapters for Codex, Claude Code and OpenCode.

## Architecture at a glance

```text
                         .sdd/  (source of truth)
                                  |
                         +--------+--------+
                         |    SDD Core     |
                         | state / gates   |
                         | validation      |
                         | traceability    |
                         +--------+--------+
                                  |
             +--------------------+--------------------+
             |                    |                    |
         Codex adapter       Claude adapter       OpenCode adapter
             |                    |                    |
          .codex/              .claude/             .opencode/
```

`.sdd/` belongs to the **project**, not to Codex/Claude/OpenCode. Agent-specific files are adapters only.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full model.

## Requirements

- Python 3.10+
- Git strongly recommended
- The coding agent you intend to use (Codex, Claude Code and/or OpenCode)
- Project-specific toolchain for your actual quality gates (Node, Java, .NET, Docker, databases, etc.)

SDD-CLI itself has no runtime third-party Python dependencies.

## Install for SDD-CLI development

```bash
git clone <your-repository>
cd sdd-cli
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest -q --ignore=tests/test_hooks.py --cov=sdd --cov-report=term-missing --cov-fail-under=85
python -m pytest -q tests/test_hooks.py
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q --ignore=tests/test_hooks.py --cov=sdd --cov-report=term-missing --cov-fail-under=85
python -m pytest -q tests/test_hooks.py
```

## Install as a global CLI

For a CLI, prefer an isolated manager such as `pipx`:

```powershell
py -m pip install --user pipx
py -m pipx ensurepath
# open a new terminal after ensurepath if needed
# pipx install .\sdd_cli-2.0.0-py3-none-any.whl
#Directory (Example: cd Dowloads)
py -m pipx install .\sdd_cli-2.0.0-py3-none-any.whl

sdd --version
```

Expected:

```text
sdd-cli 2.0.0
```

## Initialize a project

```bash
cd your-project
sdd init
sdd steering init
```

Complete the project steering:

- `.sdd/steering/product.md`
- `.sdd/steering/tech.md`
- `.sdd/steering/structure.md`
- `.sdd/steering/security.md`
- `.sdd/steering/observability.md`

Then:

```bash
sdd steering sync
sdd doctor
```

Install only the adapter(s) you use:

```bash
sdd adapter install codex
sdd adapter install claude
sdd adapter install opencode
```

Adapters preserve unrelated configuration when possible. They are removable:

```bash
sdd adapter uninstall codex
sdd adapter uninstall claude
sdd adapter uninstall opencode
```

### Codex trust

Current Codex requires non-managed project hooks to be reviewed/trusted. After installing the Codex adapter, open `/hooks` in Codex and review the exact current hook definitions. Changed hook definitions require review again.

## Start from a vague idea

For non-trivial work, create a spec from the idea rather than coding immediately:

```bash
sdd spec new reserva-aip \
  --idea "Los docentes necesitan reservar las aulas AIP" \
  --research required \
  --review required \
  --intelligence required
```

This starts in `discovery` and creates:

```text
.sdd/specs/reserva-aip/
  discovery.md
  research.md
  requirements.md   # initially locked
  design.md         # initially locked
  tasks.md          # initially locked
  spec.json
```

Ask the connected agent to perform the SDD intelligence protocol:

```bash
sdd intelligence prompt reserva-aip --phase discovery
```

When a material decision depends on current standards, vendor/API behavior, security guidance, regulation or industry practice, the agent should search current primary/official sources and record the facts. You can register evidence explicitly:

```bash
sdd research add reserva-aip \
  --url https://csrc.nist.gov/pubs/sp/800/218/final \
  --authority STANDARD \
  --finding "SSDF integrates secure-development practices into the SDLC" \
  --impact "Security requirements and verification are part of the feature lifecycle"

sdd research list reserva-aip
```

The agent records its semantic verdict through the CLI rather than directly editing the managed analysis artifact:

```bash
sdd intelligence record discovery reserva-aip \
  --verdict PASS \
  --agent codex-reviewer \
  --notes "Scope, risks and alternatives are coherent; current primary evidence checked."
```

Then:

```bash
sdd spec readiness reserva-aip
sdd spec advance reserva-aip
```

## Feature workflows

### Requirements-First

Default:

```bash
sdd spec new feature-x --workflow requirements-first
```

Flow:

```text
discovery -> requirements -> human approval -> design -> human approval -> tasks -> implementation -> verified
```

### Design-First

Useful when technical feasibility/architecture is the initial constraint:

```bash
sdd spec new migration-x --workflow design-first
```

Flow:

```text
discovery -> design draft -> derive requirements -> approve requirements -> reconcile/approve design -> tasks
```

### Quick Spec

For small, well-understood, lower-risk work:

```bash
sdd spec new export-csv --workflow quick
```

After discovery, requirements/design/tasks are opened together and use one explicit human approval:

```bash
sdd spec approve quick export-csv --human-ack
```

Do not use Quick Spec merely to avoid thinking. For unfamiliar, high-risk, compliance-sensitive or large features, use gated workflows.

## Bugfix Specs

```bash
sdd spec new apostrophe-name --type bugfix
```

The bugfix lifecycle captures:

- deterministic reproduction/evidence;
- Current Behavior;
- Expected Behavior;
- Unchanged Behavior (regression prevention);
- root cause;
- smallest safe fix;
- regression/property/contract evidence where appropriate.

Flow:

```text
discovery -> bugfix analysis -> human approval -> root-cause/fix design -> human approval -> tasks -> implementation -> verified
```

## Analysis and coherence

Deterministic checks:

```bash
sdd spec readiness reserva-aip
sdd spec analyze reserva-aip --phase requirements
sdd spec analyze reserva-aip --phase design
sdd spec validate reserva-aip --strict
```

Deep semantic packet for an AI agent:

```bash
sdd intelligence prompt reserva-aip --phase requirements
sdd intelligence prompt reserva-aip --phase design
```

The CLI separates:

- **FACT** - externally/repository-supported fact;
- **INFERENCE** - conclusion drawn from facts;
- **ASSUMPTION** - not yet proven;
- **RISK** - uncertain event/condition with impact;
- **DECISION** - chosen action/trade-off.

A `PASS` semantic record is hash-bound. If the target artifact changes, `sdd intelligence status` reports the prior analysis as stale.

## Human approvals

Approvals are content-addressed with SHA-256. Changing an approved artifact makes the approval stale.

```bash
sdd spec approve requirements reserva-aip --human-ack
sdd spec approve design reserva-aip --human-ack
```

`--human-ack` means a human already reviewed **that exact current artifact**. Agent adapters block agent attempts to self-approve normal SDD gates, but hooks are guardrails, not cryptographic human-presence proof.

## Vertical slices and dependency planning

Each root task is an end-to-end outcome, not a horizontal technical layer. Example:

```md
- [ ] 1. Slice: docente consulta disponibilidad AIP
  - [ ] 1.1 Implementar consulta mínima de disponibilidad
  - [ ] 1.2 Exponer GET /aip/availability y test de integración
  - [ ] 1.3 Mostrar agenda mínima en frontend
  - [ ] 1.4 Verificar criterios y evidencia E2E
  - _Requirements: 1.1, 1.2_
  - _Design: D1_
  - _Evidence: tests/aip-availability.integration.ts, tests/aip-availability.e2e.ts_
  - _Depends: none_
  - _Writes: apps/api/src/aip/**, apps/web/src/aip/**_
  - _Reads: packages/contracts/**_
```

Plan and inspect work:

```bash
sdd task plan reserva-aip
sdd task next reserva-aip
sdd task next reserva-aip --json
sdd task affected reserva-aip --file apps/api/src/aip/service.ts
```

`_Depends` builds the DAG. `_Writes` is used for conservative ownership-conflict detection. Slices with conflicting writes are serialized rather than advertised as safe parallel candidates.

## Correctness / property-based testing

Initialize the trace artifact:

```bash
sdd correctness init reserva-aip
```

Example:

```md
### P1. Confirmed reservations never overlap
For all generated valid reservation intervals, two confirmed reservations for the same room never overlap.
_Requirements: 2.1, 2.2_
_Test: tests/property/aip-no-overlap.property.test.ts_
```

Then:

```bash
sdd correctness check reserva-aip
```

SDD-CLI does not reimplement Hypothesis, fast-check, proptest, jqwik, etc. It verifies the property/evidence trace; your project executes the real framework through quality gates. Passing PBT increases confidence, not mathematical proof.

## Integration contracts

```bash
sdd contract init reserva-aip
```

Use contracts for independently evolving consumer/provider boundaries, not as a substitute for functional tests:

```md
## Contract C1
- Consumer: web
- Provider: api
- Interaction: POST /reservations
- Success: 201 reservation
- Errors: 400 validation, 409 conflict
- Compatibility: additive fields only without consumer breakage
- Requirements: 2.1, 2.2
- Verification: tests/contracts/reservation.contract.test.ts
```

```bash
sdd contract check reserva-aip
```

## Quality gates

Configure actual project commands in `.sdd/steering/tech.md`:

```md
## Quality Gates (Definition of Done)
- Build: `pnpm build`
- Lint: `pnpm lint`
- Typecheck: `pnpm typecheck`
- Unit: `pnpm test:unit`
- Integration: `pnpm test:integration`
- Contract: `pnpm test:contract`
- E2E: `pnpm test:e2e`
- Property: `pnpm test:property`
- Security: `pnpm audit --audit-level=high`
```

Entries such as `N/A`, `none`, `-` or placeholders are ignored. `verify` requires at least one real gate.

## Independent review

When `--review required` is used, verification requires a current implementation review:

```bash
sdd review packet implementation reserva-aip
# Independent reviewer inspects spec + actual code/diff/tests/evidence.
sdd review record implementation reserva-aip \
  --verdict APPROVE \
  --reviewer independent-reviewer \
  --notes "No blocker or major finding remains."
```

The implementation review is bound to the current code fingerprint; a code change makes it stale.

## Start, execute, verify

```bash
sdd spec start reserva-aip

sdd task done reserva-aip 1.1
sdd task done reserva-aip 1.2
sdd task done reserva-aip 1.3
sdd task done reserva-aip 1.4
sdd task done reserva-aip 1

sdd spec verify reserva-aip --require-clean
sdd spec dod reserva-aip
sdd drift reserva-aip --strict
```

Verification records:

- hashes of current SDD artifacts;
- code fingerprint;
- dependency fingerprint;
- Git commit and dirty state when available;
- quality-gate commands/results/output tails;
- timestamp.

## Drift

```bash
sdd drift reserva-aip
```

Detectable drift includes approved artifacts, verified implementation and dependency manifests/lockfiles. A verification that no longer matches the current artifacts/code is **stale**, not silently considered valid.

## ADRs

```bash
sdd adr new "PostgreSQL exclusion constraint for reservation overlap"
sdd adr list
```

Use ADRs for durable material architecture decisions and link them from design when appropriate.

## Git checkpoints

```bash
sdd checkpoint create before-risky-refactor
sdd checkpoint list
sdd checkpoint diff before-risky-refactor
sdd checkpoint restore before-risky-refactor --yes
```

Restore affects tracked files and deliberately does not delete untracked files.

## Report

```bash
sdd report reserva-aip
```

Default output:

```text
.sdd/reports/reserva-aip.html
```

The report is only a view. `.sdd/` remains the source of truth.

## Steering modes

```bash
sdd steering add api-standards --inclusion always
sdd steering add typescript --inclusion fileMatch --pattern "**/*.ts"
sdd steering add migration-runbook --inclusion manual
sdd steering add api-design --inclusion auto --description "REST/API design work"
sdd steering sync
```

Modes:

- `always`: always compiled into the managed `AGENTS.md` block;
- `fileMatch`: instruction says to load the steering when matching paths are changed;
- `manual`: used only when explicitly requested;
- `auto`: semantic/contextual guidance for agent adapters; `AGENTS.md` itself has no native conditional loader.

## Security model

Adapters and hooks reduce accidental/agent-driven workflow bypass, but are **not a sandbox or authorization boundary**. A process with sufficient repository/OS privilege can bypass local files/hooks.

For high-assurance environments combine SDD-CLI with protected branches, mandatory review, CI, least privilege, secret scanning, dependency/security controls and controlled deployment permissions.

See [`SECURITY.md`](SECURITY.md).

## Command families

```text
sdd init
sdd doctor
sdd report NAME
sdd drift NAME

sdd steering init|add|sync
sdd spec new|list|status|readiness|analyze|advance|approve|validate|size|start|verify|dod|archive|restore|delete
sdd task list|plan|next|affected|done|undo
sdd research add|list
sdd intelligence prompt|record|status
sdd correctness init|check
sdd contract init|check
sdd review packet|record
sdd adr new|list
sdd adapter install|uninstall codex|claude|opencode
sdd checkpoint create|list|diff|restore
sdd hooks install|uninstall|test
```

Use `sdd <family> --help` for exact flags.

## Industry basis and compatibility criteria

SDD-CLI 2.0 deliberately borrows proven ideas while keeping its own portable core:

- Kiro Specs: Feature Specs (Requirements-First/Design-First), Quick Spec, Analyze Requirements, Bugfix Specs and correctness/PBT concepts.
- NIST SP 800-218 SSDF 1.1: integrate secure-development practices into the SDLC rather than adding security only at the end. NIST also published SP 800-218 Rev.1/SSDF 1.2 as a draft in December 2025; 2.0 treats the final 1.1 publication as the stable baseline unless a project deliberately adopts the draft.
- OWASP ASVS: useful security-verification requirement catalog for web applications when applicable.
- Pact: contract testing is about shared consumer/provider integration expectations, not replacing provider functional testing.
- OpenTelemetry: vendor-neutral traces, metrics and logs as a reference model for observability requirements.
- Codex, Claude Code and OpenCode official hook/plugin documentation for adapter compatibility.

The exact external behavior can evolve. Revalidate adapter assumptions against official documentation before changing adapter schemas.

## Testing and release quality

The release test suite is intentionally partitioned:

```bash
# Main/core/CLI coverage suite
python -m pytest -q --ignore=tests/test_hooks.py \
  --cov=sdd --cov-report=term-missing --cov-fail-under=85

# Adversarial hook subprocess suite
python -m pytest -q tests/test_hooks.py
```

The subprocess suite is separate because every case intentionally starts a fresh Python/CLI process and exercises process/path behavior, including Windows-oriented payloads.

See [`docs/RELEASE_CHECKLIST.md`](docs/RELEASE_CHECKLIST.md) for release evidence.

## License

MIT. See [`LICENSE`](LICENSE).
