# openspec-skills-toolkit

Toolkit público de Claude Code y Cursor. Trabaja sobre la fuente. Las adaptaciones privadas van al override y las de cada proyecto a su `.claude/toolkit-override/`. Nunca introduzcas datos personales, rutas de máquina, proyectos o secretos. No concedas permisos ni apruebes overrides por iniciativa propia.

- Catálogo en `.claude/` y `.cursor/`. Mantén paridad, alias y reglas equivalentes. Documenta cada skill en ambos índices. Enrutamiento específico y breve. Una sola guía por flujo. Carga detalles solo cuando se necesiten.
- Instalación en `scripts/toolkit/`, módulos en `global/modules/`. Un dueño por fichero y contrato por hook. Ejecuta las piezas solo con HOME temporal. La instalación real es de lectura.
- Fases de repasa-spec y run-spec secuenciales. Verifica desde disco y conserva la evidencia. Nunca debilites pruebas. Sin commit, push, merge ni despliegue sin orden.
- Antes de cerrar el catálogo, ejecuta `python3 -m unittest scripts/test_validate_toolkit.py`, `python3 scripts/validate-toolkit.py` y `python3 scripts/privacy-check.py`. Antes de commit, privacidad con `--staged --require-private` y `--message`. Antes de fusionar, `python3 -m scripts.toolkit.behavior_check check --base origin/main`. No elimines ni saltes tests sin aprobación.
- Suites solo en la nube sobre rama publicada. Por defecto afectados. Para instalador o global se exige full. Nunca lances discover, stress ni el ejemplo completo en el portátil.
- Consulta la sección pertinente de [mantenimiento](docs/maintaining-toolkit.md) para exportar, modificar el catálogo o los módulos, o preparar la verificación en nube.
