from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .parsers import parse_requirement_ids

PLACEHOLDERS = re.compile(r"\[(?:describe|user|problem|scope|outcome|assumption|risk|question|decision|source|date|finding|impact)[^\]]*\]|\b(?:TODO|TBD)\b|_Replace", re.I)
VAGUE_WORDS = re.compile(
    r"\b(?:fast|quick|easy|simple|user[- ]friendly|appropriate|adequate|robust|secure|scalable|efficient|"
    r"rápid[oa]s?|fácil|simple|amigable|adecuad[oa]s?|robust[oa]s?|segur[oa]s?|escalable|eficiente)\b",
    re.I,
)
SOURCE_RE = re.compile(r"^\s*-\s*SRC-(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(https?://\S+)\s*\|\s*(PRIMARY|OFFICIAL|STANDARD|PEER-REVIEWED)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*$", re.M | re.I)
OPEN_Q_RE = re.compile(r"^\s*-\s*\[ \]\s+Q\d+\b", re.M | re.I)
CHECKED_Q_RE = re.compile(r"^\s*-\s*\[[xX]\]\s+Q\d+\b", re.M)
ASSUMPTION_RE = re.compile(r"^\s*-\s*A\d+\s+\[(validated|rejected|open)\]\s+.+$", re.M | re.I)
RISK_RE = re.compile(r"^\s*-\s*R\d+\s+.+$", re.M | re.I)
DECISION_RE = re.compile(r"^\s*-\s*DEC-\d+\s+.+$", re.M | re.I)


@dataclass
class AnalysisReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def score(self) -> int:
        score = 100 - 18 * len(self.errors) - 6 * len(self.warnings)
        return max(0, min(100, score))


def _section(text: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.M | re.I)
    m = pattern.search(text)
    if not m:
        return ""
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    return text[start:end].strip()


def analyze_discovery(text: str, research_policy: str = "recommended", research_text: str = "") -> AnalysisReport:
    r = AnalysisReport()
    required = ["Idea", "Problem", "Users", "Outcomes", "Scope", "Assumptions", "Constraints", "Risks", "Open Questions", "Decisions"]
    for name in required:
        body = _section(text, name)
        if not body:
            r.errors.append(f"discovery: falta o esta vacia la seccion '## {name}'")
    if PLACEHOLDERS.search(text):
        r.errors.append("discovery: contiene placeholders/TODO sin resolver")
    if OPEN_Q_RE.search(text):
        r.errors.append("discovery: quedan preguntas bloqueantes abiertas ([ ] Qn)")
    if not ASSUMPTION_RE.search(text):
        r.warnings.append("discovery: declara al menos un supuesto A<n> [validated|rejected|open], o indica explicitamente que no hay supuestos materiales")
    if re.search(r"\[open\]", text, re.I):
        r.errors.append("discovery: existen supuestos con estado [open]")
    if not RISK_RE.search(text):
        r.warnings.append("discovery: no se identificaron riesgos R<n>")
    if not DECISION_RE.search(text):
        r.warnings.append("discovery: no se registraron decisiones DEC-<n>")
    sources = list(SOURCE_RE.finditer(text + "\n" + research_text))
    if research_policy == "required" and not sources:
        r.errors.append("discovery: la politica exige investigacion de industria y no hay fuentes SRC-n")
    elif research_policy == "recommended" and not sources:
        r.warnings.append("discovery: no hay fuentes externas; investiga cuando una decision dependa de estandares, APIs, seguridad o practicas actuales")
    for m in sources:
        parsed = urlparse(m.group(3))
        if parsed.scheme != "https":
            r.warnings.append(f"SRC-{m.group(1)} no usa HTTPS")
        if not parsed.netloc:
            r.errors.append(f"SRC-{m.group(1)} tiene URL invalida")
        authority = m.group(4).upper()
        if authority not in {"PRIMARY", "OFFICIAL", "STANDARD", "PEER-REVIEWED"}:
            r.errors.append(f"SRC-{m.group(1)} no declara una clase de autoridad valida")
        try:
            from datetime import date
            accessed = date.fromisoformat(m.group(2))
            age = (date.today() - accessed).days
            if age < 0:
                r.errors.append(f"SRC-{m.group(1)} tiene fecha futura")
            elif age > 730:
                r.warnings.append(f"SRC-{m.group(1)} fue revisada hace mas de 2 anos; revalida si el tema es volatil")
        except ValueError:
            r.errors.append(f"SRC-{m.group(1)} tiene fecha invalida")
    if sources:
        r.facts.append(f"discovery: {len(sources)} fuente(s) de industria registradas")
    if CHECKED_Q_RE.search(text):
        r.facts.append("discovery: preguntas registradas y resueltas")
    return r


