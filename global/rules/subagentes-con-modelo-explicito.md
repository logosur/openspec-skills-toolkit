# Modelo de agentes y sesiones

- `Agent` y `Task` requieren `model` explícito salvo fork. Aplica primero la regla por rol. Por defecto Sonnet para implementación, exploración y verificación, Haiku para búsquedas triviales.
- Opus o Fable requieren `[opus: <motivo real de 10 caracteres o más>]` en `description` o `prompt`, salvo panel con descripción que empieza por `Panel`. Sin regla por rol, resérvalos para arquitectura, seguridad, concurrencia, fallos difíciles o dos intentos fallidos más baratos.
- `start_session` con prompt requiere modelo explícito y la misma marca para Opus/Fable en prompt o background. No afecta a solo título o `proposal_id`.
- Con `austerity: true`, usa Sonnet en lugar de Opus o Fable, salvo el panel. Las decisiones no documentadas van al panel.
- `~/.claude/hooks/agent-model-gate` aplica el control de modelos si el override activa `enabled` (por defecto apagado). La clave retirada `advisor_max_per_day` se ignora.
