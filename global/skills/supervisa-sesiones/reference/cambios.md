# supervisa-sesiones: cambios que piden un paso al recargar

> Referencia del núcleo (`../SKILL.md`). Se lee al recargar la skill tras un `SKILL_CHANGED`, desde la última entrada
> que ya aplicaste.

El núcleo no lleva pasos de «al recargar», porque cada párrafo de más lo acerca al tamaño que la app conserva tras
compactar. Si un cambio de la skill pide que una supervisora en marcha haga algo una sola vez (rearmar el vigilante,
repasar sus aparcados), el paso se escribe aquí, la entrada más reciente arriba:

```markdown
## <versión o fecha del cambio>: <título corto>

1. <qué leer de nuevo y dónde>
2. <qué hacer una vez, con su comando>
```

Al recargar, se aplican las entradas desde la última anotada en tu historial y se anota hasta dónde llegaste.

## 2027-01-01: el trabajo en segundo plano tiene un límite y da cuenta de sí

1. Relee en `vigilancia.md` las filas `TASKREVIEW`, `REVIEWLATE` y `TASKOVERDUE` y «Revisión de tareas en segundo plano».
   Motivo: registrar una revisión bastaba para que algo atascado siguiera horas sin que lo supieras. Ahora el reloj es del
   trabajo; desde su límite (30 min) quien lo lanzó dice qué ha producido, en qué se le va el tiempo y a qué hora acaba; y a ti
   te llega cuando no lo dice, cuando su hora pasa o cuando pasa de 120 min, hasta que decidas con `--decide`.
2. Rearma el vigilante: el que tienes armado no trae `TASKOVERDUE`.
3. Una vez ahora: `supervisor-lock review` con tus propias tareas y registra las que salgan `DUE`.

## 2027-01-01: una suite que la nube dejaría en cola empieza en esta máquina si hay hueco

Motivo: la nube corría una suite de cada proyecto a la vez, y las peticiones esperaban allí una hora o más con huecos libres
aquí, porque nadie miraba esta máquina al pedirlas. Ahora la nube corre hasta tres de cada proyecto a la vez, y lo que no cabe
allí empieza aquí si hay hueco.

1. Lee «Si la nube la dejaría en cola» en `trabajos-pesados.md` y la lista de `piezas-opcionales.md`.
2. Una vez, en tu proyecto: `cloud-tests check`. A cada suite de `without=` que pueda correr en la máquina del desarrollador
   le encargas su `here` en `.claude/cloud-tests.json` (una orden que la receta ya declare en `local_commands`; en `affected`,
   `true`), con el flujo normal del proyecto. Sin esa línea nada cambia para él. Antes, `cloud-tests --help` tiene que nombrar
   `affected.here` en cada máquina que use esa receta: una versión anterior da por mala la sección `affected` entera.
3. Lo que ya estaba en cola es de un commit sin esa línea y sigue como se pidió. Si bloquea algo, se pide de nuevo desde el
   commit que ya la lleva.
4. Un `EXPIRED … reason=outdated` no es un fallo ni pide una copia local: nadie la esperaba y ninguna rama tiene ya su commit. Se
   pide la del commit de ahora si hace falta.
5. Borra de tu registro y de tus encargos «esperar a la cola de la nube» como motivo para tener una sesión parada: desde ahora
   lo dice `not_here=…`.

## 2027-01-01: mirar el plan de reanimación sin gastarlo, y la sesión de preguntas con el hilo largo

Motivo: una supervisora que solo miraba `$L revive` gastaba el intento de la tarea que iba a enviar, y una sesión de preguntas
con el hilo largo no podía recibir el aviso de lo que tenía que preguntar.

1. Lee en `f5-decisiones.md` los dos puntos nuevos de «Reanudaciones caras: el lote de un proyecto».
2. Desde este tick miras con `$L revive --look`, nunca con `$L revive` a secas.
3. Si tu latido muestra `ASKDUE` por el hilo largo de la sesión de preguntas, abre la nueva en este tick.

## 2026-12-30: cada sesión de trabajo es de apoyo o de feature, y una feature pasa por sus tres pasos

Motivo: una feature contada con palabras se implementaba sin spec, sin revisión y sin nadie que lo viera. Ahora un hook lo
retiene en la sesión que la hace, y a ti te toca dar el papel y mirarlo.

1. Lee «Tu papel: apoyo o feature» en `sesion-supervisada.md`, el encargo con su línea en `f6-f9.md` y «El papel de cada
   sesión» en `vigilancia.md`.
2. `$L sessions`: a cada sesión abierta con trabajo sin terminar le mandas un solo mensaje, que lleva en una línea entera
   `[rol de la sesión] feature <cambio o nueva>: <objetivo>` o `[rol de la sesión] apoyo: <motivo>`, y le pide que lea otra
   vez `sesion-supervisada.md`. No le das trabajo nuevo con él. En un proyecto en pausa no escribes a nadie ni lo reanudas:
   lo apuntas en el registro y lo haces cuando él lo reanude.
3. Una feature que ya estaba a medias sin `prepara-tarea` o `repasa-spec` los hace ahora sobre lo que ya tiene escrito; no
   se tira nada.
4. Desde este tick: todo encargo lleva la línea, miras `rol=` y `faltan=` en cada ronda, y `$L steps --session <id>` sale
   con 0 antes de integrar o archivar una feature.

## 2026-12-29: una sola definición de desatendido, y ningún diálogo sin decir qué sigue en marcha

Motivo: una pregunta que no bloqueaba nada paró una spec entera, porque la sesión abrió el diálogo sin lanzar antes lo demás.

1. Vuelve a leer `~/.claude/rules/desatencion-sin-preguntas.md`: es la única que dice cuándo se le interrumpe.
2. Repasa lo aparcado y lo que tus sesiones tengan parado por una pregunta: si solo una parte la necesita, el resto se
   lanza en este tick.
3. Un diálogo tuyo o de una hija lleva la línea «Mientras tanto: …»; el control de preguntas deniega el que no la lleve. La
   sesión de preguntas no la necesita.
4. Una sesión parada en un permiso o en un control, o a la que se le negó algo, no se sube de modo: se apunta y se sigue.
5. El reintento de un mensaje a otro proyecto necesita que él elija la opción «Sí, enviar a <nombre>», tal como la escribe la
   negativa. Ninguna otra respuesta lo deja pasar, y cada diálogo abre un solo envío.
6. Un dato legal, fiscal, de identidad o de contacto que falte queda como hueco visible, nunca con un valor provisional.

