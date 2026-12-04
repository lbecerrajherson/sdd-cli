from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Iterable

try:
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text
except Exception:  # pragma: no cover - graceful fallback for source-only use
    Console = None
    Table = None
    Text = None


STYLES = {
    "success": "bold green3",
    "warning": "bold dark_orange3",
    "error": "bold red3",
    "critical": "bold white on red3",
    "info": "cyan",
    "heading": "bold medium_purple3",
    "action": "bold bright_cyan",
    "muted": "grey58",
    "pending": "dark_orange3",
    "inactive": "grey50",
    "required": "bold orange3",
    "optional": "grey62",
    "recommended": "bright_cyan",
}


ANSI = {
    "success": "\033[1;32m",
    "warning": "\033[1;38;5;208m",
    "error": "\033[1;31m",
    "critical": "\033[1;37;41m",
    "info": "\033[36m",
    "heading": "\033[1;35m",
    "action": "\033[1;96m",
    "muted": "\033[90m",
    "pending": "\033[38;5;208m",
    "inactive": "\033[90m",
    "required": "\033[1;38;5;208m",
    "optional": "\033[90m",
    "recommended": "\033[96m",
}
ANSI_RESET = "\033[0m"

STATUS_META = {
    "complete": ("✓", "COMPLETADO", "success"),
    "confirmed": ("✓", "CONFIRMADO", "success"),
    "approved": ("✓", "APROBADO", "success"),
    "valid": ("!", "VALIDADO · FALTA CONFIRMAR", "warning"),
    "pass": ("✓", "PASS", "success"),
    "in_progress": ("◐", "EN PROGRESO", "info"),
    "pending": ("!", "PENDIENTE", "warning"),
    "review": ("!", "REVISIÓN", "warning"),
    "stale": ("↻", "STALE", "warning"),
    "invalid": ("✗", "INVÁLIDO", "error"),
    "blocked": ("⛔", "BLOQUEADO", "error"),
    "critical": ("✗", "CRÍTICO", "critical"),
    "not_started": ("○", "NO INICIADO", "inactive"),
    "na": ("–", "N/A", "inactive"),
    "superseded": ("–", "SUPERSEDED", "inactive"),
    "rejected": ("–", "RECHAZADO", "inactive"),
    "unknown": ("?", "DESCONOCIDO", "muted"),
}

PRIORITY_ORDER = {
    "blocking": 0,
    "critical": 1,
    "required": 2,
    "high": 3,
    "current": 4,
    "recommended": 5,
    "optional": 6,
}


@dataclass(frozen=True)
class NextAction:
    text: str
    command: str | None = None
    priority: str = "recommended"
    optional: bool = False


