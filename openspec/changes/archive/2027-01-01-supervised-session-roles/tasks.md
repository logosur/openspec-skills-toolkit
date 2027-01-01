# Tasks — supervised-session-roles

`S` is `global/scripts/lib/supervisor/`. `T` is `scripts/toolkit/tests/pieces/`. Each task writes its failing test first
and is ticked when its check passes. One owner at a time per file; groups in order, except where it says otherwise.
`[opus]` marks a task whose difficulty is concurrency, security or a parser; the rest are for Sonnet.
Checks written `Class` run as `python3 -m unittest scripts.toolkit.tests.pieces.<file>.<Class>`.

## 0. Probes (no code)

- [x] 0.1 With a throwaway hook, see whether `systemMessage` of a Stop hook appears in the desktop app and in the CLI
  (F16). Check: result written in F16, and D9 keeps or changes the channel.
- [x] 0.2 Read, from app records and transcripts, what a handed-off session and one seen after an account switch keep:
  app id, `spawnedFrom`, `forkedFromSessionId`, CLI id (F17, F18). Check: both rows become FACT or D4 and D11 change.
- [x] 0.3 The payload of UserPromptSubmit for the first message of a started session: whether `prompt` is the brief as
  written. Check: one scrubbed fixture under `scripts/toolkit/tests/fixtures/session-roles/`.

## 1. Steps on disk (SR10, SR12) — file `S/work_steps.py`, test `T/test_work_steps.py`

- [x] 1.1 Find the change: folder, archive, open tasks, list of new changes of a linked worktree against the merge base.
  Nearest tree above the file, every integration branch. Check: `FindChangeTest`, with a real git repository and
  worktree, `develop` ahead of `main`, a nested tree, no change at all, and one without `openspec/`.
- [x] 1.2 `VERIFY.md` with text under headings; proposal, tasks and spec present. Check: `PreparaTest`, with the empty
  case.
- [x] 1.3 First verdict of `READY-TO-APPLY.md`, English and Spanish, and the canonical line of `GAPS.md`. Check:
  `RepasaTest`: title only, «NEEDS HYDRATION», «NOT READY», ready, applied, no verdict, new change without `GAPS.md`,
  old change without it.
- [x] 1.4 Verdict of `RUN-LOOP.md`. Check: `RunTest`: the raw template, running, blocked, ready
  to deploy, deployed.

## 2. The record and who may change it (SR1, SR8, SR9, SR22) — file `S/work_role.py`, test `T/test_work_role.py`

- [x] 2.1 [opus] Store: key by app id with fallback and move, file lock, atomic replace, unreadable as none, pruning.
  Check: `StoreTest`, with twenty parallel writers that lose no field and a session that changes its CLI id.
