# supervisa-sesiones: piezas opcionales

> Referencia del núcleo (`../SKILL.md`). Se lee cuando una señal, un hook o el proyecto nombra una pieza que amplía el
> módulo `supervision`.

El método funciona solo con el módulo `supervision` (y `core`). Unas piezas vienen con él y otras con otros módulos
opcionales del toolkit, o las pone la máquina. Si una falta, la función que da no existe: se dice así en el parte o en
el informe y se sigue sin ella, sin imitarla a mano.

| Pieza | Qué aporta | Sin ella |
|-------|------------|----------|
| Módulo `heavy-jobs` | Cola común para suites, builds y emuladores; señales `QUEUED` y `SLOTHELD` | Las suites se lanzan con lo que documente el proyecto, una a una |
| Presupuesto de despertares en frío (`wake_budget` de la pieza `heavy-job`, apagado por defecto) | Cada despertar de una sesión sin proceso pide antes una concesión (`heavy-job wake-admit`); `account-switch mine` reparte la reanudación en oleadas, `supervisor-lock wake-next` entrega de una en una las sesiones que retuvo un episodio de reserva y `cross-project-message-gate` rechaza el mensaje que arrancaría en frío sin concesión | Se despierta como antes, sin tope |
| Aprobación de reanudaciones caras (`resume-approval`, módulo `supervision`, apagada por defecto) | Antes de despertar una sesión parada, cada despertador pregunta a `resume-approval admit`: una reanudación barata sale anotada con su cifra y una cara espera el visto bueno del desarrollador en el lote de su proyecto, con tokens y porcentaje del límite; la sesión de preguntas lo presenta enseguida (la avisa la tarea `reanimar-supervisoras`) y la aprobación se gasta una sola vez en el control de mensajes. Una sesión recién vaciada se valora como un arranque nuevo. Con `app_close_grace_min` (minutos; 0, apagado) se reanuda sin preguntar, una vez por cierre y con su coste anotado, lo que trabajaba en esos minutos antes de cerrarse la aplicación. Con `after_switch_supervisors` (apagada) las supervisoras de un cambio de cuenta se reanudan sin ese visto bueno, de dos en dos y hasta que vuelven a trabajar (como mucho tres veces por cambio). Si la sesión de preguntas de un proyecto no puede presentar su lote, lo presenta la primera sesión de ese mismo proyecto en la que él escriba (`resume-approval desk`), nunca una de otro | Se despierta como antes, sin preguntar |
| Arranque de contenedores con admisión (`stack_admission` de la pieza `heavy-job`, apagado por defecto) | `docker compose up`, `ddev start` y `docker run` sin `--rm` se deniegan sin envolver: se lanzan con `heavy-job run --kind stack -- <comando>`, que espera a que haya memoria libre (`stack_need_pct`); úsalo en los encargos que arranquen un stack | Se arranca como antes, sin espera |
| Scopes por sesión (`session_scopes` de la pieza `heavy-job`, apagado por defecto; el hook `session-scope` llama a `heavy-job session-scope`; `oom_avoid_mode: app` mantiene la preferencia de oomd de la app solo mientras ninguna sesión viva dentro de ella) | Cada sesión en su propio scope, para que un corte por falta de memoria elija una sesión y no la app entera | Las sesiones viven dentro del scope de la app, como hoy |
| Módulo `sessions` | Exige que las sesiones nazcan sin diálogos de permiso, si el desarrollador lo eligió | El modo de cada sesión es el que tenga |
| Módulo `openspec` | Changes, `tasks.md` y la orden `/cierra-sesion` | El trabajo sale de las reglas y de lo que cada sesión tiene entre manos |
| Módulo `devtools` | Herramientas de desarrollo de la máquina | Las del proyecto |
| Vigía externo | Avisa al desarrollador si el proceso de la supervisora muere | Lo descubre el desarrollador al abrirla |
| Tarea programada de reanimación (su prompt viene con `supervision`; la tarea se crea en la app) | Despierta una supervisora sin proceso, y una viva cuyo turno se cortó (límite de uso, error de la API) y lleva 45 min sin latido fuera de la guardia (el corte por el límite de uso cuenta también en la guardia), y una viva cuyo cerrojo sigue en pausa por el límite de uso, en cuanto la cuenta vuelve a tener uso. Además reintenta cualquier sesión, en guardia o no y de cualquier proyecto, cuyo turno cortó un error de conexión con la API, en cuanto la API responde (nombre y conexión, dos veces seguidas), como mucho 3 veces seguidas sin avance, 6 sesiones por pasada (los cortes más recientes primero) y solo cortes de las últimas 24 h (`apierr_max_wakes_per_run` y `apierr_window_h` de la pieza `supervision`). Con `heavy-job` instalado, una pasada no despierta a nadie mientras `heavy-job memory --need <revive_memory_need_pct>` no dé GO (`HOLD-MEMORY`), y `revive_max_per_pass` (0: sin tope) reparte los despertares entre pasadas sin gastar intentos (`DEFER`); tras `revive_memory_hold_max_min` (30 min) retenida, deja pasar una por ventana de `revive_memory_release_window_min` (10 min; `RELEASE-MEMORY`, también si la memoria no se puede leer) salvo con mucha presión. Es la red de seguridad: con vigilante, la supervisora lo sabe antes por `APIERR` | Igual que la anterior |
| Skills obligatorias de cada sesión (`supervised_session_skills` de la pieza `supervision`; hook `supervised-skills-gate`) | Con una supervisora viva, una sesión del proyecto no usa herramientas de trabajo hasta cargar las skills de la lista que estén instaladas (por defecto `supervisa-sesiones` y `multiagente`; a las de preguntas, cierre e informes solo se les pide `supervisa-sesiones`). Quedan fuera la supervisora, los subagentes, las ejecuciones sin ventana y un proyecto en modo reserva | Con la lista vacía (`[]`) no se exige nada |
| Papel de cada sesión de trabajo (`session_roles` de la pieza `supervision`; el mismo hook) | Con cerrojo en el proyecto, una sesión no cambia el producto hasta tener papel (apoyo o feature), y una de feature, hasta tener en disco `prepara-tarea` y `repasa-spec`. Abrir una sesión sin la línea `[rol de la sesión]` se deniega. Lo muestran `$L sessions` (`rol=…`), `$L closable` y `$L steps --session <id>`. `feature_branch_globs` son las ramas que siempre son de feature, y `session_role_free_paths`, ficheros que no cuentan como producto | Con `session_roles: false` no se pide papel ni se muestra; en un solo proyecto, con el visto bueno del dueño en su override |
| Sesión de cierre (`closer_sessions` de la pieza `supervision`: `auto`, `on` u `off`; `weak_machine_ram_gib` y `weak_machine_threads`, los umbrales) | Una sesión auxiliar que verifica y archiva lo terminado mientras la supervisora sigue. En `auto` está desactivada en un equipo de poco rendimiento (16 GiB de RAM o menos, u 8 hilos o menos) y activada en los demás. `$L closer` dice cuál vale y por qué; `$L closer on` y `off`, con `--order "<sus palabras>"`, la cambian para una supervisión, solo por orden del desarrollador escrita en esa sesión | La supervisora hace F4b ella misma |
| Sesión de informes (`reports_sessions` de la pieza `supervision`: `auto`, `on` u `off`; los mismos umbrales) | Una sesión auxiliar que enseña el informe de estado a sus horas (`informes.md`). En `auto`, activada o desactivada con el mismo criterio que la de cierre. `$L reports-session` dice cuál vale y por qué; `on` y `off`, igual que `$L closer` | El informe se genera igual y lo enseña la supervisora al final de su siguiente turno |
| Detector de devoluciones de trabajo (`handoff-guard`, con `supervision`) | Reconoce textos que dejan trabajo al desarrollador (`HANDOFF`) | `IDLE` en guardia y la lectura del último mensaje |
| Corredor de pruebas y builds en la nube (`cloud-tests`, módulo `heavy-jobs`) | Lanza suites fuera de la máquina, o en ella si la nube las dejaría en cola y hay hueco, y compila las apps Android en el mismo corredor de la nube; iOS, solo a mano al publicar una versión, en el flujo manual de GitHub Actions del proyecto | Las suites se corren en local; un build de app se deniega y el paso se aparca |
| Lector de sesiones en la nube | `$L cloud` y señales `CLOUD` | Esas sesiones no se ven; se dice |
| Cambio automático de cuenta (`account-switch`, módulo `accounts`) | Reanuda sesiones cortadas por un límite en otra cuenta | `CUT` y el mensaje de reanudación de la supervisora |
| Pausa de proyectos (`project-pause`, con `supervision`) | Duerme un proyecto entero (`RESUMED` al volver) | No hay pausas |
| Aviso entre sesiones (`session-nudge`, con `supervision`) | Empuja sesiones ociosas con un mensaje. Un corte de red de una sesión de la app no lo empuja él: lo reintenta la tarea de reanimación (`DELEGATED revive`); el de una sesión sin registro de la app, que la tarea no ve, sí, como mucho 3 veces seguidas. Un error que reintentar no arregla (saldo, credenciales, certificado) solo queda anotado como `APIFAIL` | Lo hace la escalera de §W |
| Rutinas de la máquina (`routines`, módulo `routines`) | Tareas programadas que no dependen de la cuenta | No hay rutinas; se dice en el informe |
| Gestor de avisos (`notice`, módulo `notices`) | Un solo aviso de escritorio con lo que espera una decisión; retira lo que ya no vale y al pulsarlo abre la explicación | Cada pieza saca un aviso normal, que nadie retira |
| Herramienta de segunda opinión | Un consejo antes de una decisión compleja | El panel |

