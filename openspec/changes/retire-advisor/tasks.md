# Tasks — retire-advisor

Requirement references: the deltas under `specs/`. Decisions: D1-D7 in `design.md`.

## 1. Rules and skill text

- [x] 1.1 `modelo-por-rol.md`, `subagentes-con-modelo-explicito.md`, `orquestacion-de-subagentes.md`: the advisor
  bullets say what replaces them (capable `Agent` with its mark; documented sources, then the panel; Sonnet alone under
  austerity). Check: `grep -rniE "advisor|asesor" global/rules` lists only the retired-key sentence.
- [x] 1.2 `proveedor-de-reserva.md`, `modo-reserva.md`, `README.md`, `global/modules/core.yaml`, `usage.yaml`: no advisor
  wording. Check: `python3 -m unittest scripts/toolkit/tests/pieces/test_supervisor_reserve_text.py`.
- [x] 1.3 `supervisa-sesiones/reference/cambios.md`: a dated entry whose only step is to stop consulting the advisor.

## 2. Gate and usage-watch

- [x] 2.1 `agent-model-gate`: remove the advisor branch, counter, message, key, probe and matcher; keep the retired key
  tolerated. Check: `python3 -m unittest scripts/toolkit/tests/pieces/test_agent_model_gate.py` (includes the old
  override case and the advisor-is-ignored case).
- [x] 2.2 `usage-watch`: remove `advisor-excess`, its cap, metric, proposal and the `agents` advisor section; keep the
  collector reading old `advisor_message` iterations. Check: `python3 -m unittest scripts/toolkit/tests/pieces/test_usage_watch.py`
  and `python3 global/scripts/usage-watch self-test`.
- [x] 2.3 Reserve mode: `advisor` out of `relay_denied_tools`, the gate branch, the typed-prompt context and the entering
  notice. Check: `test_fallback_mode.py` on the machine.

## 3. Pending changes and specs

- [x] 3.1 Edit the active changes that spec'd the advisor refusal or mentioned it in texts (`supervisor-fallback-relay`,
  `kimi-fallback`, `fallback-switch-resume`); keep their dated evidence rows.
- [ ] 3.2 On archive: apply the deltas to `openspec/specs/{agent-model-gate,subagent-orchestration,usage-watch}` and edit
  the Purpose paragraphs of the first two, which still describe the advisor cap (a Purpose is not part of a delta).

## 4. Verification

- [x] 4.1 `python3 scripts/validate-toolkit.py`, `python3 -m unittest scripts/test_validate_toolkit.py`,
  `python3 scripts/privacy-check.py --range origin/main..HEAD`, `openspec validate retire-advisor --strict`.
- [x] 4.2 `test_override_hygiene.py` and `test_settings_layer.py` pass with the old key in an override.
