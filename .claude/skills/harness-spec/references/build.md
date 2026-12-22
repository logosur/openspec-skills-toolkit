## Fase 1 — Inventario de Requirements/Scenarios

1. `openspec show "<slug>" --json` (o `--type spec` para spec canónica); leer también `proposal.md`, `design.md`, `VERIFY.md` si existen.
2. Parsear cada `### Requirement` y `#### Scenario:` en `specs/**/spec.md`.
3. Asignar ids estables: `scenario_id = SC-<slug>-NN`, `req_id` tal como aparece en la spec.
4. Clasificar cada escenario por capa: `api` (test de integración/API a través del límite HTTP), `web` (runner de navegador/E2E), `service` (unit/service), `config`, `doc-only` — cada capa con el runner que declara el proyecto.
5. Detectar si ya existe un harness previo en `.claude/context/verification/harness-<slug>/harness-manifest.json` → modo `update` (añadir escenarios nuevos, no duplicar tests existentes) en vez de `create`.

## Fase 2 — Construir/actualizar el harness (persistente)

Para **cada** `scenario_id`:

1. **Buscar si ya hay un test real que lo cubre** (`grep` en los directorios de test del proyecto — `## Harness locations` del override, o los que se descubran en el repo — por el nombre del escenario o del requirement). Si existe y la aserción realmente comprueba el resultado declarado en el escenario → referenciarlo en el manifest, añadir el tag `@scenario SC-<slug>-NN` en un comentario si no lo tiene.
2. **Si no existe o es insuficiente**, escribir un test nuevo:
   - API/servicio → un fichero de test en `<harness test dir (api)>` (nombre y ubicación según `## Harness locations`; sin override, junto a los tests existentes de esa capa y con su convención de nombres), reutilizando las clases base o helpers del proyecto como el resto de la suite; ejercer el mismo boundary HTTP/API que un cliente real, nunca invocar el servicio saltándose la ruta cuando el escenario depende de ella.
   - Web/UI → un spec en `<harness test dir (web)>` (`harness-<slug>` + la extensión del runner), usando los helpers existentes del proyecto, ejerciendo la misma ruta/flujo que un usuario real (sin bypass de auth ni de formularios).
   - Cada test method/case lleva un comentario de una línea `// @scenario SC-<slug>-NN` / `// @requirement REQ-...` — es lo que el supervisor usa para trazar cobertura.
3. **Prohibido en el test generado** (checklist anti-gaming, aplicar siempre):
   - Aserciones tautológicas (siempre verdaderas, p. ej. `expect(1).toBe(1)`) o que solo comprueban que el código no lanza excepción.
   - `try/catch` que trague el fallo real del escenario.
   - Mockear el límite exacto que el escenario dice probar (DB, autorización, servicio externo, storage) — mockear solo lo que esté fuera del alcance del escenario.
   - Datos hardcodeados sustituyendo lo que la spec dice que debe venir de BD (viola las reglas del proyecto sobre datos de presentación, si las declara en `## Project rules`).
   - Un skip/disable de test sin dejar constancia explícita como `BLOCKED` en el manifest y el motivo.
4. Escribir/actualizar `.claude/context/verification/harness-<slug>/harness-manifest.md` (+ `.json` gemelo machine-readable) con columnas: `req_id | scenario_id | test_id (file::method o spec.ts title) | layer | status (covered/new/blocked)`.

## Fase 3 — Ejecutar el harness (comando real, ahora)

Crear/actualizar `.claude/scripts/harness/<slug>/run.sh` (o el lugar que fije `## Harness locations`) que ejecute exactamente el subconjunto del harness y escriba un JSON de resultado:

```bash
# One command per layer, copied from the project override (## Harness locations / ## Test commands)
<api-layer command, filtered to this harness's tests>
<web-layer command, filtered to this harness's specs>
```

Los comandos concretos salen del override o de los docs del proyecto; si faltan, esa capa es `BLOCKED (environment)` — no se inventan ni se copian de otro proyecto.

Ejecutar `run.sh` en esta sesión, después del último cambio (nunca reusar resultados pre-edición). Guardar salida cruda + resumen estructurado en `.claude/context/verification/harness-<slug>/run-<timestamp>.json` (`scenario_id → PASS/FAIL/BLOCKED`, comando, exit code, duración).

## Fase 4 — Supervisor independiente (el gate real)

