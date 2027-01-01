---
name: panel-de-decision
description: Resuelve y registra una decisión delegada por consenso, y elige en qué proyectos ajenos basarse. Use on panel de decisión, dudas sin precedente en trabajo desatendido, o siempre que haya que elegir proyectos en los que basar un trabajo (básate en algo de GitHub, busca un proyecto parecido, reutiliza algo que ya exista).
---

# Panel de decisión: varios agentes deciden lo que iba a ser una pregunta

Una sesión desatendida que se para a preguntar deja el trabajo parado hasta que alguien vuelve al ordenador. Este
panel sustituye esa pregunta por una decisión razonada, anotada y reversible.

## Cuándo se usa
- **Sí:** una decisión que las fuentes no zanjan (callan o se contradicen) y que, sin este panel, se le preguntaría al
  desarrollador: alcance ambiguo, una elección de producto sin precedente, dos lecturas de la spec que entregan cosas
  distintas o una prioridad entre objetivos.
- **Siempre, sin que nadie lo pida:** elegir en qué proyectos ajenos basar un trabajo (última sección).
- **No hace falta:** si las fuentes ya lo dicen (la orden, el `CLAUDE.md` y las reglas del proyecto, `~/.claude/rules`,
  el registro de decisiones del proyecto, las memorias), se decide directamente. Si es una comprobación, la hace un
  agente y se decide con su resultado.
- **Nunca decide un límite duro.** La lista es una sola, la de `despliegue-y-limites-duros.md`, donde esté instalada, más
  lo que añadan las reglas del proyecto. Sin esa regla: dinero, credenciales y cuentas, permisos, datos que solo sabe él,
  borrar lo que no se recupera, reescribir historia publicada, envíos a terceros e infraestructura compartida.

  Eso no se hace, no para nada más y se apunta en la cola de preguntas del proyecto con «No hacerlo» por defecto,
  diciendo qué bloquea. Cuándo se le pregunta lo define la regla de trabajo desatendido (paso 4b).
- **Nunca rellena un dato legal, fiscal, de identidad o de contacto:** queda un hueco visible. Un valor provisional solo
  vale para una preferencia suya.
- **Aprobaciones que una regla le reserva** (una imagen, una voz): el panel elige el candidato provisional para que el
  trabajo no se pare, y la aprobación queda apuntada.

## Cómo
1. **Dossier** (lo escribe quien convoca; menos de una página):
   - la pregunta en palabras llanas;
   - de 2 a 4 opciones, cada una con qué pasa justo después y qué cuesta;
   - las fuentes miradas, con ruta y cita corta, y por qué no bastan;
   - qué es reversible y cómo se desharía;
   - los límites que ninguna opción puede cruzar.

   Varias dudas pendientes van en un solo panel: cada miembro vota todas.
2. **Tres miembros como máximo (tres o cinco al elegir proyectos base), lanzados a la vez** en un solo mensaje con la
   herramienta `Agent`:
   - el modelo más capaz disponible, con esfuerzo alto;
   - solo lectura: no editan, no commitean, no envían nada y no preguntan a nadie;
   - mismo dossier para todos, cada uno con su enfoque:
     1. **Intención del desarrollador:** qué se sigue de sus órdenes escritas y de sus decisiones anteriores.
     2. **Riesgo y reversibilidad:** qué puede salir mal y cuánto cuesta deshacerlo. El criterio es la opción óptima
        para terminar el trabajo; la reversibilidad solo desempata entre opciones igual de buenas.
     3. **Entrega desatendida:** qué opción termina antes el objetivo con menos trabajo tirado y sin depender de él.
   - **El panel siempre devuelve una opción.** Nunca «preguntar al desarrollador».
   - Cada uno devuelve, por cada duda: la opción y su confianza (alta, media o baja), hasta tres motivos con su fuente,
     el mejor argumento contra su propia elección, qué le haría cambiar de voto y su voto aparte sobre el rumbo
     (paso 4b).
