# Trabajos pesados: un semáforo común a todos los proyectos (regla global)

Por qué: sin un semáforo de máquina, las suites, los builds y los emuladores de varios proyectos se amontonan hasta
que el equipo se queda sin memoria.

- **Compilar apps no se hace en esta máquina:** Android, iOS o lo que sea (Gradle `assemble`/`bundle`/`install`, `expo
  run`, `flutter build`, `xcodebuild`, `fastlane gym`, `cap`/`cordova build`, y los scripts de `package.json` o los
  objetivos de `make` que los llaman) es la clase `app-build` y se compila en la nube del proyecto, sea o no con
  `heavy-job`. Android va al corredor de Claude en la nube, el mismo de los tests: `cloud-tests build <destino>` pide la
  compilación (un destino de la sección `builds` de `.claude/cloud-tests.json`, que apunta a una suite de la receta),
  `build-wait <id>` espera (en segundo plano) y `build-fetch <id>` baja los ficheros ya verificados. Los builds de la
  nube son de depuración o sin firmar: la firma sigue siendo local, sobre el fichero bajado. Sin sección `builds`, el
  paso se aparca y se avisa al supervisor del proyecto para que la añada. El hook lo deniega y `heavy-job run|hold` sale
  con 77. Quedan fuera los proyectos que nombran `excluded_names`, `excluded_owners` o `excluded_paths` de la pieza de
  configuración `cloud-tests`. iOS solo lo compila macOS: es el único uso que queda de GitHub Actions, el flujo manual
  del proyecto (`cloud-tests build <destino>` con `platform: ios`), que se lanza a mano, solo al publicar una versión y
  nunca como comprobación rutinaria, y los certificados de Apple los crea el desarrollador, no una sesión.
- **Pesado:** emulador Android; e2e (Maestro, Playwright, `ddev e2e`); `npm ci` o instalación completa;
  suite completa de pytest, PHPUnit, Jest o Vitest y las puertas `make ci|test|smoke|…e2e…`; modelos de ML (whisper,
  torch…: `--kind ml`, 2 huecos); render de vídeo (`--kind render`; un fotograma o un audio no lo es).
- **Ligero:** un test concreto (hasta 5 ficheros o ids explícitos, `-k`, `--filter`, `--group`, `-t`,
  `--collect-only`, `--list-*`) o un directorio con 5 ficheros de test o menos. En la duda:
  `~/.claude/scripts/heavy-job classify -- '<comando>'`.
- **Playwright nunca es ligero:** abre navegadores aunque sea un solo spec o lleve `--grep`. Uno concreto de menos de
  5 min va con `heavy-job run --short`; solo `--list` queda fuera.
- **Una suite troceada es una suite:** más de 5 ficheros de test en una orden, un runner dentro de un bucle (`for`,
  `while`) o bajo `xargs`, `parallel` o `find -exec`, un script que hace eso (se lee al ejecutarlo, también lanzado con
  `nohup setsid`) y una serie de lotes de la misma sesión en el mismo checkout (más de 10 ficheros distintos en una
  hora) son pesados. Se corre en una sola pasada: con `heavy-job run`, o en la nube si el proyecto la declara. Lo que
  un proyecto declara en `local_commands` de `.claude/cloud-tests.json` también es pesado: un objetivo propio que
  tarda (un `make …-check` de CPU) se declara ahí, tal como se escribe, con su intérprete o envoltorio
  (`bash scripts/x.sh`, `python3 -m unittest discover …`).
- **Una prueba de carga nunca se corre en la máquina de trabajo:** varias copias de una suite a la vez, bucles que
  ocupan la CPU a propósito o cualquier «stress» llenan todos los núcleos aunque ocupen un solo hueco. Van a
  `cloud-tests` (una suite que el proyecto declara para eso en su receta de la nube), nunca a `heavy-job`. Un hueco son
  8 GiB de memoria y sitio para dos hilos: un trabajo que necesita más declara `--weight N`, y el que tenga que ir solo
  pide más huecos de los que hay.
- **Se lanza** con `~/.claude/scripts/heavy-job run --kind <tipo> --label '<qué>' -- <comando>`: espera un hueco en toda
  la máquina (cola por orden de llegada, con adelantos acotados, y memoria libre), lo ocupa y lo suelta al terminar,
  aunque el trabajo muera.
  Emulador que debe seguir encendido: `heavy-job hold --kind emulator --label '<avd>' -- <comando>`.
