# supervisa-sesiones: piezas opcionales

> Referencia del núcleo (`../SKILL.md`). Se lee cuando una señal, un hook o el proyecto nombra una pieza que amplía el
> módulo `supervision`.

El método funciona solo con el módulo `supervision` (y `core`). Unas piezas vienen con él y otras con otros módulos
opcionales del toolkit, o las pone la máquina. Si una falta, la función que da no existe: se dice así en el parte o en
el informe y se sigue sin ella, sin imitarla a mano.

| Pieza | Qué aporta | Sin ella |
|-------|------------|----------|
| Módulo `heavy-jobs` | Cola común para suites, builds y emuladores; señales `QUEUED` y `SLOTHELD` | Las suites se lanzan con lo que documente el proyecto, una a una |
| Módulo `sessions` | Exige que las sesiones nazcan sin diálogos de permiso, si el desarrollador lo eligió | El modo de cada sesión es el que tenga |
| Módulo `openspec` | Changes, `tasks.md` y la orden `/cierra-sesion` | El trabajo sale de las reglas y de lo que cada sesión tiene entre manos |
| Módulo `devtools` | Herramientas de desarrollo de la máquina | Las del proyecto |
| Vigía externo | Avisa al desarrollador si el proceso de la supervisora muere | Lo descubre el desarrollador al abrirla |
| Tarea programada de reanimación (su prompt viene con `supervision`; la tarea se crea en la app) | Despierta una supervisora sin proceso, y una viva cuyo turno se cortó (límite de uso, error de la API) y lleva 45 min sin latido fuera de la guardia (el corte por el límite de uso cuenta también en la guardia), y una viva cuyo cerrojo sigue en pausa por el límite de uso, en cuanto la cuenta vuelve a tener uso. Además reintenta cualquier sesión, en guardia o no y de cualquier proyecto, cuyo turno cortó un error de conexión con la API, en cuanto la red vuelve (como mucho 3 veces seguidas sin avance). Es la red de seguridad: con vigilante, la supervisora lo sabe antes por `APIERR` | Igual que la anterior |
| Detector de devoluciones de trabajo (`handoff-guard`, con `supervision`) | Reconoce textos que dejan trabajo al desarrollador (`HANDOFF`) | `IDLE` en guardia y la lectura del último mensaje |
| Corredor de pruebas y builds en la nube (`cloud-tests`, módulo `heavy-jobs`) | Lanza suites fuera de la máquina y compila las apps Android en el mismo corredor de la nube; iOS, solo a mano al publicar una versión, en el flujo manual de GitHub Actions del proyecto | Las suites se corren en local; un build de app se deniega y el paso se aparca |
| Lector de sesiones en la nube | `$L cloud` y señales `CLOUD` | Esas sesiones no se ven; se dice |
| Cambio automático de cuenta (`account-switch`, módulo `accounts`) | Reanuda sesiones cortadas por un límite en otra cuenta | `CUT` y el mensaje de reanudación de la supervisora |
| Pausa de proyectos (`project-pause`, con `supervision`) | Duerme un proyecto entero (`RESUMED` al volver) | No hay pausas |
| Aviso entre sesiones (`session-nudge`, con `supervision`) | Empuja sesiones ociosas con un mensaje; un corte por error de la API no lo empuja él, lo reintenta la tarea de reanimación | Lo hace la escalera de §W |
| Rutinas de la máquina (`routines`, módulo `routines`) | Avisos de escritorio (`routines notify`) y tareas programadas que no dependen de la cuenta | Los avisos no salen; se dice en el informe |
| Herramienta de segunda opinión | Un consejo antes de una decisión compleja | El panel |

Con el corredor de pruebas en la nube, al dar un encargo (F2, F6) que vaya a correr tests:

- un conjunto de pasadas que en total es una suite (lotes, varias órdenes seguidas) es una suite: va a la nube si el
  proyecto la declara, o a una sola pasada con `heavy-job run`;
- ningún encargo prohíbe `cloud-tests` a una sesión o a un subagente;
- compilar una app (Android, iOS, lo que sea) nunca se encarga en local: el encargo dice `cloud-tests build <objetivo>`
  (después `build-wait` y `build-fetch`). Un destino Android apunta a una suite de la receta y baja sus ficheros de una
  rama temporal del remoto, sin `gh`. Si el proyecto no declara `builds` en `.claude/cloud-tests.json`, añadirlo es
  trabajo del proyecto y el paso se aparca hasta entonces; la firma sigue siendo local. iOS solo lo compila macOS: es el
  único uso de GitHub Actions que queda, un flujo manual que se lanza a mano y solo al publicar una versión, nunca como
  comprobación rutinaria, y los certificados de Apple los crea el desarrollador;
- un run en verde de la nube para el mismo commit se cita como evidencia (`cloud-tests result <run>`, por test con
  `--tests --grep <patrón>`) en vez de repetirlo en local.

Con el módulo `heavy-jobs`, antes de abrir varias sesiones locales a la vez (o de cualquier paso local que necesite
memoria) pasas por `heavy-job memory --need <% de la RAM total>` y, si dice WAIT, sigues el procedimiento de espera y
auditoría de `heavy-job memory --help`. Los umbrales son los de la pieza de configuración `heavy-job`, no cifras del registro.

Ninguna de estas piezas concede autorizaciones: commit, publicación, despliegue y archivado siguen pidiendo una regla
escrita del proyecto o una orden del desarrollador.
