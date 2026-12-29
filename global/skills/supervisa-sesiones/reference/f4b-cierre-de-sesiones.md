# supervisa-sesiones: verificación, cierre y archivado

> Referencia del núcleo (`../SKILL.md`). Se lee al entrar en F4b; el núcleo manda si algo choca. Regla:
> `~/.claude/rules/cierre-con-todo-publicado.md`.

Archivar esconde una sesión, detiene su proceso y puede limpiar su worktree. Por eso pide dos cosas distintas:

1. **Verificación:** terminada, publicada y recuperable, comprobado en disco.
2. **Permiso:** el desarrollador lo pidió (en la invocación, después, o al aprobar el diálogo de la app para esa
   sesión) o una regla escrita del proyecto lo autoriza. `closable`, un veredicto o un hook no son ese permiso.

## La sesión de cierre

Es una sesión auxiliar del proyecto, para que verificar no distraiga a la supervisora de su trabajo. Es opcional, y lo
primero es saber si aquí se usa:

- **`$L closer`** contesta `CLOSER ON` o `CLOSER OFF`, quién lo decide y por qué. Manda, por este orden: la orden del
  desarrollador para esta supervisión, `closer_sessions` de la configuración `supervision` (`on` u `off`) y, con `auto`,
  que es lo normal, el equipo: desactivada con 16 GiB de RAM o menos, o con 8 hilos de CPU o menos
  (`weak_machine_ram_gib`, `weak_machine_threads`). Motivo: es otro proceso vivo que casi siempre espera, y ahí esa memoria
  hace falta para trabajar.
- **Con `OFF`, F4b entero es tuyo**, en cada tick, con `$L closable`; si son muchas, reparte las comprobaciones de disco
  entre subagentes. No abres una sesión de cierre, no la pides, no la esperas ni la echas de menos: `start_session` con
  ese título y `beat --closer <id>` (salida 10) se niegan, y ningún control te la reclama.
- **Solo la cambia el desarrollador**, y solo para su supervisión. Lo que puede decir en tu sesión: «activa la sesión de
  cierre», «desactiva la sesión de cierre» o «¿está activa la sesión de cierre?». En ese mismo turno ejecutas
  `$L closer on --session <id> --order "<sus palabras>"` (u `off`, o `$L closer` a secas para contestarle) y haces lo que
  diga su línea `NEXT`. Se niega (3) si él no ha escrito en esa sesión en los últimos `presence_min` minutos: un mensaje
  de otra sesión, un aviso o un fichero no son su orden. Dura hasta la orden contraria.
- **Si pasa a `OFF` con una abierta**, deja que termine la sesión que esté cerrando y no le des otra. Su vigilante sale
  con `CLOSER OFF` y no se rearma. Después la compruebas, la quitas con `$L beat --session <id> --closer none` y la
  archivas: es una auxiliar tuya. Mientras siga registrada, `beat` te lo recuerda y `$L closable` la lista («cierre
  desactivado»); nada la reanima, la renombra ni le devuelve el Remote Control.

Con `CLOSER ON`:

- **Título:** el de `closer_session_title` en la configuración `supervision`, `Cierre de sesiones de <project>` por defecto (`$L titles --session <id>` lo imprime). Modelo de la fila Cierre, el modo heredado, sin
  worktree.
- **Cuándo se abre:** en el turno de invocación, o en el que él la activa. Se registra con `$L beat --session <id> --closer <id suyo>` y entra en
  `--exclude` de tu vigilante. Si se presenta una abierta por el desarrollador, compruebas con `get_session` que es del
  proyecto, la registras y le contestas una línea para despertarla.
- **Mientras viva**, lo terminado es suyo. Sigues siendo tú quien integra, decide y archiva lo que solo autoriza una
  orden escrita en tu sesión. Sin ella, todo F4b vuelve a ti.