## 2026-12-26: en un equipo de poco rendimiento no hay sesión de cierre ni de informes, salvo que él las pida

Motivo: cada una es otro proceso vivo que casi siempre espera, y en un equipo justo de memoria cuesta más de lo que ahorra.

1. Lee «La sesión de cierre» en `f4b-cierre-de-sesiones.md` y «¿Se usa aquí?» en `informes.md`, y ejecuta `$L closer` y
   `$L reports-session`. La que salga `ON` sigue como estaba.
2. Con `CLOSER OFF` y sin sesión de cierre registrada: F4b es tuyo desde este tick (`$L closable`), y borras del registro
   lo que diga que falta o que hay que abrirla.
3. Con `CLOSER OFF` y una registrada (lo dice `$L closer`, en `session=`):
   - le escribes una línea: que termine la sesión que esté cerrando, que no empiece otra, que no rearme su vigilante y que
     te diga qué queda a medias. Si no tiene proceso, no la despiertas: compruebas tú en disco lo que dejó;
   - cuando conteste o esté quieta, `$L beat --session <id> --closer none`. El vigilante que tuviera armado de antes sale
     solo en su siguiente vuelta;
   - la archivas como a una auxiliar tuya. Si la abrió el desarrollador, se lo dices en una línea y decide él.
4. Con `REPORTS OFF` y una registrada (`session=`): `$L beat --session <id> --reports none` y la archivas, sin preguntar y
   sin escribirle nada. Si no hay ninguna registrada, o ya está archivada, basta con el `--reports none`. El informe sigue
   saliendo a sus horas y lo enseñas tú cuando el hook de fin de turno te lo pida.
5. Rearma tu vigilante sin el `--exclude` de esas sesiones.
6. No las actives por tu cuenta ni se lo propongas. Si él escribe en tu sesión «activa la sesión de cierre» o «activa la
   sesión de informes», en ese turno: `$L closer on --session <id> --order "<sus palabras>"` (o `$L reports-session on …`),
   y la abres.

## 2026-12-25: todas las sesiones del proyecto cargan la skill de supervisión

1. Lee `sesion-supervisada.md`. Con una supervisora en el proyecto, cada sesión suya carga las skills de su papel: las de
   trabajo, `supervisa-sesiones` y `multiagente`; las de preguntas, cierre e informes, solo `supervisa-sesiones`. Motivo:
   una sesión hija no sabía que tenía supervisora, porque nada se lo decía ni la obligaba. Una carga de
   `supervisa-sesiones` anterior a `sesion-supervisada.md` no cuenta: esa sesión la vuelve a cargar.
2. Una vez ahora: `$L sessions`, y un mensaje corto a cada fila viva con `SINSKILL` para que las cargue. A las dormidas no
   se las despierta por esto: va en su siguiente mensaje. El hook `supervised-skills-gate` se lo exige también solo, así
   que un mensaje sin contestar no se repite.
3. Todo encargo nuevo empieza por la frase de `f6-f9.md`, «El encargo empieza así».
4. En cada ronda, una fila con `SINSKILL` se corrige antes del siguiente turno de escritura de esa sesión.

## 2026-12-23: al reabrir la app, la pregunta de reanudación llega sola

1. Solo con la pieza `resume-approval` encendida. Relee en `f5-decisiones.md` «Reanudaciones caras: el lote de un
   proyecto». Motivo: tras cerrarse la app, las supervisoras esperaban una aprobación que nadie llegaba a preguntar,
   porque el aviso lo tenía que entregar la propia supervisora parada.
2. Ya no envías tú el texto `[reanudación]` de una línea `RESUME-WAKE` ni ejecutas `resume-approval wake --done`: lo
   entrega la tarea `reanimar-supervisoras`. Si lo envías también tú, la pregunta sale dos veces. Esto sustituye al punto 2
   de la entrada del 2026-12-21 sobre reanudar una sesión parada cara.

## 2026-12-22: cada sesión revisa a los 15 min las tareas en segundo plano que lanza

1. Lee en `vigilancia.md` «Revisión de tareas en segundo plano», las filas `TASKREVIEW`, `REVIEWLATE` y `WAITLOOP` y, en
   «Parte», qué se mira antes de escribir que algo sigue en marcha. Motivo: las señales medían silencio, y un ayudante de
   una sesión hija que encadena esperas cortas nunca calla; y nadie estaba obligado a preguntarle.
2. Rearma el vigilante: el que tienes armado no trae las señales nuevas.
3. Una vez ahora: `supervisor-lock review` con tus propias tareas, y registra las que salgan `DUE`. Las sesiones hijas
   reciben su aviso solas; añade a tus encargos la frase de F4, punto 1.
4. `heavy-job-gate` deniega ya un `timeout` puesto por fuera de `heavy-job run`, también a través de un script, porque su
   tiempo cuenta la cola. El límite va dentro (`heavy-job run … -- timeout <s> <orden>`), en `--max-wait` o en
   `heavy-job wait <id> --timeout <s>`: escríbelo así en los encargos.

## 2026-12-22: no te vacías mientras él tenga algo tuyo por ver

1. Solo con `recycle.enabled` activa. Relee en `f4b-cierre-de-sesiones.md` el párrafo «Tú tampoco te vacías sobre lo que él
   no ha visto». Motivo: un reciclaje podía borrar tu conversación antes de que el desarrollador leyera lo que hiciste.
   Ahora `recycle` y el hook de `clear_session` te retienen con `B14` (entregas por enseñar) o `B15` (texto sin ver).
2. Rearma tu vigilante una vez: el que tienes arrancó con el código anterior y te propondría reciclarte sin mirar esto.

## 2026-12-21: el asesor se retira; el modelo sigue eligiéndose por la tarea

1. Claude Code retira la herramienta `advisor` (se apaga el 5 de enero). Deja de consultarla: una decisión compleja se
   resuelve con lo documentado y, si eso no la zanja, con el panel de decisión; una spec o un encargo que pedían un modelo
   más capaz van a un `Agent` con `model: "opus"` y su `[opus: <motivo>]`, y con `austerity` encendida van a Sonnet solo.
   La tabla de modelos por rol y `agent-model-gate` no cambian.
2. No hay paso manual: no rearmes el vigilante ni ejecutes nada más que `--skill-seen`.

## 2026-12-21: reanudar una sesión parada cara espera el visto bueno del desarrollador (apagado por defecto)

