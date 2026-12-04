from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SDD_DIR_NAME = ".sdd"
STEERING_DIR = "steering"
SPECS_DIR = "specs"
STATE_FILE = "spec.json"
SCHEMA_VERSION = 3

PHASES = ("discovery", "bugfix", "quick", "requirements", "design", "tasks", "implementation", "verified", "done")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(name: str) -> str:
    import re
    s = name.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "spec"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_project_root(start: Path | None = None, create_ok: bool = False) -> Path:
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / SDD_DIR_NAME).is_dir():
            return candidate
    if create_ok:
        return cur
    raise FileNotFoundError(
        f"No se encontro '{SDD_DIR_NAME}/'. Ejecuta `sdd init` en la raiz del proyecto."
    )


def sdd_path(root: Path, *parts: str) -> Path:
    return root / SDD_DIR_NAME / Path(*parts)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def atomic_save_json(path: Path, data: dict) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def new_state(name: str, *, kind: str = "feature", workflow: str = "requirements-first",
              start_phase: str = "requirements", research_policy: str = "recommended", review_policy: str = "recommended", intelligence_policy: str = "recommended") -> dict:
    now = now_iso()
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "kind": kind,
        "workflow": workflow,
        "research_policy": research_policy,
        "review_policy": review_policy,
        "intelligence_policy": intelligence_policy,
        "created_at": now,
        "updated_at": now,
        "phase": start_phase,
        "steering_baseline": None,
        "task_runtime": {"active": None, "checks": {}},
        "regression": {"baseline_id": None, "status": "never", "last_check_at": None},
        "intelligence": {"readiness": "unknown", "last_analysis_at": None, "score": None},
        "approvals": {
            "requirements": {"approved": False, "approved_at": None, "hash": None},
            "design": {"approved": False, "approved_at": None, "hash": None},
            "bugfix": {"approved": False, "approved_at": None, "hash": None},
            "quick": {"approved": False, "approved_at": None, "hash": None},
        },
        "verification": {
            "status": "never",
            "verified_at": None,
            "artifact_hashes": {},
            "code_fingerprint": None,
            "dependency_fingerprint": None,
            "git_commit": None,
            "git_dirty": None,
            "quality_gates": [],
        },
    }


def migrate_state(data: dict, name: str | None = None) -> dict:
    """Upgrade legacy state while preserving approvals and verification evidence."""
    n = name or str(data.get("name") or "spec")
    if data.get("schema_version") == SCHEMA_VERSION and "approvals" in data:
        state = data
        state.setdefault("kind", "feature")
        state.setdefault("workflow", "requirements-first")
        state.setdefault("research_policy", "recommended")
        state.setdefault("review_policy", "recommended")
        state.setdefault("intelligence_policy", "recommended")
        state.setdefault("intelligence", {"readiness": "unknown", "last_analysis_at": None, "score": None})
        state.setdefault("steering_baseline", None)
        state.setdefault("task_runtime", {"active": None, "checks": {}})
        state.setdefault("regression", {"baseline_id": None, "status": "never", "last_check_at": None})
        for key in ("requirements", "design", "bugfix", "quick"):
            state.setdefault("approvals", {}).setdefault(key, {"approved": False, "approved_at": None, "hash": None})
        state.setdefault("verification", {}).setdefault("dependency_fingerprint", None)
        return state
    state = new_state(n, start_phase=str(data.get("phase") or "requirements"))
    state["created_at"] = data.get("created_at") or state["created_at"]
    phase = data.get("phase")
    if phase in PHASES:
        state["phase"] = phase
    approvals = data.get("approvals", {}) if isinstance(data.get("approvals"), dict) else {}
    for key in ("requirements", "design"):
        if key in approvals and isinstance(approvals[key], dict):
            state["approvals"][key] = approvals[key]
    req_ok = bool(data.get("requirements_approved", False))
    des_ok = bool(data.get("design_approved", False))
    if req_ok and not state["approvals"]["requirements"].get("approved"):
        state["approvals"]["requirements"] = {"approved": True, "approved_at": None, "hash": data.get("requirements_hash")}
    if des_ok and not state["approvals"]["design"].get("approved"):
        state["approvals"]["design"] = {"approved": True, "approved_at": None, "hash": data.get("design_hash")}
    oldv = data.get("verification", {}) if isinstance(data.get("verification"), dict) else {}
    if oldv:
        state["verification"].update(oldv)
    if data.get("verified"):
        state["phase"] = "verified"
        state["verification"].update({
            "status": "passed",
            "verified_at": data.get("verified_at"),
            "artifact_hashes": {"tasks": data.get("verify_hash")},
        })
    return state


def load_state(spec_dir: Path, persist_migration: bool = True) -> dict:
    path = spec_dir / STATE_FILE
    data = load_json(path)
    if data is None:
        raise ValueError(f"Estado invalido o ausente: {path}")
    migrated = migrate_state(data, spec_dir.name)
    if persist_migration and migrated != data:
        atomic_save_json(path, migrated)
    return migrated


