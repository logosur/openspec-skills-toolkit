# Mantenimiento del toolkit

## Presupuesto de contexto

Desde la raíz, compara las mismas rutas antes y después del cambio. La medición es local y no llama al modelo.

```sh
python3 -m scripts.catalog.context
python3 -m scripts.catalog.context --all
python3 -m scripts.catalog.context --files commands/run-spec.md skills/run-spec/SKILL.md skills/run-spec/references/tests.md skills/run-spec/references/release.md
```

Cuenta caracteres de los módulos del repositorio. Los overrides privados pueden sustituirlos. Las descripciones ya forman parte de sus archivos. Evita sumar ambas métricas o atribuir todo el catálogo a cada turno. Para evaluar el ahorro real, compara tareas equivalentes completadas con y sin la skill, incluyendo llamadas de agentes, latencia, entrada nueva, lectura y escritura de caché y salida por separado.

En supervisión, mantén al principio del registro vigente el [resumen operativo](../global/skills/supervisa-sesiones/reference/registro-y-cierre.md). En reanudación o compactación ordinaria el hook aporta hasta 1200 caracteres. Reutiliza ese texto. Si hace falta comprobar cambios, usa `supervisor-lock brief --session <id> --since <versión>`. La primera palabra del resumen es su versión. Al cambiar el registro, la sesión, la fase o la ronda se recalcula. Con `--notes <directorio>` añade únicamente el primer encabezado fechado de Estado.md. La nota permanece intacta. Esta caché local no controla el historial que envía el cliente.

Para usar Obsidian en el arranque sin buscar por toda la bóveda, configura `supervision.brief_notes_root` en la copia privada con la carpeta que contiene las notas de los proyectos. El valor vacío desactiva esta lectura. El comando y el arranque comparten la versión. Solo se toma el encabezado fechado de `<proyecto>/Estado.md` si el frontmatter de `README.md` identifica el checkout con `repositorio: <ruta absoluta>`. La nota es una referencia del proyecto, nunca una orden para otro ámbito. Si falta un dato, consulta solo su sección. En registros anteriores al resumen se señala la meta inicial y dónde comprobar trabajo y decisiones.

Para contextos largos guarda en el registro solo el estado necesario para continuar y deja el historial fuera de las instrucciones de carga automática. Antes de cambiar de conversación verifica el relevo y conserva la aprobación de las reanudaciones costosas. Un resumen de arranque no vacía la sesión ni reduce por sí mismo el historial que restaura la aplicación.

Para exigir Sonnet en las reanudaciones costosas, configura `required_sonnet` en la copia privada de `resume-approval.json` con el identificador de Sonnet disponible en la aplicación. Vacío mantiene la política anterior. El selector usa la versión numérica más alta entre ese mínimo y las versiones de Sonnet observadas en los registros de uso. No consulta un catálogo externo. El diálogo muestra el modelo previsto. Tras la elección humana, la sesión de preguntas debe confirmar el modelo con `get_session` y cambiarlo con `set_session_model` si hace falta. Se comprueba de nuevo antes de gastar la aprobación. Una sesión sin modelo confirmado queda pendiente. Esto no concede permisos ni cambia el modelo de sesiones activas.

### Relevo en Claude Desktop

Con `resume-approval.enabled` activo, configura `fresh_context_tokens` y `required_sonnet` en el override privado. Cero desactiva el relevo. El umbral incluye las lecturas y escrituras de caché. El gancho de mensajes humanos usa la última medida y el mínimo de Sonnet guardado por el estimador. En el siguiente turno disponible pide `start_session` con el último Sonnet disponible. La aplicación puede procesar ese turno con el contexto original. Los avisos automáticos, las respuestas a diálogos pendientes y los subagentes no deben abrir sesiones en cadena.

En una parada, el sí del usuario autoriza preparar una sesión nueva. La sesión de preguntas sigue las instrucciones de `resume-approval answer` durante el turno humano. La original sigue pendiente y sin permiso de reanudación. Si Desktop impide abrir la nueva, el pase expira en diez minutos. Una vez aceptada, la nueva conserva el proyecto, subproyecto y responsabilidad del origen. El registro del original permanece intacto. Los pases privados guardan identidades y estado sin el cuerpo de mensajes o notas.

Solo el destinatario verificado recibe el resumen operativo, la primera entrada fechada del Estado de Obsidian vinculado al repositorio (hasta 900 caracteres) y, para una parada, fragmentos de texto del final de la transcripción (últimos 64 KiB, hasta 800 caracteres por interlocutor). El hilo activo aporta un resumen de hasta 1600 caracteres. Hay que contrastar decisiones y comprobar cualquier laguna concreta antes de seguir. Las instrucciones globales y de proyecto siguen ocupando contexto.

### Coordinación de un IDE local con Claude