1. Relee en `f5-decisiones.md` la sección «Reanudaciones caras: el lote de un proyecto» y en `piezas-opcionales.md` la
   fila «Aprobación de reanudaciones caras». Motivo: despertar de golpe muchas sesiones paradas gastó una parte grande del
   límite de uso de una cuenta; ahora lo que cuesta mucho espera su aprobación y lo barato sale solo.
2. Solo con la pieza `resume-approval` encendida: no despiertes a mano una sesión parada que espere ni busques
   otro camino: la pregunta la entrega la tarea `reanimar-supervisoras`. Con la
   pieza apagada, nada cambia.

## 2026-12-21: arrancar un stack de contenedores y saber por qué murió la app

1. Relee en `piezas-opcionales.md` las filas «Arranque de contenedores con admisión» y «Scopes por sesión». Motivo: con
   `stack_admission` en la pieza `heavy-job`, un encargo que arranque contenedores (`ddev start`, `docker compose up`,
   `docker run` sin `--rm`) los lanza con `heavy-job run --kind stack -- <comando>`; el hook rechaza la forma sin
   envolver y dice cómo. Con la opción apagada, nada cambia.
2. Si la app se cerró por falta de memoria, `app-relaunch` lo anota (el texto de reanimación, el aviso de supervisora
   muerta y el informe de estado lo dicen con palabras llanas). No lo cuentes como un fallo de la sesión ni preguntes por
   ello al desarrollador; las sesiones vuelven poco a poco por el presupuesto de despertares.

## 2026-12-20: los despertares en frío piden turno al presupuesto de la máquina (apagado por defecto)

1. Relee en `modo-reserva.md` y `vigilancia.md` lo de `wake-next` y `piezas-opcionales.md` (fila «Presupuesto de
   despertares en frío»). Motivo: despertar a decenas de sesiones a la vez (cambio de cuenta, fin de un episodio de
   reserva, reanimación, Remote Control) disparó la presión de memoria y `systemd-oomd` mató la app dos veces.
2. Con `wake_budget.enabled` en la pieza `heavy-job`, tus mensajes a una sesión sin proceso necesitan una concesión
   reciente: si el hook rechaza el envío con «no tiene proceso vivo», pide el turno con
   `heavy-job wake-admit --source manual --target <id>` y repite el envío; no preguntes al desarrollador por ello.
   La reanudación tras un cambio de cuenta se reparte con `account-switch mine` (sigue pidiendo la reclamación; se
   renueva mientras haya filas aplazadas «memoria»). Con la opción apagada, nada cambia.

## 2026-12-20: al acabar un episodio de reserva, las sesiones retenidas se despiertan de una en una

1. Relee en `modo-reserva.md` «Salir», paso 3, y la fila `FALLBACK_END` de `vigilancia.md`. Motivo: despertar de golpe a
   todas las sesiones que retuvo la puerta de prompts arranca decenas de procesos a la vez y la presión de memoria mató la
   app dos veces.
2. Desde ahora, en vez de enviar a todas las de `held`, ejecuta `$L wake-next --project <dir> --wait 90` y repite hasta
   `NONE`: `SEND` te da la sesión y el texto, `WAIT` te dice que el presupuesto de arranques en frío de la máquina no deja
   otra todavía. Con el presupuesto apagado, el comando las da una tras otra.
3. Tu vigilante también pregunta al presupuesto antes de devolverte `FALLBACK_END`: si hay `WAIT` sigue armado y la señal
   llega algo más tarde. No hace falta rearmarlo.

## 2026-12-18: nada se cierra mientras quede algo sin enseñar al desarrollador

1. Relee en `f4b-cierre-de-sesiones.md` «Entregas por enseñar» y la fila `HOLD-UNSHOWN` de `vigilancia.md`. Motivo (orden
   del desarrollador del 2026-12-18, por segunda vez en medio día): se archivaron sesiones con entregas que él había
   pedido ver y que nadie le enseñó.
2. Ejecuta `$L unshown`. Si lista algo, enséñalo (`SendUserFile` y su Chrome, como pide `resultados-a-la-vista`) o exímelo
   con `--waive --why` si no es para él. Hasta entonces `closable` sale vacío, el vigilante manda `HOLD-UNSHOWN` y la app
   deniega `archive_session` y `clear_session` de otras sesiones del proyecto.
3. Rearma tu vigilante: la señal nueva sale de `wait --owner`.
4. Para que la app aplique el hook nuevo (el emparejamiento del hook de fin de turno ahora incluye archivar y vaciar
   sesiones), el desarrollador ejecuta `./install.sh install` del toolkit una vez; sin eso rigen la señal, `closable` y el
   bloqueo de fin de turno, pero no la denegación de la app.

## 2026-12-14: `SKILL_CHANGED` solo por texto; cambios de scripts solo rearmar (`WATCHER_REARM`)

1. Lee en `vigilancia.md` la fila `WATCHER_REARM` y la línea sobre esperar la renovación de cuota sin temporizadores propios: si solo cambian `supervisor-lock` o sus librerías no recargues la skill ni ejecutes `--skill-seen`, solo rearma el vigilante en una llamada (en proyectos en pausa el aviso de recarga sigue igual que antes).

## 2026-12-14: el bloqueo «no trabaja nadie» no se repite con el mismo estado

1. Con los mismos changes abiertos y el mismo número de tareas abiertas por change, el bloqueo de fin de turno «no trabaja nadie» salta como mucho una vez cada 30 min; cualquier cambio de ese estado, o pasados los 30 min, vuelve a bloquear. Sin paso manual.

## 2026-12-13 (2): un proyecto puede declarar `stay_on_plan` en su override

1. Un proyecto que deba seguir en el plan durante un episodio de reserva puede declararlo en su propio repositorio (`.claude/toolkit-override/fallback-mode.json`, `{"stay_on_plan": true}`, clase *concede*, solo con aprobación del dueño mediante `project-override approve`); ver `modo-reserva.md` y `override-de-proyecto.md`. Esta entrada no lleva ningún paso manual.

## 2026-12-13: las sesiones de informes antiguas se archivan siempre

1. Relee en `informes.md` «Cuando la sesión de informes se llena» y la fila `REPORTARCHIVE` de `vigilancia.md`.
2. Archiva ahora con `archive_session` las sesiones de `reports_previous` de tu supervisión que sigan sin archivar (si la
   app dice «still has live work», antes `set_remote_control` en `false` y repite una vez).