class UI:
    """Human-facing renderer.

    Command names and JSON state remain English. Human output is Spanish and colors
    encode *state*, never whether an item is required/optional.
    """

    def __init__(self, *, json_mode: bool = False, quiet: bool = False, no_color: bool = False):
        self.json_mode = json_mode
        self.quiet = quiet
        self.no_color = no_color or os.getenv("NO_COLOR") is not None
        self.console = Console(no_color=self.no_color, highlight=False) if Console else None
        self.ansi = (self.console is None and not self.no_color and sys.stdout.isatty())
        if self.ansi and os.name == "nt":
            # Habilita Virtual Terminal Processing en consolas Windows modernas.
            try:
                os.system("")
            except Exception:
                pass

    def emit_json(self, payload: Any) -> None:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    def heading(self, title: str) -> None:
        if self.quiet or self.json_mode:
            return
        if self.console:
            self.console.print(title, style=STYLES["heading"])
        else:
            print(title)

    def text(self, text: str = "", *, style: str | None = None) -> None:
        if self.quiet or self.json_mode:
            return
        if self.console:
            self.console.print(text, style=STYLES.get(style or "", style))
        else:
            if self.ansi and style in ANSI:
                print(f"{ANSI[style]}{text}{ANSI_RESET}")
            else:
                print(text)

    def kv(self, key: str, value: Any, *, style: str | None = None) -> None:
        if self.quiet or self.json_mode:
            return
        if self.console:
            line = Text()
            line.append(f"{key:<20} ", style=STYLES["muted"])
            line.append(str(value), style=STYLES.get(style or "", style or ""))
            self.console.print(line)
        else:
            rendered = f"{key:<20}{value}"
            if self.ansi and style in ANSI:
                print(f"{ANSI[style]}{rendered}{ANSI_RESET}")
            else:
                print(rendered)

    def status(self, label: str, status: str, *, detail: str | None = None, requirement: str | None = None) -> None:
        if self.quiet or self.json_mode:
            return
        symbol, text, style = STATUS_META.get(status, STATUS_META["unknown"])
        suffix = f" · {requirement.upper()}" if requirement else ""
        if detail:
            suffix += f" · {detail}"
        if self.console:
            line = Text()
            line.append(f"{symbol} ", style=STYLES[style])
            line.append(f"{label:<24}")
            line.append(text, style=STYLES[style])
            if suffix:
                line.append(suffix, style=STYLES["muted"])
            self.console.print(line)
        else:
            rendered = f"{symbol} {label:<24}{text}{suffix}"
            if self.ansi:
                print(f"{ANSI.get(style, '')}{rendered}{ANSI_RESET}")
            else:
                print(rendered)

    def issue(self, severity: str, message: str) -> None:
        if self.quiet or self.json_mode:
            return
        sev = severity.lower()
        style = "critical" if sev == "critical" else "error" if sev in {"blocking", "error", "high"} else "warning" if sev in {"warn", "warning", "medium"} else "info"
        tag = severity.upper()
        if self.console:
            self.console.print(f"[{tag}] {message}", style=STYLES[style])
        else:
            rendered = f"[{tag}] {message}"
            if self.ansi:
                print(f"{ANSI.get(style, '')}{rendered}{ANSI_RESET}")
            else:
                print(rendered)

    def result(self, label: str, status: str) -> None:
        if self.quiet or self.json_mode:
            return
        self.text("")
        self.text("RESULTADO", style="heading")
        symbol, text, style = STATUS_META.get(status, STATUS_META["unknown"])
        self.text(f"  {symbol} {label}: {text}", style=style)

    def next_steps(self, actions: Iterable[NextAction], *, max_primary: int = 3) -> None:
        if self.quiet or self.json_mode:
            return
        # El handler define la secuencia de ejecución. La prioridad colorea/etiqueta
        # el paso, pero nunca debe invertir una dependencia (p. ej. validate antes
        # de analyze). Esto mantiene los NEXT deterministas y operables.
        ordered = list(actions)
        primary = [a for a in ordered if not a.optional and a.priority != "optional"][:max_primary]
        optional = [a for a in ordered if a.optional or a.priority == "optional"]
        if primary:
            self.text("")
            self.text("SIGUIENTES PASOS" if len(primary) > 1 else "SIGUIENTE PASO", style="heading")
            for i, action in enumerate(primary, 1):
                tag = action.priority.upper()
                style = "error" if action.priority in {"blocking", "critical"} else "required" if action.priority in {"required", "high"} else "action"
                self.text(f"{i}. [{tag}] {action.text}", style=style)
                if action.command:
                    self.text(f"   {action.command}", style="action")
        if optional:
            self.text("")
            self.text("OPCIONAL", style="muted")
            for action in optional[:3]:
                self.text(f"- {action.text}", style="optional")
                if action.command:
                    self.text(f"  {action.command}", style="action")


def status_rank(status: str) -> int:
    """Higher is worse for folder aggregation."""
    return {
        "critical": 100,
        "blocked": 90,
        "invalid": 80,
        "stale": 70,
        "review": 60,
        "pending": 55,
        "in_progress": 50,
        "valid": 45,
        "not_started": 30,
        "unknown": 25,
        "na": 10,
        "superseded": 10,
        "rejected": 10,
        "approved": 0,
        "confirmed": 0,
        "complete": 0,
        "pass": 0,
    }.get(status, 25)


def aggregate_status(statuses: Iterable[str]) -> str:
    vals = list(statuses)
    if not vals:
        return "not_started"
    worst = max(vals, key=status_rank)
    # If every child is a successful/historical non-blocking terminal state, green.
    if all(status_rank(v) <= 10 for v in vals) and any(v in {"approved", "confirmed", "complete", "pass"} for v in vals):
        return "complete"
    return worst
