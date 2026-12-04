from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .core import atomic_save_json, atomic_write_text, load_json, now_iso, sha256_file
from .ui import aggregate_status

PROJECT_SCHEMA_VERSION = 1
PROJECT_FILE = "project.json"
STEERING_FILES = ("product.md", "tech.md", "structure.md", "security.md", "observability.md")

PROFILE_POLICIES: dict[str, dict] = {
    "prototype": {
        "steering": {
            "product.md": "required",
            "tech.md": "required",
            "structure.md": "recommended",
            "security.md": "recommended",
            "observability.md": "optional",
        },
        "human_approvals": True,
        "independent_review": "optional",
        "intelligence": "recommended",
        "regression": "recommended",
        "release_evidence": "optional",
        "threat_model": "optional",
    },
    "standard": {
        "steering": {name: "required" for name in STEERING_FILES},
        "human_approvals": True,
        "independent_review": "recommended",
        "intelligence": "recommended",
        "regression": "required",
        "release_evidence": "recommended",
        "threat_model": "risk-adaptive",
    },
    "production": {
        "steering": {name: "required" for name in STEERING_FILES},
        "human_approvals": True,
        "independent_review": "required",
        "intelligence": "required",
        "regression": "required",
        "release_evidence": "required",
        "threat_model": "risk-adaptive",
    },
    "high-assurance": {
        "steering": {name: "required" for name in STEERING_FILES},
        "human_approvals": True,
        "independent_review": "required",
        "intelligence": "required",
        "regression": "required",
        "release_evidence": "required",
        "threat_model": "required",
        "dependency_provenance": "required",
        "strong_audit": "required",
    },
}

KNOWN_DOMAINS = {
    "general", "education", "healthcare", "finance", "government", "e-commerce", "custom"
}

STEERING_REQUIRED_SECTIONS: dict[str, list[str]] = {
    "product.md": ["problem", "users", "outcomes", "scope", "out of scope"],
    "tech.md": ["stack", "architecture constraints", "security baseline", "observability baseline", "quality gates"],
    "structure.md": ["directories", "naming conventions", "architectural boundaries", "change policy"],
    "security.md": ["identity", "authentication", "authorization", "data", "secrets"],
    "observability.md": ["logging", "metrics", "audit", "tracing"],
}

PLACEHOLDER_RE = re.compile(r"\[[^\]]+\]|\bTODO\b|\bTBD\b|_Replace|_Explain|_Programming|_Authentication|_Logs|_What|_State", re.I)


@dataclass
class SteeringFileStatus:
    name: str
    status: str
    requirement: str
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class SteeringValidation:
    files: list[SteeringFileStatus] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _project_path(root: Path) -> Path:
    return root / ".sdd" / PROJECT_FILE


def default_project_state(*, profile: str = "standard", domain: str | None = None) -> dict:
    if profile not in PROFILE_POLICIES:
        raise ValueError(f"profile invalido: {profile}")
    now = now_iso()
    domains = [] if not domain or domain == "general" else [domain]
    return {
        "schema_version": PROJECT_SCHEMA_VERSION,
        "created_at": now,
        "updated_at": now,
        "profile": profile,
        "domains": domains,
        "ui": {"language": "es", "color": "auto"},
        "policies": {
            "no_regression": True,
            "ordered_next_steps": True,
            "max_primary_next_steps": 3,
            "agent_autonomy": {
                "implementation_details": "auto",
                "task_adjustments": "propose",
                "design_changes": "human",
                "requirement_changes": "human",
                "steering_changes": "human",
            },
        },
        "steering": {
            "baseline": None,
            "validated": {},
            "history": [],
        },
    }


def load_project(root: Path, *, create_if_missing: bool = False, profile: str = "standard", domain: str | None = None) -> dict:
    path = _project_path(root)
    data = load_json(path)
    if data is None:
        if not create_if_missing:
            # v2 project migration: infer a conservative default without changing steering.
            data = default_project_state(profile=profile, domain=domain)
            save_project(root, data)
            return data
        data = default_project_state(profile=profile, domain=domain)
        save_project(root, data)
    # Tolerant migration for future additions.
    data.setdefault("schema_version", PROJECT_SCHEMA_VERSION)
    data.setdefault("profile", "standard")
    if data["profile"] not in PROFILE_POLICIES:
        data["profile"] = "standard"
    data.setdefault("domains", [])
    data.setdefault("ui", {"language": "es", "color": "auto"})
    data.setdefault("policies", default_project_state()["policies"])
    data.setdefault("steering", {"baseline": None, "validated": {}, "history": []})
    data["steering"].setdefault("baseline", None)
    data["steering"].setdefault("validated", {})
    data["steering"].setdefault("history", [])
    return data


