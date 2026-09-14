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
from .parsers import parse_design_decisions, parse_frontmatter, parse_requirement_ids, parse_tasks, set_task_mark
from .quality import quality_gates_from_project, run_gate
from .validation import ValidationReport, lint_design, lint_requirements, lint_tasks, validate_spec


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


def _print_report(report: ValidationReport) -> None:
    for e in report.errors:
        print(f"ERROR: {e}")
    for w in report.warnings:
        print(f"WARN:  {w}")


def _require_current_approvals(spec_dir: Path, state: dict) -> None:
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
    root = Path.cwd().resolve()
    for d in (root / ".sdd" / "steering", root / ".sdd" / "specs"):
        d.mkdir(parents=True, exist_ok=True)
    _sync_agents_md(root)
    print(f"SDD inicializado en {root / '.sdd'}")
    if args.with_hooks:
        cmd_hooks_install(args)
    else:
        print("Siguiente: `sdd steering init`, completa steering y ejecuta `sdd steering sync`.")


def cmd_steering_init(args) -> None:
    root = _root()
    sdir = root / ".sdd" / "steering"
    sdir.mkdir(parents=True, exist_ok=True)
    files = {"product.md": T.product_md(), "tech.md": T.tech_md(), "structure.md": T.structure_md()}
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
    spec_dir.mkdir(parents=True)
    atomic_write_text(spec_dir / "requirements.md", T.requirements_md(name))
    atomic_write_text(spec_dir / "design.md", T.design_locked_md(name))
    atomic_write_text(spec_dir / "tasks.md", T.tasks_locked_md(name))
    atomic_save_json(spec_dir / "spec.json", new_state(name))
    print(f"Spec '{name}' creado. Fase: requirements")
    print(f"Completa `.sdd/specs/{name}/requirements.md` y luego pide revision humana.")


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
    print(f"  phase: {state.get('phase')}")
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


def cmd_spec_approve(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        if args.phase == "requirements":
            text = (spec_dir / "requirements.md").read_text(encoding="utf-8")
            report = lint_requirements(text)
            _print_report(report)
            if not report.ok:
                _die("Requirements NO aprobados: corrige los errores de calidad primero.")
            _human_ack(args, "requirements")
            h = sha256_file(spec_dir / "requirements.md")
            state["approvals"]["requirements"] = {"approved": True, "approved_at": now_iso(), "hash": h}
            state["approvals"]["design"] = {"approved": False, "approved_at": None, "hash": None}
            state["phase"] = "design"
            invalidate_verification(state, "requirements re-approved")
            design_path = spec_dir / "design.md"
            if not design_path.exists() or T.LOCK_MARK in design_path.read_text(encoding="utf-8"):
                atomic_write_text(design_path, T.design_md(spec_dir.name))
            tasks_path = spec_dir / "tasks.md"
            # Preserve downstream artifacts on re-approval: they become logically stale
            # through the reset approval state, but are not destroyed.
            if not tasks_path.exists():
                atomic_write_text(tasks_path, T.tasks_locked_md(spec_dir.name))
            save_state(spec_dir, state)
            print("Requirements aprobados por humano. Design desbloqueado; approvals posteriores invalidados.")
        else:
            if not approval_is_current(spec_dir, state, "requirements"):
                _die("No puedes aprobar design: requirements no estan aprobados/current.")
            req_text = (spec_dir / "requirements.md").read_text(encoding="utf-8")
            _, criteria = parse_requirement_ids(req_text)
            text = (spec_dir / "design.md").read_text(encoding="utf-8")
            report = lint_design(text, criteria)
            _print_report(report)
            if not report.ok:
                _die("Design NO aprobado: corrige los errores de calidad/trazabilidad.")
            _human_ack(args, "design")
            h = sha256_file(spec_dir / "design.md")
            state["approvals"]["design"] = {"approved": True, "approved_at": now_iso(), "hash": h}
            state["phase"] = "tasks"
            invalidate_verification(state, "design re-approved")
            tasks_path = spec_dir / "tasks.md"
            if not tasks_path.exists() or T.LOCK_MARK in tasks_path.read_text(encoding="utf-8"):
                atomic_write_text(tasks_path, T.tasks_md(spec_dir.name))
            save_state(spec_dir, state)
            print("Design aprobado por humano. Tasks desbloqueadas.")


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


def cmd_spec_start(args) -> None:
    root = _root()
    spec_dir = _spec_dir(root, args.name)
    with spec_lock(spec_dir):
        state = load_state(spec_dir)
        _require_current_approvals(spec_dir, state)
        report = validate_spec(spec_dir, strict=True)
        _print_report(report)
        if not report.ok:
            _die("No se puede iniciar implementacion: spec strict invalido.")
        state["phase"] = "implementation"
        invalidate_verification(state, "implementation started")
        save_state(spec_dir, state)
    print("Implementacion iniciada. Trabaja un slice vertical a la vez.")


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
        report = validate_spec(spec_dir, strict=True)
        _print_report(report)
        if not report.ok:
            _die("Verify bloqueado: el spec no supera validacion strict.")
        tasks = parse_tasks((spec_dir / "tasks.md").read_text(encoding="utf-8"))
        open_tasks = [t.id for t in tasks if t.mark != "x"]
        if open_tasks:
            _die("Verify bloqueado: quedan tareas abiertas: " + ", ".join(open_tasks))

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
            "git_commit": commit,
            "git_dirty": dirty,
            "quality_gates": results,
        }
        state["phase"] = "verified"
        save_state(spec_dir, state)
    print(f"Spec '{spec_dir.name}' VERIFIED: approvals current + traceability + tasks + quality gates.")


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

