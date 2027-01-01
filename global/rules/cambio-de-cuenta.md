# Cambio de cuenta de Claude: transparente para el desarrollador (regla global)

Por qué: cuando una cuenta se queda sin uso y el desarrollador cambia a otra en la app, las sesiones que paró la cuenta
anterior siguen paradas, y la CLI y las rutinas siguen con la sesión iniciada en la organización vieja. Nadie debería
tener que reanudarlas una a una.

## Lo que hace la máquina sola
- `claude-sessions-sync` copia la lista de sesiones de la app a todas las cuentas y avisa a `account-switch` cuando la
  app cambia de cuenta u organización.
- `account-switch` anota el cambio con las sesiones que la cuenta anterior dejó paradas y comprueba los inicios de sesión
  de la CLI y de las rutinas. Si falta alguno, abre una terminal para que el desarrollador autorice en su navegador.
- La tarea de la app `account-switch-resume`, que `account-switch arm` deja preparada en cada cuenta inactiva, o la
  primera sesión de la app que arranca después (hook `SessionStart`), recibe la lista y reanuda esas sesiones.
- Una sesión con rol de supervisión (la dueña de un cerrojo de `supervisor-lock` o su sesión de cierre) pasa los ratos
  entre turnos esperando a un vigilante en segundo plano, y el cambio de cuenta lo mata sin dejar rastro de corte en su
  transcripción. `account-switch` la anota como «vigilante» si el latido de su cerrojo es reciente, y le envía el aviso
  de reanudación con una frase más: rearmar su vigilante (`supervisor-lock wait`, o `wait-closer` la sesión de cierre).
  Donde las sesiones de cierre o de informes están desactivadas (`supervisor-lock closer`, `supervisor-lock
  reports-session`), una que quede registrada no se reanuda ni recupera el Remote Control: la archiva su supervisora.
  Deja de estar pendiente en cuanto recibe el aviso o ejecuta un turno después del cambio.
- La sesión de preguntas de una supervisión (el `mailbox` de su cerrojo) pierde con el cambio el diálogo que tuviera
  abierto. Si `ask-queue` tiene alguna pregunta en `asked` dirigida a ella, `account-switch` la anota como «questions»,
  con su propio texto: volver a presentar esas preguntas sin cambiarlas. Sigue pendiente hasta que recibe ese texto, se
  archiva o ya no queda ninguna sin contestar; haber ejecutado un turno no basta.
- Una sesión parada en una espera en segundo plano, sin rol de supervisión y sin corte por el límite, tampoco deja rastro
  en su transcripción. El registro de la app (`main.log`) dice qué sesiones cerró con tareas vivas; `account-switch` las
  anota como «tasks» al servir la lista (puede ser después de detectar el cambio) y les envía un aviso propio. Todo aviso
  dice que el proceso y lo que tenía en segundo plano murieron: la sesión comprueba qué estaba en vuelo antes de seguir.
- **Todos los proyectos, también los que están en pausa.** De un proyecto en pausa solo trabaja lo que pidió el
  desarrollador (el freno de la pausa para cualquier otro aviso), así que sus sesiones cortadas a media respuesta, las
  que perdieron tareas en segundo plano y su sesión de preguntas entran en la lista como las demás, marcadas «proyecto
  en pausa». Su texto añade que el proyecto sigue en pausa: terminar solo lo que él pidió en esa sesión, sin empezar
  nada más ni reanudarlo. El freno de la pausa deja pasar exactamente ese aviso a las sesiones de la lista. La
  supervisora de un proyecto en pausa (o su sesión de cierre) que esperaba en su vigilante también entra, como
  «vigilante» en pausa: el cambio le mató el vigilante y nada más lo rearma, y la pausa le pide tenerlo armado. Su
  texto le dice que lo rearme, que dormirá hasta la reanudación, y que no haga nada más.
