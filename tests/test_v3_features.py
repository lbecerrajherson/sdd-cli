from __future__ import annotations

import json
from argparse import Namespace
from datetime import date, timedelta
from pathlib import Path

import pytest

from sdd import cli, templates as T
from sdd.coherence import analyze_coherence, impact_analysis
from sdd.core import atomic_save_json, load_state, new_state
from sdd.governance import (
    add_assumption,
    add_integration,
    add_risk,
    add_waiver,
    create_decision,
    decision_analysis,
    find_integration,
    integration_source_conflicts,
    list_assumptions,
    list_decisions,
    list_risks,
    list_waivers,
    set_decision_status,
    update_assumption,
    update_risk,
    validate_integration,
)
from sdd.project import (
    PROFILE_POLICIES,
    STEERING_FILES,
    confirm_steering,
    default_project_state,
    load_project,
    profile_policy,
    project_summary,
    refresh_visual_state,
    save_project,
    steering_diff,
    steering_file_state,
    steering_folder_status,
    validate_steering,
)
from sdd.regression import (
    check_regression,
    check_task_scope,
    create_baseline,
    create_task_snapshot,
    snapshot_files,
)
from sdd.release import create_release, release_readiness
from sdd.ui import PRIORITY_ORDER, STATUS_META, NextAction, UI, aggregate_status


VALID_STEERING = {
    "product.md": """# Product\n\n## Problem\nLa institución necesita una plataforma unificada.\n\n## Users\nVisitantes, estudiantes, docentes y administradores.\n\n## Outcomes\nOperación institucional trazable y segura.\n\n## Scope\nPortal, identidad e integraciones institucionales.\n\n## Out of Scope\nNo reemplaza sistemas oficiales externos.\n""",
    "tech.md": """# Tech\n\n## Stack\nTypeScript para aplicaciones y PostgreSQL para persistencia.\n\n## Architecture Constraints\nArquitectura modular con dependencias explícitas.\n\n## Security Baseline\nAutorización siempre en servidor.\n\n## Observability Baseline\nLogs estructurados y auditoría administrativa.\n\n## Quality Gates\n- Unit: `python -c \"print('ok')\"`\n""",
    "structure.md": """# Structure\n\n## Directories\napps y packages separan aplicaciones de contratos compartidos.\n\n## Naming Conventions\nNombres descriptivos y consistentes por dominio.\n\n## Architectural Boundaries\nFrontend no accede directamente a persistencia.\n\n## Change Policy\nCambios transversales requieren análisis de impacto.\n""",
    "security.md": """# Security\n\n## Identity\nLa plataforma mantiene identidad institucional.\n\n## Authentication\nSesiones seguras con mecanismos aprobados.\n\n## Authorization\nRBAC autoritativo en backend con permisos protegidos.\n\n## Data Protection\nMinimización, clasificación y retención explícitas.\n\n## Secrets\nNunca se almacenan secretos en código fuente.\n""",
    "observability.md": """# Observability\n\n## Logging\nLogs estructurados con correlación.\n\n## Metrics\nMétricas técnicas y de flujos críticos.\n\n## Audit\nAcciones administrativas quedan auditadas.\n\n## Tracing\nTrazas en integraciones relevantes cuando aplique.\n""",
}


def make_v3_project(root: Path, *, profile: str = "standard", domain: str | None = "education") -> Path:
    (root / ".sdd" / "steering").mkdir(parents=True, exist_ok=True)
    (root / ".sdd" / "specs").mkdir(parents=True, exist_ok=True)
    save_project(root, default_project_state(profile=profile, domain=domain))
    return root


def write_valid_steering(root: Path) -> None:
    sdir = root / ".sdd" / "steering"
    sdir.mkdir(parents=True, exist_ok=True)
    for name, text in VALID_STEERING.items():
        (sdir / name).write_text(text, encoding="utf-8")


def confirm_valid_steering(root: Path) -> dict:
    write_valid_steering(root)
    result = validate_steering(root)
    assert result.ok
    return confirm_steering(root)


def test_v3_profiles_are_explicit_and_regulated_is_not_a_profile():
    assert set(PROFILE_POLICIES) == {"prototype", "standard", "production", "high-assurance"}
    assert "regulated" not in PROFILE_POLICIES


def test_production_profile_enforces_core_controls():
    p = profile_policy(default_project_state(profile="production"))
    assert p["independent_review"] == "required"
    assert p["intelligence"] == "required"
    assert p["regression"] == "required"
    assert p["release_evidence"] == "required"


def test_high_assurance_adds_threat_provenance_and_audit():
    p = profile_policy(default_project_state(profile="high-assurance"))
    assert p["threat_model"] == "required"
    assert p["dependency_provenance"] == "required"
    assert p["strong_audit"] == "required"


