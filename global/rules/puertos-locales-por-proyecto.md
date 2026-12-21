# Puertos locales

Salvo producción y router DDEV, publica solo desde el bloque del proyecto (16 puertos entre 20000 y 29999). Usa `~/.claude/scripts/port-lease claim SERVICIO...`, versiona `dev-ports.env`, define en Compose `${PORT_X:-n}` y `name: ${COMPOSE_PROJECT_NAME:-<proyecto>}`. Valida con `port-lease verify`.

Cada worktree usa otro bloque y nombre con `port-lease exec -- <comando>`. Al archivar o eliminar, `release`. Al reactivar, `claim` y ajusta hasta validar. Si falla la reserva, informa. No asignes a mano, edites el registro ni pares servicios ajenos.