3. Cierra con `ask-queue close <id> --note "archivada al abrirse la sesión de informes nueva"` las preguntas pendientes con clave
   `reports-previous:` (las lista `~/.claude/scripts/ask-queue list`). Esa pregunta ya no se hace.

## 2026-12-11 (4): tras un cambio de cuenta, la barra lateral la aplicas tú

1. El aviso «[cambio de cuenta]» que rearma tu vigilante trae una frase más: ejecuta `account-switch sidebar-plan
   --claim` y, si devuelve algo, aplícalo con las herramientas de la barra lateral y cierra con `--applied`.

## 2026-12-11 (3): solo los tests afectados, la suite completa con motivo

1. Relee en `piezas-opcionales.md` el párrafo del corredor de pruebas en la nube y, en la regla global
   `trabajos-pesados.md`, el punto «Solo los tests afectados».
2. En los encargos que vayas a dar o a repetir, cambia «la suite completa» por `cloud-tests request --affected` si la
   receta del proyecto declara `affected`. Una suite completa ya pedida o en marcha no se para.
3. Si un encargo vuelve con `REDIRECTED`, o con un 79 de `heavy-job`, no es un fallo: es el verde de los afectados lo
   que se espera. La completa solo con un motivo escrito (`--why`) o cuando el selector dice `FULL_NEEDED`.

## 2026-12-11 (2): las excepciones de workflows automáticos las aprueba el desarrollador

1. Lee en `vigilancia.md` la sección «Workflows automáticos: la declara la supervisora y la aprueba el desarrollador» y
   la fila `ACTIONS`. Esto deshace el paso de 2026-12-05 (5): `actions_auto_allowed` ya no vale en cuanto la escribes;
   cada entrada nueva o cambiada solo vale cuando él la aprueba. Las que ya tenías declaradas siguen valiendo.
2. Una vez ahora: `$L workflows`. Si sale alguna línea `PENDING`, deja ese workflow manual (pasos 1 a 4 de la fila
   `ACTIONS`) y sigue con lo demás. No la registres tú en `ask-queue`: la detección lo hace una vez por entrada, con
   «No aprobarla» por defecto, para su tanda final.

## 2026-12-11: el reciclado cuenta cada compactación en su hora real

1. Si el reciclado de sesiones (`recycle` de la pieza de supervisión) estaba encendido al instalar este cambio, para el
   vigilante que tengas armado (por el identificador de su proceso) y rearma uno nuevo
   (`supervisor-lock wait --owner <id>`). El viejo cuenta las compactaciones con el lector anterior y puede volver a
   anunciar un episodio que ya se atendió.
2. Si estaba apagado, no hagas nada: un vigilante armado con el reciclado apagado sigue apagado, y uno armado después ya
   corre con el código nuevo.

## 2026-12-10 (4): modo reserva con señales por ejecución

1. Lee `modo-reserva.md` entero y las filas `FALLBACK`, `FALLBACK_RUN` y `FALLBACK_END` de `vigilancia.md`. El
   proveedor de reserva ya no tiene nombre en la skill: se lee de la configuración del módulo, igual que sus umbrales.
   Durante un episodio, cada ejecución terminada te despierta con su propia señal.
2. Una sola vez: para el vigilante que tengas armado (por el identificador de su proceso) y rearma uno nuevo
   (`supervisor-lock wait --owner <id>`), para que corra con el código que emite esas señales.
3. No hagas nada más en este turno.

**Proyecto en pausa:** solo recargas. Lee lo de arriba, marca la skill como leída
(`supervisor-lock beat --session <id> --skill-seen`) y rearma tu vigilante. No reanudas el trabajo, no abres ni
escribes a ninguna sesión y no tocas las rutinas.

## 2026-12-10 (3): `beat --skill-seen` ya no se rechaza por una compactación

1. Si tras invocar la skill la app compactó la conversación y el `beat --skill-seen` salió con `SKILL SEEN REFUSED`,
   la causa era el lector de la transcripción (cortaba en el resumen de la compactación, que lleva una hora antigua) y no
   un fallo tuyo. Con este cambio la carga se ve; el rechazo por una carga anterior al último cambio, de otra skill o con
   error sigue igual. Lo mismo vale para los escaneos de presencia del desarrollador y para el «sí» previo que mira
   `cross-project-message-gate` con `prior_approval_min`: una compactación ya no los oculta.
2. Esta entrada no lleva ningún paso manual.

## 2026-12-10 (2): el reciclaje de sesiones tras su revisión independiente

1. Lee en `vigilancia.md` las filas `RECYCLE`, `RECYCLE-EXPIRED`, `RECYCLE-ROLE` y `PICKUP-FAILED`. Con la opción
   `recycle.enabled` apagada el comportamiento es el de siempre.
2. Lo que cambió desde la entrada (1) de esta misma fecha: el aviso para reciclar tu propia sesión empieza por reescribir el registro (sin
   eso el lint rechaza el testigo); el fin de turno solo te deja terminar sin vigilante cuando ya anotaste
   `recycle --done self --result queued`; un reciclaje que no llega a hacerse se da por fallido solo a los
   `pickup_deadline_min` minutos y su causa vuelve a salir; y, cuando una sesión de preguntas o de cierre se vacía, tu
   siguiente mensaje a ella empieza por su texto de rol (`recycle --wake-text <id>`), y el fin de turno te lo exige hasta
   que se lo envías.
3. Esta entrada no lleva ningún paso manual.

## 2026-12-10 (1): reciclaje de sesiones con testigo (`recycle`, opción apagada por defecto)

1. Lee en `vigilancia.md` las filas `RECYCLE` y `PICKUP-FAILED`, en `registro-y-cierre.md` «El testigo del reciclaje» y en
   `arranque.md` el párrafo del reingreso tras un reciclaje. Nada cambia mientras `recycle.enabled` esté apagada en la pieza
   `supervision`; la enciende el dueño de la máquina, primero solo para `roles: ["questions", "closer"]`.
2. Una vez ahora, solo si la opción está activa: `$L recycle --json` y comprueba que cada sesión de tu supervisión sale con su
   contexto, el techo (`max_context_tokens`) y los tokens que le faltan. No apliques nada por esta entrada.
3. Después, `RECYCLE` te avisa cuando una sesión merece un contexto nuevo y nada lo impide, y el hook de fin de turno te lo
   exige como mucho `stop_blocks_max` veces por sesión y causa. Tras vaciarte, la tarea de reanimación te manda la orden
   de reingreso (motivo `recycled`). `$L recycle --report` mide cada reciclaje (contexto antes y después, retraso del reingreso).

