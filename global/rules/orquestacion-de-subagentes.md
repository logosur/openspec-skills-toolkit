# Subagentes: pocos, bien empaquetados y con todo lo necesario (regla global)

Por qué: un agente nuevo carga unos 100.000 tokens antes de hacer nada y, si edita, gasta cerca de un tercio de su coste
en orientarse. Muchos agentes pequeños, o repetir un encargo, lo multiplican.

- **Una consulta corta no es un agente:** lo que la sesión resuelve sola en unas cinco llamadas (buscar, leer un
  fichero, comprobar que algo existe) lo hace ella.
- **Un agente por pieza independiente, con todo lo suyo:** todas sus preguntas en un solo encargo; sus micro-tareas son
  pasos de ese encargo, cada una con su comprobación antes de la siguiente, nunca un agente cada una.
- **Preguntas relacionadas sobre el mismo material, a un solo agente;** en paralelo solo material o ficheros disjuntos.
- **Seguimiento de la misma pieza** (corrección, siguiente paso, error observado): al mismo agente con `SendMessage`
  si su última actividad fue hace 5 minutos o menos, o si su contexto es menor que el de uno nuevo. Si no, a un agente
  nuevo cuyo encargo lleve el resultado anterior (ficheros, hallazgos, el error exacto) para que no explore otra vez.
- **Agentes nuevos deliberados** (no son relanzamientos; se dicen en `description`): cambio de rol o de modelo,
  verificación independiente o lectura a ciegas, cada miembro del panel de decisión y las fases con contexto limpio.
- **Plan antes de lanzar:** la lista de tareas dice qué agentes habrá y qué pieza lleva cada uno.
- **Asesor:** una consulta con todas las preguntas abiertas en ese momento, en los puntos que fija la regla de modelo
  por rol. Su tope no lo impone ningún hook; con el módulo `usage` lo mide `usage-watch` (`advisor-excess`).
- **Se mide, no se deniega:** con el módulo `usage`, `usage-watch agents` da estas cifras y `subagent-churn` avisa a la
  supervisora del proyecto. Ningún hook deniega un lanzamiento por cómo está empaquetado.
