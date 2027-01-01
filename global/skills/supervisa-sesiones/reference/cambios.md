# Pasos al recargar

> Se lee con `SKILL_CHANGED`, desde la última entrada que ya aplicaste.

Aquí va solo lo que una supervisora en marcha tiene que hacer **una vez** tras un cambio. Lo que vale siempre está en la página
de cada papel. La entrada más reciente va arriba, y una se borra cuando ninguna supervisora viva la tiene pendiente:

```markdown
## <AAAA-MM-DD>: <título corto>

1. <qué leer de nuevo y dónde>
2. <qué hacer una vez, con su orden>
```

Al acabar: `$L beat --session <id> --skill-seen`, y anotas en tu registro hasta qué entrada llegaste.

## 2027-01-01: la raíz ya no ejecuta; cada sesión tiene un cometido, lo acaba y se archiva

Sustituye a todas las entradas anteriores a esa fecha: lo que pedían está en las páginas que lees en el punto 1, y no hay que
aplicarlas. Las de esa misma fecha siguen debajo y sí se aplican.
Motivo: una supervisora acababa haciendo ella el trabajo, y las sesiones terminadas o relevadas se quedaban abiertas sin nadie
que respondiera de ellas.

**Todas**

1. Lee `SKILL.md` entero y la página de tu papel (`$L role --session <id>`). Lo que recuerdes de las anteriores no vale: se
   borraron seis páginas y cambió quién integra, quién despliega y cuándo se pregunta.
2. **Si supervisas un ámbito y no todo el proyecto**, o te relevaron: no rearmes el vigilante. Entrega lo que llevas con
   `$L release --session <id> --handover` y acaba tu turno: la raíz lo recoge y te archiva.

**La raíz, en este turno**

3. `$L mission audit`: lista las sesiones y los cerrojos sin cometido y propone uno para cada uno. No escribe nada.
4. Por cada línea, una de estas cosas, ahora:
   - trabaja en algo pedido: `$L mission open` con el final que se comprobará en disco. Integrar y, donde esté autorizado,
     desplegar lo hace ella;
   - terminó, o la relevaron: compruebas y la archivas (`f4b-cierre-de-sesiones.md`);
   - nadie lo pidió: «Lo que nadie pidió», en `raiz.md`;
   - duerme por orden de él, está en pausa o despertarla es caro: no le escribes. Lo que llevaba y haga falta lo releva otro
     desde el disco.
5. Lo que estuvieras haciendo tú (código, una integración, un despliegue) es un cometido: lo abres y lo lanzas.
6. **La cola.** `ask-queue list --project "$PWD" --open`: lo que no tiene motivo probado no se le enseña. Decides cada cosa
   (`ask-queue decide`) y la cierras, o la añades con `--reason` (`f5-decisiones.md`).
7. **Las auxiliares.** La sesión de preguntas se archiva si la cola no tiene nada admitido. Las de cierre e informes, si
   `$L closer` o `$L reports-session` dicen `OFF`: `$L beat --session <id> --closer none` (o `--reports none`) y se archivan. No
   se le pregunta.
8. Rearma el vigilante: el que tienes no trae las señales nuevas.

**Proyecto en pausa:** solo recargas. Lees, marcas `--skill-seen` y rearmas tu vigilante. No reanudas el trabajo, no abres ni
escribes a ninguna sesión y no tocas las rutinas; los puntos 3 a 7 los haces cuando él lo reanude.

## 2027-01-01: el trabajo en segundo plano tiene un límite y da cuenta de sí

1. Relee en `vigilancia.md` las filas `TASKREVIEW`, `REVIEWLATE` y `TASKOVERDUE`, y lee `tareas-en-segundo-plano.md`.
   Motivo: registrar una revisión bastaba para que algo atascado siguiera horas sin que lo supieras. Ahora el reloj es del
   trabajo; desde su límite (30 min) quien lo lanzó dice qué ha producido, en qué se le va el tiempo y a qué hora acaba; y a ti
   te llega cuando no lo dice, cuando su hora pasa o cuando pasa de 120 min, hasta que decidas con `--decide`.
2. Rearma el vigilante: el que tienes armado no trae `TASKOVERDUE`.
3. Una vez ahora: `supervisor-lock review` con tus propias tareas y registra las que salgan `DUE`.

## 2027-01-01: una suite que la nube dejaría en cola empieza en esta máquina si hay hueco

Motivo: la nube corría una suite de cada proyecto a la vez, y las peticiones esperaban allí una hora o más con huecos libres
aquí, porque nadie miraba esta máquina al pedirlas. Ahora la nube corre hasta tres de cada proyecto a la vez, y lo que no cabe
allí empieza aquí si hay hueco.

1. Lee «Si la nube la dejaría en cola» en `trabajos-pesados.md` y la lista de `piezas-opcionales.md`.
2. Una vez, en tu proyecto: `cloud-tests check`. A cada suite de `without=` que pueda correr en la máquina del desarrollador
   le encargas su `here` en `.claude/cloud-tests.json` (una orden que la receta ya declare en `local_commands`; en `affected`,
   `true`), con el flujo normal del proyecto. Sin esa línea nada cambia para él. Antes, `cloud-tests --help` tiene que nombrar
   `affected.here` en cada máquina que use esa receta: una versión anterior da por mala la sección `affected` entera.
3. Lo que ya estaba en cola es de un commit sin esa línea y sigue como se pidió. Si bloquea algo, se pide de nuevo desde el
   commit que ya la lleva.
4. Un `EXPIRED … reason=outdated` no es un fallo ni pide una copia local: nadie la esperaba y ninguna rama tiene ya su commit. Se
   pide la del commit de ahora si hace falta.
5. Borra de tu registro y de tus encargos «esperar a la cola de la nube» como motivo para tener una sesión parada: desde ahora
   lo dice `not_here=…`.