Con el corredor de pruebas en la nube, al dar un encargo (F2, F6) que vaya a correr tests:

- un conjunto de pasadas que en total es una suite (lotes, varias órdenes seguidas) es una suite: va a la nube si el
  proyecto la declara, o a una sola pasada con `heavy-job run`;
- ningún encargo prohíbe `cloud-tests` a una sesión o a un subagente;
- el sitio lo elige la petición, no el encargo: la nube primero y, si la dejaría en cola, esta máquina en el momento en que
  `heavy-job` la admite (`HERE`). Hace falta `here` en la receta de la suite: con esperas en la cola de la nube, miras
  `cloud-tests check` y encargas añadirlo a las que salgan en `without=`. Nadie dice «hay cola en la nube» sin el motivo
  que da `not_here=…`, y `cloud-tests status` da la mediana de espera de cada sitio en 7 días;
- si la receta declara `affected`, el encargo pide solo los tests afectados (`cloud-tests request --affected`), nunca
  «la suite completa» por costumbre. La completa va con su motivo (`--suite full --why "<motivo>"`) o cuando el
  selector la pide (`FULL_NEEDED`); en modo publicar primero, la pasada final la permite sin motivo. Un verde de los
  afectados no se cita como verde de la suite completa;
- compilar una app (Android, iOS, lo que sea) nunca se encarga en local: el encargo dice `cloud-tests build <objetivo>`
  (después `build-wait` y `build-fetch`). Un destino Android apunta a una suite de la receta y baja sus ficheros de una
  rama temporal del remoto, sin `gh`. Si el proyecto no declara `builds` en `.claude/cloud-tests.json`, añadirlo es
  trabajo del proyecto y el paso se aparca hasta entonces; la firma sigue siendo local. iOS solo lo compila macOS: es el
  único uso de GitHub Actions que queda, un flujo manual que se lanza a mano y solo al publicar una versión, nunca como
  comprobación rutinaria, y los certificados de Apple los crea el desarrollador;