def save_project(root: Path, state: dict) -> None:
    state["updated_at"] = now_iso()
    atomic_save_json(_project_path(root), state)


def profile_policy(project: dict) -> dict:
    return PROFILE_POLICIES.get(project.get("profile", "standard"), PROFILE_POLICIES["standard"])


def steering_requirement(project: dict, filename: str) -> str:
    return profile_policy(project).get("steering", {}).get(filename, "optional")


def _heading_present(text: str, needle: str) -> bool:
    n = needle.lower().strip()
    for line in text.splitlines():
        if line.startswith("## ") and n in line[3:].strip().lower():
            return True
    return False


def _section_body(text: str, needle: str) -> str:
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith("## ") and needle.lower() in line[3:].strip().lower():
            start = i + 1
            break
    if start is None:
        return ""
    out = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out).strip()


def validate_steering_file(root: Path, filename: str, *, record: bool = True) -> SteeringFileStatus:
    project = load_project(root)
    requirement = steering_requirement(project, filename)
    path = root / ".sdd" / "steering" / filename
    if not path.exists():
        status = "not_started" if requirement == "optional" else "invalid"
        result = SteeringFileStatus(filename, status, requirement, problems=["archivo ausente"] if requirement != "optional" else [])
        return result
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    warnings: list[str] = []
    sections = STEERING_REQUIRED_SECTIONS.get(filename, [])
    for section in sections:
        if not _heading_present(text, section):
            # v2 security/observability templates are intentionally lightweight; v3 requires explicit sections.
            problems.append(f"falta sección '{section}'")
            continue
        body = _section_body(text, section)
        if not body or PLACEHOLDER_RE.search(body):
            problems.append(f"sección '{section}' incompleta o con placeholder")
    if PLACEHOLDER_RE.search(text):
        warnings.append("se detectaron placeholders/TODO; revisa contenido")
    status = "invalid" if problems and requirement == "required" else "pending" if problems else "valid"
    result = SteeringFileStatus(filename, status, requirement, problems, warnings)
    if record and not problems:
        project.setdefault("steering", {}).setdefault("validated", {})[filename] = {
            "hash": sha256_file(path),
            "validated_at": now_iso(),
            "status": "valid",
        }
        save_project(root, project)
    return result


def steering_file_state(root: Path, filename: str) -> SteeringFileStatus:
    project = load_project(root)
    requirement = steering_requirement(project, filename)
    path = root / ".sdd" / "steering" / filename
    if not path.exists():
        return SteeringFileStatus(filename, "not_started", requirement)
    current_hash = sha256_file(path)
    baseline = project.get("steering", {}).get("baseline") or {}
    base_hash = (baseline.get("hashes") or {}).get(filename)
    if base_hash:
        if base_hash == current_hash:
            return SteeringFileStatus(filename, "confirmed", requirement)
        return SteeringFileStatus(filename, "stale", requirement, warnings=["cambió desde el baseline confirmado"])
    valid = project.get("steering", {}).get("validated", {}).get(filename, {})
    if valid.get("hash") == current_hash:
        return SteeringFileStatus(filename, "valid", requirement)
    # Exact untouched templates are "not started", not errors/pending work.
    try:
        from . import templates as T
        defaults = {
            "product.md": T.product_md(), "tech.md": T.tech_md(), "structure.md": T.structure_md(),
            "security.md": T.security_md(), "observability.md": T.observability_md(),
        }
        if filename in defaults and path.read_text(encoding="utf-8") == defaults[filename]:
            return SteeringFileStatus(filename, "not_started", requirement)
    except Exception:
        pass
    return SteeringFileStatus(filename, "pending", requirement)


def validate_steering(root: Path, target: str | None = None, *, record: bool = True) -> SteeringValidation:
    project = load_project(root)
    names = [target if target.endswith(".md") else f"{target}.md"] if target and target != "all" else list(STEERING_FILES)
    result = SteeringValidation()
    for name in names:
        sf = validate_steering_file(root, name, record=record)
        result.files.append(sf)
        if sf.problems and sf.requirement == "required":
            result.errors.extend([f"{name}: {x}" for x in sf.problems])
        elif sf.problems:
            result.warnings.extend([f"{name}: {x}" for x in sf.problems])
        result.warnings.extend([f"{name}: {x}" for x in sf.warnings])
    # Cross-steering structural coherence.
    sdir = root / ".sdd" / "steering"
    if (sdir / "security.md").exists() and (sdir / "tech.md").exists():
        security = (sdir / "security.md").read_text(encoding="utf-8").lower()
        tech = (sdir / "tech.md").read_text(encoding="utf-8").lower()
        if "authorization" in security and "client-side only" in tech:
            result.errors.append("tech.md contradice security.md: autorización client-side only")
    return result


