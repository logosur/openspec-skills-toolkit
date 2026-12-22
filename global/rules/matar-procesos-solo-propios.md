# Procesos

Detén solo lo que lanzó la sesión (descendientes o mismo `CLAUDE_CODE_SESSION_ID`). Comprueba el PID con `$!`, fichero pid o `pgrep -af`. Usa `kill <PID>`, `pkill -P <PID>` para hijos o una marca única. Evita patrones amplios, `killall` y `kill -1`. No eludas `~/.claude/hooks/process-kill-gate`.

Nunca mates el escritorio, la app, otra sesión ni un contenedor por PID. Usa `stop_session`, `ddev stop` o `docker stop` según proceda. Otros procesos ajenos solo por orden expresa y por PID.