3. **Discusión:** si no hay unanimidad, una segunda ronda. A cada miembro se le manda, con `SendMessage` a su id, la
   posición y los motivos de los demás; contesta al argumento contrario más fuerte y mantiene o cambia su voto.
   Como mucho, dos rondas.
4. **Regla de decisión:**
   - Unanimidad o mayoría: decidido. Unanimidad es el voto de todos los miembros (3 de 3, o 5 de 5), también en el paso 4b.
   - Empate a tres bandas: gana la opción más reversible de las votadas; si siguen empatadas, la que no toca usuarios
     reales ni datos sin copia.
   - Quien convoca no vota y no reabre la decisión si no aparece un hecho nuevo.

4b. **Voto aparte: ¿es un rumbo radical?** Es radical si elegir mal obligaría a tirar o rehacer una parte grande del
   trabajo futuro (otra arquitectura o stack, abandonar o redefinir una spec entera). Solo sale «sí» por unanimidad
   de todos los miembros, con el coste escrito. Si sale sí, se pregunta al desarrollador en cuanto se pueda, se aparca lo afectado y todo
   lo demás sigue. Si sale no, se aplica la opción del panel y se sigue. Antes de la tanda final solo se le
   preguntan, además, la tanda parcial y las reanudaciones caras: lo define la regla de trabajo desatendido
   (`desatencion-sin-preguntas.md`), donde esté instalada.
5. **Se anota y se sigue.** En el registro de decisiones del proyecto se escribe una entrada fechada con la pregunta y
   la decisión, los votos (3-0, 2-1), el motivo principal y la objeción del que discrepó, la fuente («panel de N
   agentes»), cómo se deshace, y `radical: sí/no (votos)` con su coste. Donde esté instalada la cola de preguntas, también con
   `ask-queue decide … --by panel`, que es lo que llega a la página del desarrollador. Después se
   ejecuta, sin diálogo a mitad del flujo.

## Lo que no se hace
- No se convoca un panel para lo que ya dicen las fuentes, ni para un «¿sigo?».
- No más miembros de los que dice el paso 2, ni rondas sin fin: tras la segunda, decide la regla del paso 4.
- No se presenta el resultado del panel como respuesta del desarrollador: su fuente es el panel.
- El desarrollador puede revertir cualquier decisión del panel; si lo hace, se anota y manda su respuesta.

## Elegir en qué proyectos basarse
Se convoca aunque nadie lo pida cuando un trabajo se va a basar en código ajeno y falta decidir de quién. No se convoca para
instalar una librería corriente ni si el desarrollador ya nombró el proyecto.

- **Tres miembros, o cinco** si hay más de tres candidatos. Nunca un número par. Con cinco, los dos enfoques añadidos son **material
  útil** (cuánto aporta cada candidato a cada capacidad) y **adaptación** (licencia, dependencias y cuánto habría que
  reescribir).
- **El dossier** lleva las capacidades que hacen falta y los candidatos: proyectos parecidos y con buena reputación, cada
  uno con su commit exacto, licencia, estrellas y actividad.
- **Cada miembro lee el código** de los candidatos en ese commit, no solo su ficha o su README, y dice por capacidad qué
  ficheros la aportan y qué falta.
- **Decide si hay suficiente material útil para lo que se necesita.** Las estrellas y la fama solo orientan: un proyecto
  famoso con poco que aprovechar pierde ante uno pequeño que cubre más.
- **Se vota proyecto a proyecto:** entran los que tengan mayoría, tres como máximo (los más votados).
- **El resultado** son de uno a tres proyectos, cada uno con su papel, lo que aporta a cada capacidad y lo que no se toma de
  él. Pasa a la sección `## Reuse` de la spec (`docs/openspec/reuse.md` del proyecto o de `~/.claude/`). Si ninguno tiene
  material suficiente, se dice y el trabajo es propio.