def test_domain_is_context_not_profile():
    project = default_project_state(profile="production", domain="education")
    assert project["profile"] == "production"
    assert project["domains"] == ["education"]
    assert "domain" not in PROFILE_POLICIES["production"]


def test_default_project_policy_preserves_no_regression():
    p = default_project_state()
    assert p["policies"]["no_regression"] is True
    assert p["policies"]["ordered_next_steps"] is True
    assert p["policies"]["max_primary_next_steps"] == 3


def test_untouched_v3_steering_templates_are_not_started(tmp_path):
    root = make_v3_project(tmp_path)
    sdir = root / ".sdd" / "steering"
    templates = {
        "product.md": T.product_md(), "tech.md": T.tech_md(), "structure.md": T.structure_md(),
        "security.md": T.security_md(), "observability.md": T.observability_md(),
    }
    for name, content in templates.items():
        (sdir / name).write_text(content, encoding="utf-8")
    for name in STEERING_FILES:
        assert steering_file_state(root, name).status == "not_started"


def test_valid_steering_can_be_confirmed_and_turns_green(tmp_path):
    root = make_v3_project(tmp_path)
    baseline = confirm_valid_steering(root)
    assert baseline["id"].startswith("STG-")
    assert steering_folder_status(root) == "confirmed"
    assert all(steering_file_state(root, n).status == "confirmed" for n in STEERING_FILES)


def test_steering_edit_after_confirmation_becomes_stale(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    p = root / ".sdd" / "steering" / "security.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nCambio posterior.\n", encoding="utf-8")
    assert steering_file_state(root, "security.md").status == "stale"
    assert steering_folder_status(root) == "stale"


def test_steering_diff_reports_only_changed_content(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    p = root / ".sdd" / "steering" / "product.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nNueva regla.\n", encoding="utf-8")
    diff = steering_diff(root)
    assert "Nueva regla." in diff["product.md"]
    assert diff["tech.md"] == "SIN CAMBIOS"