def analyze_requirements(text: str) -> AnalysisReport:
    r = AnalysisReport()
    reqs, criteria = parse_requirement_ids(text)
    if not reqs or not criteria:
        r.errors.append("requirements: no hay requisitos/criterios parseables")
        return r
    vague = sorted({m.group(0).lower() for m in VAGUE_WORDS.finditer(text)})
    if vague:
        r.warnings.append("requirements: terminos potencialmente ambiguos/no medibles: " + ", ".join(vague))
    lines = [ln.strip() for ln in text.splitlines() if re.match(r"^\s*\d+\.\s+", ln)]
    norm: dict[str, int] = {}
    for ln in lines:
        n = re.sub(r"\s+", " ", re.sub(r"^\d+\.\s+", "", ln)).lower()
        norm[n] = norm.get(n, 0) + 1
    dups = [k for k, v in norm.items() if v > 1]
    if dups:
        r.errors.append("requirements: hay criterios duplicados o semanticamente identicos por texto")
    upper = text.upper()
    if not any(word in upper for word in ("IF ", "UNLESS ", "INVALID", "ERROR", "REJECT", "RECHAZ")):
        r.warnings.append("requirements: no se observa comportamiento negativo/error; verifica si faltan edge cases")
    if "## NON-FUNCTIONAL REQUIREMENTS" not in upper:
        r.warnings.append("requirements: falta seccion de requisitos no funcionales")
    if "## OUT OF SCOPE" not in upper:
        r.warnings.append("requirements: falta Out of Scope")
    r.facts.append(f"requirements: {len(reqs)} requisito(s), {len(criteria)} criterio(s)")
    r.suggestions.append("Revisa actores, autorizacion, concurrencia, errores, datos, observabilidad y compatibilidad cuando apliquen.")
    return r


def analyze_design(text: str) -> AnalysisReport:
    r = AnalysisReport()
    required = ["Architecture", "Components and Interfaces", "Data", "Security", "Error Handling and Observability", "Testing Strategy", "Rollout / Migration / Rollback"]
    for section in required:
        if not _section(text, section):
            r.warnings.append(f"design: falta o esta vacia la seccion '{section}'")
    if not re.search(r"alternativ", text, re.I):
        r.warnings.append("design: documenta alternativas consideradas y trade-offs para decisiones no triviales")
    if not re.search(r"threat|amenaz|auth|authoriz|autoriz|security|seguridad", text, re.I):
        r.warnings.append("design: seguridad no parece tratada de forma explicita")
    if not re.search(r"log|metric|trace|observ", text, re.I):
        r.warnings.append("design: falta estrategia observable (logs/metricas/trazas) cuando aplique")
    return r


