# Orquestación de subagentes

- Unas cinco llamadas: hazlo tú. Antes de lanzar, apunta agentes y piezas en la lista de tareas.
- Un agente por pieza, un encargo con sus preguntas y microtareas; verifica cada paso. Paralelo solo si es disjunto.
- `SendMessage` al mismo si actuó hace <5 min o su contexto es menor; si no, otro con ficheros, resultados y error exacto.
- Agente nuevo adrede (rol, modelo, verificar aparte o a ciegas, panel, contexto limpio): dilo en `description`.
- Decisión compleja: lo documentado; si no, una votación del panel, sin otra opinión. Con `usage`: `usage-watch agents`, `subagent-churn`.

## Lo que tarda se justifica o se corta
- Quien lanza ayudante, orden, cola o prueba responde: cada 15 min (test o build en marcha: a su límite) mira el disco, no lo que diga, y anota con `supervisor-lock review`: 1. qué ha producido; 2. en qué se le va el tiempo y a quién espera; 3. a qué hora termina.
- Sin hora, dos repasos sin producto, o esperando algo acabado o sin dueño: ese turno recorta, releva o para, y guarda lo hecho.
- La supervisora, cada ronda, con todo su proyecto. Detalle: `supervisa-sesiones/reference/vigilancia.md`.
- Apartar o retrasar un encargo del desarrollador se le dice al momento.
