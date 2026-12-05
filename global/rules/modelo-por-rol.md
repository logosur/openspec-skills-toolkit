# Modelo por rol: capacidad según el trabajo (regla global)

Por qué: un modelo capaz en tareas mecánicas gasta de más y uno barato en decisiones delicadas obliga a rehacer. Se
elige por rol. Los modelos concretos, si hacen falta, los fija el desarrollador en su override o en las reglas del
proyecto.

| Rol | Qué hace | Modelo | Esfuerzo |
|-----|----------|--------|----------|
| Supervisor | Censo, turnos, decisiones e integración autorizada | El que eligió quien la abrió | Alto |
| Orquestador | Reparte una spec en micro-tareas; no escribe código | El de la supervisora; más barato si el reparto es simple | Alto |
| Implementador | Escribe código en micro-tareas, cada una con su comprobación | Más barato; más capaz para una pieza compleja | Medio o alto |
| Panel | Hasta tres agentes de solo lectura que votan | Más capaz | Alto |
| Mensajero | Sesión de preguntas (abre los diálogos) y sesión de informes (repite el informe guardado, tal cual); nada más | Más barato | Bajo |
| Cierre | Comprueba en disco lo terminado; no escribe código | Más barato | Medio o alto |
| Consumo | Una sesión por máquina: confirma hallazgos de consumo, pregunta y aplica solo lo autorizado | Más barato | Medio |

- Quien lanza una sesión o un subagente le da el modelo y el esfuerzo de su rol, y después lo comprueba.
- Las micro-tareas de una pieza son pasos de un solo encargo, no un agente cada una
  (`~/.claude/rules/orquestacion-de-subagentes.md`).
- Una pieza es compleja si toca arquitectura, seguridad, concurrencia o varios módulos, si es un fallo difícil o tras
  dos intentos fallidos con hipótesis distintas.
- Con `austerity: true` en la pieza `agent-model-gate` se deniegan Opus y Fable aunque lleven marca. Mientras dure, las
  piezas que irían a un modelo más capaz (redactar o rehacer una spec, rehacer lo rechazado, una pieza compleja) van a
  Sonnet con consulta al asesor si aún no ha llegado a su tope; el panel de decisión sigue en el modelo capaz.
- El asesor tiene un tope de consultas por sesión y día (`advisor_max_per_day` de la pieza `agent-model-gate`; 1 con
  austeridad). Ningún hook lo impone, porque el cliente no lanza `PreToolUse` para el asesor: lo mide `usage-watch`
  (`advisor-excess`). Pasado el tope se sigue sin él.
- A una sesión que ya existía no se le cambia el modelo por iniciativa propia: se dice y elige el desarrollador.
- Un modelo fuera de lo que el desarrollador configuró, o que se factura aparte, es una decisión de dinero: espera al
  desarrollador.
