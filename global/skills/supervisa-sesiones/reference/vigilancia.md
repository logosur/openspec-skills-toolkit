# supervisa-sesiones: vigilancia activa

> Referencia del núcleo (`../SKILL.md`). Se lee al armar el vigilante (§W) y ante cada señal que no sea rutina; el
> núcleo manda si algo choca.

## §W: nada se cuelga y el flujo no se para

La supervisora no espera a que le avisen. Vigila cada sesión del proyecto, cada subagente y cada comando que lanzó,
detecta lo que se cuelga y lo resuelve dentro de lo autorizado. Un cuelgue no para al resto, y la supervisora no se
queda dormida con objetivos pendientes. El motivo es práctico: los avisos de la app no siempre llegan, un turno que
acaba sin vigilante no lo despierta nadie y un proceso muerto se lleva consigo todo lo que vivía dentro de la sesión.

### Fuentes de despertar

| Fuente | Qué la dispara | Cómo se arma |
|--------|----------------|--------------|
| **Vigilante del proyecto** | Un evento de la tabla de señales, o `TIMEOUT` | `$L wait --owner <id> --timeout 600 [--refs <ramas de integración>] --exclude <preguntas> --exclude <cierre>`, en segundo plano. Renueva el latido mientras espera |
| **Hook al terminar el turno** (`supervisor-stop-gate`, módulo `supervision`) | Vas a terminar con el cerrojo y sin vigilante, u otra condición de su lista | Te devuelve el turno con el comando exacto |
| **Hook al arrancar o compactar** | Proceso nuevo o compactación | Te recuerda fase, ronda y que la vigilancia anterior ya no existe |
| **Vigía externo** (opcional, `piezas-opcionales.md`) | El proceso de la supervisora murió o no late | Avisa al desarrollador fuera de Claude |
| **Latido de respaldo** (opcional) | Cada ~15 min con la sesión ociosa | Una tarea programada de la sesión con `/supervisa-sesiones (tick de vigilancia)`. Muere con el proceso: no sustituye al vigilante |
| **Avisos de la app** | Termina una sesión que abriste o un subagente tuyo | No siempre llegan: no sustituyen al vigilante. De la sesión de preguntas no llegan: vive en el nivel superior, y su respuesta te la trae `ANSWERED` del vigilante |

**Cada turno termina con el vigilante armado**, también tras cumplir una orden directa o cuando todo parece hecho. Solo
se termina sin él al soltar el cerrojo (F9).

### Si el proceso muere

Un reinicio, un cierre de la app o la falta de memoria matan el proceso, y con él el vigilante y las tareas de la sesión.
La app no la reabre sola: si está instalado el vigía externo, avisa al desarrollador. Cuando la sesión vuelve:

1. vuelves a invocar la skill (tras una compactación no hace falta);
2. rearmas el vigilante;
3. haces un tick: qué siguió vivo y qué murió;
4. reanudas el registro;
5. reanudas lo que quedó a medias dentro de su encargo, con un mensaje de reanudación.

### El tick

Cada despertar es un tick. No cuenta como ronda de F4.

1. Si llegó `SKILL_CHANGED`, vuelves a invocar la skill y `$L beat --session <id> --skill-seen`; si llegó `WATCHER_REARM`, solo rearmas el vigilante en una llamada y terminas el turno (sin recargar la skill ni `--skill-seen`).
2. `$L beat`.
3. Miras la salida del vigilante, `$L sessions` y **Trabajo en vuelo**: qué cambió y qué venció.
4. Actúas según la tabla de señales.
5. `$L closable`: cada `CLOSABLE` entra en F4b (lo hace la sesión de cierre si `$L closer` dice `ON` y vive; si no, tú) y cada `CUT` se reanuda.
6. Miras cómo terminó su último turno cada sesión que quedó ociosa (`get_session`). Si acaba en una pregunta al
   desarrollador o le devuelve trabajo que ella misma puede hacer dentro de su encargo, «Permisos y preguntas».
7. Rearmas el vigilante y guardas el registro.
8. Si el turno acaba con texto, la primera línea dice que la supervisora está en espera y no parada, a qué hora o con
   qué evento despierta y que no necesita nada. La caja de fin de turno lleva esa frase, sin preguntas ni botones.
9. El parte, cuando toca.

Lo que cuesta un tick es despertar: cada despertar vuelve a leer todo tu contexto, unas cuantas llamadas al modelo de
cientos de miles de tokens cada una, aunque solo mires la salida del script y el registro. Por eso las transcripciones
solo se leen de las sesiones sospechosas, con `list_events` y un límite corto, y por eso no se despierta sin motivo:
tras dos ticks seguidos sin cambios, el `wait` siguiente lleva el doble de `--timeout`, hasta 7200 s, pero nunca más
allá del plazo más cercano de **Trabajo en vuelo**; el primer evento lo devuelve a 600. `ALLIDLE`, `QUEUED` y `SLOTHELD`
ya no se repiten si nada ha cambiado: el vigilante espera cada vez más entre dos `ALLIDLE` seguidos y repite un mismo
trabajo en cola o con hueco cada dos horas (`all_idle_backoff_max_min`, `queued_reannounce_min` y
`slotheld_reannounce_min` en la pieza de configuración `supervision`).
Al esperar a que se renueve la cuota del plan no armes ningún temporizador propio: basta con el vigilante (muchos temporizadores saltando a la vez al renovarse recargan todas las conversaciones de golpe).

### Parte: qué pasa y la prueba de que está controlado

Una supervisora en espera se ve igual que una parada en la lista de sesiones. Por eso, de vez en cuando, cuenta en
prosa qué pasa y con qué lo comprobó.

- **Antes, lo que no espera.** Si hay trabajo autorizado que no depende de lo que esperas, lo lanzas en ese turno, y el
  parte dice qué esperas y qué lanzaste mientras.
- **Antes de escribir que algo sigue en marcha**, `$L waits --agents` (con `--session <id>` para una sola): una línea por
  ayudante vivo y por hilo principal con la hora de su último avance (fichero, commit, orden de trabajo terminada) y lo
  que espera ahora. «En marcha» solo se dice de `ACTIVE` y `RUNNING`; un `WAITLOOP` espera sin avanzar, y se dice qué
  espera y desde cuándo. Que su transcripción se mueva no prueba nada: una espera troceada también escribe.
- **Cuándo:** en el primer tick de cada espera, cuando cambia lo que se espera y, si nada cambia, en el primer tick
  pasados 30 min o los de `status_report_min` (pieza `supervision`; 2 h en guardia). La hora va al historial. El hook de fin de turno te devuelve el turno si toca y no
  lo escribiste; lo reconoce por unos 350 caracteres de prosa y al menos dos pruebas entre comillas invertidas.
- **Qué dice**, en párrafos cortos y sin códigos internos sin explicar:
  1. qué se espera, de quién, desde cuándo y para qué;
  2. qué comprobaste en este tick, cada afirmación con su comando y el dato de su salida;
  3. qué harás si algo falla y cuándo vuelves a mirar.
- Sin prueba no hay parte, y repetir un dato de otro tick como nuevo tampoco vale. Un tick sin novedades entre partes
  solo escribe la línea de espera.

Ejemplo:

