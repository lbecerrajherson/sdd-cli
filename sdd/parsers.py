from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

TASK_RE = re.compile(r"^(?P<indent>\s*)-\s\[(?P<mark>[ xX])\]\s+(?:(?P<id>\d+(?:\.\d+)*)\.?\s+)?(?P<title>.*)$")
REQ_HEADING_RE = re.compile(r"^###\s+Requirement\s+(\d+)\b", re.IGNORECASE)
CRITERION_RE = re.compile(r"^\s*(\d+)\.\s+(.+)$")
DESIGN_ID_RE = re.compile(r"^###\s+(D\d+)\b", re.IGNORECASE)
REF_RE = re.compile(r"^\s*-?\s*_Requirements:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
DESIGN_REF_RE = re.compile(r"^\s*-?\s*_Design:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
EVIDENCE_RE = re.compile(r"^\s*-?\s*_Evidence:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
DEPENDS_RE = re.compile(r"^\s*-?\s*_Depends:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
WRITES_RE = re.compile(r"^\s*-?\s*_Writes:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
READS_RE = re.compile(r"^\s*-?\s*_Reads:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
TYPE_RE = re.compile(r"^\s*-?\s*_Type:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)
PROPERTIES_RE = re.compile(r"^\s*-?\s*_Properties:\s*(.+?)_\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass
class Task:
    line_no: int
    id: str
    mark: str
    title: str
    indent: int
    requirements: set[str] = field(default_factory=set)
    designs: set[str] = field(default_factory=set)
    evidence: list[str] = field(default_factory=list)
    depends_on: set[str] = field(default_factory=set)
    writes: list[str] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)
    properties: set[str] = field(default_factory=set)
    task_type: str = "slice"


def _scalar(value: str):
    v = value.strip()
    if not v:
        return ""
    if v.lower() in {"true", "false"}:
        return v.lower() == "true"
    try:
        if v.startswith(("[", "(", "'", '"')):
            return ast.literal_eval(v)
    except (ValueError, SyntaxError):
        pass
    return v.strip('"\'')


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    raw = text[4:end]
    body = text[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]
    meta: dict = {}
    for line in raw.splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        k, v = line.split(":", 1)
        meta[k.strip()] = _scalar(v)
    return meta, body


def parse_tasks(text: str) -> list[Task]:
    lines = text.splitlines()
    raw: list[Task] = []
    counter = 0
    for i, line in enumerate(lines):
        m = TASK_RE.match(line)
        if not m:
            continue
        counter += 1
        raw.append(Task(
            line_no=i,
            id=m.group("id") or str(counter),
            mark=m.group("mark").lower(),
            title=m.group("title").strip(),
            indent=len(m.group("indent").replace("\t", "    ")),
        ))
    for idx, task in enumerate(raw):
        start = task.line_no + 1
        # Metadata for a parent slice commonly appears after its indented subtasks.
        # Its block therefore ends at the next checkbox at the same or a lower indent.
        end = len(lines)
        for later in raw[idx + 1 :]:
            if later.indent <= task.indent:
                end = later.line_no
                break
        block = "\n".join(lines[start:end])
        task.requirements = parse_reference_values(block, REF_RE)
        task.designs = {x.upper() for x in parse_reference_values(block, DESIGN_REF_RE)}
        task.evidence = parse_evidence_values(block)
        task.depends_on = {x for x in parse_reference_values(block, DEPENDS_RE) if x.lower() not in {"none", "n/a", "-"}}
        task.writes = parse_csv_values(block, WRITES_RE)
        task.reads = parse_csv_values(block, READS_RE)
        task.properties = {x.upper() for x in parse_reference_values(block, PROPERTIES_RE)}
        types = parse_reference_values(block, TYPE_RE)
        if types:
            task.task_type = sorted(types)[0].lower()
    return raw


def set_task_mark(text: str, tid: str, new_mark: str) -> tuple[str, bool]:
    lines = text.splitlines()
    had_nl = text.endswith("\n")
    target = next((t for t in parse_tasks(text) if t.id == tid), None)
    if not target:
        return text, False
    lines[target.line_no] = re.sub(r"\[[ xX]\]", f"[{new_mark}]", lines[target.line_no], count=1)
    out = "\n".join(lines)
    return out + ("\n" if had_nl else ""), True


def parse_requirement_ids(text: str) -> tuple[set[str], set[str]]:
    reqs: set[str] = set()
    criteria: set[str] = set()
    current: str | None = None
    in_acceptance = False
    for line in text.splitlines():
        h = REQ_HEADING_RE.match(line)
        if h:
            current = h.group(1)
            reqs.add(current)
            in_acceptance = False
            continue
        if line.strip().lower().startswith("#### acceptance criteria"):
            in_acceptance = True
            continue
        if line.startswith("### ") and not h:
            current = None
            in_acceptance = False
        if current and in_acceptance:
            c = CRITERION_RE.match(line)
            if c:
                criteria.add(f"{current}.{c.group(1)}")
    return reqs, criteria



def parse_bugfix_ids(text: str) -> set[str]:
    ids: set[str] = set()
    section = None
    prefixes = {"## current behavior": "C", "## expected behavior": "E", "## unchanged behavior": "U"}
    for line in text.splitlines():
        stripped = line.strip().lower()
        if stripped in prefixes:
            section = prefixes[stripped]
            continue
        if line.startswith("## ") and stripped not in prefixes:
            section = None
        if section:
            m = CRITERION_RE.match(line)
            if m:
                ids.add(f"{section}{m.group(1)}")
    return ids

def parse_reference_values(text: str, regex=REF_RE) -> set[str]:
    refs: set[str] = set()
    for match in regex.finditer(text):
        for token in re.split(r"[,;\s]+", match.group(1).strip()):
            token = token.strip().strip(".,")
            if token:
                refs.add(token)
    return refs


def parse_design_decisions(text: str) -> dict[str, set[str]]:
    lines = text.splitlines()
    decisions: dict[str, set[str]] = {}
    current: str | None = None
    block: list[str] = []
    def flush():
        if current:
            decisions[current] = parse_reference_values("\n".join(block), REF_RE)
    for line in lines:
        m = DESIGN_ID_RE.match(line)
        if m:
            flush()
            current = m.group(1).upper()
            block = []
        elif current:
            block.append(line)
    flush()
    return decisions


def parse_csv_values(text: str, regex) -> list[str]:
    values: list[str] = []
    for match in regex.finditer(text):
        values.extend([v.strip() for v in match.group(1).split(",") if v.strip() and v.strip().lower() not in {"none", "n/a", "-"}])
    return values


def parse_evidence_values(text: str) -> list[str]:
    values: list[str] = []
    for match in EVIDENCE_RE.finditer(text):
        values.extend([v.strip() for v in match.group(1).split(",") if v.strip()])
    return values


def duplicate_task_ids(tasks: list[Task]) -> set[str]:
    seen: set[str] = set()
    dupes: set[str] = set()
    for t in tasks:
        if t.id in seen:
            dupes.add(t.id)
        seen.add(t.id)
    return dupes
