from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, templates as T
from .adapters.codex import codex_available, hooks_feature_disabled, merge_hooks_json, remove_hooks_json
from .core import (
    PHASES, SCHEMA_VERSION, approval_is_current, artifact_hashes, atomic_save_json,
    atomic_write_text, code_fingerprint, find_project_root, git_info, invalidate_verification,
    load_state, new_state, now_iso, save_state, sha256_file, slugify, spec_lock,
    verification_is_current,
)
from .hooks import guard_main, post_tool_main, session_start_main
from .intelligence import (
    add_research_source, analyze_spec_dir, industry_research_prompt,
    parse_research_sources, record_semantic_analysis, semantic_analysis_current,
)
from .planning import plan_from_file, runnable_slices
from .correctness import validate_correctness
from .contracts import validate_contracts
from .drift import dependency_fingerprint, drift_report
from .review import review_packet, record_review, review_is_current
from .adapters.claude import (
    CLAUDE_BEGIN, merge_claude_md, merge_claude_settings, remove_claude_md, remove_claude_settings,
)
from .adapters.opencode import merge_opencode_config, opencode_guard_plugin, remove_opencode_config
from .parsers import parse_bugfix_ids, parse_design_decisions, parse_frontmatter, parse_requirement_ids, parse_tasks, set_task_mark
from .quality import quality_gates_from_project, run_gate
from .validation import ValidationReport, lint_bugfix, lint_design, lint_requirements, lint_tasks, validate_spec
from .project import load_project, profile_policy, refresh_visual_state
from .regression import check_regression
from .ui import UI, NextAction
from .v3_commands import (
    cmd_init_v3, cmd_root_status, cmd_status, cmd_project_show, cmd_project_health, cmd_project_profile, cmd_project_domain,
    cmd_steering_status_v3, cmd_steering_analyze_v3, cmd_steering_refine_v3, cmd_steering_validate_v3, cmd_steering_diff_v3, cmd_steering_confirm_v3,
    cmd_spec_refine_v3, cmd_spec_status_v3, cmd_spec_workflow_v3,
    cmd_task_analyze_v3, cmd_task_refine_v3, cmd_task_validate_v3, cmd_task_status_v3, cmd_task_start_v3, cmd_task_check_v3, cmd_task_complete_v3, cmd_task_waves_v3,
    cmd_regression_baseline, cmd_regression_check, cmd_regression_status, cmd_coherence, cmd_impact,
    cmd_decision_new, cmd_decision_list, cmd_decision_show, cmd_decision_analyze, cmd_decision_accept, cmd_decision_reject, cmd_decision_supersede,
    cmd_risk_add, cmd_risk_list, cmd_risk_show, cmd_risk_update,
    cmd_integration_add, cmd_integration_list, cmd_integration_show, cmd_integration_validate,
    cmd_assumption_add, cmd_assumption_list, cmd_assumption_update, cmd_debt_add, cmd_waiver_add, cmd_waiver_list,
    cmd_release_readiness, cmd_release_create, cmd_release_show, cmd_config_show, cmd_config_set, cmd_related, cmd_why,
    cmd_adapter_list_v3, cmd_adapter_sync_v3, cmd_task_next_v3,
    cmd_research_check_v3, cmd_research_refresh_v3, cmd_integration_analyze_v3, cmd_risk_analyze_v3,
    cmd_intelligence_project_status, cmd_explain, cmd_context,
)


def _die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def _root(create_ok: bool = False) -> Path:
    try:
        return find_project_root(create_ok=create_ok)
    except FileNotFoundError as e:
        _die(str(e))
    raise AssertionError


def _spec_dir(root: Path, name: str) -> Path:
    p = root / ".sdd" / "specs" / slugify(name)
    if not p.is_dir():
        _die(f"No existe el spec '{slugify(name)}'. Usa `sdd spec list`.")
    return p


def _human_ui(args) -> UI:
    return UI(json_mode=getattr(args, "json", False), quiet=getattr(args, "quiet", False), no_color=getattr(args, "no_color", False))


def _print_report(report: ValidationReport) -> None:
    for e in report.errors:
        print(f"ERROR: {e}")
    for w in report.warnings:
        print(f"WARN:  {w}")


def _aggregate_hash(spec_dir: Path, names: list[str]) -> str:
    import hashlib, re
    h = hashlib.sha256()
    for name in names:
        p = spec_dir / name
        h.update(name.encode() + b"\0")
        if p.exists() and name == "tasks.md":
            # Task completion marks are runtime state, not a plan change.
            text = re.sub(r"- \[[xX ]\]", "- [ ]", p.read_text(encoding="utf-8"))
            h.update(text.encode("utf-8"))
        else:
            h.update((sha256_file(p) or "missing").encode() + b"\0")
    return h.hexdigest()


def _quick_approval_current(spec_dir: Path, state: dict) -> bool:
    app = state.get("approvals", {}).get("quick", {})
    if not app.get("approved"):
        return False
    return app.get("hash") == _aggregate_hash(spec_dir, ["requirements.md", "design.md", "tasks.md"])


def _require_current_approvals(spec_dir: Path, state: dict) -> None:
    kind = state.get("kind", "feature")
    workflow = state.get("workflow", "requirements-first")
    if kind == "bugfix":
        if not approval_is_current(spec_dir, state, "bugfix"):
            _die("Bugfix analysis no esta aprobado o cambio desde su aprobacion.")
        if not approval_is_current(spec_dir, state, "design"):
            _die("Design no esta aprobado o cambio desde su aprobacion.")
        return
    if workflow == "quick":
        if not _quick_approval_current(spec_dir, state):
            _die("Quick Spec no esta aprobado o alguno de sus artifacts cambio.")
        return
    if not approval_is_current(spec_dir, state, "requirements"):
        _die("Requirements no estan aprobados o cambiaron desde su aprobacion.")
    if not approval_is_current(spec_dir, state, "design"):
        _die("Design no esta aprobado o cambio desde su aprobacion.")


def _human_ack(args, what: str) -> None:
    if getattr(args, "human_ack", False):
        return
    if not sys.stdin.isatty():
        _die(
            f"La aprobacion de {what} requiere una accion humana interactiva. "
            f"Revisa el artifact y ejecuta de nuevo con --human-ack si TU lo aprobaste."
        )
    answer = input(f"Aprobacion HUMANA requerida para {what}. Escribe APPROVE para continuar: ").strip()
    if answer != "APPROVE":
        _die("Aprobacion cancelada.")


def _sync_agents_md(root: Path) -> Path:
    sdir = root / ".sdd" / "steering"
    sections: list[str] = []
    if sdir.is_dir():
        for fpath in sorted(sdir.glob("*.md")):
            raw = fpath.read_text(encoding="utf-8")
            meta, body = parse_frontmatter(raw)
            inclusion = str(meta.get("inclusion", "always"))
            rel = fpath.relative_to(root).as_posix()
            if inclusion == "always":
                sections.append(f"### {fpath.stem}\n\n{body.strip()}\n")
            elif inclusion == "fileMatch":
                pattern = meta.get("fileMatchPattern", "**/*")
                sections.append(
                    f"### {fpath.stem} (conditional)\n\nBefore modifying files matching `{pattern}`, read `{rel}` and follow it.\n"
                )
            elif inclusion == "auto":
                desc = meta.get("description", f"Guidance in {rel}")
                sections.append(
                    f"### {fpath.stem} (auto-like)\n\nWhen this work is relevant - {desc} - read `{rel}` before acting.\n"
                )
            else:
                sections.append(f"### {fpath.stem} (manual)\n\nRead `{rel}` only when the user explicitly requests that guidance.\n")
    hooks_enabled = (root / ".codex" / "hooks.json").exists()
    block = T.agents_block(sections, ".sdd/specs", hooks_enabled)
    path = root / "AGENTS.md"
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if T.AGENTS_BEGIN in existing and T.AGENTS_END in existing:
        a = existing.index(T.AGENTS_BEGIN)
        b = existing.index(T.AGENTS_END) + len(T.AGENTS_END)
        new = existing[:a] + block + existing[b:]
    elif existing.strip():
        new = existing.rstrip() + "\n\n" + block + "\n"
    else:
        new = block + "\n"
    atomic_write_text(path, new)
    return path


# init / steering

def cmd_init(args) -> None:
    return cmd_init_v3(args)

def cmd_steering_init(args) -> None:
    root = _root()
    sdir = root / ".sdd" / "steering"
    sdir.mkdir(parents=True, exist_ok=True)
    files = {
        "product.md": T.product_md(),
        "tech.md": T.tech_md(),
        "structure.md": T.structure_md(),
        "security.md": T.security_md(),
        "observability.md": T.observability_md(),
    }
    for name, content in files.items():
        path = sdir / name
        if path.exists():
            print(f"sin cambios: {path.relative_to(root)}")
        else:
            atomic_write_text(path, content)
            print(f"creado: {path.relative_to(root)}")
    print("Completa estos archivos con datos reales; despues ejecuta `sdd steering sync`.")


def cmd_steering_add(args) -> None:
    root = _root()
    path = root / ".sdd" / "steering" / f"{slugify(args.name)}.md"
    if path.exists() and not args.force:
        _die(f"Ya existe {path.relative_to(root)}. Usa --force si realmente quieres reemplazarlo.")
    atomic_write_text(path, T.custom_steering_md(args.name, args.inclusion, args.pattern, args.description))
    print(f"creado: {path.relative_to(root)}")


def cmd_steering_sync(args) -> None:
    print(f"actualizado: {_sync_agents_md(_root())}")


# spec lifecycle