```text
En espera, no parada: el vigilante me despierta a las HH:MM o cuando termine la suite de la implementadora. No necesito nada.

Esperamos a que la implementadora pase los tests afectados por su rama; sin ese verde no hay nada que integrar. Lo acabo de
comprobar: su trabajo sigue vivo y avanza (`heavy-job status`: ocupa un hueco desde hace 41 min, CPU 380 %, salida
nueva hace 12 s; el estado lee el árbol de procesos del trabajo, no solo el proceso padre), la suite avanza
(`tail -1 suite.log`: 812 de 1300 tests, hace 2 min), la rama de integración no se ha movido (`git log -1 --format=%h main`: <sha>, el mismo que en el parte anterior) y no
queda ninguna sesión terminada sin cerrar (`supervisor-lock closable`: 0). Si a las HH:MM la salida no ha crecido,
empiezo la escalera.
```

### Señales y qué se hace con cada una

| Señal | Qué indica | Qué se hace |
|-------|------------|-------------|
| `TURN`, `STATUS busy->idle` | Terminó un turno | Verificar en disco; después F4b o la siguiente micro-tarea, en ese tick |
| `ALLIDLE` | Nadie del proyecto trabaja ni tiene un trabajo pesado con hueco o en cola. Mientras nada se mueve, cada aviso tarda más que el anterior, hasta 2 h | Siguiente turno o micro-tarea autorizada; si no queda nada, F9 |
| `HUNG` | Una sesión ocupada lleva demasiado sin actividad | Escalera |
| `MODELSTALL` | Espera al modelo más de 10 min | Escalera desde el paso 3 |
| `WAITING`, `AWAITING` | Espera a una persona: una pregunta o un permiso. `WAITING` no salta mientras el desarrollador la lleva (`--away-after`, 20 min) | «Permisos y preguntas». Con `AWAITING`, miras antes si el desarrollador le escribió hace poco |
| `CRASH` | Error de la API o caída del turno | Mensaje de reanudación desde la última micro-tarea verificada |
| `CUT <id> limit\|api` | Cortada por el límite de uso o por un error de la API que no es de red (credenciales, facturación, petición inválida), y ya puede seguir | Un mensaje a cada sesión cortada para que retome su encargo. Nunca se cierra por eso |
| `CUT <id> switch` | Un cambio de cuenta la cortó a mitad de un turno y se encontró más de una hora después, o estaba a medias antes y nada dice que trabajara entonces: no se le envía nada | Lee su final y decide: si su encargo sigue haciendo falta, un mensaje para que lo retome; si no, se cierra como cualquier otra |
| `APIERR self <error> <s>s` | Tu propio turno lo cortó un error de conexión o del servidor de la API, y la API ya responde: tu vigilante sale para devolverte el turno | Censo de F1 (el corte pudo dejar a medias un merge, un deploy o un test), relanza lo que muriera en segundo plano, rearma el vigilante y sigue tu ciclo sin repetir lo hecho |
| `APIERR <id> <error> <s>s` | A esa sesión del proyecto la cortó un error de conexión o del servidor de la API, y la API ya responde | `$L revive --text <id>`, envía su salida tal cual a esa sesión (SendMessage) y después `$L revive --sent <id> --delivery <delivered\|queued\|error>`: es el único camino, con un solo contador de intentos; nunca le escribas tu propio mensaje. Si sale `NOT-CUT` ya siguió sola; `GIVEUP-APIERR` es que no avanzó tras 3 intentos: mírala tú. Si no hay vigilante, la tarea de reanimación lo hace a los 2 min de volver la red |
| `USAGE <clave>` | Tu cerrojo sigue en pausa por el límite de uso y la cuenta ya tiene uso | `get_usage`, `$L beat --session <id> --state running` y seguir el ciclo desde F1. Solo justifica la pausa lo que espera a un tercero, con `--third-party` |
| `FALLBACK <episodio> five_hour=<%> seven_day=<%> paid=<on\|off\|unknown> extra=<%\|unknown>` | Empezó un episodio del proveedor de reserva (módulo `provider-fallback`); la señal lleva la lectura de uso del momento (`on`/`off`: uso extra pagado activado o no) y `unknown` donde no la hay | Turno de entrega y encargo de ejecuciones: `modo-reserva.md`, «Entrar»; con `paid=on`, el informe lleva la línea de gasto |
| `FALLBACK_RUN <id> <desenlace> [motivo]` | Durante el episodio terminó una ejecución de reserva del proyecto (`done`, `failed`, `blocked`, `stopped`) o volvió a la cola por falta de crédito (`pending credit_refused`); una por vigilante | Desenlace terminado: `modo-reserva.md`, «Ejecuciones»; con `credit_refused` el trabajo espera y no se lanza nada en el plan |
| `FALLBACK_END <episodio> runs=… held=…` | Terminó el episodio; la señal lleva los desenlaces de las ejecuciones y las sesiones retenidas | Revisar e integrar solo lo verificado, despertar `held` de una en una con `$L wake-next` hasta `NONE` y anotar la duración: `modo-reserva.md`, «Salir» |
| `GONE` | Murió su proceso con trabajo sin terminar | Mensaje de reanudación; si no vuelve, relevo |
| `SUBAGENT_SILENT` | Un subagente tuyo calla a mitad de trabajo y no le ha tocado revisión en los últimos 15 min | Escalera, columna de subagente |
| `TASKREVIEW Revisión de tareas…` | Trabajo en segundo plano **tuyo** con la revisión vencida: `task_review_min` (15 min) después de pedirse por primera vez o de una aprobación con avance, `task_recheck_min` (5 min) después de una sin avance, y en el acto al pasar su límite. Un test en ejecución y un servicio declarado solo al pasar su límite o si se repiten. Trae edad, intentos, último avance medido, qué hace y las órdenes de un ayudante pasadas de su límite | «Revisión de tareas en segundo plano», abajo |
| `REVIEWLATE <sesión> no ha revisado N tarea(s) suya(s)…` | Solo mientras el control registra (`supervisor-lock limits-check` sin pasar). Esa sesión no ha atendido su propia revisión en `task_review_grace_min` (10 min) más. Una vez por vencimiento | Un mensaje a **esa sesión**, no a su ayudante: que revise las tareas que nombra la línea y lo registre. Si no contesta, escalera |
| `TASKOVERDUE <sesión> N tarea(s) por encima de su límite: …` | Un hecho sobre trabajo de esa sesión que nadie ha resuelto. Siempre: pasa de `task_max_min` (120 min; un servicio, 240), es un proceso suelto de más de 240 min sin hora ni motivo (una vez por proceso y por hora dada, también si su sesión ya no existe), se cortó o acabó sin resultado, espera algo que ya terminó, no se puede mirar dos rondas seguidas, o **no da cuenta de sí** pasado su límite (nadie contesta en 10 min, la hora que dio ya pasó, dio otra más tarde, o dos revisiones seguidas sin nada medido). Con `limits-check` pasado, también lo que pasa de su límite (30 min) o lleva `task_review_grace_min` (10 min) sin revisión. De cada uno dice edad, intentos, estado, último avance, avisos y, en cola, quién ocupa el hueco. Se repite cada `task_review_min`; una cola que avanza, una vez y otra desde los 120 min | Decide en ese tick, una de tres, con `$L review --session <id de la línea> --task <id> --decide justified --until HH:MM --reason "…"`, `--decide relieved` (otro la sigue) o `--decide stopped` (párala). Un mensaje a **esa sesión**, no a su ayudante. Lo cortado se cierra con `--exit replaced --by <id>` o `--exit not-needed --reason …`. El fin de tu turno se retiene mientras no decidas, y lo relevado o parado que sigue a los 15 min se vuelve a decir. La hora que das es de 4 h como mucho cada vez (24 h un servicio) y sale con su motivo en el informe periódico; hasta ella, mientras su sesión conteste, no se te repite. **Nadie aprueba su propio trabajo pasado su máximo, tú tampoco:** lo paras, lo relevas o un ayudante que no lo lanzó lo mira y firma él mismo esa orden. Lo que nadie decide en 60 min se le avisa al desarrollador, una vez al día, y el aviso se retira cuando se decide o acaba |
| `WAITLOOP <sesión> main sin avance desde las HH:MM (…), … esperando [en cola de heavy-job (…)] «orden»` | El hilo principal de esa sesión solo encadena esperas en primer plano, así que ni ella misma puede revisarse: `stall_wait_share` (0,6) o más de los últimos `stall_window_min` (15 min) en esperas, sin escribir ficheros, sin commits y sin terminar una orden de trabajo, y nada de lo que espera se está ejecutando. Una vez por episodio | Mira qué espera. En cola: que adelante lo que no depende de ese trabajo o lo desacople (`heavy-job run --detach`). Un servicio que no arranca: que lea su error. Un solo mensaje a la sesión; si en otro plazo no avanza, escalera |
| `REF` | Se movió una rama de integración | Verificar lo integrado y seguir con lo autorizado de F7 |
| `HANDOFF <id>` | Una sesión ociosa acabó devolviendo el trabajo y el desarrollador no le escribe | Como una pregunta al final del turno |
| `IDLE <id>` (guardia) | Una sesión terminó y nadie le escribe en 20 min | Leer su último mensaje: como `HANDOFF`, dejarla si algo suyo avanza, o F4b |
| `NOWAKE <id> <s>s` | Una sesión ociosa lleva más de 20 min (`nowake_min`) callada, sin diálogo, sin devolución y sin subagente trabajando: nada la despertará | Mira qué espera (un trabajo, un vigilante, una respuesta); si eso murió, relánzalo o ciérrala; si no espera nada, F4b. Se repite cada 2 h mientras siga así |
| `CLOSABLE <id>` (guardia) | Candidata al cierre | F4b en ese tick |
| `BACKLOG` (guardia) | Un change con tareas abiertas que nadie aparcó, o cuyo aparcado caducó | Salir de guardia si es del alcance y está autorizado, o aparcarlo con lo comprobado (F9) |
| `ASKDUE <n> <ids>` (también de guardia) | Preguntas de la cola que bloquean trabajo y nunca se le presentaron: una orden suya (`--order`) o trabajo real bloqueado más de `ask_due_after_h` horas, con la ventana de la tanda parcial abierta. `beat` lo repite en stderr | En ese tick, la tanda parcial (`f5-decisiones.md`, «Antes del final»): `ask-queue asked <ids> --to <sesión de preguntas>` y todas juntas a la sesión de preguntas. Lo que bloquean se aparca; lo demás sigue. Tras mandarla, sigues en la fase en la que estabas |
| `ANSWERED <id> [turno a->b] [contestadas <ids>]` (también de guardia) | La sesión de preguntas terminó un turno que abrió el desarrollador (un mensaje suyo o un diálogo que contestó) o una pregunta de la cola pasó a contestada. Un turno que abrió otra sesión o una tarea (la línea de despertar de `RCOFF`, un aviso) no cuenta. Una vez por respuesta y por turno, aunque la tengas en `--exclude`; las respuestas de un mismo turno llegan juntas | Leer el resultado con `list_events` de esa sesión y seguir según `f5-decisiones.md`, «La sesión de preguntas», punto 5 |
| `RENAME <id> <rol> «actual» -> «esperado»` (en `titles` y `beat`; rol `supervisor`, `questions`, `closer` o `child`) | Esa sesión lleva otro nombre. El hook de fin de turno te lo exige | `set_session_title` con el título exacto; si la app se niega, `$L titles --declined <id>`. `arranque.md`, «Nombres de sesión» |
| `PENDING <id> <rol> <tiempo> «esperado»` (en `titles`) | Cuánto lleva pendiente ese renombrado; con más de 45 min, y si la app no lo rechazó, `titles` sale con 1 | Renómbrala tú si es de tu proyecto; si sigue, la tarea programada no está corriendo: dilo en el parte |
| `DETACH <id> questions (cuelga de <madre>)` (en `titles` y `beat`) | La sesión de preguntas cuelga de una sesión y sus diálogos saldrían en la ventana de esa | `arranque.md`, «Sesiones hijas en la barra lateral» |
| `ACTIONS <n> <rutas>` (también de guardia) | Con `actions_manual_only` activa (pieza `supervision`), el proyecto tiene `n` workflows de GitHub Actions que se lanzan solos (cualquier disparador salvo `workflow_dispatch` y `workflow_call`) y su override no los permite. Una vez por conjunto de workflows; `beat` repite las líneas `AUTO <ruta> <disparadores>` en stderr y el hook de fin de turno te lo exige, como mucho 2 veces por conjunto | `$L workflows` lista `AUTO` y `ALLOWED`. Para cada `AUTO`: (1) quita sus disparadores automáticos (borra el workflow o deja solo `workflow_dispatch`); (2) corrige la documentación del proyecto que diga que la puerta de calidad corre en GitHub; (3) publica con el flujo normal del proyecto; (4) desactívalo en GitHub (`gh workflow disable <fichero>`); (5) la puerta de calidad sigue corriendo en local o con `cloud-tests`. Si uno debe seguir siendo automático, lo declaras tú con el criterio de «Workflows automáticos: la declara la supervisora y la aprueba el desarrollador»; solo vale cuando él aprueba esa entrada, y mientras tanto `$L workflows` la lista como `PENDING` y el workflow se queda manual. Un hook (`actions-trigger-gate`) impide escribir uno nuevo sin una excepción en vigor, y que una hija escriba la declaración |
| `RCOFF <n> <ids>` (también de guardia) | Con `remote_control_always` activa (pieza `supervision`), `n` sesiones de tu supervisión (la tuya, la de preguntas, la de cierre o una hija) llevan más de `rc_off_grace_min` minutos (30 por defecto) sin Remote Control, o lo perdieron con su proceso (la sesión no tiene proceso, se anotara `on` u `off`, como tras un reinicio de la app: sin gracia, y sigue así aunque la despiertes hasta que anotes `on`; la gracia solo vale para una sesión con proceso que alguien apagó). Una sesión sin proceso solo sale aquí si pasó la admisión de memoria (`heavy-job memory --need`) y el cupo de despertares de la pasada (`rc_wakes_per_pass` cada `rc_wake_pass_min` minutos en toda la máquina, 2 cada 2 por defecto; primero la de preguntas, después la de cierre y las hijas, y en toda la máquina: la de cierre o una hija esperan mientras otra supervisión tenga su sesión de preguntas por despertar, y una pasada entera la primera vez que tu supervisión apunta algo por despertar, para que las demás tengan tiempo de apuntar las suyas); las demás quedan aplazadas (`deferred=memory`, `cap`, `priority` o `settle` en `$L rc`, `RC-DEFERRED` en `$L status`, mientras sigan sin proceso y sin `on`), que no es un fallo ni una negativa. Si el cupo pediría a `heavy-job` más memoria de la que puede conceder, se acota y `$L rc` lo dice en una línea `NOTE`. Una vez por episodio de pérdida: si la sesión se recupera (encendida y con proceso) y la pierde otra vez, aunque sea poco después, vuelve a salir en el acto; mientras el episodio sigue abierto y avisado, se repite como mucho cada `rc_resignal_min` minutos (30 por defecto; 0, no repetir). Un despertar solo se concede para una sesión que sale en ese mismo `RCOFF` o en un bloqueo de fin de turno; el hook de fin de turno te lo exige y nombra cada sesión como mucho 2 veces cada `rc_block_window_min` minutos (60 por defecto), cambie o no el conjunto. Un proyecto en pausa no lo emite | Vigilar a las sesiones de tu proyecto es responsabilidad tuya, y eso incluye que el desarrollador las vea desde el móvil. Lo activas tú: la tarea `reanimar-supervisoras` solo lo observa (lee `list_sessions` y lo registra con `rc --report`) y nunca lo activa, porque en una sesión abierta por una programación la app le pediría permiso al desarrollador; desde tu sesión no pide nada. `$L rc` lista cada sesión con su estado (`RC <id> <rol> <lock> state=on|off|unknown`, más `wake` si no tiene proceso, `lost` si lo perdió con él y `deferred=…` si está aplazada). Para cada una que `RCOFF` nombra: llama a `mcp__ccd_session_mgmt__set_remote_control` con `enabled` en true. Si la app contesta que necesita un proceso activo, escríbele a esa sesión (es de tu proyecto, sin diálogo) exactamente «[activar Remote Control] Espera sin hacer nada; solo hace falta un proceso activo.» (la marca del principio hace que su turno no cuente como una respuesta del desarrollador), y repite la llamada. No despiertes las aplazadas: esperan a la memoria o a la siguiente pasada y saldrán en otro `RCOFF`. Cuando lo consigas, `$L rc --report <id> --state on`; si la app te lo niega a ti, `$L rc --declined <id>` (no se insiste en 24 h) y sigues. Tras una reanimación por proceso muerto lo compruebas en ese mismo turno |
| `RECYCLE <id> <rol> <disparador> ctx=<n> saving=<n> runnable` (también de guardia; la misma línea sale en stderr de `beat`) | Con `recycle.enabled` activa (pieza `supervision`), una sesión de tu supervisión (la tuya, la de preguntas, la de cierre o, si `roles` lo incluye, una hija) tiene un contexto que ya no merece la pena arrastrar y ningún bloqueo lo impide. El ahorro `saving` se mide contra el contexto que esa sesión tenía ya recargada tras su último reciclaje (sin esa medida, contra la estimación de `fresh_base_tokens` y `pickup_tokens`): la que vuelve a ese nivel no toca otra vez. Disparadores: `T1` va a pasar un rato largo sin escribir (guardia, espera mayor que la vida de la caché o ayudante parada), `T2` relevo de cuenta cerca (solo con `recycle --usage-pct`), `T3` cambio de ciclo, `T4` compactaciones seguidas, `T5` contexto grande tras compactar, `T6` edad y `T7` techo `max_context_tokens` (200 000 por defecto, 0 lo apaga). Una vez por sesión y episodio del disparador; el hook de fin de turno te lo exige, como mucho `stop_blocks_max` veces | `$L recycle --json` dice, de cada sesión, su contexto, el techo, los tokens que le faltan y el primer bloqueo. Si es la tuya: reescribe las secciones de estado del registro, escribe el testigo (ver `registro-y-cierre.md`, «El testigo del reciclaje»), `$L baton --lint --session <tu id>` hasta que salga limpio y `$L recycle --apply --target self`; imprime la orden de vaciarte con `clear_session` sobre «self», anota `$L recycle --done self --result queued` y termina el turno sin armar vigilante. Si es de un ayudante: `$L recycle --apply --target <id>` y le envías el texto que imprime; él se vacía solo. Cuando conste que se vació, tu siguiente mensaje a esa sesión tiene que empezar por su texto de rol, el que imprime `$L recycle --wake-text <id>` (ver la fila `RECYCLE-ROLE`). Si el comando se niega, dice por qué (`held=B…`, `NOT-DUE`, un hallazgo del testigo): no insistas, sigue con lo tuyo. Un reciclaje retenido no sale como señal ni te despierta. `held=B14` (entregas por enseñar) y `held=B15` (texto tuyo que él no ha visto) son solo de tu sesión y traen una línea `HELD` con cómo se resuelven: `f4b-cierre-de-sesiones.md`, «Tú tampoco te vacías sobre lo que él no ha visto» |
| `RECYCLE-ROLE <id> <rol>` (también de guardia) y `ROLE-TEXT <id> <rol>` (salida de `recycle`) | Esa sesión se vació para reciclarse y su contexto nuevo todavía no recibió su texto de rol: el vaciado se llevó el encargo que le diste y, sin él, no sabe cuál es su papel. Desde que consta el vaciado hasta que se lo entregas; una sola vez por vaciado. El hook de fin de turno te lo exige, como mucho `stop_blocks_max` veces | Ejecuta `$L recycle --wake-text <id>` y envíale con send_message un mensaje que empiece exactamente por el texto que imprima (con lo que quieras encargarle detrás, o solo ese texto). Si la app arranca su proceso y el hook de inicio ya le dio el texto, la línea no sale |
| `RECYCLE-EXPIRED <id> <rol> applied=<HH:MM>` (también de guardia) | Un reciclaje que se aplicó no llegó a hacerse: en `pickup_deadline_min` minutos no constó ni el vaciado ni la entrega del texto de rol. La sesión sigue con su conversación de siempre y su causa vuelve a estar pendiente. Una sola vez por reciclaje | Si es la tuya: no se te vació nada, rearma tu vigilante y sigue. Si es de un ayudante: cuando su causa vuelva a salir, empieza otra vez (`$L recycle --apply --target <id>` y el mensaje que imprime); si la app ya lo rechazó, `$L recycle --done <id> --result declined --why <motivo>` para no repetirlo |
| `PICKUP-FAILED <id>` (salida de `recycle`) | Tu conversación se vació pero no confirmaste el reingreso en `pickup_deadline_min` minutos: no se recicla de nuevo hasta que lo hagas | Sigue el reingreso de siempre (skill, registro, tick) y ejecuta `$L recycle --picked-up --session <tu id>`; si necesitas un dato de la conversación anterior, un grep acotado en su transcripción, nunca leerla entera |
| `REPORTDUE <hueco> <motivo>` (también de guardia) | La sesión de informes registrada no puede entregar el informe de ese hueco (`giveup`, `wrong-text`) pasados `reports.deliver_grace_min` minutos; con `reports.wake_supervisor_without_session` activa, también sin sesión usable (`off`, `no-session`, `archived`, `declined`). Una vez por hueco. Sin sesión usable y con la opción apagada no sale: nadie te despierta solo para pegar un informe | En tu siguiente fin de turno el hook te pide mostrarlo: `informes.md`, «La escalera» |
| `REPORTLINT <tipo> <dónde> «extracto»` (en `report --lint` y en el hook de fin de turno) | El informe, ya compuesto, sigue sin entenderse: el registro no tiene objetivos (`no-objectives`) o un objetivo tiene dos o más códigos internos o se queda sin palabras sin ellos (`internal-code`). Un comando de `hecho (verificado: …)`, un código suelto, un texto largo o los ids del trabajo en vuelo no cuentan: el informe los arregla solo | Reescribe esas celdas en lenguaje llano; el hook te lo pide como mucho una vez por turno de informe |
| `REPORTCMD <motivo> <clave> <hueco>` (en `beat`) | La sección propia del proyecto no salió (`invalid`, `exit`, `timeout`, `too-long`, `encoding`, `empty`) | Dilo en el parte; arregla el script o la clave `reports_sections` del proyecto (`informes.md`) |
| `SIN SESIÓN DE INFORMES` (en `beat` y `list`) y `NOREPORTS <clave>` (vigía) | La supervisión lleva más de `reports.no_reports_grace_min` minutos sin sesión de informes registrada. No sale donde no se usa (`$L reports-session` dice `OFF`) | Abrirla o registrarla como dice `informes.md`, «Abrirla y mantenerla» |
| `REPORTFULL <clave> <id> ctx=<n>` (en `beat`; `FULL …` en `report --status`) | La sesión de informes llegó a `reports.full_tokens` de contexto, creció `reports.full_growth_tokens` desde su primer turno y `session-recycling` no la limpia | En un turno del desarrollador, el hook te pide la rotación: `informes.md`, «Cuando la sesión de informes se llena». Fuera de él no se fuerza nada |
| `REPORTARCHIVE <clave> <ids>` (en `beat`) | Quedan sesiones de informes antiguas (`reports_previous`) sin archivar: se abrió una nueva, o se quitó con `--reports none`, y las anteriores deben archivarse. El hook de fin de turno lo exige en cualquier turno, como mucho una vez por sesión y hora (24 h si la app se negó) | `archive_session` en cada una, sin preguntar; con «still has live work», antes `set_remote_control` en `false` y repetir una vez: `informes.md`, «Cuando la sesión de informes se llena» |
| `REPORTUNSEEN <clave> <hueco>` (vigía) | Pasaron `reports.notify_after_min` minutos y el informe sigue sin entregar; el vigía lo notifica una vez | Entregarlo tú con `report --show`; no cierra nada |
| `CLOUD …` | Una sesión en la nube del repositorio necesita atención (si hay con qué verla) | Ver «Sesiones fuera de la máquina» |
| `QUEUED` | Un trabajo pesado del proyecto lleva esperando turno más de 20 min (módulo `heavy-jobs`) | Decir «en cola, puesto N» solo como dato: lo que cuenta es `QUEUESTALL`. Adelantar lo que no depende de él. Lo de otro proyecto no se toca |
| `QUEUESTALL <pid> <tiempo> pos=… ahead=… holder=«…» of <proyecto> streak=… vitals=… [holder paused\|unsupervised]` | Un trabajo tuyo lleva `queued_exit_after_min` (60 min) en cola y nadie registró una salida. La línea dice cuánto espera, cuántos hay delante, quién ocupa los huecos, cuánto lleva un mismo repositorio con todos y si el trabajo de quien ocupa avanza (`vitals`, del árbol de procesos de ese trabajo) | Elegir una salida y registrarla: `supervisor-lock queue-exit --session <id> --job <pid o id> --exit cloud\|other-work\|park --reason «…»` (con `cloud`, `--run <id de cloud-tests>`). La sesión que la lanzó no termina el turno sin ella (compuerta de fin de turno, 2 bloqueos como mucho). Se vuelve a anunciar al caducar la salida (`queued_exit_renew_min`, 120 min). Si quien ocupa está en pausa o sin supervisora, la línea lo dice y se avisa al desarrollador en la tanda, nunca se toca su trabajo |
| `SLOTHELD pid=… <tiempo> con hueco «…» vitals=… cpu=…% rss=…GiB output=… streak=… all=yes\|no waiting=<n> oldest=… [decision=…] [yield-late]` | Un trabajo tuyo ocupa hueco mucho tiempo mientras otros esperan, o su repositorio tiene todos los huecos `slot_streak_decision_min` (120 min) seguidos, o está parado (aunque nadie espere: `waiting=0`, informativo: no se registra decisión). Dice cuánto lleva ocupando, cuántos esperan y desde cuándo, y los signos vitales de su árbol de procesos (CPU, memoria, antigüedad de la salida). `decision=needed` si falta tu decisión | Quien ocupa decide y la registra: `supervisor-lock slot-decision --session <id> --job <pid o id> --decision continue\|yield\|cloud\|stop-own --reason «…»` (al menos 20 caracteres; `yield` solo con un trabajo `--resumable` y la opción encendida; `cloud` con `--run`). El hueco de otro proyecto no se toca. `yield-late`: se pidió ceder y no cedió pasada la gracia |
| `DEADWAIT <id> <clase> pid=… <tiempo> step=<n> «<comando>» — <prueba>` | Una sesión del proyecto, también una hija, tiene en marcha una espera en segundo plano que ya no puede acabar bien: el trabajo ya terminó (`JOB_DONE`), su objetivo murió (`TARGET_DEAD`), la salida que mira no crece (`STALE_OUTPUT`), espera al desarrollador (`DEVELOPER`) o no lleva límite y nada vivo la hará acabar (`UNBOUNDED`: un `heavy-job wait` de un trabajo en cola o en marcha no lo es, acaba cuando él acaba). Sale una vez por paso (hasta 3), cada `deadwait_reannounce_min` (30 min) | `supervisor-lock waits --text <id>` imprime el mensaje para esa sesión; se lo envías con SendMessage y lo registras con `supervisor-lock waits --sent <id> --pid <pid> --delivery delivered\|queued\|error`. Solo la sesión puede parar su espera. Tras el paso 3 sin efecto, la escalera. La supervisora nunca mata el proceso |
| `HOLD-UNSHOWN <carpeta> <n> fichero(s), el último de hace <tiempo>: …` | Una entrega que el desarrollador debe ver o juzgar (vídeo, audio, página de revisión, informe, póster) lleva escrita menos de `unshown.window_h` horas y ninguna sesión la ha enseñado. Sale una vez por carpeta y escritura, cuando la carpeta lleva 10 min sin escribirse (un render en marcha no despierta cada minuto); mientras dure, `closable` y `wait-closer` no ofrecen ninguna sesión, la app deniega archivar y vaciar, y tú tampoco puedes reciclarte (`held=B14`) | Enseñársela tú: `SendUserFile` y su Chrome, una sola ventana, con una explicación llana (`resultados-a-la-vista`). `$L unshown` lista lo que falta. Lo que no es para él se exime con `$L unshown --waive <ruta> --why "<motivo>"`. El hook de fin de turno insiste una vez cada 10 min |
| `NEW` | Apareció una sesión del proyecto | Censo (F1) e informe (F2). Su modo se anota, no se cambia |
| `MODE <id> <modo>` | Cambió el modo de permisos de una sesión | Se anota. No se sube: «Permisos y preguntas» |
| El hook cita mensajes del desarrollador en tu sesión | El desarrollador te escribió | Contestar eso primero, en prosa; si pide un cambio, decir qué haces y cuándo |
| `SKILL_CHANGED` | Cambió en disco texto que cargas (la skill `supervisa-sesiones`, sus referencias, una regla global o la configuración `supervision`); con `skill_quiet_min`, sale cuando el texto lleva esos minutos sin otro cambio | Volver a invocarla, releer las referencias que uses, `$L beat --session <id> --skill-seen` y seguir |
| `WATCHER_REARM` | Solo cambiaron los scripts (`supervisor-lock` y sus librerías) mientras tu vigilante corría; ni la skill ni las reglas cambiaron | Rearmar solo el vigilante en una llamada (`$L wait --owner <id> …`) y terminar el turno; no vuelvas a invocar la skill ni ejecutes `--skill-seen` |
| Un mensaje «[reanimar supervisora]» que dice que la skill cambió y no la has recargado (reason `skill` de `revive`; también llega a una supervisora de un proyecto en pausa) | Pasaron más de `skill_reload_after_min` (15 min) desde el último cambio de una skill, una regla global o `supervisor-lock` y tu cerrojo no lo ha recargado: tu vigilante no te lo dijo (durante una pausa duerme) o no tienes | Recargar y nada más: invocar la skill, aplicar lo nuevo de `cambios.md` y `$L beat --session <id> --skill-seen`. Se manda una vez por versión de la skill y cerrojo. En una pausa NO es una reanudación: no retomes trabajo, no lances ni escribas a sesiones, no toques rutinas |
| `RESUMED` | El proyecto salió de una pausa (si hay pieza de pausa) | Tick completo |
| `TIMEOUT` | Pasó el `--timeout` sin eventos | Barrer **Trabajo en vuelo** y rearmar |