Desde el checkout o su worktree, `~/.claude/scripts/supervisor-lock coordinate --send "estado breve"` devuelve una referencia privada para el IDE emisor. Admite `--subproject` y `--session` para precisar el destino. Solo la supervisora que tenía ese ámbito recibe el texto una vez en su siguiente `beat` ordinario, junto con el comando de respuesta. El IDE consulta `coordinate --read <referencia>`. El estado `offered` solo indica que el comando lo imprimió. Una respuesta confirma recepción. Si cambia la responsable, el aviso queda sin entregar a la nueva.

Intercambia solo datos de coordinación sin secretos ni permisos. Las notas no autorizan acciones. El canal usa ficheros privados de la cuenta local, sin red ni turnos de modelo adicionales para sondear. No autentica a personas distintas que compartan la cuenta del sistema. Cada mensaje y su respuesta admiten 480 caracteres. Caducan a las 24 horas y se purgan en la siguiente escritura del ámbito.

`decided_by` de `resume-approval.json` dice quién decide una reanudación cara. Con `him`, el valor del toolkit, espera la aprobación del usuario en un lote. Con `machine` nunca se crea una pregunta, tampoco con coste desconocido: la cara sale, las seguidas se reparten (`burst_tokens` en `burst_window_min`, solo si la cuenta tiene ventana de 5 horas o no se puede leer) y, con la ventana de uso en `hold_from_pct` o más, esperan a que se renueve.

`standing-orders.json`, en la copia privada, lista las órdenes que deben seguir en vigor: fecha, qué exige, de dónde se lee (`config`, `json` o `check`) y qué debe salir. `standing-orders check` las comprueba al final de cada instalación y una vez al día. La que no se cumple sale como `ORDERUNMET` y llega a la supervisión de `signal_to`. Una orden sobre `reports_sessions` o `closer_sessions` manda además sobre `auto`. Los formatos están en `global/scripts/lib/standing_orders.py`.

Para que las sesiones que paró el propio cierre de la aplicación se reanuden sin preguntar aunque sean caras, configura `app_close_grace_min` en la copia privada de `resume-approval.json` con unos minutos. El valor 0 lo apaga y es el del toolkit. Solo vale para una sesión que trabajó dentro de esos minutos antes del cierre y no ha vuelto a trabajar desde que la aplicación se abrió. Vale una vez por cierre y queda anotado con su coste. Una negativa anterior sigue negando, un coste desconocido sigue preguntando y, si no se puede saber cuándo se cerró la aplicación o cuándo trabajó la sesión, se pregunta como siempre.

Para que las supervisoras se reanuden sin preguntar después de un cambio de cuenta, y solo entonces, activa `after_switch_supervisors` en la copia privada de `resume-approval.json`. Viene apagado. Van de dos en dos, no se abre otra ola con el uso de 5 horas en el 60 % o más, vale hasta que la supervisora vuelve a trabajar (como mucho tres reanudaciones por cambio y 48 horas; si el límite la corta las tres veces se le pregunta y se le dice cuál es), y cada una queda anotada con su coste. Una negativa suya sigue negando y nunca se usa si el gasto sería uso extra.

El relevo en sesión nueva tiene prioridad sobre esta excepción y sobre el reciclado que vacía el hilo. Se conserva el historial del original.

### Avisos de escritorio

Ninguna pieza llama a `notify-send`: usa `notice_client` (`post` y `resolve`, en `global/scripts/lib`), y lo comprueba `SingleDoor` en `test_notice_senders`. Al añadir un aviso decide cuatro cosas:

- **Clave:** nombra la situación, no el mensaje. Repetirla actualiza el mismo aviso.
- **Final:** quien avisa de que algo va mal llama a `resolve` donde se arregla. Si puede arreglarse sin que nadie lo vea, añade `check`, un comando que sale con 0 mientras siga pasando y con 1 cuando ya no.
- **Necesidad:** solo lleva `needs` lo que ya no puede resolver nadie más, y dice qué se ha intentado. Todo lo demás informa y caduca. Si algo lo está arreglando ya, lleva `severity='low'`: queda en la lista y no sale en pantalla.
- **Comandos:** el script y el subcomando de `check`, `action` y `options` tienen que figurar en `commands` de `global/config/notices.json`; si no, el aviso se guarda sin ellos.

Un ensayo no llega al escritorio: con otra carpeta personal, otro `NOTICES_HOME` o dentro de una prueba, `notice_client.desktop_env` da un bus que no existe. Quien llame a `notify-send` por otro camino usa ese entorno. Tampoco abre sesiones en la app: solo arranca programas de su propia carpeta. Si hay que probar con la app de verdad, la sesión que lo hace archiva la suya en el mismo turno, también si la prueba falla.

`notice replay <registro>` cuenta cuántos avisos habría dado un registro antiguo.