- **Dos grupos, cada uno con su cola:** compilar apps y correr tests comparten los huecos de CPU (`default_slots` de
  `heavy-job`; sin él, uno por cada 8 GiB de RAM tras apartar 8, y como mucho uno por cada dos hilos; un cambio lo ven
  también los que ya esperan). Tras arrancar uno, el siguiente espera 45 s solo si no hay memoria para los dos. Quién
  ocupa el procesador lo dice `heavy-job status`. Instalar dependencias,
  comprobar tipos y lint tienen los suyos
  («resto», 3 por defecto), que no esperan detrás de una suite. Decide el comando, no `--kind`. Un script va al resto
  solo con `--kind install|typecheck|lint|light`, y usarlo para un script que compila o corre tests es esquivar el
  semáforo.
- **Un trabajo que casi no usa el procesador deja su sitio (apagado por defecto):** con `quiet_extra_slots` por encima de
  0, compilar y tests tienen esos sitios de más, y no cuenta el trabajo que en el último minuto usó y pidió (lo que usó
  más lo que esperó turno de procesador) menos de `quiet_job_max_cores` (0,5) hilos. El que no se puede medir cuenta
  (sin cgroup propio, ninguno se puede); lo que no se ve desde fuera es lo que hace por él un servicio que ya estaba en
  marcha o un contenedor lanzado por la API, sin cliente, y con varios procesos cortos a la vez la espera leída puede
  quedarse corta. Lo demás (memoria, disco, E/S, CPU y turno) sigue igual, y si vuelve a trabajar, o se baja el ajuste, no se
  para a nadie: espera el siguiente.
- `tsc`, eslint, ruff y similares son ligeros: no hace falta envolverlos. phpstan y psalm no, porque usan todos los
  núcleos: se lanzan con `heavy-job run --kind lint`, en los huecos del resto, y ahí esperan si la CPU está saturada. Con 5
  ficheros `.php` o menos, `--debug` o `--threads=1` son ligeros.
- Si hay que esperar, se lanza en segundo plano y mientras se hace trabajo ligero. Existen `--max-wait N`, `--no-wait`
  (sale con 75) y `--weight N`; `--weight 1` no sirve para colarse.
- **Un test corto, por el carril corto:** un test concreto que tarda menos de 5 min se lanza con `heavy-job run --short
  …` y no espera detrás de las suites. Pasado `short_max_s` (300 s) se para entero, sale con 80 y ese comando no vuelve
  al carril corto en `short_ban_h` (24 h). No vale con `hold`, con `--weight` mayor que 1 ni para ml, emulador, render
  o e2e (sale con 2).
- **Un trabajo que necesita memoria la declara:** `heavy-job run --need-memory <% de la RAM> …` espera esa memoria en la
  cola, sin ocupar hueco. Nunca `heavy-job memory --wait` dentro de un trabajo: ocuparía el hueco mientras espera.
- **Cancelar y volver a pedir no pierde el turno:** un trabajo que sale de la cola sin arrancar (Ctrl-C, `stop`,
  `--max-wait`) y se vuelve a pedir igual (mismo repositorio y mismo comando; la etiqueta no cuenta) en 60 min recupera
  su sitio. En compilar y tests, quien lleva 10 min esperando adelanta al que no puede arrancar, salvo al que lleva 45.
  Ese, si pide 2 huecos o más y lleva 10 min viendo alguno libre pero no todos, entra con los que hay
  (`reserved_partial_after_min`; un `hold`, no).
- **Qué hizo la cola:** `heavy-job report` (esperas, duraciones, quién ocupa los huecos, cancelados, turnos y memoria;
  solo lectura).
- **Desacoplado:** `heavy-job run --detach …` devuelve un id al momento y el trabajo espera y corre fuera de la sesión
  (una unidad de `systemd --user`, o una sesión propia), así que un corte de la sesión no lo mata ni le quita el turno.
  Después: `heavy-job wait <id> --timeout <s>` (código y final de la salida; en segundo plano, siempre con límite), `logs <id>`, `stop <id>` y `jobs`.
- **Esperas acotadas:** toda espera en segundo plano lleva su límite (`heavy-job wait <id> --timeout <s>`, `cloud-tests
  wait <run> --timeout <s>` o `timeout <s> …` delante de un bucle), y la supervisión avisa de las que ya no pueden acabar.
  `run --detach --resumable` y la cesión del hueco en un punto de control existen, apagadas salvo que su dueño encienda
  `yield` en la pieza `heavy-job`.
