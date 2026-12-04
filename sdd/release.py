from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .coherence import analyze_coherence
from .core import atomic_save_json, git_info, load_state, now_iso, verification_is_current
from .drift import dependency_fingerprint
from .governance import list_risks, list_waivers
from .project import load_project, profile_policy, steering_folder_status
from .quality import quality_gates_from_project, run_gate


@dataclass
class ReleaseReadiness:
    ok: bool
    checks: list[tuple[str, bool, str]] = field(default_factory=list)
    gate_results: list[dict] = field(default_factory=list)


def _active_specs(root: Path) -> list[Path]:
    d = root / ".sdd" / "specs"
    if not d.exists(): return []
    return sorted(p for p in d.iterdir() if p.is_dir() and p.name != "_archived")


def release_readiness(root: Path, *, full: bool = False) -> ReleaseReadiness:
    checks: list[tuple[str, bool, str]] = []
    project = load_project(root)
    checks.append(("Steering confirmado/current", steering_folder_status(root) == "confirmed", steering_folder_status(root)))
    specs = _active_specs(root)
    not_done = []
    for sp in specs:
        try:
            st = load_state(sp)
            if st.get("phase") == "done":
                continue
            current, _ = verification_is_current(root, sp, st, check_code=True)
            if not (st.get("phase") == "verified" and current):
                not_done.append(sp.name)
        except Exception:
            not_done.append(sp.name)
    checks.append(("Specs activas cerradas", not not_done, ", ".join(not_done[:10])))
    coh = analyze_coherence(root)
    checks.append(("Coherencia global", coh.ok, "; ".join(f.message for f in coh.blocking[:3])))
    open_high = [r for r in list_risks(root) if r.get("status") in {"open", "mitigating"} and r.get("severity") in {"critical", "high"}]
    checks.append(("Riesgos critical/high resueltos", not open_high, ", ".join(str(r.get("id")) for r in open_high[:10])))
    expired = [w for w in list_waivers(root) if w.get("status") == "expired"]
    checks.append(("Waivers vigentes", not expired, ", ".join(str(w.get("id")) for w in expired[:10])))
    gates = []
    if full or profile_policy(project).get("release_evidence") == "required":
        for name, command in quality_gates_from_project(root):
            res = run_gate(root, name, command)
            gates.append({"name": name, "command": command, "returncode": res.returncode, "stdout": res.stdout[-4000:], "stderr": res.stderr[-4000:]})
            if not res.passed:
                break
        checks.append(("Quality gates de release", bool(gates) and all(g["returncode"] == 0 for g in gates), "sin gates configurados" if not gates else ""))
    return ReleaseReadiness(all(ok for _, ok, _ in checks), checks, gates)


def create_release(root: Path, version: str, readiness: ReleaseReadiness) -> Path:
    if not readiness.ok:
        raise ValueError("release readiness no está en PASS")
    d = root / ".sdd" / "releases" / version
    if d.exists():
        raise FileExistsError(f"release {version} ya existe")
    d.mkdir(parents=True)
    project = load_project(root)
    commit, dirty = git_info(root)
    specs = []
    for sp in _active_specs(root):
        st = load_state(sp)
        specs.append({"name": sp.name, "phase": st.get("phase"), "verification": st.get("verification", {}).get("status")})
    payload = {
        "schema": 1,
        "version": version,
        "created_at": now_iso(),
        "profile": project.get("profile"),
        "domains": project.get("domains", []),
        "steering_baseline": (project.get("steering", {}).get("baseline") or {}).get("id"),
        "git_commit": commit,
        "git_dirty": dirty,
        "dependency_fingerprint": dependency_fingerprint(root),
        "specs": specs,
        "checks": [{"name": n, "ok": ok, "detail": detail} for n, ok, detail in readiness.checks],
        "quality_gates": readiness.gate_results,
        "status": "ready-for-deployment",
    }
    atomic_save_json(d / "release.json", payload)
    return d / "release.json"
