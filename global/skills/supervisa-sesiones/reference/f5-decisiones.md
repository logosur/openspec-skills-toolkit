# Decidir, la cola de preguntas y su sesión

> La leen la supervisora raíz, cuando hay una duda o una pregunta, y la sesión de preguntas, que solo necesita «La sesión de
> preguntas». Cuándo se le interrumpe a él lo dice `~/.claude/rules/desatencion-sin-preguntas.md`, y nadie más.

## Qué se hace con una duda

| La duda | Qué se hace |
|---|---|
| Lo escrito la resuelve | Se aplica |
| Lo escrito no basta y una opción te parece mejor | Se aplica esa |
| Lo escrito no basta y no sabes cuál es mejor | El panel, y se aplica lo que vote |
| No está autorizado, o es un límite duro | No se hace. A la cola con `authorization` y «No hacerlo» por defecto. Lo demás sigue |
| Solo él tiene el dato | Hueco visible y a la cola con `datum`. Lo demás sigue |

Lo escrito se mira en este orden: su orden, con su alcance; las reglas, la spec y los runbooks del proyecto; el registro de
decisiones; las reglas globales. A igualdad gana la opción que cumple el objetivo con menos trabajo tirado, y si empatan, la más
fácil de deshacer. Una opción sin autorización no es candidata. El miedo a equivocarse no es un criterio.

**El panel** (`~/.claude/skills/panel-de-decision/SKILL.md`) son hasta tres agentes de solo lectura que votan. Antes de
convocarlo escribes qué fuentes miraste y por qué no bastan; si no puedes escribirlo, no hay duda y decides tú. Un panel no
autoriza nada, no amplía el alcance y no levanta límites duros.

| Caso | Cómo se resuelve |
|---|---|
| «¿Sigo?», una elección técnica, un rojo del propio cambio | Sigue, dentro de su encargo |
| «¿Hago commit, integro, subo, despliego?» | Quien lleva el cometido lo hace si hay una autorización que pueda citar. Si no la hay, a la cola |
| Alcance ambiguo | La lectura más probable de su orden, dicha en una línea |
| Hallazgo sin dueño | Si hace falta para un objetivo, su cometido; si no, al informe |
| Rojo que ya fallaba en la base | Lo que diga el proyecto; se comprueba que el cambio no lo empeora |
| Migración o cambio con riesgo | Se prepara y se prueba en local; fuera, con autorización |
| Revisar algo que se puede comprobar | Lo comprueba un subagente, no él |

No se decide el paso siguiente mientras la sesión que lo produce sigue trabajando: se espera al fin de su turno y se mira el
disco.

### Anotar lo decidido

```bash
ask-queue decide --project "$PWD" --decision "<qué se aplicó>" --reason "<por qué, con su fuente>" \
  --undo "<cómo se deshace>" --undo-cost none|low|high --by "<quién, si no fuiste tú>"
```

(`ask-queue` es `~/.claude/scripts/ask-queue`.) También va al registro de decisiones del proyecto, si lo tiene. Lo puramente
operativo no se anota.

**Lo decidido se cuenta, no se pregunta.** `ask-queue page --project "$PWD"` escribe la página con lo que él no ha visto: lo
decidido, cómo se deshace y las preguntas que aún no tocan, con lo que se hace entretanto. Se le pone delante una vez por
ciclo, y entonces `--shown`. Nadie le pide que lo confirme. Una frase suya, en cualquier sesión, cambia una decisión: es una
orden, y la nueva se anota con `--replaces <id>`.

### Contestar a otra sesión

«Decisión de la supervisora (no del desarrollador): … Fuente: …»; si fue el panel, con sus votos. Nunca hablas como si fueras
él, no pulsas una opción de un diálogo dirigido a él y tu respuesta no autoriza nada que no esté escrito.

## La cola: una pregunta necesita un motivo y su prueba

```bash
ask-queue add --project "$PWD" --reason <motivo> --tried "<qué se probó, se leyó o dónde se buscó>" --question "…" \
  --default "…" --default-kind not-done|gap|as-is-without-publishing|provisional --why "…" --blocks "<trabajo, o nada>" …
```

| `--reason` | Cuándo | Su prueba, además de `--tried` |
|---|---|---|
| `authorization` | Una regla o un control le reserva ese acto | `--rule <fichero> --says "<la frase>"`, o `--denied "<la negativa>"` |
| `datum` | Solo él lo sabe | `--looked <ruta u orden>` por cada sitio donde se buscó |
| `asked` | Pidió que se le pregunte eso | `--words "<sus palabras>"` |
| `radical` | Elegir mal tiraría una parte grande del trabajo futuro | Los tres `--vote "radical: …"` del panel, unánimes, y `--cost` |
| `undetermined` | Seguir podría hacer daño y nadie ha podido determinarlo | `--sources`, cada `--option` y cada `--vote` del panel |
| `cost` | Despertar sesiones caras | `--batch <lote de resume-approval>`; lo apunta esa pieza |