- **Prioridad, solo por orden del desarrollador:** `heavy-job priority <pid> --order '<sus palabras>'` pone primero un
  trabajo que espera, y `run|hold --priority-order '<sus palabras>'` lo lanza ya primero. Exige que el desarrollador
  haya escrito en esa misma sesión en los últimos `presence_min` minutos (necesita el módulo `supervision`; sin él no
  hay prioridad). Lo que ya corre no se para.
- **Scopes por sesión (desactivado por defecto):** la pieza `heavy-job` trae `session_scopes`, `session_process_names`,
  `session_memory_high` y `oom_avoid_mode` (`jobs`) en su valor neutro: cada sesión en su propio scope, para que un corte
  por falta de memoria elija una sesión y no la app entera. Con `session_scopes` en `true`, el hook `session-scope` (al
  empezar, reanudar o compactar una sesión) llama a `heavy-job session-scope`, que mueve el wrapper, la CLI y sus
  procesos vivos a `claude-session-<id>-<época>.scope` (con `session_memory_high`, un porcentaje de la RAM, como tope
  blando): no imprime nada, sale siempre con 0 y ante cualquier fallo la sesión se queda donde estaba (una línea en
  `session-scope.log`). `session-scope --reap` (lo ejecutan `sample` y `app-relaunch` al volver la app) para por su
  nombre exacto solo los scopes que él registró y cuya instancia de la app ya no existe; `--list` los muestra. Con
  `oom_avoid_mode: app`, la app y el escritorio llevan `avoid` también sin trabajos, pero solo mientras ninguna sesión
  viva dentro del scope de la app (`oom-avoid status` dice `modo app sin efecto` si no); `oom-avoid apply --app-only`
  lo aplica al volver la app. Con los valores por defecto nada cambia.
- **Presupuesto de despertares en frío (desactivado por defecto):** con `wake_budget.enabled` en la pieza `heavy-job`,
  despertar una sesión sin proceso necesita antes una concesión (`heavy-job wake-admit --source <quién> --target <id>`;
  `heavy-job wakes` muestra el libro): `per_window` concesiones cada `window_min` minutos, con memoria libre
  (`need_pct`) y con `warmup_s` de arranque entre una y otra. La piden la reanudación del cambio de cuenta
  (`account-switch mine`), el fin de un episodio de reserva (`supervisor-lock wake-next`), la tarea de reanimación y
  Remote Control; `cross-project-message-gate` rechaza el mensaje que arrancaría en frío a una sesión local sin
  concesión de menos de `grant_valid_min` minutos.
- **Arranque de contenedores con admisión (desactivado por defecto):** con `stack_admission` en la misma pieza,
  `docker compose up`, `ddev start` y `docker run` sin `--rm` se deniegan sin envolver: se lanzan con
  `heavy-job run --kind stack --label '<qué es>' -- <comando>`, que espera en la cola ligera (sin ocupar hueco de
  compilar y tests) a que haya `stack_need_pct` % de la RAM libre.
- **Prioridad baja de CPU y de disco:** todo lo que lanza `heavy-job` (`run`, `hold` y `--detach`) arranca con `nice` 10
  y prioridad de E/S 7 (la más baja de «best-effort»), y sus procesos hijos la heredan: con el portátil libre va igual de
  rápido y, si el desarrollador lo usa, el escritorio va primero. Se ajusta en la pieza de configuración `heavy-job`:
  `nice` (0–19; 0 no lo toca), `io_priority` (0–7; `null` no la toca) y `nice_by_kind` (un `nice` distinto por
  `--kind`, p. ej. `{"emulator": 0}`). Un valor inválido vuelve al de por defecto con un aviso.
- **Tope de CPU, memoria y disco de los trabajos desacoplados:** cada unidad `systemd --user` de `--detach` lleva
  `CPUWeight`, `MemoryHigh` e `IOWeight` bajos (clave `cgroup` de la misma pieza: `cpu_weight` 20, `memory_high` `"70%"`,
  `io_weight` 20; `null` desactiva cada uno). `MemoryHigh` frena el trabajo antes de que la máquina se quede sin memoria;
  nunca se usa `MemoryMax`, que lo mataría.
