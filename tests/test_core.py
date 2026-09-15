from pathlib import Path

from sdd.core import (
    approval_is_current, atomic_write_text, code_fingerprint, load_state,
    migrate_state, new_state, sha256_file, slugify,
)
from .conftest import make_spec


def test_slugify():
    assert slugify("  Reserva AIP 2026 ") == "reserva-aip-2026"


def test_atomic_write_text_replaces(tmp_path):
    p = tmp_path / "a.txt"
    atomic_write_text(p, "uno")
    atomic_write_text(p, "dos")
    assert p.read_text() == "dos"
    assert not list(tmp_path.glob("*.tmp"))


def test_migrate_legacy_state():
    old = {"name": "x", "phase": "design", "requirements_approved": True,
           "requirements_hash": "abc", "design_approved": False, "verified": False}
    st = migrate_state(old)
    assert st["schema_version"] == 2
    assert st["approvals"]["requirements"]["approved"] is True
    assert st["approvals"]["requirements"]["hash"] == "abc"


def test_load_state_persists_migration(project):
    spec = project / ".sdd" / "specs" / "x"; spec.mkdir()
    (spec / "spec.json").write_text('{"name":"x","phase":"requirements","requirements_approved":false,"design_approved":false}')
    st = load_state(spec)
    assert st["schema_version"] == 2
    assert '"schema_version": 2' in (spec / "spec.json").read_text()


def test_approval_current_detects_drift(project):
    spec = make_spec(project, req_approved=True)
    st = load_state(spec)
    assert approval_is_current(spec, st, "requirements")
    (spec / "requirements.md").write_text((spec / "requirements.md").read_text() + "\nCambio")
    assert not approval_is_current(spec, st, "requirements")


def test_code_fingerprint_changes(project):
    (project / "src").mkdir(); p = project / "src" / "a.py"; p.write_text("x=1\n")
    a = code_fingerprint(project)
    p.write_text("x=2\n")
    b = code_fingerprint(project)
    assert a != b


def test_code_fingerprint_ignores_generated_sdd_reports_in_git_repo(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "sdd-test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "SDD Test"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("x=1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=tmp_path, check=True)

    before = code_fingerprint(tmp_path)
    reports = tmp_path / ".sdd" / "reports"
    reports.mkdir(parents=True)
    (reports / "demo.html").write_text("<h1>generated</h1>", encoding="utf-8")
    after = code_fingerprint(tmp_path)

    assert after == before


def test_code_fingerprint_still_tracks_steering_in_git_repo(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "sdd-test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "SDD Test"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("x=1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=tmp_path, check=True)

    before = code_fingerprint(tmp_path)
    steering = tmp_path / ".sdd" / "steering"
    steering.mkdir(parents=True)
    (steering / "tech.md").write_text("# Tech\n", encoding="utf-8")
    after = code_fingerprint(tmp_path)

    assert after != before