def save_state(spec_dir: Path, state: dict) -> None:
    state["updated_at"] = now_iso()
    atomic_save_json(spec_dir / STATE_FILE, state)


@contextmanager
def spec_lock(spec_dir: Path, timeout_seconds: float = 5.0) -> Iterator[None]:
    """Small cross-platform lock for state/task mutations."""
    lock = spec_dir / ".sdd.lock"
    deadline = time.monotonic() + timeout_seconds
    fd: int | None = None
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"pid={os.getpid()} at={now_iso()}\n".encode())
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
                if age > 60:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Spec ocupado por otra operacion: {spec_dir.name}")
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        lock.unlink(missing_ok=True)


def artifact_hashes(spec_dir: Path) -> dict[str, str | None]:
    names = ["discovery.md", "research.md", "bugfix.md", "requirements.md", "design.md", "tasks.md", "properties.md", "contracts.md"]
    out: dict[str, str | None] = {}
    for name in names:
        p = spec_dir / name
        if p.exists():
            out[name] = sha256_file(p)
    return out


def approval_is_current(spec_dir: Path, state: dict, phase: str) -> bool:
    approval = state.get("approvals", {}).get(phase, {})
    if not approval.get("approved"):
        return False
    current = sha256_file(spec_dir / f"{phase}.md")
    return bool(current and approval.get("hash") == current)


def invalidate_verification(state: dict, reason: str = "changed") -> None:
    verification = state.setdefault("verification", {})
    if verification.get("status") == "passed":
        verification["status"] = "stale"
        verification["stale_reason"] = reason
    if state.get("phase") == "verified":
        state["phase"] = "implementation"


def git_info(root: Path) -> tuple[str | None, bool | None]:
    try:
        inside = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"], cwd=root,
            capture_output=True, text=True, check=False,
        )
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None, None
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root,
            capture_output=True, text=True, check=False,
        )
        status = subprocess.run(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"], cwd=root,
            capture_output=True, text=True, check=False,
        )
        return (commit.stdout.strip() if commit.returncode == 0 else None, bool(status.stdout.strip()))
    except OSError:
        return None, None


def _git_fingerprint(root: Path) -> str | None:
    try:
        inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root,
                                capture_output=True, text=True, check=False)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                                capture_output=True, check=False).stdout
        # Code fingerprint excludes generated/runtime `.sdd` state. Authoritative
        # steering/decisions/integrations are hashed explicitly below so they still
        # invalidate code verification when engineering rules/contracts change.
        diff = subprocess.run([
            "git", "diff", "--binary", "HEAD", "--", ".",
            ":(exclude).sdd",
        ], cwd=root, capture_output=True, check=False).stdout
        untracked = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"], cwd=root,
            capture_output=True, text=True, check=False,
        ).stdout.splitlines()
        h = hashlib.sha256(commit + b"\0" + diff)
        for rel in sorted(untracked):
            p = root / rel
            if not p.is_file() or rel.startswith(".sdd/"):
                continue
            h.update(rel.encode("utf-8", errors="replace") + b"\0")
            try:
                h.update(p.read_bytes())
            except OSError:
                pass
        for sub in ("steering", "decisions", "integrations"):
            d = root / ".sdd" / sub
            if not d.exists():
                continue
            for p in sorted(x for x in d.rglob("*") if x.is_file()):
                rel = p.relative_to(root).as_posix()
                h.update(rel.encode("utf-8") + b"\0")
                try:
                    h.update(p.read_bytes())
                except OSError:
                    pass
        return h.hexdigest()
    except OSError:
        return None


def _walk_fingerprint(root: Path) -> str:
    excludes = {".git", ".sdd", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if not p.is_file() or any(part in excludes for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        h.update(rel.encode("utf-8") + b"\0")
        try:
            with p.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
        except OSError:
            continue
    return h.hexdigest()


def code_fingerprint(root: Path) -> str:
    return _git_fingerprint(root) or _walk_fingerprint(root)


def verification_is_current(root: Path, spec_dir: Path, state: dict, check_code: bool = True) -> tuple[bool, list[str]]:
    v = state.get("verification", {})
    if v.get("status") != "passed":
        return False, [f"verification.status={v.get('status', 'never')}"]
    reasons: list[str] = []
    current_artifacts = artifact_hashes(spec_dir)
    recorded = v.get("artifact_hashes", {})
    for key, value in current_artifacts.items():
        if recorded.get(key) != value:
            reasons.append(f"{key} cambio desde la verificacion")
    if check_code and v.get("code_fingerprint") and code_fingerprint(root) != v.get("code_fingerprint"):
        reasons.append("el codigo/working tree cambio desde la verificacion")
    return not reasons, reasons