def steering_folder_status(root: Path) -> str:
    project = load_project(root)
    statuses = []
    for name in STEERING_FILES:
        sf = steering_file_state(root, name)
        if sf.requirement == "optional" and sf.status == "not_started":
            continue
        statuses.append(sf.status)
    baseline = project.get("steering", {}).get("baseline")
    if baseline and all(s == "confirmed" for s in statuses):
        return "confirmed"
    return aggregate_status(statuses)


def _baseline_snapshot_dir(root: Path, baseline_id: str) -> Path:
    return root / ".sdd" / "baselines" / "steering" / baseline_id


def confirm_steering(root: Path) -> dict:
    validation = validate_steering(root, record=True)
    if not validation.ok:
        raise ValueError("steering no supera validación")
    project = load_project(root)
    required = [n for n in STEERING_FILES if steering_requirement(project, n) == "required"]
    validated = project.get("steering", {}).get("validated", {})
    stale = []
    for name in required:
        path = root / ".sdd" / "steering" / name
        if not path.exists() or validated.get(name, {}).get("hash") != sha256_file(path):
            stale.append(name)
    if stale:
        raise ValueError("archivos required aún no validados/current: " + ", ".join(stale))
    history = project.setdefault("steering", {}).setdefault("history", [])
    seq = len(history) + 1
    baseline_id = f"STG-{now_iso()[:10]}-{seq:03d}"
    hashes = {name: sha256_file(root / ".sdd" / "steering" / name) for name in STEERING_FILES if (root / ".sdd" / "steering" / name).exists()}
    snap = _baseline_snapshot_dir(root, baseline_id)
    snap.mkdir(parents=True, exist_ok=True)
    for name in hashes:
        atomic_write_text(snap / name, (root / ".sdd" / "steering" / name).read_text(encoding="utf-8"))
    record = {"id": baseline_id, "confirmed_at": now_iso(), "hashes": hashes}
    project["steering"]["baseline"] = record
    history.append(record)
    save_project(root, project)
    return record


def steering_diff(root: Path) -> dict[str, str]:
    project = load_project(root)
    baseline = project.get("steering", {}).get("baseline")
    if not baseline:
        return {name: "SIN BASELINE" for name in STEERING_FILES if (root / ".sdd" / "steering" / name).exists()}
    snap = _baseline_snapshot_dir(root, baseline["id"])
    out: dict[str, str] = {}
    for name in STEERING_FILES:
        cur = root / ".sdd" / "steering" / name
        old = snap / name
        if not cur.exists() and not old.exists():
            continue
        a = old.read_text(encoding="utf-8").splitlines() if old.exists() else []
        b = cur.read_text(encoding="utf-8").splitlines() if cur.exists() else []
        if a == b:
            out[name] = "SIN CAMBIOS"
            continue
        out[name] = "\n".join(difflib.unified_diff(a, b, fromfile=f"baseline/{name}", tofile=f"current/{name}", lineterm=""))
    return out


def steering_refine_prompt(root: Path, target: str = "all", focus: str | None = None) -> str:
    project = load_project(root)
    domains = ", ".join(project.get("domains") or ["general"])
    target_text = ".sdd/steering/" if target == "all" else f".sdd/steering/{target if target.endswith('.md') else target + '.md'}"
    focus_line = f"Enfócate especialmente en: {focus}." if focus else ""
    return f"""# Refinamiento de Steering — SDD v3

Perfil: {project.get('profile')}
Dominio contextual: {domains}
Objetivo: {target_text}
{focus_line}

Actúa como ingeniero/arquitecto senior crítico. El usuario puede tener el proyecto totalmente definido: NO inicies una entrevista por defecto.

1. Lee el steering existente y el repositorio relevante.
2. Conserva decisiones explícitas ya tomadas; no las reemplaces por preferencias tuyas.
3. Identifica únicamente brechas, contradicciones, supuestos, riesgos y decisiones realmente faltantes.
4. Distingue FACT, INFERENCE, ASSUMPTION, RISK y DECISION.
5. Si algo puede inferirse de steering/ADRs/repositorio con alta confianza, infiérelo y explica la fuente; no preguntes.
6. Si depende de información externa cambiante, investiga fuentes primarias/oficiales actuales antes de recomendar.
7. Pregunta UNA sola cuestión bloqueante cada vez y solo cuando no pueda inferirse/investigarse de forma segura.
8. Si el usuario propone una decisión injustificada o riesgosa, cuestiónala con evidencia; no bloquees por mera preferencia.
9. Propón cambios concretos como diff; no confirmes/approve gates humanos.
10. Mantén reglas globales/estables en steering y deja detalles de una feature en su spec.

Al terminar, recomienda `sdd steering analyze {target}` y luego `sdd steering validate {target}`.
"""


