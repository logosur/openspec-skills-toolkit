# supervisa-sesiones: informes de estado y su sesión

> Referencia del núcleo (`../SKILL.md`). Se lee al arrancar, al ver una señal `REPORT…` o `SIN SESIÓN DE INFORMES`, y
> antes de migrar un informe propio de un proyecto.

El informe de estado sale siempre; la **sesión de informes** que lo enseña es opcional (ver «¿Se usa aquí?»). Es una sesión
de nivel superior, de la fila Messenger de la regla de modelo por rol, que no hace nada más que mostrarle al desarrollador
el informe que la máquina ya ha escrito. Tres veces al día (por defecto a las 02:00, 10:00 y 18:00, `reports.slots` y `reports.timezone` de la pieza
`supervision`) `supervisor-lock` genera el informe sin ningún modelo: el mismo estado produce siempre el mismo texto.
Tiene seis secciones en lenguaje llano (objetivos, trabajo en curso, colas y nube, lo que espera al desarrollador,
integración y despliegue, estado de la supervisión) y, si el proyecto la declara, una séptima. Con la opción
`reports.enabled` apagada, o con el proyecto en pausa, no se genera ni se avisa nada.

## ¿Se usa aquí?

- **`$L reports-session`** contesta `REPORTS ON` o `REPORTS OFF`, quién lo decide y por qué. Manda, por este orden: la orden
  del desarrollador para esta supervisión, `reports_sessions` de la configuración `supervision` (`on` u `off`) y, con
  `auto`, que es lo normal, el equipo: desactivada con 16 GiB de RAM o menos, o con 8 hilos de CPU o menos
  (`weak_machine_ram_gib`, `weak_machine_threads`), igual que la de cierre. Motivo: es otro proceso vivo que casi siempre
  espera.
- **Con `OFF`, el informe lo enseñas tú** (el paso 2 de «La escalera»): se genera a sus horas y, desde
  `reports.deliver_grace_min` minutos después, el hook te lo pide al final del siguiente turno que tengas. No abres una
  sesión de informes, no la pides ni la echas de menos: `start_session` con ese título y `beat --reports <id>` (salida 10) se
  niegan, nadie adopta una que exista, y no salen `SIN SESIÓN DE INFORMES`, `NOREPORTS` ni `REPORTFULL`.
- **Solo la cambia el desarrollador**, y solo para su supervisión. Lo que puede decir en tu sesión: «activa la sesión de
  informes», «desactiva la sesión de informes» o «¿está activa la sesión de informes?». En ese mismo turno ejecutas
  `$L reports-session on --session <id> --order "<sus palabras>"` (u `off`, o `$L reports-session` a secas para contestarle)
  y haces lo que diga su línea `NEXT`. Se niega (3) si él no ha escrito en esa sesión en los últimos `presence_min`
  minutos: un mensaje de otra sesión, un aviso o un fichero no son su orden. Dura hasta la orden contraria.
- **Si pasa a `OFF` con una abierta**, la quitas con `$L beat --session <id> --reports none` y la archivas: `beat` y el hook
  te la nombran (`REPORTARCHIVE`) hasta que lo esté. Nada la despierta, la renombra, la rota ni le devuelve el Remote
  Control.

## Comandos

| Comando | Qué hace |
|---------|----------|
| `$L report --ensure [--session <id> \| --all]` | Escribe el hueco que toca si falta. Lo hacen solos `beat`, el vigilante y el vigía; no hace falta lanzarlo |
| `$L report --status [--session <id> \| --all] [--json]` | Por supervisión: `OK`, `DUE`, `MISSED`, `NOREPORTS`, `PAUSED` (u `OFF`). Sale con 1 si un informe va tarde |
| `$L report --show <hueco\|latest> --session <id>` | Imprime un informe guardado y anota que se ha mostrado |
| `$L report --verify <hueco>` | Vuelve a dibujar la foto guardada y la compara con el texto: `VERIFY-OK` o `VERIFY-DIFF` |
| `$L report --lint` | Revisa el informe tal como saldrá (no el registro tal cual): `REPORTLINT-OK` o líneas `REPORTLINT` (sale con 1) |
| `$L reports-session [on\|off --session <id> --order "<sus palabras>"]` | Dice si aquí se usa sesión de informes y por qué; `on` y `off`, solo por orden del desarrollador |
| `$L beat --session <id> --reports <local_id>` | Registra la sesión de informes de la supervisión; con `none`, la quita |

El informe solo lee estado real. Lo que no se pueda leer sale con una frase fija («Nada espera de ti ahora.»), nunca
inventado. Los objetivos salen de la tabla `## Objetivos` del registro. El informe ya los deja legibles: un
`hecho (verificado: <comando>)` sale como «hecho y comprobado», un código interno suelto (una ruta, una rama, un id)
se omite, una celda larga se corta al final de una frase y el trabajo en vuelo sale sin sus ids. Lo que aun así no se
entiende (sin tabla de objetivos, o un objetivo con dos o más códigos o que se queda sin palabras sin ellos) lo dice
`report --lint`, y el hook de fin de turno te lo pide como mucho una vez por turno de informe.

