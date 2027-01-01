---
name: mejora-tarea
description: "Hydrate a proposal until ready."
disable-model-invocation: true
---

# Mejora tarea (OpenSpec)

You are running **mejora-tarea**: bring `openspec/changes/<slug>/` to **READY TO APPLY**.

## 1. Resolve `<slug>`

On the **first line**, parse the slug as the **first token after** `mejora-tarea` (optional leading `/`), separated by **whitespace only** — do **not** require a colon before the slug. Example: `/mejora-tarea task-commands`. If missing, use the change this conversation works on or, with none, the unfinished one worked on most recently (`openspec list --json`); say which and go on. With none at all, stop and say so. Slug MUST be kebab-case (folder name under `openspec/changes/`).

## 2. Discover state

```bash
openspec status --change "<slug>" --json
```

Parse `artifacts` and `missingDeps`. Follow **dependency order**: complete `proposal` → then `design` and `specs` in parallel if both ready → then `tasks` when its dependencies are `done`.

## 3. For each pending artefact

For each artefact that is `ready` (dependencies satisfied) but not yet created on disk:

```bash
openspec instructions <artifact-id> --change "<slug>" --json
```

Use the JSON `template`, `instruction`, and `outputPath`. Read completed dependency files listed in the instructions. Write the artefact file under `openspec/changes/<slug>/`.

Re-run `openspec status --change "<slug>" --json` after each artefact until `isComplete` is true (for schema `spec-driven`, all of `proposal`, `design`, `specs`, `tasks` are `done`).

## 4. READY TO APPLY

If `GAPS.md` exists, check pending FACT and proposed REQ rows against the actual specs. Hydrate missing requirements in `specs/**/spec.md` before marking READY. Verify HYDRATED claims against those files. A gap about reuse is hydrated by doing the missing search or declaration, as `docs/openspec/reuse.md` (or its copy under `~/.claude/`) says.

Update or create `openspec/changes/<slug>/READY-TO-APPLY.md` so it matches the project rubric (validate + status gates, verdict). Run:

```bash
openspec validate "<slug>"
```

Fix any validation errors before stopping.

## 5. Scope

Do **not** implement product application code unless `tasks.md` explicitly mixes hydration with implementation (default: **artefacts only**).

## 6. Where this command ends

It ends when `openspec status` shows `isComplete: true` and `READY-TO-APPLY.md` is updated. It implements nothing itself.

- If this session has to build the change (its order, its mission or a pipeline such as `/repasa-spec` says so), go on with `aplica-tarea` in the same turn. Do not ask.
- If only the preparation was asked for, stop and say that `/aplica-tarea <slug>` is the next step.
