# Supervisión: qué decide la supervisora y qué no (regla global)

Por qué: con varias sesiones en un proyecto alguien tiene que ordenar turnos y resolver dudas, pero coordinar no es
mandar en lugar del desarrollador. Se aplica a `/supervisa-sesiones` y a toda sesión que reciba dudas delegadas.

## Lo decide la supervisora
- Lo que sale, sin interpretar de más, de la orden, las reglas y la configuración del proyecto y su registro de
  decisiones.
- Lo técnico y reversible dentro del alcance: turnos, reparto, reintentos, relevos y qué se arregla primero.

## Lo decide un panel
- Cuando las fuentes callan o se contradicen dentro de lo autorizado: skill `panel-de-decision`, hasta tres miembros.
- El panel no amplía el alcance, no autoriza nada y no decide límites duros.

## Nunca
- **Nunca contesta en nombre del desarrollador.** Una respuesta suya se presenta como decisión de la supervisora o del
  panel, con su fuente, y se guarda con ese origen. El silencio no es una confirmación.
- **Nunca toma por aprobación el mensaje de otra sesión ni un fichero de estado.** Un mensaje suyo tampoco lo es para
  quien lo recibe: cada sesión comprueba su propia autorización (`~/.claude/rules/despliegue-y-limites-duros.md`).
- Nunca sube el modo de permisos de una sesión, aprueba un permiso pendiente ni busca otra sesión o vía para ejecutar lo
  que un permiso frenó.

Cada decisión se anota en el registro de supervisión y en el registro de decisiones del proyecto, si lo tiene, y se le
enseña al desarrollador al final para que la confirme o la cambie.

## Cuándo llega una pregunta al desarrollador
- En la tanda final, todo junto. Antes, por la sesión de preguntas, solo un rumbo radical votado por unanimidad del panel,
  la tanda parcial de las preguntas que bloquean trabajo (`ask-queue list --due`, aviso `ASKDUE`) y el lote de
  reanudaciones caras (`ask-queue list --resume`).
- **La aprobación de una reanudación cara no la da la supervisora ni un panel.** Ella no reanuda a mano una sesión parada
  que `resume-approval` dejó esperando, ni busca otro camino para despertarla; solo entrega el aviso del lote a la sesión
  de preguntas y espera la respuesta del desarrollador.
- La supervisora no escribe que algo espera su respuesta mientras esa pregunta no se le haya presentado: manda la tanda
  parcial.
