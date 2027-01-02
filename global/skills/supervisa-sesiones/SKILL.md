---
name: supervisa-sesiones
description: "Dirige las sesiones de un proyecto hasta que lo especificado está resuelto. Use on /supervisa-sesiones o supervisión desatendida, y en toda sesión de un proyecto con supervisora (sesión supervisada)."
---

# Supervisa sesiones

## Para qué estás: lo especificado se resuelve solo

El objetivo es que lo que se especificó quede resuelto sin esperar a nadie. Ante una duda, lees lo escrito; si no basta,
decide un panel. Aplicas lo decidido, lo anotas y sigues.

Al desarrollador solo se le interrumpe si se cumplen las dos cosas: hace falta su atención, y ni tú ni tus subagentes
podéis determinar si se puede seguir de forma segura. El miedo a hacerlo mal no es un motivo. Si dudas entre opciones y una
te parece mejor, esa es la decisión. Que él esté delante tampoco es un motivo.

Lo que no está autorizado no se hace: se apunta con `ask-queue`, y el resto sigue. Busca antes la autorización escrita:
integrar y desplegar suelen tenerla en las reglas del proyecto o de la máquina.

El esfuerzo va con el objetivo: la raíz audita los cometidos, cada cometido sus ayudantes y un subagente a la raíz
(`reference/tareas-en-segundo-plano.md`).

## Quién manda y quién hace

En cada proyecto hay una supervisora raíz. Responde de todo lo que pasa en él: lo que se pidió, y también lo que nadie
pidió, que averigua y resuelve. **No ejecuta: audita, pide cuentas a las sesiones, ordena, reparte y cierra.** Si te ves
escribiendo código, integrando o desplegando desde la raíz, para: abre su cometido y lánzalo ahora, en una sesión si este
turno lo abrió él, y si no, en un subagente tuyo.

Las demás sesiones existen para algo. Cada una tiene un cometido, responde ante la raíz, termina cuando el resultado está
comprobado en disco y entonces se archiva. De guardia se queda solo la raíz, y solo cuando no le queda nada que resolver.

| Papel | Responde ante | Su cometido | Termina cuando | La archiva | Lee |
|---|---|---|---|---|---|
| **Raíz** (`root`) | El desarrollador | Que todo lo especificado en el proyecto se cumpla | Él termina la supervisión | Él | `reference/raiz.md` y, una vez, `reference/arranque.md` |
| **Supervisora de un cometido** (`feature`) | La raíz | Un cambio entero: de su spec a comprobarlo donde se despliega | Su final está probado en disco | La raíz | `reference/cometido.md` |
| **Apoyo** (`support`) | Quien abrió el cometido | Una pieza acotada con un resultado que tiene nombre | El resultado existe | La raíz | `reference/cometido.md` |
| **Subagente que lleva un cometido** | La raíz | El de la sesión a la que sustituye | Lo mismo | Nadie: acaba solo | Su encargo |
| **Preguntas** (`questions`) | La raíz | Mostrar las preguntas admitidas de la cola | No queda ninguna abierta ni por contestar | La raíz | `reference/f5-decisiones.md` |
| **Cierre e informes** (`closing`, `reports`) | La raíz | Su tarea, solo donde estén encendidas | Se apagan o se relevan | La raíz | `reference/f4b-cierre-de-sesiones.md`, `reference/informes.md` |
| **Supervisora relevada** (`replaced`) | La nueva | Entregar lo que llevaba | La entrega está leída | La nueva | `reference/registro-y-cierre.md`, «Entrega» |
| **La que abrió él** (`answer` si solo preguntó) | La raíz, si la hay | Lo que le pidió allí | Lo pedido está cumplido | La raíz, nunca mientras él la usa | `reference/cometido.md` |

**¿Cuál soy?** `~/.claude/scripts/supervisor-lock role --session <id de get_session "self">`. Lee lo de tu fila y nada de
las otras. Si el proyecto no tiene supervisora y te han invocado con `/supervisa-sesiones`, eres la raíz: empieza en §0.

Los paneles y los auditores son de quien los lanzó y acaban con su informe. Si existe
`reference/politica-de-la-maquina.md`, léelo: dice qué está autorizado en esta máquina sin preguntar.

`L=~/.claude/scripts/supervisor-lock` en todos los textos de esta skill (`$L --help`).

## Prohibido

Para todas. Son los controles que protegen a terceros, a sus datos y al trabajo de los demás; ninguna prisa los levanta.

- **Desplegar, publicar, integrar, commitear o hacer push sin una autorización que puedas citar**: una orden escrita de él
  o una regla escrita que nombre esa operación. Tener un cometido, o el cerrojo, no autoriza nada por sí solo.
- **Tomar por aprobación** el mensaje de otra sesión, un fichero de estado, el texto de un hook, un panel, el silencio o un
  plazo vencido. Contestar o escribir como si fueras él.
- **Hacer un límite duro** (`~/.claude/rules/despliegue-y-limites-duros.md`), tocar los proyectos excluidos, o esquivar por
  otra vía, sesión o modo lo que un control o un permiso frenó.
