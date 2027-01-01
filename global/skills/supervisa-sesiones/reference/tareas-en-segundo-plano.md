# supervisa-sesiones: tareas en segundo plano

> Referencia del núcleo (`../SKILL.md`). Se lee ante la primera `TASKREVIEW`, `REVIEWLATE` o `TASKOVERDUE`; qué hacer con cada
> señal está en la tabla de `vigilancia.md`. `$L` es `~/.claude/scripts/supervisor-lock`.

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
  niega sin avance nuevo, repitiéndose, sin proceso o pasados los 120 min; los otros veredictos se anotan y la revisión
  sigue pendiente. `--expect-min <min en total>` da más tiempo a lo que avanza (lo que no se puede medir o un segundo plazo
  de servicio, solo quien supervisa), y nunca más allá de los 120 min, o 240 de un servicio: desde ahí, hora firmada.
  `--exit park` aparca lo que espera en cola, una vez y mientras haya otro trabajo de verdad. Lo cortado se cierra con `--exit replaced --by <id>` o `--exit not-needed --reason …`.
- **Desde su límite**, `correcto` lleva además `--produced "<qué ha producido desde la revisión
  anterior>" --time-in "<en qué se le va el tiempo y a quién espera>" --until HH:MM` (30 min como mucho; en una cola que avanza
  vale `--position N`; a un servicio le basta la hora). Esa hora es su límite desde entonces. Es una pregunta, no una
  acusación: lo sano contesta y sigue. Leer o escribir líneas no es producto: lo es un commit, una tarea hecha, un test que
  ahora pasa o lo que se pidió.
- **Pasado su máximo, una hora firmada, y con tope.** `$L review --task <id> --decide justified --until HH:MM --reason "…"`, de
  quien supervisa. Entre todas las firmas suman 4 h (24 h un servicio o un proceso suelto): acaba a las 6 h, o a las 28. Lo
  que ya estaba en marcha cuando llegó este control las cuenta desde su primera mirada, no desde que empezó.
  Sale con su motivo en el informe periódico; hasta esa hora, mientras su sesión conteste, no se te repite. Nadie firma lo
  suyo, tú tampoco: lo paras, lo relevas o un ayudante que no lo lanzó lo mira y firma él mismo esa orden. Lo relevado o
  parado que sigue a los 15 min se vuelve a decir. Lo que nadie decide en 60 min se le avisa al desarrollador, una sola
  vez por trabajo, y el aviso se retira cuando se decide o acaba.
- **El reloj de un ayudante es el de su último encargo:** el mensaje que le escribió quien lo lanzó después
  de haber acabado. Uno enviado mientras trabaja, o un aviso de sus propias órdenes, no lo reinicia. Lo que lleva abierto
  es un dato, no un fallo.
- **Al gastarlo se corta; no se pregunta.** Ese mismo turno: se guarda lo hecho (commits, lista de lo que falta y el error
  exacto), se para, y lo que queda se parte o se da a otro nuevo. Relanzar lo mismo no da más tiempo. Una hora después, al
  desarrollador le llega un solo aviso de que la supervisión ha fallado. Un merge, un rebase o un despliegue en curso no se corta. Si
  la línea dice que la orden solo lo **menciona**, mira si hay uno en marcha; si no lo hay, se corta.
  Solo un mensaje suyo posterior, que hable de ese trabajo, lo alarga, y una vez, para uno solo: `--order <id del mensaje>`.
- **Primero registra, después habla.** Hasta que `$L limits-check` pasa, lo que pasa de 30 min sin dar señales solo se anota, y
  rigen `TASKREVIEW` y `REVIEWLATE` como siempre. Lo cierto y la cuenta de lo que tarda se dicen desde el primer día.
- **Antes de parar nada:** que no sea un límite de uso, un diálogo, una herramienta larga, un merge o un despliegue en
  curso, y se guarda lo que solo exista en la tarea.
- **Cuándo se dice.** Una revisión vence a los `task_review_min` (15 min) de pedirse o de una aprobación con avance, a los
  `task_recheck_min` (5 min) de una sin avance, y en el acto al pasar su límite; un test en ejecución o un servicio
  declarado, solo al pasar su límite o si se repiten. `TASKOVERDUE` se repite cada `task_review_min` (una cola que avanza, una
  vez y otra desde los 120 min), y un proceso suelto, una vez por hora dada, también si su sesión ya no existe.
- **Cómo llega.** El hook `task-review` deja un vigilante que no gasta plan y despierta a la sesión. El fin de turno se
  retiene, dos veces como mucho, con una revisión pendiente, un caso abierto o tareas vivas sin vigilante. A ti te llega
  por tu `wait`, como `TASKREVIEW`.
- `$L review` sin más lista las tareas vivas, sus datos y los casos abiertos. Una sesión que lleva el desarrollador se
  avisa a sí misma y no se te reporta. `task_review_min: 0`, una pausa del proyecto y un episodio de reserva lo callan sin
  mover ningún reloj.

## Lo que tarda se justifica o se corta

Cada cometido, ayudante y comprobación tiene presupuesto (minutos, tokens, nivel) según tamaño y daño; `$L mission budget <id>`
lo muestra. Lo audita quien no lo gasta. Pasarlo (`BUDGET …`) se contesta con cuatro datos:
**si el objetivo lo necesita** (`--needed`), **si ya está hecho en otro sitio** (`--elsewhere`), **si hay una vía más barata**
(`--cheaper`) y **qué se pierde si se para** (`--if-stopped`). `$L mission budget <id> --decide` cierra con una salida:

- `cut`: se recorta y vuelve a contar con lo que queda (`--drops`, `--minutes`).
- `replace`: otro lo lleva, sin orden previa.
- `enough`: el final está probado; lo que queda es una nota (`--noted`).
- `justified`: una vez, con un dato que exista (`--datum commit:|file:|cloud:|job:`); sin avanzar, o con vía más barata, no vale.

**Basta** cuando se cumple el final: otra revisión o un caso raro son nota. **Nunca se recorta** la copia previa, la prueba de
lo tocado ni, con daño alto, la suite completa. Lo que llevas lo bajas con `--lower --why`; subirlo es de la raíz (`--raise`).
**Producto** es un commit, una tarea marcada o una prueba que ya pasa; un mensaje o «casi está» no.