def industry_research_prompt(spec_name: str, phase: str, idea: str = "") -> str:
    return f"""# SDD Project Intelligence — {spec_name}

Fase: {phase}
Idea/contexto: {idea or '(lee discovery/spec/steering actuales)'}

Actúa como ingeniero senior crítico. No asientas automáticamente ni conviertas una idea vaga directamente en código.

1. Lee `.sdd/steering/`, ADRs vigentes, integraciones, riesgos y artifacts de `.sdd/specs/{spec_name}/`.
2. Clasifica cada incertidumbre como INFER, ASK, RESEARCH, CHALLENGE o CONTINUE.
3. Distingue explícitamente FACT, INFERENCE, ASSUMPTION, RISK y DECISION. Nunca conviertas una hipótesis en hecho.
4. INFER: si steering/ADRs/repositorio ya resuelven algo con alta confianza, úsalo y explica la fuente; no preguntes.
5. ASK: pregunta UNA sola decisión bloqueante cada vez y solo cuando no pueda inferirse ni investigarse de forma segura.
6. RESEARCH: si una decisión material depende de hechos externos actuales, estándares, seguridad, APIs, regulación o prácticas de industria, BUSCA FUENTES PRIMARY/OFFICIAL/STANDARD actuales antes de recomendar. Registra URL, fecha, hallazgo factual, aplicabilidad, limitación e incertidumbre.
7. CHALLENGE: cuestiona decisiones de alto costo/riesgo sin evidencia (p. ej. sobrearquitectura), comparando alternativas y trade-offs. No bloquees por mera preferencia técnica.
8. CONTINUE: no interrumpas al usuario por detalles de implementación que el agente puede resolver dentro del diseño aprobado.
9. Protege regresión: declara NEW BEHAVIOR, CHANGED BEHAVIOR y UNCHANGED BEHAVIOR; ningún cambio puede romper silenciosamente comportamiento preservado.
10. Requirements: revisa ambigüedad, conflicto, completitud, testabilidad, negative paths y NFRs.
11. Design: revisa cobertura, invariantes, concurrencia, authn/authz, datos, fallos, observabilidad, migración/rollback y testing.
12. Mantén el scope mínimo y planifica incrementos verticales verificables end-to-end.

Actualiza artifacts con evidencia, pero NUNCA ejecutes gates humanos de confirmación/aprobación por cuenta propia. Responde al usuario en español; los comandos SDD permanecen en inglés.
"""



def parse_research_sources(text: str) -> list[dict[str, str]]:
    """Parse auditable industry-research evidence recorded in research/discovery artifacts."""
    out: list[dict[str, str]] = []
    for m in SOURCE_RE.finditer(text):
        out.append({
            "id": f"SRC-{m.group(1)}",
            "accessed": m.group(2),
            "url": m.group(3),
            "authority": m.group(4).upper(),
            "finding": m.group(5).strip(),
            "impact": m.group(6).strip(),
        })
    return out


def add_research_source(path: Path, *, url: str, authority: str, finding: str, impact: str, accessed: str) -> str:
    """Append one structured source entry without fabricating or fetching evidence."""
    from datetime import date
    from .core import atomic_write_text

    authority = authority.upper().strip()
    if authority not in {"PRIMARY", "OFFICIAL", "STANDARD", "PEER-REVIEWED"}:
        raise ValueError("authority debe ser PRIMARY, OFFICIAL, STANDARD o PEER-REVIEWED")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("la fuente debe usar una URL HTTPS valida")
    try:
        d = date.fromisoformat(accessed)
    except ValueError as exc:
        raise ValueError("accessed debe usar YYYY-MM-DD") from exc
    if d > date.today():
        raise ValueError("accessed no puede ser una fecha futura")
    if not finding.strip() or not impact.strip():
        raise ValueError("finding e impact son obligatorios")

    text = path.read_text(encoding="utf-8") if path.exists() else "# Industry Research\n\n## Sources and Findings\n"
    existing = parse_research_sources(text)
    if any(x["url"] == url for x in existing):
        raise ValueError("esa URL ya esta registrada en research.md")
    n = max([int(x["id"].split("-")[1]) for x in existing] or [0]) + 1
    line = f"- SRC-{n} | {accessed} | {url} | {authority} | {finding.strip()} | {impact.strip()}"
    marker = "## Sources and Findings"
    if marker not in text:
        text = text.rstrip() + f"\n\n{marker}\n{line}\n"
    else:
        start = text.index(marker) + len(marker)
        nxt = text.find("\n## ", start)
        if nxt == -1:
            text = text.rstrip() + "\n" + line + "\n"
        else:
            before, after = text[:nxt].rstrip(), text[nxt:]
            text = before + "\n" + line + "\n" + after
    atomic_write_text(path, text)
    return f"SRC-{n}"