- **Remote Control** (2026-12-11): al salir de la cuenta, la app lo apaga en todas las sesiones y solo lo vuelve a
  enlazar cuando cada una ejecuta un turno. Una sesión abierta y quieta que no entra en ningún caso anterior lo perdía
  para siempre. `account-switch` la anota como «remote» y le envía un aviso corto que solo pide contestar con una
  palabra; ese turno basta. Solo si la app lo volvería a activar, nunca a las que recupera su supervisora, y con
  admisión: las más recientes, 6 por cambio, 2 cada 2 min si `heavy-job memory` lo permite (`remote-next`).
  Tiene que volver a **todas** las abiertas que lo tenían, también a las ya reanudadas: `account-switch remote-check` las
  lista sin cupo hasta que constan activadas y dice en cuáles usar el interruptor de la app, que no les gasta un turno. El
  cambio no termina mientras falte una (`give_up_min`, 60 min); después se le avisa a él una vez, por su nombre. Los
  proyectos en pausa y las sesiones auxiliares desactivadas quedan fuera, y se dice cuántas son: nunca «todas» si falta
  alguna. Una tarea programada no usa el interruptor (la app le pediría
  permiso a él): se le encarga a cada sesión en Bypass permissions que arranca mientras falte alguna.
- **El cupo es el de la cuenta nueva:** el CLI tarda un poco en llegar a ella. Hasta entonces no se cree su plan ni su uso, y cada
  `mine`, `remote-next` o rescate lo calcula otra vez. Con MINE, `remote-next` avisa de que ya sale una parada: va primero.
- **Supervisoras que siguen paradas:** a los 30 min sin que vuelva ninguna (`supervisors_late_min`), `status`, `audit` y el watchdog
  nombran cada una con lo que la retiene, y a él se le avisa una vez.
- **Admisión por cupo** (2026-12-13, orden «Sí, cámbiala»): antes de listar o reanudar sesiones, `account-switch`
  comprueba el plan y el uso de 5 h de la cuenta de destino (`resume_admission`). En planes de cupo bajo (como Pro, o
  sin lectura de uso) abre olas de como mucho 2 sesiones cada 10 min (supervisoras primero) y detiene olas nuevas al
  llegar al 60 % de uso de 5 h; las aplazadas siguen en `mine`/`brief` como «aplazada: cupo» y `audit` no las cuenta
  como diferencia. En los 30 min siguientes al cambio, `reanimar-supervisoras` pasa por el mismo límite, y durante la
  ventana fría (15 min) `fallback-gate` retiene los avisos de tarea parada en sesiones aún no admitidas.
- **Admisión por memoria** (se activa con `wake_budget.enabled` de la pieza `heavy-job`; apagada por defecto): en
  cualquier plan, las sesiones que el cupo admite pasan además por el presupuesto de despertares de `heavy-job`
  (`wake-admit`, supervisoras primero), que deja arrancar pocas a la vez porque cada una abre una conversación con la
  caché fría. La que no entra queda como «aplazada: memoria» y no se pierde: `mine --wait 100` vuelve a preguntar
  dentro de esa espera y renueva la reclamación mientras haya filas aplazadas (`claim_renewed_at`, siempre dentro de la
  vida del cambio), y `audit` no la cuenta como diferencia. Hasta que se admite, `fallback-gate` retiene el aviso de
  tarea parada de esa sesión (`admission.memory`), también en un plan grande y más allá de la ventana fría, mientras
  siga aplazada y el cambio no haya acabado ni caducado.
- **Aprobación de reanudaciones caras** (pieza `resume-approval`, apagada por defecto): después del cupo y antes de la
  memoria, `account-switch` pregunta a `resume-approval admit --peek` por cada sesión que se iba a reanudar, las
  supervisoras primero. La que sale cara queda como «aplazada: aprobación» y espera el visto bueno del desarrollador en el
  lote de su proyecto; la que él rechazó queda «denegada» y no se envía; una barata sigue su camino. Una fila que espera
  aprobación no gasta concesión del presupuesto de memoria ni un intento, y la reclamación se renueva mientras haya
  alguna, como con la memoria. Cuando él aprueba, la fila sale en `mine` o la entrega la tarea de reanimación; el envío lo
  vuelve a comprobar `cross-project-message-gate`, que gasta la aprobación una sola vez. Si dos motivos se aplican a una
  fila, cada aviso dice el suyo.
  Con `after_switch_supervisors` (apagada por defecto; `status` y `audit` avisan mientras lo esté) las supervisoras vuelven sin
  esa pregunta, de dos en dos cada 10 min en cualquier plan, tengan el hilo que tengan. Por encima quedan su «no», que vale hasta
  que él diga otra cosa, y su orden de dejar una dormida (`asleep` en `supervision.json` del proyecto). Las demás siguen preguntando.
  Las sesiones de preguntas que deben presentarle esas reanudaciones vuelven justo detrás, sin esperar por su propio coste.
