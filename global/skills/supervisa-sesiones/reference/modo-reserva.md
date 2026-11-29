# supervisa-sesiones: modo reserva (Kimi cuando el plan se agota)

> Referencia del núcleo (`../SKILL.md`). Cuando el plan está a punto de agotarse (un 15 % o menos), el trabajo nuevo
> pasa al proveedor de reserva, Kimi K3.1 Pro con `claude-ollama`. Mientras el paso automático no esté instalado
> (change `kimi-fallback` del toolkit), cada supervisora lo aplica a mano con esta página.

## Cuándo entra y cuándo sale

- **Entra** cuando `get_usage` da 85 % o más en «5-hour limit» o en «Weekly · all models». La ventana semanal de Fable
  no cuenta. El uso extra solo cuenta si está activado y tiene tope.
- **Sale** cuando las dos ventanas llevan 10 minutos por debajo del 75 % (normalmente, al renovarse la ventana).
- **Se mira** en cada ronda (F1 y cada tick de F4) y justo antes de lanzar un subagente o una sesión, siempre con
  `get_usage`, nunca con una hora anotada.

## Mientras dura

1. **Nada nuevo en Claude:** ni `Agent` (tampoco el panel ni el asesor), ni `start_session`, ni mensajes que despierten
   una sesión para trabajar. Lo que ya corre termina su turno, y nada se corta a medias (merge, rebase, deploy).
2. **El trabajo nuevo lo hace Kimi K3.1 Pro**, con `claude-ollama -p` en segundo plano y en un worktree propio. Mientras
   no exista la guardia del change, se aísla así:

   ```bash
   env -i HOME="$HOME" PATH="$PATH" USER="$USER" LANG=C.UTF-8 XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" \
     ~/.local/bin/claude-ollama -p "$(cat <fichero del brief>)" --permission-mode acceptEdits --max-turns 300 \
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

## Al salir

Revisa cada rama de Kimi (diff y tests) antes de integrarla, relanza lo aplazado y anota en el historial cuánto duró.
