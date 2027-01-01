# Proposal — reuse-panel-brevity

## Why

- Nothing in the catalog says what to build and what to look for first. `prepara-tarea`, `openspec-propose`,
  `openspec-gap-analysis`, `mejora-tarea`, `repasa-spec`, `run-spec`, `opsx-apply` and `verifica-tarea` do not mention
  reuse, so common machinery is written again, and code taken from another repository enters without being declared.
- When a task is to be based on someone else's project, no step chooses which one, and `panel-de-decision` allows at most
  three members.
- No always-loaded rule says how much to tell the developer, so long technical results reach them whole.

## What Changes

- **Reuse before building** (`docs/openspec/reuse.md`, one contract for every stage). Preparing a change splits the spec
  into domain and common pieces, searches the common ones in a fixed order and records the result. What comes from another
  repository is declared, what is left out included, and someone who did not write the code checks it.
- **Panel for the base project** (`panel-de-decision`). Choosing which projects to build on always goes to a panel of three
  or five members who read the candidates' code. Useful material decides; stars only guide.
- **Brevity by default** (`global/rules/contar-lo-justo.md`, always loaded): the milestone, what comes next and what affects
  the developer; headlines on "tell me the rest"; detail only about the thing asked.

## Out of Scope

- No tool that detects copied code: the comparison is done by a reader.
- No change to the bodies of personal versions installed over these files; their owner applies them.
- No change to the hard limits, the final batch or when a session may interrupt.

## Acceptance

Each scenario of the three specs, checked as `VERIFY.md` says.
