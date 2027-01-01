# Modelo por rol: capacidad según el trabajo (regla global)

Por qué: un modelo capaz en tareas mecánicas gasta de más y uno barato en decisiones delicadas obliga a rehacer. Se
elige por rol. Los modelos concretos, si hacen falta, los fija el desarrollador en su override o en las reglas del
proyecto.

| Rol | Qué hace | Modelo | Esfuerzo |
|-----|----------|--------|----------|
| Supervisor | La raíz: audita, ordena, reparte y cierra; no escribe código, no integra y no despliega | El que eligió quien la abrió | Alto |
| Encargado de un cometido | Lleva un cambio entero: spec, implementación, integración y, donde está autorizado, despliegue | El de la pieza, según las líneas de abajo | Medio o alto |
| Orquestador | Reparte una spec en micro-tareas; no escribe código | El de la supervisora; más barato si el reparto es simple | Alto |
| Implementador | Escribe código en micro-tareas, cada una con su comprobación | Más barato; más capaz para una pieza compleja | Medio o alto |
| Panel | Tres agentes de solo lectura que votan (cinco como máximo al elegir proyectos base) | Más capaz | Alto |
| Mensajero | Sesión de preguntas (abre los diálogos) y, donde se usa (`supervisor-lock reports-session`; en un equipo de poco rendimiento, solo por orden del desarrollador), sesión de informes (repite el informe guardado, tal cual); nada más | Más barato | Bajo |
| Cierre | Solo donde se usa (`supervisor-lock closer`; desactivada en un equipo de poco rendimiento salvo orden del desarrollador; sin ella, lo hace la supervisora). Comprueba en disco lo terminado; no escribe código | Más barato | Medio o alto |
| Consumo | Una sesión por máquina: confirma hallazgos de consumo, pregunta y aplica solo lo autorizado | Más barato | Medio |

- Quien lanza una sesión o un subagente le da el modelo y el esfuerzo de su rol, y después lo comprueba.
- Las micro-tareas de una pieza son pasos de un solo encargo, no un agente cada una
  (`~/.claude/rules/orquestacion-de-subagentes.md`).
- Una pieza es compleja si toca arquitectura, seguridad, concurrencia o varios módulos, si es un fallo difícil o tras
  dos intentos fallidos con hipótesis distintas.
- Redactar o rehacer una spec o el encargo de un entregable, y rehacer lo rechazado, van a un `Agent` con el modelo
  capaz y su marca `[opus: <motivo>]`: el autor es el agente capaz, sin una segunda opinión aparte. Una decisión
  compleja de la supervisora o del orquestador se resuelve con lo documentado y, si eso no la zanja, con el panel de
  decisión.
- Con `austerity: true` en la pieza `agent-model-gate` se deniegan Opus y Fable aunque lleven marca. Mientras dure, las
  piezas que irían a un modelo más capaz (redactar o rehacer una spec, rehacer lo rechazado, una pieza compleja) van a
  Sonnet; una decisión que lo documentado no zanja sigue yendo al panel de decisión, que se queda en el modelo capaz.
- A una sesión que ya existía no se le cambia el modelo por iniciativa propia: se dice y elige el desarrollador.
- Un modelo fuera de lo que el desarrollador configuró, o que se factura aparte, es una decisión de dinero: espera al
  desarrollador.