def cmd_doctor(args) -> None:
    root = _root()
    errors: list[str] = []; warnings: list[str] = []
    print(f"sdd-cli {__version__} | schema {SCHEMA_VERSION}")
    print(f"project: {root}")
    if sys.version_info < (3, 10): errors.append("Python 3.10+ requerido")
    if shutil.which("sdd") is None: warnings.append("`sdd` no aparece en PATH; los hooks Codex usan ese ejecutable")
    if not codex_available(): warnings.append("Codex CLI no detectado en PATH (solo importa si usaras el adapter Codex)")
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

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sdd", description="Auditable Spec-Driven Development workflow engine")
    p.add_argument("--version", action="version", version=f"sdd-cli {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    x = sub.add_parser("init"); x.add_argument("--with-hooks", action="store_true"); x.set_defaults(func=cmd_init)
    x = sub.add_parser("doctor"); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_doctor)

    st = sub.add_parser("steering").add_subparsers(dest="steering_cmd", required=True)
    x = st.add_parser("init"); x.set_defaults(func=cmd_steering_init)
    x = st.add_parser("sync"); x.set_defaults(func=cmd_steering_sync)
    x = st.add_parser("add"); x.add_argument("name"); x.add_argument("--inclusion", choices=["always", "fileMatch", "manual", "auto"], default="always"); x.add_argument("--pattern"); x.add_argument("--description"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_steering_add)

    sp = sub.add_parser("spec").add_subparsers(dest="spec_cmd", required=True)
    x = sp.add_parser("new"); x.add_argument("name"); x.set_defaults(func=cmd_spec_new)
    x = sp.add_parser("list"); x.add_argument("--archived", action="store_true"); x.set_defaults(func=cmd_spec_list)
    x = sp.add_parser("status"); x.add_argument("name", nargs="?"); x.set_defaults(func=cmd_spec_status)
    x = sp.add_parser("approve"); x.add_argument("phase", choices=["requirements", "design"]); x.add_argument("name"); x.add_argument("--human-ack", action="store_true", help="Confirma que un HUMANO ya reviso y aprobo el artifact"); x.set_defaults(func=cmd_spec_approve)
    x = sp.add_parser("validate"); x.add_argument("name"); x.add_argument("--strict", action="store_true"); x.set_defaults(func=cmd_spec_validate)
    x = sp.add_parser("start"); x.add_argument("name"); x.set_defaults(func=cmd_spec_start)
    x = sp.add_parser("verify"); x.add_argument("name"); x.add_argument("--command", help="Gate legacy adicional"); x.add_argument("--gate", action="append", help="Gate adicional NOMBRE=COMANDO; repetible"); x.add_argument("--require-clean", action="store_true"); x.set_defaults(func=cmd_spec_verify)
    x = sp.add_parser("archive"); x.add_argument("name"); x.add_argument("--force", action="store_true"); x.set_defaults(func=cmd_spec_archive)
    x = sp.add_parser("restore"); x.add_argument("name"); x.set_defaults(func=cmd_spec_restore)
    x = sp.add_parser("delete"); x.add_argument("name"); x.add_argument("--yes", "-y", action="store_true"); x.set_defaults(func=cmd_spec_delete)

    tk = sub.add_parser("task").add_subparsers(dest="task_cmd", required=True)
    x = tk.add_parser("list"); x.add_argument("name"); x.set_defaults(func=cmd_task_list)
    x = tk.add_parser("done"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_done)
    x = tk.add_parser("undo"); x.add_argument("name"); x.add_argument("id"); x.set_defaults(func=cmd_task_undo)

    hk = sub.add_parser("hooks").add_subparsers(dest="hooks_cmd", required=True)
    x = hk.add_parser("install"); x.set_defaults(func=cmd_hooks_install)
    x = hk.add_parser("uninstall"); x.set_defaults(func=cmd_hooks_uninstall)
    x = hk.add_parser("test"); x.add_argument("name", nargs="?"); x.set_defaults(func=cmd_hooks_test)

    x = sub.add_parser("hook", help=argparse.SUPPRESS); x.add_argument("event", choices=["guard", "session-start", "post-tool"]); x.set_defaults(func=cmd_hook_internal)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