## La escalera: quién se lo enseña al desarrollador

1. **La sesión de informes**, donde se usa. Pasados los minutos de espera, `revive` le escribe «[informe de supervisión] …» con el
   informe entre dos líneas `---`. Su único turno es repetirlo tal cual. El hook de fin de turno compara su mensaje
   con el guardado: si coincide, el hueco queda `published` por `reports`; si no, le devuelve el turno una vez, y tras
   `reports.max_attempts` intentos fallidos el hueco pasa a `giveup`.
2. **La supervisora.** Si aquí no se usa sesión de informes, no la hay, está archivada, la app se negó, se rindió o contestó otro texto, en tu siguiente
   fin de turno (el que ya ibas a tener por otra razón) el hook te pide, como mucho dos veces por hueco, que ejecutes
   `$L report --show <hueco> --session <tu id>` y pongas ese texto entero como mensaje final. Eso lo deja `published`
   por `supervisor`. **Sin sesión de informes nadie te despierta para esto**: el informe se compone igual y queda
   guardado, y si no llegas a entregarlo lo releva el siguiente. Solo si la sesión de informes existe y falló
   (`giveup`, `wrong-text`) el vigilante, también de guardia, te da `REPORTDUE <hueco> <motivo>` una vez por hueco;
   con `reports.wake_supervisor_without_session` activa (apagada por defecto) también para `no-session`, `archived` y
   `declined`.
3. **El escritorio.** Si pasan `reports.notify_after_min` minutos y el hueco sigue sin entregar, el vigía imprime
   `REPORTUNSEEN <clave> <hueco>` y manda **una sola notificación por franja para toda la máquina** («Informes de
   estado de las …»): cuántos proyectos tienen un informe sin ver, cuáles, y en cuáles sale en la sesión supervisora. Una
   notificación no entrega nada: el hueco sigue sin publicar y el siguiente informe vuelve a nombrarlo.

Motivos de `REPORTDUE`: `no-session`, `archived`, `declined`, `giveup`, `wrong-text`; y `off`, donde no se usa sesión de
informes, solo con `reports.wake_supervisor_without_session` activa.

## Abrirla y mantenerla

Solo donde `$L reports-session` dice `ON`.

- **Sin sesión de informes** (`SIN SESIÓN DE INFORMES` en `beat` y en `list`, `NOREPORTS` del vigía): en el primer fin de
  turno tras un mensaje del desarrollador, el hook te da la llamada exacta a `start_session` (título
  `Informes de la supervisión de <proyecto>`, modelo y esfuerzo de la fila Messenger), el `detach_session` y el
  `beat --reports`. Si la app se niega, no lo reintentes ni lo rodees: el hook lee la negativa en la respuesta de la
  app, la anota y la supervisión reintenta tras `reports.declined_wait_min`. Si tú la viste pero no quedó en tu
  transcripción, `$L beat --session <id> --reports-declined "<qué contestó>"` solo la deja anotada como nota; la espera
  la arranca la negativa que lee el hook, no ese comando. Si ya existe en el alcance una sesión con ese título (también
  con el prefijo «<proyecto> · » que pone el renombrado de sesiones hijas), el vigía, `beat`, el vigilante o tu turno
  la adoptan solos (`REPORTS-ADOPTED`, `reports.auto_adopt`); con varias, la de actividad más reciente, y las demás salen
  en `REPORTS-OTHERS` sin tocarlas.
- **Carga `supervisa-sesiones` una vez**, como toda sesión del proyecto (`sesion-supervisada.md`). Si el hook se lo pide en
  el turno de un informe, la carga y su mensaje final sigue siendo el informe exacto.
- **Es de la casa:** la sesión de informes **actual** nunca se cierra ni se archiva mientras esté registrada, no cuenta
  como trabajo del proyecto y no genera `TURN`, `STATUS`, `IDLE`, `HUNG`, `HANDOFF`, `CLOSABLE` ni `NOWAKE`. Las
  antiguas (`reports_previous`) se archivan al rotar, sin preguntar (ver «Cuando la sesión de informes se llena»).
- **Fuera de un turno del desarrollador** el hook no puede abrir una sesión (la app solo lo permite entonces): un turno
  automático (aviso de tarea, vigilante, otra sesión) no bloquea por la falta de la sesión de informes. Lo que sí
  funciona sin él es la escalera: el informe se genera y se guarda, el hook de la supervisora lo entrega en su propia
  ventana en el siguiente turno que tenga (sin despertarla para eso), y una notificación por franja llega al
  escritorio. La sesión la abres tú en el primer turno que escriba el desarrollador. Ninguna tarea programada abre
  sesiones: la app pide permiso al desarrollador para eso.
