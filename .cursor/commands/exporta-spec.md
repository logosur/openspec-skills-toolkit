---
name: /exporta-spec
id: exporta-spec
category: Tooling
description: "Update the copy of the OpenSpec catalog that other projects keep in their own repository"
---

# Exportar spec: poner al día las copias del catálogo

On **`/exporta-spec`**, **`exporta spec`**, **`exporta el comando`**, **`export bundle`**, **`exporta todos`** or
**`propaga a los proyectos`**, update the catalog copy that other projects keep, without touching what each one adapted.

## Mandatory (this turn)

1. Read **`.cursor/skills/exporta-spec/SKILL.md`** before executing.
2. Run `list` or `plan` (they write nothing) and only then `apply`, with each project named in `--target`.
3. Report project by project: written, held, busy, published or not.

## What the person indicates

| Input | Meaning |
|-------|---------|
| `/exporta-spec` | `list`: which projects have a copy and how old it is |
| `/exporta-spec <slug> [project…]` | only that command or skill (`--only <slug>`) |
| `/exporta-spec all [project…]` | the whole catalog |

With no project named, show `list` and say which ones would be updated; `all` / `todos` includes every project whose own
rules allow it.

## Commands

```bash
git fetch origin
python3 -m scripts.catalog_copies list
python3 -m scripts.catalog_copies plan --target <project>
python3 -m scripts.catalog_copies apply --target <worktree of the project>
```

They run from the toolkit repository. In a project that only has a copy there is nothing to export: say so and stop.

## Prohibited

- Overwriting what a project adapted, or deleting anything in it.
- Committing or pushing in a project beyond what its own rules or the person allow.
- Exporting changes of the toolkit that are not published.

Full detail: `.cursor/skills/exporta-spec/SKILL.md`.
