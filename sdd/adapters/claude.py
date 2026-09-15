from __future__ import annotations

import json

CLAUDE_BEGIN = "<!-- SDD-CLI:BEGIN -->"
CLAUDE_END = "<!-- SDD-CLI:END -->"


def desired_claude_hooks() -> dict:
    return {
        "PreToolUse": [{
            "matcher": "Edit|Write|Bash|PowerShell",
            "hooks": [{"type": "command", "command": "sdd hook guard", "timeout": 5}],
        }],
        "SessionStart": [{
            "matcher": "startup|resume|clear|compact",
            "hooks": [{"type": "command", "command": "sdd hook session-start", "timeout": 5}],
        }],
        "PostToolUse": [{
            "matcher": "Edit|Write|Bash|PowerShell",
            "hooks": [{"type": "command", "command": "sdd hook post-tool", "timeout": 5}],
        }],
    }


def _is_sdd_handler(handler: dict) -> bool:
    return isinstance(handler, dict) and isinstance(handler.get("command"), str) and handler["command"].startswith("sdd hook ")


def _strip_sdd_hooks(data: dict) -> tuple[dict, bool]:
    changed = False
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return data, False
    for event in list(hooks):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for group in groups:
            if not isinstance(group, dict):
                kept_groups.append(group)
                continue
            handlers = group.get("hooks")
            if not isinstance(handlers, list):
                kept_groups.append(group)
                continue
            kept = [h for h in handlers if not _is_sdd_handler(h)]
            if len(kept) != len(handlers):
                changed = True
            if kept:
                g = dict(group)
                g["hooks"] = kept
                kept_groups.append(g)
        if kept_groups:
            hooks[event] = kept_groups
        else:
            hooks.pop(event, None)
    if not hooks:
        data.pop("hooks", None)
    return data, changed


def merge_claude_settings(existing: str) -> str:
    try:
        data = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f".claude/settings.json no es JSON valido: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(".claude/settings.json debe contener un objeto JSON")
    data, _ = _strip_sdd_hooks(data)
    hooks = data.setdefault("hooks", {})
    for event, groups in desired_claude_hooks().items():
        hooks.setdefault(event, []).extend(groups)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def remove_claude_settings(existing: str) -> tuple[str, bool]:
    try:
        data = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f".claude/settings.json no es JSON valido: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(".claude/settings.json debe contener un objeto JSON")
    data, changed = _strip_sdd_hooks(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n", changed


def claude_settings() -> str:
    """Backwards-compatible helper returning a settings file containing only SDD hooks."""
    return merge_claude_settings("{}")


def claude_policy_block() -> str:
    return f"""{CLAUDE_BEGIN}
# SDD-CLI policy

Read `AGENTS.md` and `.sdd/steering/` before non-trivial changes. Treat `.sdd/` as the source of truth.
Never self-approve SDD gates. For vague work, complete discovery and run `sdd spec readiness` before requirements.
When a material decision depends on current external facts, standards, APIs, security guidance, regulation or industry practice, use `sdd intelligence prompt` and research current primary/official sources before deciding.
{CLAUDE_END}
"""


def merge_claude_md(existing: str) -> str:
    block = claude_policy_block()
    if CLAUDE_BEGIN in existing and CLAUDE_END in existing:
        a = existing.index(CLAUDE_BEGIN)
        b = existing.index(CLAUDE_END) + len(CLAUDE_END)
        return existing[:a] + block.rstrip() + existing[b:]
    if existing.strip():
        return existing.rstrip() + "\n\n" + block
    return block


def remove_claude_md(existing: str) -> tuple[str, bool]:
    if CLAUDE_BEGIN not in existing or CLAUDE_END not in existing:
        return existing, False
    a = existing.index(CLAUDE_BEGIN)
    b = existing.index(CLAUDE_END) + len(CLAUDE_END)
    new = (existing[:a] + existing[b:]).strip()
    return (new + "\n" if new else ""), True


def claude_md() -> str:
    """Backwards-compatible helper for tests/callers."""
    return claude_policy_block()
