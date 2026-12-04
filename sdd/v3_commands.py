from __future__ import annotations

import json
import os
import re
from argparse import Namespace
from pathlib import Path

from . import __version__, templates as T
from .coherence import analyze_coherence, impact_analysis, related_artifacts
from .core import (
    atomic_save_json, atomic_write_text, find_project_root, load_state, now_iso,
    save_state, sha256_file, slugify, spec_lock, verification_is_current,
)
from .governance import (
    add_assumption, add_debt, add_integration, add_risk, add_waiver,
    create_decision, decision_analysis, find_integration, integration_source_conflicts,
    list_assumptions, list_decisions, list_integrations, list_risks, list_waivers,
    parse_decision, set_decision_status, update_assumption, update_risk, validate_integration,
)
from .planning import plan_from_file, runnable_slices
from .project import (
    KNOWN_DOMAINS, PROFILE_POLICIES, STEERING_FILES, confirm_steering, default_project_state,
    load_project, profile_policy, project_summary, refresh_visual_state, save_project,
    steering_diff, steering_file_state, steering_folder_status, steering_refine_prompt,
    validate_steering,
)
from .quality import quality_gates_from_project, run_gate
from .regression import check_regression, create_baseline, load_baseline, create_task_snapshot, check_task_scope
from .release import create_release, release_readiness
from .review import review_is_current
from .parsers import parse_tasks, set_task_mark
from .ui import NextAction, UI, aggregate_status
from .validation import validate_spec


def _root() -> Path:
    return find_project_root()


def _spec(root: Path, name: str) -> Path:
    p = root / ".sdd" / "specs" / slugify(name)
    if not p.is_dir():
        raise SystemExit(f"No existe el spec '{slugify(name)}'.")
    return p


def _ui(args) -> UI:
    return UI(json_mode=bool(getattr(args, "json", False)), quiet=bool(getattr(args, "quiet", False)), no_color=bool(getattr(args, "no_color", False)))


def _finish(root: Path) -> None:
    try:
        refresh_visual_state(root)
    except Exception:
        # Visual state is an optional projection; it must never corrupt the authoritative command.
        pass


def cmd_init_v3(args) -> None:
    root = Path.cwd().resolve()
    profile = getattr(args, "profile", None) or "standard"
    domain = getattr(args, "domain", None)
    if profile not in PROFILE_POLICIES:
        raise SystemExit(f"Profile inválido: {profile}")
    if domain and domain not in KNOWN_DOMAINS:
        # custom domains remain allowed, but are explicitly contextual, not policy.
        domain = domain.strip().lower()
    dirs = (
        "steering", "specs", "decisions", "research", "integrations", "risks",
        "assumptions", "debt", "waivers", "releases", "evidence", "regression",
        "baselines", "reports", "runbooks",
    )
    for d in dirs:
        (root / ".sdd" / d).mkdir(parents=True, exist_ok=True)
    ppath = root / ".sdd" / "project.json"
    if ppath.exists() and not getattr(args, "force", False):
        project = load_project(root)
    else:
        project = default_project_state(profile=profile, domain=domain)
        save_project(root, project)
    # steering files are part of init in v3; never overwrite existing files.
    files = {
        "product.md": T.product_md(), "tech.md": T.tech_md(), "structure.md": T.structure_md(),
        "security.md": T.security_md(), "observability.md": T.observability_md(),
    }
    created = []
    for name, content in files.items():
        path = root / ".sdd" / "steering" / name
        if not path.exists():
            atomic_write_text(path, content); created.append(name)
    # late import avoids circular dependency with cli sync helper.
    try:
        from .cli import _sync_agents_md
        _sync_agents_md(root)
    except Exception:
        pass
    _finish(root)
    if getattr(args, "with_hooks", False):
        try:
            from .cli import cmd_hooks_install
            cmd_hooks_install(Namespace())
        except Exception as exc:
            # Init remains successful; doctor can report adapter issues explicitly.
            pass
    ui = _ui(args)
    payload = {"version": __version__, "root": str(root), "profile": project.get("profile"), "domains": project.get("domains", []), "created_steering": created}
    if ui.json_mode: ui.emit_json(payload); return
    ui.heading(f"SDD-CLI {__version__} — PROYECTO INICIALIZADO")
    ui.text("SDD inicializado correctamente.", style="success")
    ui.kv("Raíz", root)
    ui.kv("Profile", project.get("profile"), style="info")
    ui.kv("Domain", ", ".join(project.get("domains") or ["general"]), style="info")
    ui.text("")
    ui.heading("STEERING")
    for name in STEERING_FILES:
        sf = steering_file_state(root, name)
        ui.status(name, sf.status, requirement=sf.requirement)
    ui.result("Proyecto", "pending")
    ui.next_steps([
        NextAction("Completar o proponer el steering global del proyecto.", "sdd steering status", "current"),
        NextAction("Pedir ayuda de refinamiento solo si la necesitas.", "sdd steering refine all", "optional", optional=True),
    ])


def _spec_state_summary(root: Path, sp: Path) -> dict:
    st = load_state(sp)
    tasks = parse_tasks((sp / "tasks.md").read_text(encoding="utf-8")) if (sp / "tasks.md").exists() else []
    roots = [t for t in tasks if t.indent == 0]
    return {
        "name": sp.name,
        "phase": st.get("phase"),
        "tasks_done": sum(t.mark == "x" for t in roots),
        "tasks_total": len(roots),
        "verification": st.get("verification", {}).get("status", "never"),
    }


def _ordered_project_actions(root: Path) -> list[NextAction]:
    actions: list[NextAction] = []
    if steering_folder_status(root) != "confirmed":
        actions.append(NextAction("Completar y validar el steering antes de basar nuevas specs en él.", "sdd steering status", "blocking"))
    coh = analyze_coherence(root)
    for f in coh.blocking[:1]:
        actions.append(NextAction(f"Resolver {f.code}: {f.message}", "sdd coherence", "blocking"))
    risks = [r for r in list_risks(root) if r.get("status") in {"open", "mitigating"} and r.get("severity") in {"critical", "high"}]
    if risks:
        actions.append(NextAction(f"Revisar {risks[0]['id']}: {risks[0]['title']}", f"sdd risk show {risks[0]['id']}", "high"))
    specs_dir = root / ".sdd" / "specs"
    if specs_dir.exists():
        active = []
        for sp in sorted(p for p in specs_dir.iterdir() if p.is_dir() and p.name != "_archived"):
            try: active.append(_spec_state_summary(root, sp))
            except Exception: continue
        # Current implementation work before lower-priority design/discovery.
        order = {"implementation": 0, "tasks": 1, "design": 2, "requirements": 3, "quick": 3, "bugfix": 3, "discovery": 4, "verified": 5, "done": 6}
        active.sort(key=lambda x: order.get(str(x["phase"]), 9))
        if active:
            a = active[0]
            if a["phase"] == "implementation":
                actions.append(NextAction(f"Continuar la implementación de '{a['name']}'.", f"sdd task next {a['name']}", "current"))
            elif a["phase"] not in {"done", "verified"}:
                actions.append(NextAction(f"Continuar la spec '{a['name']}' desde {a['phase']}.", f"sdd spec status {a['name']}", "current"))
    if not actions:
        actions.append(NextAction("Crear la siguiente spec cuando exista un cambio no trivial.", "sdd spec new <name>", "recommended"))
    return actions


