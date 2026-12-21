---
name: harness-spec
description: "Build a persistent test harness with independent review. Use on /harness-spec or crea un harness para la spec."
---

# Harness spec — persistent harness + independent supervisor verifier

> **Command:** `.claude/commands/harness-spec.md`
> **OpenSpec:** `openspec/changes/<slug>/specs/**/spec.md` or `openspec/specs/<capability>/spec.md`
> **Project values:** runners, commands and paths come from the project's toolkit override (`.claude/toolkit-override/openspec.md`: `## Harness locations`, `## Test commands`, `## Browser and E2E`, `## High-risk domains`), then the project's docs — see `.claude/skills/00-openspec-stack-agnostic/SKILL.md`. Nunca de ejemplos del toolkit.

When `/harness-spec [<target>]` runs, read this skill in the same turn and execute Phases 0–6.

## Preconditions

- Entorno local del proyecto disponible para tests (`## Environment` del override o los docs del proyecto); si no está arriba, levantarlo antes de Fase 3 con el comando documentado si el desarrollador lo autoriza, o pedir que lo levante él. Si el proyecto no documenta cómo, la capa queda `BLOCKED (environment)`.
- `openspec` CLI disponible (`openspec show`, `openspec status`, `openspec validate`).
- **El change target debe estar completo** (todas las tareas de `tasks.md` marcadas) — ver Fase 0.25. Si no lo está, el comando se niega a construir el harness salvo override explícito del desarrollador en el mismo turno.
- Nunca usar `--no-verify`, mocks del límite exacto bajo prueba, ni saltarse tests (skip/disable de cualquier runner) sin dejarlo explícito en el manifest como `BLOCKED`.

## Fase 0 — Resolver el target (spec o change)

**Caso A — argumento explícito:** primer token kebab-case tras `harness-spec` que resuelva a `openspec/changes/<slug>/` o `openspec/specs/<capability>/`. Ir a Fase 1.

**Caso B — sin argumento:** igual que `/sumario-spec` y `/verifica-tarea` — identificar qué specs/changes se han mencionado en la ventana de chat actual (rutas `openspec/changes/<slug>/...`, `openspec/specs/<capability>/...`, o slugs citados en el texto).

- **Ninguna detectada:** ejecutar `openspec list --json` y `openspec list --specs --json`; abrir **AskUserQuestion** en lenguaje natural y claro (no telegráfico) listando los changes/specs más recientes como opciones, explicando qué implica elegir cada una (p.ej. "construir el harness sobre el change en curso `add-x`, que todavía no está archivado" vs "sobre la spec canónica `y`, ya estable"). No adivinar.
- **Exactamente una detectada:** usarla directamente, sin preguntar.
- **Varias detectadas:** AskUserQuestion listando cada una como opción individual, explicando en una frase de qué trata cada spec/change para que el desarrollador elija con criterio.

Derivar `<slug>` (kebab-case) del change o capability elegido.

## Fase 0.25 — Gate de completitud del target (bloqueante, antes de nada más)

Un harness verifica que las conductas **ya implementadas** cumplen la spec; **no** verifica que la implementación esté terminada. Un harness verde sobre un change a medio implementar es engañoso: transmite sensación de cierre sin que el trabajo esté hecho. Caso típico que motiva este gate: un change con `tasks.md` a 32/35 y un harness que reportaba PASS — el contrato de comportamiento pasaba, pero el change no estaba completo, y el harness no lo revelaba.

Por eso, **cuando el target es un change** (`openspec/changes/<slug>/`), antes de construir o ejecutar absolutamente nada (Fase 0.5 incluida):

1. Comprobar el estado de las tareas con **evidencia real del repo, no de memoria**:
   - `openspec status --change "<slug>" --json` (si el CLI expone completitud del change), y
   - contar los checkboxes sin marcar en `openspec/changes/<slug>/tasks.md` — cualquier `- [ ]` pendiente cuenta como incompleto.
2. **Si queda una sola tarea sin completar** (uno o más `- [ ]`, o `openspec status` no marca el change como completo) → **negarse a construir el harness**. No crear ni editar tests, no ejecutar `run.sh`, no lanzar el supervisor, no escribir ningún artefacto en `.claude/context/verification/harness-<slug>/`. Parar aquí. En el chat, en el idioma del desarrollador:
   - Reportar el conteo `hechas/total` y la **lista literal** de las tareas pendientes (el texto de cada `- [ ]`).
   - Explicar en una frase por qué se para: un harness no certifica un change incompleto; hacerlo daría una falsa señal de cierre.
   - Indicar el camino correcto: terminar la implementación (`/aplica-tarea <slug>` o el flujo que corresponda) y volver a `/harness-spec` cuando `tasks.md` esté al 100%.