Este es el paso que no existe en `/verifica-tarea`/`/comando-verificar`: un **subagente en contexto fresco**, lanzado con la herramienta `Agent` (`subagent_type: general-purpose`, foreground — se necesita su veredicto antes de continuar), que **no ha visto esta conversación** ni la implementación. Prompt autocontenido con:

- Ruta a `specs/**/spec.md` del target (que lea él mismo los Requirements/Scenarios).
- Ruta a `harness-manifest.md`/`.json` y a los ficheros de test del harness.
- Ruta a `run.sh` — instrucción explícita de **re-ejecutarlo él mismo**, no confiar en el `run-<timestamp>.json` que reporta el orquestador.
- Checklist adversarial obligatoria:
  1. ¿Todo Requirement/Scenario de la spec tiene un test mapeado? (cobertura — listar los que no).
  2. Para cada test mapeado: ¿la aserción comprueba realmente el resultado que el escenario declara, leyendo la aserción, no solo confirmando que el test existe?
  3. ¿Hay aserciones aflojadas, excepciones tragadas, tests skipped/disabled sin justificar?
  4. ¿Algún test mockea el límite exacto (auth, persistencia, servicio externo) que el escenario dice probar?
  5. ¿Algún dato hardcodeado sustituye contenido que debería venir de BD?
  6. ¿El resultado de su propia re-ejecución coincide con el `run-<timestamp>.json` del orquestador? Si no coincide, marcarlo como discrepancia y fallar ese punto.
- Formato de salida exigido: veredicto por `req_id` (`PASS` / `FAIL` / `GAMED` / `NOT-COVERED`) + veredicto global (`PASS` solo si 100% `PASS`, cero `GAMED`/`NOT-COVERED`).

Escribir el veredicto tal cual lo devuelve el subagente en `.claude/context/verification/harness-<slug>/supervisor-verdict-<timestamp>.md` (+ `.html` gemelo si >8 filas). El orquestador **no edita ni suaviza** este fichero.

## Fase 5 — Bucle evaluator-optimizer (acotado)

- Si el veredicto global es `FAIL` → el orquestador corrige lo señalado (implementación y/o tests del harness — nunca aflojar la aserción para que pase), vuelve a Fase 3, y **relanza un supervisor en contexto fresco** (nueva llamada `Agent`, no reutilizar la anterior) para la Fase 4.
- **Máximo 3 ciclos.** Si tras 3 ciclos el veredicto sigue en `FAIL`, parar y dejarlo así de honesto en `STATUS.md` — no reintentar indefinidamente, no reportar éxito parcial como éxito.
- Actualizar `.claude/context/verification/harness-<slug>/STATUS.md` en cada ciclo: `iteration N/3`, veredicto global, ruta al último `supervisor-verdict-*.md`, pendientes.

## Fase 6 — Cierre

En el chat, en este orden:

1. **`## Verification`** (técnico) — target resuelto, `harness-manifest.md` path, `M/N` requirements con test mapeado, comando(s) ejecutados, `run-<timestamp>.json` path, `supervisor-verdict-<timestamp>.md` path, iteraciones usadas, veredicto global.
2. **`## Qué se ha verificado`** — 5-12 bullets en lenguaje natural: qué construye el harness, qué encontró (o no) el supervisor, qué queda pendiente si el gate no cerró en PASS.
3. **`## Resumen`** — nunca "listo"/"completado" salvo veredicto global `PASS` con 0 `GAMED`/`NOT-COVERED`/`FAIL`.

## Artefactos

| Path | Contenido |
|------|-----------|
| `.claude/context/verification/harness-<slug>/harness-manifest.md` (+ `.json`) | req_id → scenario_id → test_id → layer → status |
| `<harness test dir (api)>/…` | Tests reales de la capa API/servicio, tag `@scenario` |
| `<harness test dir (web)>/harness-<slug>…` | Tests reales de la capa web, tag `@scenario` |
| `.claude/scripts/harness/<slug>/run.sh` | Runner re-ejecutable (local o CI) |
| `.claude/context/verification/harness-<slug>/run-<timestamp>.json` | Resultado crudo de la última ejecución del harness |
| `.claude/context/verification/harness-<slug>/supervisor-verdict-<timestamp>.md` (+ `.html`) | Veredicto del subagente independiente |
| `.claude/context/verification/harness-<slug>/STATUS.md` | Estado vigente: iteración, veredicto, pendientes |