def cmd_spec_new(args) -> None:
    root = _root()
    name = slugify(args.name)
    spec_dir = root / ".sdd" / "specs" / name
    if spec_dir.exists():
        _die(f"Ya existe el spec '{name}'.")
    kind = getattr(args, "type", "feature")
    workflow = getattr(args, "workflow", "requirements-first")
    if kind == "bugfix":
        workflow = "bugfix"
    if workflow == "quick" and kind != "feature":
        _die("Quick workflow solo aplica a feature specs.")
    project = load_project(root)
    policy = profile_policy(project)
    requested_research = getattr(args, "research", None)
    requested_review = getattr(args, "review", None)
    requested_intelligence = getattr(args, "intelligence", None)
    research_policy = requested_research or ("required" if project.get("profile") == "high-assurance" else "recommended")
    min_review = policy.get("independent_review", "recommended")
    if min_review == "required" and requested_review not in {None, "required"}:
        _die(f"Profile {project.get('profile')} exige independent review. Usa un waiver explícito si necesitas una excepción; no se puede bajar con --review.")
    review_policy = "required" if min_review == "required" else (requested_review or min_review)
    min_intel = policy.get("intelligence", "recommended")
    if min_intel == "required" and requested_intelligence not in {None, "required"}:
        _die(f"Profile {project.get('profile')} exige project intelligence/semantic review; no se puede bajar con --intelligence.")
    intelligence_policy = "required" if min_intel == "required" else (requested_intelligence or min_intel)
    if project.get("profile") == "high-assurance" and requested_research not in {None, "required"}:
        _die("Profile high-assurance exige research current cuando aplica; --research no puede bajar el mínimo.")
    idea = getattr(args, "idea", "") or ""
    spec_dir.mkdir(parents=True)
    atomic_write_text(spec_dir / "discovery.md", T.discovery_md(name, idea))
    atomic_write_text(spec_dir / "research.md", T.research_md(name))
    atomic_write_text(spec_dir / "regression.md", T.regression_md(name))
    if kind == "bugfix":
        atomic_write_text(spec_dir / "bugfix.md", T.bugfix_locked_md(name))
    else:
        atomic_write_text(spec_dir / "requirements.md", T.requirements_locked_md(name))
    atomic_write_text(spec_dir / "design.md", T.design_locked_md(name))
    atomic_write_text(spec_dir / "tasks.md", T.tasks_locked_md(name))
    state = new_state(name, kind=kind, workflow=workflow, start_phase="discovery", research_policy=research_policy, review_policy=review_policy, intelligence_policy=intelligence_policy)
    state["steering_baseline"] = (project.get("steering", {}).get("baseline") or {}).get("id")
    atomic_save_json(spec_dir / "spec.json", state)
    try: refresh_visual_state(root)
    except Exception: pass
    print(f"Spec '{name}' creado. kind={kind}, workflow={workflow}, fase=discovery")
    actions = [NextAction(f"Completar `.sdd/specs/{name}/discovery.md` con el problema, alcance, riesgos y preguntas reales.", None, "required")]
    if intelligence_policy == "required":
        actions.append(NextAction("Ejecutar el análisis semántico requerido sobre discovery.", f"sdd intelligence prompt {name} --phase discovery", "required"))
    actions.append(NextAction("Comprobar readiness de discovery antes de avanzar.", f"sdd spec readiness {name}", "required"))
    if intelligence_policy != "required":
        actions.append(NextAction("Pedir revisión semántica adicional si aporta valor.", f"sdd intelligence prompt {name} --phase discovery", "optional", optional=True))
    _human_ui(args).next_steps(actions)


def _active_specs(root: Path) -> list[Path]:
    d = root / ".sdd" / "specs"
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_dir() and p.name != "_archived")


def cmd_spec_list(args) -> None:
    root = _root()
    if args.archived:
        d = root / ".sdd" / "specs" / "_archived"
        items = sorted(p for p in d.iterdir() if p.is_dir()) if d.is_dir() else []
        if not items:
            print("No hay specs archivados.")
        for p in items:
            print(f"- {p.name} (archived)")
        return
    items = _active_specs(root)
    if not items:
        print("No hay specs activos.")
    for p in items:
        try:
            st = load_state(p)
            print(f"- {p.name}: {st.get('phase', '?')}")
        except ValueError:
            print(f"- {p.name}: INVALID STATE")


def _status_one(root: Path, spec_dir: Path) -> None:
    state = load_state(spec_dir)
    req_current = approval_is_current(spec_dir, state, "requirements")
    des_current = approval_is_current(spec_dir, state, "design")
    tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8")) if (spec_dir / "tasks.md").exists() else []
    done = sum(t.mark == "x" for t in tasks)
    verified_current, stale = verification_is_current(root, spec_dir, state, check_code=state.get("verification", {}).get("status") == "passed")
    print(f"{spec_dir.name}")
    print(f"  kind/workflow: {state.get('kind', 'feature')}/{state.get('workflow', 'requirements-first')}")
    print(f"  phase: {state.get('phase')}")
    intel = state.get("intelligence", {})
    print(f"  readiness: {intel.get('readiness', 'unknown')}" + (f" (score={intel.get('score')})" if intel.get('score') is not None else ""))
    print(f"  requirements approval: {'current' if req_current else ('stale' if state.get('approvals', {}).get('requirements', {}).get('approved') else 'pending')}")
    print(f"  design approval: {'current' if des_current and req_current else ('stale' if state.get('approvals', {}).get('design', {}).get('approved') else 'pending')}")
    if tasks:
        print(f"  tasks: {done}/{len(tasks)} done")
    status = state.get("verification", {}).get("status", "never")
    if status == "passed":
        print(f"  verification: {'current' if verified_current else 'STALE'}")
        for reason in stale:
            print(f"    - {reason}")
    else:
        print(f"  verification: {status}")


def cmd_spec_status(args) -> None:
    root = _root()
    if args.name:
        _status_one(root, _spec_dir(root, args.name))
    else:
        for p in _active_specs(root):
            _status_one(root, p)



def _print_analysis(report) -> None:
    for x in getattr(report, "errors", []): print(f"ERROR: {x}")
    for x in getattr(report, "warnings", []): print(f"WARN:  {x}")
    for x in getattr(report, "suggestions", []): print(f"SUGGEST: {x}")
    for x in getattr(report, "facts", []): print(f"INFO: {x}")
    if hasattr(report, "score"):
        print(f"score: {report.score()}/100")


def _require_semantic_analysis(spec_dir: Path, state: dict, phase: str) -> None:
    if state.get("intelligence_policy", "required") != "required":
        return
    ok, reason = semantic_analysis_current(spec_dir, phase)
    if not ok:
        _die(f"Analisis semantico requerido para {phase}: {reason}. Usa `sdd intelligence prompt` y registra el resultado con `sdd intelligence record`.")


