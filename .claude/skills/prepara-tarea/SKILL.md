---
name: prepara-tarea
description: "Prepare an OpenSpec change through VERIFY only."
disable-model-invocation: true
---

# Prepare one change

Parse the first whitespace-delimited token after the command as a kebab-case slug. Use the following lines as the request, or the remaining inline text if there are no following lines. If the slug is missing or not kebab-case, derive one from the request and say which. With no request either, stop and say what is missing.

Read `docs/openspec/prompts/master-openspec-prompt.md` from `## Prompt` through `## Mandatory closing (after VERIFY)` once. Resolve missing toolkit files under `~/.claude/` (installed skills are flat). Substitute the slug and request in place, without echoing the prompt. Explore → propose → hydrate → verify. Before the design, classify the pieces of the request and search for the common ones as `docs/openspec/reuse.md` (or its copy under `~/.claude/`) says, without being asked. Edit only Markdown under `openspec/changes/<slug>/`. No product edits, implementation instructions or product task checkoffs.

Write `VERIFY.md` in that folder: each requirement with the proof it needs and its state, `pending` until the proof exists. Without it the change is not prepared.

Report evidence, unknowns and readiness. End with these lines, substituting the real slug:

Do not implement yet.

No implementes todavía.

**Stop.** Run **`/aplica-tarea <slug>`** in a **new** message when you want implementation.
