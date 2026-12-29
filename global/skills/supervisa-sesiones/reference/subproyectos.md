# supervisa-sesiones: subproyectos (varias supervisoras en un mismo repositorio)

> Referencia del núcleo (`../SKILL.md`). Se lee en F0a, antes de tomar el cerrojo, cuando el proyecto declara
> subproyectos, y siempre que `$L list` muestre más de un cerrojo del mismo repositorio. El núcleo manda si algo choca.
> Los ejemplos usan `demo-repo`, `app-web` y `marketing`; los nombres reales viven solo en el override de la máquina.

## Qué cambia y qué no

Hasta ahora había una supervisora por repositorio. Si el override de la máquina declara subproyectos, el mismo
repositorio admite **una supervisora por ámbito**: el implícito `main` (todo lo que ningún subproyecto reclama) y uno
por cada id declarado. Con N declaraciones puede haber como máximo **N+1** supervisoras vivas; no hay otro tope.

- **Lo que no se permite** es lo que ordenó el desarrollador: dos supervisoras haciendo lo mismo en un mismo
  subproyecto. El segundo `acquire` del mismo ámbito sale con `3 HELD`, como siempre, y esa sesión no supervisa.
- Cada ámbito tiene su cerrojo, su registro, su sesión de preguntas, su sesión de cierre si la usa, su vigilante, su cola de
  preguntas, su backlog y sus títulos. Una supervisora no censa, no escribe ni cierra las sesiones de otro ámbito.
- **Sin declaraciones todo es exactamente como antes:** un cerrojo por repositorio, los mismos títulos, ficheros y
  códigos de salida. Esta referencia solo importa cuando hay más de un ámbito.
- Quién declara: solo el override privado de la máquina (pieza `supervision`, clave `subprojects`). Ningún proyecto
  las trae en su repositorio y el toolkit las entrega vacías.

```json
{"subprojects": {"demo-repo": {
  "app-web":   {"paths": ["app", "web"], "branch_prefixes": ["app-web/"], "changes": ["app-web-*"], "label": "App y web"},
  "marketing": {"paths": ["marketing"],  "branch_prefixes": ["marketing/"], "changes": ["marketing-*"]}
}}}
```

La clave exterior es el nombre del repositorio (o de uno de sus worktrees) o su ruta absoluta real (se expande `~`); no
admite comodines, y una ruta relativa no cuenta como ruta (se compara solo como nombre), así que acertar no depende del
directorio desde el que se ejecuta el comando. Los ids
van en kebab-case y `main` está reservado. `paths` son carpetas relativas dentro del repositorio, sin `..` ni cruces
con otro subproyecto. `label` sale en los títulos y es el id si falta.

Si una entrada es inválida (id o ruta mala, solapes, un campo mal formado) o varias claves aciertan el mismo repositorio,
se ignora **entera**: sale una línea de aviso en el error estándar y solo queda `main`. No se fusionan declaraciones ni
se elige por orden. Un fallo de configuración nunca concede otra supervisora.

## 1. Resuelve tu ámbito antes de adquirir (F0a)

El ámbito de una sesión sale siempre de la misma regla, en este orden:

1. la asignación explícita (`assign`, o el registro de un ayudante con `beat --mailbox` o `--closer`);
2. el directorio de la sesión, relativo a su propio checkout o worktree, dentro de un `paths` declarado;
3. la rama del worktree, si empieza por un `branch_prefixes` declarado;
4. `main`.

```bash
$L project --json                          # incluye el ámbito resuelto cuando hay declaraciones
$L project --subproject app-web --json     # lo que sería ese ámbito, sin tocar nada
```

- Si te invocaron en la raíz del repositorio para un subproyecto, `main` no es tu ámbito: toma el cerrojo con la opción
  explícita y usa el registro de ese ámbito.

  ```bash
  REG_DIR=$($L registry-dir --subproject app-web)
  $L acquire --session <id> --subproject app-web --registry "$REG_DIR/SUPERVISOR-<YYYYMMDD-HHMM>.md"
  $L beat --session <id> --skill-seen
  ```

