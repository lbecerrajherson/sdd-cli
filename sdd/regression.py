from __future__ import annotations

import fnmatch
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

from .core import atomic_save_json, load_json, now_iso, sha256_file
from .quality import quality_gates_from_project, run_gate

SKIP_DIRS = {".git", ".sdd", "node_modules", ".venv", "venv", "dist", "build", "coverage", "__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".class"}


@dataclass
class RegressionReport:
    ok: bool
    baseline_id: str | None = None
    changed_files: list[str] = field(default_factory=list)
    gate_results: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _iter_code_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        base = Path(dirpath)
        for filename in filenames:
            p = base / filename
            if p.suffix.lower() in SKIP_SUFFIXES:
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            if rel.startswith(".sdd/"):
                continue
            yield p, rel


def snapshot_files(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p, rel in _iter_code_files(root):
        try:
            h = sha256_file(p)
        except OSError:
            h = None
        if h:
            out[rel] = h
    return out


def snapshot_fingerprint(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for rel, digest in sorted(files.items()):
        h.update(rel.encode("utf-8") + b"\0" + digest.encode("ascii") + b"\0")
    return h.hexdigest()


def changed_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    keys = set(before) | set(after)
    return sorted(k for k in keys if before.get(k) != after.get(k))


def _path(root: Path, spec_name: str) -> Path:
    return root / ".sdd" / "regression" / f"{spec_name}.json"


def create_baseline(root: Path, spec_name: str, *, run_gates: bool = True) -> dict:
    files = snapshot_files(root)
    gates = []
    failed = False
    if run_gates:
        for name, command in quality_gates_from_project(root):
            result = run_gate(root, name, command)
            gates.append({
                "name": name,
                "command": command,
                "returncode": result.returncode,
                "stdout": result.stdout[-4000:],
                "stderr": result.stderr[-4000:],
            })
            if not result.passed:
                failed = True
                break
    existing = load_json(_path(root, spec_name)) or {}
    seq = int(existing.get("sequence", 0)) + 1
    record = {
        "schema": 1,
        "sequence": seq,
        "id": f"REG-{now_iso()[:10]}-{seq:03d}",
        "spec": spec_name,
        "created_at": now_iso(),
        "status": "failed" if failed else "pass",
        "files": files,
        "fingerprint": snapshot_fingerprint(files),
        "quality_gates": gates,
    }
    atomic_save_json(_path(root, spec_name), record)
    return record


def load_baseline(root: Path, spec_name: str) -> dict | None:
    return load_json(_path(root, spec_name))


def _matches_any(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        p = pattern.replace("\\", "/")
        if fnmatch.fnmatch(path, p):
            return True
        static = p.split("*")[0].rstrip("/")
        if static and path.startswith(static + "/"):
            return True
    return False


def check_regression(root: Path, spec_name: str, *, allowed_writes: list[str] | None = None, run_gates: bool = True) -> RegressionReport:
    baseline = load_baseline(root, spec_name)
    if not baseline:
        return RegressionReport(False, errors=["no existe baseline de regresión"])
    after = snapshot_files(root)
    changed = changed_files(baseline.get("files", {}), after)
    errors: list[str] = []
    warnings: list[str] = []
    if allowed_writes is not None:
        undeclared = [p for p in changed if not _matches_any(p, allowed_writes)]
        if undeclared:
            errors.append("writes fuera del scope declarado: " + ", ".join(undeclared[:12]))
    gates: list[dict] = []
    if run_gates:
        for name, command in quality_gates_from_project(root):
            result = run_gate(root, name, command)
            gates.append({
                "name": name,
                "command": command,
                "returncode": result.returncode,
                "stdout": result.stdout[-4000:],
                "stderr": result.stderr[-4000:],
            })
            if not result.passed:
                errors.append(f"quality gate de regresión falló: {name}")
                break
    return RegressionReport(not errors, baseline_id=baseline.get("id"), changed_files=changed, gate_results=gates, errors=errors, warnings=warnings)


def _task_path(root: Path, spec_name: str, task_id: str) -> Path:
    safe = task_id.replace('/', '-').replace('\\', '-')
    return root / ".sdd" / "regression" / f"{spec_name}.task-{safe}.json"


def create_task_snapshot(root: Path, spec_name: str, task_id: str) -> dict:
    files = snapshot_files(root)
    record = {
        "schema": 1,
        "spec": spec_name,
        "task": task_id,
        "created_at": now_iso(),
        "files": files,
        "fingerprint": snapshot_fingerprint(files),
    }
    atomic_save_json(_task_path(root, spec_name, task_id), record)
    return record


def check_task_scope(root: Path, spec_name: str, task_id: str, allowed_writes: list[str]) -> RegressionReport:
    snap = load_json(_task_path(root, spec_name, task_id))
    if not snap:
        return RegressionReport(False, errors=["no existe snapshot de inicio del slice"])
    after = snapshot_files(root)
    changed = changed_files(snap.get("files", {}), after)
    undeclared = [p for p in changed if not _matches_any(p, allowed_writes)]
    errors = ["writes fuera del scope declarado: " + ", ".join(undeclared[:12])] if undeclared else []
    return RegressionReport(not errors, changed_files=changed, errors=errors)