3. **Excepción única — override explícito del desarrollador en este mismo turno.** Solo si el propio mensaje pide a sabiendas construir el harness sobre el change incompleto (p.ej. "sé que está a 32/35, hazlo igual", "constrúyelo aunque falten tareas"), continuar — pero dejar constancia inequívoca en `STATUS.md` y en el `## Resumen` de cierre de que el harness se construyó sobre un change **incompleto** y qué tareas faltaban. Nunca asumir este override: si el mensaje no lo dice explícitamente, aplicar el gate y parar. La mera invocación de `/harness-spec` **no** es override.
4. **Spec canónica** (`openspec/specs/<capability>/`): este gate no aplica de forma bloqueante — una capability canónica ya es estable/archivada por definición. Continuar a Fase 0.5.

## Fase 0.5 — Evaluar proporcionalidad (obligatorio, antes de construir nada)

Construir un harness persistente + supervisor independiente tiene coste real: nuevos ficheros de test versionados, varias llamadas a subagente, y hasta 3 ciclos de evaluator-optimizer. No todas las specs lo justifican. Antes de tocar nada, valorar con evidencia del propio repo (no de memoria):

| Señal | Sentido |
|-------|---------|
| Auth/autorización, scoping multi-tenant/organización/rol, permisos | a favor |
| Flujo regulatorio o de cumplimiento (certificaciones, envíos a una autoridad) o cualquier área de `## High-risk domains` del override | a favor |
| Dinero (billing, invoicing, coste) | a favor |
| Acciones destructivas/irreversibles, integridad de datos con escritura concurrente | a favor |
| La spec ya tuvo gaming/gaps detectados antes (`GAPS.md` previo con hallazgos) | a favor |
| Spec/change **doc-only**, **infra-only**, o solo copy/i18n | en contra |
| Change todavía en estado propuesta, sin requirements estables (`openspec validate` falla, o `tasks.md` apenas empezado) | en contra — mejor `/gaps-spec` o `/mejora-tarea` primero, construir un harness sobre una spec que aún se mueve es esfuerzo tirado |
| Ya existe una matriz `/verifica-tarea` reciente con 100% PASS y sin código tocado desde entonces | en contra — no reconstruir lo ya probado |
| Cambio trivial, sin lógica de negocio nueva | en contra |

Comprobar con comandos reales antes de decidir, no asumir: `openspec status --change "<slug>" --json`, `openspec validate "<slug>"`, `git log --oneline -- openspec/changes/<slug>` o `openspec/specs/<capability>`, y si existe, la última matriz en `.claude/context/verification/openspec-<slug>/matrix.md` (o donde el override fije `## Evidence and reports`).

**Decisión:**

- **Señales claramente a favor y ninguna fuerte en contra** → seguir sin preguntar; dejar una línea de justificación en el resumen final (p.ej. "auth+scoping multi-tenant → harness completo").
- **Señales claramente en contra** (doc-only, infra-only, spec inestable, ya cubierta al 100%, cambio trivial) → **no** construir el harness completo. Explicar en 2-3 frases por qué, en el idioma del desarrollador, y sugerir la alternativa proporcionada (`/verifica-tarea` para cierre normal, `/gaps-spec` si la spec aún no está estable). Parar aquí salvo que el propio mensaje del desarrollador ya haya insistido explícitamente en construirlo igualmente.
- **Señales mixtas o insuficientes para decidir con confianza** → abrir **AskUserQuestion** en lenguaje natural, claro y bien explicado (no telegráfico): plantear qué implica cada opción y su coste/beneficio, por ejemplo:
  - *"Harness completo + supervisor independiente"* — construye tests persistentes mapeados a cada escenario y lanza un subagente en contexto fresco que los audita en un bucle de hasta 3 ciclos; es la opción más rigurosa pero también la más costosa en tiempo y en tests nuevos versionados.
  - *"Solo el harness de tests, sin el supervisor"* — crea/actualiza los tests mapeados a escenarios y los deja re-ejecutables, pero sin el gate independiente ni el bucle de reintento; más barato, útil si solo se quiere una suite de regresión trazable a la spec.
  - *"No construir nada aquí — usar `/verifica-tarea`"* — cierre habitual de un solo uso, sin persistir tests nuevos ni supervisor.
  Esperar la respuesta antes de continuar; no adivinar la intención del desarrollador cuando las señales están en conflicto.

Solo si procede construir o actualizar el harness, sigue [fases 1 a 6](references/build.md). Si se eligió solo tests, omite la revisión independiente y su bucle. Informa de que el gate independiente queda sin evaluar.

## Prohibido

- Construir el harness sobre un **change incompleto** (`tasks.md` con `- [ ]` pendientes) sin override explícito del desarrollador en el mismo turno — ver Fase 0.25.
- Declarar el gate en `PASS` sin `supervisor-verdict-<timestamp>.md` en disco con veredicto global `PASS`.
- Que el orquestador redacte o edite el veredicto del supervisor.
- Relanzar el supervisor reutilizando la misma llamada `Agent` (pierde la independencia de contexto).
- Bucles sin límite — parar honestamente a los 3 ciclos.
- Aflojar una aserición del harness para que el supervisor la apruebe.
- Tests del harness que no ejercen el boundary real (mocks del límite exacto bajo prueba, bypass de formulario/auth).
- Marcar un escenario como cubierto sin `@scenario` trazable en el test.