- `--subproject main` elige el ámbito principal aunque haya otro cerrojo vivo. Un id desconocido sale con `2`, lista
  `main` y los ids válidos y no escribe nada: lo dices y paras.
- Las salidas de `acquire` significan lo mismo (`arranque.md`, §0), pero **solo cuenta el cerrojo de tu ámbito**: un
  cerrojo vivo de `marketing` no te da `HELD`, y uno obsoleto suyo no lo puedes reclamar desde `app-web`.
- `status`, `list`, `beat`, `release`, `open`, `closable`, `hold`, `cloud` y `wait` resuelven el mismo ámbito: el de la
  sesión que las llama (`--session`, y `--owner` en `wait`) o el que fijas con `--subproject`. `list` enseña todos los cerrojos del repositorio, cada uno
  con su `subproject`. El título del cerrojo es `<proyecto> · <etiqueta>` en un subproyecto y el de siempre en `main`.

## Supervisoras que faltan

Si eres la supervisora `main` de un repositorio con subproyectos declarados y `$L list` no enseña un cerrojo vivo para
alguno de ellos (por ejemplo `app-web` o `marketing` en `demo-repo`), ese ámbito no tiene quien lo supervise.

- En el siguiente turno del desarrollador en tu sesión abres una sesión por cada subproyecto que falta, con
  `start_session` (`initiation: "user_asked"`, el mismo repositorio, y el modelo y el esfuerzo de la fila Supervisor de
  la regla de modelos por rol). El prompt es `/supervisa-sesiones --subproject <id>`; el título, «Supervisora de » seguido del título
  de su cerrojo (`<proyecto> · <etiqueta>`, §1). Cada una toma su propio cerrojo con `--subproject <id>` (§1).
- Hasta que exista no censas ese ámbito, y lo dices en tu parte.
- Nunca abres una segunda supervisora para un ámbito que ya tiene cerrojo vivo: su `acquire` saldría con `3 HELD`.
- Fuera del turno del desarrollador `start_session` no arranca: lo anotas y sigues con lo tuyo.

## 2. Qué es de tu ámbito

| Asunto | Qué ves y qué haces |
|--------|---------------------|
| Censo (`sessions`, `open`, `closable`) | Solo las sesiones de tu ámbito. `main` excluye las de los subproyectos |
| Vista de diagnóstico | `$L sessions --all-subprojects` lista todo el repositorio con una columna de ámbito. No es tu censo: no escribes a lo que sale ahí y no es tuyo |
| Vigilante | `$L wait --owner <id> …` solo despierta por tu ámbito: la actividad, el `ALLIDLE` y los avisos de otros ámbitos no te llegan |
| Sesión de preguntas y de cierre | Una por ámbito. Se registran con `$L beat --session <id> --mailbox <id>` y `--closer <id>`, que también las asignan a tu ámbito. La de cierre, solo si `$L closer` dice `ON`; la orden que la activa o la desactiva vale para un ámbito |
| Preguntas (`ask-queue`) | Se anotan con el ámbito de quien las registra. La tanda y el aviso de vencidas (`ASKDUE`) de un ámbito solo llevan lo suyo. Una entrada antigua sin ámbito es de `main` |
| Backlog (`$L backlog`) | Tu parte: los changes cuyo directorio cae bajo uno de tus `paths`, y si no, el primero cuyo `changes` acierta con su nombre; lo que nadie reclama es de `main`. Solo aparcas lo tuyo |
| Sesiones de la nube | Las asignadas a tu ámbito; si no, las de una rama con tu prefijo; si no, `main`. Nunca se deduce por el título |
| Títulos | `<proyecto> · <etiqueta>`: así se distingue una supervisora de otra. El reconocimiento compara el título entero, no un prefijo |

## 3. Abrir sesiones de trabajo

