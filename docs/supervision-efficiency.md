# Supervisión y coste por objetivo

El vigilante decide si hay algo que atender. La auditoría conserva también los recuentos informativos y las órdenes
aplazadas. Mientras la pausa sea válida no interrumpe a la raíz. Al vencer vuelve a exigirse una decisión. Un registro
ilegible se anuncia sin bloquear el fin de turno. Una incidencia de máquina tiene un único destinatario entre las raíces
con latido reciente. Se prefiere el checkout configurado en `effort.standing_to`.

La hora de la raíz incluye un control sobre su hilo y otro sobre la unión de transcripciones de sus ayudantes y de los
portadores de misiones abiertas. Una misma ruta se cuenta una vez. Con actividad reciente sigue siendo necesaria una
explicación al alcanzar el doble del presupuesto horario, incluso si se acaba de abrir una misión. No se interrumpe un
proceso por llegar a ese umbral. Este presupuesto mide volumen de contexto, incluidas las lecturas de caché.

El registro conserva seis campos bajo `## Resumen operativo` al principio del archivo. Use Objetivo, Responsable, Resultado,
Evidencia, Pendiente y Siguiente. Si faltan, la raíz puede recuperar referencias de las doce misiones recientes. Se
mantiene el límite de 1200 caracteres. El resumen no acredita el cierre. La verificación de un cambio archivado tras retirar
su copia comprueba los documentos del commit de integración y la integración de la rama por separado.

En la configuración privada de supervisión, `brief_notes_aliases` asocia la ruta absoluta del checkout a un nombre de
carpeta de la bóveda. Se requiere que el frontmatter de README.md confirme la ruta en `repositorio` o en el array JSON
`rutas`. Si solo figura una URL, `brief_notes_repositories` permite vincular cada checkout a su URL HTTPS exacta, verificada
antes de configurarla. Nunca se buscan coincidencias parciales ni se acepta una carpeta enlazada. Se conserva únicamente el
título más reciente en el resumen. Solo el destinatario de un relevo confirmado recibe el extracto acotado.

Para medir el efecto use contadores separados de lectura y escritura de caché, entrada, salida, tiempo y llamadas de todo
el árbol. Compare la misma tarea con evidencia de aceptación equivalente mediante `scripts.toolkit.efficiency`. Una señal
suprimida acredita una oportunidad de ahorro. Las pruebas de entrega rota, reintento, hora de vencimiento y sucesión de la
raíz deben seguir pasando. Evite generar trabajo duplicado para fabricar una comparación.

## SE-QUIET

Defer valid pauses without hiding expired deadlines or unreadable ledgers.

## SE-TRANSFER

Match the exact checkout and send a delta for unchanged operational content.

## SE-BUDGET

Elect one live root and account for shared work without duplicate paths.

## SE-DELIVERY

Retain undelivered edges for the same owner and isolate failed recovery attempts.

## SE-ARCHIVE

Check archived evidence from the integration branch after retiring a worktree.

## SE-IMPORTS

Reject new cyclic supervisor imports, including dependencies moved from deferred to module scope.

## SE-MEASURE

Reject savings claims when lower cache reads mask growth in combined input, writes and output.
