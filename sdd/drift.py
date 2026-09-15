from __future__ import annotations

import hashlib
from pathlib import Path

from .core import approval_is_current, code_fingerprint, load_state, sha256_file

LOCKFILES = (
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
    "poetry.lock", "uv.lock", "Pipfile.lock", "requirements.txt", "Cargo.lock", "go.sum",
    "gradle.lockfile", "composer.lock",
)


def dependency_fingerprint(root: Path) -> str | None:
    import os
    h = hashlib.sha256(); found = False
    names = set(LOCKFILES)
    skip = {"node_modules", ".venv", "venv", ".git", ".sdd", "dist", "build"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        base = Path(dirpath)
        for fname in sorted(set(filenames) & names):
            p = base / fname
            found = True
            h.update(p.relative_to(root).as_posix().encode() + b"\0")
            try:
                h.update(p.read_bytes())
            except OSError:
                pass
    return h.hexdigest() if found else None


def drift_report(root: Path, spec_dir: Path) -> list[str]:
    st = load_state(spec_dir)
    out: list[str] = []
    for phase in ("requirements", "design"):
        app = st.get("approvals", {}).get(phase, {})
        if app.get("approved") and not approval_is_current(spec_dir, st, phase):
            out.append(f"{phase.upper()}_DRIFT: artifact cambio desde aprobacion")
    v = st.get("verification", {})
    if v.get("status") == "passed":
        if v.get("code_fingerprint") and code_fingerprint(root) != v.get("code_fingerprint"):
            out.append("CODE_DRIFT: codigo/working tree cambio desde verify")
        current_dep = dependency_fingerprint(root)
        if v.get("dependency_fingerprint") != current_dep:
            out.append("DEPENDENCY_DRIFT: lockfiles/dependencias cambiaron desde verify")
        for name, old_hash in v.get("artifact_hashes", {}).items():
            p = spec_dir / (name if name.endswith(".md") else f"{name}.md")
            if sha256_file(p) != old_hash:
                out.append(f"SPEC_DRIFT: {p.name} cambio desde verify")
    return out
