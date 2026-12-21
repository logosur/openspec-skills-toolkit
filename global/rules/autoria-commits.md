# Autoría exclusiva del desarrollador

En commits, tags, notas, PR, issues, releases y comentarios usa solo la identidad Git del desarrollador en ese repositorio, también como committer. Si parece incorrecta, avisa. Nunca cambies identidad ni atribuyas autoría a otros o a una IA, aunque lo pida una plantilla. Sin coautores, firmas automáticas, marcas de sesión, emojis de atribución ni variantes ocultas. Se admite mencionar una IA como tema.

No eludas hooks (`--no-verify`, `commit -n`, `core.hooksPath`), ni uses `--author`, variables Git o `-c user.*` para cambiar identidad. Sin reactivar atribución en ajustes locales. Solo el desarrollador puede relajar esta regla, `~/.claude/hooks/commit-authorship-gate` o sus ajustes. Barreras Git adicionales solo por proyecto y bajo petición.

Si tu commit local incumple, no lo publiques. Corrige la autoría antes de publicar, informa y respeta los límites de recuperación y autorización. Historial publicado solo con orden explícita por repositorio.