def cmd_root_status(args) -> None:
    root = _root(); ui = _ui(args); project = load_project(root)
    _finish(root)
    specs_dir = root / ".sdd" / "specs"
    specs = [_spec_state_summary(root, p) for p in sorted(specs_dir.iterdir()) if p.is_dir() and p.name != "_archived"] if specs_dir.exists() else []
    payload = {"project": project_summary(root), "specs": specs, "risks": list_risks(root), "coherence": [f.__dict__ for f in analyze_coherence(root).findings]}
    if ui.json_mode: ui.emit_json(payload); return
    ui.heading(f"SDD-CLI {__version__}")
    ui.kv("Profile", project.get("profile"), style="info")
    ui.kv("Domain", ", ".join(project.get("domains") or ["general"]), style="info")
    ui.status("Steering", steering_folder_status(root))
    if specs:
        current = next((s for s in specs if s["phase"] == "implementation"), specs[0])
        ui.kv("Spec activa", current["name"])
        ui.kv("Fase", current["phase"])
        if current["tasks_total"]: ui.kv("Slices", f"{current['tasks_done']}/{current['tasks_total']}")
    high = [r for r in list_risks(root) if r.get("status") in {"open", "mitigating"} and r.get("severity") in {"critical", "high"}]
    if high: ui.issue("high", f"{len(high)} riesgo(s) HIGH/CRITICAL abiertos")
    ui.next_steps(_ordered_project_actions(root))


def cmd_status(args) -> None:
    root = _root(); ui = _ui(args); project = load_project(root); _finish(root)
    specs_dir = root / ".sdd" / "specs"
    specs = [_spec_state_summary(root, p) for p in sorted(specs_dir.iterdir()) if p.is_dir() and p.name != "_archived"] if specs_dir.exists() else []
    coh = analyze_coherence(root)
    payload = {"project": project_summary(root), "specs": specs, "risks": list_risks(root), "decisions": list_decisions(root), "coherence": [f.__dict__ for f in coh.findings]}
    if ui.json_mode: ui.emit_json(payload); return
    ui.heading("ESTADO DEL PROYECTO")
    ui.kv("Profile", project.get("profile"), style="info")
    ui.kv("Domain", ", ".join(project.get("domains") or ["general"]), style="info")
    ui.kv("Steering baseline", (project.get("steering", {}).get("baseline") or {}).get("id") or "sin confirmar")
    ui.text(""); ui.heading("STEERING")
    for name in STEERING_FILES:
        sf = steering_file_state(root, name); ui.status(name, sf.status, requirement=sf.requirement)
    ui.text(""); ui.heading("SPECS")
    if not specs: ui.text("  No hay specs activas.", style="muted")
    for s in specs:
        status = "complete" if s["phase"] == "done" else "approved" if s["phase"] == "verified" else "in_progress"
        detail = f"{s['phase']}" + (f" · {s['tasks_done']}/{s['tasks_total']} slices" if s["tasks_total"] else "")
        ui.status(s["name"], status, detail=detail)
    ui.text(""); ui.heading("GOBERNANZA")
    risks = list_risks(root); high = [r for r in risks if r.get("status") in {"open", "mitigating"} and r.get("severity") in {"critical", "high"}]
    ui.kv("Riesgos HIGH/CRITICAL", len(high), style="error" if high else "success")
    ui.kv("ADRs", len(list_decisions(root)))
    ui.kv("Coherencia bloqueante", len(coh.blocking), style="error" if coh.blocking else "success")
    ui.next_steps(_ordered_project_actions(root))


def cmd_project_show(args) -> None:
    root = _root(); ui = _ui(args); data = project_summary(root)
    if ui.json_mode: ui.emit_json(data); return
    ui.heading("PROYECTO")
    ui.kv("Profile", data["profile"]); ui.kv("Domain", ", ".join(data["domains"] or ["general"])); ui.kv("Steering baseline", data["baseline"] or "sin confirmar")


def cmd_project_health(args) -> None:
    root = _root(); ui = _ui(args); coh = analyze_coherence(root); risks = list_risks(root); waivers = list_waivers(root)
    checks = {
        "steering": steering_folder_status(root) == "confirmed",
        "coherence": coh.ok,
        "security_risks": not any(r.get("status") in {"open", "mitigating"} and r.get("severity") in {"critical", "high"} for r in risks),
        "waivers": not any(w.get("status") == "expired" for w in waivers),
    }
    score = round(100 * sum(checks.values()) / len(checks))
    payload = {"score": score, "checks": checks, "blocking": [f.__dict__ for f in coh.blocking]}
    if ui.json_mode: ui.emit_json(payload); return
    ui.heading("SALUD DEL PROYECTO")
    for k, ok in checks.items(): ui.status(k, "pass" if ok else "invalid")
    ui.kv("Indicador", f"{score}/100", style="success" if score == 100 else "warning")
    ui.next_steps(_ordered_project_actions(root))


def cmd_project_profile(args) -> None:
    root = _root(); ui = _ui(args); p = load_project(root)
    if getattr(args, "value", None):
        if args.value not in PROFILE_POLICIES: raise SystemExit("Profile inválido.")
        old = p.get("profile"); p["profile"] = args.value; save_project(root, p); _finish(root)
        ui.text(f"Profile actualizado: {old} → {args.value}", style="success")
        ui.next_steps([NextAction("Revalidar steering porque cambió el nivel de rigor.", "sdd steering validate all", "required")]); return
    ui.kv("Profile", p.get("profile"))


def cmd_project_domain(args) -> None:
    root = _root(); ui = _ui(args); p = load_project(root)
    action = getattr(args, "action", "list")
    value = getattr(args, "value", None)
    domains = list(p.get("domains", []))
    if action == "add" and value:
        if value not in domains: domains.append(value)
    elif action == "remove" and value:
        domains = [d for d in domains if d != value]
    p["domains"] = domains; save_project(root, p); _finish(root)
    ui.kv("Domains", ", ".join(domains or ["general"]))


# ---- Steering ----

def cmd_steering_status_v3(args) -> None:
    root = _root(); ui = _ui(args); p = load_project(root); _finish(root)
    data = {name: steering_file_state(root, name).__dict__ for name in STEERING_FILES}
    if ui.json_mode: ui.emit_json({"baseline": (p.get("steering", {}).get("baseline") or {}).get("id"), "files": data, "folder_status": steering_folder_status(root)}); return
    ui.heading("ESTADO DE STEERING")
    for name in STEERING_FILES:
        sf = steering_file_state(root, name); ui.status(name, sf.status, requirement=sf.requirement)
    ui.kv("Baseline", (p.get("steering", {}).get("baseline") or {}).get("id") or "sin confirmar")
    status = steering_folder_status(root)
    actions = []
    if status != "confirmed":
        actions.append(NextAction("Analizar el steering actual para detectar brechas y contradicciones.", "sdd steering analyze all", "current"))
        actions.append(NextAction("Validar los steering que ya consideras completos.", "sdd steering validate all", "required"))
    else:
        actions.append(NextAction("Crear una spec cuando exista trabajo no trivial.", "sdd spec new <name>", "recommended"))
    actions.append(NextAction("Solicitar refinamiento asistido si necesitas apoyo.", "sdd steering refine all", "optional", optional=True))
    ui.next_steps(actions)


def _steering_analysis(root: Path, target: str = "all", focus: str | None = None) -> dict:
    names = list(STEERING_FILES) if target in {"all", "--all"} else [target if target.endswith(".md") else f"{target}.md"]
    results = []
    for name in names:
        sf = validate_steering(root, name[:-3] if name.endswith('.md') else name, record=False).files[0]
        path = root / ".sdd" / "steering" / name
        results.append({"name": name, "status": sf.status, "problems": sf.problems, "warnings": sf.warnings, "focus": focus})
    # deterministic cross checks
    vr = validate_steering(root, record=False) if len(names) > 1 else None
    return {"files": results, "cross_errors": vr.errors if vr else [], "cross_warnings": vr.warnings if vr else []}


