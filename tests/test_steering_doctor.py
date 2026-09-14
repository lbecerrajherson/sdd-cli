from types import SimpleNamespace
import json

from sdd import cli
from .conftest import make_spec


def args(**kwargs): return SimpleNamespace(**kwargs)


def test_steering_add_uses_current_kiro_frontmatter(project):
    cli.cmd_steering_add(args(name="TypeScript API", inclusion="fileMatch", pattern="**/*.ts", description=None, force=False))
    text = (project / ".sdd" / "steering" / "typescript-api.md").read_text()
    assert "fileMatchPattern" in text
    assert "pattern:" not in text


def test_auto_steering_supported_and_syncs_as_instruction(project):
    cli.cmd_steering_add(args(name="API Design", inclusion="auto", pattern=None, description="REST endpoint work", force=False))
    cli.cmd_steering_sync(args())
    agents = (project / "AGENTS.md").read_text()
    assert "auto-like" in agents and "REST endpoint work" in agents


def test_hooks_install_preserves_foreign_hooks(project):
    (project / ".codex").mkdir()
    (project / ".codex" / "hooks.json").write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Other", "hooks": [{"type": "command", "command": "echo hi"}]}]}}))
    cli.cmd_hooks_install(args())
    data = json.loads((project / ".codex" / "hooks.json").read_text())
    commands = [h["command"] for groups in data["hooks"].values() for g in groups for h in g["hooks"]]
    assert "echo hi" in commands and "sdd hook guard" in commands


def test_hooks_uninstall_preserves_foreign_hooks(project):
    (project / ".codex").mkdir()
    (project / ".codex" / "hooks.json").write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Other", "hooks": [{"type": "command", "command": "echo hi"}]}]}}))
    cli.cmd_hooks_install(args()); cli.cmd_hooks_uninstall(args())
    data = json.loads((project / ".codex" / "hooks.json").read_text())
    commands = [h["command"] for groups in data["hooks"].values() for g in groups for h in g["hooks"]]
    assert commands == ["echo hi"]


def test_doctor_runs(project, capsys):
    make_spec(project)
    cli.cmd_doctor(args(strict=False))
    assert "Doctor OK" in capsys.readouterr().out