- **Fuera del cgroup de la app y frenados por la presión:** `run` y `hold` sin `--detach` arrancan el trabajo en su
  propio scope de usuario (`heavy-job-run-<id>.scope`, con los mismos topes); si no se puede crear, o `systemd-run` no
  contesta en `scope_start_timeout_s` (30 s; se para por su pid), el trabajo corre una vez como antes. Un
  `run` cuyo lanzador muere (también por SIGKILL) se lleva su trabajo entero, hijos incluidos, y libera el hueco
  (clave `pdeathsig`, `true` por defecto; un vigilante dentro del scope, sin gastar CPU); un `hold` muere con la sesión
  que lo lanzó. Un trabajo muere con la sesión que lo lanzó, y `--detach` es la forma de que sobreviva (con
  `pdeathsig: false`, como antes: al morir el lanzador no se para nada y el trabajo sigue). Compilar apps y tests esperan, aunque no corra nada más, mientras la
  presión de memoria del usuario pasa de `admission_psi_some_max_pct` (25 %) o la app de `admission_app_scope_max_pct`
  (0: apagado); `status` dice por qué y, si la cola lleva esperando, cuántos minutos (la espera no tiene tope ni salto). `heavy-job samples` resume la muestra que el watchdog anota en cada pasada, y
  `heavy-job oom-avoid` (apagado por defecto, `oom_avoid`) pide a systemd-oomd que respete la app mientras corre un
  trabajo en su scope: pone la propiedad `ManagedOOMPreference` y escribe el atributo `user.oomd_avoid` del cgroup (la
  propiedad sola no lo crea), lo lee de vuelta y solo dice «aplicado» si está; `oom-avoid status` dice por unidad si es
  efectivo y por qué, y que lo comprobado es el atributo y su dueño, no que oomd lo respete bajo presión.
- **Presión de E/S y disco libre (apagadas por defecto):** `admission_io_full_max_pct` (PSI `full` avg60 de
  `/proc/pressure/io`), `admission_disk_min_free_gib` y `admission_disk_min_free_pct` (espacio libre de la carpeta del
  trabajo y de `$HOME`) hacen esperar a compilar y tests, al carril corto y, en el resto, a las instalaciones (decide el
  comando, no `--kind`); el disco vale para todos. La espera por E/S tiene salida de emergencia a los
  `admission_io_escape_after_min` (20) si no corre ningún `run` que esa regla frene, con una línea en stderr y
  `io_escape` en el registro; la del disco tiene tope: a los `admission_disk_max_wait_min` (30) sale con 75 y no deja
  turno. Sin lectura no se bloquea (`status` dice «sin lectura»). `heavy-job samples` y `heavy-job report` (`waits`,
  `io_escapes`, `disk_timeouts`) dan los datos para calibrar los límites.
- **CPU saturada (apagada por defecto):** con `admission_cpu_some_max_pct` (PSI `some` avg60 de `/proc/pressure/cpu`),
  compilar y tests esperan mientras la CPU pasa del límite. A los `admission_cpu_escape_after_min` (20) entra uno si
  los trabajos en marcha usan entre todos menos del `admission_cpu_escape_jobs_max_pct` (25 %) de la máquina: entonces la
  carga no es suya y esperarlos no la baja (`cpu_escape` en el registro; 0: solo si no corre ninguno). El que no se puede
  medir cuenta como ocupado. El carril corto y el resto no esperan por ella,
  salvo phpstan y psalm; los ligeros de detrás los adelantan. Las dos salidas de emergencia son para quien
  espera en la cola: un intento con `--no-wait` no entra por ellas.
- **Un solo escaneo para todos:** los que esperan comparten el escaneo de procesos durante `scan_share_s` (15 s; 0:
  apagado); el que va a empezar siempre vuelve a mirar.
- **Ningún proceso sobrevive a su trabajo:** todo proceso de un trabajo lleva su marca (`HEAVY_JOB_ID`) y, al terminar
  o al pararlo (`run`, también `--detach`), `heavy-job` para los que queden vivos. Cuentan también los que pierden la
  marca (un navegador de Playwright arranca con su propio entorno): los que cuelgan del trabajo y, con `--detach`, los
  de su unidad de systemd. Un daemon que un build deja «para el siguiente» muere con él.
- `heavy-job status` dice quién ocupa cada hueco, la cola, qué regla frena al primero (con su medida y su límite),
  cuántos hilos usa y pide cada trabajo que cuenta cuando no hay sitio para él, la memoria y los HUÉRFANOS: workers de
  un runner muerto y procesos de un trabajo ya terminado, con el `kill <PID>` que los para. Un huérfano que gasta
  memoria o CPU ocupa hueco hasta que se para. Quien mata un runner comprueba con `heavy-job scan` que no deja nada suyo
  vivo.
- **Antes de un paso local que necesita memoria:** `heavy-job memory --need <% de la RAM>`; con WAIT, el procedimiento
  de espera y auditoría de `heavy-job memory --help` (encargo: `--brief --need <%>`).