### Workflows automáticos: la declara la supervisora y la aprueba el desarrollador

Que un workflow de tu proyecto conserve un disparador automático lo propones tú (sin supervisora, la propia sesión) y lo
aprueba el desarrollador, entrada a entrada, porque así lo decidió. Las excepciones que ya estaban
declaradas antes de esa orden siguen valiendo sin pedirle nada.

- **Criterio.** GitHub Actions no se usa para comprobaciones rutinarias: tests o lint en cada subida van a local o a
  `cloud-tests`. Un disparador automático solo se justifica si lo que hace no tiene otro medio (por ejemplo, construir el
  entorno que necesitan las pruebas en la nube cuando cambian las dependencias), y el motivo lo dice. Si dudas si
  declararla, decide el panel.
- **Cómo.** Lo declaras en `.claude/toolkit-override/supervision.json`: `actions_auto_allowed`, lista de
  `{"workflow": "<fichero>", "why": "<qué hace que nada más puede>"}`. Un `why` vacío o de relleno (menos de 4 palabras
  o 20 caracteres, `TODO`, `<motivo>`) no cuenta: `$L workflows` lo dice en una nota y el workflow sigue `AUTO`.
  Una hija no puede escribir la clave: te lo pide en su informe.
- **Aprobación.** Una entrada nueva o cambiada sale como `PENDING` en `$L workflows` hasta que él la aprueba
  (`project-override approve --note '<sus palabras>' --entry <fichero> supervision`, que aprueba solo esa entrada y
  solo se ejecuta por orden suya). La detección la
  registra sola en `ask-queue`, una vez por entrada, sin bloquear nada y con «No aprobarla» por defecto, para su tanda
  final: no la registres tú otra vez. Mientras espera, el workflow se queda manual (pasos 1 a 4 de la fila `ACTIONS`) y
  el resto del trabajo sigue. Cuando la aprueba, `$L workflows` la lista como `ALLOWED` con su motivo.
