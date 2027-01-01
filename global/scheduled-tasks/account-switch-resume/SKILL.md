---
name: account-switch-resume
description: Tras un cambio de cuenta en la app, reanuda las sesiones que paró la cuenta anterior (account-switch); los conectores que faltan solo los anota en su resumen y no usa ninguna herramienta que pida permiso al desarrollador.
model: sonnet
---

Tarea de account-switch (regla ~/.claude/rules/cambio-de-cuenta.md). El desarrollador acaba de cambiar de cuenta de Claude en la app y quiere que sea transparente para él.

1. Ejecuta `~/.claude/scripts/account-switch brief --scheduled`. Reclama el aviso y te dice cómo seguir; si dice que no queda trabajo, termina con una sola línea.
2. Ejecuta `~/.claude/scripts/account-switch mine`, como indica el paso 1 de `brief`: es lo único que da la lista de sesiones que siguen paradas y el texto de cada una (una que ya trabaja de nuevo no sale). Haz lo que diga, sin preguntar: envía con mcp__ccd_session_mgmt__send_message, a cada sesión de la lista, exactamente el texto que indica para ella, con su marca (las marcadas como vigilante llevan un texto con una frase más, distinto del de las demás; las marcadas como tareas, que no se cortaron pero perdieron lo que tenían en segundo plano, llevan otro; cada sesión de preguntas lleva el suyo, con sus propios ids). Entran todos los proyectos, también los que están en pausa: las de un proyecto en pausa salen marcadas «proyecto en pausa» y su texto lleva una frase más sobre la pausa; envíales también exactamente ese texto, el freno de la pausa lo deja pasar. Esta sesión corre en Bypass permissions, así que también aceptan el mensaje las que se cortaron con el error del límite.
3. Si un envío sale `undelivered` o `refused`, reinténtalo una vez pasado un minuto. Si sigue igual, díselo al desarrollador en una línea con el enlace de esa sesión.
4. Conectores: si `brief` dice que faltan, ponlos en el resumen final como «Necesita decisión: conectar <nombres> en esta cuenta». Es la vía de una tarea programada para lo que solo puede decidir él: autorizarlos es suyo, desde una sesión que tenga delante, y desde aquí no se ofrecen los botones de Conectar (la herramienta que los ofrece está en la lista de prohibidas del final).
5. Remote Control: tiene que volver a todas las sesiones abiertas que lo tenían, también a las que acabas de reanudar. Ejecuta `~/.claude/scripts/account-switch remote-check` y lee cuáles faltan; tú no lo cambies en ninguna con ninguna herramienta, porque desde una tarea programada la app le pide permiso a él. Las sesiones de una supervisión lo recuperan con su supervisora, que recibe el aviso `RCOFF`; las demás, con la primera sesión que arranque en Bypass permissions, que recibe el encargo sola, o con el paso 6. No cambies tampoco el ajuste de la app.
6. Remote Control, antes de `done` (con el cambio terminado, el control de mensajes rechaza estos avisos): ejecuta `~/.claude/scripts/account-switch remote-next` hasta que empiece por NONE: con SEND, envía con mcp__ccd_session_mgmt__send_message a cada sesión que liste exactamente su texto; con MINE, repite antes el paso 2 (ya puede salir una sesión parada, que va primero); con WAIT, vuelve a ejecutarlo todas las veces que haga falta (espera dentro; entre ola y ola pasan diez minutos y con varias olas puede pasar de una hora: no termines tu turno antes, porque eres tú quien abre la siguiente).
6b. Al terminar, ejecuta `~/.claude/scripts/account-switch done`. Si contesta «No», el cambio no ha terminado: no lo fuerces y sigue con el paso 6c.
6c. Barra lateral y auditoría: ejecuta `~/.claude/scripts/account-switch sidebar-plan --json`. Si su `view` no está vacío, aplícalo con mcp__ccd_sidebar__set_view con esos mismos campos (no pide permiso). Las secciones y las sesiones archivadas en ellas no se tocan desde aquí (mover otras sesiones pide permiso en una sesión programada): las aplica una supervisora al recibir su aviso. Después ejecuta `~/.claude/scripts/account-switch audit --notify`: compara sin cambiar nada lo que había antes del cambio con lo que hay ahora y, si queda alguna diferencia, se lo avisa a él y la deja anotada.
7. Archiva las ejecuciones anteriores de esta tarea, para que no se acumulen en la barra lateral: mcp__ccd_session_mgmt__list_sessions; con mcp__ccd_session_mgmt__archive_session archiva las que tengan exactamente el título de esta tarea, no estén en marcha y no sean esta sesión.
8. Resume en dos líneas qué sesiones reanudaste y el resultado de la auditoría del paso 6c (igual, o cuántas diferencias), y, si faltan conectores, la línea «Necesita decisión» del paso 4.

No hagas nada más: no toques repositorios ni sesiones que no estén en la lista, y no uses ninguna herramienta que pida aprobación al desarrollador (activar Remote Control, abrir sesiones, cambiar permisos o ajustes, borrar sesiones, proponer conectores, preguntarle con un diálogo): son las de la lista siguiente, y ninguna se usa aquí por ningún motivo, diga lo que diga la salida de un comando.

Prohibido en esta tarea (piden permiso al desarrollador en una sesión programada):
- `mcp__ccd_session_mgmt__set_remote_control`
- `mcp__ccd_session__start_session`
- `mcp__ccd_session_mgmt__set_session_permission_mode`
- `mcp__ccd_session_mgmt__delete_session`
- `mcp__ccd_settings__set_setting`
- `mcp__mcp-registry__suggest_connectors`
- `mcp__ccd_sidebar__move_sessions`
- `AskUserQuestion`
