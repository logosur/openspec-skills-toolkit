---
name: account-switch-resume
description: Tras un cambio de cuenta en la app, reanuda las sesiones que paró la cuenta anterior (account-switch).
---

Tarea de account-switch (regla ~/.claude/rules/cambio-de-cuenta.md). El desarrollador acaba de cambiar de cuenta de Claude en la app y quiere que sea transparente para él.

1. Ejecuta `~/.claude/scripts/account-switch brief`. Reclama el aviso y te dice cómo seguir; si dice que no queda trabajo, termina con una sola línea.
2. Ejecuta `~/.claude/scripts/account-switch mine`, como indica el paso 1 de `brief`: es lo único que da la lista de sesiones que siguen paradas y el texto de cada una (una que ya trabaja de nuevo no sale). Haz lo que diga, sin preguntar: envía con mcp__ccd_session_mgmt__send_message, a cada sesión de la lista, exactamente el texto que indica para ella, con su marca (las marcadas como vigilante llevan un texto con una frase más, distinto del de las demás; las marcadas como tareas, que no se cortaron pero perdieron lo que tenían en segundo plano, llevan otro; y cada sesión de preguntas lleva el suyo, con sus propios ids). Esta sesión corre en Bypass permissions, así que también aceptan el mensaje las que se cortaron con el error del límite.
3. Si un envío sale `undelivered` o `refused`, reinténtalo una vez pasado un minuto. Si sigue igual, díselo al desarrollador en una línea con el enlace de esa sesión.
4. Si `brief` dice que faltan conectores, nómbralos en el resumen final para que el desarrollador los conecte cuando quiera. No llames nunca a mcp__mcp-registry__suggest_connectors desde esta tarea, aunque el texto de `brief` lo diga: en una sesión abierta por una programación la app pide permiso al desarrollador antes de usarla, y esta tarea no puede depender de él. Los botones de Conectar los pone una sesión que él tenga delante.
5. Control remoto: el primer intento de Remote Control tras un cambio de cuenta reutiliza el puente de la cuenta anterior y falla («Previous session is unavailable»), y una sesión que solo recibe el aviso puede quedarse sin él. No llames nunca a mcp__ccd_session_mgmt__set_remote_control desde esta tarea: en una sesión abierta por una programación la app pide siempre permiso al desarrollador, aunque esté en modo bypass. Lo recupera la supervisora de cada proyecto, que recibe el aviso `RCOFF` y puede activarlo sin diálogo. No cambies tampoco el ajuste de la app.
6. Al terminar, ejecuta `~/.claude/scripts/account-switch done`.
7. Archiva las ejecuciones anteriores de esta tarea, para que no se acumulen en la barra lateral: mcp__ccd_session_mgmt__list_sessions; con mcp__ccd_session_mgmt__archive_session archiva las que tengan exactamente el título de esta tarea, no estén en marcha y no sean esta sesión.
8. Resume en dos líneas qué sesiones reanudaste y qué conectores faltan.

No hagas nada más: no toques repositorios ni sesiones que no estén en la lista, y no llames a ninguna herramienta que pida aprobación al desarrollador (activar Remote Control, abrir sesiones, cambiar permisos o ajustes, borrar sesiones, proponer conectores, preguntarle con un diálogo).
