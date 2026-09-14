from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .parsers import duplicate_task_ids, parse_design_decisions, parse_requirement_ids, parse_tasks

PLACEHOLDER_PATTERNS = [
    r"\[rol\]", r"\[funcionalidad\]", r"\[beneficio\]", r"\[evento\]",
    r"\[condicion\]", r"\[respuesta\]", r"_\.\.\._", r"\bTODO\b", r"\bTBD\b",
    r"\[outcome\]", r"\[ruta",
]


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def merge(self, other: "ValidationReport") -> "ValidationReport":
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)
        return self


def _placeholders(text: str) -> list[str]:
    found: list[str] = []
    for pat in PLACEHOLDER_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            found.append(pat)
    return found


def lint_requirements(text: str) -> ValidationReport:
    r = ValidationReport()
    if "<!-- SDD:LOCKED -->" in text:
        r.errors.append("requirements.md no puede estar bloqueado")
    if _placeholders(text):
        r.errors.append("requirements.md contiene placeholders/TODO sin resolver")
    reqs, criteria = parse_requirement_ids(text)
    if not reqs:
        r.errors.append("no se encontro ningun '### Requirement N'")
    if not criteria:
        r.errors.append("no se encontraron Acceptance Criteria numerados")
    stories = re.findall(r"\*\*User Story:\*\*", text, flags=re.IGNORECASE)
    if len(stories) < len(reqs):
        r.errors.append("cada Requirement debe incluir **User Story:**")
    ears_lines = [line for line in text.splitlines() if re.match(r"^\s*\d+\.\s+", line)]
    bad = [line for line in ears_lines if " SHALL " not in line.upper() or not re.search(r"\b(WHEN|IF|WHILE|WHERE)\b", line.upper())]
    if bad:
        r.errors.append("los criterios deben usar una forma EARS verificable (WHEN/IF/WHILE/WHERE ... SHALL ...)")
    return r


def lint_design(text: str, requirement_ids: set[str]) -> ValidationReport:
    r = ValidationReport()
    if "<!-- SDD:LOCKED -->" in text:
        r.errors.append("design.md sigue bloqueado")
    if _placeholders(text):
        r.errors.append("design.md contiene placeholders/TODO sin resolver")
    decisions = parse_design_decisions(text)
    if not decisions:
        r.errors.append("design.md debe declarar decisiones trazables como '### D1. ...'")
        return r
    covered: set[str] = set()
    for did, refs in decisions.items():
        if not refs:
            r.errors.append(f"{did} no declara _Requirements: ..._")
        invalid = refs - requirement_ids
        if invalid:
            r.errors.append(f"{did} referencia criterios inexistentes: {', '.join(sorted(invalid))}")
        covered |= refs
    missing = requirement_ids - covered
    if missing:
        r.errors.append("criterios sin cobertura de diseno: " + ", ".join(sorted(missing)))
    required_sections = ["## Architecture", "## Data", "## Security", "## Testing Strategy"]
    for section in required_sections:
        if section.lower() not in text.lower():
            r.warnings.append(f"se recomienda incluir {section}")
    return r


def lint_tasks(text: str, requirement_ids: set[str], design_ids: set[str], strict: bool = True) -> ValidationReport:
    r = ValidationReport()
    if "<!-- SDD:LOCKED -->" in text:
        r.errors.append("tasks.md sigue bloqueado")
    if _placeholders(text):
        r.errors.append("tasks.md contiene placeholders/TODO sin resolver")
    tasks = parse_tasks(text)
    if not tasks:
        r.errors.append("tasks.md no contiene tareas checkbox")
        return r
    dupes = duplicate_task_ids(tasks)
    if dupes:
        r.errors.append("IDs de tarea duplicados: " + ", ".join(sorted(dupes)))

    root_tasks = [t for t in tasks if t.indent == 0]
    for task in root_tasks:
        if not task.title.lower().startswith("slice:"):
            msg = f"la tarea raiz {task.id} no es un slice vertical ('Slice: ...')"
            (r.errors if strict else r.warnings).append(msg)

    all_req_refs: set[str] = set()
    for task in tasks:
        # Metadata may live on a root task; sub-tasks can inherit conceptually.
        if task.indent == 0:
            if not task.requirements:
                r.errors.append(f"slice {task.id} no declara _Requirements: ..._")
            if not task.designs:
                r.errors.append(f"slice {task.id} no declara _Design: ..._")
            if not task.evidence:
                r.errors.append(f"slice {task.id} no declara _Evidence: ..._")
        invalid_req = task.requirements - requirement_ids
        if invalid_req:
            r.errors.append(f"tarea {task.id} referencia criterios inexistentes: {', '.join(sorted(invalid_req))}")
        invalid_design = task.designs - design_ids
        if invalid_design:
            r.errors.append(f"tarea {task.id} referencia decisiones inexistentes: {', '.join(sorted(invalid_design))}")
        all_req_refs |= task.requirements
    missing = requirement_ids - all_req_refs
    if missing:
        r.errors.append("criterios sin cobertura de tareas: " + ", ".join(sorted(missing)))
    return r


def validate_spec(spec_dir: Path, strict: bool = True) -> ValidationReport:
    r = ValidationReport()
    req_path = spec_dir / "requirements.md"
    des_path = spec_dir / "design.md"
    task_path = spec_dir / "tasks.md"
    if not req_path.exists():
        r.errors.append("falta requirements.md")
        return r
    req_text = req_path.read_text(encoding="utf-8")
    req_report = lint_requirements(req_text)
    r.merge(req_report)
    _, criterion_ids = parse_requirement_ids(req_text)
    if des_path.exists() and "<!-- SDD:LOCKED -->" not in des_path.read_text(encoding="utf-8"):
        des_text = des_path.read_text(encoding="utf-8")
        r.merge(lint_design(des_text, criterion_ids))
        design_ids = set(parse_design_decisions(des_text))
        if task_path.exists() and "<!-- SDD:LOCKED -->" not in task_path.read_text(encoding="utf-8"):
            r.merge(lint_tasks(task_path.read_text(encoding="utf-8"), criterion_ids, design_ids, strict=strict))
    return r
