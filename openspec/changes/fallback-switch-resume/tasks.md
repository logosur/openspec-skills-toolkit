# Tasks: a fallback episode never holds the resume after an account switch

## 1. Gate

- [x] 1.1 `switch_task` and its place before the held prefixes (D1).
- [x] 1.2 The session's `switch` mark and the budget (D2).
- [x] 1.3 `switch_message` before the refusal of delegation (D3).
- [x] 1.4 The rule `proveedor-de-reserva.md` says it.

## 2. Tests (`GateSwitchTests`, names starting with `test_gate_switch_`)

- [x] 2.1 One test per scenario of R1, R2 and R3.
- [x] 2.2 The real `account-switch` still has `TASK_ID`, `REVIVE_TASK_ID` and `rescue_due`.
- [x] 2.3 A probe of the gate's contract: the marked message passes during an episode.

## 3. Verification on a machine

- [ ] 3.1 [prod-verify] The first real switch with an episode active: the resume task claims the event without waiting
      for the rescue, and the stopped sessions get their message.