def project_summary(root: Path) -> dict:
    project = load_project(root)
    steering = {name: steering_file_state(root, name).status for name in STEERING_FILES}
    return {
        "profile": project.get("profile"),
        "domains": project.get("domains", []),
        "steering": steering,
        "steering_status": steering_folder_status(root),
        "baseline": (project.get("steering", {}).get("baseline") or {}).get("id"),
    }


def refresh_visual_state(root: Path) -> Path:
    """Write one IDE/CI-friendly state file. This is the single source consumed by companions.

    It is derived from authoritative project/spec state, never the other way around.
    """
    from .core import load_state, verification_is_current
    from .parsers import parse_tasks

    data: dict = {
        "schema": 1,
        "generated_at": now_iso(),
        "project": project_summary(root),
        "paths": {},
    }
    sdir = root / ".sdd" / "steering"
    steering_statuses = []
    for name in STEERING_FILES:
        sf = steering_file_state(root, name)
        rel = f".sdd/steering/{name}"
        data["paths"][rel] = {"status": sf.status, "kind": "steering", "requirement": sf.requirement}
        if sf.requirement != "optional" or sf.status != "not_started":
            steering_statuses.append(sf.status)
    data["paths"][".sdd/steering"] = {"status": steering_folder_status(root), "kind": "folder"}

    specs_dir = root / ".sdd" / "specs"
    spec_statuses = []
    if specs_dir.exists():
        for sp in sorted(p for p in specs_dir.iterdir() if p.is_dir() and p.name != "_archived"):
            try:
                st = load_state(sp)
            except Exception:
                data["paths"][f".sdd/specs/{sp.name}"] = {"status": "invalid", "kind": "spec"}
                spec_statuses.append("invalid")
                continue
            phase = st.get("phase", "discovery")
            if phase == "done":
                status = "complete"
            elif phase == "verified":
                current, _ = verification_is_current(root, sp, st, check_code=True)
                status = "approved" if current else "stale"
            elif phase in {"implementation", "tasks", "design", "requirements", "quick", "bugfix", "discovery"}:
                status = "in_progress"
            else:
                status = "pending"
            data["paths"][f".sdd/specs/{sp.name}"] = {"status": status, "kind": "spec", "phase": phase}
            spec_statuses.append(status)
            # Document states used by explorer decorations.
            approval_map = {
                "requirements.md": "requirements",
                "design.md": "design",
                "bugfix.md": "bugfix",
            }
            for fn in ("discovery.md", "requirements.md", "design.md", "tasks.md", "bugfix.md", "regression.md"):
                fp = sp / fn
                if not fp.exists():
                    continue
                fstatus = "in_progress"
                gate = approval_map.get(fn)
                if gate:
                    app = st.get("approvals", {}).get(gate, {})
                    if app.get("approved") and app.get("hash") == sha256_file(fp):
                        fstatus = "approved"
                    elif app.get("approved"):
                        fstatus = "stale"
                elif fn == "tasks.md":
                    tasks = parse_tasks(fp.read_text(encoding="utf-8"))
                    if tasks and all(t.mark == "x" for t in tasks):
                        fstatus = "complete"
                elif fn == "discovery.md" and st.get("intelligence", {}).get("readiness") == "ready":
                    fstatus = "valid"
                data["paths"][f".sdd/specs/{sp.name}/{fn}"] = {"status": fstatus, "kind": "artifact"}
    data["paths"][".sdd/specs"] = {"status": aggregate_status(spec_statuses), "kind": "folder"}

    # Governance directories: aggregate lightweight file states when metadata exists.
    for dirname in ("decisions", "research", "integrations", "risks", "assumptions", "debt", "waivers", "releases"):
        d = root / ".sdd" / dirname
        statuses = []
        if d.exists():
            for fp in sorted(x for x in d.iterdir() if x.is_file()):
                status = "complete"
                text = fp.read_text(encoding="utf-8", errors="ignore")
                low = text.lower()
                if "status: proposed" in low or '"status": "open"' in low or '"status": "proposed"' in low:
                    status = "pending"
                if "status: rejected" in low:
                    status = "rejected"
                if "status: superseded" in low:
                    status = "superseded"
                if '"status": "invalid"' in low or '"severity": "critical"' in low and '"status": "open"' in low:
                    status = "critical"
                rel = fp.relative_to(root).as_posix()
                data["paths"][rel] = {"status": status, "kind": dirname.rstrip("s")}
                statuses.append(status)
        data["paths"][f".sdd/{dirname}"] = {"status": aggregate_status(statuses), "kind": "folder"}

    path = root / ".sdd" / "status.json"
    atomic_save_json(path, data)
    return path