- [x] 2.2 `work_session(session, path)` of D2; `judge` stays as it is. Check: `WhoTest` (SR24 cases, a lock of 30 hours,
  a supervisor's child in an unsupervised folder) and `test_supervised_skills_gate` unchanged and green.
- [x] 2.3 [opus] Transitions of D7: self, brief, supervisor, developer, signal, release and new signal after it. With
  the finished feature of SR21 and the support given by a feature session. Check: `TransitionTest`, one case per cell of
  the table of D7 and per scenario of SR8, SR9 and SR21.
- [x] 2.4 `supervisor-lock role` in `S/cli.py`: show, `feature`, `support`, `--slug`, `--session`, `--why`, `--order`.
  Check: `RoleCommandTest`, with exit codes and the refusal texts.

## 3. Changes made by a shell command (SR4, SR5) — file `S/shell_writes.py`, test `T/test_shell_writes.py`

- [x] 3.1 [opus] Tokenizer that keeps redirections, with quotes, comments, heredocs and substitutions. Check:
  `RedirectionTest`.
- [x] 3.2 [opus] Commands of D6 with their targets, following `cd`, assignments, wrappers and nested shells. Check:
  `CommandTest`, one case per command and per way of nesting.
- [x] 3.3 `git commit`: staged files, `-a` and path arguments, with `-C`, `--amend` and
  `MERGE_HEAD`. Check: `CommitTest` in a real repository.
- [x] 3.4 At least sixty reading, testing and scratch commands that must give no path. Check: `ReadOnlyTest`; any path
  is a failure.

## 4. Signals (SR3, SR6, SR7) — `S/work_role.py`

- [x] 4.1 Product file: checkout of the file, ignored, free paths, `openspec/changes/`. Check: `ProductFileTest`, with a
  worktree, a symbolic link, a file that does not exist yet and one outside.
- [x] 4.2 Branch signal and new-change signal, with `created_changes` in the main checkout. Check: `SignalTest`, one
  case per scenario of SR6 and SR7.

## 5. The gate (SR2, SR11, SR13, SR24, SR25) — `S/work_gate.py`, `global/hooks/supervised-skills-gate`

- [x] 5.1 Verdict for the file tools: no role, support, feature without and with steps. Check: `GateFileTest`,
  acceptance scenarios 1, 2 and 3.
- [x] 5.2 Verdict for the shell tools and commits; writes to the record folder; `acquire` and `reclaim` from a feature
  session. Check: `GateShellTest`.
- [x] 5.3 [opus] Subagents: judged with the role of their session, their own text, `role` denied to them. Check:
  `GateSubagentTest`, with a subagent of the supervisor and of a support session.
- [x] 5.4 Denial texts: two roles, doubt, command; change, missing step, next command, skill file to read and
  follow. Check: `GateTextTest`; no text over 900 characters.
- [x] 5.5 [opus] The hook calls both controls, each in its own `try`; off by config; unapproved override ignored. Check:
  `GateFailOpenTest`, `GateConfigTest`, and the matcher test unchanged.
- [x] 5.6 Early exit and time. Check: `GateCostTest`: a reading command imports no supervision module beyond the light
  ones; 95th percentile of 200 judged calls written in `VERIFY.md` against the 100 ms of D15.

## 6. Messages, briefs and the end of the turn (SR14, SR15, SR18 to SR22) — `S/work_gate.py`, `S/hook.py`

- [x] 6.1 Marker of the first message and of later ones, by sender. Check: `MarkerTest`, with the fixture of 0.3.
- [x] 6.2 Briefs without marker denied in start_session and hand_off_to_session. Check: `BriefTest`: helper title, no
  text, unsupervised target, supervisor as caller, text that opens a supervisor.
- [x] 6.3 New order leaves support to be confirmed; automatic notices do not. Check: `OrderTest`, one case per kind of
  notice of D12, a supervisor's message without marker, and a message that only says to go on.
- [x] 6.4 Compaction, resume, new CLI id and `/clear`; what the context says after each. Check: `SurvivalTest`,
  acceptance scenario 5.
- [x] 6.5 [opus] Snapshot of linked worktrees and comparison at Stop, one block per set of files, one JSON with the
  other reasons, nothing for what comes from an integration branch. Check: `StopTest`, every scenario of SR14, and the
  existing Stop tests green.
- [x] 6.6 Line of missing steps at the end of the turn, by the channel of 0.1, also after a hold. Check:
  `StopLineTest`.

## 7. Listing and skills that cannot be loaded (SR16, SR17, SR23) — `S/census.py`, `S/closable.py`, `S/child_skills.py`

- [x] 7.1 `supervisor-lock steps`, with `--session`, `--json`, evidence, «started here» and exit code. Check:
  `StepsCommandTest`.
- [x] 7.2 Column in `sessions`, line in `closable`. Check: `ListingTest`; `CensusTest` unchanged and green.
- [x] 7.3 `_loadable` with commands and project folders, and its reason. Check: `LoadableTest`, acceptance scenario 6;
  `RequiredSkillsTest` unchanged and green.
- [x] 7.4 Warning at the start of the session and on stderr of `sessions`. Check: `UnloadableWarningTest`.

## 8. Configuration, texts and contracts (SR25, SR26) — can start after 5

- [x] 8.1 Keys of D14 in `global/config/supervision.json`, `S/settings.py`, `global/modules/supervision.yaml`, and the
  two *grant* keys in `global/scripts/lib/project_override.py`. Check: `project-override keys` lists them; installer
  tests green.
- [x] 8.2 [opus] `reference/sesion-supervisada.md`: both roles, how to choose and declare, the three steps, what stays
  with the supervisor. `f1-f4.md` and `arranque.md` where they give briefs, `f6-f9.md` (brief with the marker, `steps`
  before integrating), `f4b-cierre-de-sesiones.md` (`steps` before archiving), `vigilancia.md` (what the column asks of
  the supervisor), `piezas-opcionales.md`. Check: `RoleTextTest` finds command, marker and steps in each; `skill-lint`
  green.
- [x] 8.3 Entry in `reference/cambios.md` for a supervisor that reloads: list its sessions, give each one its role.
  Check: `RoleTextTest`.
- [x] 8.4 `multiagente` and `openspec-propose` in `.claude/` and `.cursor/`. Check: `python3
  scripts/validate-toolkit.py` and its tests.
- [x] 8.5 [opus] SR27, before the control is turned on anywhere: prepara-tarea and its master prompt write `VERIFY.md`,
  repasa-spec writes it when missing, run-spec P1 skips only with it. Skills, commands and rules of both trees. Check:
  `FlowTextTest` in `T/test_supervised_roles_texts.py`; `python3 scripts/validate-toolkit.py`.
- [x] 8.6 `scripts/toolkit/behaviors/supervised-roles.yaml`, one behaviour per requirement with its tests, and probes in
  `global/contracts/supervised-skills-gate.yaml`; reword `SK-EXEMPT` to «never held for skills», which is what its tests
  prove. Check: `python3 -m scripts.toolkit.behavior_check check --base
  origin/main` and the probes in an isolated installation; its `run` goes with the cloud suite of 9.1.
- [x] 8.7 The six acceptance scenarios as one end-to-end test with the real hook and command. Check:
  `T/test_supervised_roles_e2e.py`.

## 9. Delivery — outside the implementation session where it says so

- [x] 9.1 [opus] Independent review of the code, with attempts to pass the control (shell forms, identity, override,
  subagents). Check: each finding fixed with a test, or listed in `design.md` as a limit. Then the complete suite green
  in the cloud for the commit to integrate.
- [x] 9.2 By whoever integrates: merge, install, and the private copies of the machine (supervision references and the
  playbook of `multiagente`, whose route for a task in words must send a feature to the change flow; the installed
  commands prepara-tarea, repasa-spec and run-spec, which today are not the steps, F5). Check: installed files equal the
  merged ones; the drift check is clean.
- [x] 9.3 By whoever integrates: reload. Supervisors get the skill-reload notice, paused projects included, without
  resuming them; each supervisor sends its open work sessions one message with the marker of their role and the order to
  read `sesion-supervisada.md` again. Check: `supervisor-lock sessions` of
  each project shows a role for every session that changed files after the installation.
- [x] 9.4 `[prod-verify]` On the machine, in a scratch project with a lock: the six acceptance scenarios with real
  sessions. Check: denials in `hook.log` and records on disk, written in `VERIFY.md`.