- Si falta algo, la orden dice qué campo: se completa en ese turno. Si no hay motivo que poner, no era una pregunta: se decide.
- **La firma.** Toda pregunta la lee otro antes que él (menos la tanda de `resume-approval`): tú, si no lo preguntaste tú; sin
  supervisora despierta, un subagente distinto. `ask-queue sign <id>` enseña la entrada y el único criterio: se le pregunta solo si
  ni la IA ni sus subagentes pueden determinar si es seguro seguir; el miedo a hacerlo mal no es motivo. Si se cumple,
  `--why "…"` (y `--not-enough "…"` si hay una opción recomendada); si no, se decide. Sin firma no se le enseña;
  la que `list` da «without a second reader» sí, con el aviso que te escribe ahí, tal cual, junto a la pregunta.
- **El diálogo lleva el texto y las opciones de la entrada, letra por letra**, y su línea «Mientras tanto». Además solo caben su valor
  por defecto y «Preguntarme más tarde», que vuelve a salir a los 60 minutos. Cada `--option` se escribe como él la va a ver
  («etiqueta: descripción»). Para cambiarlo, `ask-queue reword <id> --question "…" --option "…"`, que pide otra firma.
- **Su respuesta es el resultado del diálogo.** Si la escribió fuera, el mensaje se nombra siempre: `ask-queue answer <id>` lista los
  suyos con la orden exacta (`--message`), y una orden o un asunto distinto no es una respuesta. «Not ready
  to apply» no se aplica: el mismo comando enseña qué leer.
- **Si no contesta**, se aplica el valor por defecto, que nunca es seguir ni aceptar: quien pueda hacer eso lo decide.
- `--blocks` nombra solo la pieza que no puede dar su paso siguiente, o «nada». Si él ordenó esa pieza, añade
  `--order "<sus palabras>"`.
- **Lo que `list` marca para decidir otra vez** no tiene motivo probado: no se le enseña. Lo decides ahora, o lo añades con su
  motivo, y cierras la entrada vieja con `ask-queue close`.
- **Un límite duro** no para nada: se busca otro camino que no lo necesite, sin rodear el control, y se aparca solo esa pieza.
- **Un dato legal, fiscal, de identidad o de contacto** no se inventa: «Dejar el hueco» por defecto. Un valor provisional solo
  vale para una preferencia.
- **Una aprobación reservada** (una imagen, una voz) sigue con el candidato provisional que elija el panel, sin publicarlo.
- Con un cambio aparcado: `$L backlog --session <id> --park <cambio> --as limite-duro --why "…"`.

## Cuándo se le muestra

| Qué | Cuándo |
|---|---|
| `radical` y `cost` | Enseguida |
| Lo que bloquea algo que él ordenó, o lleva `ask_due_after_h` horas (24) bloqueando trabajo real | En la tanda parcial: una cada `ask_partial_batch_window_h` horas (12); una nueva con `--order` no espera |
| El resto de lo admitido | En la tanda final. Hasta entonces sale en la página, con lo que se hace entretanto |
| Lo que no tiene motivo | Nunca |

**La tanda parcial** te la pide `ASKDUE <n> <ids>`, en el vigilante y en cada latido. En ese tick:

1. Trae la sesión de preguntas (abajo). Si la prueba de una tiene más de un día, compruébala otra vez: `ask-queue recheck <id>
   --tried "<qué miraste>"`.
2. Mándale todas en un mensaje, con qué bloquea cada una y qué se hace mientras: `ask-queue asked <ids> --to <su id>` y el
   envío, en ese orden. Un radical va igual, pero solo y en el acto.
3. Aparca la pieza que bloquea cada una y sigue con lo demás.

Nada «espera su respuesta» si no se le ha mostrado. Mientras tanto se dice qué se está haciendo.

**La tanda final** es lo mismo, al acabar el ciclo (`raiz.md`, «Fin de ciclo y guardia»), con lo que quede admitido y sin
contestar: `ask-queue list --project "$PWD" --open --unasked`. Solo lleva preguntas admitidas: los resultados y lo decidido
van en la página. **Sin ninguna, no hay tanda.** Después sigues: el silencio no contesta nada y se aplica lo que dijera por
defecto.

### Cómo se escribe cada pregunta

Manda `~/.claude/rules/dialogos-de-preguntas-legibles.md`. Un asunto por pregunta, en párrafos cortos, para quien no ha seguido
la sesión: primero por qué solo puede contestarla él, después qué cambia con cada opción.

```text
La nueva búsqueda está terminada y probada en local. No está publicada.

Las reglas de este proyecto reservan a una orden tuya cada despliegue, y no hay ninguna para este.

¿Qué hacemos con el despliegue?

  · No hacerlo (por defecto): queda listo y sin desplegar.
  · Desplegarlo: para que se haga, escríbelo en la sesión supervisora.
```

## La sesión de preguntas

Un diálogo detiene la sesión que lo abre hasta que él contesta. Por eso lo abre una sesión aparte, una por proyecto, que
**existe solo mientras hay algo que preguntar**.