def test_visual_state_uses_authoritative_steering_status(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    path = refresh_visual_state(root)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["paths"][".sdd/steering"]["status"] == "confirmed"
    assert data["paths"][".sdd/steering/security.md"]["status"] == "confirmed"


def test_visual_state_turns_stale_when_confirmed_file_changes(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    p = root / ".sdd" / "steering" / "tech.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nCambio.\n", encoding="utf-8")
    data = json.loads(refresh_visual_state(root).read_text(encoding="utf-8"))
    assert data["paths"][".sdd/steering/tech.md"]["status"] == "stale"
    assert data["paths"][".sdd/steering"]["status"] == "stale"


def test_color_semantics_do_not_treat_not_started_as_error():
    assert STATUS_META["not_started"][2] == "inactive"
    assert STATUS_META["invalid"][2] == "error"
    assert STATUS_META["complete"][2] == "success"
    assert STATUS_META["stale"][2] == "warning"


def test_folder_aggregation_prefers_blocking_over_pending_and_success():
    assert aggregate_status(["complete", "pending"]) == "pending"
    assert aggregate_status(["complete", "stale", "invalid"]) == "invalid"
    assert aggregate_status(["complete", "confirmed"]) in {"complete", "confirmed"}


def test_next_actions_keep_explicit_dependency_order(capsys):
    actions = [
        NextAction("analizar primero", "cmd1", "current"),
        NextAction("validar después", "cmd2", "required"),
        NextAction("opcional", "cmd3", "optional", optional=True),
    ]
    UI(no_color=True).next_steps(actions)
    out = capsys.readouterr().out
    assert out.index("analizar primero") < out.index("validar después")
    assert out.index("OPCIONAL") > out.index("validar después")


def test_regression_snapshot_ignores_sdd_runtime_files(tmp_path):
    root = make_v3_project(tmp_path)
    (root / "app.py").write_text("x=1\n", encoding="utf-8")
    (root / ".sdd" / "status.json").write_text("{}", encoding="utf-8")
    files = snapshot_files(root)
    assert "app.py" in files
    assert not any(x.startswith(".sdd/") for x in files)


def test_regression_baseline_detects_changed_behavior_surface(tmp_path):
    root = make_v3_project(tmp_path)
    (root / "app.py").write_text("x=1\n", encoding="utf-8")
    baseline = create_baseline(root, "auth", run_gates=False)
    assert baseline["status"] == "pass"
    (root / "app.py").write_text("x=2\n", encoding="utf-8")
    report = check_regression(root, "auth", run_gates=False)
    assert report.ok
    assert "app.py" in report.changed_files


def test_regression_check_fails_without_baseline(tmp_path):
    root = make_v3_project(tmp_path)
    report = check_regression(root, "missing", run_gates=False)
    assert not report.ok
    assert any("baseline" in x for x in report.errors)


def test_task_scope_allows_declared_write(tmp_path):
    root = make_v3_project(tmp_path)
    (root / "apps/api").mkdir(parents=True)
    create_task_snapshot(root, "auth", "1")
    (root / "apps/api/login.ts").write_text("ok\n", encoding="utf-8")
    report = check_task_scope(root, "auth", "1", ["apps/api/**"])
    assert report.ok


def test_task_scope_blocks_undeclared_write(tmp_path):
    root = make_v3_project(tmp_path)
    create_task_snapshot(root, "auth", "1")
    (root / "unexpected.txt").write_text("bad\n", encoding="utf-8")
    report = check_task_scope(root, "auth", "1", ["apps/api/**"])
    assert not report.ok
    assert "unexpected.txt" in report.errors[0]


def test_risk_acceptance_requires_reason(tmp_path):
    root = make_v3_project(tmp_path)
    risk = add_risk(root, "Token exposure", "high")
    with pytest.raises(ValueError):
        update_risk(root, risk["id"], "accepted")


def test_risk_lifecycle_is_persisted(tmp_path):
    root = make_v3_project(tmp_path)
    risk = add_risk(root, "Provider outage", "medium", mitigation="degraded mode")
    update_risk(root, risk["id"], "mitigated", reason="fallback tested")
    current = list_risks(root)[0]
    assert current["status"] == "mitigated"
    assert current["reason"] == "fallback tested"


def test_assumption_lifecycle_is_persisted(tmp_path):
    root = make_v3_project(tmp_path)
    asm = add_assumption(root, "Teacher IDs are stable")
    update_assumption(root, asm["id"], "validated", evidence="institutional roster")
    assert list_assumptions(root)[0]["status"] == "validated"


def test_adr_template_is_proposed_and_not_auto_accepted(tmp_path):
    root = make_v3_project(tmp_path)
    p = create_decision(root, "Moodle SSO")
    d = list_decisions(root)[0]
    assert d["status"] == "proposed"
    analysis = decision_analysis(root, d["id"])
    assert analysis["warnings"]  # placeholders intentionally block premature acceptance
    assert p.exists()


def test_adr_supersede_records_both_directions(tmp_path):
    root = make_v3_project(tmp_path)
    create_decision(root, "Old identity")
    create_decision(root, "New identity")
    set_decision_status(root, "ADR-001", "superseded", successor="ADR-002")
    decisions = {d["id"]: d for d in list_decisions(root)}
    assert decisions["ADR-001"]["superseded_by"] == "ADR-002"
    assert decisions["ADR-002"]["supersedes"] == "ADR-001"


def test_integration_validation_requires_owner_failure_policy_and_official_docs(tmp_path):
    root = make_v3_project(tmp_path)
    p = add_integration(root, "Moodle", purpose="LMS", auth="OIDC")
    _, item = find_integration(root, "Moodle")
    errors = validate_integration(item)
    assert any("owner" in x for x in errors)
    assert any("degraded_behavior" in x for x in errors)
    assert any("official" in x for x in errors)
    assert p.exists()


def test_source_of_truth_conflict_is_detected(tmp_path):
    root = make_v3_project(tmp_path)
    for name in ("Moodle", "Platform"):
        p = add_integration(root, name, purpose="test", auth="OIDC")
        data = json.loads(p.read_text(encoding="utf-8"))
        data["source_of_truth"] = {"courses": name}
        atomic_save_json(p, data)
    conflicts = integration_source_conflicts(root)
    assert conflicts and "courses" in conflicts[0]


def test_coherence_blocks_source_of_truth_conflict(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    for name in ("Moodle", "Platform"):
        p = add_integration(root, name, purpose="test", auth="OIDC")
        data = json.loads(p.read_text(encoding="utf-8"))
        data["source_of_truth"] = {"assignments": name}
        atomic_save_json(p, data)
    report = analyze_coherence(root)
    assert not report.ok
    assert any(f.code == "COH-SOT-001" for f in report.findings)


def test_coherence_blocks_stale_confirmed_steering(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    p = root / ".sdd" / "steering" / "security.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nCambio sin reconfirmar.\n", encoding="utf-8")
    report = analyze_coherence(root)
    assert any(f.code == "COH-STG-STALE" for f in report.blocking)


def test_coherence_blocks_invalidated_assumption_still_referenced(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    asm = add_assumption(root, "Moodle IDs never change")
    update_assumption(root, asm["id"], "invalidated", evidence="provider docs")
    sp = root / ".sdd" / "specs" / "auth"
    sp.mkdir(parents=True)
    (sp / "discovery.md").write_text(f"Depends on {asm['id']}\n", encoding="utf-8")
    atomic_save_json(sp / "spec.json", new_state("auth"))
    report = analyze_coherence(root, "auth")
    assert any(f.code == "COH-ASM-INVALID" for f in report.blocking)


def test_open_high_risk_is_project_coherence_blocker(tmp_path):
    root = make_v3_project(tmp_path)
    confirm_valid_steering(root)
    add_risk(root, "Privilege escalation", "high")
    report = analyze_coherence(root)
    assert not report.ok
    assert any(f.code == "COH-RISK-OPEN" for f in report.blocking)


def test_impact_analysis_finds_cross_artifact_references(tmp_path):
    root = make_v3_project(tmp_path)
    d = root / ".sdd" / "decisions"
    d.mkdir(parents=True)
    (d / "ADR-001-test.md").write_text("# ADR-001\nMoodle\n", encoding="utf-8")
    sp = root / ".sdd" / "specs" / "auth"
    sp.mkdir(parents=True)
    (sp / "design.md").write_text("Uses Moodle and ADR-001\n", encoding="utf-8")
    report = impact_analysis(root, "Moodle")
    assert report["reference_count"] >= 2
    assert report["references"]["decisions"]
    assert report["references"]["specs"]


def test_release_readiness_blocks_unconfirmed_steering(tmp_path):
    root = make_v3_project(tmp_path, profile="standard")
    write_valid_steering(root)
    validate_steering(root)
    readiness = release_readiness(root)
    assert not readiness.ok
    assert not dict((n, ok) for n, ok, _ in readiness.checks)["Steering confirmado/current"]


def test_release_readiness_blocks_high_risk(tmp_path):
    root = make_v3_project(tmp_path, profile="standard")
    confirm_valid_steering(root)
    add_risk(root, "Unsafe role escalation", "high")
    readiness = release_readiness(root)
    assert not readiness.ok
    assert not dict((n, ok) for n, ok, _ in readiness.checks)["Riesgos critical/high resueltos"]


def test_release_can_be_created_after_readiness_passes(tmp_path):
    root = make_v3_project(tmp_path, profile="standard")
    baseline = confirm_valid_steering(root)
    readiness = release_readiness(root)
    assert readiness.ok
    p = create_release(root, "3.0.0-test", readiness)
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["status"] == "ready-for-deployment"
    assert data["steering_baseline"] == baseline["id"]


def test_waiver_requires_future_expiry(tmp_path):
    root = make_v3_project(tmp_path)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError):
        add_waiver(root, "review", "emergency", yesterday, approved_by="human")


def test_expired_waiver_is_detected_on_read(tmp_path):
    root = make_v3_project(tmp_path)
    path = root / ".sdd" / "waivers" / "registry.json"
    atomic_save_json(path, {"schema": 1, "items": [{"id": "WAIVER-001", "control": "review", "status": "active", "expires": "2000-01-01"}]})
    assert list_waivers(root)[0]["status"] == "expired"


def test_project_summary_separates_domain_and_profile(tmp_path):
    root = make_v3_project(tmp_path, profile="production", domain="education")
    summary = project_summary(root)
    assert summary["profile"] == "production"
    assert summary["domains"] == ["education"]


def test_no_argument_cli_dispatches_to_project_status(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    cli.main(["init", "--profile", "standard", "--domain", "education"])
    capsys.readouterr()
    cli.main([])
    out = capsys.readouterr().out
    assert "SDD-CLI 3.0.0" in out
    assert "SIGUIENTE" in out


def test_init_rejects_discarded_regulated_profile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["init", "--profile", "regulated"])


def test_status_json_is_refreshed_after_legacy_compatible_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cli.main(["init", "--profile", "standard"])
    status = tmp_path / ".sdd" / "status.json"
    assert status.exists()
    before = status.stat().st_mtime_ns
    cli.main(["steering", "sync"])
    assert status.exists()
    assert status.stat().st_mtime_ns >= before


def test_opencode_adapter_rejects_invalid_json_and_non_object():
    import pytest
    from sdd.adapters.opencode import merge_opencode_config
    with pytest.raises(ValueError):
        merge_opencode_config("{")
    with pytest.raises(ValueError):
        merge_opencode_config("[]")


def test_ui_native_ansi_fallback(monkeypatch, capsys):
    import sdd.ui as ui_mod
    monkeypatch.setattr(ui_mod, "Console", None)
    monkeypatch.setattr(ui_mod.sys.stdout, "isatty", lambda: True)
    ui = ui_mod.UI(no_color=False)
    assert ui.ansi is True
    ui.heading("ENCABEZADO")
    ui.text("ok", style="success")
    ui.kv("Clave", "Valor", style="warning")
    ui.status("archivo.md", "blocked")
    ui.issue("critical", "problema")
    out = capsys.readouterr().out
    assert "\x1b[" in out
    assert "ENCABEZADO" in out
    assert "BLOQUEADO" in out