def cmd_steering_analyze_v3(args) -> None:
    root = _root(); ui = _ui(args); target = getattr(args, "target", None) or "all"; result = _steering_analysis(root, target, getattr(args, "focus", None))
    if ui.json_mode: ui.emit_json(result); return
    ui.heading("ANÁLISIS DE STEERING")
    for f in result["files"]:
        ui.status(f["name"], f["status"])
        for x in f["problems"]: ui.issue("warning", f"{f['name']}: {x}")
        for x in f["warnings"]: ui.issue("warning", f"{f['name']}: {x}")
    for x in result["cross_errors"]: ui.issue("blocking", x)
    for x in result["cross_warnings"]: ui.issue("warning", x)
    actions = []
    if any(f["problems"] for f in result["files"]):
        actions.append(NextAction("Corregir directamente los steering señalados o solicitar refinamiento asistido.", f"sdd steering refine {target}", "required"))
        actions.append(NextAction("Volver a analizar después de los cambios.", f"sdd steering analyze {target}", "current"))
    else:
        actions.append(NextAction("Validar formalmente el steering analizado.", f"sdd steering validate {target}", "required"))
    ui.next_steps(actions)


def cmd_steering_refine_v3(args) -> None:
    root = _root(); target = getattr(args, "target", None) or "all"; print(steering_refine_prompt(root, target, getattr(args, "focus", None)))


def cmd_steering_validate_v3(args) -> None:
    root = _root(); ui = _ui(args); target = getattr(args, "target", None) or "all"; r = validate_steering(root, target, record=True); _finish(root)
    payload = {"ok": r.ok, "files": [x.__dict__ for x in r.files], "errors": r.errors, "warnings": r.warnings}
    if ui.json_mode: ui.emit_json(payload); return
    ui.heading("VALIDACIÓN DE STEERING")
    for sf in r.files: ui.status(sf.name, sf.status, requirement=sf.requirement)
    for x in r.errors: ui.issue("blocking", x)
    for x in r.warnings: ui.issue("warning", x)
    ui.result("Steering", "pass" if r.ok else "blocked")
    if r.ok:
        # If all required files current, diff then confirm; otherwise continue file validation.
        all_r = validate_steering(root, "all", record=False)
        if all_r.ok:
            ui.next_steps([
                NextAction("Revisar cambios respecto al último baseline.", "sdd steering diff", "required"),
                NextAction("Confirmar el baseline cuando aceptes los cambios.", "sdd steering confirm", "required"),
            ])
        else:
            ui.next_steps([NextAction("Continuar validando los steering required restantes.", "sdd steering status", "current")])
    else:
        ui.next_steps([NextAction("Analizar y corregir los problemas bloqueantes.", f"sdd steering analyze {target}", "blocking")])


def cmd_steering_diff_v3(args) -> None:
    root = _root(); ui = _ui(args); diff = steering_diff(root)
    if ui.json_mode: ui.emit_json(diff); return
    ui.heading("CAMBIOS DE STEERING")
    for name, text in diff.items():
        if text == "SIN CAMBIOS": ui.status(name, "confirmed")
        elif text == "SIN BASELINE": ui.status(name, "pending", detail="sin baseline previo")
        else:
            ui.status(name, "stale")
            ui.text(text, style="muted")
    ui.next_steps([NextAction("Confirmar el nuevo baseline si los cambios son correctos.", "sdd steering confirm", "required")])


def cmd_steering_confirm_v3(args) -> None:
    root = _root(); ui = _ui(args)
    # Reuse cli human ack semantics when available; explicit --human-ack is mandatory non-interactive.
    if not getattr(args, "human_ack", False):
        if not os.isatty(0): raise SystemExit("La confirmación requiere acción humana. Usa --human-ack solo después de revisar el diff.")
        if input("Confirmación HUMANA requerida. Escribe CONFIRM para continuar: ").strip() != "CONFIRM": raise SystemExit("Confirmación cancelada.")
    try: record = confirm_steering(root)
    except ValueError as e: raise SystemExit(str(e))
    try:
        from .cli import _sync_agents_md
        _sync_agents_md(root)
    except Exception: pass
    _finish(root)
    ui.heading("STEERING BASELINE CONFIRMADO")
    ui.kv("Baseline", record["id"], style="success")
    for name in STEERING_FILES:
        sf = steering_file_state(root, name); ui.status(name, sf.status, requirement=sf.requirement)
    ui.next_steps([NextAction("Crear la primera/siguiente spec cuando corresponda.", "sdd spec new <name>", "recommended")])


# ---- Spec additions ----

def spec_refine_prompt(root: Path, name: str, phase: str | None = None, focus: str | None = None) -> str:
    sp = _spec(root, name); st = load_state(sp); p = load_project(root); phase = phase or st.get("phase", "discovery")
    return f"""# Refinamiento de Spec — {sp.name}\n\nFase: {phase}\nProfile: {p.get('profile')}\nDomains: {', '.join(p.get('domains') or ['general'])}\nFocus: {focus or 'general'}\n\nLee steering confirmado, ADRs vigentes, integraciones, riesgos y todos los artifacts actuales de esta spec. El usuario puede haber definido la feature con precisión: conserva sus decisiones explícitas y NO reinicies discovery innecesariamente.\n\nClasifica cada incertidumbre como INFER, ASK, RESEARCH, CHALLENGE o CONTINUE. Pregunta solo una decisión bloqueante por vez. Investiga hechos externos cambiantes en fuentes oficiales/primarias. Cuestiona decisiones de alto costo/riesgo sin respaldo, pero no bloquees por mera preferencia. Declara comportamiento NUEVO, CAMBIADO y PRESERVADO para proteger regresiones. No apruebes gates humanos.\n\nDespués del refinamiento ejecuta `sdd spec analyze {sp.name} --phase {phase}` y `sdd spec validate {sp.name}` según corresponda.\n"""


def cmd_spec_refine_v3(args) -> None:
    root = _root(); print(spec_refine_prompt(root, args.name, getattr(args, "phase", None), getattr(args, "focus", None)))


def cmd_spec_status_v3(args) -> None:
    root = _root(); ui = _ui(args)
    specs = [_spec(root, args.name)] if getattr(args, "name", None) else [p for p in sorted((root/".sdd/specs").iterdir()) if p.is_dir() and p.name != "_archived"]
    payload=[]
    for sp in specs:
        s=_spec_state_summary(root,sp); st=load_state(sp); s["steering_baseline"]=st.get("steering_baseline"); payload.append(s)
    if ui.json_mode: ui.emit_json(payload[0] if len(payload)==1 else payload); return
    for i,s in enumerate(payload):
        if i: ui.text("")
        ui.heading(f"SPEC — {s['name']}")
        ui.kv("Fase", s["phase"])
        ui.kv("Steering baseline", s.get("steering_baseline") or "no registrado")
        if s["tasks_total"]: ui.kv("Slices", f"{s['tasks_done']}/{s['tasks_total']}")
        ui.kv("Verification", s["verification"])
        actions=[]
        ph=s["phase"]
        if ph=="discovery": actions=[NextAction("Analizar discovery actual.", f"sdd spec analyze {s['name']} --phase discovery", "current")]
        elif ph in {"requirements","design"}: actions=[NextAction(f"Analizar {ph} actual.", f"sdd spec analyze {s['name']} --phase {ph}", "current")]
        elif ph=="tasks": actions=[NextAction("Validar el plan antes de implementar.", f"sdd task validate {s['name']}", "required")]
        elif ph=="implementation": actions=[NextAction("Continuar con el siguiente slice runnable.", f"sdd task next {s['name']}", "current")]
        elif ph=="verified": actions=[NextAction("Evaluar Definition of Done.", f"sdd spec dod {s['name']}", "required")]
        elif ph=="done": actions=[NextAction("No hay acciones obligatorias para esta spec.", None, "recommended")]
        ui.next_steps(actions)


