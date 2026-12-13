# Proposal — catalog-copies

> **Status:** specified.

## Why

The owner asked whether every fix of the toolkit had reached every project that uses it. The global install answers for
Claude Code on this machine: every project reads `~/.claude`. But some repositories also keep their own copy of the
catalog (commands, skills, Cursor rules and `docs/openspec/`), which is what Cursor and cloud sessions read, and those
copies age silently.

`/exporta-spec` was the way to refresh them. It calls a shell script that lives in another repository; on a machine
without that clone it can only stop. When it does run, it overwrites any file that differs from the bundle, so it
cannot tell an old copy from one the project adapted on purpose.

Measured on one machine: in about twenty repositories with a copy, between a third and a half of the files are an
earlier version of the toolkit, untouched since they were copied, and a smaller part was adapted by the project.

## What changes

- A command of this repository, `python3 -m scripts.catalog_copies`, that lists the copies, says what each file is
  (current, outdated, adapted, missing, retired) by comparing it with the toolkit's own history, and updates only what
  the project never touched.
- `/exporta-spec` uses it instead of the script of the other repository.

## What does not change

- The global install, its modules and its configuration.
- No project is named in this repository. A repository is written only when its path is given on the command line.
- The command never commits, stages, switches branches or pushes: publishing in each repository follows that
  repository's own rules.