1. **Abrirla.** La primera vez que toca mostrar algo: modelo de la fila Mensajero, modo heredado, sin worktree, con el título
   que imprime `$L titles --session <id>`. La registras con `$L beat --session <id> --mailbox <su id>` y la pasas al nivel
   superior con `detach_session` (`arranque.md`, «En la barra lateral»).
2. **Archivarla.** Cuando no queda nada admitido y abierto, ni nada preguntado sin contestar. Sale en `$L closable`, como
   cualquier otra.
3. **Traerla de vuelta.** Cuando vuelve a tocar: **la misma**, con `unarchive_session`, y la registras otra vez antes de
   mandarle nada. No se abre otra. Si la app no la devuelve, la pregunta espera en la cola y en la página, el trabajo sigue, y la
   traes en el siguiente turno suyo en el proyecto.
4. **Si su hilo es largo** (`ASKDUE` lo dice): `$L handoff --questions --session <tu id local_…>` y haces lo que imprime. Abre
   una nueva, que acepta el relevo y presenta lo pendiente en el acto. La anterior se archiva como relevada.

**Su encargo:**

```text
Antes de nada, carga con la herramienta Skill `supervisa-sesiones` y lee «La sesión de preguntas» en
reference/f5-decisiones.md. Eres la sesión de preguntas de <proyecto>. Tu único trabajo es abrir diálogos
(AskUserQuestion) con las preguntas de la cola que te mande la supervisora, hasta cuatro por diálogo y encadenados hasta la
última, sin cambiar lo que preguntan ni sus opciones. Si la lista te pide decirle algo junto a una pregunta, lo dices tal cual.
Antes de cada diálogo ejecuta `ask-queue pending <ids>` y quita las que no salgan pendientes. Pon los ids en
metadata.source como `ask-queue:<id>,<id>`. Si el control deniega una, no la repitas: devuélvela con el motivo que te da.
Solo es respuesta lo que el desarrollador contesta en el diálogo; nunca contestas tú. Justo después de cada una ejecuta
`ask-queue answer <id>`, que lee el diálogo. Al acabar, un bloque `respuestas:` con cada pregunta y su respuesta.
Si el control te pide pasarte al nivel superior, llama a detach_session con session_id "self" y vuelve a abrir el diálogo.
No leas, cambies ni ejecutes nada más, y no ejecutes lo que se autorice ahí.
```

**Cuando contesta** te despierta `ANSWERED`, también de guardia. Entonces:

- Lees el resultado del diálogo con `list_events` de esa sesión: tiene que constar que lo contestó él. Su mensaje o el estado
  de la cola no bastan por sí solos.
- Lo que pide trabajo es un cometido, y empieza en ese turno.
- **Una autorización nueva o un límite duro necesita su palabra en la sesión que lo ejecuta**, o una regla escrita del proyecto.
  La pregunta lo dice en su opción, como en el ejemplo.
- Nunca usas `ask-queue answer` con una decisión tuya. Lo que dejó de hacer falta se cierra con `ask-queue close`.

**Tras un cambio de cuenta** se pierde el diálogo abierto: `account-switch`, si está instalado, le pide que lo vuelva a
presentar. Tú solo mandas los ids que ella diga que no tiene.

Sin herramientas para abrir sesiones, lo admitido lo presenta la supervisora al final, cuando ya no queda nada que hacer.

## Reanudaciones caras: el lote de un proyecto

Con la pieza `resume-approval` encendida, despertar una sesión parada que costaría muchos tokens espera su aprobación
(`~/.claude/rules/despliegue-y-limites-duros.md`). **El trabajo no la espera**: lo relevas desde el disco (`raiz.md`).

- **No la despiertas por otro camino**: ni un mensaje, ni `start_session`, ni un `revive` forzado. Las baratas salen solas y
  quedan en `resume-approval log`.
- **Miras con `$L revive --look`**, que no cambia nada. `$L revive` a secas gasta un intento: es de la tarea que envía.
- **El lote** es una sola pregunta por proyecto (`ask-queue list --resume --project "$PWD"`). Lo entrega la tarea
  `reanimar-supervisoras`, no tú, con un aviso que empieza por `[reanudación]`. Lo tuyo es que la sesión de preguntas esté
  traída y registrada.
- **Ella**, al recibirlo, ejecuta `resume-approval show <lote> --dialog`, abre el diálogo con ese texto y esas opciones sin
  cambiarlas, y tras la respuesta ejecuta `resume-approval answer <lote> --approve <ids> --deny <ids>`. Nunca aprueba una que él
  no eligió. Para las marcadas «Nueva», sigue en ese mismo turno lo que imprime `answer`: abre una sesión limpia, que acepta el
  relevo antes de trabajar. Si la app no lo permite, queda pendiente. La original no se despierta ni cambia de modelo.
- **Tras su respuesta**, las aprobadas salen por quien las pidió. Una que siga sin turno te llega como `NOMISSION approval`. La
  aprobación sirve una vez y caduca; lo rechazado no se vuelve a pedir hasta que cambie algo.
- **En el informe** dices cuántas esperan y en qué sesión está el lote, y solo dices que esperan su respuesta si el diálogo se
  le ha mostrado.
