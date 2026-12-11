# Proposal — actions-supervisor-decides

## Why

The `actions_manual_only` control (option of the config piece `supervision`) signals every GitHub Actions workflow
that starts on its own and refuses to write one. Its only exception, `actions_auto_allowed` in the project's
`.claude/toolkit-override/supervision.json`, was shipped as a `grant` key: it counted only while the machine's owner had
approved that exact file (`project-override approve`), and every text of the control told the session to put the
question in `ask-queue` and wait.

That turned an operational decision into an approval reserved to the developer. A supervisor that needed one automatic
workflow (it builds the environment its cloud test suites need, and runs only when the dependencies change) did exactly
what the texts said: it declared the workflow with its reason and queued the approval. The developer rejected it: the
supervisions run unattended, and whether a workflow of a project uses GitHub Actions automatically is the project
supervisor's call, not his. The cause is the design of the control, not a supervisor running an old skill.

## Current behaviour (FACT, read from the tree at `9d433ae`)

- `global/scripts/lib/project_override.py`: `actions_auto_allowed` is `(list, GRANT, …)`; a grant is in force only while
  the SHA-256 of the whole file is approved.
- `global/scripts/lib/workflow_triggers.py` `allow_list()`: an unapproved declaration gives an empty allow-list and the
  note «the machine's owner has not approved that file».
- `global/hooks/actions-trigger-gate` `REASON` and `global/scripts/lib/supervisor/actions.py` `REMEDY`: «only the
  machine's owner approves that file», «register the question with `ask-queue add --default "Keep it manual"`».
- `global/skills/supervisa-sesiones/reference/vigilancia.md` (row `ACTIONS`), `cambios.md` (2026-12-05 entry),
  `anti-patrones.md` (57) and `README.md` (project override table): the same instruction.
- An entry's `why` only has to be a non-empty string: `"x"` passes.
- The control has no OpenSpec capability: it shipped in commit «Keep CI workflows manual: detect, signal and refuse
  automatic triggers» without a change. This change adds the capability `actions-manual-only` for the parts it touches.

## What Changes

- New key class `decide` in `project_override`: an operational decision of the project's supervisor, written with its
  reason. In force as soon as the file says so; never needs, and never asks for, the owner's approval.
  `actions_auto_allowed` moves from `grant` to `decide`. No other key moves (see `evidence/diagnosis.md`).
- The reason is mandatory and must be a reason: an entry whose `why` is missing, blank, a placeholder or filler (fewer
  than 4 words or 20 characters, or a known placeholder such as `<reason>`, `TODO`, `n/a`) is a problem; the key then
  counts as absent, `project-override check` exits 1, and `supervisor-lock workflows` says why the workflows stay AUTO.
- An approval stays bound to the bytes of the file, except that an edit whose only change of content is to `decide`
  keys keeps it. Approvals recorded before this change are upgraded the first time they are read with their file
  unchanged. So writing `actions_auto_allowed` into a file that also carries an approved grant (`free_messages`) does
  not silently withdraw that grant.
- `actions-trigger-gate` additionally refuses a Write, Edit or MultiEdit of `supervision.json` that changes
  `actions_auto_allowed` when the writing session is a supervised child of a project with a live supervisor lock (the
  same role lookup the ask gate uses); its reason says that the supervisor decides. The supervisor, its questions
  session excluded, and a session nobody supervises may write it.
- Every text of the control stops sending the decision to the developer: the hook's deny reason, the Stop-hook remedy,
  `vigilancia.md`, `anti-patrones.md`, `README.md`, the global rule `override-de-proyecto.md` and `project-override`
  (`keys`, `show`, docstring). The supervisor's criterion goes into `reference/vigilancia.md` (a short section): GitHub
  Actions is not used for routine checks; an automatic trigger is justified only when what it does has no other means;
  the panel decides when the documents do not; it is recorded as a decision taken on the developer's behalf, never
  queued.
- `reference/cambios.md` gets a 2026-12-05 reload step: a supervisor that queued an approval question for a workflow
  closes it in `ask-queue` with a note, decides, declares if it applies, and records the decision.

## Scope

In: `project_override.py`, `project-override`, `workflow_triggers.py`, `actions-trigger-gate`,
`supervisor/actions.py`, the supervision skill's `reference/` files named above, `README.md`, `global/rules/override-de-proyecto.md`,
their tests.

Out: the other `grant` keys (listed and classified in `evidence/diagnosis.md`, left as they are); the `SKILL.md` core of
the supervision skill (does not grow); gating writes made through Bash (the workflow files are not gated there either:
the detector still lists every declaration with its reason).

## Impact

- A project that already declares `actions_auto_allowed` with a real reason keeps its workflow allowed, now without the
  approval. One with a filler reason sees its workflows go back to AUTO with a note that says why.
- No change for any other key, nor for a project without the file.
