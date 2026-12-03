# Toolkit override — demo-shop

> A synthetic example of `.claude/toolkit-override/openspec.md`: every value is made up. The headings come from
> `docs/openspec/templates/TOOLKIT-OVERRIDE-template.md`; a project keeps only the ones it needs.

## Environment

- Start the local stack: `make up`
- Base URL: the `APP_URL` variable of `.env.example`
- Health check: `make health`

## Test commands

| Layer | Narrow command | Whole-suite command |
|-------|----------------|---------------------|
| Unit | `make test-unit FILE=<file>` | `make test-unit` |
| Lint / static analysis | `make lint FILE=<file>` | `make lint` |

## Browser and E2E

- Runner: the project's browser runner — run command: `make e2e SPEC=<file>`
- Where specs live: `tests/e2e/`
- Auth helper (one attempt per user per session): `tests/e2e/support/login`

## Evidence and reports

- QA reports and their captures: `reports/qa/`
- Report language: English

## High-risk domains

- checkout and refunds
- role changes
