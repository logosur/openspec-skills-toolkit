# Diagnosis — actions-supervisor-decides

## What happened

1. The control `actions_manual_only` was installed: a detector lists every workflow with an automatic trigger and the
   PreToolUse hook `actions-trigger-gate` refuses to write one. The only exception was `actions_auto_allowed` in the
   project's `.claude/toolkit-override/supervision.json`, a `grant` key.
2. A supervisor had a workflow that builds the package its cloud test suites need and only runs when the dependencies
   change. It declared it in the override with its reason and, because the approval was reserved to the machine's
   owner, queued a question; the question blocked something the developer had ordered, so it was presented before the
   final batch.
3. The developer rejected the question: supervisions run with maximum unattended execution, nothing of this kind may
   depend on him, and when GitHub Actions is used is for the supervisor to decide.
4. Every supervisor had the installed skill loaded. The supervisor followed the texts exactly.

## Root cause

The design of the control, in four places that all said the same thing:

| Where | What it said |
|-------|--------------|
| `global/scripts/lib/project_override.py` | `'actions_auto_allowed': (list, GRANT, …)` |
| `global/scripts/lib/workflow_triggers.py` `allow_list()` | an unapproved declaration is ignored, with the note «the machine's owner has not approved that file» |
| `global/hooks/actions-trigger-gate` `REASON` | «only the machine's owner approves that file (`project-override approve`), so register the question with `ask-queue add --default "Keep it manual"`» |
| `global/scripts/lib/supervisor/actions.py` `REMEDY`, `reference/vigilancia.md`, `reference/cambios.md`, `reference/anti-patrones.md`, `README.md` | «solo lo aprueba el dueño de la máquina (`ask-queue`, por defecto «mantenerlo manual»)» |

The `grant` class exists for keys a repository could use to widen its own authority, because a repository is content
somebody else may have written. Keeping one workflow automatic does not widen any authority of the session: it is the
toolkit's own operational policy (where CI runs), applied by the project's supervisor. Classifying it as a grant sent a
routine decision to the developer.

A second, latent defect: the approval was bound to the whole file's bytes. Writing `actions_auto_allowed` into a
`supervision.json` that also carries an approved grant (`free_messages`) would have withdrawn that grant silently.

## Every `grant` key today

| Piece | Key | What it grants | Kind of decision | Recommendation |
|-------|-----|----------------|------------------|----------------|
| `agent-model-gate` | `exempt` | the model gate stops applying to the project's sessions (any subagent model, no reason marker) | widens what sessions may spend; it is a budget control the owner set | stays reserved to the owner |
| `mail-send-gate` | `exempt` | the project's own shell send flow may send mail | sends to third parties, a hard limit | stays reserved to the owner |
| `routines` | `profiles` | permission profiles (allow rules) for the routines that run in the project | widens permissions of unattended runs | stays reserved to the owner |
| `routines` | `profile_lift` | takes back common denies for a profile | widens permissions, lifts a safety deny | stays reserved to the owner |
| `stores` | `apps` | the store tool works on the project's store apps (consoles read with the owner's accounts, uploads to test tracks) | acts on the owner's store accounts | stays reserved to the owner |
| `supervision` | `free_messages` | the project's sessions write to sessions of any project without the dialog | lifts the cross-project message control, whose exceptions are the owner's | stays reserved to the owner |
| `supervision` | `actions_auto_allowed` (before this change) | one workflow keeps an automatic trigger | operational and reversible: where one CI job runs; no permission or security widened | **moves to `decide`** |

None of the other six is the same case: each one widens a permission, a budget or a reach outside the project, so this
change leaves them as they are.

## What would have caught it

A requirement that every exception of a supervision control names who decides it, with a test that no text of the
control routes it to `ask-queue` or to the owner's approval. The new capability `actions-manual-only` adds exactly that
(scenario «No text of the control sends the decision to the developer»).
