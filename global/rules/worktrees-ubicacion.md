# Ubicación de worktrees

Usa `~/.claude/scripts/worktree-location add [--repo DIR] [--base REF] RAMA` o `--detach`, también en pruebas y subagentes. Consulta `where` o `path RAMA`. Prevalece un flujo propio documentado en el CLAUDE.md del repo. La app y los agentes usan WorktreeCreate. No muevas los existentes.

Ruta normal `<root>/<proyecto>/worktree-<rama>-<AAAAMMDD>`. Con DDEV, dentro de `<repo>/.claude/worktrees/`, excluido de análisis, builds y tests. Cierre autorizado por WorktreeRemove o `git worktree remove`, sin forzar ni perder cambios. Si hay DDEV propio, antes `ddev delete` en él.
