# SDD-CLI 3.0

SDD-CLI es un motor de **Spec-Driven Development auditable, multiagente y orientado a ingeniería profesional**. Mantiene steering, decisiones, specs, regresión, evidencia y gates independientes del agente de código; Codex, Claude Code y OpenCode se conectan mediante adapters.

Los **comandos son en inglés**. La **salida humana es en español** por defecto.

## Qué cambia en v3

V3 conserva el núcleo de v2 y añade cinco ideas centrales:

1. **Profiles de rigor** (`prototype`, `standard`, `production`, `high-assurance`) separados del dominio.
2. **Steering libre pero gobernado**: editar → analyze/refine opcional → validate → diff → confirm.
3. **No-regression policy**: todo cambio debe preservar explícitamente lo que ya funciona.
4. **Gobernanza transversal**: ADRs, riesgos, integrations/source-of-truth, assumptions, debt, waivers, coherence e impact.
5. **UX profesional**: colores semánticos, estado visual IDE y siguientes pasos ordenados.

Las decisiones consolidadas y las propuestas descartadas están en [`docs/V3_DECISIONS.md`](docs/V3_DECISIONS.md).

## Arquitectura

```text
                          .sdd/  (source of truth)
                                   |
                         +---------+---------+
                         |      SDD Core     |
                         | state / gates     |
                         | regression        |
                         | coherence / impact|
                         +---------+---------+
                                   |
        +--------------------------+-------------------------+
        |                          |                         |
   Codex adapter              Claude adapter           OpenCode adapter
        |                          |                         |
     .codex/                    .claude/                  .opencode/

                                   |
                         .sdd/status.json
                         (derived projection)
                                   |
                         SDD IDE Companion
                      (optional, never authoritative)
```

## Requisitos

- Python 3.10+
- Git recomendado
- Sin dependencias Python obligatorias en runtime. El CLI incluye color ANSI nativo; `rich` es opcional (`sdd-cli[pretty]`).
- La toolchain de tu proyecto para sus quality gates

## Instalación

En PowerShell, abre la carpeta donde guardaste el archivo `.whl`. Si lo guardaste en Descargas, usa `cd "$HOME\Downloads"`.

```powershell
py -m pipx install .\sdd_cli-3.0.0-py3-none-any.whl
sdd --version
```

Para actualizar desde v2:

```powershell
py -m pipx install --force .\sdd_cli-3.0.0-py3-none-any.whl
sdd --version
sdd doctor
```

Esperado:

```text
sdd-cli 3.0.0
```

## Inicializar

```powershell
sdd init --profile production --domain education
```

Profiles:

- `prototype`: experimentación/PoC; controles ligeros.
- `standard`: aplicación mantenible normal.
- `production`: sistema real; regression/review/evidencia reforzados.
- `high-assurance`: controles adicionales para sistemas de mayor criticidad.

`--domain` es opcional y solo aporta contexto; no selecciona stack ni integraciones.

## Steering

Archivos base:

```text
.sdd/steering/
  product.md
  tech.md
  structure.md
  security.md
  observability.md
```

Un experto puede editarlos directamente. `refine` es opcional.

```powershell
sdd steering status
sdd steering analyze all
sdd steering analyze security --focus authorization
sdd steering refine security --focus authentication
sdd steering validate all
sdd steering diff
sdd steering confirm --human-ack
```

Flujo:

```text
edición libre → analyze → validate → diff → confirm → baseline
                 ↑
              refine opcional
```

## Spec lifecycle

Crear feature:

```powershell
sdd spec new autenticacion --workflow requirements-first
```

Crear bugfix:

```powershell
sdd spec new stale-role-session --type bugfix
```

Flujo principal:

```text
Discovery
  ↓
Requirements → aprobación humana
  ↓
Design → aprobación humana
  ↓
Planning / vertical slices
  ↓
Implementation
  ↓
Regression + Verification
  ↓
Definition of Done
```

Comandos habituales:

```powershell
sdd spec status autenticacion
sdd spec refine autenticacion --phase discovery
sdd spec analyze autenticacion --phase requirements
sdd spec readiness autenticacion
sdd spec approve requirements autenticacion --human-ack
sdd spec approve design autenticacion --human-ack
sdd spec verify autenticacion
sdd spec dod autenticacion
```

## Planning e implementación vertical

```powershell
sdd task plan autenticacion
sdd task analyze autenticacion
sdd task validate autenticacion
sdd task waves autenticacion
sdd task next autenticacion
sdd task start autenticacion 1
sdd task check autenticacion 1
sdd task complete autenticacion 1
```

