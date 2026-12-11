# Proposal — project-override-layer

## Why

The toolkit is meant to be agnostic to any project: whatever has to change so that it fits one project that uses it
belongs to that project, as an override inside its own repository. An audit against that specification found three
things:

1. The public repository names no consumer project (the privacy check stays at zero), but **there was no place for a
   project to adapt the toolkit to itself**. The only way to treat one project differently was to name it in the
   machine's config: lists of excluded names, exempt paths, free projects, per-repository subprojects, store apps and
   routine profiles. The knowledge about a project lived away from the project, and a second machine had to repeat it.
2. The catalog still carried **one project's particulars** in a handful of commands and skills: a concrete stack and
   its test runners presented as the tools, fixed source and evidence paths, a workspace-scoped test command, a domain
   term.
3. Nothing checked either of the two, so both could come back.

## What Changes

- **A project override layer.** A project declares what it needs in `<project>/.claude/toolkit-override/<piece>.json`.
  Library `global/scripts/lib/project_override.py` reads it for the pieces; command `project-override` shows, checks,
  approves and revokes it. Keys are of three classes: `restrict` (less than the machine allows) and `declare` (the
  project describes itself) are in force as written; `grant` (more than the machine allows) is in force only while the
  machine's owner has approved that exact content, by SHA-256, in the machine's state. A file that is unknown, malformed
  or unapproved counts as absent.
- **Eleven pieces read it:** `agent-model-gate`, `mail-send-gate`, `cross-project-message-gate`, the supervision
  (deploy exclusion, subprojects), `ask-queue`, `cloud-tests` and the app-build policy, `fallback-mode`,
  `worktree-location`, `test-account`, `routines` and `stores`. The machine keys keep working, for the repositories
  the owner cannot write to; `project-override machine` lists the machine entries that select one project and the
  project file each belongs in.
- **The catalog is cleaned and reads the project's own override.** The commands and skills no longer name a stack, a
  runner, a path or a domain term of any project: they read `.claude/toolkit-override/openspec.md`
  (`.cursor/toolkit-override/openspec.md` in Cursor) and then the project's documentation, and stop or ask once when
  neither answers. A template ships in `docs/openspec/templates/TOOLKIT-OVERRIDE-template.md`.
- **A validator rule keeps it so.** `catalog-agnostic` in `scripts/validate-toolkit.py` fails on project particulars in
  the catalog and on citations of rules, skills or scripts the catalog does not ship. Its patterns and its declared
  exceptions are data in `scripts/agnostic-patterns.yaml`; the list of exceptions ships empty.
- **Documentation:** README section «Project override», rule `global/rules/override-de-proyecto.md`, the invariant in
  `CLAUDE.md`, and a synthetic `examples/project-override/`.

Nothing changes for a project without the folder: every piece then decides exactly as before.

## Capabilities

### New Capabilities

- `project-override`: the per-project layer, its classes, its approval and the pieces that read it.

### Modified Capabilities

- `override-layer`: the machine override no longer is the place for what is true of one project the owner can write to.
- `catalog-validation`: the new `catalog-agnostic` rule.

## Impact

- New: `global/scripts/lib/project_override.py`, `global/scripts/project-override`, `global/contracts/project-override.yaml`,
  `global/rules/override-de-proyecto.md`, `examples/project-override/`, `scripts/agnostic-patterns.yaml`,
  `docs/openspec/templates/TOOLKIT-OVERRIDE-template.md`, three test files under `scripts/toolkit/tests/pieces/`.
- Changed: the pieces listed above, `global/modules/core.yaml`, the catalog in `.claude/` and `.cursor/`,
  `docs/openspec/`, `scripts/validate-toolkit.py` and its tests, `README.md`, `CLAUDE.md`.
- Machine state: `~/.claude/state/project-override/approved.json` (created on the first approval).
- No migration is forced: a machine moves its own entries to each project when it chooses to.