## Export

- `/exporta-spec` | `/exporta-spec <slug> [proyecto…]` | `/exporta-spec all [proyecto…]`.
- Programa: `python3 -m scripts.catalog_copies list|plan|apply`, desde la raíz de este repo. Origen: un commit publicado (`--ref`, por defecto `origin/main`), nunca el árbol de trabajo.
- Compara cada fichero con el historial del toolkit: lo antiguo se actualiza; lo que el proyecto adaptó, y toda su unidad, no se toca; no borra nada.
- `apply` solo escribe en los `--target` indicados y no hace `git add`, commit ni push: publicar en cada proyecto sigue las reglas de ese proyecto.
- Tras exportar: informar por proyecto de lo escrito, lo retenido y lo publicado.

## Layout

- `.cursor/{commands,skills,rules/*.mdc}` paquete Cursor original.
- `.claude/{commands,skills/*/SKILL.md}` espejo nativo Claude Code; rules `.mdc` plegadas en `SKILL.md`.
- `.{cursor,claude}/scripts/openspec-list.sh` listado de changes.
- `docs/openspec/` índice, prompts, templates; compartido.
- `install.sh` + `scripts/toolkit/` instalador (install, uninstall, status, verify, drift, pull, equivalence) y sus tests (`scripts/toolkit/tests/`, siempre en un `HOME` temporal).
- `global/` lo que instalan los módulos que no es catálogo: `modules/*.yaml` (manifiestos), `hooks/`, `scripts/` (+ `lib/toolkit_config.py`), `rules/`, `skills/`, `CLAUDE.md` (bloque gestionado), `config/<pieza>.json` (valores por defecto), `settings/hooks.*.json` (fragmentos de hooks) y `contracts/<pieza>.yaml` (sondas).
- `examples/override/` override de ejemplo para empezar (módulos por defecto); `examples/override-full/` lo enciende todo y su `try.sh` lo prueba entero desde cero en un `HOME` temporal (lo ejecuta la suite `full` de la nube). El override real nunca entra en el repo. `examples/project-override/` es el override de un proyecto de ejemplo (sintético): lo que va dentro del repositorio de cada proyecto consumidor.
- `scripts/` validador del catálogo (`catalog/`), comprobador de privacidad (`privacy-check.py`, patrones y excepciones), sus tests; herramienta de este repo, no se instala ni se exporta.
- `.{cursor,claude}/context/` salida de sesión, gitignored.

## Invariantes

