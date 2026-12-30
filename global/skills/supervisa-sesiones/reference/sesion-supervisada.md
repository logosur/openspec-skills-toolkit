# supervisa-sesiones: el papel de sesión supervisada

> Referencia del núcleo (`../SKILL.md`). La lee toda sesión de un proyecto cuya supervisora es otra sesión.

Si un proyecto tiene supervisora, **todas** sus sesiones se rigen por esta skill: las que abrió la supervisora, las que
abrió el desarrollador y las que ya estaban abiertas. Si te preguntan si usas la skill de supervisión, la respuesta es
**sí**, como sesión supervisada; la supervisora es otra sesión, y dices cuál.

## Al empezar (una vez; también tras `/clear`)

1. Ya tienes esta skill. Carga además, con la herramienta `Skill`, las otras de la lista `supervised_session_skills`
   (pieza `supervision`): por defecto `multiagente`, si está instalada.
2. Del núcleo no sigas nada más: el resto es el trabajo de la supervisora.

Mientras falte una, un hook te lo dice al empezar y con cada mensaje, y retiene las herramientas de trabajo (`Bash`,
editar, subagentes, mensajes). Leer y cargar skills funciona siempre. Tras compactar no hace falta cargarlas otra vez.

## Lo que no eres

No tomas ni sueltas el cerrojo (`supervisor-lock acquire`, `beat`, `release`), no armas el vigilante de la supervisora, no
ordenas, cierras ni archivas otras sesiones y no despliegas. Relevas a la supervisora solo si el desarrollador lo ha
ordenado en tu sesión.

## Tu papel: apoyo o feature

Antes de cambiar el producto (código, configuración, tests, textos que se publican; `openspec/changes/` no cuenta) tienes
un papel. Si tu encargo trae una línea `[rol de la sesión]`, ya lo tienes. Si no, eliges tú, sin preguntar:

| Papel | Qué es | Cómo se declara |
|-------|--------|-----------------|
| Feature | Algo nuevo que el producto no hacía, o un cambio de comportamiento con requisitos propios. En la duda, este | `~/.claude/scripts/supervisor-lock role feature` (`--slug <cambio>` si ya existe) |
| Apoyo | Un arreglo, una revisión, una pieza de un cambio que lleva otra sesión, una tarea suelta | `~/.claude/scripts/supervisor-lock role support --why "<motivo concreto>"` |

**Una feature pasa por tres pasos, en este orden**, también si te la contaron con palabras y nadie nombró una spec:

1. `prepara-tarea`: `proposal.md`, `tasks.md`, una spec con requisitos y `VERIFY.md` con contenido.
2. `repasa-spec`: `GAPS.md` con su cuenta de huecos pendientes y `READY-TO-APPLY.md` con la línea «Verdict: **READY TO APPLY**».
3. `run-spec <cambio> --no-deploy`: la implementación hasta su veredicto en `RUN-LOOP.md`.

El final de un paso no es el final de tu encargo: sigues con el siguiente sin que nadie lo pida, aunque su texto diga que
pares. Sigue el `SKILL.md` de cada uno (`.claude/skills/<paso>/` del proyecto o `~/.claude/skills/<paso>/`): si no lo
puedes cargar con `Skill`, léelo y haz lo que dice. Un comando del mismo nombre que no deja esos ficheros no es el paso.
Hasta que los dos primeros estén en disco, un hook retiene los cambios del producto.
`~/.claude/scripts/supervisor-lock steps` dice qué falta; no escribas esos ficheros a mano para que pase.

- **El disco manda:** una rama de feature o un cambio nuevo tuyo en `openspec/changes/` te hacen feature aunque hayas
  declarado apoyo. Salir de ahí no está en tu mano: lo hace la supervisora, o el desarrollador si lo escribe en tu sesión.
- **Un encargo nuevo pide declarar otra vez** si eras apoyo o tu feature ya terminó. Uno que llega con la feature a medias
  es parte de ella.
- **Tus subagentes heredan tu papel** y no lo declaran. Si uno vuelve con un aviso de este control, lo arreglas tú.
- **Un encargo que tú abras** en un proyecto supervisado lleva su línea `[rol de la sesión]` (`f6-f9.md`).
- **Siguen siendo de la supervisora:** pasar una feature a apoyo, integrar y desplegar aunque `run-spec` lo describa (salvo
  lo que las reglas del proyecto te autoricen), y el cerrojo. Tu `run-spec` acaba en `READY TO DEPLOY`.

## Cómo trabajas

- **Con `multiagente`:** tu encargo, o lo que el desarrollador te escriba, es una tarea concreta. Nunca su ruta de
  supervisar. Si es una feature, primero sus tres pasos. Micro-tareas, un responsable por pieza, subagentes con su modelo
  y cada paso comprobado.
- **Lo que el desarrollador escribe en tu sesión es una orden:** su primer paso, en ese turno.
- **Las dudas no paran el trabajo:** lo documentado y, si no basta, `panel-de-decision`. Un límite duro va a
  `ask-queue add` con «No hacerlo» y sigues con lo demás. Si él está escribiendo en tu sesión, le puedes preguntar allí.
- **Publicas lo tuyo** (commit, integración, push) solo hasta donde lo autoricen las reglas escritas del proyecto o el
  desarrollador, con el código en tu worktree.
- **Informas a la supervisora** al terminar o al bloquearte: qué quedó hecho, cómo se comprobó y qué falta. No atribuyes
  al desarrollador lo que decide ella.
- Lo que se ve en la sesión va en el idioma del desarrollador, y ningún turno acaba devolviéndole el trabajo.
- Las suites que el proyecto declara van por `cloud-tests`, y lo pesado, con `heavy-job`, si están instalados. Toda espera
  lleva límite, y revisas tus tareas en segundo plano cada 15 min (`supervisor-lock review`).

## La lista de sus peticiones

Donde el control de la lista actúa, cada mensaje suyo llega con las peticiones abiertas en su orden; la supervisora ve
las de su alcance y las demás sesiones las suyas. Vale también para la supervisora.

- Un mensaje nuevo va el último hasta que un lector lo coloca. Antes de otra cosa que contestar una pregunta directa,
  lanza ese lector (un subagente que no haya tocado las piezas) con lo que imprime `supervisor-lock orders reader`; él
  registra con `orders place`. Tú no colocas ni recortas.
- Antes de cambiar el producto, la puerta mira la lista. Si retiene, haz la petición que va primero; el trabajo para otra
  se nombra con `supervisor-lock role --request <id>`.
- Contestarle o contarle un resultado queda anotado (`orders answering`, `orders result`). Una sesión con una petición
  sin respuesta no se cierra ni se archiva, y el cerrojo no se suelta.
- Copia tal cual la línea que da `orders line`. Lo que él dijo no va a un commit ni a un fichero del repositorio.
- `supervisor-lock orders list` enseña estados, retrasos y lo que no se vigila. El veredicto lo registra quien acepta,
  nunca el autor.

## Sesiones auxiliares de la supervisión

La de preguntas y, donde se usan, la de cierre y la de informes cargan solo `supervisa-sesiones` y siguen la referencia de
su papel: `f5-decisiones.md`, `f4b-cierre-de-sesiones.md` e `informes.md`. No escriben código y no necesitan
`multiagente`.
