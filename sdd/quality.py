from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .parsers import parse_frontmatter

GATE_RE = re.compile(r"^\s*-\s*([A-Za-z][A-Za-z0-9 _-]*):\s*`([^`]+)`\s*$")


@dataclass
class GateResult:
    name: str
    command: str
    returncode: int
    stdout: str
    stderr: str

    @property
    def passed(self) -> bool:
        return self.returncode == 0


def parse_quality_gates(text: str) -> list[tuple[str, str]]:
    _, body = parse_frontmatter(text)
    in_section = False
    gates: list[tuple[str, str]] = []
    for line in body.splitlines():
        if line.startswith("## "):
            in_section = line.strip().lower() in {"## quality gates", "## quality gates (definition of done)"}
            continue
        if not in_section:
            continue
        m = GATE_RE.match(line)
        if not m:
            continue
        name, cmd = m.group(1).strip(), m.group(2).strip()
        if cmd.lower() in {"...", "n/a", "na", "none", "-"}:
            continue
        gates.append((name, cmd))
    return gates


def quality_gates_from_project(root: Path) -> list[tuple[str, str]]:
    tech = root / ".sdd" / "steering" / "tech.md"
    if not tech.exists():
        return []
    return parse_quality_gates(tech.read_text(encoding="utf-8"))


def run_gate(root: Path, name: str, command: str) -> GateResult:
    proc = subprocess.run(command, cwd=root, shell=True, capture_output=True, text=True)
    return GateResult(name, command, proc.returncode, proc.stdout, proc.stderr)
