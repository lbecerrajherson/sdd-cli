from __future__ import annotations

from argparse import Namespace
from pathlib import Path

import pytest

from sdd import cli, templates as T
from sdd.core import load_state, new_state, atomic_save_json, sha256_file
from sdd.intelligence import analyze_discovery, industry_research_prompt
from sdd.planning import plan_from_file
from sdd.correctness import validate_correctness
from sdd.review import record_review, review_is_current
from sdd.drift import dependency_fingerprint
from .conftest import VALID_REQUIREMENTS, VALID_DESIGN, VALID_TASKS, make_spec, complete_tasks


def args(**kw):
    base = dict(name="demo", type="feature", workflow="requirements-first", idea="", research="recommended", review="recommended",
                human_ack=True, command=None, gate=None, require_clean=False, force=False, strict=False, phase=None)
    base.update(kw)
    return Namespace(**base)


def valid_discovery(with_source=True):
    src = "- SRC-1 | 2026-09-14 | https://example.com/official | OFFICIAL | official capability exists | use supported API\n" if with_source else ""
    return f"""# Discovery: demo

## Idea
Reservar aulas AIP.
## Problem
Los cruces de horario generan conflictos operativos.
## Users
- Docente autorizado.
## Outcomes
- Reducir a cero reservas solapadas confirmadas.
## Scope
### In
- Crear y consultar reservas.
### Out
- Inventario y notas.
## Assumptions
- A1 [validated] Los docentes ya estan autenticados.
## Constraints
- C1 PostgreSQL es la base aprobada.
## Risks
- R1 concurrencia | Mitigation: invariant server-side.
## Open Questions
- [x] Q1 Se permiten reservas concurrentes; la BD decide atomicamente.
## Industry Research
{src}
## Decisions
- DEC-1 El servidor aplica la regla | Rationale: consistencia | Alternatives: solo frontend rechazado.
"""


def test_new_v2_creates_discovery_research_and_policy(project):
    cli.cmd_spec_new(args(idea="Idea vaga", research="required", review="required"))
    spec = project / ".sdd/specs/demo"
    assert (spec / "discovery.md").exists()
    assert (spec / "research.md").exists()
    st = load_state(spec)
    assert st["schema_version"] == 3
    assert st["phase"] == "discovery"
    assert st["research_policy"] == "required"
    assert st["review_policy"] == "required"


def test_discovery_required_research_can_live_in_research_artifact():
    discovery = valid_discovery(with_source=False)
    research = "- SRC-1 | 2026-09-14 | https://nist.gov/ | OFFICIAL | primary fact | project impact"
    r = analyze_discovery(discovery, "required", research)
    assert r.ok


def test_intelligence_prompt_requires_current_primary_research():
    p = industry_research_prompt("demo", "discovery", "idea")
    assert "PRIMARY/OFFICIAL" in p
    assert all(label in p for label in ["FACT", "INFERENCE", "ASSUMPTION", "RISK", "DECISION"])
    assert "No asientas automáticamente" in p


def test_dependency_plan_waves_and_write_conflict(tmp_path):
    p = tmp_path / "tasks.md"
    p.write_text("""# Implementation Plan
- [ ] 1. Slice: base
  - _Requirements: 1.1_
  - _Design: D1_
  - _Evidence: a_
  - _Depends: none_
  - _Writes: packages/contracts/**_
- [ ] 2. Slice: api
  - _Requirements: 1.1_
  - _Design: D1_
  - _Evidence: b_
  - _Depends: 1_
  - _Writes: apps/api/**_
- [ ] 3. Slice: ui
  - _Requirements: 1.1_
  - _Design: D1_
  - _Evidence: c_
  - _Depends: 1_
  - _Writes: apps/web/**_
""")
    r = plan_from_file(p)
    assert r.ok and r.waves == [["1"], ["2", "3"]]


def test_correctness_requires_real_test_reference(project):
    spec = project / ".sdd/specs/demo"; spec.mkdir(parents=True)
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS)
    (spec / "properties.md").write_text("""# Correctness
### P1. No overlap
_Requirements: 1.1_
_Test: tests/property/reservation.property.test.ts_
""")
    assert validate_correctness(spec).ok


