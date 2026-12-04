from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from sdd import cli
from .conftest import VALID_DESIGN, VALID_REQUIREMENTS, VALID_TASKS


DISCOVERY = """# Discovery: demo

## Idea
Permitir reservas de aulas AIP.

## Problem
La coordinación manual permite cruces de horario y no deja evidencia auditable.

## Users
- Docente autenticado.
- Responsable AIP.

## Outcomes
- Evitar reservas confirmadas solapadas.
- Consultar disponibilidad antes de reservar.

## Scope
### In
- Consultar y crear reservas AIP.
### Out
- Notas, inventario y matrícula.

## Assumptions
- A1 [validated] La identidad del docente ya existe fuera de este spec.

## Constraints
- C1 La regla de conflicto debe aplicarse server-side.

## Risks
- R1 Solicitudes concurrentes | Mitigation: invariant transaccional.

## Open Questions
- [x] Q1 Las colisiones se resuelven de forma atómica en servidor/BD.

## Decisions
- DEC-1 El servidor es la autoridad de conflicto | Rationale: consistencia | Alternatives: solo frontend descartado.
"""

BUGFIX = """# Bugfix Analysis: apostrophe-name

## Reproduction
1. Enviar un nombre valido con apostrofe al endpoint de perfil y observar HTTP 500.

## Current Behavior
1. WHEN el nombre contiene un apostrofe THEN THE SYSTEM retorna HTTP 500

## Expected Behavior
1. WHEN el nombre valido contiene un apostrofe THEN THE SYSTEM SHALL persistirlo y retornar HTTP 200

## Unchanged Behavior
1. WHEN el email es invalido THEN THE SYSTEM SHALL CONTINUE TO rechazarlo con HTTP 400

## Scope and Constraints
Solo se cambia la persistencia/parametrizacion del nombre; las reglas de email permanecen intactas.

## Evidence
tests/repro/profile-apostrophe.test.ts reproduce el defecto.
"""

BUG_DESIGN = """# Bugfix Design: apostrophe-name

## Root Cause
La consulta concatena el nombre en SQL; el apostrofe rompe la sentencia. La reproduccion y el log confirman la ruta.

## Architecture
Cambiar solo la escritura del perfil a una consulta parametrizada.

## Design Decisions
### D1. Parametrizar escritura de perfil
Usar parametros del driver en lugar de concatenacion; evita la causa raiz sin alterar validacion.
_Requirements: C1, E1, U1_

## Components and Interfaces
El contrato HTTP no cambia.

## Data
No hay migracion; se preserva el esquema.

## Security
La parametrizacion reduce riesgo de inyeccion y mantiene autorizacion existente.

## Error Handling and Observability
Mantener 400 de validacion; registrar error tecnico sin datos sensibles.

## Testing Strategy
Primero test de reproduccion, despues regresion E1 y U1; property test con nombres validos variados.

## Rollout / Migration / Rollback
Cambio compatible y reversible mediante revert del commit.
"""

BUG_TASKS = """# Implementation Plan: apostrophe-name

- [ ] 1. Slice: aceptar nombres validos con apostrofe sin regresion
  - [ ] 1.1 Reproducir defecto con test automatizado
  - [ ] 1.2 Parametrizar la escritura minima
  - [ ] 1.3 Verificar comportamiento esperado y sin cambios
  - [ ] 1.4 Ejecutar regresion del flujo de perfil
  - _Requirements: C1, E1, U1_
  - _Design: D1_
  - _Evidence: tests/profile-apostrophe.test.ts_
  - _Depends: none_
  - _Writes: apps/api/src/profile/**_
  - _Reads: apps/api/src/validation/**_
"""


def run(*argv: str):
    cli.main(list(argv))


