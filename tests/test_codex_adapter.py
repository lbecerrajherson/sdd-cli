import json
import pytest

from sdd.adapters.codex import desired_hooks, hooks_feature_disabled, merge_hooks_json, remove_hooks_json


def test_desired_hooks_use_portable_sdd_command_and_windows_override():
    data = desired_hooks()
    handlers = [h for groups in data["hooks"].values() for group in groups for h in group["hooks"]]
    assert all(h["command"].startswith("sdd hook ") for h in handlers)
    assert all(h["commandWindows"].startswith("sdd hook ") for h in handlers)


def test_merge_preserves_unrelated_hooks():
    existing = json.dumps({"hooks": {"PreToolUse": [{"matcher": "Other", "hooks": [{"type": "command", "command": "echo hi"}]}]}})
    out, _ = merge_hooks_json(existing)
    data = json.loads(out)
    commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert "echo hi" in commands
    assert "sdd hook guard" in commands


def test_merge_is_effectively_idempotent():
    first, _ = merge_hooks_json("{}")
    second, _ = merge_hooks_json(first)
    assert json.loads(first) == json.loads(second)


def test_invalid_json_raises_instead_of_overwriting_user_config():
    with pytest.raises(ValueError):
        merge_hooks_json("{broken")


def test_remove_only_sdd_entries():
    merged, _ = merge_hooks_json(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Other", "hooks": [{"type": "command", "command": "echo hi"}]}]}}))
    out, changed = remove_hooks_json(merged)
    assert changed
    data = json.loads(out)
    commands = [h["command"] for groups in data.get("hooks", {}).values() for g in groups for h in g["hooks"]]
    assert commands == ["echo hi"]


def test_hooks_feature_disabled():
    assert hooks_feature_disabled("[features]\nhooks = false\n")
    assert not hooks_feature_disabled("[features]\nhooks = true\n")
