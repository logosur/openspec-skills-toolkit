# Toolkit override — <project name>

> Copy this file into **your own repository** as `.claude/toolkit-override/openspec.md` (Claude Code) and/or `.cursor/toolkit-override/openspec.md` (Cursor), then fill only the headings your project needs. Delete the rest.
> The toolkit never writes project values into itself and `/exporta-spec` never writes, overwrites or deletes this file. How skills resolve values (override first, then the project docs, else BLOCKED or ask once) is defined in `00-openspec-stack-agnostic`.
> Replace every `<…>` placeholder with the project's own value. Leave a heading out when the project has nothing to say there; a skill then falls back to the project docs.

## Environment

- Start the local stack: `<command>`
- Container exec prefix (when commands run in a container): `<prefix>`
- Base URL: `<where it comes from, e.g. a file or env var of this repo>`
- Health check: `<command or URL>`

## Test commands

| Layer | Narrow command | Whole-suite command |
|-------|----------------|---------------------|
| Unit | `<command>` | `<command>` |
| Integration | `<command>` | `<command>` |
| API / HTTP | `<command>` | `<command>` |
| Lint / static analysis | `<command>` | `<command>` |
| Build / cache | `<command>` | — |
| Config / schema sync | `<command>` | — |

## Browser and E2E

- Runner: `<tool>` — run command: `<command>`
- Where specs live: `<directory>`
- Auth helper (one attempt per user per session): `<how a test logs in>`
- Roles registry: `<file or doc listing roles and their surfaces>`

## Harness locations

- Harness tests per layer: `<layer>: <directory and file naming>`
- Runner command per layer: `<layer>: <command>`
- Project test base classes or helpers a harness must reuse: `<list>`

## Evidence and reports

- Verification matrices and harness artefacts: `<directory>` (toolkit default: `<tree>/context/verification/`)
- QA reports and their captures: `<directory>`
- E2E evidence: `<directory>`
- Report language: `<language>` — report template: `<file or none>`
- How reports are opened for a human: `<command>`

## Source layout

- Application source roots: `<directories>`
- Framework conventions that apply to refactors: `<list or link to project docs>`

## High-risk domains

Areas where verification must be heaviest (used by `/harness-spec` to decide proportionality):

- `<area, e.g. authorization, money, regulatory flow, destructive action>`

## Project rules

Rules or docs of this project the skills must honour. Name them by path; the toolkit does not ship them.

- Verification gate: `<path or none>`
- Reports policy: `<path or none>`
- Auth-failure policy: `<path or none>`
- Test-first policy: `<path or none>`
- Project-specific constraints a harness must also check: `<path or none>`

## Deploy

- Deploy command: `<command>` — approval policy: `<who approves, in what form>`
