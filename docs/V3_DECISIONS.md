# SDD-CLI 3.0 — Decisiones de producto y arquitectura

Este documento es el registro de las decisiones consolidadas para v3. Su objetivo es evitar que propuestas exploradas durante el diseño, pero posteriormente descartadas, reaparezcan por accidente.

## 1. Principios definitivos

1. **El usuario objetivo es técnico (intermedio/avanzado).** SDD-CLI no es un wizard para principiantes.
2. **Los comandos permanecen en inglés.** La salida humana, ayuda, explicaciones, análisis y siguientes pasos se presentan en español por defecto.
3. **El experto conserva libertad.** Puede editar steering/specs directamente; `refine` es asistencia opcional, no un paso obligatorio.
4. **Separación de responsabilidades:**
   - `analyze`: critica, detecta brechas, riesgos y contradicciones; no aprueba.
   - `validate`: gate determinista/estructural según policy/profile.
   - `confirm` / `approve`: decisión humana y baseline.
5. **Todo cambio debe preservar lo que ya funciona**, salvo comportamiento explícitamente autorizado para cambiar.
6. **La regresión es de primera clase:** baseline previo, comportamiento nuevo/cambiado/preservado, evidencia vigente y fingerprints.
7. **Vertical slices son la unidad principal de implementación.** Las tareas horizontales/enabling solo se usan cuando son justificadas.
8. **El agente puede decidir detalles de implementación, pero no cambiar silenciosamente requirements, design, steering o decisiones globales.**
9. **SDD Core es la fuente de verdad.** IDE, CI y reportes son proyecciones del mismo estado.
10. **Cada salida importante termina con acciones siguientes ordenadas por prioridad y secuencia.** Máximo tres acciones principales; opcionales separadas.

## 2. Profiles definitivos

Profiles soportados:

- `prototype`
- `standard`
- `production`
- `high-assurance`

El profile define **nivel de rigor y controles mínimos**. No selecciona stack, base de datos, cloud ni arquitectura.

### Domain

`domain` es opcional y contextual. Ayuda a formular preguntas, riesgos y research relevantes, pero **no impone decisiones**. Por ejemplo, `education` no obliga a usar Moodle, DNI ni SIAGIE.

## 3. Steering

Los steering base son:

- `product.md`
- `tech.md`
- `structure.md`
- `security.md`
- `observability.md`

Flujo recomendado:

```text
edición libre
   ↓
refine (opcional)
   ↓
analyze
   ↓
validate
   ↓
diff
   ↓
confirm (humano)
   ↓
baseline
```

Un steering técnicamente válido pero aún no confirmado no se representa como completado definitivo.

## 4. Spec lifecycle

```text
DISCOVERY
  ↓
REQUIREMENTS + aprobación humana
  ↓
DESIGN + aprobación humana
  ↓
PLANNING / vertical slices
  ↓
IMPLEMENTATION
  ↓
REGRESSION + VERIFY
  ↓
DEFINITION OF DONE
  ↓
DONE
```

`refine` es opcional en cualquier fase donde aplique. Un experto puede escribir directamente y usar `analyze`/`validate` como revisión.

## 5. No-regression policy

Antes de cambios de implementación se establece un baseline relevante. SDD diferencia:

- comportamiento nuevo;
- comportamiento explícitamente cambiado;
- comportamiento que debe permanecer inalterado.

La regresión puede ser funcional, contractual, de seguridad, arquitectura, datos, rendimiento u operación. Un test verde no justifica una regresión arquitectónica o de seguridad.

## 6. Inteligencia

La capa de inteligencia debe clasificar una situación como:

- `INFER`: se deduce de steering/ADRs/specs/policies vigentes;
- `ASK`: existe una decisión real no resoluble por el proyecto;
- `RESEARCH`: depende de información externa, cambiante o normativa;
- `CHALLENGE`: la propuesta introduce riesgo, contradicción o sobreingeniería;
- `CONTINUE`: no existe decisión material pendiente.

Las preguntas se priorizan como blocking/high/medium/deferrable y normalmente se interrumpe al usuario solo por la decisión bloqueante de mayor impacto.

## 7. Gobernanza transversal

V3 conserva conocimiento fuera de specs cuando corresponde:

- ADRs/decisions con lifecycle Proposed/Accepted/Rejected/Superseded;
- research con provenance/freshness;
- integrations y source-of-truth;
- risks;
- assumptions;
- technical debt;
- waivers con expiración;
- coherence e impact analysis.

Research responde **qué sabemos**; ADR responde **qué decidimos**.

## 8. Semántica visual

Los colores expresan **estado**, no obligatoriedad.

| Estado | Símbolo | Semántica |
|---|---:|---|
| Verde | `✓` | completado/aprobado/PASS |
| Naranja | `!` | pendiente/review/warning |
| Naranja | `↻` | stale/revalidación requerida |
| Rojo | `✗` | inválido/error/crítico |
| Rojo | `⛔` | bloqueado |
| Gris | `○` | no iniciado |
| Gris | `–` | N/A/histórico/superseded |
| Cyan | `◐` | en progreso/información |

Morado se usa para encabezados y cyan brillante para comandos/acciones. `REQUIRED`, `RECOMMENDED` y `OPTIONAL` se muestran como texto independiente.

No se depende exclusivamente del color: símbolo y etiqueta siempre acompañan el estado.

## 9. IDE Companion

El IDE Companion es opcional. Lee `.sdd/status.json` y muestra decoraciones/badges, pero nunca aprueba, valida ni modifica gates. El core vuelve a generar el estado visual después de comandos exitosos.

Regla de agregación de carpetas:

1. cualquier `blocked/invalid/critical` relevante → rojo;
2. cualquier `stale/review/pending` → naranja;
3. trabajo activo → cyan;
4. todos terminales correctos → verde;
5. sin iniciar → gris.

## 10. UX de siguientes pasos

Orden de presentación: primero se respeta la **secuencia lógica y sus dependencias**; cada paso mantiene su etiqueta de prioridad (`blocking`, `critical`, `required`, `high`, `current`, `recommended`). Las acciones `optional` se muestran siempre separadas al final. La prioridad nunca puede invertir una dependencia (por ejemplo, `validate` antes de `analyze`).

## 11. Decisiones explícitamente descartadas

Las siguientes propuestas **NO forman parte de v3**:

- wizard/modo guiado obligatorio;
- menú interactivo `[1][2][3]` como experiencia principal;
- asumir que el usuario es principiante;
- profile `regulated` como profile principal;
- mezclar profile con dominio/industria;
- permitir que `domain` imponga tecnologías o integraciones;
- pintar `REQUIRED` en rojo solo por ser obligatorio;
- pintar `NO INICIADO` en rojo;
- autoaprobar steering, requirements, design, ADRs, riesgos o releases;
- comenzar automáticamente la siguiente slice;
- tratar `refine` como requisito obligatorio;
- convertir todo cambio pequeño en una spec completa;
- permitir que el agente cambie arquitectura/requisitos para acomodar su código;
- considerar `.sdd/status.json` fuente de verdad;
- hacer del IDE Companion un requisito para usar SDD-CLI.

## 12. Compatibilidad con v2

Los comandos de v2 necesarios para proyectos existentes se preservan cuando no contradicen gates v3. Los caminos legacy que podían saltarse regression/task-check permanecen, en su caso, como compatibilidad de bajo nivel y no constituyen el flujo recomendado v3.
