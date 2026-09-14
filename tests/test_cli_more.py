from types import SimpleNamespace
import json

import pytest

from sdd import cli
from sdd.core import load_state
from .conftest import VALID_DESIGN, VALID_REQUIREMENTS, complete_tasks, make_spec


def a(**kw): return SimpleNamespace(**kw)


def test_init_and_steering_init(project, capsys):
    # fixture already has .sdd, but init is intentionally idempotent
    cli.cmd_init(a(with_hooks=False))
    cli.cmd_steering_init(a())
    assert (project / "AGENTS.md").exists()
    assert (project / ".sdd" / "steering" / "tech.md").exists()
    assert "SDD inicializado" in capsys.readouterr().out


def test_spec_list_status_and_task_list(project, capsys):
    make_spec(project, req_approved=True, design_approved=True)
    cli.cmd_spec_list(a(archived=False))
    cli.cmd_spec_status(a(name="demo"))
    cli.cmd_task_list(a(name="demo"))
    out = capsys.readouterr().out
    assert "demo" in out and "tasks:" in out and "Slice:" in out


def test_task_undo_invalidates_verification(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    # close a leaf then undo it
    cli.cmd_task_done(a(name="demo", id="1.1"))
    cli.cmd_task_undo(a(name="demo", id="1.1"))
    assert load_state(spec)["phase"] == "implementation"


def test_verify_with_cli_gate_argument(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    complete_tasks(spec / "tasks.md")
    cli.cmd_spec_verify(a(name="demo", command=None, gate=["Smoke=python -c \"print('smoke')\""], require_clean=False))
    assert load_state(spec)["phase"] == "verified"


def test_extra_gate_parser_rejects_bad_format():
    with pytest.raises(SystemExit):
        cli._parse_extra_gates(["bad"])


def test_delete_yes(project):
    make_spec(project)
    cli.cmd_spec_delete(a(name="demo", yes=True))
    assert not (project / ".sdd" / "specs" / "demo").exists()


def test_list_archived_empty(project, capsys):
    cli.cmd_spec_list(a(archived=True))
    assert "No hay specs archivados" in capsys.readouterr().out


def test_hooks_test_selftest(project, capsys):
    make_spec(project)
    cli.cmd_hooks_test(a(name="demo"))
    assert "PASS" in capsys.readouterr().out


def test_status_all(project, capsys):
    make_spec(project)
    cli.cmd_spec_status(a(name=None))
    assert "phase:" in capsys.readouterr().out