- **Tests en la nube:** en un proyecto con `.claude/cloud-tests.json`, las suites que declara se piden con
  `~/.claude/scripts/cloud-tests request --suite <suite>` y se esperan con `cloud-tests wait <run>` en segundo plano.
  Las dos cosas son ligeras: `request` no se envuelve con `heavy-job`, tampoco cuando la suite acaba corriendo aquí.
- **Si la nube la dejaría en cola y aquí hay hueco, la suite empieza aquí en el momento.** La nube corre hasta
  `runners_max` (3) suites de cada proyecto a la vez, cada una en su sesión. Con `here` en la receta (la orden local de la
  suite; en `affected`, `true`), la misma petición mira esta máquina: si `heavy-job` la admite ya, contesta `HERE` y corre
  en tu checkout; si no, `QUEUED` con el motivo (`not_here=…`), y cada minuto se vuelven a mirar los dos sitios. Nadie
  elige el sitio a mano ni lanza una copia local: se pide y se espera igual.
  - Mientras corre aquí no se toca ese checkout: si se escribe en un fichero de su código, no hay resultado y la suite vuelve a
    la cola de la nube.
  - Un rojo de aquí se mira como cualquier otro, pero no se reutiliza: la siguiente petición va a la nube. Lo que exige un
    resultado de la nube (compilar una app, publicar) lo pide con `request --cloud`.
  - Una petición que lleva `outdated_after_min` (30) en cola, sin nadie que la espere y con un commit que ya no es el de
    ninguna rama, caduca (`EXPIRED … reason=outdated`): no se corre en local, se pide la del commit de ahora.
  - Una suite del proyecto sin `here` que podría correr aquí es trabajo pendiente de su receta: `cloud-tests check` las lista.
    Lo decide cada máquina con la clave `here` de la pieza `cloud-tests` (`auto`: solo donde caben dos trabajos a la vez).
- **Solo los tests afectados (2026-12-11, «solo hay que correr las que estén afectadas por el cambio, no todas»):**
  si la receta declara `affected`, la comprobación normal de un cambio es `cloud-tests request --affected` (lo que se
  correrá lo dice antes `cloud-tests affected`). Un verde de esos tests no vale como verde de la suite completa. La
  completa corre sola cuando el selector la pide (`FULL_NEEDED`: infraestructura compartida o un fichero sin tests
  asignados), en la rama o el modo que la receta o la supervisora declaran (`full_allowed_on`, publicar primero) o con un
  motivo escrito: `--suite full --why "<motivo>"`; sin él se redirige a los afectados (`REDIRECTED`). En local,
  `heavy-job` la rechaza con 79 sobre un cambio acotado salvo `CLOUD_TESTS_FULL_WHY='<motivo>' heavy-job run …`, y un
  79 no se reintenta igual: se piden los afectados o se escribe el motivo. Se vuelve a `heavy-job` si contesta `LOCAL`,
  `LAUNCH_FAILED`, `EXPIRED` (menos `outdated`) o `MISMATCH`, y el resultado local se anota con `record-local`. `QUEUED` es
  esperar turno (ya se ha mirado si cabía aquí), y `PREFLIGHT_FAILED` (6) se arregla y se vuelve a pedir, nunca en local.
  Mientras la misma suite corre o espera turno en `cloud-tests` para el mismo código, o si ya pasó en verde, `heavy-job` no la lanza (sale con 76): un
  76 no se reintenta, se espera ese run.
- **Un run en verde de la nube es la evidencia:** para el mismo commit se cita (`cloud-tests result <run>`, y por test
  `result <run> --tests --grep <patrón>`) en lugar de repetir la suite en local. Ningún encargo prohíbe `cloud-tests` a
  una sesión o a un subagente.
- **Los workflows de GitHub se lanzan solo con `~/.claude/scripts/actions-launch`** (con la pieza `actions-launch` encendida): comprueba antes el commit en esta máquina
  (`--check '<orden>'`, o la que declare el proyecto) o acepta un run de la nube en verde (`--cloud-run <run>`), y para los
  reintentos; tras tres fallos seguidos solo lo intenta la supervisora del proyecto. `~/.claude/hooks/actions-launch-gate` deniega lo demás (`gh workflow run`, `gh run rerun`, la API), también
  dentro de un guion: el guion de un proyecto que lance llama al lanzador. Uso: `actions-launch --help`.
- Lo impone `~/.claude/hooks/heavy-job-gate`, que mira lo que se escribe con `Bash`, con `Monitor` y con la herramienta de
  terminal de la app. No se esquiva: ni mencionar `heavy-job` sin usarlo, ni esconder el comando
  en un script. Se suma a los candados de cada proyecto.
