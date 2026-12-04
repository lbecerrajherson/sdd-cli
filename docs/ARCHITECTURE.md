# SDD-CLI 3.0 Architecture

## 1. Objetivo

SDD-CLI separa **verdad de ingeniería** de **ejecución del agente**. El core conserva invariantes deterministas (estado, profiles, steering baselines, approvals, trazabilidad, regression safety, drift, coherence, impact, review y release evidence). Los agentes realizan trabajo semántico (entender, cuestionar, investigar, proponer y programar).

```text
AI proposes / implements
          ↓
SDD validates / guards / records evidence
          ↓
Human confirms high-impact decisions
```

## 2. Fuente de verdad y proyecciones

```text
Repository
|
+-- .sdd/                         durable project truth
|   +-- project.json
|   +-- steering/
|   +-- baselines/
|   +-- specs/
|   +-- decisions/
|   +-- risks/
|   +-- integrations/
|   +-- assumptions/
|   +-- debt/
|   +-- waivers/
|   +-- releases/
|   +-- status.json              derived visual projection only
|
+-- AGENTS.md                    portable policy projection
+-- .codex/                      Codex adapter
+-- .claude/ + CLAUDE.md         Claude Code adapter
+-- .opencode/ + opencode.json   OpenCode adapter
```

`.sdd/status.json` **no es fuente de verdad**. Puede regenerarse a partir del core state.

## 3. Profiles y Domain

Profiles: `prototype`, `standard`, `production`, `high-assurance`.

El profile ajusta rigor mínimo: steering required, regression, independent review, intelligence, release evidence y controles reforzados. `domain` es contexto opcional para análisis; no impone arquitectura ni stack.

## 4. Steering lifecycle

```text
manual edit
   ↓
refine (optional)
   ↓
analyze
   ↓
validate
   ↓
diff
   ↓
human confirm
   ↓
content-addressed baseline
```

Los hashes permiten detectar steering stale y propagar estado visual/impacto sin reinterpretar el contenido.

## 5. Spec lifecycle

Feature Requirements-First:

```text
discovery -> requirements -> design -> tasks -> implementation -> verified -> done
```

Design-First y Quick conservan sus variantes de v2. Bugfix specs preservan Current/Expected/Unchanged Behavior y regression strategy.

Approval y semantic analysis son controles diferentes. Approvals humanos son hash-bound.

## 6. Planning e implementación

Cada root slice declara trazabilidad y ownership:

- `_Requirements`
- `_Design`
- `_Evidence`
- `_Depends`
- `_Writes`
- `_Reads` (opcional)

`_Depends` forma un DAG. `_Writes` permite detectar conflictos conservadores y limitar scope. V3 añade `task start/check/complete` como camino normal de implementación; los atajos legacy no deben utilizarse para saltar regression safety.

## 7. No-regression architecture

V3 introduce un control explícito:

```text
known-good baseline
       ↓
active slice snapshot
       ↓
implementation
       ↓
scope + gates + fingerprint comparison
       ↓
regression evidence
```

La política distingue comportamiento nuevo, cambiado y preservado. Un cambio puede ser funcionalmente correcto y aun fallar por regresión de contrato, seguridad, arquitectura, datos u operación.

## 8. Inteligencia

Deterministic core y semantic agent son complementarios. El protocolo semántico clasifica la situación como:

- INFER
- ASK
- RESEARCH
- CHALLENGE
- CONTINUE

Research registra provenance/freshness. Semantic evidence se liga a hashes/fingerprints para invalidarse cuando cambia su objetivo.

## 9. Gobernanza transversal

V3 añade módulos de conocimiento durable:

- `decision`: ADR lifecycle Proposed/Accepted/Rejected/Superseded;
- `risk`: severidad, owner, mitigation y aceptación explícita;
- `integration`: integración externa y source-of-truth;
- `assumption`: Open/Validated/Invalidated/Expired;
- `debt`: deuda explícita con target;
- `waiver`: excepción aprobada con expiración/compensating control;
- `coherence`: contradicciones entre artifacts;
- `impact`: superficie afectada por un cambio;
- `related` / `why` / `context`: recuperación de conocimiento.

## 10. Verification y release

`spec verify` es cierre técnico, no solo exit code de tests. `spec dod` determina cierre profesional según profile/policy. `release readiness` evalúa el producto/release, no una sola spec.

Evidence relevante se liga a artifacts/código/dependencias para detectar stale state.

## 11. Adapters y hooks

La dependencia sigue siendo unidireccional:

```text
adapter -> normalized event -> SDD core policy
```

El core no depende de runtimes de Codex/Claude/OpenCode. Hooks son guardrails, no sandbox ni frontera OS.

## 12. UX/IDE

`UI` aplica estados semánticos consistentes para CLI. El IDE Companion lee la proyección `.sdd/status.json`; no puede confirmar/approve/gate. Las acciones siguientes se ordenan por blocking → critical → required → high → current → recommended → optional.

Ver [`V3_DECISIONS.md`](V3_DECISIONS.md) para las decisiones consolidadas y las propuestas descartadas.
