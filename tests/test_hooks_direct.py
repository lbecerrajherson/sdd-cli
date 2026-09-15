import io
import json
import sys

import pytest

from sdd import hooks
from .conftest import make_spec


def call(monkeypatch, payload, func=hooks.guard_main):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    return func()


def payload(project, tool, command):
    return {"cwd": str(project), "tool_name": tool, "tool_input": {"command": command}}


def test_guard_direct_covers_policy_paths(project, monkeypatch, capsys):
    make_spec(project)
    assert call(monkeypatch, payload(project, "Bash", "cat .sdd/specs/demo/design.md")) == 0
    assert call(monkeypatch, payload(project, "Bash", "echo x > .sdd/specs/demo/design.md")) == 2
    err = capsys.readouterr().err
    assert "design.md" in err and "bloqueado" in err
    assert call(monkeypatch, payload(project, "Bash", "sdd spec approve requirements demo --human-ack")) == 2
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .codex/hooks.json")) == 2
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .sdd/specs/demo/spec.json")) == 2
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: src/a.py")) == 0


def test_guard_direct_current_approvals(project, monkeypatch):
    make_spec(project, req_approved=True, design_approved=True)
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .sdd/specs/demo/design.md")) == 0
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .sdd/specs/demo/tasks.md")) == 0
    assert call(monkeypatch, payload(project, "Bash", "sdd task done demo 1.1")) == 0


def test_guard_direct_bad_state_blocks(project, monkeypatch):
    spec = project / ".sdd" / "specs" / "bad"; spec.mkdir()
    (spec / "spec.json").write_text("not-json")
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .sdd/specs/bad/design.md")) == 2


def test_guard_without_project_is_noop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert call(monkeypatch, {"cwd": str(tmp_path), "tool_name": "Bash", "tool_input": {"command": "echo hi"}}) == 0


def test_session_start_and_post_tool_direct(project, monkeypatch, capsys):
    make_spec(project, req_approved=True, design_approved=True)
    assert call(monkeypatch, {"cwd": str(project)}, hooks.session_start_main) == 0
    assert "demo" in capsys.readouterr().out
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: .sdd/specs/demo/tasks.md"), hooks.post_tool_main) == 0
    assert "SDD tasks" in capsys.readouterr().out
    assert call(monkeypatch, payload(project, "apply_patch", "*** Update File: src/a.py"), hooks.post_tool_main) == 0