def cmd_spec_workflow_v3(args) -> None:
    root=_root(); sp=_spec(root,args.name); st=load_state(sp); ui=_ui(args)
    if getattr(args,"workflow",None):
        if st.get("phase") not in {"discovery","requirements","design","quick"}: raise SystemExit("No cambies workflow después de planning/implementation.")
        st["workflow"]=args.workflow; save_state(sp,st); ui.text(f"Workflow actualizado a {args.workflow}",style="success"); return
    # risk-aware recommendation based on text and project context
    text="\n".join(f.read_text(encoding="utf-8",errors="ignore") for f in sp.glob("*.md"))
    high=bool(re.search(r"auth|security|mfa|payment|migration|personal data|privilege|concurr|moodle|external",text,re.I))
    recommendation="requirements-first" if high else "quick"
    ui.heading("EVALUACIÓN DE WORKFLOW"); ui.kv("Actual",st.get("workflow")); ui.kv("Recomendado",recommendation,style="warning" if recommendation!=st.get("workflow") else "success")
    ui.next_steps([NextAction("Aceptar la recomendación si corresponde.",f"sdd spec workflow {sp.name} {recommendation}","recommended")])


# ---- Tasks ----

def cmd_task_analyze_v3(args) -> None:
    root=_root(); sp=_spec(root,args.name); ui=_ui(args); plan=plan_from_file(sp/"tasks.md")
    tasks=parse_tasks((sp/"tasks.md").read_text(encoding="utf-8")); roots=[t for t in tasks if t.indent==0]
    payload={"ok":plan.ok,"errors":plan.errors,"conflicts":plan.conflicts,"waves":plan.waves,"slices":[{"id":t.id,"title":t.title,"type":t.task_type,"writes":t.writes,"depends":sorted(t.depends_on)} for t in roots]}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("ANÁLISIS DEL PLAN")
    for e in plan.errors:ui.issue("blocking",e)
    for c in plan.conflicts:ui.issue("warning",c)
    for t in roots:
        if t.task_type=="slice" and len(t.evidence)>6:ui.issue("warning",f"Slice {t.id} puede ser demasiado grande; contiene mucha evidencia declarada")
    if plan.ok: ui.result("Plan","pass");ui.next_steps([NextAction("Validar formalmente el plan.",f"sdd task validate {sp.name}","required")])
    else: ui.result("Plan","blocked");ui.next_steps([NextAction("Corregir el plan o pedir refinamiento asistido.",f"sdd task refine {sp.name}","blocking")])


def cmd_task_refine_v3(args) -> None:
    root=_root(); sp=_spec(root,args.name)
    print(f"""# Refinamiento de Planning — {sp.name}\n\nLee requirements/design aprobados y tasks.md. Propón slices verticales pequeñas, observables y verificables. No planifiques 'todo backend' seguido de 'todo frontend'. Cada root task debe declarar `_Type: slice|enabling|migration|operational_`, Requirements, Design, Evidence, Depends, Writes y Reads. Evita 4+ enabling tasks antes del primer slice funcional. Construye un DAG sin ciclos y conserva ownership que permita paralelismo seguro. No modifiques requirements/design para acomodar el plan: si hace falta, detente y clasifica el impacto.\n\nDespués ejecuta `sdd task analyze {sp.name}` y `sdd task validate {sp.name}`.\n""")


def cmd_task_validate_v3(args) -> None:
    root=_root(); sp=_spec(root,args.name); ui=_ui(args); report=validate_spec(sp,strict=True); plan=plan_from_file(sp/"tasks.md")
    errors=list(report.errors)+list(plan.errors)
    payload={"ok":not errors,"errors":errors,"warnings":report.warnings,"waves":plan.waves,"conflicts":plan.conflicts}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("VALIDACIÓN DEL PLAN")
    for e in errors:ui.issue("blocking",e)
    for w in report.warnings:ui.issue("warning",w)
    if errors:ui.result("Planning","blocked");ui.next_steps([NextAction("Corregir el plan y volver a validar.",f"sdd task analyze {sp.name}","blocking")]);return
    with spec_lock(sp):
        st=load_state(sp);st["phase"]="implementation";save_state(sp,st)
    _finish(root);ui.result("Planning","pass");ui.next_steps([NextAction("Consultar el primer slice runnable.",f"sdd task next {sp.name}","current")])


def _task_by_id(sp:Path,tid:str):
    tasks=parse_tasks((sp/"tasks.md").read_text(encoding="utf-8"));return next((t for t in tasks if t.id==tid and t.indent==0),None)


def cmd_task_status_v3(args)->None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);st=load_state(sp);task=_task_by_id(sp,args.id) if getattr(args,"id",None) else None
    if task:
        check=st.get("task_runtime",{}).get("checks",{}).get(task.id,{})
        payload={"id":task.id,"title":task.title,"mark":task.mark,"active":st.get("task_runtime",{}).get("active")==task.id,"check":check,"writes":task.writes,"depends":sorted(task.depends_on)}
        if ui.json_mode:ui.emit_json(payload);return
        ui.heading(f"SLICE {task.id} — {task.title}");ui.kv("Estado","DONE" if task.mark=="x" else "IMPLEMENTING" if payload["active"] else "READY/PENDING");ui.kv("Depends",", ".join(sorted(task.depends_on)) or "none");ui.kv("Writes",", ".join(task.writes) or "none");ui.kv("Último check",check.get("status","never"));
        ui.next_steps([NextAction("Ejecutar check cuando el comportamiento esté implementado.",f"sdd task check {sp.name} {task.id}","current")]);return
    # whole spec task status
    tasks=parse_tasks((sp/"tasks.md").read_text(encoding="utf-8"));roots=[t for t in tasks if t.indent==0]
    if ui.json_mode:ui.emit_json([{"id":t.id,"title":t.title,"done":t.mark=="x"} for t in roots]);return
    ui.heading("ESTADO DE SLICES")
    for t in roots:ui.status(f"{t.id} {t.title}","complete" if t.mark=="x" else "in_progress" if st.get("task_runtime",{}).get("active")==t.id else "pending")
    ui.next_steps([NextAction("Consultar el siguiente slice runnable.",f"sdd task next {sp.name}","current")])


def cmd_task_start_v3(args)->None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);task=_task_by_id(sp,args.id)
    if not task:raise SystemExit("Slice no encontrado.")
    tasks=parse_tasks((sp/"tasks.md").read_text(encoding="utf-8"));done={t.id for t in tasks if t.indent==0 and t.mark=="x"}
    missing=task.depends_on-done
    if missing:raise SystemExit("Slice bloqueado por dependencias: "+", ".join(sorted(missing)))
    # Baseline de spec se captura UNA vez antes del primer cambio y se conserva durante toda la spec.
    baseline=load_baseline(root,sp.name)
    if not baseline:
        baseline=create_baseline(root,sp.name,run_gates=True)
    if baseline.get("status")!="pass":raise SystemExit("Baseline de regresión previo falló. No inicies cambios sobre una base ya roja.")
    create_task_snapshot(root,sp.name,task.id)
    with spec_lock(sp):
        st=load_state(sp);st.setdefault("task_runtime",{}).setdefault("checks",{});st["task_runtime"]["active"]=task.id;st["task_runtime"]["started_at"]=now_iso();st.setdefault("regression",{}).update({"baseline_id":baseline["id"],"status":"baseline","last_check_at":None});st["phase"]="implementation";save_state(sp,st)
    _finish(root);ui.heading("SLICE INICIADO");ui.kv("Slice",f"{task.id} — {task.title}");ui.kv("Regression baseline",baseline["id"],style="success");ui.kv("Writes",", ".join(task.writes) or "none");ui.next_steps([NextAction("Implementar únicamente el alcance de este slice y comprobarlo al terminar.",f"sdd task check {sp.name} {task.id}","current")])


