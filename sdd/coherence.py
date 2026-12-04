from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .core import load_state
from .governance import integration_source_conflicts, list_assumptions, list_decisions, list_risks, list_waivers
from .project import load_project, steering_file_state


@dataclass
class Finding:
    severity: str
    code: str
    message: str
    related: list[str] = field(default_factory=list)


@dataclass
class CoherenceReport:
    findings: list[Finding] = field(default_factory=list)

    @property
    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.severity in {"blocking", "critical", "high"}]

    @property
    def ok(self) -> bool:
        return not self.blocking


def _active_specs(root: Path) -> list[Path]:
    d = root / ".sdd" / "specs"
    if not d.exists(): return []
    return sorted(p for p in d.iterdir() if p.is_dir() and p.name != "_archived")


def _text_files(paths: list[Path]):
    for p in paths:
        if p.is_file() and p.suffix.lower() in {".md", ".json", ".yaml", ".yml", ".toml"}:
            yield p
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and f.suffix.lower() in {".md", ".json", ".yaml", ".yml", ".toml"}:
                    yield f


def analyze_coherence(root: Path, spec_name: str | None = None) -> CoherenceReport:
    r = CoherenceReport()
    project = load_project(root)
    # Steering baseline/currentness.
    for name in ("product.md", "tech.md", "structure.md", "security.md", "observability.md"):
        sf = steering_file_state(root, name)
        if sf.status == "stale":
            r.findings.append(Finding("blocking", "COH-STG-STALE", f"{name} cambió desde el baseline confirmado", [name]))
        elif sf.status in {"invalid", "blocked"}:
            r.findings.append(Finding("blocking", "COH-STG-INVALID", f"{name} no está válido", [name]))

    # Source-of-truth conflicts are deterministic.
    for msg in integration_source_conflicts(root):
        r.findings.append(Finding("blocking", "COH-SOT-001", msg, ["integrations"]))

    # Superseded decisions referenced by active specs are stale references.
    decisions = {d["id"]: d for d in list_decisions(root)}
    superseded = {k for k, d in decisions.items() if d.get("status") in {"superseded", "deprecated", "rejected"}}
    specs = _active_specs(root)
    if spec_name:
        specs = [p for p in specs if p.name == spec_name]
    for sp in specs:
        texts = []
        for f in sp.glob("*.md"):
            try: texts.append((f.name, f.read_text(encoding="utf-8", errors="ignore")))
            except OSError: pass
        combined = "\n".join(t for _, t in texts)
        for adr in superseded:
            if re.search(rf"\b{re.escape(adr)}\b", combined, re.I):
                r.findings.append(Finding("blocking", "COH-ADR-STALE", f"spec '{sp.name}' referencia {adr}, que ya no está vigente", [sp.name, adr]))
        # Spec created against an old steering baseline.
        try:
            st = load_state(sp)
            current_baseline = (project.get("steering", {}).get("baseline") or {}).get("id")
            spec_baseline = st.get("steering_baseline")
            if spec_baseline and current_baseline and spec_baseline != current_baseline:
                r.findings.append(Finding("warning", "COH-STG-VERSION", f"spec '{sp.name}' nació con {spec_baseline}; steering actual es {current_baseline}", [sp.name]))
        except Exception:
            r.findings.append(Finding("blocking", "COH-SPEC-STATE", f"estado inválido en spec '{sp.name}'", [sp.name]))

    # Invalid assumptions that are still referenced anywhere under .sdd/specs.
    assumptions = {a["id"]: a for a in list_assumptions(root)}
    invalid_assumptions = {k for k, a in assumptions.items() if a.get("status") in {"invalidated", "expired"}}
    if invalid_assumptions:
        for sp in specs:
            combined = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in sp.glob("*.md"))
            for aid in invalid_assumptions:
                if aid in combined:
                    r.findings.append(Finding("blocking", "COH-ASM-INVALID", f"spec '{sp.name}' depende de {aid}, que está {assumptions[aid].get('status')}", [sp.name, aid]))

    # Open critical/high risks and expired waivers are project-level readiness blockers/warnings.
    for risk in list_risks(root):
        if risk.get("status") in {"open", "mitigating"}:
            sev = str(risk.get("severity", "medium")).lower()
            if sev in {"critical", "high"}:
                r.findings.append(Finding("high" if sev == "high" else "critical", "COH-RISK-OPEN", f"{risk.get('id')} {risk.get('title')} sigue {risk.get('status')}", [str(risk.get('id'))]))
            elif sev == "medium":
                r.findings.append(Finding("warning", "COH-RISK-MED", f"{risk.get('id')} {risk.get('title')} sigue abierto", [str(risk.get('id'))]))
    for waiver in list_waivers(root):
        if waiver.get("status") == "expired":
            r.findings.append(Finding("blocking", "COH-WAIVER-EXPIRED", f"{waiver.get('id')} expiró; el control '{waiver.get('control')}' ya no está exceptuado", [str(waiver.get('id'))]))

    return r


def impact_analysis(root: Path, target: str) -> dict:
    """Reference-based impact analysis. Semantic impact remains an agent responsibility."""
    target_lower = target.lower()
    refs = []
    search_roots = [root / ".sdd"]
    for f in _text_files(search_roots):
        # avoid status/index files that merely duplicate everything
        if f.name in {"status.json"}:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if target_lower in text.lower() or target_lower in f.name.lower():
            refs.append(f.relative_to(root).as_posix())
    # classify for readable summary
    buckets = {"steering": [], "decisions": [], "specs": [], "integrations": [], "risks": [], "research": [], "other": []}
    for rel in sorted(set(refs)):
        matched = False
        for key in buckets:
            if key != "other" and f".sdd/{key}/" in rel:
                buckets[key].append(rel); matched = True; break
        if not matched: buckets["other"].append(rel)
    score = sum(len(v) for v in buckets.values())
    level = "LOW" if score <= 2 else "MEDIUM" if score <= 6 else "HIGH"
    return {"target": target, "impact_level": level, "references": buckets, "reference_count": score}


def related_artifacts(root: Path, target: str) -> list[str]:
    result = impact_analysis(root, target)
    out = []
    for values in result["references"].values(): out.extend(values)
    return sorted(set(out))