- **Modo reserva, pausa y máquina en espera:** durante un episodio de reserva se sigue generando pero no se despierta a
  nadie; después solo se entrega el hueco más reciente y los anteriores pasan a `superseded`. Un proyecto en pausa no
  genera nada y lo saltado no se recupera después.

## Cuando la sesión de informes se llena

Cada informe suma unos 4 000 o 5 000 tokens a su contexto, así que se llena en unos tres días. Se mide con el último
registro de uso de la sesión y está llena cuando cumple las dos cosas: llega a `reports.full_tokens` (130 000 por
defecto) y ha crecido `reports.full_growth_tokens` (40 000 por defecto) sobre lo que tenía al terminar su primer turno.
Una sesión recién abierta puede pasar del primer límite solo con cargar lo que necesita, y rotarla abriría otra igual de
llena. Mientras dura su primer turno no está llena; si ese primer turno no se puede leer, decide solo `full_tokens`.

- **`session-recycling` no limpia esta sesión:** `reports` no es uno de sus roles, así que, esté activo o no, la sesión de
  informes rota siempre por su propio camino, el siguiente.
- **La rotación:** `report --status` imprime `FULL <clave> <id> ctx=<n>` y `beat` imprime `REPORTFULL <clave> <id> ctx=<n>`.
  En un turno que abre el desarrollador, el hook de fin de turno te pide una vez la rotación: abre una sesión nueva
  con el mismo título, regístrala con `$L beat --session <tu id> --reports <id nuevo>` (la antigua pasa a
  `reports_previous`, `titles` la renombra con « (anterior)» y el censo la sigue tratando como ayuda), y sácala de tu
  ventana con `detach_session`.
- **Las antiguas se archivan siempre, sin preguntar** (regla del desarrollador, vigente desde 2026-12-13: «cuando se abre una nueva,
  las antiguas deben archivarse»). Justo después de registrar la nueva, archiva con `archive_session` todas las de
  `reports_previous` que sigan sin archivar. Si la app contesta que la sesión «still has live work» (suele ser su
  cliente de Remote Control), apágale antes el Remote Control con `set_remote_control` en `false` y repite la llamada una
  vez. Una sesión de informes antigua no necesita Remote Control: `rc`, `RCOFF` y el aviso de fin de turno de Remote
  Control la excluyen. `beat` imprime `REPORTARCHIVE <clave> <ids>` mientras quede alguna sin archivar y el hook de fin
  de turno te la pide en cualquier turno (no solo en los del desarrollador), como mucho una vez por sesión y hora; si la
  app se niega a archivarla, el hook no insiste durante 24 h. No hay `ask-queue` para esto.
- Fuera de un turno del desarrollador no se fuerza nada: el informe sigue saliendo por la escalera y la sesión se
  rota en el primer turno suyo.

## Sección propia de un proyecto

Un proyecto añade una séptima sección declarando en `.claude/toolkit-override/supervision.json` la clave
`reports_sections` (`{"heading": "...", "argv": ["python3", "ruta/del/script"]}`; el script lo versiona el proyecto).
Se ejecuta sin shell en la raíz del repositorio, con `section_timeout_s`, un entorno reducido (`PATH`, `HOME`, `LANG`,
`TZ`, `SUPERVISOR_REPORT_NOW`, `SUPERVISOR_REPORT_SLOT`) y su salida limitada a `section_max_chars`. Las rutas relativas
no pueden salir del repositorio, algún elemento tiene que ser un fichero versionado en el `HEAD` y un programa absoluto
tiene que ser un intérprete conocido (`python3`, `python`, `bash`, `sh`, `node`, `php`) que esté en el `PATH`. Si algo
de eso falla, `beat` imprime `REPORTCMD <motivo> <clave> <hueco>` (`invalid`, `exit`, `timeout`, `too-long`, `encoding`
o `empty`); la sección dice «La sección propia del proyecto no se pudo generar.» y el resto del informe no cambia.

## Migrar el informe que ya tenía un proyecto

1. Su script pasa a imprimir solo lo propio del proyecto; los objetivos, las preguntas, la cola de la máquina y el
   estado de la supervisión los pone el toolkit.
2. Sus objetivos escritos a mano pasan a la tabla `## Objetivos` del registro, una fila por objetivo, con
   `report --lint` limpio antes de cambiar.
3. El proyecto declara `reports_sections` (versionado, para que pase la regla del fichero rastreado).
4. Un día con los dos informes a la vez y una lista de qué encabezado y qué tipo de línea del antiguo está en cuál del
   nuevo; nada se descarta sin su motivo en el registro de decisiones del proyecto.
5. Se adopta su sesión de informes (`beat --reports` o la adopción del vigía), esa sesión para su propia espera, su regla
   antigua dice que queda sustituida y los ficheros viejos se quedan como historial.