## 2026-12-06 (4): Informes de estado con su propia sesión

1. Lee `informes.md` y, en `vigilancia.md`, las filas `REPORTDUE`, `REPORTLINT`, `REPORTCMD`, `REPORTUNSEEN`, `REPORTFULL`
   y `SIN SESIÓN DE INFORMES`. La máquina genera tres informes al día; tu parte es abrir su sesión en tu primer turno
   con el desarrollador y, cuando el hook de fin de turno te lo pida, mostrar el informe tú. Sin sesión de informes
   nadie te despierta para eso.
2. Una vez ahora, si `reports.enabled` está activa y el proyecto no está en pausa: `$L report --status --session <tu id>`.
   Con `NOREPORTS`: si ya existe una sesión con el título de informes (también con el prefijo «<proyecto> · »),
   regístrala con `$L beat --session <tu id> --reports <id>`. Si no existe, no la abras ahora: este aviso suele llegar
   en un turno automático y la app solo abre una sesión en un turno del desarrollador. La abrirás en el primer turno
   en que él te escriba, como dice «Abrirla y mantenerla» en `informes.md`.
3. Pasa `$L report --lint`. Si sale `REPORTLINT`, reescribe esas celdas del registro en lenguaje llano y vuelve a pasarlo.
   Si falta la tabla `## Objetivos`, créala con una fila por objetivo.

## 2026-12-06 (3): esperas muertas, colas paradas y huecos acaparados

1. Lee en `vigilancia.md` las filas `DEADWAIT`, `QUEUESTALL` y `SLOTHELD` y la columna Detector de «Plazos por defecto».
   Hasta ahora nada miraba si una espera en segundo plano de una sesión (también hija) seguía teniendo sentido, ni si
   un repositorio llevaba horas con todos los huecos mientras otros esperaban.
2. Una vez ahora: `supervisor-lock waits`. Para cada sesión con una espera muerta, `supervisor-lock waits --text <id>`,
   envía el texto con SendMessage y regístralo con `supervisor-lock waits --sent <id> --pid <pid> --delivery <resultado>`.
3. Una vez ahora, con la cola de la máquina: `heavy-job status`. Para cada trabajo tuyo en cola desde hace más de
   `queued_exit_after_min`, `supervisor-lock queue-exit --session <id> --job <pid o id> --exit <cloud|other-work|park>
   --reason «…»`; para cada trabajo tuyo que tenga todos los huecos desde hace `slot_streak_decision_min`,
   `supervisor-lock slot-decision --session <id> --job <pid o id> --decision <continue|yield|cloud|stop-own> --reason «…»`.
   Sin esos registros, `QUEUESTALL` y `SLOTHELD` repiten y el fin de turno de la sesión se bloquea.

## 2026-12-06: la tarea de reanimación ya no activa el Remote Control; lo activas tú

1. Lee en `vigilancia.md` la fila `RCOFF`. La tarea `reanimar-supervisoras` solo observa el Remote Control y lo anota:
   nunca lo activa ni marca una sesión como rechazada (en una sesión abierta por una programación la app le pediría
   permiso al desarrollador). Lo activas tú, que no necesitas diálogo. Una sesión sin proceso (un reinicio de la app), se
   anotara `on` u `off`, sale en `RCOFF` sin esperar la gracia, y sigue saliendo después de despertarla hasta que anotes
   `on`. Una sesión sin proceso solo sale si pasa la admisión
   de memoria y el cupo de despertares de la pasada (2 cada 2 minutos en toda la máquina; las de preguntas de todas las
   supervisiones primero); las demás quedan aplazadas (`deferred=memory`, `cap`, `priority` o `settle`) y no son un fallo.
   `RCOFF` sale una vez por episodio de pérdida: si recuperas la sesión (encendida y con proceso) y la pierde otra vez, vuelve
   a salir en el acto, y mientras el episodio siga abierto se repite como mucho cada `rc_resignal_min` minutos (30).
2. Una vez ahora, si `remote_control_always` está activa y el proyecto no está en pausa: ejecuta `supervisor-lock rc` y
   activa el Remote Control de tus sesiones que no estén `on`, primero las que tienen proceso. Despierta solo las que
   `RCOFF` o el hook de fin de turno te propongan. Una sesión con la marca `declined` (la ponía la tarea antes de este
   cambio) no sale en `RCOFF` ni en el hook durante 24 horas; `rc` la muestra con `declined`. Esa marca no era una
   negativa del desarrollador: actívale el Remote Control una vez a mano y anota `rc --report <id>=on`, que borra la
   marca. Si `rc` dice `wake` (no tiene proceso), despertarla también es abrir una sesión local y pasa por el mismo
   control de memoria que las demás: antes `~/.claude/scripts/heavy-job memory --need 3`; con GO la despiertas y con WAIT
   no (esperas a que haya memoria), y de una en una: hasta que la anterior no tiene proceso y Remote Control, no
   despiertas la siguiente.

## 2026-12-06: la reanimación espera a la memoria

1. La tarea de reanimación (`$L revive`) ya no despierta a nadie mientras `heavy-job memory` no da GO: verás
   `HOLD-MEMORY` en su salida, y `DEFER` si la pieza `supervision` pone `revive_max_per_pass`. No es un fallo ni pide
   nada tuyo: la siguiente pasada lo intenta otra vez sin gastar intentos. Pasados `revive_memory_hold_max_min` minutos
   (30; 0 = sin tope) retenida por memoria, se deja pasar como mucho a una supervisora cada `revive_memory_release_window_min` minutos (10; `RELEASE-MEMORY`, y `DEFER` para el resto),
   salvo que la presión supere `admission_psi_some_max_pct`; y el aviso del watchdog dice «retenida porque la memoria no
   está libre, se despertará sola»: no hay que abrir la app. Este cambio no pide ningún paso al recargar.

## 2026-12-05 (5): los workflows automáticos los decides tú, no el desarrollador

1. Lee en `vigilancia.md` la sección «Workflows automáticos: decide la supervisora» y la fila `ACTIONS`. La clave
   `actions_auto_allowed` ya no necesita la aprobación del dueño de la máquina: vale en cuanto la escribes, con un motivo
   de verdad, y una hija no puede escribirla.