def cmd_task_check_v3(args)->None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);task=_task_by_id(sp,args.id)
    if not task:raise SystemExit("Slice no encontrado.")
    st=load_state(sp)
    if st.get("task_runtime",{}).get("active")!=task.id:raise SystemExit("El slice no está activo. Usa `sdd task start`.")
    scope=check_task_scope(root,sp.name,task.id,task.writes)
    reg=check_regression(root,sp.name,run_gates=True)
    errors=list(scope.errors)+list(reg.errors)
    # Structural/current upstream gates.
    report=validate_spec(sp,strict=True)
    errors.extend(report.errors)
    status="pass" if not errors else "failed"
    check={"status":status,"checked_at":now_iso(),"baseline_id":reg.baseline_id,"changed_files":scope.changed_files,"errors":errors,"code_hash":__import__('sdd.core',fromlist=['code_fingerprint']).code_fingerprint(root)}
    with spec_lock(sp):
        st=load_state(sp);st.setdefault("task_runtime",{}).setdefault("checks",{})[task.id]=check;st.setdefault("regression",{}).update({"status":status,"last_check_at":now_iso()});save_state(sp,st)
    _finish(root)
    if ui.json_mode:ui.emit_json(check);return
    ui.heading("CHECK DE SLICE");ui.status("Scope","pass" if scope.ok else "invalid");ui.status("Regression","pass" if reg.ok else "invalid");ui.kv("Archivos cambiados",len(scope.changed_files));
    for e in errors:ui.issue("blocking",e)
    if status=="pass":
        ui.result("Slice","pass");ui.next_steps([NextAction("Registrar/revisar review independiente si la policy lo exige.",f"sdd review packet implementation {sp.name}","required" if load_state(sp).get('review_policy')=='required' else "recommended"),NextAction("Completar el slice cuando review/evidencia estén vigentes.",f"sdd task complete {sp.name} {task.id}","current")])
    else:
        ui.result("Slice","blocked");ui.next_steps([NextAction("Corregir los fallos sin ampliar silenciosamente el scope.",f"sdd task status {sp.name} {task.id}","blocking"),NextAction("Ejecutar nuevamente el check.",f"sdd task check {sp.name} {task.id}","required")])


def cmd_task_complete_v3(args)->None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);task=_task_by_id(sp,args.id)
    if not task:raise SystemExit("Slice no encontrado.")
    st=load_state(sp);check=st.get("task_runtime",{}).get("checks",{}).get(task.id,{})
    if check.get("status")!="pass":raise SystemExit("Slice no tiene un `task check` PASS current.")
    from .core import code_fingerprint
    if check.get("code_hash")!=code_fingerprint(root):raise SystemExit("El código cambió después del último check; vuelve a ejecutar `sdd task check`.")
    if st.get("review_policy")=="required":
        ok,reason=review_is_current(root,sp,"implementation")
        if not ok:raise SystemExit("Review independiente requerido/current: "+reason)
    text=(sp/"tasks.md").read_text(encoding="utf-8")
    new,changed=set_task_mark(text,task.id,"x")
    if not changed:raise SystemExit("No se pudo marcar slice.")
    # Los subtasks son checklist interno del slice; un `task complete` válido los cierra junto al root.
    descendants=[t.id for t in parse_tasks(new) if t.id.startswith(task.id+".")]
    for did in descendants:
        new,_=set_task_mark(new,did,"x")
    atomic_write_text(sp/"tasks.md",new)
    st=load_state(sp);st.setdefault("task_runtime",{})["active"]=None;save_state(sp,st);_finish(root)
    ui.heading("SLICE COMPLETADO");ui.status(f"{task.id} {task.title}","complete");ui.next_steps([NextAction("Consultar el siguiente slice runnable.",f"sdd task next {sp.name}","current")])


def cmd_task_waves_v3(args)->None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);plan=plan_from_file(sp/"tasks.md")
    payload={"ok":plan.ok,"waves":plan.waves,"conflicts":plan.conflicts,"errors":plan.errors}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("WAVES DE EJECUCIÓN")
    for i,w in enumerate(plan.waves,1):ui.text(f"Wave {i}: {', '.join(w)}",style="info")
    for c in plan.conflicts:ui.issue("warning",c)


# ---- Regression / coherence / impact ----

def cmd_regression_baseline(args)->None:
    root=_root();ui=_ui(args);record=create_baseline(root,args.name,run_gates=not getattr(args,"no_gates",False));
    if ui.json_mode:ui.emit_json(record);return
    ui.heading("BASELINE DE REGRESIÓN");ui.kv("ID",record["id"]);ui.status("Estado","pass" if record["status"]=="pass" else "invalid");ui.next_steps([NextAction("Iniciar el cambio solo si baseline está verde.",f"sdd task next {args.name}","current")])


def cmd_regression_check(args)->None:
    root=_root();ui=_ui(args);r=check_regression(root,args.name,run_gates=not getattr(args,"no_gates",False))
    payload=r.__dict__
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("CONTROL DE REGRESIÓN");ui.kv("Baseline",r.baseline_id or "none");ui.kv("Archivos cambiados",len(r.changed_files));
    for e in r.errors:ui.issue("blocking",e)
    ui.result("Regresión","pass" if r.ok else "blocked")
    ui.next_steps([NextAction("Si está en PASS, continuar con verificación/review correspondiente.",f"sdd spec status {args.name}","current")] if r.ok else [NextAction("Corregir la regresión y repetir el check.",f"sdd regression check {args.name}","blocking")])


def cmd_regression_status(args)->None:
    root=_root();ui=_ui(args);b=load_baseline(root,args.name);payload=b or {"status":"never"}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("ESTADO DE REGRESIÓN");ui.kv("Baseline",payload.get("id","none"));ui.kv("Estado",payload.get("status","never"))


def cmd_coherence(args)->None:
    root=_root();ui=_ui(args);r=analyze_coherence(root,getattr(args,"spec",None));payload={"ok":r.ok,"findings":[f.__dict__ for f in r.findings]}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("ANÁLISIS DE COHERENCIA")
    if not r.findings:ui.status("Coherencia global","pass")
    for f in r.findings:ui.issue(f.severity,f"{f.code}: {f.message}")
    ui.result("Coherencia","pass" if r.ok else "blocked")
    if r.blocking:ui.next_steps([NextAction("Resolver primero el conflicto bloqueante con mayor impacto.",None,"blocking"),NextAction("Repetir el análisis después de corregirlo.","sdd coherence"+(f" --spec {args.spec}" if getattr(args,'spec',None) else ""),"required")])


def cmd_impact(args)->None:
    root=_root();ui=_ui(args);r=impact_analysis(root,args.target)
    if ui.json_mode:ui.emit_json(r);return
    ui.heading("ANÁLISIS DE IMPACTO");ui.kv("Target",r["target"]);ui.kv("Nivel",r["impact_level"],style="warning" if r["impact_level"]!="LOW" else "success")
    for key,vals in r["references"].items():
        if vals:ui.text(f"{key}: {len(vals)}",style="info");[ui.text(f"  - {x}",style="muted") for x in vals[:12]]


# ---- Decisions / risks / integrations / assumptions / debt / waivers ----