Las slices declaran dependencias y ownership (`_Depends`, `_Writes`, `_Reads`). Un agente no debe ampliar silenciosamente el scope para acomodar su implementación.

## Regression safety

V3 trata “no romper lo existente” como una invariante:

```powershell
sdd regression baseline autenticacion
sdd regression status autenticacion
sdd regression check autenticacion
```

La verificación distingue comportamiento nuevo, cambiado y preservado, y puede invalidar evidencia stale cuando cambia el código relevante.

## Gobernanza transversal

### Coherencia e impacto

```powershell
sdd coherence
sdd coherence --spec autenticacion
sdd impact ADR-001
sdd related autenticacion
sdd why ADR-001
sdd context autenticacion
```

### Decisions / ADR

```powershell
sdd decision new "Moodle SSO via OIDC"
sdd decision list
sdd decision analyze ADR-001
sdd decision accept ADR-001 --human-ack
sdd decision supersede ADR-001 ADR-010 --human-ack
```

### Risks

```powershell
sdd risk add "Privilege escalation" --severity high
sdd risk list
sdd risk analyze RISK-001
sdd risk update RISK-001 mitigated --mitigation "Protected permissions"
```

### Integrations / source of truth

```powershell
sdd integration add moodle --purpose "LMS" --auth OIDC
sdd integration show moodle
sdd integration analyze moodle
sdd integration validate moodle
```

### Assumptions, debt y waivers

```powershell
sdd assumption add "Teachers have stable institutional IDs"
sdd debt add "Temporary duplicated permission mapping" --severity medium --target v3.1
sdd waiver add independent-review --reason "Emergency hotfix" --expires 2026-09-20 --approved-by lead --human-ack
```

## Research e intelligence

Research conserva provenance y freshness:

```powershell
sdd research add autenticacion --url <URL> --authority OFFICIAL --finding "..." --impact "..."
sdd research check autenticacion
sdd research refresh autenticacion
```

El protocolo semántico distingue `FACT`, `INFERENCE`, `ASSUMPTION`, `RISK` y `DECISION`, y decide entre `INFER`, `ASK`, `RESEARCH`, `CHALLENGE` y `CONTINUE`.

```powershell
sdd intelligence prompt autenticacion --phase discovery
sdd intelligence record discovery autenticacion --verdict PASS --agent codex-reviewer
sdd intelligence project-status
```

## Release

```powershell
sdd release readiness
sdd release readiness --full
sdd release create 3.0.0 --human-ack
sdd release show 3.0.0
```

Crear un release baseline no despliega producción; deployment pertenece a la plataforma CI/CD elegida.

## Adapters

```powershell
sdd adapter list
sdd adapter install codex
sdd adapter install claude
sdd adapter install opencode
sdd adapter sync codex
sdd adapter uninstall codex
```

`.sdd/` permanece vendor-neutral.

## Estados visuales

| Estado | Color/símbolo |
|---|---|
| completado/aprobado | `✓` verde |
| pendiente/revisión | `!` naranja |
| stale | `↻` naranja |
| inválido/crítico | `✗` rojo |
| bloqueado | `⛔` rojo |
| no iniciado | `○` gris |
| N/A/histórico | `–` gris |
| en progreso | `◐` cyan |

El color expresa **estado**, no si algo es required/optional.

## Siguientes pasos

Las salidas importantes respetan primero la **secuencia lógica de ejecución**. Cada acción conserva una etiqueta (`BLOCKING`, `REQUIRED`, `CURRENT`, `RECOMMENDED`, etc.) para indicar criticidad, pero esa etiqueta nunca reordena pasos dependientes. Las acciones opcionales aparecen separadas al final; el usuario no debe adivinar cuál comando va primero.

## IDE Companion

`ide/vscode/` contiene la extensión opcional compatible con VS Code/Kiro. Lee `.sdd/status.json` y decora archivos/carpetas. No puede aprobar requisitos, confirmar steering ni modificar gates.

## Automatización

Salida humana:

```powershell
sdd status
```

Salida machine-readable:

```powershell
sdd status --json
```

También existen:

```powershell
sdd --quiet ...
sdd --no-color ...
```

## Desarrollo del CLI

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python -m pytest -q --cov=sdd --cov-report=term-missing
```

## Seguridad

Ver [`SECURITY.md`](SECURITY.md). Los adapters/hook guards son controles de ingeniería y no un sandbox de seguridad completo.

## Documentación técnica

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/V3_DECISIONS.md`](docs/V3_DECISIONS.md)
- [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md)
- [`docs/RELEASE_CHECKLIST.md`](docs/RELEASE_CHECKLIST.md)
