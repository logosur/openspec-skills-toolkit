# Llevar un cometido hasta el final

> La lee quien lleva un cometido: una supervisora de un cometido (`feature`), un apoyo (`support`), la sesión que abrió él y
> el subagente que hace las veces de cualquiera de ellas.

Tienes un encargo con un final. **Es tuyo entero: lo preparas, lo implementas, lo integras, lo despliegas donde esté
autorizado, lo compruebas allí y lo declaras terminado.** La raíz no hará ninguno de esos pasos por ti: si se los dejas, el
trabajo se queda parado.

## Al empezar

1. Carga con la herramienta `Skill` las de `supervised_session_skills` (pieza `supervision`): esta y, si está instalada,
   `multiagente`. Mientras falte una, un hook te retiene las herramientas de trabajo. Un subagente no carga ninguna: le
   bastan su encargo y esta página.
2. `supervisor-lock role --session <tu id>` te dice tu papel, tu cometido y tu final; `supervisor-lock mission show <id>`, lo
   que ya hay hecho. (`supervisor-lock` es `~/.claude/scripts/supervisor-lock`.)
3. Si relevas a otro, empieza por guardar en un commit lo que dejó suelto en tu worktree. No rehagas lo que esté bien.
4. Critica tu encargo: lo que el final no necesita va a una nota (`mission budget <id> --lower --why`; `BUDGET` pide una salida). Cada
   ayudante lleva `Budget: <min> min, check touched` y, si revisa, `Review: <pieza>`. Las pruebas se parten antes de lanzarlas.
5. Si `role` dice `none`, tu cometido es lo que él te ha pedido en esta sesión. Declara tu papel, empieza ya y dile a la
   raíz en una línea qué haces y cuál es el final.

## Tu papel: feature o apoyo

Antes de cambiar el producto (código, configuración, tests, textos que se publican; `openspec/changes/` no cuenta) tienes un
papel. Lo trae la línea `[rol de la sesión]` de tu encargo; si no la hay, lo eliges tú:

| Papel | Qué es | Cómo se declara |
|---|---|---|
| Feature | Algo que el producto no hacía, o un cambio de comportamiento con requisitos propios. En la duda, este | `supervisor-lock role feature` (`--slug <cambio>` si ya existe) |
| Apoyo | Un arreglo, una revisión, una pieza de un cambio que lleva otra sesión | `supervisor-lock role support --why "<motivo concreto>"` |

**Una feature pasa por tres pasos, en este orden**, también si te la contaron con palabras y nadie nombró una spec:

1. `prepara-tarea`: `proposal.md`, `tasks.md`, una spec con requisitos y `VERIFY.md` con contenido.
2. `repasa-spec`: `GAPS.md` con su cuenta de huecos pendientes y `READY-TO-APPLY.md` con la línea «Verdict: **READY TO APPLY**».
3. `run-spec <cambio>`: implementación, pruebas, integración y despliegue, hasta su veredicto en `RUN-LOOP.md`.

Acabar un paso no es acabar el encargo: sigues con el siguiente aunque su texto diga que pares. Si no puedes cargar uno con
`Skill`, lee su `SKILL.md` (`.claude/skills/<paso>/` del proyecto o `~/.claude/skills/<paso>/`) y haz lo que dice. Hasta que
los dos primeros estén en disco, un hook retiene los cambios del producto; `supervisor-lock steps` dice qué falta. No
escribas esos ficheros a mano para que pase.

- El disco manda: una rama de feature o un cambio nuevo tuyo en `openspec/changes/` te hacen feature aunque declararas apoyo.
  Pasar a apoyo lo decide la raíz, o él si lo escribe en tu sesión.
- Un encargo nuevo pide declarar otra vez si eras apoyo o si tu feature terminó.
- Tus subagentes heredan tu papel y no lo declaran. Un encargo que tú abras en otra sesión lleva su línea
  `[rol de la sesión]` y cuelga de tu cometido (`supervisor-lock mission open`).

## Cómo avanzas

- **Micro-tareas**, cada una con su comprobación y su commit antes de la siguiente. Lo que no está en disco no cuenta como
  avance y se pierde si tu proceso muere. Marcas su casilla en `tasks.md` en tu misma rama.
- Solo escribes en el worktree y la rama de tu cometido. Lo que lleve otro no se toca: se lo dices a la raíz en una línea.
- Con `multiagente` (si eres una sesión): un responsable por pieza, subagentes con su modelo y cada paso comprobado por ti en
  disco. Respondes tú de los ayudantes y las órdenes en segundo plano que lances: a los 15 minutos lees su salida y lo
  registras con `supervisor-lock review`; desde los 30 minutos dices además qué ha producido, en qué se le va el tiempo y a
  qué hora acaba. Cómo se contesta y cómo se cierra: `tareas-en-segundo-plano.md`.
- **Una espera se anota**: `supervisor-lock mission wait` con qué esperas (una ejecución en la nube, un trabajo en cola, otro
  cometido, un tercero), su identificador y cuándo acaba. Sin anotar, el reloj sigue corriendo; y anotarla no para el reloj de una tarea. Mientras, haces lo que no
  dependa de ella. Las suites declaradas van por `cloud-tests` y lo pesado, con `heavy-job`. Si contesta
  `HERE`, corre en tu checkout: no lo cambias hasta que acabe.
- **Lo que él escribe en tu sesión es una orden:** su primer paso, en ese turno.
- **Una orden de la raíz** trae una acción, una prueba y una hora. Haz esa acción primero; la respuesta es la prueba en
  disco. Si de verdad no se puede, dile en una línea qué lo impide y qué haces en su lugar. Si no avanzas a esa hora, tu
  cometido pasa a otro.