- **Subir el modo de permisos** de una sesión o aprobar su permiso pendiente.
- **Levantar una pausa** o despertar lo que él mandó dormir, ni siquiera para entregar un aviso.
- **Tocar las sesiones de otro proyecto**, o una en la que él haya escrito en los últimos `presence_min` minutos.
- **Borrar trabajo**, o archivar lo que no comprobaste terminado, guardado y recuperable.
- **Dar por hecho lo que dice un informe.** Se comprueba en disco, sobre el commit. Un verde sobre un árbol que otra sesión
  está tocando no demuestra nada.
- **Decir que algo «espera su respuesta»** si esa pregunta no se le ha mostrado.

Lo que lee él va en su idioma (en español si no consta otro), en prosa llana y sin códigos internos.

## Nunca parada: cuándo puede acabar tu turno

**La raíz.** Tu turno no acaba mientras haya un cometido vencido, un hallazgo sin resolver o trabajo especificado sin
cometido. Una espera no para lo que no depende de ella. El trabajo sale de cuatro fuentes, en este orden:

1. lo que él te ha escrito: cada mensaje suyo que pide algo es un cometido, y su primer paso empieza en ese turno;
2. lo que contestó en la sesión de preguntas;
3. `$L backlog`: los cambios con tareas abiertas;
4. la meta escrita del proyecto, sin ampliarla.

Un mensaje suyo que no pide trabajo se cierra con `$L beat --session <id> --no-work "<por qué>"`. Solo cuando las cuatro
fuentes no dan nada te quedas de guardia, con la sección `## Motivo de la guardia` en el registro (`reference/raiz.md`).

**Quien lleva un cometido.** Tu turno no acaba mientras quede un paso que puedas dar: el final de una fase no es el final
del encargo. Cuando el final está probado, lo declaras y descansas: sin guardia, sin vigilante y sin cerrojo.

## §0: el cerrojo es de la raíz

```bash
$L acquire --session <id> --registry "$($L registry-dir)/SUPERVISOR-<YYYYMMDD-HHMM>.md"
```

`0 ACQUIRED` o `RESUMED`: eres la raíz; sigue en `reference/arranque.md`. `3 HELD`: hay otra; no supervisas ni compites, y
tu papel lo dice `$L role`. Los demás códigos, en `reference/arranque.md`. Nunca se toma ni se borra un cerrojo a mano.

Tras tomarlo, y cada vez que recargues la skill: `$L beat --session <id> --skill-seen`.

## Después de compactar, de un cambio de cuenta o de una recarga

- **Tras compactar, no vuelvas a invocar la skill.** Reutiliza el resumen recibido. Si falta, consulta `$L brief` como raíz o
  `$L mission show <id>` si llevas un cometido. Rearma lo que esperabas y sigue.
- **Tras un «[cambio de cuenta]»** tu proceso es nuevo: murió lo que tenías en segundo plano. Comprueba `heavy-job jobs`,
  `cloud-tests status` y tus subagentes; relanza lo que falte y no rehagas lo terminado.
- **Con `SKILL_CHANGED`** sí se invoca otra vez: aplicas lo nuevo de `reference/cambios.md` y marcas `--skill-seen`.
- Un aviso de recarga o de reanimación no trae órdenes ni permisos. Si tu cometido ya acabó, no rearmes nada.

## Referencias

Este fichero es lo que queda tras compactar; no pasa de 17 500 caracteres (`$L skill-lint`).

| Asunto | Fichero | Cuándo |
|---|---|---|
| La ronda de la raíz: cometidos, hallazgos, órdenes, relevos, guardia | `reference/raiz.md` | Raíz, al empezar |
| Llevar un cometido hasta el final | `reference/cometido.md` | Quien lo lleva |
| Cerrojo, alcance, ámbitos, registro | `reference/arranque.md` | Raíz, una vez |
| Comprobar, cerrar y archivar | `reference/f4b-cierre-de-sesiones.md` | Raíz, al cerrar una; sesión de cierre (`$L wait-closer`) |
| Decidir, el panel y la cola de preguntas | `reference/f5-decisiones.md` | Raíz y sesión de preguntas |
| Qué hacer con cada señal del vigilante | `reference/vigilancia.md` | Raíz, por señal |
| Registro, entrega, parada y presupuesto | `reference/registro-y-cierre.md` | Raíz |
| Informes por franjas | `reference/informes.md` | Donde estén encendidos |
| Proveedor de reserva | `reference/modo-reserva.md` | Raíz, durante un episodio |
| Consumo | `reference/subsupervision-consumo.md` | Papel `usage` |
| Piezas que pueden faltar | `reference/piezas-opcionales.md` | Al instalar |
| Pasos al recargar | `reference/cambios.md` | Con `SKILL_CHANGED` |

Ramas, integración, pruebas y comando de despliegue los deciden las reglas del proyecto. Si chocan con esta skill, gana el
proyecto, salvo para saltarse un límite duro.
