# Piezas que pueden faltar

> Se lee cuando una señal, un hook o el proyecto nombra una pieza, y al instalar.

El método funciona solo con el módulo `supervision` (y `core`). Si falta otra pieza, lo que da no existe: se dice en una línea y
se sigue sin ella, sin imitarla a mano. Ninguna autoriza nada.

| Pieza | Qué aporta | Sin ella |
|-------|------------|----------|
| Módulo `heavy-jobs` | Cola común para suites, builds y emuladores; señales `QUEUED` y `SLOTHELD` | Las suites se lanzan con lo que documente el proyecto, una a una |
| Presupuesto de despertares en frío (`wake_budget` de la pieza `heavy-job`, apagado por defecto) | Cada despertar de una sesión sin proceso pide antes una concesión (`heavy-job wake-admit`): `account-switch mine` reanuda en oleadas, `$L wake-next` entrega de una en una lo que retuvo un episodio de reserva y `cross-project-message-gate` rechaza el mensaje que arrancaría en frío sin ella. Si tu propio mensaje se rechaza por eso: `heavy-job wake-admit --source manual --target <id>` y lo repites | Se despierta sin tope |
| Control de reanudaciones (`resume-approval`, módulo `supervision`, apagada por defecto) | Cada reanudación sale anotada con su cifra. `decided_by` dice quién decide una cara: `machine`, nadie le pregunta (`f5-decisiones.md`); `him`, espera su aprobación en el lote de su proyecto. Una sesión recién vaciada se valora como un arranque nuevo. `app_close_grace_min` (minutos; 0, apagado): se reanuda sin preguntar, una vez por cierre, lo que trabajaba en esos minutos antes de cerrarse la app. `after_switch_supervisors` (apagada): las supervisoras de un cambio de cuenta se reanudan sin esa aprobación, de dos en dos y tres veces como mucho. Si la sesión de preguntas no puede presentar su lote, lo presenta la primera de ese mismo proyecto en la que él escriba (`resume-approval desk`), nunca una de otro | Se despierta sin preguntar |
| Arranque de contenedores con admisión (`stack_admission` de la pieza `heavy-job`, apagado por defecto) | `docker compose up`, `ddev start` y `docker run` sin `--rm` se lanzan con `heavy-job run --kind stack -- <comando>`, que espera a que haya memoria libre (`stack_need_pct`); sin envolver se deniegan. Los encargos lo dicen | Se arranca sin espera |
| Scopes por sesión (`session_scopes` de la pieza `heavy-job`, apagado por defecto; el hook `session-scope`; `oom_avoid_mode: app` mantiene la preferencia de oomd de la app solo mientras ninguna sesión viva dentro de ella) | Un corte por falta de memoria se lleva una sesión y no la app entera. Si aun así murió la app, `app-relaunch` lo anota y el informe lo dice: no es un fallo de la sesión | Las sesiones viven dentro del scope de la app |
| Módulo `sessions` | Exige que las sesiones nazcan sin diálogos de permiso, si el desarrollador lo eligió | El modo de cada sesión es el que tenga |
| Módulo `openspec` | Changes, `tasks.md` y la orden `/cierra-sesion` | El trabajo sale de las reglas y de lo que cada sesión tiene entre manos |
| Módulo `devtools` | Herramientas de desarrollo de la máquina | Las del proyecto |
| Vigía externo | Avisa al desarrollador si el proceso de la raíz muere | Lo descubre él al abrirla |
| Tarea programada de reanimación (su prompt viene con `supervision`; la tarea se crea en la app) | Cada 15 min despierta a la supervisora sin proceso, a la que se cortó (límite de uso, error de la API) y lleva 45 min sin latido, y a la que sigue en pausa por un límite que ya pasó. Reintenta cualquier sesión cuyo turno cortó un error de conexión, cuando la API responde: 3 veces seguidas sin avance, `apierr_max_wakes_per_run` (6) por pasada y solo cortes de las últimas `apierr_window_h` (24) horas. No despierta a quien acabó su cometido. Con `heavy-job`, espera a la memoria (`HOLD-MEMORY`, `revive_memory_need_pct`), reparte los despertares (`revive_max_per_pass`) y, tras `revive_memory_hold_max_min` (30), deja pasar una por ventana (`RELEASE-MEMORY`). Es la red de seguridad: el vigilante lo sabe antes | Igual que la anterior |
| Skills obligatorias de cada sesión (`supervised_session_skills` de la pieza `supervision`; hook `supervised-skills-gate`) | Con una supervisora viva, una sesión del proyecto no usa herramientas de trabajo hasta cargar las de la lista que estén instaladas (por defecto `supervisa-sesiones` y `multiagente`; a las de preguntas, cierre e informes, solo la primera). Quedan fuera la raíz, los subagentes, las ejecuciones sin ventana y un proyecto en modo reserva | Con la lista vacía (`[]`) no se exige nada |
| Papel de cada sesión de trabajo (`session_roles` de la pieza `supervision`; el mismo hook) | Una sesión no cambia el producto hasta tener papel (apoyo o feature), y una de feature, hasta tener en disco `prepara-tarea` y `repasa-spec`. Abrir una sesión sin la línea `[rol de la sesión]` se deniega. `feature_branch_globs` son las ramas que siempre son de feature, y `session_role_free_paths`, ficheros que no cuentan como producto | Con `session_roles: false` no se pide ni se muestra; en un solo proyecto, con la aprobación del dueño en su override |
| Sesión de cierre (`closer_sessions`: `auto`, `on` u `off`; `weak_machine_ram_gib` y `weak_machine_threads`, los umbrales) | Comprueba y archiva lo terminado. En `auto`, apagada en un equipo de poco rendimiento (16 GiB de RAM o menos, u 8 hilos o menos). `$L closer` dice cuál vale; `on` y `off`, con `--order "<sus palabras>"`, solo por orden del desarrollador escrita en esa sesión | Lo hace la raíz |
| Sesión de informes (`reports_sessions`: los mismos valores, umbrales y órdenes, con `$L reports-session`) | Enseña el informe a sus horas (`informes.md`) | El informe se genera igual y lo enseña la raíz al final de su siguiente turno |
| Detector de devoluciones de trabajo (`handoff-guard`, con `supervision`) | Reconoce textos que dejan trabajo al desarrollador (`HANDOFF`) | `IDLE` en guardia y la lectura del último mensaje |
| Corredor de pruebas y builds en la nube (`cloud-tests`, módulo `heavy-jobs`) | Lanza suites fuera de la máquina, o en ella si la nube las dejaría en cola y hay hueco, y compila las apps Android en el mismo corredor de la nube; iOS, solo a mano al publicar una versión, en el flujo manual de GitHub Actions del proyecto | Las suites se corren en local; un build de app se deniega y el paso se aparca |
| Lector de sesiones en la nube | `$L cloud` y señales `CLOUD` | Esas sesiones no se ven; se dice |
| Cambio automático de cuenta (`account-switch`, módulo `accounts`) | Reanuda en otra cuenta las sesiones que cortó un límite | La señal `CUT` y el mensaje de la raíz |
| Pausa de proyectos (`project-pause`, con `supervision`) | Duerme un proyecto entero (`RESUMED` al volver) | No hay pausas |
| Aviso entre sesiones (`session-nudge`, con `supervision`) | Empuja sesiones ociosas con un mensaje. El corte de red de una sesión de la app se lo deja a la tarea de reanimación (`DELEGATED revive`); el de una sin registro de la app lo reintenta él, 3 veces seguidas como mucho. Lo que reintentar no arregla (saldo, credenciales, certificado) queda anotado como `APIFAIL` | La escalera de `raiz.md` |
| Rutinas de la máquina (`routines`, módulo `routines`) | Tareas programadas que no dependen de la cuenta | No hay rutinas; se dice en el informe |
| Gestor de avisos (`notice`, módulo `notices`) | Un solo aviso de escritorio con lo que espera una decisión; retira lo que ya no vale y al pulsarlo abre la explicación | Cada pieza saca un aviso normal, que nadie retira |
| Herramienta de segunda opinión | Un consejo antes de una decisión compleja | El panel |

