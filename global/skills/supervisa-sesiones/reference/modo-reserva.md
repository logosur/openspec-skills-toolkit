# supervisa-sesiones: modo reserva (Kimi cuando el plan se agota)

> Referencia del núcleo (`../SKILL.md`). Cuando el plan está a punto de agotarse (un 15 % o menos), el trabajo nuevo
> pasa al proveedor de reserva, Kimi K3.1 Pro con `claude-ollama`.
>
> **Qué procedimiento sigue:** con el módulo `provider-fallback` instalado (`fallback-mode status` responde), el
> automático de «Entrada y salida automáticas». Sin él, el manual de «Procedimiento manual», más abajo.

## Cuándo entra y cuándo sale

- **Entra** cuando `get_usage` da 85 % o más en «5-hour limit» o en «Weekly · all models». La ventana semanal de Fable
  no cuenta. El uso extra solo cuenta si está activado y tiene tope.
- **Sale** cuando las dos ventanas llevan 10 minutos por debajo del 75 % (normalmente, al renovarse la ventana).
- **Se mira** en cada ronda (F1 y cada tick de F4) y justo antes de lanzar un subagente o una sesión, siempre con
  `get_usage`, nunca con una hora anotada.
- **Se actualiza** también con cada llamada a `get_usage`, que alimenta la lectura del módulo: la comprobación de la
  supervisora en cada ronda la mantiene al día.

## Entrada y salida automáticas

### Entrar: `FALLBACK <episodio>`

1. **Turno de entrega con tope:** dispones de `handoff_max_calls` llamadas a herramientas (25 por defecto; cada prompt
   escrito renueva el presupuesto). Al agotarlo solo quedan `fallback-mode`, `supervisor-lock`, `mcp__ccd_turn__*` y
   `stop_session`: termina el turno.
2. **Encola un brief por pieza de trabajo abierta**, con su worktree, lo ya hecho y su comprobación:

   ```bash
   fallback-mode run add --cwd <worktree> --brief-file <brief> --check '<orden de comprobación>' --label <etiqueta>
   ```

   Cómo empaquetar el trabajo delegado: `~/.claude/rules/orquestacion-de-subagentes.md`; no se repite aquí.
3. **Para las sesiones hijas ocupadas** que no estén a mitad de un merge o un deploy, como en una pausa. Nada se corta a
   medias: con merge, rebase o cherry-pick en curso, o un deploy con su cerrojo, terminan primero la operación y sus
   salvaguardas (copia, comprobación desde fuera y rollback si falla); el tope se aplica en la primera llamada posterior.
4. **Rearma el vigilante y termina el turno.** Las ejecuciones son desacopladas: no esperes a que acaben.

### Salir: `FALLBACK_END <episodio> runs=… held=…`

1. **Lee el resultado de cada ejecución:** `fallback-mode run list --project <dir>` y, para cada una,
   `fallback-mode run result <id>` y `fallback-mode run logs <id>`. La señal resume sus desenlaces en `runs`; las que
   seguían corriendo terminan y las pendientes quedan listadas.
2. **Revisa el diff de cada rama y ejecuta su comprobación antes de integrar.** Integra solo lo que haya pasado.
3. **Despierta a las sesiones que la guardia de prompts retuvo durante el episodio:** las lista `held` en la señal.
4. **Anota en el historial cuánto duró el episodio.**

Al terminar el modo, el siguiente tick cancela las ejecuciones pendientes (`mode_not_fallback`): su trabajo vuelve a
las sesiones del plan y se reencola solo si hay otro episodio.

## Procedimiento manual (sin `provider-fallback`)

## Mientras dura

1. **Nada nuevo en Claude:** ni `Agent` (tampoco el panel ni el asesor), ni `start_session`, ni mensajes que despierten
   una sesión para trabajar. Lo que ya corre termina su turno, y nada se corta a medias (merge, rebase, deploy).
2. **El trabajo nuevo lo hace Kimi K3.1 Pro**, con `claude-ollama -p` en segundo plano y en un worktree propio. Mientras
   no exista la guardia del change, se aísla así:

   ```bash
   env -i HOME="$HOME" PATH="$PATH" USER="$USER" LANG=C.UTF-8 XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" \
     ~/.local/bin/claude-ollama -p "$(cat <fichero del brief>)" --permission-mode acceptEdits --max-turns 80 \
     --disallowedTools "Agent WebFetch WebSearch" \
     --allowedTools "Read Edit Write Glob Grep Bash(<orden de tests del proyecto>:*) Bash(git status:*) Bash(git diff:*) Bash(git log:*) Bash(git add:*) Bash(git commit:*)"
   ```

   - El brief no lleva nada privado: lo que lee Kimi va a los servidores de Ollama.
   - Kimi no hace push, merge ni deploy, y no toca secretos, cuentas de prueba ni `ask-queue`. Eso lo hace la supervisora
     al salir del modo, después de revisar la rama.
   - La sesión que crea Kimi se añade al `--exclude` del vigilante.
3. **Tus propios turnos siguen en Claude**, porque una sesión de la app no cambia de proveedor: hazlos cortos y sin
   asesor. Lanza a Kimi, integra lo ya verificado y contesta a tus sesiones; lo demás espera a la salida. Lo que él
   escriba se atiende siempre.
4. **Decisiones:** con lo documentado. El panel espera a la salida; si eso bloquea trabajo, decides tú la opción
   provisional más reversible y lo anotas para el panel.
5. **Si Kimi se queda sin crédito** (HTTP 402) o Ollama no responde, no se vuelve a Claude: el trabajo espera a la salida
   y se anota.
6. **Austeridad:** al entrar, si no está encendida, pon `austerity: true` en la pieza `agent-model-gate` del override e
   instala. Al salir la apaga quien la encendió, y lo anota en su historial.

## Coste de cada encargo

- **Una microtarea por ejecución**, con su propia comprobación. La siguiente tarea va en una ejecución nueva, con contexto
  limpio; nunca varias tareas en una ejecución larga.
- **`--max-turns` entre 60 y 80.** Si una tarea no cabe, se divide.
- **El brief nombra exactamente qué ficheros leer.** Una revisión lee solo el diff de los commits nuevos
  (`git diff <último commit revisado>..HEAD`) y los ficheros que toca, no otra vez todo el cambio.
- **Tests:** solo los ficheros de test que toca el cambio o selecciones con `-k`. Nunca toda la suite dentro de una
  ejecución de reserva.
- **Un chequeo de salud o de crédito no pasa por el CLI completo:** es una petición mínima a la API del proveedor (unos
  pocos tokens), como mucho una por ronda.
- **Por qué:** cada petición reenvía toda la conversación, así que el coste lo domina el contexto y no la salida: se
  midieron unos 42 000 tokens fijos por petición con un lanzamiento normal frente a unos 1 000 con uno recortado;
  ejecuciones largas de 100 a 500 peticiones promediaron de 166 000 a 205 000 tokens por petición, con picos de 282 000, y
  un chequeo de salud cada pocos minutos por el CLI completo costó unos 80 000 tokens cada vez.
- **El lanzamiento recortado (`--bare` o equivalente) aún no se usa:** se salta los hooks de la máquina, así que espera al
  sandbox del sistema operativo del change `kimi-fallback` y a pasar explícitamente los hooks necesarios.

## Al salir

Revisa cada rama de Kimi (diff y tests) antes de integrarla, relanza lo aplazado y anota en el historial cuánto duró.
