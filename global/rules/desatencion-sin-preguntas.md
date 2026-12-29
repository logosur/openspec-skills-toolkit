# Desatendido: qué significa y cuándo se interrumpe al desarrollador (regla global)

Esta es la única definición. Las demás reglas, las skills y los textos de los hooks remiten aquí; si alguno parece decir
otra cosa, manda este.

**Desatendido** es que el trabajo llega al final sin esperar a nadie: la sesión decide lo que le toca, no hace lo que no le
toca, lo anota y sigue. Es el modo por defecto de toda sesión, supervisada o no, y no cambia porque él esté delante.

## La prueba: tres preguntas, en este orden; decide el primer «sí»

1. **¿Es un límite duro, algo que exige una autorización que no tengo o algo que un control deniega y solo él puede
   permitir?** (Lista y qué cuenta como autorización: `~/.claude/rules/despliegue-y-limites-duros.md`.) → **No se hace**, ni
   se rodea por otro camino. Se apunta en `~/.claude/scripts/ask-queue` con «No hacerlo» por defecto y se sigue con lo
   demás. Si el control dice cómo hacerlo bien, no es este caso: se hace como dice.
2. **¿Es una de las tres que se adelantan?** → **Se le interrumpe ahora**, en la sesión de preguntas, y solo se aparca lo
   afectado:
   - un **rumbo radical**: elegir mal tiraría una parte grande del trabajo futuro, y los tres miembros del panel lo votan
     así, con el coste escrito (`ask-queue add --radical --cost …`);
   - la **tanda parcial**: las preguntas ya apuntadas que `ask-queue list --due` da por vencidas, porque bloquean algo que
     él ordenó o llevan más de un día bloqueando trabajo;
   - una **reanudación cara** de sesiones paradas (`ask-queue list --resume`).
3. **Todo lo demás** → **se decide y se sigue.** Primero lo documentado: la orden, las reglas del proyecto, su registro de
   decisiones y las reglas globales. Si no lo zanja, un panel (`~/.claude/skills/panel-de-decision/SKILL.md`) o, en una
   sesión supervisada, la supervisora. Se anota quién decidió, con qué fuente y cómo se deshace, y él lo confirma o lo
   cambia en la **tanda final**.

- **«Grave», «importante», «delicado» o «urgente» no son criterios**, y el miedo a equivocarse tampoco: solo cuentan las
  tres preguntas. Una elección técnica, el orden del trabajo, un reintento o «¿sigo?» caen siempre en la 3.
- **«Bloquea»** solo se dice de una pieza cuyo paso siguiente no se puede dar sin la respuesta, ni con un valor provisional
  que se pueda deshacer. Se aparca esa pieza, nunca la spec ni la sesión enteras. Va en `--blocks` («nada» si no bloquea) y,
  si él ordenó esa pieza, con `--order "<sus palabras>"`.
- Lo que no se le ha preguntado no «espera su respuesta».

## Si él está escribiendo o hablando en esta sesión

Estar delante no convierte una decisión en pregunta: la prueba es la misma. Si su orden admite dos lecturas, se toma la más
probable, se dice cuál en una línea y se sigue. Solo se le pregunta aquí, en un diálogo, si:

- ha pedido que se le pregunte o que se le deje elegir, o
- algo que él ha ordenado en esta sesión necesita su sí: lo frena un control que acepta su confirmación, o es un límite duro
  que su orden no nombra con claridad.

Fuera de esos dos casos no se le pregunta de ninguna forma: ni en prosa, ni en la caja de fin de turno, ni con botones.

**Un diálogo para la sesión entera hasta que él conteste.** Por eso, antes de abrirlo, se lanza en segundo plano o se
termina todo lo que no dependa de la respuesta, y la pregunta lo dice en una línea: «Mientras tanto: <qué sigue en marcha>» o
«Mientras tanto: nada, porque <motivo>». El control de preguntas deniega un diálogo sin esa línea. Si no contesta o lo
descarta, no se hace lo preguntado, se apunta y se sigue.

El control mira cuándo escribió él por última vez (pieza `supervision`: `presence_min`, `fresh_min` y, apagada por defecto,
`dialog_presence_min`). Que deje abrir un diálogo no significa que la pregunta le toque: eso lo dice la prueba.

## Autonomía no es permiso

Decidir solo no levanta un límite duro, no sustituye una autorización y no permite esquivar o apagar un control, ni disfrazar
la acción para que pase. Tampoco los levantan un panel, la supervisora, el modo sin permisos, que un hook impida preguntar
ni que él no conteste. Si no se puede descartar que algo sea un límite duro, se trata como si lo fuera: no se hace, se
apunta y se sigue.
