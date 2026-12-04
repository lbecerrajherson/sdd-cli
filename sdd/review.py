from __future__ import annotations

from pathlib import Path

from .core import atomic_write_text, now_iso, sha256_file, code_fingerprint


def review_packet(root: Path, spec_dir: Path, phase: str) -> str:
    return f"""# Paquete de Review Independiente — {spec_dir.name}

Target: {phase}

Actúa como reviewer independiente y adversarial cuando corresponda. No asumas que el autor/implementador está en lo correcto.
Lee steering, ADRs y artifacts de la spec. Para implementation inspecciona diff real, tests y evidencia.
Clasifica findings como BLOCKER, MAJOR, MINOR o NOTE. Revisa correctness, acceptance criteria, regresión, seguridad, arquitectura, mantenibilidad, observabilidad, fallos y trazabilidad.
Intenta romper los supuestos relevantes; distingue preferencias de defectos reales.
No modifiques approvals. Devuelve un veredicto conciso: APPROVE o CHANGES_REQUIRED, con evidencia. Responde en español.
"""


def record_review(root: Path, spec_dir: Path, phase: str, verdict: str, reviewer: str, notes: str) -> Path:
    d = spec_dir / "reviews"; d.mkdir(exist_ok=True)
    artifact = spec_dir / f"{phase}.md"
    target_hash = sha256_file(artifact) if artifact.exists() else code_fingerprint(root)
    path = d / f"{phase}.md"
    text = f"""# Review — {phase}\n\n- Verdict: {verdict}\n- Reviewer: {reviewer}\n- Reviewed at: {now_iso()}\n- Target hash: {target_hash}\n\n## Findings\n\n{notes.strip() or 'No findings recorded.'}\n"""
    atomic_write_text(path, text)
    return path


def review_is_current(root: Path, spec_dir: Path, phase: str = "implementation") -> tuple[bool, str]:
    path = spec_dir / "reviews" / f"{phase}.md"
    if not path.exists():
        return False, "review missing"
    text = path.read_text(encoding="utf-8")
    import re
    verdict = re.search(r"^- Verdict:\s*(.+)$", text, re.M | re.I)
    target = re.search(r"^- Target hash:\s*(.+)$", text, re.M | re.I)
    if not verdict or verdict.group(1).strip().upper() != "APPROVE":
        return False, "review verdict is not APPROVE"
    current = sha256_file(spec_dir / f"{phase}.md") if (spec_dir / f"{phase}.md").exists() else code_fingerprint(root)
    if not target or target.group(1).strip() != str(current):
        return False, "review target changed"
    return True, "current"