2. Una vez ahora: si registraste en `ask-queue` una pregunta para aprobar un workflow automático o su override, ciérrala
   (`ask-queue close <id> --note "Lo decide la supervisora: <lo que decidiste>"`) y no la vuelvas a presentar. Decide tú
   con el criterio de esa sección si el workflow queda manual o automático, declara la entrada si procede, comprueba con
   `$L workflows` que sale `ALLOWED` con su motivo y anótalo como decisión tomada en su nombre.

## 2026-12-05 (4): Remote Control siempre activo en las sesiones de tu supervisión

1. Lee en `vigilancia.md` la fila `RCOFF`. Con `remote_control_always` activa (pieza `supervision`) y el proyecto activo,
   todas las sesiones de tu supervisión (la tuya, la de preguntas, la de cierre y las hijas que abriste) deben tener
   Remote Control. Vigilarlas es responsabilidad tuya.
2. Una vez ahora, si la opción está activa y el proyecto no está en pausa: `supervisor-lock rc`, y para cada sesión que no
   esté `on`, `set_remote_control` con `enabled` en true y `supervisor-lock rc --report <id> --state on` (o
   `--declined <id>` si la app se niega). Con una sesión sin proceso, primero despiértala con la línea exacta «[activar Remote Control] Espera sin hacer nada; solo
   hace falta un proceso activo.»: la marca evita que el turno de la sesión de preguntas se tome por una respuesta del
   desarrollador (`ANSWERED` solo sale con una respuesta suya, un mensaje o un diálogo contestado, no con cualquier turno).
3. Después, `RCOFF` te avisa de las que sigan apagadas pasados los minutos de gracia. En un proyecto en pausa no hay nada
   que activar: no se emite ni se exige.

## 2026-12-05 (3): toda supervisora recarga la skill tras cada cambio, esté en pausa o no

1. Lee en `vigilancia.md` el punto 6 de «Proyecto en pausa» y la fila del aviso «[reanimar supervisora]» por la skill. Hasta
   ahora, en un proyecto en pausa nadie te avisaba de que la skill había cambiado (tu vigilante duerme durante la pausa y
   los avisos automáticos se retienen), y una supervisora con la skill vieja vigila mal a las sesiones de su proyecto.
   Vigilarlas es responsabilidad tuya, también en pausa.
2. `supervisor-lock revive` nombra ahora con el motivo `skill` a todo cerrojo cuyo último `--skill-seen` es anterior al cambio de la
   skill (de sus referencias, de una regla global o de `supervisor-lock`) en más de `skill_reload_after_min` (15 min, pieza
   `supervision`), también los de proyectos en pausa. Se avisa una vez por versión de la skill y cerrojo. La tarea de
   reanimación lo envía como los demás motivos.
3. Si recibes ese aviso en una pausa, solo recargas: invoca la skill, aplica las entradas de este fichero y ejecuta
   `supervisor-lock beat --session <tu id> --skill-seen`. No es una reanudación: la pausa sigue, no retomas trabajo, no
   lances ni escribas a sesiones, no toques rutinas. La reanudación es decisión del desarrollador.
4. Una vez ahora, si ya estás recargando este cambio, no hagas nada más por esto.

## 2026-12-05 (2): una pausa solo la levanta el desarrollador, y una supervisora en pausa sabe qué hacer

1. Lee en `vigilancia.md` el apartado «Proyecto en pausa». `project-pause resume` ya pide `--order '<sus palabras>'` y se
   niega si el desarrollador no ha escrito hace poco en la sesión que lo ejecuta: levantar una pausa para entregar un
   aviso, o para cualquier otra cosa, ya no es posible. El texto que reciben las sesiones despertadas lleva su orden y les
   manda ejecutar antes `project-pause status`.
2. Una vez ahora, si tu proyecto está en pausa: no hagas nada por tu cuenta; rearma tu vigilante (duerme durante la
   pausa y devuelve `RESUMED`) y deja en el registro lo pendiente. Lo que el desarrollador te escriba pasa y es una
   orden: haz su primer paso en ese turno, en primer plano.

## 2026-12-05: los workflows de GitHub Actions que se lanzan solos se detectan y se corrigen

1. Lee en `vigilancia.md` la fila `ACTIONS` y en `arranque.md` (F0c) la línea de `$L workflows`. La orden del dueño es que
   GitHub Actions solo se use donde sea imprescindible (hoy, un build de iOS lanzado a mano): la puerta de calidad corre en
   local o con `cloud-tests`. Con `actions_manual_only` activa en la pieza `supervision`, tu vigilante sale con
   `ACTIONS <n> <rutas>` una vez por conjunto de workflows, `beat` imprime las líneas `AUTO` y el hook de fin de turno te
   devuelve el turno hasta 2 veces por conjunto.
2. Una vez ahora: ejecuta `$L workflows`. Para cada línea `AUTO <ruta> <disparadores>`: quita sus disparadores automáticos
   (borra el workflow o deja solo `workflow_dispatch`), corrige la documentación del proyecto que diga que la puerta corre en
   GitHub, publica con el flujo normal del proyecto, desactívalo en GitHub (`gh workflow disable <fichero>`) y sigue
   ejecutando la puerta en local o con `cloud-tests`. Uno que deba seguir siendo automático lo decides tú y lo declaras
   en `.claude/toolkit-override/supervision.json` (`actions_auto_allowed`), sin aprobación de nadie: lo corrige la
   entrada «2026-12-05 (5)». Para y vuelve a armar tu vigilante una vez, para que corra con el código nuevo.

## 2026-12-04 (2): nombres de sesión aplicados sin depender de la supervisora

1. Lee en `arranque.md` el apartado «Nombres de sesión»: ahora los aplican tres piezas (tú al abrir, el hook de fin de
   turno y la tarea programada `reanimar-supervisoras`), las hijas tienen el rol `child` y `titles` sale con 1 si un
   renombrado lleva más de 45 min pendiente.
2. Una vez ahora: ejecuta `$L titles` y aplica cada línea `RENAME <id> <rol> «actual» -> «esperado»` con
   `set_session_title` (`"self"` si el id es el tuyo), con el título exacto. Si la app se niega,
   `$L titles --declined <id>` y sigue.

## 2026-12-04: el vigilante devuelve el turno tras un corte de red (`APIERR`)

1. Lee en `vigilancia.md` las dos filas `APIERR` de la tabla de señales. Si un error de conexión con la API corta tu
   turno, tu vigilante sale solo con `APIERR self …` en cuanto la API vuelve a responder; si corta el de una sesión del
   proyecto, sale con `APIERR <id> …`, le envías el texto de `$L revive --text <id>` y después registras el envío con
   `$L revive --sent <id> --delivery <delivered|queued|error>`. Un corte de red ya no sale como `CUT … api`, y el aviso
   de cortes al terminar el turno te manda por ese mismo camino, nunca a escribirle tú.
