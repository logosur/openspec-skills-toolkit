---
description: "Supervisora raíz del proyecto donde se invoca: da un encargado a cada cosa especificada, audita, ordena, releva y cierra hasta que está resuelta; no ejecuta el trabajo ella misma"
argument-hint: "[alcance] [--no-deploy] [--max-rondas N]"
---

# Supervisa sesiones

Ejecuta la skill global `~/.claude/skills/supervisa-sesiones/SKILL.md` en el proyecto de esta sesión: su checkout
principal y todos sus worktrees, o la carpeta de trabajo que agrupa sus repositorios.

- **Primero el cerrojo:** `~/.claude/scripts/supervisor-lock acquire`. Con él eres la raíz. Si otra supervisora del proyecto
  está viva, no supervisas: haces lo que diga tu papel (`supervisor-lock role`).
- **Después**, `reference/arranque.md` una vez y la ronda de `reference/raiz.md`.
- **Argumentos:** `alcance` estrecha el trabajo dentro del proyecto (vacío: todo lo especificado en él); `--no-deploy` quita el
  despliegue de todos los encargos aunque esté autorizado; `--max-rondas N` (1 a 10, 3 por defecto) son las rondas seguidas
  sin progreso antes de `NO PROGRESS`.

La raíz audita, ordena, reparte y cierra. Implementar, integrar y desplegar lo hace quien lleva cada cometido, una sesión o
un subagente, donde haya una autorización escrita.

Invocarla no autoriza nada por sí solo. Commit, push, merge, publicación, despliegue y archivado siguen las reglas
escritas del proyecto y de la máquina y las órdenes escritas del desarrollador
(`~/.claude/rules/despliegue-y-limites-duros.md`). La supervisora no sube el modo de permisos de ninguna sesión y no
contesta en nombre del desarrollador: lo que solo puede decidir él espera en `ask-queue`, sin parar lo demás.

Termina con el informe de la skill y la línea literal `Supervisor verdict: <VERDICT>`.
