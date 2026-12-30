# Proposal — steps-whoever-launches

## Why

The step control holds a change to the product until the OpenSpec change of that work is prepared and reviewed. It asks it
only of the sessions a supervisor opens. The owner of a supervision lock and its helper sessions are exempt, and with them
every subagent they launch: `supervised-session-roles` says so on purpose (SR13, «Subagent of the supervisor»). Most code
of a supervised project can be written that way.

Checked in the folders of this repository on 2026-12-29: of 41 changes created since 2026-12-02, 34 have none of `VERIFY.md`, `GAPS.md` and
`READY-TO-APPLY.md`, and one has the three. Nobody has classified which of the 41 were features, so this does not say how
many should have had them; it says that nothing asked. A synthetic project shows the same: a subagent of the supervisor writes a source
file of a feature without steps and nothing is said.

## What Changes

- A feature needs the same steps whoever makes it, and a small fix needs none, whoever makes it. Which of the two it is comes
  from `feature-or-fix-by-vote`. That holds for the supervisor, a helper session or a subagent of either.
- For them the role belongs to the checkout, not to the session: one supervisor has several pieces at work at once, each
  in its own worktree.
- `supervisor-lock integrate` refuses to bring in a change whose steps are missing.
- Who owes a step does not change for the sessions a supervisor opens; what proves it does. A supervisor that only coordinates is asked nothing.

- The review of a specification counts only when another agent made it, and the program reads that in its transcript.
- The files of a step no longer prove it. The step counts when a transcript shows that its skill was really loaded for that
  change, with the literal order in the request, and that its files were written afterwards.

- Before the code, the specification is compared with the order by agents that did not write it: each clause has its
  requirement, what the agent added is marked, and nothing is left out for a reason of the agent (SW12).

## Impact

- Replaces one scenario of `supervised-session-roles`: SR13, «Subagent of the supervisor».
- For every session of a supervised project, files written by hand stop being enough (SW6). It also changes SR10, SR11, SR16
  and SR24.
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

- Out, and said: projects without a supervisor, a project in a reserve episode, the cloud and another machine. The role that
  looks after the usage limits writes no product; if it does, it is found at the integration, like a run.

## Risks

- A true load that the program does not find would hold good work. It names what it looked for, and the skill can be loaded
  again in a minute.
- A skill can be loaded and its phases skipped. SW8 asks for what the phases leave, not only for the load; it does not prove
  that they were done well. The acceptor judges that.

## Answers

Clauses are numbered in the private ledger: S1 the framework is used as it is written; S2 the guidelines are worked out in
depth so that it does not happen again; F1 the three steps are for features; F2 a small fix goes directly; F3 a new
specification does what the project says; T1 to T4 of «given once, it holds always and everywhere». No words of his are here.

| Requirement | Clauses | Mark |
|-------------|---------|------|
| SW1, SW2 owed by the work, checkout by checkout | F1, F2, F3 | paraphrase |
| SW3 the supervisor does not free itself | F3, S2 | paraphrase |
| SW4 coordinating needs no steps | — | added: without it nobody could coordinate |
| SW5 not integrated without its steps | F3, S1 | paraphrase |
| SW6 nothing is loosened | — | added: protects what exists |
| SW7 reviewed by another agent | S1, S2 | paraphrase |
| SW8 the framework ran | S1 | literal |
| SW9 the request carries his words | S2 | paraphrase |
| SW10 a refusal can be solved | T2 | paraphrase |
| SW11 it starts in one project | — | added here; ordered in `order-ledger` (P1) |
| SW12 the specification answers the order | S2, T1 | paraphrase |

Who decides which of the two it is, and why it was not done before, are other clauses of the same message: the first is
`feature-or-fix-by-vote`; the second is told to him by who coordinates, not by a change.