def analyze_spec_dir(spec_dir: Path, phase: str, research_policy: str = "recommended") -> AnalysisReport:
    if phase == "discovery":
        p = spec_dir / "discovery.md"
        rp = spec_dir / "research.md"
        return analyze_discovery(p.read_text(encoding="utf-8") if p.exists() else "", research_policy, rp.read_text(encoding="utf-8") if rp.exists() else "")
    if phase == "requirements":
        p = spec_dir / "requirements.md"
        return analyze_requirements(p.read_text(encoding="utf-8") if p.exists() else "")
    if phase == "design":
        p = spec_dir / "design.md"
        return analyze_design(p.read_text(encoding="utf-8") if p.exists() else "")
    return AnalysisReport(warnings=[f"No hay analizador determinista para phase={phase}; usa `sdd intelligence prompt` para revision por agente."])


def semantic_target_hash(spec_dir: Path, phase: str) -> str:
    """Hash the exact artifact set an agent semantic review is about."""
    import hashlib
    from .core import sha256_file
    phase_files = {
        "discovery": ["discovery.md", "research.md"],
        "requirements": ["requirements.md"],
        "design": ["design.md"],
        "bugfix": ["bugfix.md"],
        "quick": ["requirements.md", "design.md", "tasks.md"],
        "implementation": [],
    }
    names = phase_files.get(phase, [f"{phase}.md"])
    if phase == "implementation":
        from .core import code_fingerprint, find_project_root
        try:
            root = find_project_root(spec_dir)
            return code_fingerprint(root)
        except Exception:
            return "missing"
    h = hashlib.sha256()
    for name in names:
        h.update(name.encode("utf-8") + b"\0")
        h.update((sha256_file(spec_dir / name) or "missing").encode("utf-8") + b"\0")
    return h.hexdigest()


def record_semantic_analysis(spec_dir: Path, phase: str, verdict: str, agent: str, notes: str) -> Path:
    from .core import atomic_write_text, now_iso
    d = spec_dir / "analysis"
    d.mkdir(exist_ok=True)
    target_hash = semantic_target_hash(spec_dir, phase)
    path = d / f"{phase}.md"
    text = f"""# Semantic Analysis — {phase}\n\n- Verdict: {verdict}\n- Agent/Reviewer: {agent}\n- Analyzed at: {now_iso()}\n- Target hash: {target_hash}\n\n## Findings\n\n{notes.strip() or 'No findings recorded.'}\n\n## Evidence discipline\nFacts that depend on current external information must be supported in `research.md` with primary/official sources. Inferences, assumptions, risks and decisions must remain explicitly distinguished.\n"""
    atomic_write_text(path, text)
    return path


def semantic_analysis_current(spec_dir: Path, phase: str) -> tuple[bool, str]:
    path = spec_dir / "analysis" / f"{phase}.md"
    if not path.exists():
        return False, "semantic analysis missing"
    text = path.read_text(encoding="utf-8")
    verdict = re.search(r"^- Verdict:\s*(.+)$", text, re.M | re.I)
    target = re.search(r"^- Target hash:\s*(.+)$", text, re.M | re.I)
    if not verdict or verdict.group(1).strip().upper() != "PASS":
        return False, "semantic analysis verdict is not PASS"
    if not target or target.group(1).strip() != semantic_target_hash(spec_dir, phase):
        return False, "semantic analysis is stale: artifact changed"
    return True, "current"