2. Para y vuelve a armar tu vigilante una vez ahora, para que corra con el código nuevo: uno armado antes de este
   cambio no ve esos cortes.

## 2026-12-03 (3): tras un cambio de cuenta, comprobar lo que murió y no recargar la skill

1. Lee el párrafo «Tras compactar…» del núcleo: un «[cambio de cuenta]» ya no es motivo para invocar la skill otra vez.
   El mensaje dice ahora que con tu proceso murió todo lo que tenías en segundo plano; lo compruebas antes de seguir.
2. Haz esa comprobación una vez ahora, aunque no haya habido cambio de cuenta: por cada integración, prueba o encargo
   que tu registro dé por «en espera», mira que la espera exista de verdad (`~/.claude/scripts/cloud-tests status`,
   `~/.claude/scripts/heavy-job jobs`, tus tareas en segundo plano) y relanza la que falte. Una prueba en la nube sin
   nadie que la espere ya la mueve sola el vigilante del sistema (`cloud-tests sweep`), pero su resultado sigue
   siendo tuyo de recoger.
3. En tu próximo parte, nombra lo que esté pendiente de una prueba o de una integración con su estado real, también si
   estás en pausa: «en pausa» no sustituye a decir qué quedó a medias.

## 2026-12-03 (2): memoria antes de abrir varias sesiones locales

1. Lee en `piezas-opcionales.md` el párrafo de `heavy-job memory` y ejecuta `~/.claude/scripts/heavy-job memory --help`
   (módulo `heavy-jobs`): los umbrales son porcentajes de la pieza de configuración `heavy-job`, la swap no decide, y
   con WAIT se espera acotado y se lanza un solo agente de auditoría con el encargo de `--brief`.
2. Si tu registro guarda umbrales propios de memoria, swap o carga para abrir sesiones, deja de usarlos: antes de abrir
   varias sesiones locales a la vez ejecuta una vez `heavy-job memory --need <% de la RAM que usarán>`.

## 2026-12-03: `dialog_presence_min` y `prior_approval_min` aceptan `no-limit`

1. No hay nada que rehacer al recargar: las dos opciones de la pieza `supervision` siguen apagadas por defecto y un número
   de minutos vale como antes. Ahora también aceptan la palabra `no-limit` (sin plazo); cualquier otro valor es apagado.
2. Si el override pone `dialog_presence_min` en `no-limit`, una sesión en la que el desarrollador contestó un diálogo
   puede abrir más cuando los necesite, sin que el tiempo la cierre; el diálogo espera a que él vuelva. Con
   `prior_approval_min` en `no-limit`, su sí a un envío concreto no caduca y lo gasta el primer envío que lo usa.

## 2026-12-02 (5): las apps Android se compilan en el corredor de la nube; Actions solo para iOS

1. Lee de nuevo la regla `trabajos-pesados.md` (primera viñeta) y `piezas-opcionales.md`: `cloud-tests build <destino>`
   pide ahora la compilación de Android al mismo corredor de Claude en la nube que corre los tests; `build-fetch <id>`
   baja los ficheros verificados de una rama temporal del remoto y la borra.
2. Si una receta de tu proyecto declara un destino Android con `workflow` (el formato anterior), reescríbela: el destino
   lleva `suite` (una suite de la receta que compila), `platform: android` y `artifacts` (globs de los ficheros). Un
   destino que solo tenía `workflow` y no es de iOS deja de valer y `build` contesta `BUILD_RECIPE_INVALID`.
3. iOS sigue en el flujo de GitHub Actions del proyecto, con `platform: ios` y `workflow`: se lanza a mano y solo al
   publicar una versión. El flujo de iOS debe arrancar solo con `workflow_dispatch`; con otro disparador, `build`
   contesta `BUILD_WORKFLOW_NOT_MANUAL`. Los certificados de Apple los crea el desarrollador, nunca una sesión.
4. Un repositorio público necesita `allow_public: true` en el destino Android, porque los ficheros viajan por una rama
   que cualquiera puede leer.

## 2026-12-02 (4): rol de máquina (activa o en reserva)

1. Lee de nuevo la tabla de salidas de `acquire` en `arranque.md`: hay una salida nueva, `11 STANDBY`, en una máquina
   puesta en reserva (`machine-role status`). `reclaim` y `usage-role --claim` salen igual. En esa máquina no
   supervisas.
2. Una máquina activa sigue igual que antes. En una en reserva, el vigilante solo informa (no despierta, no avisa ni
   sincroniza títulos) y la reanimación no tiene a quién despertar.

## 2026-12-02 (3): auditoría de la supervisión (NOWAKE, recarga por contenido, mensajes y propagación)

1. Lee de nuevo `vigilancia.md`: hay un evento nuevo, `NOWAKE <id> <s>s`, para una sesión ociosa y callada más de
   `nowake_min` (20 min) a la que nada despertará. Mira qué espera; si eso murió, relánzalo o ciérrala.
2. `SKILL_CHANGED` ya no depende solo de la fecha de `SKILL.md` y las referencias: cambia también cuando cambia el
   CONTENIDO de una regla global, del código de `supervisor-lock` o de `supervision.json`. Confirma con
   `beat --skill-seen` como siempre; el cerrojo guarda ahora `skill_seen_hash`.
3. Una declaración de subproyectos inválida se anota en `hook-errors.log` y `supervisor-lock list` marca esos cerrojos
   como `SCOPE-LOST`: si lo ves, avisa al desarrollador en la tanda final, porque el ámbito de tus sesiones se ha
   perdido y todas parecen `main`.
4. `handoff-guard` vigila ahora todas las reglas globales (`~/.claude/rules/*.md`) y `~/.claude/CLAUDE.md` para cada
   sesión, no solo las tres de su lista, y juzga por contenido (sha256 desde que la sesión empezó): si te para al
   terminar un turno por «Cambió al menos una regla global», relee la regla que nombra antes de seguir.

## 2026-12-02 (2): las apps se compilan en la nube, no en esta máquina

1. Lee el bloque del corredor de la nube en `piezas-opcionales.md`: compilar una app (Android, iOS, lo que sea) se
   deniega en local, con `heavy-job` o sin él, y se hace con `cloud-tests build <objetivo>`.
