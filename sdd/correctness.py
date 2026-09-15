from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .parsers import parse_bugfix_ids, parse_requirement_ids, parse_reference_values, REF_RE

PROP_RE = re.compile(r"^###\s+(P\d+)\.\s+(.+)$", re.M | re.I)
TEST_RE = re.compile(r"^\s*_Test:\s*(.+?)_\s*$", re.M | re.I)

@dataclass
class CorrectnessReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    @property
    def ok(self) -> bool: return not self.errors


def parse_properties(text: str) -> dict[str, dict]:
    matches = list(PROP_RE.finditer(text))
    out = {}
    for i, m in enumerate(matches):
        end = matches[i+1].start() if i + 1 < len(matches) else len(text)
        block = text[m.end():end]
        tests = [x.strip() for x in TEST_RE.findall(block)]
        out[m.group(1).upper()] = {"title": m.group(2).strip(), "requirements": parse_reference_values(block, REF_RE), "tests": tests}
    return out


def validate_correctness(spec_dir: Path) -> CorrectnessReport:
    r = CorrectnessReport()
    p = spec_dir / "properties.md"
    if not p.exists():
        r.warnings.append("properties.md no existe; correctness/PBT no esta habilitado para este spec")
        return r
    bug = spec_dir / "bugfix.md"
    req = spec_dir / "requirements.md"
    if bug.exists() and "<!-- SDD:LOCKED -->" not in bug.read_text(encoding="utf-8"):
        criteria = parse_bugfix_ids(bug.read_text(encoding="utf-8"))
    elif req.exists():
        _, criteria = parse_requirement_ids(req.read_text(encoding="utf-8"))
    else:
        r.errors.append("properties.md requiere requirements.md o bugfix.md")
        return r
    props = parse_properties(p.read_text(encoding="utf-8"))
    if not props:
        r.errors.append("properties.md no contiene propiedades '### Pn. ...'")
        return r
    for pid, data in props.items():
        if not data["requirements"]:
            r.errors.append(f"{pid}: falta _Requirements: ..._")
        bad = data["requirements"] - criteria
        if bad:
            r.errors.append(f"{pid}: criterios inexistentes: {', '.join(sorted(bad))}")
        if not data["tests"]:
            r.errors.append(f"{pid}: falta _Test: ruta-o-comando_")
    return r
