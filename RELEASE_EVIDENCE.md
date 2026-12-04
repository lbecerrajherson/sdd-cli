# SDD-CLI 3.0.0 — Release Evidence

Fecha: 2026-09-15

## Suite

```text
157 passed
statement coverage: 85.03%
coverage threshold: 85%
```

Comprobaciones adicionales:

- `python -m compileall -q sdd`: PASS
- `node --check ide/vscode/extension.js`: PASS
- `ide/vscode/package.json` JSON parse: PASS

## Wheel

Build backend: setuptools (`pyproject.toml`).

El entorno de release no tenía el módulo `build` y no tenía acceso de red para instalar build dependencies; el wheel se construyó con:

```text
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

Esto utiliza el mismo backend setuptools declarado por el proyecto sin introducir descargas externas.

Installed-wheel smoke en venv limpio:

- `sdd --version`: PASS (`sdd-cli 3.0.0`)
- `sdd --help`: PASS; encabezados humanos en español y aliases internos ocultos
- `pip check`: PASS
- `sdd init --profile production --domain education`: PASS
- `sdd status`: PASS
- `sdd project health`: PASS
- `sdd steering status`: PASS
- `sdd adapter list`: PASS
- `.sdd/status.json`: PASS
- orden lógico de NEXT (`analyze` antes de `validate`): PASS

## Runtime dependencies

SDD-CLI 3.0.0 no requiere dependencias Python obligatorias. Incluye salida ANSI nativa. `rich` queda disponible como extra opcional `pretty`.

## IDE Companion

Validaciones:

- JavaScript syntax: PASS
- VSIX manifest XML: PASS
- `[Content_Types].xml`: PASS
- package.json: PASS
- VSIX required entries: PASS

El companion es una proyección visual y no tiene autoridad para modificar gates/approvals.

## Design integrity

`docs/V3_DECISIONS.md` registra las decisiones consolidadas y las propuestas descartadas para impedir regresiones de producto/diseño en versiones futuras.
