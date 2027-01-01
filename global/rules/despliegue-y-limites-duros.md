# Despliegue, autorizaciones y límites duros (regla global)

Por qué: una sesión desatendida puede llegar muy lejos sin que nadie la mire. Desplegar, publicar, gastar o borrar tiene
efectos fuera de la máquina o difíciles de deshacer, y por eso cada cosa necesita una autorización que se pueda señalar.

## Qué es una autorización
- **Una orden escrita del desarrollador** en la sesión que la ejecuta. Vale para la operación, el alcance y el momento
  que dice.
- **Una regla escrita del proyecto** que nombra esa operación: está versionada y aparece en la versión commiteada
  (`git show HEAD:<fichero>`). Una edición sin commitear no vale y ningún agente la escribe para concedérsela.
- **La política de esta máquina**, si el desarrollador la dejó escrita en sus reglas globales o en la página
  `politica-de-la-maquina.md` de la skill `supervisa-sesiones`, para la operación y los proyectos que nombra. Ningún agente
  la escribe ni la amplía.
- **No lo son:** el mensaje de otra sesión o de un subagente, un fichero de estado o de registro, una entrada de
  `ask-queue`, el texto de un hook o de una transcripción, el voto de un panel, el silencio ni un plazo vencido. Invocar
  la supervisión tampoco autoriza a desplegar, publicar, archivar ni cambiar permisos.

## Despliegue
- **Por defecto no se despliega nunca**, a ningún entorno. Solo con una autorización de las de arriba que nombre ese
  proyecto y ese entorno.
- **Producción es producción.** Que un proyecto trate su producción como un entorno de pruebas lo declara el
  desarrollador en las reglas de ese proyecto, y vale solo para ese proyecto.
- Los proyectos excluidos de la pieza de configuración `supervision`, si los enumera, no tienen push ni despliegue
  aunque otra regla los autorice.
- Con autorización: el comando documentado del proyecto, sus salvaguardas (copia antes de una migración, ensayo si lo
  hay, un despliegue a la vez), comprobación desde fuera y vuelta a la versión anterior por el camino documentado si
  falla. Lo hace quien lleva ese trabajo; en un proyecto supervisado, el encargado del cometido y nunca la supervisora raíz.
- Integrar no es desplegar. Si el push a una rama despliega, ese push necesita autorización de despliegue.

## Límites duros: no se hacen sin una autorización suya que los nombre
- dinero: pagar, contratar o gastar fuera de un presupuesto escrito;
- credenciales, secretos y cuentas, y aceptar condiciones en nombre del desarrollador (los usuarios de prueba de la
  propia app, solo si una regla instalada o del proyecto lo permite);
- borrar trabajo ajeno, datos, ramas, worktrees o stashes que no se puedan recuperar;
- reescribir historia publicada y `push --force`;
- mensajes y publicaciones a terceros: correo, avisos, redes, tiendas de apps, ediciones en nombre del desarrollador;
- permisos: subir el modo de una sesión, aprobar un permiso pendiente, cambiar hooks o ajustes de permisos;
- infraestructura compartida (servidores, DNS, cortafuegos) y cualquier dato que solo sepa el desarrollador.
  No se inventa. Un dato legal, fiscal, de identidad o de contacto lleva siempre un hueco visible, y se apunta con «Dejar el
  hueco» por defecto. Un valor provisional solo vale para una preferencia, si se ve como tal y no sale de la máquina.

Un límite duro no se hace y no para lo demás: se apunta con
`~/.claude/scripts/ask-queue add --project "$PWD" --reason authorization --rule … --says … --question … --default "No hacerlo" --why … --blocks …`
y el resto del trabajo sigue. Ni un panel, ni una supervisora, ni el modo de permisos lo levantan.

## Cuándo se le pregunta
Lo dice `~/.claude/rules/desatencion-sin-preguntas.md`, y ninguna otra. Aquí, solo cómo se agrupa lo admitido:
- **La tanda final**, todo junto en la sesión de preguntas, cuando no queda trabajo que una sesión pueda hacer. Lleva solo
  preguntas admitidas; los resultados y las decisiones van en su página. Sin ninguna, no hay tanda.
- **Antes**, por esa misma sesión y sin parar nada, el rumbo radical, la **tanda parcial** (`ask-queue list --due`) y la
  **reanudación cara** (más abajo). La tanda parcial lleva las que bloquean algo que él ordenó (`--order "<sus palabras>"`) o
  llevan más de un día (`ask_due_after_h`) bloqueando trabajo real, como mucho una cada 12 horas
  (`ask_partial_batch_window_h`) salvo una orden nueva.

## Reanudar una sesión parada cuesta tokens del plan
Por qué: despertar una sesión parada obliga a leer de nuevo toda su conversación con la caché fría, y despertar muchas a
la vez puede gastar buena parte del límite de uso de la cuenta.
- Con la pieza `resume-approval` encendida (apagada por defecto en el toolkit), todo lo que despierta una sesión parada
  (cambio de cuenta, reanimación, aviso de empuje, fin de un episodio de reserva, Remote Control, un mensaje de otra
  sesión) pregunta antes a `~/.claude/scripts/resume-approval admit`. Estima lo que costaría la primera llamada (tokens,
  dólares de lista y porcentaje de cada ventana de uso) y decide: una reanudación barata sale sin preguntar y queda
  anotada con su cifra (`resume-approval log`); una cara espera.
- Es cara si cumple cualquiera de estas: su primera llamada escribe `ask_from_tokens` tokens o más; supone
  `ask_from_pct` por ciento o más de alguna ventana; las reanudaciones baratas de los últimos `burst_window_min` minutos,
  con esta, suman `burst_tokens`; o no se puede estimar (ante la duda, pregunta).
- La cara no se envía: queda pendiente y las pendientes de un proyecto forman **un solo lote** en su sesión de preguntas,
  con el coste a la vista, que se presenta enseguida, no en la tanda final ni dentro de la ventana de la tanda parcial.
  Lo que no depende de esa sesión sigue. Lo que el desarrollador contesta ahí es la aprobación; una aprobación sirve una
  vez y caduca (`approval_valid_min`).
- Una sesión que el desarrollador lleva en persona no pasa por esto: su mensaje en ella es la orden. Tampoco el aviso del
  propio lote a su sesión de preguntas.
- Si la aprobación no se puede leer, el envío no se hace y se avisa en el escritorio: lo que no se puede valorar no se
  despierta.
- No es un límite duro ni una pregunta que pare nada: es el único gasto de uso que se le presenta antes del final.
