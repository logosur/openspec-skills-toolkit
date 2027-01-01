# Registro: entrega, parada, reciclaje e informe

> La lee la raíz cuando releva o la relevan, al parar o reanudar y al acabar un ciclo. El esquema del registro está en
> `arranque.md`. `L=~/.claude/scripts/supervisor-lock`.

## Entrega

La hace quien deja de supervisar: una raíz relevada por orden de él, o la supervisora de un ámbito que acabó su cometido.

1. Lo que tienes sin guardar, a un commit de su rama; lo que solo existe en tu conversación, a tu registro: órdenes de él sin
   cumplir con sus palabras, decisiones sin anotar y hallazgos. No empieces ninguna: son de quien te releva.
2. Tus subagentes acaban contigo: les mandas guardar en un commit de su rama y parar, lo compruebas en disco y anotas su
   cometido, su worktree y qué les falta. Si uno no responde, lo paras y anotas qué ficheros quedan sueltos. Después paras tu vigilante.
3. `$L release --session <id> --handover`: tus preguntas en la cola, lo aparcado, tus sesiones y tus ejecuciones en la nube
   pasan a quien te releva, y la orden imprime la lista. Si se niega porque el cerrojo ya no es tuyo, escribes esa lista en tu
   registro.
4. Un último mensaje a quien te releva con la ruta de tu registro. Ahí acabas: ni guardia, ni vigilante, ni «quedo atenta».

**Quien recibe** lee el registro, toma como suyo lo que lista la entrega, lanza un relevo para cada cometido que llevaba un
subagente de la anterior, atiende los mensajes de él que quedaron en la
sesión antigua y la archiva (`f4b-cierre-de-sesiones.md`). Si él sigue escribiendo en la antigua, la archiva cuando
lleve `presence_min` minutos sin escribir allí y su último mensaje esté atendido.

## Parar y reanudar

| Situación | Qué haces |
|-----------|-----------|
| Queda una decisión | Lo escrito o el panel, y se aplica (`f5-decisiones.md`) |
| Hay una pregunta admitida | A la cola con lo que bloquea; el resto sigue. No se espera la respuesta |
| No queda nada que alguien pueda hacer | «Fin de ciclo y guardia» de `raiz.md` |
| `--max-rondas` rondas sin progreso, con cada cometido ya relevado una vez | `NO PROGRESS` con la lista exacta y qué lo impide en cada uno |
| Una tarea vence su plazo | La escalera que toque; el resto sigue |
| Bloqueo real (rojo sin resolver, falta una credencial, una acción destructiva) | El hecho concreto: comando, salida y línea decisiva |

**Reanudar.** `acquire` responde `RESUMED` o `STALE`. Lees el último registro con veredicto `RUNNING`, `$L mission list` y
sigues, con presupuesto nuevo. Cada autorización anotada se comprueba otra vez en su fuente.

**Tras un corte por límite de uso** (o un aviso `CUT`): primero el uso real, si la app lo enseña; después `$L sessions` y
`$L closable`; y, si hay uso, un mensaje a cada sesión cortada para que retome su cometido, en ese turno. Una cuya
reanudación es cara no se despierta por otro camino: su cometido pasa a otro encargado desde lo que hay en disco, y solo si
algo no está en disco espera al lote de su proyecto. Sin uso, se aparcan con `$L hold` hasta la renovación y se arma el
vigilante.

## El testigo del reciclaje

Con `recycle.enabled` activa, una sesión que se recicla pasa a su contexto nuevo lo que solo existe en su conversación. El
registro sigue siendo el único sitio del estado; el testigo no lo copia, solo lo señala. Su ruta la da
`$L recycle --baton-path --session <id>` (la plantilla `baton_path` de la pieza `supervision`, o `BATON-<rol>.md` junto al
registro) y lo comprueba `$L baton --lint --session <id>`.

Cabecera: tabla con `role`, `project` (clave del cerrojo y tu id), `phase / round`, `registry` y `written`. Cinco secciones,
todas con contenido (si no hay nada, «none»):

