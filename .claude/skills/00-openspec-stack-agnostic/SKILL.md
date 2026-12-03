---
name: 00-openspec-stack-agnostic
description: "Keeps the OpenSpec toolkit stack-agnostic: base URL, auth helper, test, lint and build commands, E2E runner, evidence locations and every other project-specific value come from the consuming project (its toolkit override file, then its own docs), never from toolkit examples or another project. Use when a skill needs a runtime command, URL, path, runner or E2E auth in a consuming project, when a project must adapt the toolkit (toolkit override), or that project documents no local dev flow (nunca hardcodear host/puerto)."
---

# OpenSpec — stack-agnostic toolkit

This repository is a **portable OpenSpec + Claude Code toolkit**. It MUST NOT assume any language, framework, runner, container layout, repository layout or domain. Every skill states a **discipline** (what must be proven, in what order, with what evidence); the **concrete tool, path, command and URL** belong to the consuming project and are resolved from it.

## Resolution order (every skill, every project-specific value)

1. **The project's toolkit override** — an optional file the project keeps **in its own repository**: `.claude/toolkit-override/openspec.md`. See "Toolkit override" below.
2. **The project's own docs** — project `CLAUDE.md`, `README.md`, `Makefile`, `package.json` scripts, compose files and the like.
3. **Neither says it** — mark the row or step **BLOCKED (environment)** or ask once. Never invent the value, never fall back to an example from a toolkit skill, and never copy a value from another project.

## Toolkit override (`.claude/toolkit-override/openspec.md`)

When a project needs the toolkit to behave differently (its stack, its layout, its commands, its evidence folders), it writes that **inside its own repo**, in this one file. The toolkit never carries project values: not in a skill, not in a command, not in a rule, not in a doc. To change toolkit behaviour for one project, change the override; to change it for every project, change the toolkit.

- **Optional.** Without it, skills fall back to step 2 and then step 3 of the resolution order.
- **Owned by the project.** `/exporta-spec` does not write it, overwrite it or delete it. Copy the template `docs/openspec/templates/TOOLKIT-OVERRIDE-template.md` to `.claude/toolkit-override/openspec.md` and fill only what the project needs.
- **Headings a project may fill** (each optional; a skill reads only the ones it needs):

| Heading | What it holds |
|---------|---------------|
| `## Environment` | How to start the local stack, the container exec prefix, base URL, health check |
| `## Test commands` | One narrow command per layer: unit, integration, API/HTTP, lint/static analysis, build/cache, config sync |
| `## Browser and E2E` | The browser/E2E runner, its command, where its specs live, the auth helper (one attempt per user), the roles registry |
| `## Harness locations` | Where a harness's tests go per layer, how to run them, and any project test base classes or helpers to reuse |
| `## Evidence and reports` | Where verification matrices, QA reports and E2E evidence are written; report language and template; how and where reports are opened |
| `## Source layout` | Where application source lives (for refactor and apply scoping) and which framework conventions apply |
| `## High-risk domains` | Areas that justify the heaviest verification (authorization, money, regulatory, destructive actions) |
| `## Project rules` | Names of the project's own rules or docs the skills must honour (verification gate, reports policy, auth-failure policy, test-first policy) |
| `## Deploy` | The project's deploy command and its approval policy, for `/run-spec` |

A skill that needs a value says "resolved from the project override or docs"; it never repeats this table or names a tool as the only option. Example values written in a skill are marked as examples ("e.g. … depending on the project") and are never used when the project defines its own.

## Path vocabulary

| Concept | Generic rule |
|---------|----------------|
| OpenSpec artefacts | `openspec/changes/<slug>/` only during PROPOSE/HYDRATE/GAPS — no product implementation there |
| Application source | Any path **outside** `openspec/changes/<slug>/` that holds product code, config, assets, migrations — layout is the project's (override `## Source layout`) |
| Third-party / vendor | Dependency trees (e.g. `vendor/`, `node_modules/`) — out of scope unless spec says otherwise |
| Verification artefacts | `.claude/context/verification/` by default — never product code; a project may point elsewhere in `## Evidence and reports` |

## URL and auth

- Resolve base URL from the override (`## Environment`) or project docs (compose port mapping, `.env`, CI env, a documented smoke script) — **never hardcode** host/port from another project.
- Multi-role / E2E auth: use the project-documented helper (override `## Browser and E2E`) — one attempt per user per session; no retry loops on flood/lockout; on flood the rows are `BLOCKED (credentials)`.

## Tests and quality gates

Use the **narrowest** command the project defines (override `## Test commands`, else project docs). The kinds of need a skill may have:

| Need | Where the command comes from |
|------|------------------------------|
| Unit / integration | `## Test commands`, or the project's documented test entry point |
| Lint / static analysis | `## Test commands`, or the project's documented lint entry point |
| E2E / browser | `## Browser and E2E` |
| Cache / rebuild | The project's documented procedure, when DI/routing/assets changed |
| Config / schema sync | The project's documented migration or config-import step, only when the spec touches config |

Examples of such commands (`make test`, `npm test`, a language's own runner, a workspace filter) are illustrations of the *shape*; the project's file decides.

## Framework notes

Examples in skills may mention forms, services or routes of a framework **only as illustrations**. Apply the same verification discipline to the stack actually in the repo (REST handlers, CLI commands, background jobs, UI flows, etc.).

## Integration

- Export/propagate this toolkit with `/exporta-spec` — each consumer keeps its own overrides in its own repo (`.claude/toolkit-override/openspec.md`) and its own stack notes in its project docs.
- The project's own truth/verification gate, if it has one (named in the override under `## Project rules`), still applies on every verification this toolkit runs; the toolkit's matrices and reports extend it and never weaken it.
