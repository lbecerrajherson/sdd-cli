from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

SDD_DESCRIPTION = "SDD workflow guardrails managed by sdd-cli."


def desired_hooks() -> dict:
    return {
        "description": SDD_DESCRIPTION,
        "hooks": {
            "SessionStart": [
                {
                    "matcher": "startup|resume|clear|compact",
                    "hooks": [{
                        "type": "command",
                        "command": "sdd hook session-start",
                        "commandWindows": "sdd hook session-start",
                        "timeout": 5,
                        "statusMessage": "Loading SDD spec status",
                        "additionalContextLimit": 6000,
                    }],
                }
            ],
            "PreToolUse": [
                {
                    "matcher": "Bash|apply_patch|Edit|Write",
                    "hooks": [{
                        "type": "command",
                        "command": "sdd hook guard",
                        "commandWindows": "sdd hook guard",
                        "timeout": 5,
                        "statusMessage": "Checking SDD phase gates",
                    }],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "Bash|apply_patch|Edit|Write",
                    "hooks": [{
                        "type": "command",
                        "command": "sdd hook post-tool",
                        "commandWindows": "sdd hook post-tool",
                        "timeout": 5,
                    }],
                }
            ],
        },
    }


def _is_sdd_handler(handler: dict) -> bool:
    return isinstance(handler, dict) and isinstance(handler.get("command"), str) and handler["command"].startswith("sdd hook ")


def _strip_sdd_entries(data: dict) -> tuple[dict, bool]:
    changed = False
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return data, False
    for event in list(hooks):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        new_groups = []
        for group in groups:
            if not isinstance(group, dict):
                new_groups.append(group)
                continue
            handlers = group.get("hooks")
            if not isinstance(handlers, list):
                new_groups.append(group)
                continue
            kept = [h for h in handlers if not _is_sdd_handler(h)]
            if len(kept) != len(handlers):
                changed = True
            if kept:
                g = dict(group)
                g["hooks"] = kept
                new_groups.append(g)
        if new_groups:
            hooks[event] = new_groups
        else:
            hooks.pop(event, None)
    if not hooks:
        data.pop("hooks", None)
    return data, changed


def merge_hooks_json(existing: str) -> tuple[str, bool]:
    try:
        data = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f".codex/hooks.json no es JSON valido: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(".codex/hooks.json debe contener un objeto JSON")
    data, removed = _strip_sdd_entries(data)
    desired = desired_hooks()
    target_hooks = data.setdefault("hooks", {})
    for event, groups in desired["hooks"].items():
        target_hooks.setdefault(event, []).extend(groups)
    if "description" not in data:
        data["description"] = "Workspace lifecycle hooks."
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n", True


def remove_hooks_json(existing: str) -> tuple[str, bool]:
    try:
        data = json.loads(existing)
    except json.JSONDecodeError as e:
        raise ValueError(f".codex/hooks.json no es JSON valido: {e}") from e
    data, changed = _strip_sdd_entries(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n", changed


def hooks_feature_disabled(config_text: str) -> bool:
    # Lightweight TOML check; sufficient for doctor warning without mutating config.
    in_features = False
    for raw in config_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.startswith("[") and line.endswith("]"):
            in_features = line == "[features]"
            continue
        if in_features and re.match(r"^hooks\s*=\s*false\s*$", line, flags=re.IGNORECASE):
            return True
    return False


def codex_available() -> bool:
    return shutil.which("codex") is not None