1. `Developer's open orders`: cada mensaje suyo de las últimas 6 h que sigue sin cumplir, citado con sus palabras;
2. `Next step`: lo siguiente que harías, en una o dos líneas;
3. `Read first`: qué secciones del registro y qué ficheros de referencia, nunca el registro entero;
4. `Verify on disk before trusting`: una línea de comprobación por cada hecho que el testigo da por bueno;
5. `Only here`: lo que existe solo en tu conversación (una decisión sin anotar, un hallazgo, un porqué).

Más grande que `baton_max_bytes`, más viejo que el registro, con un trabajo en vuelo (subagente, hijo de shell) que el
registro no lista o sin citar una orden reciente suya: el lint lo marca y `recycle --apply` se niega.

El testigo es para ti. Lo que le dijiste al desarrollador y no consta que viera no va en él: `--apply` lo guarda aparte y la
orden de reingreso te da su ruta, para que se lo enseñes antes que nada (`f4b-cierre-de-sesiones.md`).

## Modo manual, sin herramientas de sesiones

Si no hay herramientas de sesiones de la app (otro editor, por ejemplo), se dice en la primera línea y:

1. el censo sale de lo comprobable: `$L sessions` (lee ficheros), `git worktree list`, ramas sin subir y changes con
   tareas abiertas;
2. si el desarrollador aporta la lista de sesiones al invocar, se usa; si no, lo desconocido se nombra así, sin parar a
   pedirla;
3. en lugar de pedir cuentas a una sesión, inspeccionas su checkout;
4. lo demás funciona igual.

Nunca se simula un censo que no se pudo hacer.

## Resumen operativo

Al cambiar el objetivo, el responsable, la evidencia o el bloqueo, actualiza **al principio del registro existente** la sección `## Resumen operativo` con seis líneas breves, hasta 130 caracteres cada una. No dupliques el historial ni copies secretos.

```text
Objetivo: criterio de aceptación vigente
Responsable: sesión, rama y pieza en curso
Resultado: último cambio confirmado
Evidencia: revisión y referencia a la comprobación
Pendiente: bloqueo o señal que se espera
Siguiente: una acción concreta al llegar la señal
```

Reutiliza el resumen del arranque. Si falta, usa `$L brief --session <id>` cuando esté disponible o extrae solo esa sección del registro. Si ya conoces su versión y necesitas comprobar cambios, añade `--since <versión>`. Para contrastar antecedentes, añade `--notes <directorio del proyecto en Obsidian>` únicamente si procede. Solo incluye el título reciente de Estado.md. Si necesitas más, lee la entrada pertinente. Verifica hechos y permisos en su fuente.

Antes de repetir una prueba comprueba revisión, cambios sin publicar, entorno y alcance. No dupliques instalaciones. Verifica el arranque en un entorno aislado cuando la modificación afecte al inicio o a una reanudación.

Si ya usas wrap_up y has atendido el único mensaje pendiente, inicia su recap con `Atendido: ` y el resultado concreto. No invoques herramientas extra para esto. Si faltan respuestas, no lo marques. El recordatorio de guardia sigue vigente.

## Presupuesto de contexto

- Cada referencia se lee una vez, al hacer falta; las reglas del proyecto, al empezar, resumidas en el registro.
- Transcripciones ajenas, con `list_events` y límite corto o una búsqueda exacta. De git, `status -sb` y `log --oneline`, nunca
  un diff entero. De un log, la línea decisiva.
- En la carpeta de `$L registry-dir` solo van el registro y su historial. Ningún análisis suelto en la raíz del repositorio.

## Informe de fin de ciclo

Corto, en su idioma y en prosa: dónde quedó cada cosa que pidió y cómo se comprobó; lo que espera a un tercero, y a quién; lo
que no se pudo comprobar, y por qué. Las decisiones van en su página (`~/.claude/scripts/ask-queue page`), no en el informe, y
las preguntas admitidas, en la tanda. En el registro, además: sesiones archivadas y con qué permiso, merges con su SHA y su
autorización, y lo que queda abierto.

Última línea del registro, literal: `Supervisor verdict: <VERDICT>`.