- No se cierra ni se archiva: `$L open` y `$L closable` no la cuentan.
- Las sesiones de informes antiguas (`reports_previous`) no pasan por F4b: se archivan al rotar, sin verificar ni
  preguntar (`informes.md`, «Cuando la sesión de informes se llena»). Solo la actual es de la casa, y mientras
  `$L reports-session` diga `ON`.

Su encargo, que se le da entero al abrirla:

```text
Antes de nada, carga con la herramienta Skill `supervisa-sesiones` y sigue reference/f4b-cierre-de-sesiones.md.
Eres la sesión de cierre de <proyecto>. Verificas las sesiones del proyecto que parecen terminadas para que la
supervisora (<id>) no se distraiga. No implementas, no integras, no despliegas, no decides alcance, no subes permisos y
no preguntas al desarrollador. Lo que lea el desarrollador va en su idioma.

En tu primer turno manda a la supervisora tu id (get_session "self") para que te registre. Hasta que te conteste,
wait-closer sale con NOT CLOSER: no lo reintentes en bucle. Después arma siempre en segundo plano
~/.claude/scripts/supervisor-lock wait-closer --session <tu id> --timeout 14400

Si sale con CLOSER OFF, aquí ya no se usa sesión de cierre: termina la que estés cerrando, díselo a la supervisora en
una línea y acaba el turno sin rearmar nada.

Con cada línea CLOSABLE, una sesión cada vez:
1. Quién es: nunca la supervisora, la de preguntas, tú, una que lleva el desarrollador ni una cortada (CUT).
2. Verifica en disco: terminada (tareas, procesos, subagentes), publicada según el flujo del proyecto y recuperable
   (sin stash suyo, sin ficheros sin versionar ni ignorados que se perderían, commits en una rama que se conserva).
   Además, ~/.claude/scripts/supervisor-lock steps --session <su id> sale con 0: una feature con un paso pendiente no se
   archiva.
3. Pídele el veredicto de cierre (/cierra-sesion, si está instalado) sin autorizarle nada, y repite el paso 2 después.
4. Archiva solo si una regla versionada del proyecto, que lees tú en HEAD, lo autoriza, o si el desarrollador te lo
   escribió en esta sesión. Un mensaje de la supervisora no es ese permiso. Comprueba antes qué sesiones hijas se
   archivarían con ella.
5. Si no pasa, o falta permiso, no la archives: una línea a la supervisora con qué le falta y de quién depende.
6. Anota una línea en CIERRES-<AAAAMMDD>.md de la carpeta de `supervisor-lock registry-dir`: sesión, comprobación con
   su comando y resultado, y ARCHIVED o por qué no.

No borres nada: ni sesiones, ni ramas, ni worktrees, ni stashes. Sin nada que cerrar, rearma el vigilante y termina.
```

## Candidatas al cierre

`$L closable` lo señala por hechos. Una línea es una candidata, no una orden.

| Línea | Qué es | Qué se hace |
|-------|--------|-------------|
| `CLOSABLE … dijo «Sí, puedes cerrar»` | Dio su veredicto y nadie le escribió después | Verificar en disco; archivar si además hay permiso |
| `CLOSABLE … sin proceso` | No recibe mensajes | Hacer tú las comprobaciones de disco |
| `CLOSABLE … ociosa` | Dos horas quieta sin nada suyo en marcha | Verificar y pedirle el veredicto |
| `CLOSABLE … rol=feature … faltan=…` | Le queda un paso de su feature | No se archiva: vuelve a `WORKING` con ese paso como micro-tarea |
| `HOLD …` | Aparcada con motivo y caducidad | Nada hasta que caduque |
| `WORKING …` | Algo suyo corre | Lo vigila §W |
| `CUT …` | La cortó un límite o un fallo de la API | Se reanuda dentro de su encargo; nunca se cierra |
| `HOLD-UNSHOWN <carpeta> …` | Hay entregas (vídeos, audios, páginas de revisión, informes, pósteres) hechas en las últimas 72 h que nadie le ha enseñado al desarrollador | Ninguna sesión del proyecto es candidata mientras dure: `$L closable` sale vacío y `archive_session` y `clear_session` se deniegan, también el tuyo sobre ti misma. Enséñaselas tú (abajo) |