- **Auditoría** (2026-12-11): tras reanudar, `account-switch audit --notify` comprueba sin cambiar nada que todo quedó
  como antes (registros, sesiones cargadas y reanudadas, Remote Control, barra lateral, orden de proyectos) y avisa si
  no. Las secciones de la barra lateral las aplica la supervisora que recibe el aviso (`sidebar-plan --claim`); si
  nadie lo hace en 30 min, se le avisa a él con la orden que las aplica.
- Si la cuenta nueva tampoco tiene uso, el cambio espera a que vuelva (`not_before`) y nadie lo reclama antes.
- **Si la tarea de reanudación falla, la rescata otra tarea, sin pedirle nada a él** (2026-12-11: la app arrancó la
  tarea sin darle su encargo y se le pidió abrir una sesión). La tarea de la app que reanima supervisoras, que corre en
  cada cuenta cada 15 minutos en Bypass permissions, ve en `supervisor-lock revive` un cambio sin reclamar y lo reclama
  con `account-switch brief --rescue`. Nunca quita una reclamación viva. El vigilante de una supervisora no puede
  hacerlo: el cambio de cuenta lo mata. Solo se le avisa a él si esa tarea no está activa en la cuenta o tampoco lo
  consigue en 35 minutos. `account-switch status` dice qué fue de la tarea de reanudación y quién la rescata.

## Lo que hace el agente
- Si recibe la lista de sesiones que paró la cuenta anterior, las reanuda antes de seguir con lo suyo, sin preguntar,
  aunque sean de otros proyectos o su encargo sea otro. Al terminar ejecuta `account-switch done`. Si la lee pasada la
  hora de «Vale hasta las HH:MM», no envía nada ni pregunta: ya se encarga otra sesión.
  - Antes de enviar, y otra vez si su turno se corta o se compacta, ejecuta `account-switch mine`. Si dice «No», no
    envía nada, no ejecuta `done` y sigue con lo suyo. Si dice «Sí», envía solo a las que lista. `--session` acepta
    su id `local_…` o el de la CLI.
  - Con la pieza `resume-approval` encendida, «sin preguntar» vale solo para las reanudaciones baratas: `mine` deja las
    caras como «aplazadas: aprobación» y no se envían. Quien reclama no pregunta él mismo al desarrollador ni espera esa
    respuesta: sigue con `mine` (las aplazadas por memoria, con `--wait`), deja las de aprobación al lote de su proyecto y
    ejecuta `done` cuando no quede ninguna admitida ni aplazada por memoria.
  - Si de verdad no puede enviar, ejecuta `account-switch release`, para que otra sesión tome el aviso.
  - Si el envío sale `refused` o `undelivered`, pide en una línea que se ponga en Bypass permissions la sesión que
    envía, y reintenta. Las sesiones cortadas por el error del límite solo aceptan el aviso de una sesión en Bypass.
- Los avisos de reanudación pasan el control de mensajes entre proyectos solo si la configuración de `supervision` activa
  la excepción `account_switch` (`message_exceptions`). Un mensaje con la marca fuera de ese flujo se rechaza.
- Antes de dar un límite por vigente mira el uso real (`get_usage`): la cuenta puede haber cambiado, y también el plan.
  `account-switch status` lo vuelve a comprobar y dice «sin comprobar» cuando no puede.
- **Conectores** (correo, calendario, documentos…): son de cada cuenta y no se copian. El agente nunca autoriza uno: pone
  el botón de Conectar y autoriza el desarrollador. `account-switch connectors` dice cuáles faltan.
- No viajan con el cambio las sesiones y rutinas de la nube, los artefactos ni los conectores. Viajan las sesiones locales
  y las rutinas de la máquina.
- El orden en que el desarrollador arrastró los proyectos de la pestaña Code también viaja: `claude-sessions-sync` copia
  el más reciente a todas las cuentas, pero solo con la app cerrada (mientras corre, su almacén está bloqueado). Un
  orden cambiado se ve en las demás cuentas después de cerrar y abrir la app una vez; `claude-sessions-sync status` dice
  cuándo fue la última copia.
- `account-switch doctor`, `account-switch status` y `account-switch audit` comprueban todas las piezas sin cambiar
  nada. «terminado: sí» solo dice que se enviaron los avisos; que todo quedó como antes lo dice `audit`.
