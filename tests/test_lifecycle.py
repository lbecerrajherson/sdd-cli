from types import SimpleNamespace

import pytest

from sdd import cli, templates as T
from sdd.core import approval_is_current, load_state, verification_is_current
from .conftest import VALID_DESIGN, VALID_REQUIREMENTS, VALID_TASKS, complete_tasks, make_spec


def args(**kwargs):
    return SimpleNamespace(**kwargs)


def test_new_creates_locked_artifacts(project):
    cli.cmd_spec_new(args(name="Demo Feature"))
    spec = project / ".sdd" / "specs" / "demo-feature"
    assert T.LOCK_MARK in (spec / "design.md").read_text()
    assert T.LOCK_MARK in (spec / "tasks.md").read_text()
    assert load_state(spec)["phase"] == "requirements"


def test_requirements_approval_rejects_template(project):
    cli.cmd_spec_new(args(name="demo"))
    with pytest.raises(SystemExit):
        cli.cmd_spec_approve(args(name="demo", phase="requirements", human_ack=True))


def test_requirements_approval_unlocks_design_and_invalidates_downstream(project):
    spec = make_spec(project)
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS)
    cli.cmd_spec_approve(args(name="demo", phase="requirements", human_ack=True))
    st = load_state(spec)
    assert st["phase"] == "design"
    assert approval_is_current(spec, st, "requirements")
    assert T.LOCK_MARK not in (spec / "design.md").read_text()
    assert T.LOCK_MARK in (spec / "tasks.md").read_text()


def test_design_approval_requires_current_requirements(project):
    spec = make_spec(project, req_approved=True)
    (spec / "requirements.md").write_text(VALID_REQUIREMENTS + "\nDrift")
    with pytest.raises(SystemExit):
        cli.cmd_spec_approve(args(name="demo", phase="design", human_ack=True))


def test_design_approval_unlocks_tasks(project):
    spec = make_spec(project, req_approved=True)
    (spec / "design.md").write_text(VALID_DESIGN)
    cli.cmd_spec_approve(args(name="demo", phase="design", human_ack=True))
    st = load_state(spec)
    assert st["phase"] == "tasks"
    assert approval_is_current(spec, st, "design")
    assert T.LOCK_MARK not in (spec / "tasks.md").read_text()


def test_noninteractive_approval_requires_explicit_human_ack(project, monkeypatch):
    spec = make_spec(project)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit):
        cli.cmd_spec_approve(args(name="demo", phase="requirements", human_ack=False))


def test_strict_validate_passes_valid_full_spec(project, capsys):
    make_spec(project, req_approved=True, design_approved=True)
    cli.cmd_spec_validate(args(name="demo", strict=True))
    assert "Validacion SDD OK" in capsys.readouterr().out


def test_start_requires_current_approvals(project):
    make_spec(project)
    with pytest.raises(SystemExit):
        cli.cmd_spec_start(args(name="demo"))


def test_start_sets_implementation(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    cli.cmd_spec_start(args(name="demo"))
    assert load_state(spec)["phase"] == "implementation"


def test_parent_task_cannot_close_with_open_children(project):
    make_spec(project, req_approved=True, design_approved=True)
    with pytest.raises(SystemExit):
        cli.cmd_task_done(args(name="demo", id="1"))


def test_subtasks_then_parent_can_close(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    for tid in ["1.1", "1.2", "1.3", "1.4", "1"]:
        cli.cmd_task_done(args(name="demo", id=tid))
    marks = {t.id: t.mark for t in cli.parse_tasks((spec / "tasks.md").read_text())}
    assert all(marks[x] == "x" for x in ["1", "1.1", "1.2", "1.3", "1.4"])
    assert load_state(spec)["phase"] == "implementation"


def _tech(project, command="python -c \"print('ok')\""):
    (project / ".sdd" / "steering" / "tech.md").write_text(
        f"---\ninclusion: always\n---\n# Tech\n\n## Quality Gates (Definition of Done)\n- Unit: `{command}`\n"
    )


def test_verify_blocked_with_open_tasks(project):
    make_spec(project, req_approved=True, design_approved=True); _tech(project)
    with pytest.raises(SystemExit):
        cli.cmd_spec_verify(args(name="demo", command=None, gate=None, require_clean=False))


def test_verify_requires_quality_gate(project):
    spec = make_spec(project, req_approved=True, design_approved=True); complete_tasks(spec / "tasks.md")
    with pytest.raises(SystemExit):
        cli.cmd_spec_verify(args(name="demo", command=None, gate=None, require_clean=False))


def test_verify_passes_and_records_evidence(project):
    spec = make_spec(project, req_approved=True, design_approved=True); complete_tasks(spec / "tasks.md"); _tech(project)
    (project / "app.py").write_text("x=1\n")
    cli.cmd_spec_verify(args(name="demo", command=None, gate=None, require_clean=False))
    st = load_state(spec)
    assert st["phase"] == "verified"
    assert st["verification"]["status"] == "passed"
    assert st["verification"]["artifact_hashes"]["tasks"]
    assert st["verification"]["code_fingerprint"]
    current, reasons = verification_is_current(project, spec, st)
    assert current and not reasons


def test_code_change_makes_verification_stale(project):
    spec = make_spec(project, req_approved=True, design_approved=True); complete_tasks(spec / "tasks.md"); _tech(project)
    p = project / "app.py"; p.write_text("x=1\n")
    cli.cmd_spec_verify(args(name="demo", command=None, gate=None, require_clean=False))
    st = load_state(spec); p.write_text("x=2\n")
    current, reasons = verification_is_current(project, spec, st)
    assert not current and any("codigo" in r for r in reasons)


def test_failed_gate_records_failed_status(project):
    spec = make_spec(project, req_approved=True, design_approved=True); complete_tasks(spec / "tasks.md"); _tech(project, "python -c \"raise SystemExit(3)\"")
    with pytest.raises(SystemExit):
        cli.cmd_spec_verify(args(name="demo", command=None, gate=None, require_clean=False))
    assert load_state(spec)["verification"]["status"] == "failed"


def test_archive_requires_current_verification(project):
    make_spec(project, req_approved=True, design_approved=True)
    with pytest.raises(SystemExit):
        cli.cmd_spec_archive(args(name="demo", force=False))


def test_force_archive_and_restore(project):
    make_spec(project, req_approved=True, design_approved=True)
    cli.cmd_spec_archive(args(name="demo", force=True))
    assert (project / ".sdd" / "specs" / "_archived" / "demo").is_dir()
    cli.cmd_spec_restore(args(name="demo"))
    assert (project / ".sdd" / "specs" / "demo").is_dir()