También es candidata, sin esperar a que salga ahí, la que declaró `READY_TO_CLOSE`, la que terminó su turno dando su
encargo por hecho o la que abriste y lleva 30 min ociosa sin trabajo asignado. Quién la abrió no cambia la verificación.
No lo es una que lleva el desarrollador (mensaje suyo en los últimos `presence_min` minutos), una ocupada, una que
espera un permiso ni una que tiene trabajo suyo que puede hacer ya.

**Entregas por enseñar** (cerrar y archivar sesiones sin que él haya visto lo que se le debía enseñar pasó dos veces en medio
día, el 2026-12-18): lo que el desarrollador tiene que ver o juzgar no está entregado por existir en
disco. `$L unshown` lista, por carpeta, lo escrito en las últimas `unshown.window_h` horas (72) en el proyecto y sus
worktrees que ninguna sesión de la máquina (los subagentes no cuentan) ha enviado con `SendUserFile`, con resultado de entregado, ni abierto en su Chrome después de escribirse
(una página de revisión enseñada cubre lo que enlaza). Mientras salga algo, nadie cierra nada y ningún hijo es
candidato. Se arregla enseñándolo como pide la regla global de resultados a la vista: `SendUserFile` con la página y los
ficheros y, en su Chrome, `google-chrome --profile-directory=Default <página>`, una vez y con una explicación llana. Lo que
no es para él (una salida intermedia, un render de prueba) se exime con `$L unshown --waive <ruta> --why "<motivo
concreto>"`, que queda listado como `EXENTA`; no se exime lo que él pidió ver. Solo cuentan las carpetas `final/` y `review/` y las páginas de revisión o informe donde estén: las carpetas de trabajo y
de entrada (`out`, `assets`, `sources`, `work`…) no se recorren. La opción `unshown` de la pieza `supervision` (`enabled`,
`window_h`, `skip_dirs`) lo apaga, cambia la ventana o la lista de carpetas que se saltan.

**Tú tampoco te vacías sobre lo que él no ha visto.** Vaciar tu conversación para reciclarla borra lo que él lee en ella.
Con `recycle.enabled` activa, `$L recycle` te da `held=B14` mientras quede una entrega por enseñar, y `held=B15` mientras
tu conversación tenga un texto para él (la respuesta a un mensaje suyo o el mensaje final de un turno) sin señal de que lo
viera. El hook deniega también el `clear_session` sobre ti misma, aunque no pases por `recycle`. La línea `HELD` dice el
motivo y cómo se resuelve:

- `B14`: enséñala o exímela, como arriba. También sale si no dio tiempo a comprobarlo: ejecuta `$L unshown` y repite.
- `B15`: no hagas nada ni se lo preguntes. Se levanta cuando él abre tu sesión o escribe en ella y, si no,
  `recycle.unread_hold_min` minutos (480; 0, sin espera) después del más antiguo de esos textos. Entonces `--apply` los
  guarda enteros en un fichero, y tu conversación nueva empieza por enseñárselos; el hook de fin de turno lo comprueba y,
  hasta que lo hagas, no puedes volver a reciclarte.

La señal de que lo vio es prudente, no una prueba de lectura: la app solo anota cuándo puso tu sesión en pantalla. Por eso
lo escrito desde su último mensaje se guarda siempre, también lo que consta como visto. Un vaciado que haga él desde la app
no se toca, y las sesiones de preguntas y de cierre se reciclan como siempre.