def write_feature_artifacts(project: Path, name: str = "demo"):
    spec = project / ".sdd/specs" / name
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS, encoding="utf-8")
    (spec / "design.md").write_text(VALID_DESIGN, encoding="utf-8")
    (spec / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")
    return spec


def test_full_feature_cli_surface(project, capsys):
    run("steering", "init")
    (project / ".sdd/steering/tech.md").write_text(
        "---\ninclusion: always\n---\n# Tech\n\n## Quality Gates (Definition of Done)\n- Unit: `python -c \"print('ok')\"`\n",
        encoding="utf-8",
    )
    run("steering", "add", "api-guidance", "--inclusion", "fileMatch", "--pattern", "apps/api/**/*.py")
    run("steering", "add", "architecture", "--inclusion", "auto", "--description", "architecture decisions")
    run("steering", "sync")

    run("spec", "new", "demo", "--idea", "reservar AIP", "--research", "off", "--review", "off", "--intelligence", "off")
    spec = project / ".sdd/specs/demo"
    (spec / "discovery.md").write_text(DISCOVERY, encoding="utf-8")
    run("spec", "readiness", "demo")
    run("spec", "analyze", "demo", "--phase", "discovery")
    run("spec", "advance", "demo")

    (spec / "requirements.md").write_text(VALID_REQUIREMENTS, encoding="utf-8")
    run("spec", "analyze", "demo", "--phase", "requirements")
    run("spec", "approve", "requirements", "demo", "--human-ack")
    (spec / "design.md").write_text(VALID_DESIGN, encoding="utf-8")
    run("spec", "analyze", "demo", "--phase", "design")
    run("spec", "approve", "design", "demo", "--human-ack")
    (spec / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")

    run("spec", "validate", "demo", "--strict")
    run("spec", "size", "demo")
    run("task", "list", "demo")
    run("task", "plan", "demo")
    run("task", "next", "demo")
    run("task", "next", "demo", "--json")
    run("task", "affected", "demo", "--file", "apps/api/src/reservations/service.py")
    run("spec", "status", "demo")
    run("spec", "list")
    run("spec", "start", "demo")

    run("correctness", "init", "demo")
    (spec / "properties.md").write_text(
        "# Correctness\n### P1. No overlap\n_For all generated valid reservations, confirmed reservations do not overlap._\n_Requirements: 1.1, 1.2_\n_Test: tests/property/reservation.property.test.ts_\n",
        encoding="utf-8",
    )
    run("correctness", "check", "demo")
    run("contract", "init", "demo")
    (spec / "contracts.md").write_text(
        "# Integration Contracts\n## Contract C1\n- Consumer: web\n- Provider: api\n- Interaction: POST /reservas\n- Success: 201 reservation\n- Errors: 409 conflict\n- Compatibility: additive\n- Requirements: 1.1, 1.2\n- Verification: tests/contracts/reservation.contract.test.ts\n",
        encoding="utf-8",
    )
    run("contract", "check", "demo")

    # v3 lifecycle: establish pre-change regression baseline, work one root slice,
    # check regression/scope, then complete it. Legacy `task done` remains hidden
    # for compatibility but cannot bypass regression safety.
    run("task", "start", "demo", "1")
    (project / "apps/api/src/reservations").mkdir(parents=True, exist_ok=True)
    (project / "apps/api/src/reservations/service.py").write_text("x=1\n", encoding="utf-8")
    run("task", "check", "demo", "1")
    run("task", "complete", "demo", "1")

    run("task", "start", "demo", "2")
    (project / "apps/web/src/reservations").mkdir(parents=True, exist_ok=True)
    (project / "apps/web/src/reservations/view.ts").write_text("export const ok = true;\n", encoding="utf-8")
    run("task", "check", "demo", "2")
    run("task", "complete", "demo", "2")

    run("review", "packet", "implementation", "demo")
    run("review", "record", "implementation", "demo", "--verdict", "APPROVE", "--reviewer", "independent-agent", "--notes", "No blocker")
    run("spec", "verify", "demo")
    run("spec", "dod", "demo")
    run("drift", "demo")
    run("report", "demo")
    report = project / ".sdd/reports/demo.html"
    assert report.exists() and "SDD Report" in report.read_text(encoding="utf-8")

    run("spec", "archive", "demo")
    run("spec", "list", "--archived")
    run("spec", "restore", "demo")
    run("spec", "delete", "demo", "--yes")
    assert not spec.exists()
    assert "DEFINITION OF DONE: PASS" in capsys.readouterr().out


def test_intelligence_and_research_commands(project, capsys):
    run("spec", "new", "intel", "--idea", "idea vaga", "--research", "required", "--review", "required", "--intelligence", "required")
    spec = project / ".sdd/specs/intel"
    (spec / "discovery.md").write_text(DISCOVERY.replace("# Discovery: demo", "# Discovery: intel"), encoding="utf-8")
    run("research", "add", "intel", "--url", "https://csrc.nist.gov/pubs/sp/800/218/final", "--authority", "STANDARD", "--finding", "SSDF integrates secure practices into SDLC", "--impact", "Security is designed and verified during delivery", "--accessed", "2026-09-14")
    run("research", "list", "intel")
    run("intelligence", "prompt", "intel", "--phase", "discovery")
    run("intelligence", "record", "discovery", "intel", "--verdict", "PASS", "--agent", "codex", "--notes", "Assumptions challenged; source current")
    run("intelligence", "status", "intel", "--phase", "discovery", "--strict")
    run("spec", "readiness", "intel")
    run("spec", "advance", "intel")
    assert "READY FOR NEXT SPEC PHASE" in capsys.readouterr().out


def test_design_first_and_quick_workflows(project):
    # Design-first
    run("spec", "new", "df", "--workflow", "design-first", "--research", "off", "--review", "off", "--intelligence", "off")
    d = project / ".sdd/specs/df"
    (d / "discovery.md").write_text(DISCOVERY.replace("# Discovery: demo", "# Discovery: df"), encoding="utf-8")
    run("spec", "advance", "df")
    (d / "design.md").write_text(VALID_DESIGN, encoding="utf-8")
    run("spec", "advance", "df")
    (d / "requirements.md").write_text(VALID_REQUIREMENTS, encoding="utf-8")
    run("spec", "approve", "requirements", "df", "--human-ack")
    run("spec", "approve", "design", "df", "--human-ack")

    # Quick spec: same artifacts, one human approval.
    run("spec", "new", "quick", "--workflow", "quick", "--research", "off", "--review", "off", "--intelligence", "off")
    q = project / ".sdd/specs/quick"
    (q / "discovery.md").write_text(DISCOVERY.replace("# Discovery: demo", "# Discovery: quick"), encoding="utf-8")
    run("spec", "advance", "quick")
    write_feature_artifacts(project, "quick")
    run("spec", "approve", "quick", "quick", "--human-ack")
    run("spec", "start", "quick")


def test_bugfix_workflow(project):
    run("spec", "new", "apostrophe-name", "--type", "bugfix", "--research", "off", "--review", "off", "--intelligence", "off")
    spec = project / ".sdd/specs/apostrophe-name"
    (spec / "discovery.md").write_text(DISCOVERY.replace("# Discovery: demo", "# Discovery: apostrophe-name"), encoding="utf-8")
    run("spec", "advance", "apostrophe-name")
    (spec / "bugfix.md").write_text(BUGFIX, encoding="utf-8")
    run("spec", "approve", "bugfix", "apostrophe-name", "--human-ack")
    (spec / "design.md").write_text(BUG_DESIGN, encoding="utf-8")
    run("spec", "approve", "design", "apostrophe-name", "--human-ack")
    (spec / "tasks.md").write_text(BUG_TASKS, encoding="utf-8")
    run("spec", "validate", "apostrophe-name", "--strict")
    run("spec", "start", "apostrophe-name")


def test_adapters_adrs_hooks_doctor_and_checkpoint(project, capsys):
    run("spec", "new", "demo", "--research", "off", "--review", "off", "--intelligence", "off")
    run("adr", "new", "database invariant")
    run("adr", "list")
    run("adapter", "install", "claude")
    run("adapter", "install", "opencode")
    run("adapter", "install", "codex")
    assert (project / ".claude/settings.json").exists()
    assert (project / ".opencode/plugins/sdd-guard.js").exists()
    assert (project / ".codex/hooks.json").exists()
    run("hooks", "test", "demo")
    run("doctor")
    run("adapter", "uninstall", "claude")
    run("adapter", "uninstall", "opencode")
    run("adapter", "uninstall", "codex")

    # Git-native checkpoint surface.
    subprocess.run(["git", "init"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=project, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=project, check=True)
    (project / "tracked.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=project, check=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=project, check=True, capture_output=True)
    run("checkpoint", "create", "before-change")
    (project / "tracked.txt").write_text("two\n", encoding="utf-8")
    run("checkpoint", "list")
    run("checkpoint", "diff", "before-change")
    run("checkpoint", "restore", "before-change", "--yes")
    assert (project / "tracked.txt").read_text(encoding="utf-8") == "one\n"
    assert "Doctor OK" in capsys.readouterr().out


def test_init_on_empty_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run("init")
    assert (tmp_path / ".sdd/specs").is_dir()
    assert (tmp_path / "AGENTS.md").exists()
