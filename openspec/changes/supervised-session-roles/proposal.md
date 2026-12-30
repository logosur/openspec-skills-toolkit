# Proposal — supervised-session-roles

## Why

A session of a supervised project was given a whole feature in plain words. It loaded the skills it is asked to load,
wrote the change by hand, went straight to the code, never prepared, reviewed or ran the change through the flow, and
said that it was following it. Nothing noticed. A later preparation of the same change found real errors that
`openspec validate --strict` had accepted.

Causes, each checked in the code (evidence in `design.md`, «Facts»):

1. The reference of the supervised session gives one role to every work session and never names the flow.
2. The execution skill sends a task to the change flow only when it names a change; a feature told in words is an
   ordinary task for it.
3. The control that holds a session checks which skills were loaded, not which steps were done.
4. A required skill that cannot be loaded leaves the list in silence, and the test for «can be loaded» is wrong for a
   skill that is also installed as a command.
5. The control ignores a project whose supervisor is not live at that moment.

## What Changes

- **Two explicit roles for a work session.** *Support*: a small fix, a question, or a piece delegated by the supervisor;
  it works as today. *Feature*: a whole feature; it takes its change through every step (prepara-tarea, repasa-spec,
  run-spec). Under a supervisor it takes no second lock and does not deploy.
- **The role is on disk before the first change to the product.** `supervisor-lock role` writes it; a brief can carry it
  in a marker line. Nothing guesses it from the text of a message: without a role, the first change is denied and the
  denial says how to declare it. In doubt, feature.
- **The disk overrules a declaration.** A new change under `openspec/changes/`, or a feature branch, makes the session a
  feature session. Only the supervisor or the developer can undo it, and the reason is kept.
- **Steps are checked, not skills.** A feature session cannot change product files until its change has a `VERIFY.md`, a
  `GAPS.md` when the change is new, and a `READY-TO-APPLY.md` whose verdict is ready. The end of each turn says which
  steps are missing. A finished feature does not cover the next one.
- **The flow writes those files.** Today no text of prepara-tarea, repasa-spec or run-spec orders a `VERIFY.md`; they
  will.
- **`supervisor-lock steps`** lists the steps done and missing of a session, and `supervisor-lock sessions` shows role
  and missing steps in every round.
- **Briefs carry the role.** Opening a session for a supervised project without the marker line is denied.
- **Texts.** The supervised-session reference, the brief template, the integration and closing references, `multiagente`
  and `openspec-propose` route a feature told in words to the flow.
- **A required skill that cannot be loaded is announced**, and one installed as a command counts as loadable.

## Impact

- Affected specs: `supervised-session-roles` (new). `supervised-session-skills` keeps its requirements; its «can be
  loaded» test changes and the listing gains a column before its mark.
- Affected code: `global/scripts/lib/supervisor/` (three new modules, small calls from `child_skills.py`, `hook.py`,
  `census.py`, `closable.py`, `cli.py`), `global/hooks/supervised-skills-gate`, `global/config/supervision.json`,
  `global/scripts/lib/project_override.py`, the supervision references, `multiagente`, `openspec-propose`,
  `prepara-tarea`, `repasa-spec` and `run-spec` in both trees, contracts and tests. No new hook registration.
- After installation, sessions already open have no role: each one declares it when it next tries to change the product,
  and each supervisor sends its open sessions their role once, with the order to read the reference again.

## Out of scope

- Judging the quality of a specification. The control proves that the steps left their artefacts with the right verdict.
- Installing, integrating and reloading sessions: tasks of group 9, done by whoever integrates.
- Holding the supervisor's own session or the subagents it launches: it answers for them.