2. Lee `.claude/cloud-tests.json` de tu proyecto. Si el
   proyecto compila apps y no tiene la sección `builds`, pide a una sesión que la añada (flujo de GitHub Actions que
   compila en depuración o sin firmar y sube el artefacto) y aparca mientras tanto cualquier paso de build local.
3. En el próximo encargo que compile una app, da el comando de la nube en vez de uno local.

## 2026-12-02: tres opciones de mensajes y diálogos, apagadas

1. No hay nada que rehacer al recargar: el cambio añade `dialog_presence_min`, `prior_approval_min` y
   `free_message_projects` a la pieza `supervision`, y las tres siguen apagadas hasta que el override de la máquina las
   active. Mientras tanto tus preguntas y tus envíos se juzgan exactamente como antes.
2. Si el override activa `dialog_presence_min`, un diálogo que el desarrollador contestó en una sesión cuenta como
   presencia durante esos minutos: allí puede preguntársele, también a la supervisora. Las otras dos las activa él
   mismo en el override; un agente no las enciende.

## 2026-12-01: subproyectos, varias supervisoras en un repositorio

1. Lee `subproyectos.md` entero: una supervisora por ámbito (`main` más los subproyectos que declare el override de la
   máquina), nunca dos en el mismo. Sin declaraciones no cambia nada y puedes seguir.
2. Ejecuta `$L project --json` y mira tu `subproject`. Si tu cerrojo es de otro ámbito del que te toca (te abrieron en
   la raíz para un subproyecto), no lo toques a mano: avisa en tu parte y sigue el reparto de la referencia.
3. Asigna a propósito cada sesión tuya cuyo ámbito por carpeta y rama no sea el tuyo:
   `$L assign --session <id> --subproject <id>`. Es deliberada y nadie la reescribe.
4. Rearma el vigilante de tu ámbito con tu id (`$L wait --owner <id> …` y `$L wait-closer --session <id> …`): el código
   nuevo reparte los avisos por ámbito y el que tenías armado puede seguir viendo el repositorio entero.
5. Si eres la `main` de un repositorio con subproyectos declarados y `$L list` no enseña cerrojo vivo para alguno,
   aplica «Supervisoras que faltan» de `subproyectos.md`: en el siguiente turno del desarrollador abres una sesión por
   cada ámbito sin supervisora, y nunca una segunda donde ya hay cerrojo vivo.

## 2026-11-29: modo reserva con Kimi al quedar un 15 % del plan

1. Lee `modo-reserva.md` entero: es la orden del desarrollador de pasar a Kimi cuando el plan se agota.
2. Desde ahora, en cada ronda y antes de lanzar un subagente o una sesión, mira `get_usage`. Con 85 % o más en la
   ventana de 5 horas o en la semanal, aplica esa página hasta que las dos lleven 10 minutos por debajo del 75 %.
3. Si ya estás por encima, entra ahora: no lances nada más en Claude y lo pendiente va a Kimi o espera a la salida.

## 2026-11-27 (4): la sesión de preguntas vive en el nivel superior

1. Lee `arranque.md`, «Sesiones hijas en la barra lateral», el punto 1 y el 5 de «La sesión de preguntas» en
   `f5-decisiones.md` y las filas `ANSWERED` y `DETACH` de `vigilancia.md`. Esto sustituye, para la sesión de
   preguntas, lo que decía la entrada «nombres de sesión, copias de Control remoto y sesiones hijas» sobre `ADOPT`.
2. Ejecuta `$L titles --session <tu id>`. Si lista `DETACH <id> questions (cuelga de <madre>)` y la madre eres tú,
   pásala al nivel superior con `detach_session` y su id; si no puedes, déjalo: el control de preguntas se lo pide a
   ella antes de su próximo diálogo. Para ella no apliques `ADOPT`.
3. Rearma el vigilante: el código nuevo te despierta con `ANSWERED` cuando la sesión de preguntas recibe respuesta,
   también de guardia y con ella en `--exclude`.

## 2026-11-27 (3): suites troceadas, huérfanos y resultado por test de la nube

1. Lee el paso 3 de la ronda de F4 en `f1-f4.md` y el bloque del corredor de la nube en `piezas-opcionales.md`.
2. Ejecuta una vez `~/.claude/scripts/heavy-job scan`. Para por PID los HUÉRFANOS de trabajos ya terminados; los
   trabajos pesados sin envolver de tu proyecto (lotes, scripts) se le corrigen a quien los lanzó.
3. En el próximo encargo con tests, da las tres reglas de la nube (suite troceada, nadie prohíbe `cloud-tests`, el
   verde de la nube como evidencia).

## 2026-11-27 (2): tanda parcial de las preguntas que bloquean

1. Lee `f5-decisiones.md`, «Antes del final: rumbo radical y tanda parcial», y la fila `ASKDUE` de `vigilancia.md`.
2. Ejecuta una vez `~/.claude/scripts/ask-queue list --due --project "<checkout del proyecto>"`.
3. Si la última línea dice `due now`, manda ya la tanda parcial: `ask-queue asked <ids> --to <id de la sesión de
   preguntas>` y todas juntas a la sesión de preguntas, como un radical. Si dice `window closed until`, anota la hora.
4. Si tu último parte o tu registro dicen que algo espera la respuesta del desarrollador y esa pregunta no se le
   presentó, corrígelo en el parte siguiente: di que se le ha mandado y dónde la verá.
5. Rearma el vigilante: el código nuevo avisa con `ASKDUE`.

## 2026-11-27: nombres de sesión, copias de Control remoto y sesiones hijas

1. Lee `arranque.md`, «Nombres de sesión» (F0b), y las líneas de título de `f4b-cierre-de-sesiones.md` y `f5-decisiones.md`.
2. Ejecuta `$L titles --session <tu id>` y renombra con `set_session_title` cada sesión que lista en una línea `RENAME`
   (la tuya con `"self"`).
3. Si lista `LOCK <clave> «actual» -> «esperado»`, el título del cerrojo es otro: `$L beat --session <tu id> --title "<esperado>"`.
   Las copias de Control remoto (`REMOTE …`) las renombra el vigilante del sistema; no hagas nada con ellas.
4. Si lista `ADOPT <id> <rol> (…)`, la sesión de preguntas o de cierre no cuelga de ti. Aplica lo de `arranque.md`
   («Sesiones hijas en la barra lateral») en el siguiente turno que el desarrollador inicie en tu sesión; antes, nada.

Sin pasos pendientes.
