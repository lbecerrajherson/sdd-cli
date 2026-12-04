from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .core import atomic_save_json, atomic_write_text, load_json, now_iso, slugify


DECISION_STATUSES = {"proposed", "accepted", "rejected", "deprecated", "superseded"}
RISK_STATUSES = {"open", "mitigating", "mitigated", "accepted", "closed"}
ASSUMPTION_STATUSES = {"open", "validated", "invalidated", "expired"}
DEBT_STATUSES = {"open", "planned", "resolved", "accepted"}
WAIVER_STATUSES = {"active", "expired", "closed"}
SEVERITIES = {"low", "medium", "high", "critical"}


def _next_id(directory: Path, prefix: str, suffix: str = ".md") -> tuple[str, int]:
    directory.mkdir(parents=True, exist_ok=True)
    nums = []
    for p in directory.glob(f"{prefix}-*{suffix}"):
        m = re.match(rf"{re.escape(prefix)}-(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    n = max(nums or [0]) + 1
    return f"{prefix}-{n:03d}", n


def create_decision(root: Path, title: str) -> Path:
    d = root / ".sdd" / "decisions"
    ident, _ = _next_id(d, "ADR")
    path = d / f"{ident}-{slugify(title)}.md"
    text = f"""# {ident}: {title}

- Status: proposed
- Date: {now_iso()[:10]}
- Supersedes: none
- Superseded by: none

## Context
[explica el contexto y la decisión que debe tomarse]

## Problem
[qué problema transversal/duradero resuelve]

## Alternatives
### A. [alternativa]
- Beneficios:
- Costos/Riesgos:

### B. [alternativa]
- Beneficios:
- Costos/Riesgos:

## Decision
[decisión propuesta]

## Consequences
- Positive:
- Negative:
- Operational:

## Evidence / Sources
[research/standards/official docs relevantes]

## Related
- Steering:
- Specs:
- Integrations:
- Risks:
"""
    atomic_write_text(path, text)
    return path


def _decision_path(root: Path, ident: str) -> Path:
    ident = ident.upper()
    matches = sorted((root / ".sdd" / "decisions").glob(f"{ident}-*.md"))
    if not matches:
        raise FileNotFoundError(f"No existe {ident}")
    return matches[0]


def parse_decision(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    title = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
    def field(name: str, default: str = "") -> str:
        m = re.search(rf"^- {re.escape(name)}:\s*(.+)$", text, re.M | re.I)
        return m.group(1).strip() if m else default
    ident = path.name.split("-")[0] + "-" + path.name.split("-")[1]
    return {"id": ident, "title": title, "status": field("Status", "proposed").lower(), "supersedes": field("Supersedes", "none"), "superseded_by": field("Superseded by", "none"), "path": str(path)}


def list_decisions(root: Path) -> list[dict[str, str]]:
    d = root / ".sdd" / "decisions"
    return [parse_decision(p) for p in sorted(d.glob("ADR-*.md"))] if d.exists() else []


def set_decision_status(root: Path, ident: str, status: str, *, successor: str | None = None) -> Path:
    status = status.lower()
    if status not in DECISION_STATUSES:
        raise ValueError("estado de ADR inválido")
    path = _decision_path(root, ident)
    text = path.read_text(encoding="utf-8")
    if re.search(r"^- Status:\s*.+$", text, re.M | re.I):
        text = re.sub(r"^- Status:\s*.+$", f"- Status: {status}", text, count=1, flags=re.M | re.I)
    else:
        text = text.replace("\n", f"\n\n- Status: {status}\n", 1)
    if status == "superseded":
        if not successor:
            raise ValueError("supersede requiere successor")
        text = re.sub(r"^- Superseded by:\s*.+$", f"- Superseded by: {successor.upper()}", text, count=1, flags=re.M | re.I)
        # successor may exist; record reverse link best-effort.
        try:
            sp = _decision_path(root, successor)
            stext = sp.read_text(encoding="utf-8")
            stext = re.sub(r"^- Supersedes:\s*.+$", f"- Supersedes: {ident.upper()}", stext, count=1, flags=re.M | re.I)
            atomic_write_text(sp, stext)
        except FileNotFoundError:
            pass
    atomic_write_text(path, text)
    return path


def decision_analysis(root: Path, ident: str) -> dict[str, Any]:
    path = _decision_path(root, ident)
    text = path.read_text(encoding="utf-8")
    issues = []
    warnings = []
    required_sections = ("## Context", "## Problem", "## Alternatives", "## Decision", "## Consequences")
    for section in required_sections:
        if section.lower() not in text.lower():
            issues.append(f"falta {section}")
    if "[" in text and "]" in text:
        warnings.append("el ADR contiene placeholders; no debería aceptarse todavía")
    if len(re.findall(r"^###\s+", text, re.M)) < 2:
        warnings.append("no se observan al menos dos alternativas explícitas")
    if not re.search(r"research|src-|https://|standard|official", text, re.I):
        warnings.append("si la decisión depende de hechos externos actuales, falta evidencia/research explícito")
    return {"id": ident.upper(), "ok": not issues, "errors": issues, "warnings": warnings}


def _registry_path(root: Path, kind: str) -> Path:
    return root / ".sdd" / kind / "registry.json"


def _load_registry(root: Path, kind: str) -> list[dict]:
    data = load_json(_registry_path(root, kind))
    if not data:
        return []
    items = data.get("items", [])
    return items if isinstance(items, list) else []


def _save_registry(root: Path, kind: str, items: list[dict]) -> None:
    atomic_save_json(_registry_path(root, kind), {"schema": 1, "updated_at": now_iso(), "items": items})


def add_risk(root: Path, title: str, severity: str, *, source: str = "manual", mitigation: str = "", owner: str = "") -> dict:
    severity = severity.lower()
    if severity not in SEVERITIES:
        raise ValueError("severity inválida")
    items = _load_registry(root, "risks")
    n = max([int(x.get("id", "RISK-0").split("-")[-1]) for x in items if str(x.get("id", "")).startswith("RISK-")] or [0]) + 1
    item = {"id": f"RISK-{n:03d}", "title": title, "severity": severity, "status": "open", "source": source, "mitigation": mitigation, "owner": owner, "created_at": now_iso(), "updated_at": now_iso()}
    items.append(item); _save_registry(root, "risks", items); return item


def update_risk(root: Path, ident: str, status: str, *, reason: str = "", mitigation: str | None = None, owner: str | None = None) -> dict:
    status = status.lower()
    if status not in RISK_STATUSES:
        raise ValueError("risk status inválido")
    items = _load_registry(root, "risks")
    for item in items:
        if item.get("id") == ident.upper():
            item["status"] = status; item["updated_at"] = now_iso()
            if reason: item["reason"] = reason
            if mitigation is not None: item["mitigation"] = mitigation
            if owner is not None: item["owner"] = owner
            if status == "accepted" and not reason:
                raise ValueError("aceptar un riesgo requiere reason")
            _save_registry(root, "risks", items); return item
    raise FileNotFoundError(ident)


def list_risks(root: Path) -> list[dict]:
    return _load_registry(root, "risks")


def add_assumption(root: Path, text: str, *, source: str = "manual") -> dict:
    items = _load_registry(root, "assumptions")
    n = max([int(x.get("id", "ASM-0").split("-")[-1]) for x in items if str(x.get("id", "")).startswith("ASM-")] or [0]) + 1
    item = {"id": f"ASM-{n:03d}", "text": text, "status": "open", "source": source, "created_at": now_iso(), "updated_at": now_iso()}
    items.append(item); _save_registry(root, "assumptions", items); return item


def update_assumption(root: Path, ident: str, status: str, *, evidence: str = "") -> dict:
    status = status.lower()
    if status not in ASSUMPTION_STATUSES:
        raise ValueError("assumption status inválido")
    items = _load_registry(root, "assumptions")
    for item in items:
        if item.get("id") == ident.upper():
            item["status"] = status; item["updated_at"] = now_iso()
            if evidence: item["evidence"] = evidence
            _save_registry(root, "assumptions", items); return item
    raise FileNotFoundError(ident)


def list_assumptions(root: Path) -> list[dict]:
    return _load_registry(root, "assumptions")


def add_debt(root: Path, title: str, *, severity: str = "medium", target: str = "", reason: str = "") -> dict:
    if severity not in SEVERITIES:
        raise ValueError("severity inválida")
    items = _load_registry(root, "debt")
    n = max([int(x.get("id", "DEBT-0").split("-")[-1]) for x in items if str(x.get("id", "")).startswith("DEBT-")] or [0]) + 1
    item = {"id": f"DEBT-{n:03d}", "title": title, "severity": severity, "status": "open", "target": target, "reason": reason, "created_at": now_iso()}
    items.append(item); _save_registry(root, "debt", items); return item


def add_waiver(root: Path, control: str, reason: str, expires: str, *, approved_by: str, compensating_control: str = "") -> dict:
    try:
        exp = date.fromisoformat(expires)
    except ValueError as exc:
        raise ValueError("expires debe usar YYYY-MM-DD") from exc
    if exp < date.today():
        raise ValueError("waiver no puede crearse ya expirado")
    items = _load_registry(root, "waivers")
    n = max([int(x.get("id", "WAIVER-0").split("-")[-1]) for x in items if str(x.get("id", "")).startswith("WAIVER-")] or [0]) + 1
    item = {"id": f"WAIVER-{n:03d}", "control": control, "reason": reason, "expires": expires, "approved_by": approved_by, "compensating_control": compensating_control, "status": "active", "created_at": now_iso()}
    items.append(item); _save_registry(root, "waivers", items); return item


def list_waivers(root: Path) -> list[dict]:
    items = _load_registry(root, "waivers")
    today = date.today()
    changed = False
    for item in items:
        if item.get("status") == "active" and item.get("expires"):
            try:
                if date.fromisoformat(item["expires"]) < today:
                    item["status"] = "expired"; changed = True
            except ValueError:
                pass
    if changed: _save_registry(root, "waivers", items)
    return items


def add_integration(root: Path, name: str, *, purpose: str = "", auth: str = "unknown") -> Path:
    d = root / ".sdd" / "integrations"; d.mkdir(parents=True, exist_ok=True)
    ident, _ = _next_id(d, "INT", suffix=".json")
    path = d / f"{ident}-{slugify(name)}.json"
    item = {
        "schema": 1,
        "id": ident,
        "name": name,
        "status": "draft",
        "purpose": purpose,
        "owner": "",
        "authentication": {"method": auth},
        "source_of_truth": {},
        "data_exchanged": [],
        "failure_policy": {"timeout": None, "retries": None, "degraded_behavior": ""},
        "documentation": {"official": "", "verified_at": ""},
        "related_decisions": [],
        "created_at": now_iso(),
    }
    atomic_save_json(path, item); return path


def list_integrations(root: Path) -> list[dict]:
    d = root / ".sdd" / "integrations"
    out = []
    if not d.exists(): return out
    for p in sorted(d.glob("INT-*.json")):
        data = load_json(p)
        if data:
            data = dict(data); data["path"] = str(p); out.append(data)
    return out


def find_integration(root: Path, ident_or_name: str) -> tuple[Path, dict]:
    q = ident_or_name.lower()
    for item in list_integrations(root):
        if str(item.get("id", "")).lower() == q or str(item.get("name", "")).lower() == q or slugify(str(item.get("name", ""))) == slugify(q):
            p = Path(item.pop("path")); return p, item
    raise FileNotFoundError(ident_or_name)


def validate_integration(item: dict) -> list[str]:
    errors = []
    for field in ("name", "purpose", "owner"):
        if not str(item.get(field, "")).strip(): errors.append(f"falta {field}")
    auth = item.get("authentication", {})
    if not isinstance(auth, dict) or not str(auth.get("method", "")).strip() or auth.get("method") == "unknown": errors.append("authentication.method no definido")
    fp = item.get("failure_policy", {})
    if not isinstance(fp, dict) or not str(fp.get("degraded_behavior", "")).strip(): errors.append("failure_policy.degraded_behavior no definido")
    docs = item.get("documentation", {})
    if not isinstance(docs, dict) or not str(docs.get("official", "")).startswith("https://"): errors.append("documentation.official debe ser URL HTTPS oficial")
    return errors


def integration_source_conflicts(root: Path) -> list[str]:
    owners: dict[str, list[str]] = {}
    for item in list_integrations(root):
        for datum, owner in (item.get("source_of_truth") or {}).items():
            if str(owner).lower() in {"true", "yes", str(item.get("name", "")).lower(), "self"}:
                owners.setdefault(str(datum).lower(), []).append(str(item.get("name")))
    return [f"source of truth duplicado para '{datum}': {', '.join(names)}" for datum, names in owners.items() if len(names) > 1]


def research_freshness(root: Path, *, max_age_days: int = 180) -> list[dict]:
    """Check global RES markdown records with `- Verified: YYYY-MM-DD` metadata."""
    d = root / ".sdd" / "research"
    out = []
    if not d.exists(): return out
    today = date.today()
    for p in sorted(d.glob("RES-*.md")):
        text = p.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^- Verified:\s*(\d{4}-\d{2}-\d{2})$", text, re.M | re.I)
        status = "unknown"; age = None
        if m:
            try:
                dt = date.fromisoformat(m.group(1)); age = (today-dt).days; status = "stale" if age > max_age_days else "current"
            except ValueError:
                pass
        out.append({"path": str(p), "status": status, "age_days": age})
    return out


def list_debt(root: Path) -> list[dict]:
    return _load_registry(root, "debt")