**Con el corredor de la nube**, el encargo que vaya a correr pruebas o a compilar dice:

- varias pasadas que juntas son una suite son una suite: a la nube si el proyecto la declara, o una sola pasada con
  `heavy-job run`. Ningún encargo prohíbe `cloud-tests`;
- el sitio lo elige la petición: la nube y, si la dejaría en cola, esta máquina cuando `heavy-job` la admite (`HERE`). La receta
  necesita `here`: con esperas, encargas añadirlo a las suites que `cloud-tests check` da en `without=`. Nadie dice «hay cola en
  la nube» sin el motivo de `not_here=…`;
- solo los tests afectados si la receta lo admite (`cloud-tests request --affected`). La completa, con su motivo
  (`--suite full --why "<motivo>"`) o cuando el selector la pide (`FULL_NEEDED`); en modo publicar primero, la final no lo
  necesita. Un verde de los afectados no es un verde de la suite completa;
- un verde del mismo commit se cita (`cloud-tests result <run>`) en vez de repetirlo;
- una app nunca se compila en local: `cloud-tests build <objetivo>`, `build-wait` y `build-fetch`; la firma sí es local. Si el
  proyecto no declara `builds` en `.claude/cloud-tests.json`, añadirlo es trabajo suyo y el paso se aparca. iOS solo lo compila
  macOS, en el flujo manual de GitHub Actions y solo al publicar una versión; sus certificados los crea el desarrollador.

