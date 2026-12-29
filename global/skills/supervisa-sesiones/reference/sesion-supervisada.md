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

## Cómo trabajas

- **Con `multiagente`:** tu encargo, o lo que el desarrollador te escriba, es una tarea concreta. Nunca su ruta de
  supervisar. Micro-tareas, un responsable por pieza, subagentes con su modelo y cada paso comprobado.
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

## Sesiones auxiliares de la supervisión

La de preguntas y, donde se usan, la de cierre y la de informes cargan solo `supervisa-sesiones` y siguen la referencia de
su papel: `f5-decisiones.md`, `f4b-cierre-de-sesiones.md` e `informes.md`. No escriben código y no necesitan
`multiagente`.