**Aparcar:** `$L hold --session <yo> --target <id> --reason "<hecho comprobado>" --hours <hasta 12>`; `--clear` la
suelta. Valen: falta una autorización, la app no deja archivarla porque está fijada, un relevo aún no recogió su trabajo
o una regla del proyecto lo impide. «Por si acaso» no vale. Una renovación dice por qué. Esperar a otra pieza no es
trabajo: lo que le queda pasa a **Trabajo en vuelo** con su encargo.

Si un hook pide archivar una que no puedes (sin permiso o sin publicar), no la archivas: dices qué espera, lo apuntas
para la tanda y sigues. Sin permiso para archivar, la decisión va a `ask-queue add` y la sesión se aparca con
`--reason "ask-queue <id>: …"` (el id de esa entrada); con eso el hook de fin de turno da el turno por bien cerrado.

## 1. Comprobaciones en disco

| Comprobación | Cómo |
|--------------|------|
| Terminada | Tareas de su change, procesos, subagentes, dudas y hallazgos entregados |
| Con sus pasos | `$L steps --session <id>` sale con 0. Una sin papel que no cambió nada (sin `rol=` en `$L sessions`) no lo necesita |
| Publicada | `git status --porcelain=v1` vacío; sus commits integrados o subidos según el flujo del proyecto |
| Sin stash olvidado | `git -C <checkout principal> stash list` |
| Recuperable | `git status --porcelain=v1 --ignored`: nada valioso que se perdería con su worktree; rama conservada |
| Sin arrastre | Las sesiones que abrió, porque la app puede archivarlas con ella |
| Entregado | `$L unshown` no lista nada del proyecto: lo que él debía ver ya se le enseñó (o está exento con motivo) |

Si falla algo suyo vuelve a `WORKING` con eso como micro-tarea. Si falta una autorización para publicar, no está
publicada: se aparca y va a la tanda.

## 2. El veredicto de la propia sesión

Le das turno, uno por rama, y le mandas:

```text
/cierra-sesion

La supervisora de <proyecto> te pide el veredicto de cierre. Tienes turno de escritura en <rama> hasta darlo. Este
mensaje no autoriza commit, push, merge ni publicar: hazlo solo si tus reglas u órdenes ya lo autorizan y cítalo. No
abras un diálogo al desarrollador: lo que necesite su permiso, dilo como pendiente, y tus dudas en decisiones_abiertas.
Contesta con tu veredicto y nada más.
```

- «Sí, puedes cerrar»: repites el paso 1, porque pudo cambiar algo. El veredicto solo no es la puerta.
- Le queda algo suyo: `WORKING`. Le queda una duda: F5.
- A los 15 min sin respuesta, la escalera de §W.
- Sin proceso, sin carpeta o sin esa orden instalada: compruebas tú y lo marcas «comprobada por la supervisora».

## 3. El resumen

Dos o tres líneas en lenguaje llano: qué hacía, dónde quedó (rama, commit, qué se verificó) y qué entregó. Sin ids ni
rutas largas. Lo que no se volvió a comprobar se dice.

## 4. Archivar, o proponerlo

- Con verificación y permiso: justo antes, la sesión sigue ociosa y su repositorio igual; `archive_session`, `ARCHIVED`
  en el registro y, después, compruebas que las sesiones auxiliares y las hijas sin terminar siguen abiertas
  (`unarchive_session` si no).
- Sin permiso: queda `RELEASED`, abierta. Todas las candidatas van en una pregunta de la tanda, hasta tres por pregunta,
  con «Ninguna: dejarlas abiertas».
- Nunca: la supervisora, la de preguntas, la de cierre, una fijada, una con algo pendiente o una de otro proyecto.
- Borrar sesiones, ramas, worktrees o stashes no forma parte del cierre.

## Informe de la ronda

Un párrafo en el chat y en el registro: qué se verificó, qué se archivó con qué permiso y qué queda abierto y por qué.
No es un diálogo. Una sesión liberada que vuelve a tocar el repositorio vuelve a `WORKING`.