- un run en verde de la nube para el mismo commit se cita como evidencia (`cloud-tests result <run>`, por test con
  `--tests --grep <patrón>`) en vez de repetirlo en local.

Con el módulo `heavy-jobs`, antes de abrir varias sesiones locales a la vez (o de cualquier paso local que necesite
memoria) pasas por `heavy-job memory --need <% de la RAM total>` y, si dice WAIT, sigues el procedimiento de espera y
auditoría de `heavy-job memory --help`. Los umbrales son los de la pieza de configuración `heavy-job`, no cifras del registro.

Con el módulo `supervision`, el ajuste base de la máquina pone `CLAUDE_CODE_MAX_RETRIES=15`. Un error de red o del
servidor corta el turno de una sesión cuando el CLI agota sus reintentos, que esperan 0,5 s, 1 s, 2 s… hasta 32 s cada
uno, más hasta un 25 % al azar (2.1.336). Con 15, el máximo que acepta el CLI, aguanta de 5 min 20 s a 6 min 40 s de
corte; con los 10 de serie, de 2 min 40 s a 3 min 20 s. A cambio, con la variable puesta el CLI apaga dos modos que
reintentan más tiempo: la espera larga cuando la API está saturada y los reintentos persistentes. En esta versión los
dos están apagados de serie (el primero solo existe con `CLAUDE_CODE_OVERLOADED_RETRY_MAX_WAIT_MS`, que el toolkit no
pone; el segundo depende de un ajuste del servidor que hoy vale 0), así que no se pierde nada. Si un día se activan,
compensa quitar la variable del ajuste base: un corte de red corto llegaría entonces antes a la tarea de reanimación.

Ninguna de estas piezas concede autorizaciones: commit, publicación, despliegue y archivado siguen pidiendo una regla
escrita del proyecto o una orden del desarrollador.
