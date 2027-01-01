---
name: openspec-propose
description: "Create a proposal and artifacts. Use when asked to propose a new OpenSpec change."
license: MIT
compatibility: Requires openspec CLI.
metadata:
  author: openspec
  version: "1.0"
  generatedBy: "1.3.1"
---

Propose a new change - create the change and generate all artifacts in one step.

I'll create a change with artifacts:
- proposal.md (what & why)
- design.md (how)
- tasks.md (implementation steps)

This is not the flow of a feature and does not leave a change ready to apply: it writes no `VERIFY.md`, no gap review and no `READY-TO-APPLY.md`. A feature, also one told only in words, goes through `prepara-tarea`, `repasa-spec` and `run-spec`, in that order; a change created here enters the same way, with `prepara-tarea` completing what is missing.

---

**Input**: The user's request should include a change name (kebab-case) OR a description of what they want to build.

**Steps**

1. **Work out what to build**

   Take it from the input. With none, take it from this conversation or the brief, and say what you understood in one line. If nothing anywhere says what to build, report that and stop: there is no change to propose and nothing to ask in a dialog.

   From the description, derive a kebab-case name (e.g., "add user authentication" → `add-user-auth`).

   **IMPORTANT**: Do NOT invent a feature nobody asked for.

2. **Create the change directory**
   ```bash
   openspec new change "<name>"
   ```
   This creates a scaffolded change at `openspec/changes/<name>/` with `.openspec.yaml`.

3. **Get the artifact build order**
   ```bash
   openspec status --change "<name>" --json
   ```
   Parse the JSON to get:
   - `applyRequires`: array of artifact IDs needed before implementation (e.g., `["tasks"]`)
   - `artifacts`: list of all artifacts with their status and dependencies

4. **Create artifacts in sequence until apply-ready**

   Use the **TodoWrite tool** to track progress through the artifacts.

   Loop through artifacts in dependency order (artifacts with no pending dependencies first):

   a. **For each artifact that is `ready` (dependencies satisfied)**:
      - Get instructions:
        ```bash
        openspec instructions <artifact-id> --change "<name>" --json
        ```
      - The instructions JSON includes:
        - `context`: Project background (constraints for you - do NOT include in output)
        - `rules`: Artifact-specific rules (constraints for you - do NOT include in output)
        - `template`: The structure to use for your output file
        - `instruction`: Schema-specific guidance for this artifact type
        - `outputPath`: Where to write the artifact
        - `dependencies`: Completed artifacts to read for context
      - Read any completed dependency files for context
      - Create the artifact file using `template` as the structure
      - Apply `context` and `rules` as constraints - but do NOT copy them into the file
      - Show brief progress: "Created <artifact-id>"

   b. **Continue until all `applyRequires` artifacts are complete**
      - After creating each artifact, re-run `openspec status --change "<name>" --json`
      - Check if every artifact ID in `applyRequires` has `status: "done"` in the artifacts array
      - Stop when all `applyRequires` artifacts are done

   c. **If the context is unclear**:
      - Settle it with the rules and documents of the project; if they say nothing, take the reversible option you would recommend
      - Write it in `design.md` as a decision: what, why and how it is undone
      - A legal, tax, identity or contact datum that is missing stays as a visible gap; never invent it
      - Then continue with creation

5. **Show final status**
   ```bash
   openspec status --change "<name>"
   ```

**Output**

After completing all artifacts, summarize:
- Change name and location
- List of artifacts created with brief descriptions
- What's ready: "All artifacts created. Not reviewed yet."
- Prompt: "A feature continues with `/prepara-tarea <name>`; anything else, with `/opsx:apply` when you want it implemented."

**Artifact Creation Guidelines**

- Follow the `instruction` field from `openspec instructions` for each artifact type
- The schema defines what each artifact should contain - follow it
- Read dependency artifacts for context before creating new ones
- Use `template` as the structure for your output file - fill in its sections
- **IMPORTANT**: `context` and `rules` are constraints for YOU, not content for the file
  - Do NOT copy `<context>`, `<rules>`, `<project_context>` blocks into the artifact
  - These guide what you write, but should never appear in the output

**Guardrails**
- Before the design, classify the pieces of the request and search for the common ones as `docs/openspec/reuse.md` (or its copy under `~/.claude/`) says, without being asked
- Create ALL artifacts needed for implementation (as defined by schema's `apply.requires`)
- Always read dependency artifacts before creating a new one
- Do not ask the user to settle a doubt: decide, record it in `design.md` and keep going
- If a change with that name already exists and is about the same thing, continue it; if it is about something else, use another name. Say which
- Verify each artifact file exists after writing before proceeding to next