- **Registro.** Anota en tu registro qué declaraste y por qué; quitar la entrada la deshace y no necesita a nadie.

### La escalera, sin preguntar al desarrollador

1. **Diagnóstico.** Sesión: sus últimos eventos y su repositorio. Subagente: su salida parcial y el disco. Comando: su
   última línea y el estado real. Un trabajo largo documentado que sigue dando señal amplía su plazo, y se anota.
2. **Empujón** (sesiones): un mensaje con el diagnóstico y 10 min de plazo.
3. **Interrupción.** Sesión: `stop_session` corta el turno colgado (la sesión y su trabajo siguen) y un mensaje de
   reanudación. Subagente: pararlo, verificar en disco y relanzarlo una vez más pequeño. Comando: pararlo, citar su
   última línea y reintentarlo una vez si el fallo es transitorio.
4. **Relevo.** Sesión: tras dos interrupciones, o con su proceso muerto, una sesión nueva desde su rama con lo que queda
   y lo que dejó sin commitear. La original se aparca con `$L hold` y no se archiva hasta que la nueva recoja su trabajo.
   Fuera del turno del desarrollador, un subagente o una sesión ociosa del proyecto. Comando: `STALLED`.
5. **Decisión:** F5. El resto sigue.

Cada paso va a **Trabajo en vuelo** con su nuevo plazo.