**Con `heavy-jobs`**, antes de abrir varias sesiones locales a la vez: `heavy-job memory --need <% de la RAM>`. Si dice WAIT, el
procedimiento está en `heavy-job memory --help`.

**Reintentos de red.** El ajuste base pone `CLAUDE_CODE_MAX_RETRIES=15`, el máximo del CLI: un turno aguanta un corte de 5 min
20 s a 6 min 40 s, frente a los 2 min 40 s a 3 min 20 s de serie (10). A cambio, la variable apaga dos modos que reintentan más
tiempo: la espera larga con la API saturada y los reintentos persistentes. Los dos están apagados de serie (2.1.336), así que no
se pierde nada; si un día se activan, compensa quitarla.

### Inventario de lo que no avanza

Apagado de fábrica (`inventory.mode` en `supervision.json`: `off`, `shadow`, `on`). Mira en disco cada sesión sin archivar y
dice cuál no avanza y desde cuándo; no para, no escribe ni despierta a nadie. No mira ayudantes ni órdenes en segundo plano
por sí mismos (los cubren los límites del trabajo en segundo plano), ni contenedores, colas o la nube.

| Orden | Qué da |
|-------|--------|
| `$L inventory [--project <checkout>] [--json]` | Las filas de ahora; no usa la memoria salvo para decir a quién se avisó |
| `$L inventory --hung --json` | Solo las supervisoras que dejaron de avanzar (lo lee la recuperación) |
| `$L inventory --pass timer` | Una pasada con memoria; en `shadow` apunta, en `on` avisa en el escritorio pasados 30 min |
| `$L inventory --would` | A quién habrían avisado las pasadas en `shadow` |

| Clave de `inventory` | De fábrica | Qué es |
|----------------------|------------|--------|
| `mode` | `off` | `shadow` apunta a quién avisaría; `on` avisa |
| `limits` | tabla del código | Minutos `quiet` y `total` por `tipo.estado` (`session.turn`…); nunca por encima de 60 y 240 |
| `repeat_min` / `owner_after_min` / `owner_repeat_min` | 120 / 30 / 240 | Repetir a la supervisora; avisar a la máquina; repetirle |
| `together_min` / `together_window_min` | 3 / 5 | Cuántas, de más de la mitad de las que no están en reposo, y en qué minutos, para ser una sola alarma |
| `gap_min` | 25 | Sin pasada completa durante más de esto, lo que estaba en plazo tiene otro margen |
| `pass_budget_s` / `source_budget_s` / `thing_budget_s` | 20 / 8 / 2 | Tiempo de una pasada, de listar una fuente y de mirar una fila |