def cmd_decision_new(args)->None:
    root=_root();ui=_ui(args);p=create_decision(root,args.title);_finish(root);ui.text(f"Creado: {p.relative_to(root)}",style="success");ui.next_steps([NextAction("Completar el ADR y analizarlo antes de aceptarlo.",f"sdd decision analyze {p.name.split('-')[0]+'-'+p.name.split('-')[1]}","required")])


def cmd_decision_list(args)->None:
    root=_root();ui=_ui(args);items=list_decisions(root)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("DECISIONES / ADR")
    for d in items:ui.status(f"{d['id']} {d['title']}","approved" if d['status']=="accepted" else "pending" if d['status']=="proposed" else d['status'])


def cmd_decision_show(args)->None:
    root=_root();ui=_ui(args);d=next((x for x in list_decisions(root) if x['id']==args.id.upper()),None)
    if not d:raise SystemExit("ADR no encontrado.")
    if ui.json_mode:ui.emit_json(d);return
    ui.heading(d['title']);ui.kv("ID",d['id']);ui.kv("Status",d['status']);ui.kv("Supersedes",d.get('supersedes'));ui.kv("Superseded by",d.get('superseded_by'))


def cmd_decision_analyze(args)->None:
    root=_root();ui=_ui(args);r=decision_analysis(root,args.id)
    if ui.json_mode:ui.emit_json(r);return
    ui.heading("ANÁLISIS DE ADR");
    for e in r['errors']:ui.issue('blocking',e)
    for w in r['warnings']:ui.issue('warning',w)
    ui.result("ADR","pass" if r['ok'] and not r['warnings'] else "pending" if r['ok'] else "blocked")
    if r['ok'] and not r['warnings']:ui.next_steps([NextAction("Aceptar el ADR si la decisión es correcta.",f"sdd decision accept {args.id}","required")])


def _human_gate(args,word:str)->None:
    if getattr(args,"human_ack",False):return
    if not os.isatty(0):raise SystemExit(f"Acción humana requerida. Usa --human-ack solo después de revisar y decidir {word}.")
    if input(f"Escribe {word} para continuar: ").strip()!=word:raise SystemExit("Acción cancelada.")


def cmd_decision_accept(args)->None:
    _human_gate(args,"ACCEPT");root=_root();ui=_ui(args);r=decision_analysis(root,args.id)
    if r['errors'] or r['warnings']:raise SystemExit("No se acepta ADR con placeholders/brechas pendientes. Ejecuta `sdd decision analyze`.")
    set_decision_status(root,args.id,"accepted");_finish(root);ui.text(f"{args.id.upper()} ACCEPTED",style="success");ui.next_steps([NextAction("Revisar coherencia global después de una decisión transversal.","sdd coherence","required")])


def cmd_decision_reject(args)->None:
    _human_gate(args,"REJECT");root=_root();set_decision_status(root,args.id,"rejected");_finish(root);_ui(args).text(f"{args.id.upper()} REJECTED",style="muted")


def cmd_decision_supersede(args)->None:
    _human_gate(args,"SUPERSEDE");root=_root();set_decision_status(root,args.id,"superseded",successor=args.successor);_finish(root);ui=_ui(args);ui.text(f"{args.id.upper()} SUPERSEDED por {args.successor.upper()}",style="warning");ui.next_steps([NextAction("Revisar referencias obsoletas.","sdd coherence","required")])


def cmd_risk_add(args)->None:
    root=_root();ui=_ui(args);item=add_risk(root,args.title,args.severity,source=getattr(args,'source','manual'),mitigation=getattr(args,'mitigation','') or '',owner=getattr(args,'owner','') or '');_finish(root);ui.text(f"{item['id']} creado",style="success")


def cmd_risk_list(args)->None:
    root=_root();ui=_ui(args);items=list_risks(root)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("RIESGOS")
    sev_order={'critical':0,'high':1,'medium':2,'low':3}
    for r in sorted(items,key=lambda x:(sev_order.get(x.get('severity'),9),x.get('id'))):
        status='critical' if r.get('severity')=='critical' and r.get('status') in {'open','mitigating'} else 'invalid' if r.get('severity')=='high' and r.get('status') in {'open','mitigating'} else 'complete' if r.get('status') in {'mitigated','closed'} else 'pending'
        ui.status(f"{r['id']} {r['title']}",status,detail=f"{r['severity']} · {r['status']}")


def cmd_risk_show(args)->None:
    root=_root();ui=_ui(args);item=next((r for r in list_risks(root) if r.get('id')==args.id.upper()),None)
    if not item:raise SystemExit("Risk no encontrado.")
    if ui.json_mode:ui.emit_json(item);return
    ui.heading(f"{item['id']} — {item['title']}");
    for k in ('severity','status','source','owner','mitigation','reason'):ui.kv(k,item.get(k,''))


def cmd_risk_update(args)->None:
    root=_root();ui=_ui(args)
    if args.status=='accepted':_human_gate(args,'ACCEPT')
    item=update_risk(root,args.id,args.status,reason=getattr(args,'reason','') or '',mitigation=getattr(args,'mitigation',None),owner=getattr(args,'owner',None));_finish(root);ui.text(f"{item['id']} → {item['status']}",style="success")


def cmd_integration_add(args)->None:
    root=_root();ui=_ui(args);p=add_integration(root,args.name,purpose=getattr(args,'purpose','') or '',auth=getattr(args,'auth','unknown'));_finish(root);ui.text(f"Creado: {p.relative_to(root)}",style="success");ui.next_steps([NextAction("Completar owner, source_of_truth, failure policy y documentación oficial en el JSON.",f"sdd integration validate {p.stem.split('-')[0]+'-'+p.stem.split('-')[1]}","required")])


def cmd_integration_list(args)->None:
    root=_root();ui=_ui(args);items=list_integrations(root)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("INTEGRACIONES")
    for x in items:ui.status(f"{x.get('id')} {x.get('name')}","complete" if x.get('status')=='validated' else "pending")


def cmd_integration_show(args)->None:
    root=_root();ui=_ui(args);p,item=find_integration(root,args.target)
    if ui.json_mode:ui.emit_json(item);return
    ui.heading(f"INTEGRACIÓN — {item.get('name')}");ui.kv("ID",item.get('id'));ui.kv("Status",item.get('status'));ui.kv("Purpose",item.get('purpose'));ui.kv("Owner",item.get('owner'));ui.kv("Auth",(item.get('authentication') or {}).get('method'))
    sot=item.get('source_of_truth') or {}
    if sot:ui.text("Source of truth:",style="heading");[ui.kv(k,v) for k,v in sot.items()]


def cmd_integration_validate(args)->None:
    root=_root();ui=_ui(args);p,item=find_integration(root,args.target);errors=validate_integration(item)
    conflicts=integration_source_conflicts(root);errors+=conflicts
    if not errors:item['status']='validated';atomic_save_json(p,item)
    _finish(root)
    for e in errors:ui.issue('blocking',e)
    ui.result("Integración","pass" if not errors else "blocked")
    if not errors:ui.next_steps([NextAction("Revisar coherencia con specs/ADRs.","sdd coherence","recommended")])


def cmd_assumption_add(args)->None:
    root=_root();item=add_assumption(root,args.text,source=getattr(args,'source','manual'));_finish(root);_ui(args).text(f"{item['id']} creado",style="success")


def cmd_assumption_list(args)->None:
    root=_root();ui=_ui(args);items=list_assumptions(root)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("SUPUESTOS")
    for a in items:ui.status(f"{a['id']} {a['text']}","complete" if a['status']=='validated' else "invalid" if a['status']=='invalidated' else "stale" if a['status']=='expired' else "pending",detail=a['status'])


