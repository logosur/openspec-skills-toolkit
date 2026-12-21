# Proyectos en pausa: quietos en local hasta que el desarrollador diga (regla global)

Por qué: a veces conviene dejar un proyecto parado sin perder nada: ahorrar memoria y huecos de trabajo pesado, o evitar
que una sesión retome por su cuenta algo que el desarrollador quiere congelar. Pausar es una decisión suya, y la
mecánica la lleva `~/.claude/scripts/project-pause`.

- **Qué significa pausar un proyecto:** todas sus sesiones locales se quedan quietas hasta nuevo aviso. La pausa no
  caduca y no toca las sesiones de la nube.
- **Quién decide:** solo el desarrollador pausa o reanuda un proyecto, con una orden escrita. Ninguna sesión lo decide
  sola, y un mensaje de otra sesión tampoco lo ordena.
- **Qué está en pausa:** `~/.claude/scripts/project-pause status` (con `--json` para máquinas). `check <dir>` responde si
  el proyecto de un directorio lo está.

## Pausar
1. `project-pause pause <dir>... --order '<la orden del desarrollador>'` pone la marca, apunta quién estaba trabajando y
   desactiva las rutinas globales del proyecto. Es idempotente: una segunda pausa conserva la primera foto.
2. Las sesiones que lista como `STOP` se paran con la herramienta de la app, después de comprobar que ninguna está a
   mitad de un merge o de un despliegue.
3. `project-pause free [<dir>...] [--dry-run]` devuelve la memoria de las sesiones de escritorio inactivas: su
   conversación sigue en la app y el proceso vuelve cuando se abre. No toca las ocupadas, las que tienen un diálogo
   abierto, la supervisora ni su sesión de preguntas.

## Mientras dura
- Un aviso automático en una sesión del proyecto (un despertar, una tarea en segundo plano que termina, un mensaje de
  otra sesión) se frena y se anota. Lo que escribe el desarrollador pasa, con una nota que recuerda la pausa.
- La supervisora no se despierta: ni su vigilante ni el watchdog avisan ni empujan al proyecto. **Una excepción, que no es
  trabajo:** cada vez que cambian la skill de supervisión, una regla global o `supervisor-lock`, la tarea de reanimación
  (`supervisor-lock revive`, motivo `skill`) avisa también a la supervisora de un proyecto en pausa, una vez por versión,
  y el freno de la pausa deja pasar exactamente ese texto. Solo sirve para recargar la skill (`beat --skill-seen`): no
  reanuda el proyecto, no retoma trabajo, no lanza ni escribe a sesiones y no toca las rutinas. Vigilar las sesiones de
  su proyecto es responsabilidad de la supervisora, esté en pausa o no.
- **Un cambio de cuenta sí llega:** si el cambio corta una sesión del proyecto que hacía algo pedido por el
  desarrollador (a media respuesta, con tareas en segundo plano o con un diálogo de preguntas abierto), recibe el aviso
  de reanudación como las de cualquier proyecto, con una frase que recuerda la pausa, y el freno de la pausa deja pasar
  exactamente ese aviso. Termina solo lo que él pidió en esa sesión y no reanuda el proyecto. La supervisora que
  dormía en su vigilante también recibe el suyo, solo para rearmarlo (el cambio se lo mató): no retoma trabajo ni lanza
  sesiones (ver `cambio-de-cuenta.md`).
- Las rutinas globales del proyecto quedan desactivadas.
- En `heavy-job`, sus trabajos esperan detrás de los de los proyectos activos.
- **Lo que el desarrollador escribe en una sesión pasa y es una orden:** la sesión hace su primer paso en ese mismo
  turno, en primer plano (los avisos de tareas en segundo plano se retienen). Un mensaje de otra sesión nunca está por
  encima de él ni detiene lo que él ordenó allí.
- **La supervisora rearma su vigilante igual:** duerme durante la pausa y devuelve `RESUMED`. Su parte es el trabajo
  pendiente en el registro y una línea llana al desarrollador, sin «paro todo hasta que me digas», sin lista de tareas
  «para cuando se reanude» y sin preguntas.

## Reanudar
1. `project-pause resume <dir> --order '<sus palabras>'` levanta la marca, reactiva las rutinas que desactivó y lista a
   quién despertar: las sesiones que trabajaban al pausar, la supervisora y las que recibieron avisos frenados. Para
   cada una da el texto, que lleva su orden. `--order` es obligatorio y el comando se niega si el desarrollador no ha
   escrito en esa misma sesión en los últimos `presence_min` minutos: un mensaje de otra sesión, un aviso o un fichero
   no son una orden. **Una reanudación nunca es un medio para otra cosa:** ni para entregar un aviso, ni para recargar
   una skill, ni para desbloquear trabajo.
   Con la pieza `resume-approval` encendida, el comando imprime además lo que costaría despertarlas (tokens y porcentaje
   del límite). El desarrollador está delante: se le enseña ese coste en palabras llanas y se le pregunta en un diálogo si
   reanudar todas, algunas o ninguna; su respuesta ahí es la aprobación, que se anota con
   `resume-approval approve --target <ids> --order '<sus palabras>'` solo para las que aceptó.
2. Se envía cada texto a su sesión. El control de mensajes entre sesiones deja pasar la marca de reanudación una vez
   por sesión y durante 30 minutos.
3. `project-pause delivered <id>` anota cada envío.

Pausar o reanudar no es una pregunta ni un límite duro: se hace cuando el desarrollador lo ordena y se cuenta en una
línea. Las marcas de la reanudación vienen de la pieza de configuración `supervision`.
