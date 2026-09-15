from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .core import load_state
from .parsers import parse_bugfix_ids, parse_requirement_ids


@dataclass
class ContractReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_contracts(spec_dir: Path) -> ContractReport:
    r = ContractReport()
    p = spec_dir / "contracts.md"
    if not p.exists():
        r.warnings.append("contracts.md no existe; contract testing no esta habilitado para este spec")
        return r
    text = p.read_text(encoding="utf-8")
    placeholders = [x for x in ("[consumer]", "[provider]", "[request/event]", "[observable contract]", "[verification", "[1.1]") if x.lower() in text.lower()]
    if placeholders:
        r.errors.append("contracts.md contiene placeholders sin resolver: " + ", ".join(placeholders))
    blocks = re.split(r"(?=^## Contract C\d+)", text, flags=re.M)[1:]
    if not blocks:
        r.errors.append("contracts.md debe declarar al menos un `## Contract Cn`.")
        return r
    st = load_state(spec_dir)
    if st.get("kind") == "bugfix":
        source = spec_dir / "bugfix.md"
        criteria = parse_bugfix_ids(source.read_text(encoding="utf-8")) if source.exists() else set()
    else:
        source = spec_dir / "requirements.md"
        criteria = parse_requirement_ids(source.read_text(encoding="utf-8"))[1] if source.exists() else set()
    for block in blocks:
        title = block.splitlines()[0].strip()
        mreq = re.search(r"^- Requirements:\s*(.+)$", block, re.M | re.I)
        mver = re.search(r"^- Verification:\s*(.+)$", block, re.M | re.I)
        if not mreq:
            r.errors.append(f"{title}: falta Requirements")
        else:
            refs = {x.strip() for x in re.split(r"[,;]", mreq.group(1)) if x.strip()}
            bad = refs - criteria
            if bad:
                r.errors.append(f"{title}: referencias inexistentes: {', '.join(sorted(bad))}")
        if not mver or not mver.group(1).strip():
            r.errors.append(f"{title}: falta Verification ejecutable/rastreable")
    return r