### Revisión de tareas en segundo plano

**Quien lanza una tarea es quien la vigila.** Vale para cualquier sesión, supervisada o no: cada una responde de su
trabajo en segundo plano, y tú solo del tuyo y de que las demás atiendan el suyo.

- **Qué cuenta.** Ayudantes, las órdenes que dejan en segundo plano, tus órdenes y esperas, y los trabajos desacoplados
  y pasadas en la nube que te nombran. Solo queda fuera la orden que ejecuta un vigilante de la supervisión y nada más.
- **El reloj es del trabajo.** La edad cuenta desde que se pidió por primera vez el mismo objetivo en ese worktree y suma
  los intentos cortados (parado, muerto, sin tiempo, sin turno). Relanzarlo, cambiarle la etiqueta o la sesión no lo pone
  a cero; solo un final por sí mismo. Con `goal_tries_max` (3) intentos cortados decide quien supervisa.
- **Límites.** `task_hard_limit_min` (30 min); cada aprobación con avance medido lo mueve a 30 min desde entonces, hasta
  `task_max_min` (120). Un test o una compilación que se ejecuta de verdad tiene el doble de lo que suele tardar (entre 15
  y 120 min; 30 si no se conoce) y ese tiempo no cuenta en lo anterior. Un servicio o un hueco sostenido, lo declarado
  (hasta `service_max_min`, 240). Una cola no es un test.