def cmd_spec_readiness(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    state = load_state(spec_dir)
    report = analyze_spec_dir(spec_dir, "discovery", state.get("research_policy", "recommended"))
    _print_analysis(report)
    state.setdefault("intelligence", {})["last_analysis_at"] = now_iso()
    state["intelligence"]["score"] = report.score()
    if not report.ok:
        state["intelligence"]["readiness"] = "blocked"
        save_state(spec_dir, state)
        _die("Discovery NO esta listo. Resuelve errores/preguntas antes de avanzar.")
    if state.get("intelligence_policy", "required") == "required":
        ok, reason = semantic_analysis_current(spec_dir, "discovery")
        if not ok:
            state["intelligence"]["readiness"] = "semantic-review-required"
            save_state(spec_dir, state)
            _die("Discovery estructuralmente listo, pero falta analisis semantico current: " + reason)
    state["intelligence"]["readiness"] = "ready"
    save_state(spec_dir, state)
    print("READY FOR NEXT SPEC PHASE")
    _human_ui(args).next_steps([NextAction("Avanzar a la siguiente fase de la spec.", f"sdd spec advance {spec_dir.name}", "required")])


def cmd_spec_analyze(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    state = load_state(spec_dir)
    phase = args.phase or state.get("phase", "discovery")
    if phase in {"bugfix", "quick", "tasks", "implementation"}:
        # deterministic full validation where it is more useful than a phase-only heuristic
        report = validate_spec(spec_dir, strict=False)
        _print_report(report)
        if not report.ok: _die("Analisis detecto incoherencias estructurales.")
        print("Analisis estructural OK. La revisión semántica por agente sigue disponible cuando aporte valor.")
        next_cmd = f"sdd task validate {spec_dir.name}" if phase == "tasks" else f"sdd task status {spec_dir.name}" if phase == "implementation" else f"sdd spec approve {phase} {spec_dir.name} --human-ack"
        _human_ui(args).next_steps([NextAction("Continuar con el gate natural de esta fase.", next_cmd, "required")])
        return
    report = analyze_spec_dir(spec_dir, phase, state.get("research_policy", "recommended"))
    _print_analysis(report)
    state.setdefault("intelligence", {})["last_analysis_at"] = now_iso()
    state["intelligence"]["score"] = report.score()
    save_state(spec_dir, state)
    if not report.ok:
        _die("Analisis detecto problemas bloqueantes.")
    print("Analisis determinista OK; revisa warnings y usa revisión semántica cuando corresponda.")
    if phase == "discovery":
        actions = [NextAction("Comprobar readiness antes de avanzar.", f"sdd spec readiness {spec_dir.name}", "required")]
    elif phase in {"requirements", "design"}:
        actions = [NextAction(f"Aprobar {phase} solo después de la revisión humana.", f"sdd spec approve {phase} {spec_dir.name} --human-ack", "required")]
    else:
        actions = [NextAction("Consultar el estado de la spec.", f"sdd spec status {spec_dir.name}", "current")]
    _human_ui(args).next_steps(actions)


def cmd_spec_advance(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        phase = state.get("phase")
        workflow = state.get("workflow", "requirements-first")
        kind = state.get("kind", "feature")
        if phase == "discovery":
            report = analyze_spec_dir(spec_dir, "discovery", state.get("research_policy", "recommended"))
            _print_analysis(report)
            if not report.ok:
                _die("No se puede avanzar: discovery no supera readiness.")
            _require_semantic_analysis(spec_dir, state, "discovery")
            state.setdefault("intelligence", {}).update({"readiness": "ready", "score": report.score(), "last_analysis_at": now_iso()})
            if kind == "bugfix":
                atomic_write_text(spec_dir / "bugfix.md", T.bugfix_md(spec_dir.name))
                state["phase"] = "bugfix"
                msg = "Bugfix analysis desbloqueado."
            elif workflow == "design-first":
                atomic_write_text(spec_dir / "design.md", T.design_md(spec_dir.name))
                state["phase"] = "design"
                msg = "Design-first: design draft desbloqueado. Tras analizarlo, ejecuta `sdd spec advance` para derivar requirements."
            elif workflow == "quick":
                atomic_write_text(spec_dir / "requirements.md", T.requirements_md(spec_dir.name))
                atomic_write_text(spec_dir / "design.md", T.design_md(spec_dir.name))
                atomic_write_text(spec_dir / "tasks.md", T.tasks_md(spec_dir.name))
                state["phase"] = "quick"
                msg = "Quick Spec desbloqueado: completa requirements/design/tasks y solicita una unica aprobacion humana `sdd spec approve quick`."
            else:
                atomic_write_text(spec_dir / "requirements.md", T.requirements_md(spec_dir.name))
                state["phase"] = "requirements"
                msg = "Requirements desbloqueados."
            save_state(spec_dir, state)
            print(msg)
            return
        if workflow == "design-first" and phase == "design" and not state.get("approvals", {}).get("requirements", {}).get("approved"):
            design_report = analyze_spec_dir(spec_dir, "design", state.get("research_policy", "recommended"))
            _print_analysis(design_report)
            if not design_report.ok:
                _die("Design draft tiene problemas bloqueantes.")
            _require_semantic_analysis(spec_dir, state, "design")
            req = spec_dir / "requirements.md"
            if not req.exists() or T.LOCK_MARK in req.read_text(encoding="utf-8"):
                atomic_write_text(req, T.requirements_md(spec_dir.name))
            state["phase"] = "requirements"
            save_state(spec_dir, state)
            print("Design-first: requirements desbloqueados para derivarlos del design. Luego aprueba requirements y finalmente reconcilia/aprueba design.")
            return
        _die(f"No hay transicion `advance` valida desde phase={phase}, workflow={workflow}.")

def cmd_spec_approve(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        kind = state.get("kind", "feature")
        workflow = state.get("workflow", "requirements-first")
        phase = args.phase

        if phase == "quick":
            if workflow != "quick":
                _die("`approve quick` solo aplica a Quick Specs.")
            report = validate_spec(spec_dir, strict=True)
            _print_report(report)
            if not report.ok:
                _die("Quick Spec NO aprobado: requirements/design/tasks no son coherentes.")
            _require_semantic_analysis(spec_dir, state, "quick")
            _human_ack(args, "quick spec completo")
            state["approvals"]["quick"] = {"approved": True, "approved_at": now_iso(), "hash": _aggregate_hash(spec_dir, ["requirements.md", "design.md", "tasks.md"])}
            state["phase"] = "tasks"
            invalidate_verification(state, "quick spec approved/re-approved")
            save_state(spec_dir, state)
            print("Quick Spec aprobado por humano.")
            _human_ui(args).next_steps([NextAction("Validar el plan antes de implementar.", f"sdd task validate {spec_dir.name}", "required")])
            return

        if phase == "bugfix":
            if kind != "bugfix":
                _die("`approve bugfix` solo aplica a Bugfix Specs.")
            text = (spec_dir / "bugfix.md").read_text(encoding="utf-8")
            report = lint_bugfix(text); _print_report(report)
            if not report.ok:
                _die("Bugfix analysis NO aprobado: corrige reproduccion/comportamientos/unchanged behavior.")
            _require_semantic_analysis(spec_dir, state, "bugfix")
            _human_ack(args, "bugfix analysis")
            state["approvals"]["bugfix"] = {"approved": True, "approved_at": now_iso(), "hash": sha256_file(spec_dir / "bugfix.md")}
            state["approvals"]["design"] = {"approved": False, "approved_at": None, "hash": None}
            state["phase"] = "design"
            invalidate_verification(state, "bugfix analysis re-approved")
            atomic_write_text(spec_dir / "design.md", T.bugfix_design_md(spec_dir.name))
            save_state(spec_dir, state)
            print("Bugfix analysis aprobado. Design desbloqueado para root cause/fix design/regression strategy.")
            _human_ui(args).next_steps([NextAction("Completar y analizar el design del bugfix.", f"sdd spec analyze {spec_dir.name} --phase design", "required")])
            return

        if phase == "requirements":
            if kind == "bugfix":
                _die("Bugfix Specs usan `sdd spec approve bugfix`, no requirements.")
            text = (spec_dir / "requirements.md").read_text(encoding="utf-8")
            report = lint_requirements(text)
            intel = analyze_spec_dir(spec_dir, "requirements", state.get("research_policy", "recommended"))
            _print_report(report); _print_analysis(intel)
            if not report.ok or not intel.ok:
                _die("Requirements NO aprobados: corrige calidad/coherencia primero.")
            _require_semantic_analysis(spec_dir, state, "requirements")
            _human_ack(args, "requirements")
            h = sha256_file(spec_dir / "requirements.md")
            state["approvals"]["requirements"] = {"approved": True, "approved_at": now_iso(), "hash": h}
            state["approvals"]["design"] = {"approved": False, "approved_at": None, "hash": None}
            state["phase"] = "design"
            invalidate_verification(state, "requirements re-approved")
            design_path = spec_dir / "design.md"
            if workflow != "design-first" and (not design_path.exists() or T.LOCK_MARK in design_path.read_text(encoding="utf-8")):
                atomic_write_text(design_path, T.design_md(spec_dir.name))
            elif workflow == "design-first":
                print("Design-first: reconcilia el design draft con los requirements aprobados y agrega trazabilidad _Requirements: ..._.")
            tasks_path = spec_dir / "tasks.md"
            if not tasks_path.exists(): atomic_write_text(tasks_path, T.tasks_locked_md(spec_dir.name))
            save_state(spec_dir, state)
            print("Requirements aprobados por humano. Design queda como siguiente gate.")
            _human_ui(args).next_steps([NextAction("Completar y analizar design.", f"sdd spec analyze {spec_dir.name} --phase design", "required")])
            return

        if phase == "design":
            if kind == "bugfix":
                if not approval_is_current(spec_dir, state, "bugfix"):
                    _die("No puedes aprobar design: bugfix analysis no esta aprobado/current.")
                criteria = parse_bugfix_ids((spec_dir / "bugfix.md").read_text(encoding="utf-8"))
            else:
                if not approval_is_current(spec_dir, state, "requirements"):
                    _die("No puedes aprobar design: requirements no estan aprobados/current.")
                _, criteria = parse_requirement_ids((spec_dir / "requirements.md").read_text(encoding="utf-8"))
            text = (spec_dir / "design.md").read_text(encoding="utf-8")
            report = lint_design(text, criteria)
            intel = analyze_spec_dir(spec_dir, "design", state.get("research_policy", "recommended"))
            _print_report(report); _print_analysis(intel)
            if not report.ok or not intel.ok:
                _die("Design NO aprobado: corrige calidad/trazabilidad/coherencia.")
            _require_semantic_analysis(spec_dir, state, "design")
            _human_ack(args, "design")
            state["approvals"]["design"] = {"approved": True, "approved_at": now_iso(), "hash": sha256_file(spec_dir / "design.md")}
            state["phase"] = "tasks"
            invalidate_verification(state, "design re-approved")
            tasks_path = spec_dir / "tasks.md"
            if not tasks_path.exists() or T.LOCK_MARK in tasks_path.read_text(encoding="utf-8"):
                atomic_write_text(tasks_path, T.tasks_md(spec_dir.name))
            save_state(spec_dir, state)
            print("Design aprobado por humano. Tasks desbloqueadas.")
            _human_ui(args).next_steps([NextAction("Planificar/analizar slices verticales.", f"sdd task plan {spec_dir.name}", "required"), NextAction("Validar el plan cuando esté listo.", f"sdd task validate {spec_dir.name}", "required")])
            return

        _die(f"Approval phase no soportada: {phase}")


def cmd_spec_validate(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    report = validate_spec(spec_dir, strict=args.strict)
    if args.strict:
        for fname in ("design.md", "tasks.md"):
            p = spec_dir / fname
            if not p.exists() or T.LOCK_MARK in p.read_text(encoding="utf-8"):
                report.errors.append(f"{fname} debe estar desbloqueado para validacion strict")
    _print_report(report)
    if not report.ok:
        _die("Validacion SDD fallida.")
    print("Validacion SDD OK: calidad minima + trazabilidad consistente.")
    _human_ui(args).next_steps([NextAction("Revisar/validar el plan de slices antes de iniciar código.", f"sdd task validate {spec_dir.name}", "required")])


def cmd_spec_start(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        _require_current_approvals(spec_dir, state)
        project = load_project(root)
        current_stg = (project.get("steering", {}).get("baseline") or {}).get("id")
        spec_stg = state.get("steering_baseline")
        if spec_stg and current_stg and spec_stg != current_stg:
            _die(f"Verify bloqueado: steering baseline cambio ({spec_stg} -> {current_stg}). Ejecuta `sdd impact {spec_dir.name}` y `sdd coherence --spec {spec_dir.name}`.")
        report = validate_spec(spec_dir, strict=True)
        _print_report(report)
        if not report.ok:
            _die("No se puede iniciar implementacion: spec strict invalido.")
        state["phase"] = "implementation"
        invalidate_verification(state, "implementation started")
        save_state(spec_dir, state)
    print("Implementacion iniciada. Trabaja un slice vertical a la vez.")
    _human_ui(args).next_steps([NextAction("Seleccionar el siguiente slice runnable.", f"sdd task next {spec_dir.name}", "current")])


def _parse_extra_gates(items: list[str] | None) -> list[tuple[str, str]]:
    out = []
    for item in items or []:
        if "=" not in item:
            _die("--gate debe tener formato NOMBRE=COMANDO")
        name, cmd = item.split("=", 1)
        if not name.strip() or not cmd.strip():
            _die("--gate debe tener formato NOMBRE=COMANDO")
        out.append((name.strip(), cmd.strip()))
    return out


def cmd_spec_verify(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        _require_current_approvals(spec_dir, state)
        project = load_project(root)
        current_stg = (project.get("steering", {}).get("baseline") or {}).get("id")
        spec_stg = state.get("steering_baseline")
        if spec_stg and current_stg and spec_stg != current_stg:
            _die(f"Verify bloqueado: steering baseline cambio ({spec_stg} -> {current_stg}). Ejecuta `sdd impact {spec_dir.name}` y `sdd coherence --spec {spec_dir.name}`.")
        report = validate_spec(spec_dir, strict=True)
        _print_report(report)
        if not report.ok:
            _die("Verify bloqueado: el spec no supera validacion strict.")
        corr = validate_correctness(spec_dir)
        for e in corr.errors: print(f"ERROR: correctness: {e}")
        for w in corr.warnings: print(f"WARN:  correctness: {w}")
        if (spec_dir / "properties.md").exists() and not corr.ok:
            _die("Verify bloqueado: correctness properties invalidas.")
        contracts = validate_contracts(spec_dir)
        for e in contracts.errors: print(f"ERROR: contracts: {e}")
        for w in contracts.warnings: print(f"WARN:  contracts: {w}")
        if (spec_dir / "contracts.md").exists() and not contracts.ok:
            _die("Verify bloqueado: contracts.md invalido.")
        plan = plan_from_file(spec_dir / "tasks.md")
        if not plan.ok:
            for e in plan.errors: print(f"ERROR: planning: {e}")
            _die("Verify bloqueado: dependency graph invalido.")
        tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
        open_tasks = [t.id for t in tasks if t.mark != "x"]
        if open_tasks:
            _die("Verify bloqueado: quedan tareas abiertas: " + ", ".join(open_tasks))

        if state.get("review_policy", "recommended") == "required":
            ok, reason = review_is_current(root, spec_dir, "implementation")
            if not ok:
                _die("Verify bloqueado: independent implementation review requerido/current: " + reason)

        project_policy = profile_policy(project)
        # v3 specs always include regression.md. Legacy/migrated specs without it remain verifiable
        # so upgrades do not retroactively invent a baseline they never captured.
        if project_policy.get("regression") == "required" and (spec_dir / "regression.md").exists():
            reg = check_regression(root, spec_dir.name, run_gates=False)
            if not reg.ok:
                _die("Verify bloqueado: regression safety no esta en PASS: " + "; ".join(reg.errors))

        gates = quality_gates_from_project(root)
        if args.command:
            gates.append(("Test", args.command))
        gates.extend(_parse_extra_gates(args.gate))
        # stable de-duplication by name+command
        unique: list[tuple[str, str]] = []
        seen = set()
        for g in gates:
            if g not in seen:
                seen.add(g); unique.append(g)
        gates = unique
        if not gates:
            _die("No hay quality gates configurados. Completa `## Quality Gates` en `.sdd/steering/tech.md` o usa --gate.")

        results = []
        failed = False
        for name, command in gates:
            print(f"[gate] {name}: {command}")
            result = run_gate(root, name, command)
            entry = {"name": name, "command": command, "returncode": result.returncode,
                     "stdout": result.stdout[-4000:], "stderr": result.stderr[-4000:]}
            results.append(entry)
            if result.stdout.strip():
                print(result.stdout.rstrip())
            if result.stderr.strip():
                print(result.stderr.rstrip(), file=sys.stderr)
            print(f"[gate] {name}: {'PASS' if result.passed else 'FAIL'}")
            if not result.passed:
                failed = True
                break

        commit, dirty = git_info(root)
        if args.require_clean and dirty is True:
            failed = True
            print("[gate] Git clean: FAIL (working tree tiene cambios)", file=sys.stderr)

        if failed:
            state["verification"].update({
                "status": "failed", "verified_at": None, "quality_gates": results,
                "git_commit": commit, "git_dirty": dirty,
                "dependency_fingerprint": dependency_fingerprint(root),
            })
            if state.get("phase") == "verified":
                state["phase"] = "implementation"
            save_state(spec_dir, state)
            _die("Verificacion fallida.")

        state["verification"] = {
            "status": "passed",
            "verified_at": now_iso(),
            "artifact_hashes": artifact_hashes(spec_dir),
            "code_fingerprint": code_fingerprint(root),
            "dependency_fingerprint": dependency_fingerprint(root),
            "git_commit": commit,
            "git_dirty": dirty,
            "quality_gates": results,
        }
        state["phase"] = "verified"
        save_state(spec_dir, state)
        try: refresh_visual_state(root)
        except Exception: pass
    print(f"Spec '{spec_dir.name}' VERIFIED: approvals current + traceability + tasks + regression + quality gates.")
    _human_ui(args).next_steps([NextAction("Evaluar Definition of Done de la spec.", f"sdd spec dod {spec_dir.name}", "required")])


def cmd_spec_archive(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    state = load_state(spec_dir)
    current, reasons = verification_is_current(root, spec_dir, state, check_code=True)
    if not current and not args.force:
        _die("Solo se archiva un spec con verificacion current. Usa --force para una excepcion consciente. " + "; ".join(reasons))
    dest_dir = root / ".sdd" / "specs" / "_archived"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / spec_dir.name
    if dest.exists():
        _die(f"Ya existe el archivado {dest}.")
    shutil.move(str(spec_dir), str(dest))
    print(f"Archivado: {dest.relative_to(root)}")


def cmd_spec_restore(args) -> None:
    root = _root()
    name = slugify(args.name)
    src = root / ".sdd" / "specs" / "_archived" / name
    if not src.is_dir():
        _die(f"No existe spec archivado '{name}'.")
    dest = root / ".sdd" / "specs" / name
    if dest.exists():
        _die(f"Ya existe spec activo '{name}'.")
    shutil.move(str(src), str(dest))
    print(f"Restaurado: {dest.relative_to(root)}")


def cmd_spec_delete(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    if not args.yes:
        if not sys.stdin.isatty() or input(f"Borrar PERMANENTEMENTE '{spec_dir.name}'? Escribe DELETE: ").strip() != "DELETE":
            _die("Borrado cancelado.")
    shutil.rmtree(spec_dir)
    print(f"Borrado permanentemente: {spec_dir.name}")


# tasks

def cmd_task_list(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    if not tasks:
        print("No hay tareas disponibles.")
    for t in tasks:
        print(f"[{'x' if t.mark == 'x' else ' '}] {t.id} {t.title}")


def _task_change(args, mark: str) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        _require_current_approvals(spec_dir, state)
        text = (spec_dir / "tasks.md").read_text(encoding="utf-8")
        if T.LOCK_MARK in text:
            _die("tasks.md sigue bloqueado.")
        if state.get("kind") == "bugfix":
            criteria = parse_bugfix_ids((spec_dir / "bugfix.md").read_text(encoding="utf-8"))
        else:
            req_text = (spec_dir / "requirements.md").read_text(encoding="utf-8")
            _, criteria = parse_requirement_ids(req_text)
        design_ids = set(parse_design_decisions((spec_dir / "design.md").read_text(encoding="utf-8")))
        report = lint_tasks(text, criteria, design_ids, strict=True)
        _print_report(report)
        if not report.ok:
            _die("No se cambia estado de tareas mientras tasks.md sea invalido.")
        tasks = parse_tasks(text)
        target = next((t for t in tasks if t.id == args.id), None)
        if not target:
            _die(f"No existe tarea {args.id}.")
        if mark == "x":
            descendants = [t for t in tasks if t.id.startswith(target.id + ".")]
            open_desc = [t.id for t in descendants if t.mark != "x"]
            if open_desc:
                _die("No puedes cerrar una tarea padre con subtareas abiertas: " + ", ".join(open_desc))
        new_text, changed = set_task_mark(text, args.id, mark)
        if not changed:
            _die(f"No se pudo actualizar tarea {args.id}.")
        atomic_write_text(spec_dir / "tasks.md", new_text)
        state["phase"] = "implementation"
        invalidate_verification(state, f"task {args.id} changed")
        save_state(spec_dir, state)
    print(f"Tarea {args.id}: {'done' if mark == 'x' else 'open'}")


def cmd_task_done(args) -> None: _task_change(args, "x")
def cmd_task_undo(args) -> None: _task_change(args, " ")


def cmd_task_plan(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    report = plan_from_file(spec_dir / "tasks.md")
    for e in report.errors: print(f"ERROR: {e}")
    for c in report.conflicts: print(f"CONFLICT: {c}")
    if not report.ok: _die("No se puede construir un plan paralelo seguro.")
    if not report.waves:
        print("No hay slices planificables."); return
    for i, wave in enumerate(report.waves, 1):
        print(f"Wave {i}: " + ", ".join(wave))
    print("Solo slices en la misma wave y sin ownership conflict son candidatos a paralelismo. El adapter/agente decide la ejecucion real.")


def cmd_task_affected(args) -> None:
    import fnmatch
    root = _root(); spec_dir = _spec_dir(root, args.name)
    tasks = [t for t in parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8")) if t.indent == 0]
    matched = []
    for t in tasks:
        patterns = list(t.writes) + list(t.reads)
        if any(fnmatch.fnmatch(args.file, pat) or fnmatch.fnmatch(pat, args.file) for pat in patterns):
            matched.append(t)
    if not matched:
        print("No se encontro impacto declarado. Esto NO prueba que el archivo no tenga dependencias indirectas.")
        return
    for t in matched:
        print(f"{t.id} {t.title}")
        for ev in t.evidence: print(f"  evidence/test: {ev}")


def cmd_task_next(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
    selected, conflicts = runnable_slices(tasks)
    data = {"runnable": [{"id": t.id, "title": t.title, "writes": sorted(t.writes), "evidence": sorted(t.evidence)} for t in selected], "conflicts": conflicts}
    if getattr(args, "json", False):
        print(json.dumps(data, indent=2, ensure_ascii=False)); return
    if not selected:
        print("No hay slices runnable: puede que todos esten completos o que existan dependencias pendientes.")
    for t in selected:
        print(f"RUNNABLE {t.id} {t.title}")
        print("  writes: " + (", ".join(sorted(t.writes)) or "none"))
    for c in conflicts:
        print(f"DEFERRED-CONFLICT {c}")


def cmd_correctness_init(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    path = spec_dir / "properties.md"
    if path.exists() and not args.force: _die("properties.md ya existe. Usa --force para reemplazarlo conscientemente.")
    atomic_write_text(path, T.properties_md(spec_dir.name))
    print(f"creado: {path.relative_to(root)}")


def cmd_correctness_check(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    report = validate_correctness(spec_dir)
    for e in report.errors: print(f"ERROR: {e}")
    for w in report.warnings: print(f"WARN:  {w}")
    if not report.ok: _die("Correctness invalido.")
    print("Correctness OK")


def cmd_contract_init(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    path = spec_dir / "contracts.md"
    if path.exists() and not args.force: _die("contracts.md ya existe. Usa --force para reemplazarlo.")
    atomic_write_text(path, T.contracts_md(spec_dir.name))
    print(f"creado: {path.relative_to(root)}")


def cmd_contract_check(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    report = validate_contracts(spec_dir)
    for e in report.errors: print(f"ERROR: {e}")
    for w in report.warnings: print(f"WARN:  {w}")
    if not report.ok: _die("Contracts invalidos.")
    print("Contracts OK: boundary + requirement trace + verification declarados.")


def cmd_research_add(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    accessed = args.accessed or now_iso()[:10]
    try:
        sid = add_research_source(
            spec_dir / "research.md", url=args.url, authority=args.authority,
            finding=args.finding, impact=args.impact, accessed=accessed,
        )
    except ValueError as e:
        _die(str(e))
    print(f"{sid} registrado en {spec_dir.relative_to(root) / 'research.md'}")


def cmd_research_list(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    path = spec_dir / "research.md"
    items = parse_research_sources(path.read_text(encoding="utf-8") if path.exists() else "")
    if not items:
        print("No hay fuentes de industria registradas.")
        return
    for item in items:
        print(f"{item['id']} | {item['accessed']} | {item['authority']} | {item['url']}")
        print(f"  FACT: {item['finding']}")
        print(f"  IMPACT: {item['impact']}")


def cmd_intelligence_prompt(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name); state = load_state(spec_dir)
    phase = args.phase or state.get("phase", "discovery")
    idea = ""
    d = spec_dir / "discovery.md"
    if d.exists():
        lines = d.read_text(encoding="utf-8").splitlines()
        try:
            i = lines.index("## Idea"); idea = next((x.strip() for x in lines[i+1:] if x.strip() and not x.startswith("## ")), "")
        except ValueError: pass
    print(industry_research_prompt(spec_dir.name, phase, idea))


def cmd_intelligence_record(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    path = record_semantic_analysis(spec_dir, args.phase, args.verdict, args.agent, args.notes or "")
    print(f"semantic analysis registrado: {path.relative_to(root)}")


def cmd_intelligence_status(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    phases = [args.phase] if args.phase else ["discovery", "requirements", "design", "bugfix", "quick", "implementation"]
    failed = False
    for phase in phases:
        ok, reason = semantic_analysis_current(spec_dir, phase)
        print(f"{'PASS' if ok else 'MISS'} {phase}: {reason}")
        failed = failed or (args.strict and not ok)
    if failed:
        _die("Analisis semantico requerido no current.")


def cmd_drift(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    items = drift_report(root, spec_dir)
    if not items:
        print("NO DRIFT DETECTED contra approvals/verification registrados.")
        return
    for x in items: print(x)
    if args.strict: _die("Drift detectado.")


def cmd_spec_dod(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name); st = load_state(spec_dir)
    checks = []
    try:
        _require_current_approvals(spec_dir, st); checks.append(("Approvals current", True, ""))
    except SystemExit as e:
        checks.append(("Approvals current", False, "approval stale/pending"))
    val = validate_spec(spec_dir, strict=True); checks.append(("Strict spec validation", val.ok, "; ".join(val.errors[:3])))
    tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8")) if (spec_dir / "tasks.md").exists() else []
    checks.append(("All tasks complete", bool(tasks) and all(t.mark == "x" for t in tasks), ""))
    corr = validate_correctness(spec_dir)
    checks.append(("Correctness configured/valid", (not (spec_dir / "properties.md").exists()) or corr.ok, "; ".join(corr.errors[:3])))
    con = validate_contracts(spec_dir)
    checks.append(("Contracts configured/valid", (not (spec_dir / "contracts.md").exists()) or con.ok, "; ".join(con.errors[:3])))
    dr = drift_report(root, spec_dir); checks.append(("No recorded drift", not dr, "; ".join(dr[:3])))
    if st.get("review_policy", "recommended") == "required":
        rok, rreason = review_is_current(root, spec_dir, "implementation")
        checks.append(("Independent implementation review", rok, rreason))
    current, reasons = verification_is_current(root, spec_dir, st, check_code=True)
    checks.append(("Verification current", current, "; ".join(reasons[:3])))
    for label, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'} {label}" + (f": {detail}" if detail else ""))
    if not all(x[1] for x in checks): _die("Definition of Done NO satisfecha.")
    st["phase"] = "done"
    st["done_at"] = now_iso()
    save_state(spec_dir, st)
    try: refresh_visual_state(root)
    except Exception: pass
    print("DEFINITION OF DONE: PASS")
    _human_ui(args).next_steps([NextAction("Evaluar readiness de la release cuando corresponda.", "sdd release readiness", "recommended")])


def cmd_spec_size(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name); st = load_state(spec_dir)
    criteria = set()
    if st.get("kind") == "bugfix" and (spec_dir / "bugfix.md").exists():
        criteria = parse_bugfix_ids((spec_dir / "bugfix.md").read_text(encoding="utf-8"))
    elif (spec_dir / "requirements.md").exists() and T.LOCK_MARK not in (spec_dir / "requirements.md").read_text(encoding="utf-8"):
        _, criteria = parse_requirement_ids((spec_dir / "requirements.md").read_text(encoding="utf-8"))
    roots = [t for t in parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8")) if t.indent == 0] if (spec_dir / "tasks.md").exists() and T.LOCK_MARK not in (spec_dir / "tasks.md").read_text(encoding="utf-8") else []
    score = len(criteria) + 2 * len(roots)
    size = "S" if score <= 6 else "M" if score <= 14 else "L" if score <= 28 else "XL"
    print(f"size={size} | criteria={len(criteria)} | vertical_slices={len(roots)} | heuristic_score={score}")
    if size == "XL": print("RECOMMENDATION: divide el trabajo en capabilities/specs mas pequenos antes de implementar.")
    elif size == "L": print("RECOMMENDATION: discovery y review gates son especialmente importantes; evita Quick Spec.")
    elif size == "S": print("RECOMMENDATION: Quick Spec puede ser apropiado si el dominio es conocido y el riesgo es bajo.")


def cmd_review_packet(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    print(review_packet(root, spec_dir, args.phase))


def cmd_review_record(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name)
    path = record_review(root, spec_dir, args.phase, args.verdict, args.reviewer, args.notes or "")
    print(f"review registrado: {path.relative_to(root)}")


def cmd_adr_new(args) -> None:
    root = _root(); d = root / ".sdd" / "decisions"; d.mkdir(parents=True, exist_ok=True)
    existing = sorted(d.glob("ADR-*.md")); n = max([int(p.name.split("-")[1]) for p in existing if p.name.split("-")[1].isdigit()] or [0]) + 1
    path = d / f"ADR-{n:03d}-{slugify(args.title)}.md"
    text = f"""# ADR-{n:03d}: {args.title}

- Status: proposed
- Date: {now_iso()[:10]}

## Context
[decision context]

## Decision
[decision]

## Alternatives
[alternatives and trade-offs]

## Consequences
[positive, negative and operational consequences]

## Evidence / Sources
[current primary sources when the decision depends on external facts]
"""
    atomic_write_text(path, text); print(f"creado: {path.relative_to(root)}")


def cmd_adr_list(args) -> None:
    root = _root(); d = root / ".sdd" / "decisions"
    items = sorted(d.glob("ADR-*.md")) if d.exists() else []
    if not items: print("No hay ADRs.")
    for p in items: print(p.name)


def cmd_adapter_install(args) -> None:
    root = _root()
    if args.agent == "codex":
        cmd_hooks_install(args); return
    if args.agent == "claude":
        d = root / ".claude"; d.mkdir(exist_ok=True)
        settings = d / "settings.json"
        existing = settings.read_text(encoding="utf-8") if settings.exists() else "{}"
        try:
            atomic_write_text(settings, merge_claude_settings(existing))
        except ValueError as e:
            _die(str(e))
        c = root / "CLAUDE.md"
        c_existing = c.read_text(encoding="utf-8") if c.exists() else ""
        atomic_write_text(c, merge_claude_md(c_existing))
        print("Claude adapter instalado/actualizado sin borrar configuracion ajena. Revisa hooks/permisos de Claude Code.")
        return
    if args.agent == "opencode":
        path = root / "opencode.json"
        existing = path.read_text(encoding="utf-8") if path.exists() else "{}"
        try:
            atomic_write_text(path, merge_opencode_config(existing))
        except ValueError as e:
            _die(str(e))
        plug = root / ".opencode" / "plugins" / "sdd-guard.js"
        plug.parent.mkdir(parents=True, exist_ok=True)
        if plug.exists() and not args.force and "Managed by sdd-cli" not in plug.read_text(encoding="utf-8", errors="ignore"):
            _die(".opencode/plugins/sdd-guard.js ya existe y no parece administrado por SDD; renombralo o usa --force conscientemente.")
        atomic_write_text(plug, opencode_guard_plugin())
        print("OpenCode adapter instalado/actualizado: instructions + tool guard plugin; configuracion ajena preservada.")
        return


def cmd_adapter_uninstall(args) -> None:
    root = _root()
    if args.agent == "codex":
        cmd_hooks_uninstall(args); return
    if args.agent == "claude":
        settings = root / ".claude" / "settings.json"
        if settings.exists():
            try:
                new, changed = remove_claude_settings(settings.read_text(encoding="utf-8"))
            except ValueError as e:
                _die(str(e))
            if changed:
                data = json.loads(new)
                if not data:
                    settings.unlink()
                else:
                    atomic_write_text(settings, new)
        c = root / "CLAUDE.md"
        if c.exists():
            new, changed = remove_claude_md(c.read_text(encoding="utf-8"))
            if changed:
                if new.strip(): atomic_write_text(c, new)
                else: c.unlink()
        print("Claude adapter SDD removido; contenido ajeno preservado.")
        return
    if args.agent == "opencode":
        path = root / "opencode.json"
        if path.exists():
            try:
                new, changed = remove_opencode_config(path.read_text(encoding="utf-8"))
            except ValueError as e:
                _die(str(e))
            if changed: atomic_write_text(path, new)
        plug = root / ".opencode" / "plugins" / "sdd-guard.js"
        if plug.exists() and "Managed by sdd-cli" in plug.read_text(encoding="utf-8", errors="ignore"):
            plug.unlink()
        print("OpenCode adapter SDD removido; configuracion ajena preservada.")
        return


def _git(args_list, root: Path, check=True):
    return subprocess.run(["git", *args_list], cwd=root, capture_output=True, text=True, check=check)


def cmd_checkpoint_create(args) -> None:
    root = _root(); commit, _ = git_info(root)
    if not commit: _die("Checkpoints requieren un repositorio Git con al menos un commit.")
    name = slugify(args.name); ref = f"refs/sdd/checkpoints/{name}"
    _git(["update-ref", ref, "HEAD"], root)
    print(f"checkpoint {name}: {commit}")


def cmd_checkpoint_list(args) -> None:
    root = _root(); res = _git(["for-each-ref", "--format=%(refname:strip=3) %(objectname:short)", "refs/sdd/checkpoints/"], root, check=False)
    print(res.stdout.strip() or "No hay checkpoints.")


def cmd_checkpoint_diff(args) -> None:
    root = _root(); name = slugify(args.name); ref = f"refs/sdd/checkpoints/{name}"
    res = _git(["diff", "--stat", ref, "HEAD"], root, check=False)
    if res.returncode != 0: _die(res.stderr.strip() or "checkpoint inexistente")
    print(res.stdout.strip() or "Sin diferencias contra HEAD.")


def cmd_checkpoint_restore(args) -> None:
    root = _root(); name = slugify(args.name); ref = f"refs/sdd/checkpoints/{name}"
    exists = _git(["show-ref", "--verify", "--quiet", ref], root, check=False)
    if exists.returncode != 0: _die("checkpoint inexistente")
    if not args.yes:
        _die("Restore puede sobrescribir cambios tracked. Revisa `sdd checkpoint diff` y repite con --yes.")
    res = _git(["restore", "--source", ref, "--staged", "--worktree", "--", "."], root, check=False)
    if res.returncode != 0: _die(res.stderr.strip() or "restore fallo")
    print(f"Working tree restaurado al contenido tracked de checkpoint {name}. Archivos untracked no fueron borrados.")


# Codex hooks

def cmd_hooks_install(args) -> None:
    root = _root()
    codex = root / ".codex"; codex.mkdir(parents=True, exist_ok=True)
    path = codex / "hooks.json"
    existing = path.read_text(encoding="utf-8") if path.exists() else "{}"
    try:
        merged, _ = merge_hooks_json(existing)
    except ValueError as e:
        _die(str(e))
    atomic_write_text(path, merged)
    _sync_agents_md(root)
    print(f"Codex hooks instalados/actualizados: {path.relative_to(root)}")
    cfg = codex / "config.toml"
    if cfg.exists() and hooks_feature_disabled(cfg.read_text(encoding="utf-8")):
        print("WARN: `.codex/config.toml` tiene `[features] hooks = false`; Codex no ejecutara estos hooks.")
    print("IMPORTANTE: Codex exige revisar/confiar hooks locales. Abre `/hooks` en Codex y revisa el hash actual.")


def cmd_hooks_uninstall(args) -> None:
    root = _root(); path = root / ".codex" / "hooks.json"
    if not path.exists():
        print("No existe .codex/hooks.json."); return
    try:
        new, changed = remove_hooks_json(path.read_text(encoding="utf-8"))
    except ValueError as e:
        _die(str(e))
    if changed:
        data = json.loads(new)
        if not data.get("hooks") and set(data) <= {"description"}:
            path.unlink()
            print("Eliminado .codex/hooks.json (quedo sin hooks utiles).")
        else:
            atomic_write_text(path, new); print("Hooks SDD removidos; hooks ajenos preservados.")
    else:
        print("No habia hooks SDD instalados.")
    _sync_agents_md(root)


def _run_hook_subprocess(root: Path, event: str, payload: dict) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    # During editable/source use, keep package importable from the package parent.
    package_parent = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = package_parent + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run([sys.executable, "-m", "sdd.cli", "hook", event], cwd=root,
                          input=json.dumps(payload), capture_output=True, text=True, env=env)


def cmd_hooks_test(args) -> None:
    root = _root(); spec_dir = _spec_dir(root, args.name) if args.name else (_active_specs(root)[0] if _active_specs(root) else None)
    if spec_dir is None:
        _die("Crea al menos un spec para probar gates.")
    name = spec_dir.name
    cases = [
        ("read design", {"tool_name": "Bash", "tool_input": {"command": f"cat .sdd/specs/{name}/design.md"}}, 0),
        ("agent auto-approve", {"tool_name": "Bash", "tool_input": {"command": f"sdd spec approve requirements {name} --human-ack"}}, 2),
        ("direct state write", {"tool_name": "apply_patch", "tool_input": {"command": f"*** Update File: .sdd/specs/{name}/spec.json"}}, 2),
    ]
    failures = 0
    for label, payload, expected in cases:
        result = _run_hook_subprocess(root, "guard", {"cwd": str(root), **payload})
        ok = result.returncode == expected
        print(f"{'PASS' if ok else 'FAIL'} {label}: rc={result.returncode}, expected={expected}")
        if result.stderr.strip(): print("  " + result.stderr.strip())
        failures += 0 if ok else 1
    if failures: _die(f"Hook self-test fallo en {failures} caso(s).")


def cmd_hook_internal(args) -> None:
    rc = {"guard": guard_main, "session-start": session_start_main, "post-tool": post_tool_main}[args.event]()
    raise SystemExit(rc)


# doctor

def cmd_report(args) -> None:
    import html, webbrowser
    root = _root(); spec_dir = _spec_dir(root, args.name); st = load_state(spec_dir)
    tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8")) if (spec_dir / "tasks.md").exists() else []
    plan = plan_from_file(spec_dir / "tasks.md") if (spec_dir / "tasks.md").exists() and T.LOCK_MARK not in (spec_dir / "tasks.md").read_text(encoding="utf-8") else None
    drift = drift_report(root, spec_dir)
    rows = []
    for k, v in st.get("approvals", {}).items():
        rows.append(f"<tr><td>{html.escape(k)}</td><td>{'approved' if v.get('approved') else 'pending'}</td><td><code>{html.escape(str(v.get('hash') or ''))[:20]}</code></td></tr>")
    task_rows = ''.join(f"<tr><td>{html.escape(t.id)}</td><td>{'done' if t.mark=='x' else 'open'}</td><td>{html.escape(t.title)}</td><td>{html.escape(', '.join(sorted(t.writes)))}</td></tr>" for t in tasks if t.indent == 0)
    waves = ''.join(f"<li>Wave {i}: {html.escape(', '.join(w))}</li>" for i,w in enumerate(plan.waves,1)) if plan and plan.ok else '<li>not available</li>'
    dr = ''.join(f"<li>{html.escape(x)}</li>" for x in drift) or '<li>none detected</li>'
    gates = ''.join(f"<li>{html.escape(str(g.get('name')))} — rc={html.escape(str(g.get('returncode')))}</li>" for g in st.get('verification',{}).get('quality_gates',[])) or '<li>not verified</li>'
    css = "body{font-family:system-ui,Segoe UI,sans-serif;max-width:1100px;margin:40px auto;padding:0 24px;line-height:1.45}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:8px;text-align:left}code{font-family:ui-monospace,monospace}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.card{border:1px solid #bbb;border-radius:8px;padding:14px}h1,h2{margin-top:1.4em}"
    page = f"""<!doctype html><meta charset='utf-8'><title>SDD Report — {html.escape(spec_dir.name)}</title><style>{css}</style><h1>SDD Report — {html.escape(spec_dir.name)}</h1><div class='grid'><div class='card'><b>Kind/workflow</b><br>{html.escape(st.get('kind','feature'))} / {html.escape(st.get('workflow','requirements-first'))}</div><div class='card'><b>Phase</b><br>{html.escape(str(st.get('phase')))}</div><div class='card'><b>Intelligence</b><br>{html.escape(str(st.get('intelligence',{}).get('readiness')))} / policy={html.escape(st.get('intelligence_policy','recommended'))}</div><div class='card'><b>Verification</b><br>{html.escape(st.get('verification',{}).get('status','never'))}</div></div><h2>Approvals</h2><table><tr><th>Gate</th><th>Status</th><th>Hash</th></tr>{''.join(rows)}</table><h2>Vertical slices</h2><table><tr><th>ID</th><th>Status</th><th>Outcome</th><th>Writes</th></tr>{task_rows}</table><h2>Dependency waves</h2><ol>{waves}</ol><h2>Drift</h2><ul>{dr}</ul><h2>Quality evidence</h2><ul>{gates}</ul><p>Generated by sdd-cli {html.escape(__version__)}. This report is a view; `.sdd/` remains the source of truth.</p>"""
    out = Path(args.output).resolve() if args.output else root / ".sdd" / "reports" / f"{spec_dir.name}.html"
    atomic_write_text(out, page)
    print(f"report: {out}")
    if args.open:
        webbrowser.open(out.as_uri())


def cmd_doctor(args) -> None:
    root = _root()
    errors: list[str] = []; warnings: list[str] = []
    print(f"sdd-cli {__version__} | schema {SCHEMA_VERSION}")
    print(f"project: {root}")
    if sys.version_info < (3, 10): errors.append("Python 3.10+ requerido")
    if shutil.which("sdd") is None: warnings.append("`sdd` no aparece en PATH; los hooks Codex usan ese ejecutable")
    if not codex_available(): warnings.append("Codex CLI no detectado en PATH (solo importa si usaras el adapter Codex)")
    claude = root / ".claude" / "settings.json"
    if claude.exists():
        try:
            cdata = json.loads(claude.read_text(encoding="utf-8"))
            if not isinstance(cdata.get("hooks"), dict): warnings.append("Claude adapter: settings.json sin hooks")
        except json.JSONDecodeError as e: errors.append(f".claude/settings.json invalido: {e}")
        if shutil.which("claude") is None: warnings.append("Claude adapter configurado pero `claude` no fue detectado en PATH")
    op = root / "opencode.json"
    if op.exists():
        try: json.loads(op.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e: errors.append(f"opencode.json invalido: {e}")
        if not (root / ".opencode" / "plugins" / "sdd-guard.js").exists(): warnings.append("OpenCode adapter: falta .opencode/plugins/sdd-guard.js")
        if shutil.which("opencode") is None: warnings.append("OpenCode adapter configurado pero `opencode` no fue detectado en PATH")
    hooks = root / ".codex" / "hooks.json"
    if hooks.exists():
        try:
            data = json.loads(hooks.read_text(encoding="utf-8"))
            if not isinstance(data.get("hooks"), dict): errors.append(".codex/hooks.json no tiene objeto `hooks`")
        except json.JSONDecodeError as e: errors.append(f".codex/hooks.json invalido: {e}")
        cfg = root / ".codex" / "config.toml"
        if cfg.exists() and hooks_feature_disabled(cfg.read_text(encoding="utf-8")):
            warnings.append("Codex hooks estan deshabilitados por `[features] hooks = false`")
        warnings.append("No es posible inferir trust de hooks desde este archivo; revisa `/hooks` dentro de Codex")
    for p in _active_specs(root):
        try:
            st = load_state(p)
            if st.get("schema_version") != SCHEMA_VERSION: errors.append(f"{p.name}: schema inesperado")
            if st.get("phase") not in PHASES: errors.append(f"{p.name}: phase invalida {st.get('phase')}")
        except ValueError as e: errors.append(str(e))
    commit, dirty = git_info(root)
    print(f"git: {'yes' if commit else 'no/unavailable'}" + (f", dirty={dirty}" if commit else ""))
    for w in warnings: print(f"WARN: {w}")
    for e in errors: print(f"ERROR: {e}")
    if errors or (args.strict and warnings):
        _die("Doctor detecto problemas.")
    print("Doctor OK" if not warnings else "Doctor OK con warnings")


# parser

class SpanishArgumentParser(argparse.ArgumentParser):
    """Argparse con ayuda humana en español; los comandos permanecen en inglés."""

    def format_help(self) -> str:
        text = super().format_help()
        replacements = {
            "usage: " : "uso: ",
            "positional arguments:" : "argumentos posicionales:",
            "options:" : "opciones:",
            "show this help message and exit" : "mostrar esta ayuda y salir",
        }
        for old, new in replacements.items():
            text = text.replace(old, new)
        # Oculta aliases/internals legacy de la ayuda humana sin romper compatibilidad.
        import re
        text = re.sub(r"(?m)^\s+(?:adr|hook)\s+==SUPPRESS==\n", "", text)
        text = text.replace(",adr,", ",").replace(",hook}", "}").replace(",hook,", ",")
        return text


def build_parser() -> argparse.ArgumentParser:
    p = SpanishArgumentParser(prog="sdd", description="SDD-CLI 3 — gobernanza de ingeniería Spec-Driven para agentes y equipos")
    p.add_argument("--version", action="version", version=f"sdd-cli {__version__}", help="Muestra la versión y sale")
    p.add_argument("--json", action="store_true", help="Salida machine-readable cuando el comando la soporte")
    p.add_argument("--quiet", action="store_true", help="Reduce salida humana")
    p.add_argument("--no-color", action="store_true", help="Desactiva color ANSI/Rich")
    p.set_defaults(func=cmd_root_status)
    sub = p.add_subparsers(dest="command", required=False)

    # Project / lifecycle entry points
    x = sub.add_parser("init")
    x.add_argument("--profile", choices=["prototype", "standard", "production", "high-assurance"], default="standard")
    x.add_argument("--domain", help="Contexto de dominio; orienta análisis, no impone arquitectura")
    x.add_argument("--with-hooks", action="store_true")
    x.add_argument("--force", action="store_true")
    x.set_defaults(func=cmd_init)
    x = sub.add_parser("status"); x.set_defaults(func=cmd_status)
    x = sub.add_parser("doctor"); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_doctor)
    x = sub.add_parser("drift"); x.add_argument("name"); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_drift)
    x = sub.add_parser("report"); x.add_argument("name"); x.add_argument("--output"); x.add_argument("--open", action="store_true"); x.set_defaults(func=cmd_report)
    x = sub.add_parser("coherence"); x.add_argument("--spec"); x.set_defaults(func=cmd_coherence)
    x = sub.add_parser("impact"); x.add_argument("target"); x.set_defaults(func=cmd_impact)
    x = sub.add_parser("related"); x.add_argument("target"); x.set_defaults(func=cmd_related)
    x = sub.add_parser("why"); x.add_argument("target"); x.set_defaults(func=cmd_why)
    x = sub.add_parser("explain"); x.add_argument("topic", nargs="?", default="current", choices=["current", "steering", "profile", "domain", "regression", "adr"]); x.set_defaults(func=cmd_explain)
    x = sub.add_parser("context"); x.add_argument("name"); x.set_defaults(func=cmd_context)

    pr = sub.add_parser("project").add_subparsers(dest="project_cmd", required=True)
    x = pr.add_parser("show"); x.set_defaults(func=cmd_project_show)
    x = pr.add_parser("health"); x.set_defaults(func=cmd_project_health)
    x = pr.add_parser("profile"); x.add_argument("value", nargs="?", choices=["prototype", "standard", "production", "high-assurance"]); x.set_defaults(func=cmd_project_profile)
    x = pr.add_parser("domain"); x.add_argument("action", nargs="?", choices=["list", "add", "remove"], default="list"); x.add_argument("value", nargs="?"); x.set_defaults(func=cmd_project_domain)

    # Steering: free editing, optional assistance, deterministic validation, human baseline.
    st = sub.add_parser("steering").add_subparsers(dest="steering_cmd", required=True)
    x = st.add_parser("init"); x.set_defaults(func=cmd_steering_init)
    x = st.add_parser("status"); x.set_defaults(func=cmd_steering_status_v3)
    x = st.add_parser("analyze"); x.add_argument("target", nargs="?", default="all"); x.add_argument("--focus"); x.set_defaults(func=cmd_steering_analyze_v3)
    x = st.add_parser("refine"); x.add_argument("target", nargs="?", default="all"); x.add_argument("--focus"); x.set_defaults(func=cmd_steering_refine_v3)
    x = st.add_parser("validate"); x.add_argument("target", nargs="?", default="all"); x.set_defaults(func=cmd_steering_validate_v3)
    x = st.add_parser("diff"); x.set_defaults(func=cmd_steering_diff_v3)
    x = st.add_parser("confirm"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_steering_confirm_v3)
    x = st.add_parser("sync"); x.set_defaults(func=cmd_steering_sync)
    x = st.add_parser("add"); x.add_argument("name"); x.add_argument("--inclusion", choices=["always", "fileMatch", "manual", "auto"], default="always"); x.add_argument("--pattern"); x.add_argument("--description"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_steering_add)

    # Spec lifecycle. Refine is optional; analyze/validate/approve preserve expert freedom.
    sp = sub.add_parser("spec").add_subparsers(dest="spec_cmd", required=True)
    x = sp.add_parser("new"); x.add_argument("name"); x.add_argument("--type", choices=["feature", "bugfix"], default="feature"); x.add_argument("--workflow", choices=["requirements-first", "design-first", "quick"], default="requirements-first"); x.add_argument("--idea", default=""); x.add_argument("--research", choices=["required", "recommended", "off"], default=None); x.add_argument("--review", choices=["required", "recommended", "off"], default=None); x.add_argument("--intelligence", choices=["required", "recommended", "off"], default=None); x.set_defaults(func=cmd_spec_new)
    x = sp.add_parser("list"); x.add_argument("--archived", action="store_true"); x.set_defaults(func=cmd_spec_list)
    x = sp.add_parser("status"); x.add_argument("name", nargs="?"); x.set_defaults(func=cmd_spec_status_v3)
    x = sp.add_parser("refine"); x.add_argument("name"); x.add_argument("--phase", choices=["discovery", "requirements", "design", "bugfix", "quick", "tasks", "implementation"]); x.add_argument("--focus"); x.set_defaults(func=cmd_spec_refine_v3)
    x = sp.add_parser("workflow"); x.add_argument("name"); x.add_argument("workflow", nargs="?", choices=["requirements-first", "design-first", "quick"]); x.set_defaults(func=cmd_spec_workflow_v3)
    x = sp.add_parser("readiness"); x.add_argument("name"); x.set_defaults(func=cmd_spec_readiness)
    x = sp.add_parser("analyze"); x.add_argument("name"); x.add_argument("--phase", choices=["discovery", "requirements", "design", "bugfix", "quick", "tasks", "implementation"]); x.set_defaults(func=cmd_spec_analyze)
    x = sp.add_parser("advance"); x.add_argument("name"); x.set_defaults(func=cmd_spec_advance)
    x = sp.add_parser("approve"); x.add_argument("phase", choices=["requirements", "design", "bugfix", "quick"]); x.add_argument("name"); x.add_argument("--human-ack", action="store_true", help="Confirma que un HUMANO ya revisó y aprobó el artifact"); x.set_defaults(func=cmd_spec_approve)
    x = sp.add_parser("validate"); x.add_argument("name"); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_spec_validate)
    x = sp.add_parser("size"); x.add_argument("name"); x.set_defaults(func=cmd_spec_size)
    x = sp.add_parser("start"); x.add_argument("name"); x.set_defaults(func=cmd_spec_start)
    x = sp.add_parser("verify"); x.add_argument("name"); x.add_argument("--command", help="Gate legacy adicional"); x.add_argument("--gate", action="append", help="Gate adicional NOMBRE=COMANDO; repetible"); x.add_argument("--require-clean", action="store_true"); x.set_defaults(func=cmd_spec_verify)
    x = sp.add_parser("dod"); x.add_argument("name"); x.set_defaults(func=cmd_spec_dod)
    x = sp.add_parser("archive"); x.add_argument("name"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_spec_archive)
    x = sp.add_parser("restore"); x.add_argument("name"); x.set_defaults(func=cmd_spec_restore)
    x = sp.add_parser("delete"); x.add_argument("name"); x.add_argument("--yes", "-y", action="store_true"); x.set_defaults(func=cmd_spec_delete)

    # Planning / implementation
    tk = sub.add_parser("task").add_subparsers(dest="task_cmd", required=True)
    x = tk.add_parser("list"); x.add_argument("name"); x.set_defaults(func=cmd_task_list)
    x = tk.add_parser("plan"); x.add_argument("name"); x.set_defaults(func=cmd_task_plan)
    x = tk.add_parser("analyze"); x.add_argument("name"); x.set_defaults(func=cmd_task_analyze_v3)
    x = tk.add_parser("refine"); x.add_argument("name"); x.set_defaults(func=cmd_task_refine_v3)
    x = tk.add_parser("validate"); x.add_argument("name"); x.set_defaults(func=cmd_task_validate_v3)
    x = tk.add_parser("waves"); x.add_argument("name"); x.set_defaults(func=cmd_task_waves_v3)
    x = tk.add_parser("status"); x.add_argument("name"); x.add_argument("id", nargs="?"); x.set_defaults(func=cmd_task_status_v3)
    x = tk.add_parser("next"); x.add_argument("name"); x.add_argument("--json", action="store_true"); x.set_defaults(func=cmd_task_next_v3)
    x = tk.add_parser("start"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_start_v3)
    x = tk.add_parser("check"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_check_v3)
    x = tk.add_parser("complete"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_complete_v3)
    # v2-compatible low-level marks remain available but are not the preferred v3 completion path.
    x = tk.add_parser("done", help=argparse.SUPPRESS); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_done)
    x = tk.add_parser("undo"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_undo)
    x = tk.add_parser("affected"); x.add_argument("name"); x.add_argument("--file", required=True); x.set_defaults(func=cmd_task_affected)

    rg = sub.add_parser("regression").add_subparsers(dest="regression_cmd", required=True)
    x = rg.add_parser("baseline"); x.add_argument("name"); x.add_argument("--no-gates", action="store_true"); x.set_defaults(func=cmd_regression_baseline)
    x = rg.add_parser("check"); x.add_argument("name"); x.add_argument("--no-gates", action="store_true"); x.set_defaults(func=cmd_regression_check)
    x = rg.add_parser("status"); x.add_argument("name"); x.set_defaults(func=cmd_regression_status)

    # Research (spec-local v2 evidence API retained)
    rs = sub.add_parser("research").add_subparsers(dest="research_cmd", required=True)
    x = rs.add_parser("add"); x.add_argument("name"); x.add_argument("--url", required=True); x.add_argument("--authority", choices=["PRIMARY", "OFFICIAL", "STANDARD", "PEER-REVIEWED"], required=True); x.add_argument("--finding", required=True); x.add_argument("--impact", required=True); x.add_argument("--accessed"); x.set_defaults(func=cmd_research_add)
    x = rs.add_parser("list"); x.add_argument("name"); x.set_defaults(func=cmd_research_list)
    x = rs.add_parser("check"); x.add_argument("name", nargs="?"); x.add_argument("--max-age", type=int, default=180); x.set_defaults(func=cmd_research_check_v3)
    x = rs.add_parser("refresh"); x.add_argument("name", nargs="?"); x.set_defaults(func=cmd_research_refresh_v3)

    intel = sub.add_parser("intelligence").add_subparsers(dest="intel_cmd", required=True)
    x = intel.add_parser("prompt"); x.add_argument("name"); x.add_argument("--phase"); x.set_defaults(func=cmd_intelligence_prompt)
    x = intel.add_parser("record"); x.add_argument("phase", choices=["discovery", "requirements", "design", "bugfix", "quick", "implementation"]); x.add_argument("name"); x.add_argument("--verdict", choices=["PASS", "CHANGES_REQUIRED"], required=True); x.add_argument("--agent", required=True); x.add_argument("--notes"); x.set_defaults(func=cmd_intelligence_record)
    x = intel.add_parser("status"); x.add_argument("name"); x.add_argument("--phase", choices=["discovery", "requirements", "design", "bugfix", "quick", "implementation"]); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_intelligence_status)
    x = intel.add_parser("project-status"); x.set_defaults(func=cmd_intelligence_project_status)

    cor = sub.add_parser("correctness").add_subparsers(dest="correctness_cmd", required=True)
    x = cor.add_parser("init"); x.add_argument("name"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_correctness_init)
    x = cor.add_parser("check"); x.add_argument("name"); x.set_defaults(func=cmd_correctness_check)
    con = sub.add_parser("contract").add_subparsers(dest="contract_cmd", required=True)
    x = con.add_parser("init"); x.add_argument("name"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_contract_init)
    x = con.add_parser("check"); x.add_argument("name"); x.set_defaults(func=cmd_contract_check)

    rv = sub.add_parser("review").add_subparsers(dest="review_cmd", required=True)
    x = rv.add_parser("packet"); x.add_argument("phase"); x.add_argument("name"); x.set_defaults(func=cmd_review_packet)
    x = rv.add_parser("record"); x.add_argument("phase"); x.add_argument("name"); x.add_argument("--verdict", choices=["APPROVE", "CHANGES_REQUIRED"], required=True); x.add_argument("--reviewer", required=True); x.add_argument("--notes"); x.set_defaults(func=cmd_review_record)

    # Decision lifecycle. `adr` remains a hidden-compatible alias.
    dec = sub.add_parser("decision").add_subparsers(dest="decision_cmd", required=True)
    x = dec.add_parser("new"); x.add_argument("title"); x.set_defaults(func=cmd_decision_new)
    x = dec.add_parser("list"); x.set_defaults(func=cmd_decision_list)
    x = dec.add_parser("show"); x.add_argument("id"); x.set_defaults(func=cmd_decision_show)
    x = dec.add_parser("analyze"); x.add_argument("id"); x.set_defaults(func=cmd_decision_analyze)
    x = dec.add_parser("accept"); x.add_argument("id"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_decision_accept)
    x = dec.add_parser("reject"); x.add_argument("id"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_decision_reject)
    x = dec.add_parser("supersede"); x.add_argument("id"); x.add_argument("successor"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_decision_supersede)
    adr = sub.add_parser("adr", help=argparse.SUPPRESS).add_subparsers(dest="adr_cmd", required=True)
    x = adr.add_parser("new"); x.add_argument("title"); x.set_defaults(func=cmd_decision_new)
    x = adr.add_parser("list"); x.set_defaults(func=cmd_decision_list)

    risk = sub.add_parser("risk").add_subparsers(dest="risk_cmd", required=True)
    x = risk.add_parser("add"); x.add_argument("title"); x.add_argument("--severity", choices=["low", "medium", "high", "critical"], required=True); x.add_argument("--source", default="manual"); x.add_argument("--mitigation"); x.add_argument("--owner"); x.set_defaults(func=cmd_risk_add)
    x = risk.add_parser("list"); x.set_defaults(func=cmd_risk_list)
    x = risk.add_parser("status"); x.set_defaults(func=cmd_risk_list)
    x = risk.add_parser("show"); x.add_argument("id"); x.set_defaults(func=cmd_risk_show)
    x = risk.add_parser("analyze"); x.add_argument("id"); x.set_defaults(func=cmd_risk_analyze_v3)
    x = risk.add_parser("update"); x.add_argument("id"); x.add_argument("status", choices=["open", "mitigating", "mitigated", "accepted", "closed"]); x.add_argument("--reason"); x.add_argument("--mitigation"); x.add_argument("--owner"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_risk_update)

    integ = sub.add_parser("integration").add_subparsers(dest="integration_cmd", required=True)
    x = integ.add_parser("add"); x.add_argument("name"); x.add_argument("--purpose"); x.add_argument("--auth", default="unknown"); x.set_defaults(func=cmd_integration_add)
    x = integ.add_parser("list"); x.set_defaults(func=cmd_integration_list)
    x = integ.add_parser("show"); x.add_argument("target"); x.set_defaults(func=cmd_integration_show)
    x = integ.add_parser("analyze"); x.add_argument("target"); x.set_defaults(func=cmd_integration_analyze_v3)
    x = integ.add_parser("validate"); x.add_argument("target"); x.set_defaults(func=cmd_integration_validate)

    asm = sub.add_parser("assumption").add_subparsers(dest="assumption_cmd", required=True)
    x = asm.add_parser("add"); x.add_argument("text"); x.add_argument("--source", default="manual"); x.set_defaults(func=cmd_assumption_add)
    x = asm.add_parser("list"); x.set_defaults(func=cmd_assumption_list)
    x = asm.add_parser("update"); x.add_argument("id"); x.add_argument("status", choices=["open", "validated", "invalidated", "expired"]); x.add_argument("--evidence"); x.set_defaults(func=cmd_assumption_update)

    debt = sub.add_parser("debt").add_subparsers(dest="debt_cmd", required=True)
    x = debt.add_parser("add"); x.add_argument("title"); x.add_argument("--severity", choices=["low", "medium", "high", "critical"], default="medium"); x.add_argument("--target"); x.add_argument("--reason"); x.set_defaults(func=cmd_debt_add)
    waiver = sub.add_parser("waiver").add_subparsers(dest="waiver_cmd", required=True)
    x = waiver.add_parser("add"); x.add_argument("control"); x.add_argument("--reason", required=True); x.add_argument("--expires", required=True); x.add_argument("--approved-by", required=True); x.add_argument("--compensating-control"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_waiver_add)
    x = waiver.add_parser("list"); x.set_defaults(func=cmd_waiver_list)

    rel = sub.add_parser("release").add_subparsers(dest="release_cmd", required=True)
    x = rel.add_parser("readiness"); x.add_argument("--full", action="store_true"); x.set_defaults(func=cmd_release_readiness)
    x = rel.add_parser("create"); x.add_argument("version"); x.add_argument("--human-ack", action="store_true"); x.set_defaults(func=cmd_release_create)
    x = rel.add_parser("show"); x.add_argument("version"); x.set_defaults(func=cmd_release_show)

    ad = sub.add_parser("adapter").add_subparsers(dest="adapter_cmd", required=True)
    x = ad.add_parser("list"); x.set_defaults(func=cmd_adapter_list_v3)
    x = ad.add_parser("install"); x.add_argument("agent", choices=["codex", "claude", "opencode"]); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_adapter_install)
    x = ad.add_parser("sync"); x.add_argument("agent", choices=["codex", "claude", "opencode"]); x.set_defaults(func=cmd_adapter_sync_v3)
    x = ad.add_parser("uninstall"); x.add_argument("agent", choices=["codex", "claude", "opencode"]); x.set_defaults(func=cmd_adapter_uninstall)

    cfg = sub.add_parser("config").add_subparsers(dest="config_cmd", required=True)
    x = cfg.add_parser("show"); x.set_defaults(func=cmd_config_show)
    x = cfg.add_parser("set"); x.add_argument("key", choices=["ui.language", "ui.color"]); x.add_argument("value"); x.set_defaults(func=cmd_config_set)

    cp = sub.add_parser("checkpoint").add_subparsers(dest="checkpoint_cmd", required=True)
    x = cp.add_parser("create"); x.add_argument("name"); x.set_defaults(func=cmd_checkpoint_create)
    x = cp.add_parser("list"); x.set_defaults(func=cmd_checkpoint_list)
    x = cp.add_parser("diff"); x.add_argument("name"); x.set_defaults(func=cmd_checkpoint_diff)
    x = cp.add_parser("restore"); x.add_argument("name"); x.add_argument("--yes", action="store_true"); x.set_defaults(func=cmd_checkpoint_restore)

    hk = sub.add_parser("hooks").add_subparsers(dest="hooks_cmd", required=True)
    x = hk.add_parser("install"); x.set_defaults(func=cmd_hooks_install)
    x = hk.add_parser("uninstall"); x.set_defaults(func=cmd_hooks_uninstall)
    x = hk.add_parser("test"); x.add_argument("name", nargs="?"); x.set_defaults(func=cmd_hooks_test)
    x = sub.add_parser("hook", help=argparse.SUPPRESS); x.add_argument("event", choices=["guard", "session-start", "post-tool"]); x.set_defaults(func=cmd_hook_internal)
    return p

def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)
    # Keep IDE/CI visual state synchronized even when a legacy-compatible
    # command handler performed the mutation. This is presentation-only;
    # `.sdd/status.json` never becomes a source of truth.
    try:
        root = Path.cwd()
        if (root / ".sdd").exists():
            refresh_visual_state(root)
    except Exception:
        # A successful engineering command must not become a failure merely
        # because the optional visualization cache could not be refreshed.
        pass


if __name__ == "__main__":
    main()