def cmd_assumption_update(args)->None:
    root=_root();item=update_assumption(root,args.id,args.status,evidence=getattr(args,'evidence','') or '');_finish(root);_ui(args).text(f"{item['id']} → {item['status']}",style="success")


def cmd_debt_add(args)->None:
    root=_root();item=add_debt(root,args.title,severity=args.severity,target=getattr(args,'target','') or '',reason=getattr(args,'reason','') or '');_finish(root);_ui(args).text(f"{item['id']} creado",style="success")


def cmd_waiver_add(args)->None:
    _human_gate(args,'APPROVE');root=_root();item=add_waiver(root,args.control,args.reason,args.expires,approved_by=args.approved_by,compensating_control=getattr(args,'compensating_control','') or '');_finish(root);_ui(args).text(f"{item['id']} activo hasta {item['expires']}",style="warning")


def cmd_waiver_list(args)->None:
    root=_root();ui=_ui(args);items=list_waivers(root)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("WAIVERS")
    for w in items:ui.status(f"{w['id']} {w['control']}","stale" if w['status']=='expired' else "pending" if w['status']=='active' else "complete",detail=w['status'])


# ---- Release / config / why / related ----

def cmd_release_readiness(args)->None:
    root=_root();ui=_ui(args);r=release_readiness(root,full=getattr(args,'full',False));payload={"ok":r.ok,"checks":[{"name":n,"ok":ok,"detail":d} for n,ok,d in r.checks],"gates":r.gate_results}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("RELEASE READINESS")
    for n,ok,d in r.checks:ui.status(n,"pass" if ok else "invalid",detail=d or None)
    ui.result("Release","pass" if r.ok else "blocked")
    if r.ok:ui.next_steps([NextAction("Crear baseline de release.","sdd release create <version>","required")])
    else:ui.next_steps([NextAction("Resolver primero el control bloqueante mostrado arriba.","sdd status","blocking")])


def cmd_release_create(args)->None:
    _human_gate(args,'RELEASE');root=_root();ui=_ui(args);r=release_readiness(root,full=True)
    if not r.ok:raise SystemExit("Release bloqueado; ejecuta `sdd release readiness --full`.")
    p=create_release(root,args.version,r);_finish(root);ui.heading("RELEASE BASELINE CREADO");ui.kv("Version",args.version);ui.kv("Evidence",p.relative_to(root));ui.next_steps([NextAction("El deployment queda a cargo del pipeline/adaptador de despliegue del proyecto.",None,"recommended")])


def cmd_release_show(args)->None:
    root=_root();ui=_ui(args);p=root/".sdd/releases"/args.version/"release.json"
    if not p.exists():raise SystemExit("Release no encontrado.")
    data=json.loads(p.read_text(encoding='utf-8'))
    if ui.json_mode:ui.emit_json(data);return
    ui.heading(f"RELEASE {args.version}");ui.kv("Status",data.get('status'));ui.kv("Git",data.get('git_commit'));ui.kv("Steering",data.get('steering_baseline'));ui.kv("Specs",len(data.get('specs',[])))


def cmd_config_show(args)->None:
    root=_root();ui=_ui(args);p=load_project(root)
    if ui.json_mode:ui.emit_json(p);return
    ui.heading("CONFIGURACIÓN");ui.kv("ui.language",p.get('ui',{}).get('language'));ui.kv("ui.color",p.get('ui',{}).get('color'));ui.kv("profile",p.get('profile'));ui.kv("domains",', '.join(p.get('domains') or ['general']))


def cmd_config_set(args)->None:
    root=_root();ui=_ui(args);p=load_project(root);key=args.key;value=args.value
    if key=='ui.language':p.setdefault('ui',{})['language']=value
    elif key=='ui.color':p.setdefault('ui',{})['color']=value
    else:raise SystemExit("Config key no soportada por v3.")
    save_project(root,p);ui.text(f"{key} = {value}",style="success")


def cmd_related(args)->None:
    root=_root();ui=_ui(args);items=related_artifacts(root,args.target)
    if ui.json_mode:ui.emit_json(items);return
    ui.heading(f"ARTEFACTOS RELACIONADOS — {args.target}");[ui.text(f"- {x}") for x in items]


def cmd_why(args)->None:
    root=_root();ui=_ui(args);items=related_artifacts(root,args.target)
    ui.heading(f"POR QUÉ / TRAZABILIDAD — {args.target}")
    if not items:ui.text("No se encontraron referencias explícitas. La relación semántica puede requerir análisis por agente.",style="warning");return
    ui.text("El target aparece explícitamente en:",style="info");[ui.text(f"- {x}",style="muted") for x in items]


def cmd_adapter_list_v3(args) -> None:
    root=_root();ui=_ui(args)
    items={
        "codex": (root/".codex/hooks.json").exists(),
        "claude": (root/".claude/settings.json").exists() or (root/"CLAUDE.md").exists(),
        "opencode": (root/"opencode.json").exists() and (root/".opencode/plugins/sdd-guard.js").exists(),
    }
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("ADAPTERS")
    for k,v in items.items():ui.status(k,"complete" if v else "not_started")


def cmd_adapter_sync_v3(args) -> None:
    # Sync only an already-installed adapter; do not silently install new integrations.
    root=_root();agent=args.agent
    installed={
        "codex": (root/".codex/hooks.json").exists(),
        "claude": (root/".claude/settings.json").exists() or (root/"CLAUDE.md").exists(),
        "opencode": (root/"opencode.json").exists() or (root/".opencode/plugins/sdd-guard.js").exists(),
    }
    if not installed.get(agent):raise SystemExit(f"Adapter {agent} no está instalado. Usa `sdd adapter install {agent}`.")
    from .cli import cmd_adapter_install
    ns=Namespace(agent=agent,force=True)
    cmd_adapter_install(ns)
    _finish(root)

# ---- Additional v3 daily UX / intelligence commands ----

def cmd_task_next_v3(args) -> None:
    root=_root();sp=_spec(root,args.name);ui=_ui(args);tasks=parse_tasks((sp/"tasks.md").read_text(encoding="utf-8"));selected,conflicts=runnable_slices(tasks)
    data={"runnable":[{"id":t.id,"title":t.title,"type":t.task_type,"writes":sorted(t.writes),"evidence":sorted(t.evidence)} for t in selected],"conflicts":conflicts}
    if getattr(args,"json",False) or ui.json_mode:ui.emit_json(data);return
    ui.heading("SIGUIENTES SLICES RUNNABLE")
    if not selected:
        ui.text("No hay slices runnable: pueden estar completos o bloqueados por dependencias.",style="warning")
        return
    for t in selected:
        ui.status(f"{t.id} {t.title}","pending",detail=f"type={t.task_type}")
        ui.kv("  Writes",", ".join(sorted(t.writes)) or "none")
    for c in conflicts:ui.issue("warning",f"Paralelismo diferido por write conflict: {c}")
    # Do not auto-start; human/agent chooses among safe runnable slices.
    first=selected[0]
    ui.next_steps([
        NextAction(f"Iniciar Slice {first.id} cuando decidas trabajarla.",f"sdd task start {sp.name} {first.id}","current"),
        NextAction("Ver waves de ejecución si vas a paralelizar trabajo.",f"sdd task waves {sp.name}","optional",optional=True),
    ])


