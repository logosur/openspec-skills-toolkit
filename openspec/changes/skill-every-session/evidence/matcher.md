# Task 1 — does the matcher of D1 reach the hook

> 2026-12-30, Claude Code CLI 2.1.358, headless run in a throwaway folder with two `PreToolUse` entries passed with
> `--settings`: one with `matcher: "*"`, one with the look-ahead matcher of the change. Each logged the tool name only.

## Observed (FACT)

| Tool called | `*` entry | Look-ahead entry |
|-------------|-----------|------------------|
| `Read` | fired | did not fire |
| `Glob` | fired | did not fire |
| `Bash` | fired | fired |
| `Write` | fired | fired |

So the CLI takes a negative look-ahead as a matcher: F5 holds there. The matcher is the look-ahead one, not «every tool».

## Not observed

- A session of the desktop app: the app was not driven. It runs the same engine (INFERENCE).
- A connector tool and `Skill` with this matcher: none was called in the probe. That they match is checked against the
  regular expression in the tests, not in a live run.
- Which tools of the app run no hook at all (a limit the design already declares).

## How to check it in the app

In a supervised project, a session without the skill that clicks in a browser is denied, and `hook.log` of the supervisor
folder has a `child-skills deny` line with that tool name.