def test_review_current_tracks_implementation_code(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    (project / "app.py").write_text("x=1\n")
    record_review(project, spec, "implementation", "APPROVE", "reviewer", "ok")
    assert review_is_current(project, spec)[0]
    (project / "app.py").write_text("x=2\n")
    assert not review_is_current(project, spec)[0]


def test_required_review_blocks_then_allows_verify(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    st = load_state(spec); st["review_policy"] = "required"; atomic_save_json(spec / "spec.json", st)
    complete_tasks(spec / "tasks.md")
    sdir = project / ".sdd/steering"; sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "tech.md").write_text('## Quality Gates\n- Unit: `python -c "print(1)"`\n')
    (project / "app.py").write_text("x=1\n")
    with pytest.raises(SystemExit):
        cli.cmd_spec_verify(args())
    record_review(project, spec, "implementation", "APPROVE", "reviewer", "looks good")
    cli.cmd_spec_verify(args())
    assert load_state(spec)["verification"]["status"] == "passed"


def test_dependency_fingerprint_changes(project):
    (project / "requirements.txt").write_text("x==1\n")
    a = dependency_fingerprint(project)
    (project / "requirements.txt").write_text("x==2\n")
    assert a != dependency_fingerprint(project)


def test_bugfix_design_template_has_root_cause_and_regression():
    text = T.bugfix_design_md("x")
    assert "## Root Cause" in text
    assert "regression" in text.lower()


def test_opencode_adapter_contains_real_guard_plugin():
    from sdd.adapters.opencode import opencode_guard_plugin
    text = opencode_guard_plugin()
    assert 'tool.execute.before' in text
    assert 'sdd", "hook", event' in text


def test_semantic_analysis_is_hash_bound(project):
    from sdd.intelligence import record_semantic_analysis, semantic_analysis_current
    spec = project / ".sdd/specs/demo"; spec.mkdir(parents=True)
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS)
    record_semantic_analysis(spec, "requirements", "PASS", "codex-reviewer", "coherent")
    assert semantic_analysis_current(spec, "requirements")[0]
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS + "\n<!-- change -->\n")
    assert not semantic_analysis_current(spec, "requirements")[0]


def test_contracts_are_traced_to_requirements(project):
    from sdd.contracts import validate_contracts
    spec = make_spec(project, req_approved=True, design_approved=True)
    (spec / "contracts.md").write_text("""# Integration Contracts
## Contract C1
- Consumer: web
- Provider: api
- Interaction: POST /reservations
- Success: 201 reservation
- Errors: 409 conflict
- Compatibility: additive
- Requirements: 1.1
- Verification: tests/contracts/reservation.contract.test.ts
""")
    assert validate_contracts(spec).ok

def test_research_add_and_list_are_structured(project, capsys):
    cli.cmd_spec_new(args(idea="Reservar aula", research="required"))
    cli.cmd_research_add(Namespace(
        name="demo", url="https://www.nist.gov/example", authority="OFFICIAL",
        finding="Security practices belong in the SDLC", impact="Add security steering and verification",
        accessed="2026-09-14",
    ))
    cli.cmd_research_list(Namespace(name="demo"))
    out = capsys.readouterr().out
    assert "SRC-1" in out and "FACT:" in out and "IMPACT:" in out
    research = (project / ".sdd/specs/demo/research.md").read_text()
    assert "- SRC-1 | 2026-09-14 | https://www.nist.gov/example | OFFICIAL" in research


def test_research_rejects_duplicate_or_insecure_url(project):
    cli.cmd_spec_new(args())
    with pytest.raises(SystemExit):
        cli.cmd_research_add(Namespace(name="demo", url="http://example.com", authority="OFFICIAL", finding="x", impact="y", accessed="2026-09-14"))


def test_claude_adapter_includes_windows_powershell_hook():
    from sdd.adapters.claude import claude_settings
    assert "PowerShell" in claude_settings()

def test_claude_adapter_merge_preserves_foreign_settings():
    from sdd.adapters.claude import merge_claude_settings, remove_claude_settings
    existing = '{"permissions":{"allow":["Read"]},"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo foreign"}]}]}}'
    merged = merge_claude_settings(existing)
    assert 'echo foreign' in merged and 'sdd hook guard' in merged and '"permissions"' in merged
    removed, changed = remove_claude_settings(merged)
    assert changed and 'echo foreign' in removed and 'sdd hook guard' not in removed


def test_opencode_adapter_merge_preserves_foreign_config():
    from sdd.adapters.opencode import merge_opencode_config, remove_opencode_config
    existing = '{"model":"vendor/model","instructions":["PROJECT.md"]}'
    merged = merge_opencode_config(existing)
    assert 'vendor/model' in merged and 'PROJECT.md' in merged and 'AGENTS.md' in merged
    removed, changed = remove_opencode_config(merged)
    assert changed and 'vendor/model' in removed and 'PROJECT.md' in removed and 'AGENTS.md' not in removed
