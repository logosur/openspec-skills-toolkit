# Desatendido: qué significa y cuándo se interrumpe al desarrollador (regla global)

Esta es la única definición. Las demás reglas, las skills y los textos de los hooks remiten aquí; si alguno parece decir
otra cosa, manda este.

**Desatendido** es que el trabajo llega al final sin esperar a nadie: la sesión decide lo que le toca, no hace lo que no le
toca, lo anota y sigue. Es el modo por defecto de toda sesión, supervisada o no, y no cambia porque él esté delante.

## La prueba: tres preguntas, en este orden; decide el primer «sí»

1. **¿Es un límite duro, algo que una regla escrita reserva a su orden o a su sí, o algo que un control deniega y solo él
   puede permitir, sin que ninguna orden ni regla suya lo cubra ya?** (Lista y qué cuenta como autorización:
   `~/.claude/rules/despliegue-y-limites-duros.md`.) → **No se hace**, ni se rodea por otro camino. Se apunta en
   `~/.claude/scripts/ask-queue` con «No hacerlo» por defecto y se sigue con lo demás. Si el control dice cómo hacerlo
   bien, no es este caso: se hace como dice.
   **Única excepción:** si él lo ha ordenado en esta sesión y está aquí (más abajo se dice cuándo), se le pide su sí ahora,
   en un diálogo. Sin ese sí, no se hace.
2. **¿Es una de las tres que se adelantan?** → **Se le interrumpe ahora**, en la sesión de preguntas, y solo se aparca lo
   afectado:
   - un **rumbo radical**: elegir mal tiraría una parte grande del trabajo futuro, y los tres miembros del panel lo votan
     así, con el coste escrito (`ask-queue add --radical --cost …`);
   - la **tanda parcial**: las preguntas ya apuntadas que `ask-queue list --due` da por vencidas, porque bloquean algo que
     él ordenó o llevan más de un día bloqueando trabajo;
   - una **reanudación cara** de sesiones paradas (`ask-queue list --resume`).

   Sin supervisora no hay sesión de preguntas: se apunta igual, se aparca solo lo afectado y se sigue. Si él está aquí, se le
   pregunta aquí; si no, se le presenta cuando vuelva a escribir en esta sesión.
3. **Todo lo demás** → **se decide y se sigue.** Primero lo documentado: la orden, las reglas del proyecto, su registro de
   decisiones y las reglas globales. Si no lo zanja, un panel (`~/.claude/skills/panel-de-decision/SKILL.md`) o, en una
   sesión supervisada, la supervisora. Se anota quién decidió, con qué fuente y cómo se deshace, y él lo confirma o lo
   cambia en la **tanda final**.

- **«Grave», «importante», «delicado» o «urgente» no son criterios**, y el miedo a equivocarse tampoco: solo cuentan las
  tres preguntas. Una elección técnica, el orden del trabajo, un reintento o «¿sigo?» caen siempre en la 3.
- **«Bloquea»** solo se dice de una pieza cuyo paso siguiente no se puede dar sin la respuesta, ni con un hueco visible,
  ni con un valor provisional donde se permite. Se aparca esa pieza, nunca la spec ni la sesión enteras. Va en `--blocks`
  («nada» si no bloquea) y, si él ordenó esa pieza, con `--order "<sus palabras>"`.
- Lo que no se le ha preguntado no «espera su respuesta».

## Si él está escribiendo o hablando en esta sesión

**Está aquí** si su último mensaje en esta sesión, escrito o hablado, tiene menos de 3 minutos, o tiene como mucho 20 y pide
que se le pregunte o da una orden que necesita su sí. Contestar un diálogo cuenta como un mensaje. Es la única definición de
presencia para preguntarle. Otra cosa es que una supervisora no escribe ni corta turnos en una sesión en la que él escribió hace
menos de 20 minutos.

Estar aquí no convierte una decisión en pregunta: la prueba es la misma. Si su orden admite dos lecturas, se toma la más
probable, se dice cuál en una línea y se sigue. Solo se le pregunta aquí, en un diálogo, si:

- ha pedido que se le pregunte o que se le deje elegir,
- es una de las tres que se adelantan y el proyecto no tiene supervisora, o
- algo que él ha ordenado en esta sesión necesita su sí: lo frena un control que acepta su confirmación, o es un límite duro
  que su orden no nombra con claridad.

Fuera de esos tres casos no se le pregunta de ninguna forma: ni en prosa, ni en la caja de fin de turno, ni con botones.

**Un diálogo para la sesión entera hasta que él conteste.** Por eso, antes de abrirlo, se lanza en segundo plano o se
termina todo lo que no dependa de la respuesta, y la pregunta lo dice en una línea aparte: «Mientras tanto: <qué sigue en marcha>» o
«Mientras tanto: nada, porque <motivo>». El control de preguntas deniega un diálogo sin esa línea. Si no contesta o lo
descarta, no se hace lo preguntado, se apunta y se sigue.

El control de preguntas no coincide del todo con esta definición, y se obedecen los dos:
- Entre los 3 y los 20 minutos solo reconoce que él pidió que se le pregunte, o un mensaje a otro proyecto que la puerta de
  mensajes acaba de denegar. Con cualquier otra orden deniega el diálogo: se apunta y se sigue.
- Puede dejar pasar un diálogo sin que él esté aquí, o uno que no le toca. Entonces es la sesión la que no lo abre, porque
  mandan la prueba y la definición.
- Los minutos son `fresh_min` y `presence_min` de la pieza `supervision`. `dialog_presence_min`, apagada por
  defecto, solo alarga lo que ese control deja pasar tras un diálogo contestado, no la definición: pasados los 20 minutos él ya
  no está aquí y no se le abre otro.

## Autonomía no es permiso

Decidir solo no levanta un límite duro, no sustituye una autorización y no permite esquivar o apagar un control, ni disfrazar
la acción para que pase. Tampoco los levantan un panel, la supervisora, el modo sin permisos, que un hook impida preguntar
ni que él no conteste.

Si un indicio concreto, que se puede nombrar, mete la acción en una categoría de la lista de límites duros, se trata como
uno: no se hace, se apunta y se sigue. Dudar de si es muy grave, o de qué opción es mejor, no es un indicio: eso se decide
con la pregunta 3.
