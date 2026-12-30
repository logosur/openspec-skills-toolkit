# Tasks — supervision-inventory

Each one ends with its own check. The numbers of the last column are those of `VERIFY.md`.

- [x] 1. Proposal, specification, design, verification plan and independent gap analysis.

## Failing tests

- [ ] 2.1 One planted thing for each source; the traps of design D2 (V-01 to V-05)
- [ ] 2.2 Rules: owner, limits, waits, products, tries, ladder, outage (V-06 to V-16)
- [ ] 2.3 Pass and memory: isolation, ended rows, repeats, trial, retirement (V-17 to V-24)
- [ ] 2.4 Wiring: watcher, end of the turn, waking task, lock, command (V-25 to V-30)

## Step 1: the list, in shadow

- [ ] 3.1 `sources/__init__.py`, `run.py` with one source, isolation of each row
- [ ] 3.2 The other sources, one at a time, each until its tests pass
- [ ] 3.3 `rules.py`: owner, deadline, alarm
- [ ] 3.4 `memory.py`: first sight, activity, tries, ended rows
- [ ] 3.5 `output.py` and the command; the call from the timer

## Step 2: one signal that climbs

- [ ] 4.1 `rules.py`: parties and steps; the notice of the owner and its acknowledgement
- [ ] 4.2 The calls from the watcher, the end of the turn and the waking task; triage and its cap
- [ ] 4.3 `lock.py`: the watcher writes its own time (design D6)
- [ ] 4.4 `--hung --json` (design D10)
- [ ] 4.5 Configuration, signal and deadline tables of the skill, behaviour contracts

## Closing

- [ ] 5.1 `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check`, focused tests
- [ ] 5.2 One pass over a real machine, read only, with a temporary state folder: time, rows, every alarm explained (V-31)
- [ ] 5.3 Full suite in the cloud. Owner: the supervisor
- [ ] 5.4 [prod-verify] The trial, with its date. Owner: the supervisor of this project; judged by somebody who is not the author
  (V-32, V-33)
- [ ] 5.5 [prod-verify] `on`, and each old signal retired on its date (design D11). Owner: the supervisor of this project