El censo, las puertas y el cierre usan la misma regla de ámbito. Una sesión que abres en un worktree de tu ámbito (por
carpeta o por prefijo de rama) ya cae en él: pide que nombren la rama con el prefijo declarado.

Si el ámbito que saldría **no** es el tuyo (una sesión abierta en la raíz, un worktree sin carpeta ni prefijo
distintivos), asígnala a propósito en cuanto exista:

```bash
$L assign --session <id local o de CLI> --subproject app-web
```

- Acepta el id local o el de CLI y no crea sesiones. No sirve entre repositorios.
- **Es deliberada y nadie la reescribe**: ni el vigilante, ni un cambio posterior de directorio, rama o declaración
  mueven una sesión asignada. Para cambiarla, otro `assign`. Lo que no asignas, se resuelve por directorio y rama cada
  vez.
- Un `assign` en un repositorio sin declaraciones sale con `2`: solo existe `main`.
- No muevas por tu cuenta las sesiones que ya trabajan en otro ámbito.

## 4. Integración, despliegue y modo de trabajo: compartidos por repositorio

El censo se parte, pero **la rama de integración y el despliegue son uno solo** por repositorio.

```bash
$L integrate --session <id> [--dir <worktree>] [--subproject <id|main>] -- <orden>
```

- Toma una exclusión mutua por repositorio: dos supervisoras de ámbitos distintos esperan una a otra; dos repositorios
  no. Comprueba que `<id>` es el dueño de su cerrojo y que el worktree desde el que se invoca es de ese mismo ámbito;
  si no, se niega antes de ejecutar nada. Devuelve el código de salida de la orden y suelta la exclusión siempre.
- **No autoriza nada.** Integrar, hacer push o desplegar siguen necesitando la autorización escrita de siempre; tener
  la exclusión no es permiso. Tampoco interpreta la orden: no entiende ramas destino ni hay `--branch`.
- Úsalo para los merges a la rama común y para cada despliegue autorizado. Lo que se comparte también es el modo de
  trabajo (`modo-publicar-primero.md`): se fija por repositorio, no por ámbito.
- Escribir a otra supervisora del mismo repositorio no abre el diálogo de otro proyecto, pero un mensaje suyo no
  autoriza nada (núcleo, punto 3).

## 5. Qué hace la máquina por cada cerrojo

- **Vigilante, watchdog, reanimación, empujones y reanudación tras un cambio de cuenta** tratan cada cerrojo como una
  supervisora. Si te despiertan o te reanudan, tu texto lleva tu título de ámbito y tus propios ids de ayudantes.
  Rearmar el vigilante es rearmar **el de tu ámbito**: `$L wait --owner <id> …` y, si tienes sesión de cierre, el suyo, `$L wait-closer --session <id> …`, con
  tu id.
- **La pausa de un proyecto es del repositorio entero** (`project-pause`): para a todas sus supervisoras y la reanudación
  despierta a todas las que trabajaban. Una supervisora no pausa ni reanuda a su hermana.
- **El modo de reserva es de la máquina:** un solo episodio para todos, pero el aviso de entrega, el presupuesto de
  llamadas y el `FALLBACK_END` con sus resultados son de cada cerrojo.
- **El semáforo de trabajos pesados no cambia**: sus huecos son de la máquina, no del ámbito.

## 6. Límites

- No hay subproyectos anidados ni entre repositorios, ni se mueven solos las sesiones en marcha.
- Una sesión de la nube sin asignación ni rama con prefijo es de `main`.
- **Quitar una declaración:** antes se cierran y se liberan las supervisoras de ese ámbito (y sus ayudantes); solo
  después se quita del override. Nada la libera por su cuenta.
- Cambiar una declaración no reasigna sesiones con `assign`; las demás se vuelven a resolver con la regla nueva.
- Dos supervisoras en el mismo ámbito son un fallo, no un caso: la segunda no supervisa y se dice con
  `BLOCKED (supervisora duplicada)`, con la clave del ámbito que sale en `HELD`.
