from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .core import approval_is_current, find_project_root, load_state
from .parsers import parse_tasks

SPEC_FILE_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_.-])\.sdd[/\\]specs[/\\]([A-Za-z0-9_-]+)[/\\]((?:discovery|bugfix|requirements|design|tasks|properties|contracts)\.md|spec\.json)(?=$|[^A-Za-z0-9_.-])",
    re.IGNORECASE,
)
MANAGED_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_.-])(?:\.codex[/\\]hooks\.json|\.sdd[/\\](?:bin|internal)[/\\]|"
    r"\.sdd[/\\]specs[/\\][A-Za-z0-9_-]+[/\\](?:analysis|reviews)[/\\][^\s]+\.md)",
    re.IGNORECASE,
)
APPROVAL_CMD_RE = re.compile(r"\bsdd(?:\.exe)?\s+spec\s+approve\s+(?:requirements|design|bugfix|quick)\b", re.IGNORECASE)

READ_WORDS = re.compile(r"^\s*(?:cat|type|more|less|head|tail|grep|rg|findstr|Get-Content|gc)\b", re.IGNORECASE)
WRITE_WORDS = re.compile(
    r"(?:>>?|\btee\b|\bsed\s+-i\b|\bperl\s+-pi\b|\bcp\b|\bmv\b|\brm\b|\bdel\b|\bcopy\b|\bmove\b|"
    r"\bSet-Content\b|\bAdd-Content\b|\bOut-File\b|\bRemove-Item\b|\bCopy-Item\b|\bMove-Item\b|"
    r"open\s*\([^)]*['\"](?:w|a|x)|write_text\s*\(|write_bytes\s*\()",
    re.IGNORECASE,
)


def _payload() -> tuple[dict, str]:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        data = {}
    return (data if isinstance(data, dict) else {}), raw


def _root(data: dict) -> Path | None:
    candidates = []
    cwd = data.get("cwd")
    if isinstance(cwd, str):
        candidates.append(Path(cwd))
    candidates.append(Path.cwd())
    for c in candidates:
        try:
            return find_project_root(c)
        except FileNotFoundError:
            continue
    return None


def _tool_input(data: dict) -> tuple[str, str]:
    tool = str(data.get("tool_name") or "")
    ti = data.get("tool_input")
    if isinstance(ti, dict):
        command = ti.get("command")
        if isinstance(command, str):
            return tool, command
        return tool, json.dumps(ti, ensure_ascii=False)
    return tool, json.dumps(ti, ensure_ascii=False) if ti is not None else ""


def _deny(reason: str) -> int:
    # Exit code 2 is an officially supported blocking shape for PreToolUse.
    print(reason, file=sys.stderr)
    return 2


