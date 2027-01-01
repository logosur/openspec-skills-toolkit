---
name: /ejecuta-tests-reporte
id: ejecuta-tests-reporte
category: Workflow
description: "Run project tests relevant to an OpenSpec change and report failures honestly"
---

# Ejecuta tests reporte (OpenSpec)

You are running **ejecuta-tests-reporte**: test pass with honest reporting for `openspec/changes/<slug>/`.

Read `.cursor/rules/00-openspec-stack-agnostic.mdc` and the target project's override (`.cursor/toolkit-override/openspec.md`, `## Test commands`) for test commands.

## 1. Resolve `<slug>`

On the **first line**, parse the slug as the **first token after** `ejecuta-tests-reporte` (optional leading `/`), separated by **whitespace only** — do **not** require a colon. Example: `/ejecuta-tests-reporte task-commands`. If missing, use the change this conversation works on or, with none, the unfinished one worked on most recently (`openspec list --json`); say which and go on. With none at all, stop and say so.

## 2. Derive scope

Read `openspec/changes/<slug>/tasks.md` and `openspec/changes/<slug>/specs/**/*.md`. Identify packages, modules, or test paths referenced. Prefer the **narrowest** project test command that still covers the change.

## 3. Execute

Run tests via the **project-documented** command (override `## Test commands` of `.cursor/toolkit-override/openspec.md`, else the project's Makefile, package scripts, container exec, etc.) — not a stack assumed by this toolkit. If neither defines one, say so (UNKNOWN / BLOCKED) instead of guessing.

Shape of the command (use only what the target project defines):

```bash
<project test command> <filter for the relevant test file, class or package>
```

## 4. Report

- Exit code and exact command(s).
- On failure: failing suite names, first actionable stack traces or assertion messages, and suggested next steps.
- Do **not** relax assertions or skip tests to obtain green.

## 5. If scope is unclear

State **UNKNOWN**, list assumptions, and propose the smallest extra command to gain signal (e.g. one package's unit suite).
