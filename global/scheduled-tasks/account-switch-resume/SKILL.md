---
name: account-switch-resume
description: Tras un cambio de cuenta en la app, reanuda las sesiones que paró la cuenta anterior (account-switch).
model: sonnet
---

Tarea de account-switch (regla ~/.claude/rules/cambio-de-cuenta.md). El desarrollador acaba de cambiar de cuenta de Claude en la app y quiere que sea transparente para él.

1. Ejecuta `~/.claude/scripts/account-switch brief`. Reclama el aviso y te dice cómo seguir; si dice que no queda trabajo, termina con una sola línea.
2. Ejecuta `~/.claude/scripts/account-switch mine`, como indica el paso 1 de `brief`: es lo único que da la lista de sesiones que siguen paradas y el texto de cada una (una que ya trabaja de nuevo no sale). Haz lo que diga, sin preguntar: envía con mcp__ccd_session_mgmt__send_message, a cada sesión de la lista, exactamente el texto que indica para ella, con su marca (las marcadas como vigilante llevan un texto con una frase más, distinto del de las demás; las marcadas como tareas, que no se cortaron pero perdieron lo que tenían en segundo plano, llevan otro; y cada sesión de preguntas lleva el suyo, con sus propios ids). Esta sesión corre en Bypass permissions, así que también aceptan el mensaje las que se cortaron con el error del límite.
3. Si un envío sale `undelivered` o `refused`, reinténtalo una vez pasado un minuto. Si sigue igual, díselo al desarrollador en una línea con el enlace de esa sesión.
4. Si `brief` dice que faltan conectores, llama a mcp__mcp-registry__suggest_connectors con los uuids que indica, para que el desarrollador tenga los botones de Conectar. No conectes nada tú: la autorización es suya.
5. Control remoto: el primer intento de Remote Control tras un cambio de cuenta reutiliza el puente de la cuenta anterior y falla («Previous session is unavailable»), y la app solo lo reintenta cuando la sesión recibe otro mensaje, así que una sesión que solo recibe el aviso se queda sin él. Si el ajuste propio de la app activa Remote Control por defecto (léelo con la herramienta de ajustes de la app, si existe), llama a `set_remote_control` con enabled en true en cada sesión a la que enviaste el mensaje. Si la herramienta falta o la rechaza, sigue y dilo en el resumen. No cambies tú el ajuste.
6. Al terminar, ejecuta `~/.claude/scripts/account-switch done`.
7. Archiva las ejecuciones anteriores de esta tarea, para que no se acumulen en la barra lateral: mcp__ccd_session_mgmt__list_sessions; con mcp__ccd_session_mgmt__archive_session archiva las que tengan exactamente el título de esta tarea, no estén en marcha y no sean esta sesión.
8. Resume en dos líneas qué sesiones reanudaste y qué conectores faltan.

No hagas nada más: no toques repositorios ni sesiones que no estén en la lista.
