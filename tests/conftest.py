from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from sdd import templates as T
from sdd.core import atomic_save_json, new_state, sha256_file

VALID_REQUIREMENTS = """# Requirements Document: demo

## Introduction
Gestionar una reserva AIP de forma auditable.

## Requirements

### Requirement 1
**User Story:** Como docente, quiero reservar un aula AIP, para asegurar disponibilidad.

#### Acceptance Criteria
1. WHEN el docente envia una reserva valida THEN THE SYSTEM SHALL registrar la reserva
2. IF existe un cruce de horario THEN THE SYSTEM SHALL rechazar la reserva

### Requirement 2
**User Story:** Como profesor AIP, quiero consultar reservas, para coordinar las aulas.

#### Acceptance Criteria
1. WHEN consulta una fecha THEN THE SYSTEM SHALL listar las reservas de esa fecha

## Non-functional Requirements
La operacion debe ser autorizada y auditable.

## Out of Scope
No gestiona aulas distintas a AIP.
"""

VALID_DESIGN = """# Design Document: demo

## Overview
Se implementa un slice de reserva con reglas de conflicto y consulta.

## Architecture
API REST, servicio de dominio y repositorio transaccional.

## Design Decisions

### D1. Reserva transaccional
La API valida el cruce dentro de una transaccion antes de insertar.
_Requirements: 1.1, 1.2_

### D2. Consulta por fecha
El repositorio expone una consulta indexada por fecha.
_Requirements: 2.1_

## Components and Interfaces
POST /reservas y GET /reservas?fecha=YYYY-MM-DD.

## Data
Reserva(id, aula, docente, fecha, inicio, fin) con restriccion de integridad.

## Security
Autorizacion por rol, validacion de entrada y logs sin secretos.

## Error Handling and Observability
409 en conflicto; 400 para datos invalidos; logs estructurados.

## Testing Strategy
Tests unitarios de conflicto, integracion API y flujo E2E minimo.

## Rollout / Migration / Rollback
Migracion reversible y despliegue incremental.
"""

VALID_TASKS = """# Implementation Plan: demo

- [ ] 1. Slice: crear una reserva AIP sin conflicto
  - [ ] 1.1 Implementar regla de dominio y persistencia minima
  - [ ] 1.2 Implementar POST /reservas y test de integracion
  - [ ] 1.3 Implementar formulario minimo y validacion cliente
  - [ ] 1.4 Ejecutar prueba E2E del alta
  - _Requirements: 1.1, 1.2_
  - _Design: D1_
  - _Evidence: tests/test_reserva_api.py, tests/test_reserva_e2e.py_
  - _Depends: none_
  - _Writes: apps/api/**, apps/web/**_
  - _Reads: packages/contracts/**_

- [ ] 2. Slice: consultar reservas AIP por fecha
  - [ ] 2.1 Implementar consulta y endpoint GET
  - [ ] 2.2 Implementar vista de agenda
  - [ ] 2.3 Probar consulta end-to-end
  - _Requirements: 2.1_
  - _Design: D2_
  - _Evidence: tests/test_agenda.py_
  - _Depends: 1_
  - _Writes: apps/api/**, apps/web/**_
  - _Reads: packages/contracts/**_
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch):
    (tmp_path / ".sdd" / "steering").mkdir(parents=True)
    (tmp_path / ".sdd" / "specs").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def make_spec(project: Path, name: str = "demo", *, req_approved=False, design_approved=False,
              requirements=VALID_REQUIREMENTS, design=VALID_DESIGN, tasks=VALID_TASKS) -> Path:
    spec = project / ".sdd" / "specs" / name
    spec.mkdir(parents=True, exist_ok=True)
    (spec / "requirements.md").write_text(requirements, encoding="utf-8")
    (spec / "design.md").write_text(design if req_approved else T.design_locked_md(name), encoding="utf-8")
    (spec / "tasks.md").write_text(tasks if design_approved else T.tasks_locked_md(name), encoding="utf-8")
    st = new_state(name)
    if req_approved:
        st["approvals"]["requirements"] = {"approved": True, "approved_at": "2026-01-01T00:00:00Z", "hash": sha256_file(spec / "requirements.md")}
        st["phase"] = "design"
    if design_approved:
        st["approvals"]["design"] = {"approved": True, "approved_at": "2026-01-01T00:00:00Z", "hash": sha256_file(spec / "design.md")}
        st["phase"] = "tasks"
    atomic_save_json(spec / "spec.json", st)
    return spec


def complete_tasks(path: Path) -> None:
    text = path.read_text(encoding="utf-8").replace("- [ ]", "- [x]")
    path.write_text(text, encoding="utf-8")


def hook_run(project: Path, payload: dict, event: str = "guard") -> subprocess.CompletedProcess:
    env = os.environ.copy()
    package_parent = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = package_parent + os.pathsep + env.get("PYTHONPATH", "")
    payload = {"cwd": str(project), **payload}
    return subprocess.run([sys.executable, "-m", "sdd.cli", "hook", event], cwd=project,
                          input=json.dumps(payload), text=True, capture_output=True, env=env)
