from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from sdd import cli
from sdd.core import atomic_save_json, new_state
from tests.test_v3_features import VALID_STEERING


def run(*argv: str):
    cli.main(list(argv))


def setup_project(tmp_path: Path, monkeypatch, *, profile: str = "standard") -> Path:
    monkeypatch.chdir(tmp_path)
    run("init", "--profile", profile, "--domain", "education")
    return tmp_path


def write_and_confirm_steering(root: Path):
    for name, text in VALID_STEERING.items():
        (root / ".sdd/steering" / name).write_text(text, encoding="utf-8")
    run("steering", "analyze", "all")
    run("steering", "validate", "all")
    run("steering", "diff")
    run("steering", "confirm", "--human-ack")


def test_cli_project_and_steering_commands(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    run("project", "show")
    run("project", "health")
    run("project", "domain", "add", "government")
    run("project", "domain", "list")
    run("project", "domain", "remove", "government")
    run("project", "profile", "production")
    run("project", "profile", "standard")
    write_and_confirm_steering(root)
    run("steering", "status")
    run("steering", "refine", "security", "--focus", "authorization")
    run("status")
    out = capsys.readouterr().out
    assert "STEERING" in out
    assert "Profile" in out
    assert "Refinamiento de Steering" in out


def test_cli_config_explain_and_intelligence_status(tmp_path, monkeypatch, capsys):
    setup_project(tmp_path, monkeypatch)
    run("config", "show")
    run("config", "set", "ui.language", "es")
    run("config", "set", "ui.color", "auto")
    run("explain", "profile")
    run("explain", "regression")
    run("intelligence", "project-status")
    out = capsys.readouterr().out
    assert "CONFIGURACIÓN" in out
    assert "Profile define" in out
    assert "PROJECT INTELLIGENCE" in out


def test_cli_decision_lifecycle(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    run("decision", "new", "Moodle SSO")
    adr = next((root / ".sdd/decisions").glob("ADR-001-*.md"))
    adr.write_text("""# ADR-001: Moodle SSO\n\n- Status: proposed\n- Date: 2026-09-15\n- Supersedes: none\n- Superseded by: none\n\n## Context\nSe requiere SSO institucional.\n## Problem\nEvitar credenciales duplicadas.\n## Alternatives\n### A. OIDC\n- Beneficios: estándar.\n- Costos/Riesgos: configuración.\n### B. Login separado\n- Beneficios: simple.\n- Costos/Riesgos: peor UX.\n## Decision\nUsar OIDC.\n## Consequences\nSe requiere operación de identidad.\n## Evidence / Sources\nOFFICIAL https://moodle.org/\n## Related\nSpecs: auth\n""", encoding="utf-8")
    run("decision", "analyze", "ADR-001")
    run("decision", "accept", "ADR-001", "--human-ack")
    run("decision", "show", "ADR-001")
    run("decision", "list")
    run("decision", "new", "Central IdP")
    run("decision", "supersede", "ADR-001", "ADR-002", "--human-ack")
    run("coherence")
    out = capsys.readouterr().out
    assert "ADR-001 ACCEPTED" in out
    assert "SUPERSEDED" in out


def test_cli_risk_assumption_debt_and_waiver(tmp_path, monkeypatch, capsys):
    setup_project(tmp_path, monkeypatch)
    run("risk", "add", "Privilege escalation", "--severity", "high", "--mitigation", "protected permissions", "--owner", "platform")
    run("risk", "show", "RISK-001")
    run("risk", "analyze", "RISK-001")
    run("risk", "update", "RISK-001", "mitigated", "--reason", "tests pass")
    run("risk", "list")
    run("assumption", "add", "Teacher IDs are stable")
    run("assumption", "update", "ASM-001", "validated", "--evidence", "institutional roster")
    run("assumption", "list")
    run("debt", "add", "Temporary mapping", "--severity", "medium", "--target", "v3.1", "--reason", "migration")
    expires = (date.today() + timedelta(days=10)).isoformat()
    run("waiver", "add", "independent-review", "--reason", "emergency hotfix", "--expires", expires, "--approved-by", "human", "--human-ack")
    run("waiver", "list")
    out = capsys.readouterr().out
    assert "RISK-001" in out
    assert "ASM-001" in out
    assert "DEBT-001" in out
    assert "WAIVER-001" in out


def test_cli_integration_analysis_and_validation(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    run("integration", "add", "Moodle", "--purpose", "LMS", "--auth", "OIDC")
    run("integration", "analyze", "INT-001")
    p = next((root / ".sdd/integrations").glob("INT-001-*.json"))
    data = json.loads(p.read_text(encoding="utf-8"))
    data.update({"owner": "institution"})
    data["source_of_truth"] = {"courses": "Moodle"}
    data["failure_policy"] = {"timeout": 5, "retries": 2, "degraded_behavior": "portal remains available"}
    data["documentation"] = {"official": "https://moodle.org/", "verified_at": "2026-09-15"}
    atomic_save_json(p, data)
    run("integration", "validate", "Moodle")
    run("integration", "show", "Moodle")
    run("integration", "list")
    out = capsys.readouterr().out
    assert "ANÁLISIS DE INTEGRACIÓN" in out
    assert "INTEGRACIÓN" in out
    assert "PASS" in out


def test_cli_coherence_impact_related_why_and_context(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    write_and_confirm_steering(root)
    sp = root / ".sdd/specs/auth"
    sp.mkdir(parents=True)
    (sp / "discovery.md").write_text("Moodle ADR-001\n", encoding="utf-8")
    st = new_state("auth")
    st["steering_baseline"] = json.loads((root / ".sdd/project.json").read_text(encoding="utf-8"))["steering"]["baseline"]["id"]
    atomic_save_json(sp / "spec.json", st)
    run("coherence", "--spec", "auth")
    run("impact", "auth")
    run("related", "auth")
    run("why", "auth")
    run("context", "auth")
    out = capsys.readouterr().out
    assert "ANÁLISIS DE COHERENCIA" in out
    assert "ANÁLISIS DE IMPACTO" in out
    assert "CONTEXT PACK" in out


def test_cli_regression_commands(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    (root / "app.py").write_text("x=1\n", encoding="utf-8")
    run("regression", "baseline", "auth", "--no-gates")
    run("regression", "status", "auth")
    (root / "app.py").write_text("x=2\n", encoding="utf-8")
    run("regression", "check", "auth", "--no-gates")
    out = capsys.readouterr().out
    assert "BASELINE DE REGRESIÓN" in out
    assert "CONTROL DE REGRESIÓN" in out


def test_cli_release_readiness_create_show(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    write_and_confirm_steering(root)
    run("release", "readiness")
    run("release", "create", "3.0.0-test", "--human-ack")
    run("release", "show", "3.0.0-test")
    out = capsys.readouterr().out
    assert "RELEASE READINESS" in out
    assert "RELEASE BASELINE CREADO" in out
    assert "ready-for-deployment" in out


def test_cli_adapter_list_and_status_json(tmp_path, monkeypatch, capsys):
    root = setup_project(tmp_path, monkeypatch)
    run("adapter", "list")
    assert (root / ".sdd/status.json").exists()
    out = capsys.readouterr().out
    assert "ADAPTERS" in out


def test_root_help_is_spanish_and_hides_legacy_aliases():
    from sdd.cli import build_parser
    text = build_parser().format_help()
    assert "uso: sdd" in text
    assert "argumentos posicionales:" in text
    assert "opciones:" in text
    assert "mostrar esta ayuda y salir" in text
    assert "==SUPPRESS==" not in text
    assert ",adr," not in text