def cmd_research_check_v3(args) -> None:
    from datetime import date
    from .intelligence import parse_research_sources
    from .governance import research_freshness
    root=_root();ui=_ui(args);max_age=getattr(args,"max_age",180);items=[]
    specs=[]
    if getattr(args,"name",None):specs=[_spec(root,args.name)]
    else:
        d=root/".sdd/specs";specs=[p for p in d.iterdir() if p.is_dir() and p.name!="_archived"] if d.exists() else []
    today=date.today()
    for sp in specs:
        rp=sp/"research.md"
        if not rp.exists():continue
        for src in parse_research_sources(rp.read_text(encoding="utf-8")):
            try:age=(today-date.fromisoformat(src["accessed"])).days
            except Exception:age=None
            items.append({"scope":sp.name,**src,"age_days":age,"status":"stale" if age is None or age>max_age else "current"})
    items.extend({"scope":"project",**x} for x in research_freshness(root,max_age_days=max_age))
    if ui.json_mode:ui.emit_json(items);return
    ui.heading("FRESCURA DE RESEARCH")
    if not items:ui.text("No hay evidencia research registrada.",style="muted")
    for x in items:
        label=x.get('id') or Path(x.get('path','research')).name
        ui.status(f"{x.get('scope')} · {label}","stale" if x.get('status')!='current' else "complete",detail=f"{x.get('age_days')} días" if x.get('age_days') is not None else "fecha desconocida")
    stale=[x for x in items if x.get('status')!='current']
    if stale:ui.next_steps([NextAction("Revalidar primero la evidencia stale que afecte decisiones actuales.",f"sdd research refresh {getattr(args,'name',None) or '<spec>'}","required")])


def cmd_research_refresh_v3(args) -> None:
    root=_root();name=getattr(args,'name',None)
    scope=f".sdd/specs/{slugify(name)}/research.md" if name else ".sdd/research/"
    print(f"""# Refresh de Research — SDD v3\n\nScope: {scope}\n\nRevalida únicamente evidencia que esté stale o sea material para decisiones vigentes. Usa fuentes STANDARD/OFFICIAL/PRIMARY actuales. Registra fecha de acceso, hallazgo factual, aplicabilidad, limitaciones e incertidumbre. Si una fuente cambió una conclusión, marca la decisión/ADR/spec afectada y ejecuta `sdd impact <artifact>` y `sdd coherence`. No alteres una decisión humana silenciosamente. Responde en español.\n""")


def cmd_integration_analyze_v3(args) -> None:
    root=_root();ui=_ui(args);p,item=find_integration(root,args.target);errors=validate_integration(item);warnings=[]
    docs=item.get('documentation') or {}
    if docs.get('official') and not docs.get('verified_at'):warnings.append('documentación oficial registrada pero sin verified_at')
    if not item.get('source_of_truth'):warnings.append('source_of_truth vacío; confirma si la integración es o no autoritativa para algún dato')
    fp=item.get('failure_policy') or {}
    if not fp.get('timeout'):warnings.append('timeout no definido')
    if not fp.get('retries'):warnings.append('retry policy no definida')
    if ui.json_mode:ui.emit_json({"errors":errors,"warnings":warnings,"integration":item});return
    ui.heading(f"ANÁLISIS DE INTEGRACIÓN — {item.get('name')}")
    for e in errors:ui.issue('blocking',e)
    for w in warnings:ui.issue('warning',w)
    if not errors:ui.result('Integración','pending' if warnings else 'pass')
    ui.next_steps([NextAction("Completar/corregir el registro y validarlo.",f"sdd integration validate {args.target}","required")] if errors or warnings else [NextAction("Revisar coherencia con specs y decisiones.","sdd coherence","recommended")])


def cmd_risk_analyze_v3(args) -> None:
    root=_root();ui=_ui(args);item=next((r for r in list_risks(root) if r.get('id')==args.id.upper()),None)
    if not item:raise SystemExit('Risk no encontrado.')
    issues=[]
    if item.get('severity') in {'high','critical'} and not item.get('owner'):issues.append('riesgo HIGH/CRITICAL sin owner')
    if item.get('status') in {'open','mitigating'} and not item.get('mitigation'):issues.append('mitigación no definida')
    if ui.json_mode:ui.emit_json({"risk":item,"issues":issues});return
    ui.heading(f"ANÁLISIS DE RIESGO — {item['id']}")
    for x in issues:ui.issue('warning',x)
    ui.result('Risk','pending' if issues or item.get('status') in {'open','mitigating'} else 'pass')


def cmd_intelligence_project_status(args) -> None:
    from .governance import list_debt
    root=_root();ui=_ui(args);coh=analyze_coherence(root);ass=list_assumptions(root);risks=list_risks(root);dec=list_decisions(root);debt=list_debt(root)
    stale_ass=[a for a in ass if a.get('status') in {'open','expired','invalidated'}]
    proposed=[d for d in dec if d.get('status')=='proposed']
    high=[r for r in risks if r.get('status') in {'open','mitigating'} and r.get('severity') in {'high','critical'}]
    payload={"open_assumptions":len(stale_ass),"proposed_decisions":len(proposed),"open_high_risks":len(high),"coherence_blockers":len(coh.blocking),"open_debt":len([d for d in debt if d.get('status')!='resolved'])}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading("PROJECT INTELLIGENCE")
    ui.kv("Supuestos abiertos/invalid",payload['open_assumptions'],style='warning' if payload['open_assumptions'] else 'success')
    ui.kv("ADRs proposed",payload['proposed_decisions'],style='warning' if payload['proposed_decisions'] else 'success')
    ui.kv("Riesgos HIGH/CRITICAL",payload['open_high_risks'],style='error' if payload['open_high_risks'] else 'success')
    ui.kv("Conflictos bloqueantes",payload['coherence_blockers'],style='error' if payload['coherence_blockers'] else 'success')
    ui.kv("Technical debt abierto",payload['open_debt'],style='warning' if payload['open_debt'] else 'success')
    ui.next_steps(_ordered_project_actions(root))


def cmd_explain(args) -> None:
    topic=getattr(args,'topic','current')
    root=_root();ui=_ui(args)
    texts={
        'steering':'Steering contiene reglas globales y estables del proyecto. Se puede editar libremente; refine es opcional. Analyze critica, validate verifica el profile y confirm crea un baseline humano.',
        'profile':'Profile define el nivel mínimo de rigor (prototype, standard, production, high-assurance). No elige stack ni dominio.',
        'domain':'Domain aporta contexto para preguntas/análisis inteligentes. No impone arquitectura, tecnología ni reglas de negocio.',
        'regression':'Regression Safety exige que lo nuevo funcione y que el comportamiento no autorizado para cambiar siga funcionando. Baseline se captura antes del primer cambio.',
        'adr':'Un ADR conserva una decisión transversal, duradera y costosa de revertir; research explica qué sabemos, ADR qué decidimos.',
        'current':'El comando `sdd status` muestra dónde estás y los siguientes pasos ordenados por prioridad y secuencia.',
    }
    ui.heading(f"EXPLICACIÓN — {topic}");ui.text(texts.get(topic,'Tema no documentado en ayuda corta. Usa `sdd --help` o el subcomando `--help`.'))


def cmd_context(args) -> None:
    root=_root();ui=_ui(args);sp=_spec(root,args.name);st=load_state(sp);project=load_project(root)
    related=related_artifacts(root,sp.name)
    payload={"spec":sp.name,"phase":st.get('phase'),"steering_baseline":st.get('steering_baseline'),"profile":project.get('profile'),"domains":project.get('domains',[]),"related":related}
    if ui.json_mode:ui.emit_json(payload);return
    ui.heading(f"CONTEXT PACK — {sp.name}");ui.kv('Fase',st.get('phase'));ui.kv('Steering',st.get('steering_baseline'));ui.kv('Profile',project.get('profile'));ui.text('Artifacts relacionados:',style='heading');[ui.text(f'- {x}',style='muted') for x in related[:30]]