- **Respuestas** (`$L review --task <id> --doing … --as-ordered yes|no --verdict correcto|bucle|zombi|atascada --did …`).
  Antes se pregunta al ayudante con SendMessage o se lee la salida de la orden. Se comparan con la máquina: `correcto` se
  niega sin avance nuevo, repitiéndose, sin proceso o pasados los 120 min; los otros veredictos se anotan y la revisión sigue
  pendiente. `--expect-min <min en total>` da más tiempo a lo que avanza (lo que no se puede medir o un segundo plazo
  de servicio, solo quien supervisa), y nunca más allá de los 120 min, o 240 de un servicio: desde ahí, hora firmada. `--exit park` aparca lo que espera en cola, una vez y mientras
  haya otro trabajo de verdad. Lo cortado se cierra con `--exit replaced --by <id>` o `--exit not-needed --reason …`.
- **Lo que tarda da cuenta de sí.** Desde su límite, `correcto` lleva además `--produced "<qué ha producido desde la revisión
  anterior>" --time-in "<en qué se le va el tiempo y a quién espera>" --until HH:MM` (30 min como mucho; en una cola que avanza
  vale `--position N`; a un servicio le basta la hora). Esa hora es su límite desde entonces. Es una pregunta, no una
  acusación: lo sano contesta y sigue. Leer o escribir líneas no es producto: lo es un commit, una tarea hecha, un test que
  ahora pasa o lo que se pidió.