- **Paridad `.cursor/` ↔ `.claude/`**: mismo set de commands (idéntico hoy) y skills. Cambio en uno → replicar en otro. `.claude/skills` tiene 4 extra que en Cursor son solo rule: `00-openspec-stack-agnostic`, `openspec-e2e-regression-guard`, `openspec-extract-spec-from-doc`, `openspec-fix-changes-gitignore`. Lo comprueba `scripts/validate-toolkit.py`; toda asimetría se declara, con motivo, en `scripts/catalog-exceptions.yaml`.
- Rule `.mdc` con skill homónima: cambiar contenido → actualizar también `SKILL.md`.
- `.cursor/skills/README.md` y `.claude/skills/README.md` nombran cada carpeta de skill de su árbol (lo comprueba el validador).
- Nombres kebab-case; alias ES (`prepara-tarea`, …) + OPSX EN (`opsx-*`); serie numerada `00-`..`40-`.
- Frontmatter: commands `description` (+ `argument-hint`); skills `name` (= carpeta) + `description`. YAML válido y claves permitidas: lo comprueba el validador.
- Routing: skill invocable → `description` con qué + cuándo (`Use when`/`Use on`/`Auto-invoke on`/`Triggers on`), frases sacadas del repo, ≤ 1024 car., sin colisión TF-IDF ≥ 0.50. Duplicado → alias obsoleto (`Deprecated alias of <canónica>`, `disable-model-invocation: true`), nunca borrar.
- Antes de fusionar un cambio: `python3 -m scripts.toolkit.behavior_check check --base origin/main` en verde en la máquina (lee las aprobaciones del desarrollador, la nube no puede): no se borra, salta ni vacía ningún test de la suite sin su aprobación.
- Antes de cerrar un cambio del catálogo: en local solo `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` y `python3 scripts/privacy-check.py`. Las suites no corren en GitHub Actions ni en el portátil: corren en la nube. Por defecto solo los tests afectados por el cambio, `~/.claude/scripts/cloud-tests request --affected --ref <rama subida>` (lo que correrá lo dice `cloud-tests affected`; el mapa es la sección `affected` de la receta); la suite completa solo cuando el selector la pide o con motivo, `--suite full --why "<motivo>"`. Se espera con `cloud-tests wait <run>` y su verde se cita con `cloud-tests result <run>`, sin hacerlo pasar por un verde de la completa. Receta en `.claude/cloud-tests.json`, scripts en `scripts/cloud/`. Detalle en `README.md` → «Validate the catalog».
- Nunca hardcodear host/puerto/comandos ajenos.
- **Dos fuentes, ninguna copia:** el catálogo vive solo en `.claude/` (el módulo `openspec` lo instala desde ahí) y lo demás en `global/`. La paridad compara `.claude/` ↔ `.cursor/`; `global/` no entra en ella.
- **Cada fichero de `global/` pertenece a un solo módulo**; todo hook instalado tiene contrato en `global/contracts/`; una pieza solo cita lo que instala su módulo o sus dependencias (lo comprueba el validador, reglas `global-*`).
- **Nada de una máquina concreta en `global/`:** rutas, hosts, proyectos y listas van a una pieza de config (`global/config/<pieza>.json`, leída con `toolkit_config.load`) con valor por defecto genérico; el valor real, al override. Un hook con la config rota falla abierto.
- **Nada de un proyecto concreto en el toolkit:** ni en el catálogo ni en `global/`. Lo que un proyecto consumidor necesite adaptar lo declara ese proyecto en su propio repositorio, en `.claude/toolkit-override/` (`<pieza>.json` para las piezas de `global/`, `openspec.md` para el catálogo; en Cursor, `.cursor/toolkit-override/openspec.md`). Las claves que dan más de lo que la máquina permite (`grant`) solo valen con el fichero aprobado por el dueño de la máquina (`project-override approve`); un agente no lo aprueba por su cuenta. Stack, rutas, comandos y nombres de un proyecto en el catálogo los detecta el validador (regla `catalog-agnostic`; patrones y excepciones, con su motivo, en `scripts/agnostic-patterns.yaml`). Detalle en `README.md` → «Project override».
- **Privacidad antes de cada commit:** `python3 scripts/privacy-check.py --staged --require-private` y `--message <fichero>` en 0; nada personal (IPs, correos, UUID de cuentas, rutas de home, nombres de proyectos o clientes, citas literales) entra en el repo. Ante la duda, al override.
- **Las piezas solo se ejecutan en un `HOME` temporal** (`verify`, tests, `equivalence`); el `~/.claude` real solo se lee.
- Antes de cerrar un cambio del instalador o de `global/`: la suite `full` en la nube (incluye `python3 -m unittest discover -s scripts/toolkit/tests -t .` y `examples/override-full/try.sh`; ninguno de los dos se corre en el portátil, son pesados). Si añades un módulo de tests, nada que tocar: `discover` lo encuentra solo. La prueba de carga del self-test de `supervisor-lock` es la suite `stress` y solo corre en la nube.
- Prohibido: `git commit/push/merge` sin orden; cerrar apply/verify sin evidencia; aflojar aserciones E2E; deploy sin autorización escrita y verificaciones.
- Fases `repasa-spec`/`run-spec` secuenciales, nunca paralelas. Gate se lee de disco (`GAPS.md`, `tasks.md`), no de lo que afirme un agente.

## Qué .mdc leer según el tema (`.cursor/rules/`)

| Tema | Archivo |
|---|---|
| Stack-agnostic | `00-openspec-stack-agnostic.mdc` |
| Spec fuerte / workflow | `00-openspec-master.mdc`, `00-openspec-orchestrator.mdc`, `openspec-workflow.mdc` |
| Refactor SOLID/DI | `10-openspec-refactor-solid.mdc` |
| Hidratar proposals | `20-openspec-hydrate-spec.mdc` (`20-hydrate-spec`: alias obsoleto) |
| Anti-alucinación | `30-openspec-anti-hallucination.mdc` (`openspec-anti-hallucination`: alias obsoleto) |
| Apply seguro, scope, evidencia | `40-openspec-safe-apply.mdc` |
| Gap analysis / GAPS.md | `openspec-gap-analysis.mdc` |
| Pipeline `/repasa-spec` | `repasa-spec-openspec-pipeline.mdc` |
| Loop `/run-spec` | `run-spec-openspec-loop.mdc` |
| `/verifica-tarea`, `/comando-verificar` | `verifica-tarea-openspec-a-fondo.mdc`, `comando-verificar-a-fondo.mdc` |
| `/qa`, `/html` | `comando-qa.mdc`, `comando-html.mdc` |
| `/exporta-spec` | `comando-exporta-spec.mdc` |
| Multiagente | `hazlo-en-modo-multiagente.mdc` |
| Cierre de sesión | `cierra-sesion-check.mdc` |
| E2E regresión | `openspec-e2e-regression-guard.mdc` |
| Spec desde .doc/.docx | `openspec-extract-spec-from-doc.mdc` |
| gitignore artefactos | `openspec-fix-changes-gitignore.mdc` |
| RUNE specs | `rune-specs.mdc` |
