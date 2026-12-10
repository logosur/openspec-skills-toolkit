# Tasks — message-gate-dialog-presence

## 1. Answered dialog counts as presence (ask gate)

- [x] 1.1 Write `scripts/toolkit/tests/pieces/test_ask_gate_dialog_presence.py` (off by default, on with an 8-minute-old
      dialog for free, supervised and owner sessions, error and unanswered dialogs, over-budget scan, deny texts).
      Check: the file runs 23 tests and passes with the option on and off.
- [x] 1.2 Add `dialog_presence_min` to `global/config/supervision.json`, `settings.DEFAULTS` and `settings.py`
      (`DIALOG_PRESENCE_MIN`); add `last_dialog_answer` to `human_turns.py`; wire `present_verdict`,
      `developer_present` and the free-session path in `ask_gate.py`; word the deny texts in `deny.py`; env override
      `ASK_GATE_DIALOG_PRESENCE_MIN`.
      Check: the new test file passes; `test_supervisor_lock.py` and `test_supervisor_subprojects_s7.py` pass;
      `python3 global/scripts/supervisor-lock self-test` passes with the four new checks.

## 2. A prior yes opens one send (cross-project gate)

- [x] 2.1 Write `scripts/toolkit/tests/pieces/test_cross_project_gate_options.py` (defaults unchanged, binding by
      project token and by recipient id, «no» answers, errors, age, one dialog one recipient, pruning).
      Check: the file runs 42 tests and passes; removing the «no» guard and the absolute-path check makes 15 fail
      (mutation check), then the file was restored.
- [x] 2.2 Add `prior_approval_min` to the config, the gate's inline defaults and `global/hooks/cross-project-message-gate`
      (`prior_dialog`, `consumed` state, log action `allow-prior-dialog`, deny-text sentence only while on).
      Check: the new test file and `test_cross_project_message_gate.py` pass (67 tests together).

## 3. Free projects

- [x] 3.1 Add `free_message_projects` to the config and the gate (`free_project`, absolute entries only, placed after the
      marker checks, log action `allow-free-project`) and cover it in the same test file.
      Check: relative entries (`.`, `project-a`, `../project-a`, `project-a/`) deny; a wrong-typed value allows nothing.

## 4. Documentation and validators

- [x] 4.1 Document the keys in the gate docstring and `global/contracts/cross-project-message-gate.yaml` (two new
      probes), in `global/rules/mensajes-entre-sesiones-solo-mismo-proyecto.md` and
      `global/rules/desatencion-sin-preguntas.md`, and add the 2026-12-02 entry to
      `global/skills/supervisa-sesiones/reference/cambios.md`.
      Check: `python3 -m unittest scripts/toolkit/tests/test_installer.py` ran 33 tests OK (it runs the contract
      probes); two `test_supervisor_subprojects_s7.py` tests were adapted because they read the top entry of the
      reload reference.
- [x] 4.2 Run the repository validators.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py` 59 OK; `python3 scripts/validate-toolkit.py`
      0 errors; `python3 scripts/privacy-check.py --require-private` 0 findings.

## 5. No time limit (follow-up)

- [x] 5.1 Add the word `no-limit` to the two minutes options: `minutes_option` and `load_minutes` in
      `global/scripts/lib/toolkit_config.py`; read through them in `settings.py` and in
      `global/hooks/cross-project-message-gate`; the env override of the ask gate takes the word too; the deny texts say
      no dialog was ever answered; spent dialog ids are kept as long as their yes could be reused.
      Check: an invalid value (another case, `inf`, a negative or non-finite number, a boolean, `null`, a list, a numeric
      string) is off, in both gates and in the environment override.
- [x] 5.2 Tests: `NoLimitTest` and `NoLimitStopHookTest` in `test_ask_gate_dialog_presence.py` (answered 5 hours and
      3 days ago still counts for free, supervised and owner sessions and for the Stop-hook helper; failed and missing
      dialogs; environment word; invalid values off; numbers unchanged; scan over budget away) and
      `PriorApprovalNoLimitTest` plus two deny-text tests in `test_cross_project_gate_options.py` (one yes opens one
      send, the second needs a new yes, spent ids never forgotten, refusals, invalid values off).
      Check: both files pass.
- [x] 5.3 Add the self-test checks (`supervisor-lock self-test`) and word the docs generically (the options accept
      minutes or `no-limit`, off by default): gate docstring and contract, the two rules, and a 2026-12-03 entry in the
      reload reference.
      Check: the self-test passes; the catalog validators and `privacy-check.py` report nothing.

## 6. Production verification (after the toolkit is installed on a machine)

- [x] 6.1 [prod-verify] The machine's private override sets `dialog_presence_min`; after the developer answers a dialog in
      a supervised session, that session may ask a question within the window (observed live in the decision log:
      `developer answered a dialog N s ago`).
      Evidence (checked 2026-12-10): the machine's supervision config sets `dialog_presence_min` to `no-limit`;
      `~/.claude/state/ask-gate/decisions.log` has 7 lines `developer answered a dialog`, for example
      `2026-12-05 14:38:05 … allow-present-owner mcp__ccd_turn__wrap_up developer answered a dialog 52019 s ago`.
      Limit: all 7 come from `wrap_up`, none from `AskUserQuestion`.
- [x] 6.2 [prod-verify] The developer turns on `prior_approval_min` and `free_message_projects` in the machine's private
      override himself (an agent does not turn them on); a cross-project send from a listed project passes and is logged
      `allow-free-project`, and a send covered by an earlier answered dialog passes once and is logged
      `allow-prior-dialog`.
      Evidence (checked 2026-12-10 with grep counts): the machine's supervision config sets `prior_approval_min` to
      `no-limit` and `free_message_projects` is empty (since 2026-12-03 on purpose: the project declares
      `free_messages` in its own override, `project-override show` → `free_messages = true [grant] in force`).
      `~/.claude/state/cross-project-message-gate/decisions.log` has 2 `allow-prior-dialog` lines (2026-12-07 14:04:39
      and 2026-12-09 22:43:14) and 351 `allow-free-project` lines.
