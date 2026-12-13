---
name: exporta-spec
description: Updates the copy of the OpenSpec catalog (a Cursor command, skill or rule) that other projects keep in their own repository, without touching what each project adapted. Use on /exporta-spec, exporta spec, export bundle, propaga a los proyectos, exporta todos.
---

# Exporta spec — refresh the catalog copies of other projects

> **Command:** `.cursor/commands/exporta-spec.md`
> **Rule (L2):** `.cursor/rules/comando-exporta-spec.mdc`
> **Program:** `scripts/catalog_copies.py`, in the toolkit repository

A project may keep its own copy of the catalog: `.claude/` and `.cursor/` commands and skills, Cursor rules and
`docs/openspec/`. Cursor and cloud sessions read that copy, and it ages. The program compares each file with every
version the toolkit ever had at that path and updates only what the project never touched.

## Preconditions

- Run it from the top folder of the toolkit repository. If `scripts/catalog_copies.py` is not there, this is a project
  that only holds a copy: say so and stop, there is nothing to export from here.
- `git fetch origin` first. The source is the published commit (`--ref`, default `origin/main`), never the working tree:
  an unpublished change is not exported.

## Phase 1 — See what there is (writes nothing)

```bash
python3 -m scripts.catalog_copies list --projects-base <folder>
python3 -m scripts.catalog_copies plan --target <project> [--only <slug>]
```

`--projects-base` defaults to the folder that holds the toolkit. If the projects are not there, use the folder the
person names; never guess one.

| State | Meaning | What happens |
|-------|---------|--------------|
| `current` | same as the source | nothing |
| `outdated` | an earlier version of the toolkit | updated |
| `adapted` | the toolkit never had that content there | never touched, and its whole unit is `held` |
| `missing` | the project has no such file | written only when the project already has that skill; new ones with `--with-new` |
| `retired` | the toolkit no longer has it | reported, never deleted |

A unit is a skill folder with the command and the rule of its same name, in one tree. A unit with uncommitted changes is
`busy` and is left alone. `--history-ref <branch>` also accepts as earlier versions those of another branch of the
toolkit: use it when a copy was taken from a branch that was never merged.

## Phase 2 — Choose the projects

- The person says which projects to write in. `all` / `todos` means every project of `list` whose rules allow it.
- Read each project's own rules first. One that forbids publishing, or that belongs to a team, is left out and named.

## Phase 3 — Update

Work on a branch or worktree that starts from the published branch of the project, so that nobody's unsaved work is
mixed in:

```bash
python3 -m scripts.catalog_copies apply --target <worktree of the project> [--target …] [--only <slug>]
```

It writes files and nothing else: no `git add`, commit, branch or push. Then, in each project, read the diff, run the
checks its rules ask for and publish it as those rules say. Commit only when the person or the project's rules allow it.

Before the commit, look at how the project keeps its two trees, because the program treats each one on its own:

- **One tree is generated from the other** (a script or a check of the project says so): keep the new files of the
  source tree and of `docs/openspec/`, put the generated tree back as it was, and run the project's generator.
- **Both trees must be identical:** every pair that was identical has to stay so. Copy the new version to the other
  tree, or drop it where the other tree holds an adapted file.
- **The main folder has an unsaved version of the same file that the toolkit never had:** leave that file out of the
  commit. It is somebody's work in progress.

## Phase 4 — Report

In the chat, for every project: files written, units held (with the adapted files that hold them), units busy, and
whether the change is committed and published. Name the projects that were left out and why.

| Exit | Meaning | What to do |
|------|---------|------------|
| `0` | everything asked was done; held and busy units are listed | report them |
| `1` | a project was refused or a file could not be written | read the reason; the other projects were updated |
| `2` | wrong usage, or a ref that does not exist | fix the call |

## Forbidden

- Editing an adapted file by hand to make it match: if the project's version is better, bring it to the toolkit first.
- Writing in a project nobody named, or in its main folder while it has unsaved work in those files.
- Touching `.cursor/toolkit-override/`: it belongs to the project.
