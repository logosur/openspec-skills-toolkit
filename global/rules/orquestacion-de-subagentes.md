# Orquestación de subagentes

- Resuelve consultas cortas (unas cinco llamadas) directamente. En la lista de tareas indica agentes y piezas antes de lanzarlos.
- Un agente por pieza independiente, con todas sus preguntas y microtareas en un encargo. Verifica cada paso. Paraleliza solo material disjunto.
- Sigue con el mismo agente por `SendMessage` si estuvo activo en los últimos 5 minutos o su contexto es menor que uno nuevo. En otro caso pasa al nuevo los ficheros, resultados y error exacto.
- Indica en `description` las aperturas deliberadas por cambio de rol o modelo, verificación independiente o a ciegas, miembro de panel o fase de contexto limpio.
- Resuelve las decisiones complejas con lo documentado. Si no basta, reúne las dudas en una sola votación del panel de decisión. Sin segunda opinión aparte. Con `usage`, revisa `usage-watch agents` y `subagent-churn`.
- Cada sesión es la única responsable de los ayudantes y órdenes en segundo plano que lanza. Salvo un test o una compilación que se esté ejecutando de verdad (una cola no cuenta), a los 15 min, y otra vez cada 15 min, pregunta al ayudante o lee la salida de la orden, comprueba que hace lo encargado y que no está en bucle ni muerta, y lo registra con `supervisor-lock review`.