- **Pasado su máximo, una hora firmada, y con tope.** `$L review --task <id> --decide justified --until HH:MM --reason "…"`, de
  quien supervisa. Entre todas las firmas suman 4 h (24 h un servicio o un proceso suelto): acaba a las 6 h, o a las 28.
- **Al gastarlo se corta; no se pregunta.** Ese mismo turno: se guarda lo hecho (commits, lista de lo que falta y el error
  exacto), se para, y lo que queda se parte o se da a otro nuevo. Relanzar lo mismo no da más tiempo. Una hora después, al
  desarrollador le llega un solo aviso de que la supervisión ha fallado. Un merge, un rebase o un despliegue en curso no se corta. Si
  la línea dice que la orden solo lo **menciona**, mira si hay uno en marcha; si no lo hay, se corta.
  Solo un mensaje suyo posterior, que hable de ese trabajo, lo alarga, y una vez, para uno solo: `--order <id del mensaje>`.
- **Primero registra, después habla.** Hasta que `$L limits-check` pasa, lo que pasa de 30 min sin dar señales solo se anota, y
  rigen `TASKREVIEW` y `REVIEWLATE` como siempre. Lo cierto y la cuenta de lo que tarda se dicen desde el primer día.
- **Antes de parar nada:** que no sea un límite de uso, un diálogo, una herramienta larga, un merge o un despliegue en
  curso, y se guarda lo que solo exista en la tarea.
- **Cómo llega.** El hook `task-review` deja un vigilante que no gasta plan y despierta a la sesión. El fin de turno se
  retiene, dos veces como mucho, con una revisión pendiente, un caso abierto o tareas vivas sin vigilante. A ti te llega
  por tu `wait`, como `TASKREVIEW`.
- `$L review` sin más lista las tareas vivas, sus datos y los casos abiertos. Una sesión que lleva el desarrollador se
  avisa a sí misma y no se te reporta. `task_review_min: 0`, una pausa del proyecto y un episodio de reserva lo callan sin
  mover ningún reloj.

**Lo que tarda se justifica o se corta.** Vale para ayudantes, sesiones, órdenes, colas y pruebas en la nube, también el
test o la compilación que arriba no se revisa. Se contesta con datos del disco:

- **Producto** desde el repaso anterior: un commit, una tarea marcada, una prueba que ya pasa o el resultado pedido. Un
  mensaje, un fichero sin guardar o «casi está» no cuentan.
- **Tiempo:** en qué se va (trabajar, probar o esperar) y a quién espera. **Fin:** la hora, escrita; sin hora no está
  justificado.
- **Justificado:** produce, o espera algo que avanza y tiene fin. Sigue, con su hora.
- **No justificado:** no ha producido nada, repite, espera algo que ya terminó, que nadie va a hacer o que tarda más que
  el propio trabajo, ha crecido más allá de lo pedido o trabaja sobre una versión ya sustituida. En ese mismo turno se
  quita la espera, se recorta, se parte, se releva o se para, guardando antes lo hecho.
- Dos repasos seguidos sin producto: se releva o se para. «Correcto» no se repite sin algo nuevo que lo pruebe.
- La supervisora raíz repasa en cada ronda todas las sesiones y tareas de su proyecto, también las suyas, y apunta una
  línea por cada una: minutos, qué ha producido, justificado o no, qué hizo y hasta qué hora.
- Un encargo del desarrollador que se aparta o se retrasa se le dice en ese momento, con el motivo y cuándo se retoma.
  Apartarlo sin decírselo es un fallo.

### Plazos por defecto

| Qué | Plazo | Señal de vida | Detector |
|-----|-------|---------------|----------|
| Turno de escritura | 30 min | Commits, eventos, su informe | ninguno (solo texto) |
| Sesión ocupada sin actividad (`--hung-after`) | 20 min | Inactividad | `HUNG` |
| Informe de F2 | 15 min | Un turno nuevo | ninguno (solo texto) |
| Subagente | 20 min | Su informe | `SUBAGENT_SILENT` (solo los tuyos) |
| Trabajo en segundo plano tuyo | Revisión a los 15 min (5 tras una sin avance); límite 30 min | Avance medido y tu revisión registrada | `TASKREVIEW` |
| Trabajo de una sesión hija | Su límite más `task_review_grace_min` (10 min), y cada 15 | Que el programa vea el caso cerrado | `TASKOVERDUE`, `REVIEWLATE` |
| Espera externa (CI, despliegue) | La del runbook o 30 min | La salida del comando | ninguno (solo texto) |
| Comando en segundo plano | 10 min sin salida nueva | Líneas nuevas | `DEADWAIT` |
| El cerrojo | 30 min de latido, 2 h en `paused` | Su latido | `supervisor-lock revive` |

`supervisor-lock skill-lint` comprueba que cada fila nombra su detector y cuenta cuántos plazos son solo texto: un plazo
sin detector no se vigila, solo se escribe.

Son mínimos: cuando el proyecto documenta una duración, manda el runbook, y el plazo se anota al lanzar.

### Guardia, después de la tanda final

- **Cuándo:** solo si las cuatro fuentes de «Nunca parada» no dan trabajo autorizado del alcance. Lo normal tras una
  tanda es el ciclo siguiente.
- **Qué es:** sigues con el cerrojo en fase `guardia`, con la sección de guardia en el registro, y armas
  `$L wait --owner <id> --guard --timeout 21600 --exclude <preguntas> --exclude <cierre>`. La guardia no concede nada.
- **Qué la despierta:** las señales de la tabla menos `TURN`, `STATUS` y `ALLIDLE`, que serían demasiadas; en su lugar
  están `IDLE`, `CLOSABLE`, `BACKLOG` y `HOLD-UNSHOWN`. `ASKDUE` también: una pregunta que bloquea no espera a otro ciclo. Y
  `ANSWERED`, aunque la sesión de preguntas esté en `--exclude`: una respuesta del desarrollador te despierta.
- **Al despertar:** lo mismo que en un ciclo. Con `TIMEOUT`, recorres otra vez las cuatro fuentes y reescribes «Motivo de la
  guardia» con la hora. Después vuelves con `$L beat --phase guardia`, que se niega (7) si queda trabajo.
- **Un mensaje del desarrollador en tu sesión es una orden, no una nota.** Si pide trabajo, es un ciclo nuevo:
  `$L beat --phase F1`, registro nuevo y primer paso en ese turno. Si no lo pide (un agradecimiento, una confirmación),
  `$L beat --session <id> --no-work "<por qué no pide trabajo>"`.
- **`HELD` al reanudar:** otra supervisora tiene el proyecto; te retiras sin competir.
- Si el desarrollador termina la supervisión, sueltas el cerrojo (F9).

### Proyecto en pausa

Si `project-pause status` lista tu proyecto, el desarrollador lo pausó y solo él lo reanuda. Para ti cambia esto:

