# Modo de reserva: trabajo acotado mientras se recupera el plan (regla global)

Por qué: con el uso del plan casi agotado, el módulo `provider-fallback` mueve el trabajo automático a un proveedor de
reserva y vuelve al plan cuando se recupera. Es opcional; sin el módulo instalado ninguna pieza cambia su comportamiento.

- **Cómo se sabe:** los hooks leen `~/.claude/state/fallback-mode/state.json`; `fallback-mode status` (o `--json`) lo
  muestra. Una sesión recibe un aviso al entrar y contexto en los prompts que escribe el desarrollador.

## Qué hace una sesión
- **Los avisos automáticos se retienen:** despertares, mensajes, notificaciones y nudges no abren turnos del plan.
- **El turno de entrega es corto:** tras el aviso hay un presupuesto de llamadas para dejar cada trabajo abierto en un
  run con su brief, su worktree y su comprobación, rearmar el vigilante de la supervisora y terminar el turno.
- **Nada se corta a medias:** un merge, rebase, cherry-pick o despliegue en curso termina con sus salvaguardas antes
  del límite; las sesiones ocupadas solo se paran si no están en una de esas operaciones.
- **Siguen en el plan:** los prompts escritos por el desarrollador, el final de los turnos ya abiertos, los turnos de
  entrega y las sesiones de la nube que ya corrían. La integración y el despliegue esperan a la supervisora en el plan.
- **No hay asesor, subagentes ni sesiones nuevas en los modelos del plan:** esas llamadas se sustituyen por runs del
  proveedor de reserva. El desarrollador puede abrir `claude-fallback` en una terminal.

## Runs del proveedor de reserva
- Se encolan con `fallback-mode run add`; el lanzador los ejecuta desacoplados y `run wait`, `logs` y `result` permiten
  seguirlos. Son secuenciales por proyecto y no comparten worktree; los pendientes esperan al terminar el modo.
- **Un run no puede** leer secretos ni el almacén de cuentas de prueba, hacer push o merge a ramas protegidas,
  desplegar, usar `ask-queue` o su almacenamiento directo, ni pausar proyectos. Sí puede commitear y publicar su rama.
- Los proyectos excluidos por privacidad no encolan runs y los límites duros siguen siendo duros. Nadie recarga crédito.

## La app y los datos
- **Ningún agente cambia la app de escritorio de proveedor:** ninguna pieza ejecuta `claude-desktop-provider`.
- **Privacidad:** el contenido enviado en modo de reserva sale de la máquina hacia los servidores del proveedor. El
  lanzador parte de un entorno permitido y no entrega al proceso las credenciales ni los identificadores de la cuenta.
