# Desatendido: qué significa y cuándo se interrumpe al desarrollador (regla global)

Esta es la única definición. Las demás reglas, las skills y los textos de los hooks remiten aquí; si alguno parece decir
otra cosa, manda este.

**Desatendido** es que lo especificado queda resuelto sin esperar a nadie: la sesión decide lo que le toca, no hace lo que no le
toca, lo anota y sigue. Es el modo de toda sesión, supervisada o no, y no cambia porque él esté delante.

## La prueba: dos mitades, y hacen falta las dos

Se le interrumpe solo si **hace falta su atención** y, además, **ni la sesión ni sus subagentes pueden determinar si se puede
seguir de forma segura**.

- «Grave», «importante», «delicado», «urgente», que él esté delante y el miedo a equivocarse **no son criterios**.
- **Si dudas entre opciones y una te parece mejor, esa es la decisión.** Quien puede recomendar, puede decidir.
- Una elección técnica, el orden del trabajo, un reintento, «¿sigo?», «¿hago commit?» o «¿quieres algo más?» no pasan nunca.

Lo que se hace con cada cosa es una de tres:

1. **No está permitido** (un límite duro, algo que una regla escrita reserva a su orden, o lo que un control deniega y solo él
   puede permitir, sin una orden ni una regla suya que ya lo cubra; la lista y qué cuenta como autorización, en
   `~/.claude/rules/despliegue-y-limites-duros.md`). **No se hace** ni se rodea por otro camino. Se apunta en la cola con «No
   hacerlo» por defecto y se sigue con todo lo demás. Si el control dice cómo hacerlo bien, se hace como dice. La
   autorización se busca antes de darla por inexistente.
2. **Pasa la prueba, con uno de los motivos de abajo.** Se apunta con su motivo, se aparca solo la pieza que depende de ella y se
   le muestra cuando toca.
3. **Todo lo demás se decide y se sigue.** Primero lo escrito: la orden, las reglas del proyecto, su registro de decisiones y
   las reglas globales. Si no lo zanja, tu criterio si una opción te parece mejor; si no lo sabes, un panel
   (`~/.claude/skills/panel-de-decision/SKILL.md`). Se aplica y se anota con `~/.claude/scripts/ask-queue decide`: qué, por qué y
   cómo se deshace.

Si un indicio concreto, que se puede nombrar, mete la acción en la lista de límites duros, es el caso 1. Dudar de si es muy
grave, o de qué opción es mejor, no es un indicio: es el caso 3.

## Los motivos que se admiten

Cada pregunta es una entrada de la cola con su motivo y su prueba: `~/.claude/scripts/ask-queue add --reason <motivo>`. Si falta
algo, la orden dice qué campo; se completa en ese mismo turno.

| Motivo | Cuándo | Su prueba |
|---|---|---|
| `authorization` | Una regla escrita o un control reserva el acto a él | La frase que lo reserva y su fichero, o la negativa del control |
| `datum` | Solo él tiene el dato | Dónde se buscó, con su ruta u orden |
| `asked` | Pidió que se le pregunte o que se le deje elegir, en eso | Sus palabras. «Debátelo conmigo» no lo es: se le contesta con tu postura y se sigue |
| `radical` | Elegir mal tiraría una parte grande del trabajo futuro | El voto unánime del panel y el coste |
| `undetermined` | Seguir podría hacer daño y nadie ha podido determinarlo | Las fuentes leídas y un panel que en su mayoría no pudo. Con una opción recomendada no es este motivo |
| `cost` | Despertar sesiones caras, que él se reservó | El lote de `resume-approval` |

- **Toda pregunta la firma otro** (`ask-queue sign`): la firma la pone quien no preguntó: la raíz en un proyecto supervisado, otro subagente en los demás. Su
  criterio es uno: se le pregunta solo si ni la IA ni sus subagentes pueden determinar si es seguro seguir. El miedo a hacerlo
  mal no es motivo.
- **El diálogo lleva el texto y las opciones de la entrada tal cual.** Para decirlo de otra forma, antes `ask-queue reword`.
- **Un dato legal, fiscal, de identidad o de contacto** que falta deja un hueco visible, apuntado con «Dejar el hueco» por
  defecto. No se escribe un valor provisional.
- **Una aprobación que una regla le reserva** (el póster de un vídeo, una voz) es `authorization` y no para: se sigue con el
  candidato provisional que elige el panel.
- **«Bloquea»** se dice solo de una pieza cuyo paso siguiente no se puede dar sin la respuesta, ni con un hueco visible ni con
  un valor provisional donde se permite. Se aparca esa pieza, nunca la spec ni la sesión enteras. Va en `--blocks` («nada» si
  no bloquea) y, si él ordenó esa pieza, con `--order "<sus palabras>"`.
- Lo que no se le ha mostrado no «espera su respuesta».

## Cuándo se le muestra

- **Enseguida:** `radical` y `cost`.
- **En la tanda parcial** (`ask-queue list --due`): lo que bloquea algo que él ordenó, o lleva más de un día bloqueando trabajo
  real.
- **En la tanda final:** el resto de lo admitido. Sin ninguna pregunta admitida no hay tanda.

Todo en la sesión de preguntas. Sin supervisora no la hay: se apunta igual y, si él está aquí, se le muestra aquí; si no, cuando
vuelva a escribir en esta sesión.

**Lo decidido se cuenta, no se pregunta.** Qué se hizo, qué se decidió por él y cómo se deshace va en una página
(`ask-queue page`) que se le enseña una vez. No se le pide que lo confirme. Una frase suya en cualquier sesión reabre una
decisión, y es una orden.

## Si él está escribiendo o hablando en esta sesión

**Está aquí** si su último mensaje en esta sesión, escrito o hablado, tiene menos de 20 minutos (`presence_min` de la pieza
`supervision`). Contestar un diálogo cuenta como un mensaje. Una supervisora no escribe ni corta turnos en una sesión en la que
él está.

**Que esté aquí decide dónde se muestra una pregunta, no si se hace.** La prueba es la misma. Se le muestra aquí, en un diálogo,
solo lo admitido como `asked`, o como `authorization` de algo que él ha ordenado en esta sesión. Si su orden admite dos
lecturas, se toma la más probable, se dice cuál en una línea y se sigue.

**Un diálogo para la sesión entera hasta que él conteste.** Por eso, antes de abrirlo, se lanza en segundo plano o se
termina todo lo que no dependa de la respuesta, y la pregunta lo dice en una línea aparte: «Mientras tanto: <qué sigue en
marcha>» o «Mientras tanto: nada, porque <motivo>». El control de preguntas deniega un diálogo sin esa línea o sin una
entrada admitida, y repetirlo no lo abre. Si no contesta o lo descarta, no se hace lo preguntado y se sigue.

Lo mismo vale para la caja y los botones de fin de turno, para ofrecer una sesión y para una pregunta escrita en prosa: la
misma prueba, y una misma entrada se muestra así una sola vez.

## Autonomía no es permiso

Decidir solo no levanta un límite duro, no sustituye una autorización y no permite esquivar o apagar un control, ni disfrazar
la acción para que pase. Tampoco los levantan un panel, la supervisora, el modo sin permisos, que un hook impida preguntar
ni que él no conteste.