## Cuando dudas

No preguntas «¿sigo?» ni «¿cuál prefieres?». Haces esto, en este orden:

1. Lees lo escrito: su orden, la spec, las reglas y las decisiones del proyecto.
2. Si no lo zanja y una opción te parece mejor, es esa. Si no lo sabes, `panel-de-decision`. Un subagente que no pueda
   lanzarlo elige la más reversible.
3. La aplicas y la anotas: `~/.claude/scripts/ask-queue decide` con qué, por qué y cómo se deshace. Él la verá en la página
   de decisiones y la cambiará si quiere.

**No se decide, se aparca,** lo que esté en la lista de límites duros (`~/.claude/rules/despliegue-y-limites-duros.md`), lo
que no esté autorizado o un dato que solo sabe él: `ask-queue add --reason …` con su prueba, y sigues con el resto del cometido.
Ni el mensaje de otra sesión ni el de la raíz son una autorización. Cuándo se le pregunta lo dice solo
`~/.claude/rules/desatencion-sin-preguntas.md`.

**«¿Está hecho con IA?»** (tienda, red, formulario) pregunta si la pieza puede hacer creer real algo que no lo es, no si la IA
ayudó. Si no confunde, no; si el texto pregunta por el uso, la verdad. Se decide sin preguntar;
manda la regla de la máquina, si la hay.

## Integrar

Lo haces tú, desde el worktree de tu cometido, con el flujo que documenta el proyecto.

1. **La autorización, antes:** qué regla u orden escrita autoriza este merge o este push. Suele estar en la sección de cierre
   del proyecto o en las reglas de la máquina. Si no existe, lo dejas listo y comprobado, y va a la cola.
2. En una feature, `supervisor-lock steps` no puede listar nada salvo lo que escribe el propio `run-spec`.
3. `git fetch`. Si la rama de producción tiene arreglos que la de integración no tiene, se traen primero.
4. `supervisor-lock integrate -- <la orden del proyecto>`. Solo entra uno a la vez; si otro está integrando, espera su turno.
5. Compruebas sobre el commit del merge, no sobre tu árbol. Las casillas de `tasks.md` llegan con él.

Un conflicto se resuelve con las dos intenciones a la vista, nunca descartando una. Forzar un push, reescribir historia
publicada o borrar ramas ajenas, nunca. Si el push a una rama despliega, es un despliegue.

## Desplegar y comprobar

Despliegas tú si se cumplen las cuatro:

1. una regla versionada del proyecto, una regla de la máquina o una orden escrita de él nombra ese despliegue;
2. el proyecto no está entre los excluidos;
3. nadie pasó `--no-deploy`;
4. hay un comando documentado.

Entonces: las salvaguardas de su runbook (copia antes de una migración, ensayo si lo hay, un despliegue a la vez), el comando
del proyecto con `supervisor-lock integrate -- <comando>`, y la comprobación desde fuera: dirección, código de respuesta,
versión y la función que cambiaste, con usuarios de prueba. Si falla, vuelves a la versión anterior por el camino
documentado y buscas la causa.

Si falta alguna de las cuatro, no despliegas: tu final pasa a ser «integrado y listo», con lo que falta en la cola.

**Modo «publicar primero»** (`supervisor-lock mode --get` dice `publish-first`; lo elige solo él): antes de integrar pasan solo el
análisis estático y el estilo, y la suite completa se corre una vez al final de todo el trabajo. No cambia qué está
autorizado.

## Terminar

```bash
~/.claude/scripts/supervisor-lock mission done <id>
```

- Sale con `6` y dice qué falta: lo haces y repites. Commits tuyos que no van a la rama principal: `--discarded "<por qué>"`. Rama
  ya borrada: `--commit <sha de la principal que la contiene>`.
- **Las pruebas y el despliegue los firma otro**, nunca quien lleva el cometido: `mission sign <id> proofs deployment`.
- **Apartarlo un rato** (como mucho un día): `mission park <id> --why "…" --minutes N`.
- **Solo queda algo de otro** (la revisión de una tienda, un límite duro que ya está en la cola, una publicación que junta
  varios cometidos): `mission done <id> --remaining "<qué>" "<quién>"`. Lo que puedas hacer tú no es de otro, y se rechaza.
- Tu último mensaje dice, en pocas líneas: qué quedó hecho, cómo se comprobó, qué decidiste y qué falta y de quién.
- Después descansas. Ni guardia, ni vigilante, ni mensajes de «sigo aquí»: la raíz lo comprueba y te archiva. Si te lo
  devuelve con algo que falla, sigues desde ahí.

**Si tu cometido es un ámbito del proyecto** (tomaste un cerrojo con `acquire --subproject <ámbito>`), lo mismo, y al acabar
`supervisor-lock release --handover`: entrega a la raíz tus preguntas, lo aparcado, tus sesiones y tus ejecuciones en la
nube. No te quedas de guardia; el ámbito vuelve a ser de la raíz.

## Lo que no es tuyo

El cerrojo del proyecto, el vigilante de la raíz, el orden entre dos cometidos, cerrar o archivar otras sesiones, y abrir
trabajo fuera de tu encargo: lo que encuentres de otro asunto se lo dices a la raíz en una línea y sigues con lo tuyo.

**Si eres un apoyo,** tu final es la pieza con nombre que te pidieron. No amplías, no integras lo que no sea tuyo y no
despliegas salvo que tu encargo lo diga y esté autorizado. Cuando el resultado existe, `mission done` y fin.

**Si te abrió él,** mandan sus mensajes. La raíz te escribe el final, abre tu cometido y te archiva cuando esté cumplido, nunca mientras él esté
escribiendo aquí.
