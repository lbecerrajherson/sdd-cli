from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path

from .parsers import Task, parse_tasks


@dataclass
class PlanReport:
    errors: list[str] = field(default_factory=list)
    waves: list[list[str]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _root_tasks(tasks: list[Task]) -> list[Task]:
    return [t for t in tasks if t.indent == 0]


def _overlap(a: str, b: str) -> bool:
    # Conservative: exact/glob match in either direction and common static prefix.
    if a == b or fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a):
        return True
    pa = a.split("*")[0].rstrip("/")
    pb = b.split("*")[0].rstrip("/")
    return bool(pa and pb and (pa.startswith(pb + "/") or pb.startswith(pa + "/")))


def build_plan(tasks: list[Task]) -> PlanReport:
    r = PlanReport()
    roots = _root_tasks(tasks)
    ids = {t.id for t in roots}
    deps = {t.id: set(t.depends_on) for t in roots}
    for tid, ds in deps.items():
        missing = ds - ids
        if missing:
            r.errors.append(f"task {tid}: Depends referencia slices inexistentes: {', '.join(sorted(missing))}")
        if tid in ds:
            r.errors.append(f"task {tid}: no puede depender de si misma")
    if r.errors:
        return r
    remaining = set(ids)
    done: set[str] = set()
    taskmap = {t.id: t for t in roots}
    while remaining:
        candidates = sorted(t for t in remaining if deps[t] <= done)
        if not candidates:
            r.errors.append("dependency graph contiene un ciclo")
            return r
        wave: list[str] = []
        for tid in candidates:
            t = taskmap[tid]
            conflict = False
            for chosen in wave:
                other = taskmap[chosen]
                for p in t.writes:
                    for q in other.writes:
                        if _overlap(p, q):
                            r.conflicts.append(f"{tid} <-> {chosen}: write overlap {p} / {q}")
                            conflict = True
                            break
                    if conflict:
                        break
                if conflict:
                    break
            if not conflict:
                wave.append(tid)
        if not wave:
            # Serialize the first candidate if every candidate conflicts.
            wave = [candidates[0]]
        r.waves.append(wave)
        remaining -= set(wave)
        done |= set(wave)
    return r


def plan_from_file(path: Path) -> PlanReport:
    return build_plan(parse_tasks(path.read_text(encoding="utf-8")))


def runnable_slices(tasks: list[Task]) -> tuple[list[Task], list[str]]:
    """Return a maximal conservative non-conflicting set of currently runnable root slices."""
    roots = _root_tasks(tasks)
    by_id = {t.id: t for t in roots}
    done = {t.id for t in roots if t.mark == "x"}
    candidates = [t for t in roots if t.mark != "x" and t.depends_on <= done]
    selected: list[Task] = []
    conflicts: list[str] = []
    for t in sorted(candidates, key=lambda x: x.id):
        collision = False
        for other in selected:
            for p in t.writes:
                for q in other.writes:
                    if _overlap(p, q):
                        conflicts.append(f"{t.id} <-> {other.id}: write overlap {p} / {q}")
                        collision = True
                        break
                if collision:
                    break
            if collision:
                break
        if not collision:
            selected.append(t)
    return selected, conflicts
