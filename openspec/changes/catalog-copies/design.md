# Design: refreshing a project's copy of the catalog

## D1 — The source is a commit

The catalog is read from a commit of this repository (`--ref`, default `origin/main`, resolved once to an id), never
from the working tree, which may hold unfinished work. Files are read with git plumbing (`ls-tree`, `cat-file --batch`).

Catalog paths: `.claude/commands/`, `.claude/skills/`, `.claude/scripts/openspec-list.sh`, `.cursor/commands/`,
`.cursor/skills/`, `.cursor/rules/`, `.cursor/scripts/openspec-list.sh` and `docs/openspec/`.

## D2 — What a file of a copy is

The blob id of the project's file (computed as git does) is compared with the source and with every blob that path ever
had in the history reachable from the source commit (`git log --raw --no-abbrev --no-renames -m`):

| State | Meaning | Written |
|-------|---------|---------|
| `current` | same blob as the source | no |
| `outdated` | an earlier version of that same path | yes |
| `adapted` | content the toolkit never had at that path | never |
| `missing` | the project has no such file | only as D4 says |
| `retired` | a path the source no longer has, with content the toolkit once had | reported only |
| `unsafe` | a symlink anywhere in the path, not a regular file, or unreadable | never |

`--history-ref REF` (repeatable) adds the history of another branch of the toolkit: a copy may have been taken from a
branch that was never merged. It is the person who names it, because a branch may also hold versions newer than the source.

Content decides, not dates or registries: nothing has to be remembered between runs, and a doubt reads as `adapted`.

## D3 — Units are updated whole

A skill is a folder and a command often leans on the skill of its same name. The unit is, inside one tree (`.claude` or
`.cursor`), the command `S.md`, the folder `skills/S/` and the rule `S.mdc` with the same `S`. If one file of a unit is
`adapted` or `unsafe`, none of the unit is written and it is reported as `held` with the files that hold it: half of a
new version next to half of an adapted one is worse than an old one. Each file under `docs/openspec/` and
`scripts/openspec-list.sh` is a unit of its own, and so is a `README.md` directly under `skills/`.

## D4 — Missing files

A missing file is written when its unit is already in the project (the skill folder exists with at least one catalog
file): the new version needs it. A unit the project does not have at all is only counted; `--with-new` adds it, and only
in a tree where the project already has at least one catalog file. Not having a skill may be a choice.

## D5 — Where it may write

- `apply` needs at least one `--target DIR`; there is no way to write in every repository at once.
- The target must be the top folder of a git working tree that is not this repository (nor one of its worktrees), with
  no merge, rebase, cherry-pick or revert in progress. Otherwise it is refused and the others go on.
- A target whose `git status` fails is refused: not knowing is not the same as nothing pending.
- A file whose content changed between the decision and the write is left as it is and reported as an error.
- A unit with a file that has uncommitted changes, staged or not, is reported as `busy` and not written. An untracked or
  ignored copy is judged by its content alone.
- Every folder between the target and the file is checked without following links. The new content goes to a temporary
  file in the same folder and replaces the old one in one step, with the executable bit of the source.

## D6 — Commands and exit codes

- `list [--projects-base DIR] [--depth N]`: repositories under the base (default: the folder that holds the main checkout of
  this repository, depth 3) with more than three catalog files, one line each with its counts. Linked worktrees and nested `worktrees`
  folders are skipped.
- `plan --target DIR...`: what `apply` would do, unit by unit, without writing.
- `apply --target DIR... [--only SLUG]... [--with-new]`: writes, then reads back each file and compares its blob.
- `--json`, `--ref REF` and `--history-ref REF` in the three.
- Exit 0 when everything asked was done (held and busy units are not errors: they are listed); 1 when a target was
  refused or a file could not be written or read back; 2 for wrong usage.

## D7 — Rejected

- **Overwriting every difference, as the old script did.** It loses what a project adapted.
- **Three-way merges of adapted files.** Instructions merged by a machine read as if somebody had meant them.
- **A registry of what was exported.** The history already knows, and a registry can be wrong.
- **Committing in each repository.** Their rules on branches and publishing differ.
