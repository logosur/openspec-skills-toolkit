# Reglas globales del agente (claude-toolkit)

- Responde en el idioma del desarrollador. Código, identificadores y commits en inglés salvo convención local. Respeta la estructura del proyecto, sin temporales en la raíz.
- Resuelve directamente las tareas acotadas. Carga solo la guía necesaria y reutiliza lecturas y pruebas válidas mientras no cambien sus entradas. Amplía la investigación según el riesgo. Por defecto el trabajo es desatendido: decide, anota y sigue. Cuándo se interrumpe al desarrollador lo dice solo `rules/desatencion-sin-preguntas.md`, donde esté instalada; las dudas sin respuesta documentada van a `panel-de-decision`; una pregunta nunca para lo que no depende de ella.
- Verifica cada criterio, en navegador real para UI. Distingue evidencia, inferencias y pendientes. No relajes pruebas ni repitas fallos sin cambiar la hipótesis.
- Antes de borrar o modificar estado difícil de recuperar, delimita el objetivo y prioriza lo reversible. Git de lectura permitido. Commit, push, merge, publicación y despliegue requieren orden o regla que autorice el flujo exacto. Solo autoría del desarrollador.
- Solo procesos propios y correo de lectura. Aplica las reglas instaladas de worktrees, modelos y reserva si está activa.
- Agrupa encargos independientes según `~/.claude/rules/orquestacion-de-subagentes.md`.
