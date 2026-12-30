# Proposal — steps-whoever-launches

## Why

The step control holds a change to the product until the OpenSpec change of that work is prepared and reviewed. It asks it
only of the sessions a supervisor opens. The owner of a supervision lock and its helper sessions are exempt, and with them
every subagent they launch: `supervised-session-roles` says so on purpose (SR13, «Subagent of the supervisor»). Most code
of a supervised project can be written that way.

Checked in this repository: of 41 changes created since 2026-12-02, 34 have none of `VERIFY.md`, `GAPS.md` and
`READY-TO-APPLY.md`, and one has the three. Nobody has classified which of the 41 were features, so this does not say how
many should have had them; it says that nothing asked. A synthetic project shows the same: a subagent of the supervisor writes a source
file of a feature without steps and nothing is said.

## What Changes

- A feature needs the same steps whoever makes it, and a small fix needs none, whoever makes it. Which of the two it is comes
  from `feature-or-fix-by-vote`. That holds for the supervisor, a helper session or a subagent of either.
- For them the role belongs to the checkout, not to the session: one supervisor has several pieces at work at once, each
  in its own worktree.
- `supervisor-lock integrate` refuses to bring in a change whose steps are missing.
- Nothing changes for the sessions a supervisor opens. A supervisor that only coordinates is asked nothing.

- The review of a specification counts only when another agent made it, and the program reads that in its transcript.
- The files of a step no longer prove it. The step counts when a transcript shows that its skill was really loaded for that
  change, with the literal order in the request, and that its files were written afterwards.

## Impact

- Replaces one scenario of `supervised-session-roles`: SR13, «Subagent of the supervisor».
- Affected code: `supervisor/work_role.py`, `work_gate.py`, `work_role_cmd.py`, `integration.py`; one existing test that
  asserts the exemption.
- After installation a supervisor with a helper at work in a worktree without steps is held at its next product edit.

## Current and expected behaviour

| | Today | Expected |
|---|---|---|
| The supervisor or its helper writes a feature without steps | passes (FACT: `Session.outside`, `work_role.py`; red test) | held, and refused at the integration |
| `VERIFY.md`, `GAPS.md` and `READY-TO-APPLY.md` written by hand | the steps count as done (FACT: `work_steps.steps` reads only files; `steps` says «not started in that session» and holds nothing, SR16) | the steps are missing, and the text says which skill to load and with what |

These five changes were first written that way: a person had to notice it.

## Scope

- In: who owes the steps, what proves them, the check at the integration.
- Out: what each step asks for (the flow skills), who decides that a piece is a feature (`feature-or-fix-by-vote`), and the
  acceptance of the result (`independent-acceptance`).

## Risks

- A true load that the program does not find would hold good work. It names what it looked for, and the skill can be loaded
  again in a minute.
- A skill can be loaded and its phases skipped. SW8 asks for what the phases leave, not only for the load; it does not prove
  that they were done well. The acceptor judges that.
