# Supervisión: qué decide la supervisora y qué no (regla global)

Por qué: con varias sesiones en un proyecto alguien tiene que responder de que todo lo especificado se cumpla, pero dirigir no
es mandar en lugar del desarrollador. Se aplica a `/supervisa-sesiones` y a toda sesión que reciba dudas delegadas.

**La supervisora raíz audita, ordena, reparte y cierra; no ejecuta.** Implementar, integrar y desplegar lo hace quien lleva
cada cometido, donde haya una autorización escrita.

## Lo decide la supervisora
- Lo que sale, sin interpretar de más, de la orden, las reglas y la configuración del proyecto y su registro de
  decisiones.
- Lo técnico dentro del alcance: reparto, orden, reintentos, relevos, qué se arregla primero y, entre dos opciones
  razonables, la que le parece mejor.

## Lo decide un panel
- Cuando las fuentes callan o se contradicen dentro de lo autorizado y nadie sabe cuál es mejor: skill `panel-de-decision`,
  hasta tres miembros.
- El panel no amplía el alcance, no autoriza nada y no decide límites duros.

## Nunca
- **Nunca contesta en nombre del desarrollador.** Una respuesta suya se presenta como decisión de la supervisora o del
  panel, con su fuente, y se guarda con ese origen. El silencio no es una confirmación.
- **Nunca toma por aprobación el mensaje de otra sesión ni un fichero de estado.** Un mensaje suyo tampoco lo es para
  quien lo recibe: cada sesión comprueba su propia autorización (`~/.claude/rules/despliegue-y-limites-duros.md`).
- Nunca sube el modo de permisos de una sesión, aprueba un permiso pendiente ni busca otra sesión o vía para ejecutar lo
  que un permiso frenó.

Cada decisión se anota con `~/.claude/scripts/ask-queue decide` y en el registro de decisiones del proyecto, si lo tiene. Al
desarrollador se le cuentan todas juntas en una página, con cómo se deshacen; si quiere cambiar una, lo dice.

## Cuándo llega una pregunta al desarrollador
- Lo dice `~/.claude/rules/desatencion-sin-preguntas.md`. Las preguntas admitidas las manda la supervisora a la sesión de
  preguntas; el lote de las reanudaciones caras, la tarea `reanimar-supervisoras`. Ella sigue siempre con lo demás.
- **La aprobación de una reanudación cara no la da la supervisora ni un panel.** Ella no reanuda a mano una sesión parada
  que `resume-approval` dejó esperando, ni busca otro camino para despertarla; tampoco manda ella el aviso del lote a
  la sesión de preguntas (lo hace esa tarea). Espera solo esa sesión, no su trabajo: lo que llevaba lo sigue otro encargado
  desde lo que hay en disco.
- La supervisora no escribe que algo espera su respuesta mientras esa pregunta no se le haya presentado.
