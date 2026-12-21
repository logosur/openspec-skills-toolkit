# Proposal — retire-advisor

## Why

Claude Code announced that the advisor tool is deprecated and will be switched off in early January (the fifth), and that
the client has been optimized to work without it: the recommendation is to choose a single strong model instead.

The toolkit therefore stops using the advisor everywhere. What it keeps exactly as strong as before is the automatic
control of which model each task runs on: every `Agent` and `start_session` names its model, Sonnet is the default, Opus
(or the capable model) needs a written `[opus: <reason>]` mark for the pieces the role rule lists, the decision panel runs
on the capable model, austerity denies Opus except for the panel, and `agent-model-gate` enforces it.

## What Changes

- **Rules and skill text.** Each place that said "consult the advisor" says what replaces it:
  - writing or reworking a spec or a brief: the author is an `Agent` on the capable model with its `[opus: ...]` mark
    (already the first of the Opus cases of the role rule); there is no separate second opinion;
  - a complex supervisor or orchestrator decision: documented sources first, then the decision panel (already the last
    step of the order of deciders);
  - under austerity, pieces that went to "Sonnet with the advisor" go to Sonnet alone, with the panel for a decision the
    documents do not settle.
  Files: `modelo-por-rol.md`, `subagentes-con-modelo-explicito.md`, `orquestacion-de-subagentes.md`,
  `proveedor-de-reserva.md`, the reserve reference of `supervisa-sesiones` (plus a dated entry in its `cambios.md`),
  `README.md` and `global/modules/core.yaml`.
- **`agent-model-gate`.** The `advisor` branch, its per-session counter, its message, its `advisor_max_per_day` key and
  its probe go. The hook matcher no longer lists `advisor`. A private override that still carries `advisor_max_per_day`
  keeps loading: only the keys of the shipped defaults count, so the key is ignored without an error.
- **`usage-watch`.** The `advisor-excess` rule, its proposal text, its metric, its cap (`advisor_max_per_day`, read from
  the gate piece) and the `advisor` section and `advisor_share` of `agents` go. Old transcripts that contain
  `advisor_message` iterations still parse and still count in the totals (kind `advisor`), so past figures do not change.
- **Reserve mode.** `advisor` leaves `relay_denied_tools`, the denial branch of `fallback-gate`, the typed-prompt context
  and the entering notice. The in-flight changes that described those texts are edited to match.

## Impact

- Capabilities: `agent-model-gate`, `subagent-orchestration`, `usage-watch` (deltas under `specs/`).
- Installed machines: re-run the installer once. The core hook registration changes (matcher without `advisor`); stored
  `advisor-excess` findings stay readable and are measured with the generic figure.
- Nothing about model choice weakens: `modelo-por-rol.md` keeps its table, its Opus cases and the
  austerity switch; the gate keeps requiring an explicit model and the mark.