def guard_main() -> int:
    data, raw = _payload()
    root = _root(data)
    if root is None:
        return 0
    tool, arg_text = _tool_input(data)
    haystack = raw + "\n" + arg_text

    if tool.lower() in {"bash", "powershell"} or "shell" in tool.lower() or "exec" in tool.lower():
        command = arg_text
        if APPROVAL_CMD_RE.search(command):
            return _deny("SDD: un agente no puede autoaprobar gates SDD (requirements/design/bugfix/quick). La aprobacion debe ejecutarla el humano.")
        # `sdd task done/undo` and verification are managed mutations and are allowed.
        if re.search(r"\bsdd(?:\.exe)?\s+(?:task\s+(?:done|undo|plan|affected)|spec\s+(?:validate|verify|status|start|readiness|analyze|advance|dod|size)|intelligence\s+prompt|drift)\b", command, re.IGNORECASE):
            return 0
        # A clearly read-only shell command is safe even if it names managed files.
        if READ_WORDS.search(command) and not WRITE_WORDS.search(command):
            return 0
        is_write = bool(WRITE_WORDS.search(command))
        if MANAGED_RE.search(command) and is_write:
            return _deny("SDD: archivo de integridad administrado por sdd-cli; no lo modifiques directamente.")
        m = SPEC_FILE_RE.search(command)
        if not m or not is_write:
            return 0
    else:
        # apply_patch/Edit/Write/unknown local write tool: path presence is enough.
        if MANAGED_RE.search(haystack):
            return _deny("SDD: archivo de integridad administrado por sdd-cli; no lo modifiques directamente.")
        m = SPEC_FILE_RE.search(haystack)
        if not m:
            return 0

    name, artifact = m.group(1), m.group(2).lower()
    if artifact.endswith(".md"):
        artifact = artifact[:-3]
    spec_dir = root / ".sdd" / "specs" / name
    if not spec_dir.is_dir():
        return 0
    try:
        state = load_state(spec_dir, persist_migration=False)
    except ValueError:
        return _deny(f"SDD: estado invalido para spec '{name}'. Ejecuta `sdd doctor`.")

    if artifact == "spec.json":
        return _deny("SDD: spec.json es estado administrado; usa comandos `sdd` en vez de editarlo.")
    if artifact == "discovery":
        return 0
    workflow = state.get("workflow", "requirements-first")
    kind = state.get("kind", "feature")
    phase = state.get("phase")
    target = spec_dir / f"{artifact}.md"
    locked = target.exists() and "<!-- SDD:LOCKED -->" in target.read_text(encoding="utf-8", errors="ignore")
    if locked:
        return _deny(f"SDD: {artifact}.md sigue bloqueado para phase={phase}. Usa la transicion CLI correspondiente.")
    if artifact == "bugfix":
        if kind != "bugfix" or phase == "discovery":
            return _deny(f"SDD: bugfix.md no esta habilitado para '{name}'.")
        return 0
    if artifact == "requirements":
        if kind == "bugfix":
            return _deny("SDD: Bugfix Specs no usan requirements.md.")
        return 0
    if artifact == "design":
        if kind == "bugfix":
            if not approval_is_current(spec_dir, state, "bugfix"):
                return _deny(f"SDD: design.md bloqueado. Bugfix analysis de '{name}' no esta aprobado/current.")
        elif workflow == "design-first" and phase in {"design", "requirements"}:
            return 0
        elif workflow == "quick" and phase == "quick":
            return 0
        elif not approval_is_current(spec_dir, state, "requirements"):
            return _deny(f"SDD: design.md bloqueado. Requirements de '{name}' no estan aprobados o cambiaron desde la aprobacion.")
        return 0
    if artifact == "tasks":
        if workflow == "quick" and phase == "quick":
            return 0
        if not approval_is_current(spec_dir, state, "design"):
            return _deny(f"SDD: tasks.md bloqueado. Design de '{name}' no esta aprobado o cambio desde la aprobacion.")
        return 0
    if artifact in {"properties", "contracts"}:
        if workflow == "quick" and phase in {"quick", "tasks", "implementation"}:
            return 0
        if not approval_is_current(spec_dir, state, "design"):
            return _deny(f"SDD: {artifact}.md requiere design aprobado/current.")
    return 0


def session_start_main() -> int:
    data, _ = _payload()
    root = _root(data)
    if root is None:
        return 0
    specs = root / ".sdd" / "specs"
    lines = []
    if specs.is_dir():
        for spec_dir in sorted(p for p in specs.iterdir() if p.is_dir() and p.name != "_archived"):
            try:
                st = load_state(spec_dir, persist_migration=False)
            except ValueError:
                continue
            if st.get("phase") != "verified":
                lines.append(f"- {spec_dir.name}: phase={st.get('phase')}")
    if lines:
        print("SDD specs abiertos:\n" + "\n".join(lines) + "\nRespeta approvals humanos y trabaja por slices verticales.")
    return 0


def post_tool_main() -> int:
    data, raw = _payload()
    root = _root(data)
    if root is None:
        return 0
    m = SPEC_FILE_RE.search(raw)
    if not m or m.group(2).lower() != "tasks.md":
        return 0
    spec_dir = root / ".sdd" / "specs" / m.group(1)
    path = spec_dir / "tasks.md"
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8")
    if "<!-- SDD:LOCKED -->" in text:
        return 0
    tasks = parse_tasks(text)
    if tasks:
        print("SDD tasks: " + ", ".join(f"{t.id}={'done' if t.mark == 'x' else 'open'}" for t in tasks[:30]))
    return 0
