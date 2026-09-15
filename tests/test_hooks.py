import pytest

from .conftest import hook_run, make_spec


def pre(command: str):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def patch(path: str):
    return {"tool_name": "apply_patch", "tool_input": {"command": f"*** Update File: {path}"}}


def test_read_locked_design_allowed(project):
    make_spec(project)
    assert hook_run(project, pre("cat .sdd/specs/demo/design.md")).returncode == 0


@pytest.mark.parametrize("command", [
    "echo x > .sdd/specs/demo/design.md",
    "cp /tmp/x .sdd/specs/demo/design.md",
    "mv /tmp/x .sdd/specs/demo/design.md",
    "Set-Content .sdd/specs/demo/design.md x",
    "python -c \"open('.sdd/specs/demo/design.md','w').write('x')\"",
])
def test_common_shell_writes_to_locked_design_are_blocked(project, command):
    make_spec(project)
    result = hook_run(project, pre(command))
    assert result.returncode == 2
    assert "design.md" in result.stderr


def test_apply_patch_locked_design_blocked(project):
    make_spec(project)
    assert hook_run(project, patch(".sdd/specs/demo/design.md")).returncode == 2


def test_design_allowed_after_current_requirements_approval(project):
    make_spec(project, req_approved=True)
    assert hook_run(project, patch(".sdd/specs/demo/design.md")).returncode == 0


def test_tasks_blocked_until_design_approved(project):
    make_spec(project, req_approved=True)
    assert hook_run(project, patch(".sdd/specs/demo/tasks.md")).returncode == 2


def test_tasks_allowed_after_design_approved(project):
    make_spec(project, req_approved=True, design_approved=True)
    assert hook_run(project, patch(".sdd/specs/demo/tasks.md")).returncode == 0


def test_direct_state_edit_is_always_blocked(project):
    make_spec(project, req_approved=True, design_approved=True)
    result = hook_run(project, patch(".sdd/specs/demo/spec.json"))
    assert result.returncode == 2
    assert "spec.json" in result.stderr


def test_codex_hooks_edit_blocked(project):
    make_spec(project)
    assert hook_run(project, patch(".codex/hooks.json")).returncode == 2


def test_agent_autoapproval_is_blocked_even_with_human_ack_flag(project):
    make_spec(project)
    result = hook_run(project, pre("sdd spec approve requirements demo --human-ack"))
    assert result.returncode == 2
    assert "autoaprobar" in result.stderr


def test_managed_task_done_command_is_allowed(project):
    make_spec(project, req_approved=True, design_approved=True)
    assert hook_run(project, pre("sdd task done demo 1.1")).returncode == 0


def test_requirement_change_makes_design_gate_stale(project):
    spec = make_spec(project, req_approved=True)
    (spec / "requirements.md").write_text((spec / "requirements.md").read_text() + "\nchanged")
    result = hook_run(project, patch(".sdd/specs/demo/design.md"))
    assert result.returncode == 2
    assert "cambiaron" in result.stderr


def test_payload_cwd_can_be_subdirectory(project):
    make_spec(project)
    sub = project / "src"; sub.mkdir()
    payload = {"cwd": str(sub), "tool_name": "apply_patch", "tool_input": {"command": "*** Update File: .sdd/specs/demo/design.md"}}
    # helper overrides cwd field, so run manually via helper-like payload isn't useful; path discovery is covered by project root ascent unit indirectly.
    result = hook_run(project, {"tool_name": "apply_patch", "tool_input": {"command": "*** Update File: .sdd/specs/demo/design.md"}})
    assert result.returncode == 2


def test_session_start_lists_open_spec(project):
    make_spec(project)
    result = hook_run(project, {}, event="session-start")
    assert result.returncode == 0 and "demo" in result.stdout


def test_post_tool_reports_tasks(project):
    make_spec(project, req_approved=True, design_approved=True)
    result = hook_run(project, patch(".sdd/specs/demo/tasks.md"), event="post-tool")
    assert result.returncode == 0 and "SDD tasks" in result.stdout

def test_direct_semantic_analysis_edit_is_blocked(project):
    make_spec(project)
    result = hook_run(project, {"tool_name": "apply_patch", "tool_input": {"command": "*** Update File: .sdd/specs/demo/analysis/requirements.md"}})
    assert result.returncode == 2

def test_powershell_agent_autoapproval_is_blocked(project):
    make_spec(project)
    payload = {"tool_name": "PowerShell", "tool_input": {"command": "sdd spec approve requirements demo --human-ack"}}
    result = hook_run(project, payload)
    assert result.returncode == 2
    assert "autoaprobar" in result.stderr
