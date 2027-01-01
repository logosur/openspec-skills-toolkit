# Orquestación de subagentes

- Resuelve consultas cortas (unas cinco llamadas) directamente. En la lista de tareas indica agentes y piezas antes de lanzarlos.
- Un agente por pieza independiente, con todas sus preguntas y microtareas en un encargo. Verifica cada paso. Paraleliza solo material disjunto.
- Sigue con el mismo agente por `SendMessage` si estuvo activo en los últimos 5 minutos o su contexto es menor que uno nuevo. En otro caso pasa al nuevo los ficheros, resultados y error exacto.
- Indica en `description` las aperturas deliberadas por cambio de rol o modelo, verificación independiente o a ciegas, miembro de panel o fase de contexto limpio.
- Resuelve las decisiones complejas con lo documentado. Si no basta, reúne las dudas en una sola votación del panel de decisión. Sin segunda opinión aparte. Con `usage`, revisa `usage-watch agents` y `subagent-churn`.
- Cada sesión es la única responsable de los ayudantes y órdenes en segundo plano que lanza. Salvo un test o una compilación que se esté ejecutando de verdad (una cola no cuenta), a los 15 min, y otra vez cada 15 min, pregunta al ayudante o lee la salida de la orden, comprueba que hace lo encargado y que no está en bucle ni muerta, y lo registra con `supervisor-lock review`.

## Lo que tarda se justifica o se corta

- Vale para ayudantes, sesiones, órdenes en segundo plano, colas y pruebas en la nube, también el test o la compilación que arriba no se revisa. A los 15 minutos, y en cada repaso, quien lo lanzó contesta con datos del disco, no con lo que diga la tarea:
  1. qué ha producido desde el repaso anterior: un commit, una tarea marcada, una prueba que ya pasa o el resultado pedido. Un mensaje, un fichero sin guardar o «casi está» no cuentan;
  2. en qué se le va el tiempo: trabajar, probar o esperar, y a quién espera;
  3. a qué hora termina, escrita. Sin hora no está justificado.
- **Justificado:** produce, o espera algo que avanza y tiene fin. Sigue, con su hora.
- **No justificado:** no ha producido nada, repite, espera algo que ya terminó, que nadie va a hacer o que tarda más que el propio trabajo, ha crecido más allá de lo pedido o trabaja sobre una versión ya sustituida. Se actúa en ese mismo turno: quitar la espera, recortar, partir, relevar o parar, guardando antes lo hecho.
- Dos repasos seguidos sin producir nada: se releva o se para. «Correcto» no se repite sin algo nuevo que lo pruebe.
- La supervisora raíz lo hace en cada ronda con todas las sesiones y tareas de su proyecto, también las suyas, y apunta una línea por cada una: minutos, qué ha producido, justificado o no, qué hizo y hasta qué hora.
- Un encargo del desarrollador que se aparta o se retrasa se le dice en ese momento, con el motivo y cuándo se retoma. Apartarlo sin decírselo es un fallo.
