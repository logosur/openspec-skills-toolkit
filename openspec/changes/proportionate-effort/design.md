# Design — proportionate-effort

## D1. The budget

Kept in the record of the mission as `budget`: `{size, damage, check, minutes, tokens, since, from, exits: []}`. `from` is
`default`, `learned` or who set it and why.

- **Size:** `--size`, or by kind: `answer` → `answer`, `support` → `small`, `feature` → `normal`.
- **Damage:** `--damage high` for data, security, shared code or anything that cannot be undone; otherwise `low`.
- **Level:** `touched` by default; `full` with damage `high`, or with `--check full --why`. With `touched`, a complete suite may
  still run once at the end, if the project asks for it, without the delivery waiting for it.

Starting values, in `supervision.json` under `effort`, changed by a project as any other key:

| Class | Minutes | Million tokens, rereads included |
|---|---|---|
| `answer` | 15 | 10 |
| `small` | 45 | 40 |
| `normal` | 180 | 150 |
| `large` | 480 | 400 |
| `helper` | 30 | 10 |
| root, each hour | | 20 |

Also `check_min` (`touched` 10, `full` 45), `wait_asks` 2, `review_rounds` 1, `serial_files` 5, `standing_cores` 0.05 for each watcher.
The values of `helper` come from about a thousand real helpers of one week: three in four took under 32 minutes and 10 million
tokens. Those of missions are a judgement, because few have ended; R8 corrects them.

## D2. What is measured, and where it is already

| Spending | Read from |
|---|---|
| Minutes of a mission | `mission_clock.clock`: worked, lost, cloud and local queue; the rest does not count (R2) |
| Tokens, helpers, questions about a wait, `Budget:` and `Review:` lines | the transcripts that `mission_clock._paths` lists, by offset, as `_records` does |
| Product of a mission | `mission_progress`: its progress and when |
| Helpers and checks | the tasks that `reviews.due_now` already has (age, mode, usual length, command) |
| The root | its own transcript; its product is the history of the missions in that hour |
| Standing watchers | CPU and age of the `supervisor-lock wait` processes in the process table already read |

Two questions about the same wait are the same run or job id with no other work between them. The watcher looks every 5 minutes
inside its present look and writes `<supervisor home>/effort/<key>.json`; the end of a turn reads only that file.

The line of standing watchers goes to each root about its own. With `effort.standing_to` (a folder, in the machine's private
override) it goes only to the root of that project, about all of them.

## D3. Who hears it and who decides

| Spends | Auditor | Hears it in |
|---|---|---|
| Mission | root, or the carrier of the mission it hangs from | `BUDGET`, in its `wait` |
| Helper or check of a mission | its carrier; the root from twice the budget | the review notice of its session; then `BUDGET` |
| Brief of the root | the carrier, as its first step | the record of the mission |
| Root | a subagent that is not its thread | `BUDGET root` |

The developer sees spent and budget of each mission in the periodic report that exists (`mission_clock.report_lines`). If the root does
nothing for three rounds, the notice that already exists for any line of its own tells him.

## D4. The command

```text
mission budget <id>|root [--task <id>]
   --decide cut|replace|enough|justified
   --needed yes|no  --elsewhere no|<where>  --cheaper no|<how>  --if-stopped "<what is lost>"
   [--datum commit:|file:|cloud:|job:<ref>]  [--drops "<what>" --minutes N]  [--noted "<what is left>"]
mission budget <id> --lower [--minutes N] [--check touched] --why "…"      (only its carrier)
mission budget <id>                                                         (shows it)
```

- `replace` is `mission step <id> replace` without the wait for an order; `enough` is `mission done` with its notes. Neither copies
  their checks. After `cut` or `replace` the budget starts again with the minutes given, at most the first ones.
- Who calls is what the hook saw (`signing`), as in `mission sign`.
- A decision about a task is kept in the mission. Stopping the task is done by the auditor, with today's safeguards: nothing in the
  middle of a merge or a deployment.

## D5. Places in the code

| File | Change |
|---|---|
| `effort.py` (new, about 300 lines) | budgets, learning, measuring, findings |
| `effort_cmd.py` (new, about 150) | the command |
| `mission_watch.py` | `findings` adds those of `effort`: measured with `clocks`, stored without it |
| `mission_cmd.py` | the options of `open`, the verb `budget`, `replace` when over, `--process` and `--his-words` (R9), the row of R8 in `done` |
| `reviews.py` | `due_now` joins the text of `effort` about its tasks |
| `mission_clock.py` | spent and budget in `report_lines` |
| `signing.py` | the verb `budget` and the subject `root` |
| `mission_cmd.py` (`show`) | the budget and what was spent, so a carrier sees it even if its brief lacks the line |
| `supervision.json`, `settings.py` | the block `effort` |

`bounded/` and `watch.py` are not touched: their limits for what hangs stay as they are, and `watch.py` already prints any finding.

## D6. Text of the skill

The installed text is 136 characters from its limit, so what goes in replaces what is there.

- `tareas-en-segundo-plano.md`, «Lo que tarda se justifica o se corta»: rewritten as the page of the budget (the four questions, the
  four exits, what is enough, what is never cut). It says today, in other words, what the paragraph «Lo que tarda da cuenta
  de sí» of the same file says.
- `SKILL.md`, the core page that stays after a compaction: one line under its first section (effort matches the goal; the root
  audits missions, a carrier its helpers and checks, a subagent the root; the page is `tareas-en-segundo-plano.md`).
- `raiz.md`: the row `BUDGET`, and size and damage in «Abrir un cometido». `cometido.md`: the first step is the critique of the brief;
  helpers and reviews carry `Budget:` and `Review:`; what is left goes to a note; tests are split before they are launched.
- `vigilancia.md`: one signal row. `cambios.md`: one entry of two steps, in place of entries that nobody has pending.
- A machine with its own overlay of these pages changes them in the same installation, once.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Classes, values, questions, exits, what is never cut | domain | — | own |
| Clock of a mission and its waits | common | this repository: `mission_clock.py` | reused |
| Reading transcripts by offset | common | this repository: `mission_clock._records`, `transcripts.py` | reused; tokens are added in the new module |
| Usual length of a check | common | this repository: `bounded/goals.py`, `mission_clock._usual` | reused |
| Telling once and holding a turn | common | this repository: `mission_watch.py` (`news`, `mark`, `stop_block`) | reused |
| Who runs a command | common | this repository: `signing.py` | reused, one verb more |
| Words typed by the developer | common | this repository: `mission_cmd._typed_by_him` | reused |
| Median | common | Python, `statistics` | used |

Nothing comes from another repository.

## Decisions

- **Two levels of check, not a scale.** The cases only need to tell what was touched from everything.
- **Product delays the exit, it does not remove it.** Without that, C6 breaks; without an end, perfectionism with commits never ends.
- **The level is checked at the start, by the usual length.** Waiting for the budget to run out would have saved 19 minutes of C1; this
  saves 28.
- **A large piece that still has product past two budgets is cut in batches**, not stopped: `cut` says what goes to another mission.