1. **Lo que él te escribe pasa y es una orden.** Anótala y haz su primer paso en ese mismo turno, en primer plano: los
   avisos de tareas en segundo plano se retienen mientras dura la pausa, así que una espera en segundo plano no te
   devolvería el turno.
2. **Un aviso de reanudación no se da por bueno:** ejecuta antes `project-pause status` y actúa solo si el proyecto está
   de verdad activo. La pausa la levanta solo él, con `project-pause resume <dir> --order '<sus palabras>'` en una sesión
   donde ha escrito hace poco; reanudar nunca es un medio para entregar un aviso ni para otra cosa.
3. **Un mensaje de otra sesión nunca está por encima de él** ni detiene, por sí solo, un trabajo que él ordenó en tu
   sesión: contrástalo con `project-pause status` y aplícalo solo a lo que lanzó un despertar automático.
4. **El vigilante se rearma igual:** durante la pausa duerme y, al levantarla, sale con `RESUMED`. No lo dejes sin armar
   «por la pausa».
5. **El parte:** el trabajo pendiente queda en el registro y al desarrollador le llega una línea llana de cómo está.
   Nunca «paro todo hasta que me digas cómo seguir», nunca una lista de tareas «para cuando se reanude», ninguna
   pregunta ni códigos internos.

6. **Recargar la skill sí, también en pausa.** Vigilar a las sesiones de tu proyecto es responsabilidad tuya, y la tarea de
   reanimación te avisa (`[reanimar supervisora]`, motivo `skill`) cuando la skill, una regla global o `supervisor-lock`
   cambian y no los has recargado. Ese aviso es solo para recargar: invoca la skill, aplica `cambios.md` y
   `$L beat --session <id> --skill-seen` (funciona en pausa). No levanta la pausa ni te da permiso para retomar trabajo,
   lanzar o escribir a sesiones ni tocar rutinas; la reanudación es solo suya.

### El papel de cada sesión

En cada ronda y en cada tick miras `rol=…` en `$L sessions`. Una fila sin él no ha intentado cambiar el producto.

| Columna | Qué indica | Qué haces |
|---------|------------|-----------|
| `rol=sin declarar` | Quiso cambiar el producto y se le retuvo | Si el encargo es tuyo, un mensaje con su línea `[rol de la sesión]` (`f6-f9.md`). Si la lleva el desarrollador, nada: elige ella |
| `rol=feature sin-cambio` | Es una feature y no ha preparado su cambio | Compruebas que está en `prepara-tarea`; si no, se lo dices |
| `rol=feature <cambio> faltan=…` | Le faltan esos pasos | Con `prepara-tarea` o `repasa-spec`, que sea lo que hace ahora. Con solo `run-spec`, está implementando. No se integra ni se archiva mientras falte algo |
| `rol=apoyo ficheros=<n>` | Es apoyo y ha cambiado `n` ficheros | Si lo que hace es una feature, se lo dices con la línea de feature; si crece, míralo antes de integrar |
| `por-confirmar` | Le llegó trabajo nuevo y no lo ha declarado | Nada si aún no cambia nada; si el trabajo es tuyo, tu mensaje debió llevar la línea |

`$L role --session <id>` dice quién le dio el papel y por qué, y `$L steps --session <id>`, paso a paso, qué ha leído en
disco. Pasar una feature a apoyo es decisión tuya y queda anotada: solo cuando has comprobado que no lo es, nunca para
ahorrar los pasos. Tampoco le haces tú los ficheros.

### Sesiones que lleva el desarrollador

- **Cuándo:** el desarrollador le escribió en los últimos `presence_min` minutos (20 por defecto).
- **Qué haces:** nada en ella. Ni mensajes, ni micro-tareas, ni cortes, ni cambios de modo. Sus preguntas son para el
  desarrollador, que está delante.
- **Si la deja**, vuelve a ser como las demás: un diálogo sin contestar da `WAITING`, una devolución da `HANDOFF` y en
  guardia una parada da `IDLE`. El plazo para cerrarla cuenta desde lo último que pasó en ella.

### Permisos y preguntas

- **Un permiso pendiente** (`awaiting=yes`). No lo apruebas, no lo cortas para rodearlo y no repites esa acción por
  otra sesión, otro modo o un subagente: el permiso es el control que eligió el desarrollador. Lo anotas en la cola
  (`ask-queue add … --default "No hacerlo"`) con qué bloquea, y el resto del proyecto sigue.
- **Una pregunta de otra sesión al desarrollador** (un diálogo en sus eventos, una pregunta en su último mensaje o en
  su caja de fin de turno), salvo en una sesión que lleva el desarrollador:
  - **delegable** (dentro de su encargo y zanjada por las fuentes o por el panel): le contestas por mensaje con la
    decisión, su fuente y que la decide la supervisora, no el desarrollador. Si el diálogo la tiene parada y bloquea
    trabajo, puedes cortar el turno con `stop_session` y mandarle la respuesta;
  - **solo del desarrollador** (autorización, alcance, límite duro): la copias a la cola con «No hacerlo» o «Esperar»
    por defecto, con lo que de verdad bloquea en `--blocks` (y `--order "<sus palabras>"` si bloquea algo que él
    ordenó), y le dices a la sesión que siga con lo que no dependa de eso. Si su diálogo bloquea trabajo, la cortas
    solo después de copiarla. Si bloquea, le llega en la tanda parcial (`ASKDUE`), no al final.
- **«He terminado» o «¿hago commit?»** no son preguntas para el desarrollador: lo terminado entra en F4b, y el commit se
  hace solo si sus reglas u órdenes lo autorizan.

### Sesiones fuera de la máquina

Una sesión en la nube del mismo repositorio no aparece en `$L open`. Si hay una pieza que las lista (`$L cloud`), cada
una necesita un motivo comprobado para seguir abierta: integrada, trabajando, esperando una respuesta o colgada.
`CLOUD-UNKNOWN` significa que no se pudo leer, no que no haya ninguna. Contestarlas o archivarlas sigue las mismas
reglas que una local; sin esa pieza, se dice que no se ven.

### Bloqueo mutuo entre sesiones

Un ciclo de espera (A espera a B y B a A) se ve comparando los `bloqueado_por` con los turnos de F3. Se rompe dando
turno primero a la más avanzada, con el motivo anotado; si ninguna lo es, F5. Nunca escriben las dos a la vez.

### Qué se puede parar y qué no

| Se puede, sin preguntar | No se hace: va a la cola con «No hacerlo» |
|-------------------------|-------------------------------------------|
| Parar subagentes, monitores y comandos tuyos | Borrar sesiones, o archivar sin verificación y permiso |
| `stop_session` sobre el turno colgado de una sesión del proyecto | Matar procesos o servidores de otra sesión |
| Retirar un turno de escritura que diste | Borrar worktrees, ramas o stashes |
| Abrir un relevo para una sesión colgada | `git reset --hard`, `checkout -f` o cualquier descarte de trabajo ajeno |
| Dejar de esperar y seguir con otra cosa | Tocar sesiones de otro proyecto |

### Consecuencias de un `STALLED`

- Sale del camino crítico: lo que no dependa de él sigue.
- Si la integración depende de lo colgado, queda `BLOCKED (<motivo>)`. Nunca se integra ni se despliega para ver si
  funciona.
- Llega a F5 solo después de la escalera y aparece en el informe final. Un cuelgue no desaparece en silencio.
