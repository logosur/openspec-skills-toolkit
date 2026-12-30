# Design — supervised-session-roles

Code paths are relative to `global/scripts/lib/supervisor/` unless they start with another folder.

## Current and expected behaviour

Today a work session of a supervised project is asked for two things: load the skills of the list, and nothing else.
After that it may write any file, with or without a change, and the listing of the supervisor shows only a missing
skill.

Expected: before its first change to the product, each work session has a role written on disk; a session that carries a
whole feature cannot reach the product before its change is prepared and reviewed; the supervisor sees role and steps in
every round without asking anybody.

## Facts

| # | Statement | Kind | Evidence |
|---|-----------|------|----------|
| F1 | The supervised-session reference has one role and never names prepara-tarea, repasa-spec or run-spec | FACT | `global/skills/supervisa-sesiones/reference/sesion-supervisada.md` |
| F2 | The catalogue's `multiagente` has no route for a feature told in words; a longer playbook that has routes, and sends to the change flow only a named change, lives outside this repository, in the private override | FACT | `.claude/skills/multiagente/SKILL.md`; the installed skill |
| F3 | The skills control compares loaded names with the configured list; no artefact is read | FACT | `child_skills.pending` |
| F4 | `_loadable` reads only `~/.claude/skills/<name>/SKILL.md` and answers False without a word | FACT | `child_skills._loadable` |
| F5 | prepara-tarea, repasa-spec and run-spec are installed twice: as skills only a person can start, and as commands without that restriction. The Skill tool lists and starts the command, whose text on the machine looked at is another one: its repasa-spec is a short review that writes neither `GAPS.md` nor `READY-TO-APPLY.md` | FACT | the two installed files of each; the skill list a session receives shows the command's description |
| F6 | `judge` drops locks older than 24 h without a heartbeat, so with no live supervisor nobody is held | FACT | `lock.lock_still_supervises`, `child_skills.judge` |
| F7 | A subagent's tool call reaches the hook with `agent_id` and the `session_id` of its parent | FACT | `child_skills.gate`; `test_a_subagent_is_neither_held_nor_counted` |
| F8 | UserPromptSubmit runs for the first message of a session that another one opened | FACT | trace of that hook right after the first message in 182 of 245 such sessions with a trace on one machine; the others show it at another point of the file |
| F9 | The result of start_session gives the app id of the new session, and the app record of the child names its parent (`spawnedFrom`) | FACT | transcripts and app records of one machine |
| F10 | The first match of `READY[ -]TO[ -]APPLY`, `APPLIED`, `APLICADO/A`, `NEEDS HYDRATION`, `BLOCKED`, `UNSAFE TO APPLY` or `NOT READY` after the title reads 203 of 242 real `READY-TO-APPLY.md` files as ready or applied; 13 are read as not ready (sampled: most say so); 26 have no verdict word | FACT | count over one machine, 2026-12-29 |
| F11 | 25 of those 242 changes have no `GAPS.md` | FACT | same count |
| F12 | No versioned text of prepara-tarea, its master prompt, mejora-tarea, repasa-spec or run-spec orders a `VERIFY.md`; 134 of those 242 changes have none. run-spec skips prepara-tarea when `proposal.md` exists | FACT | search in both trees; same count; `.claude/skills/run-spec/SKILL.md`, P1 |
| F13 | mejora-tarea writes a `READY-TO-APPLY.md` too, so the verdict alone does not prove a review | FACT | its skill |
| F14 | Existing tests call the work tools with an empty input, so a control on *changes* leaves them as they are | FACT | `scripts/toolkit/tests/pieces/test_supervised_skills_gate.py` |
| F15 | A listing row must end with the missing-skills mark, right after the title when there is no role | FACT | `CensusTest` |
| F16 | The desktop app receives and records the `systemMessage` of a Stop hook as an entry of its own (`hook_system_message`, `hookEvent: Stop`). That it is also drawn on the screen was not seen: the bundle on disk does not name it | FACT for the record, HYPOTHESIS for the drawing | probe 0.1: 13 such entries in the 400 newest transcripts of one machine, all written by the app |
| F17 | A session handed off or forked has its own app id and CLI id, keeps the id it was forked from (`forkedFromSessionId`) and, in 12 of 14, `spawnedFrom` | FACT | probe 0.2, app records of one machine |
| F18 | The app id of a session is the same in every account, with the same CLI id and the same `spawnedFrom`: 3850 sessions, each with one copy per account folder, no difference | FACT | probe 0.2 |
| F19 | The first message of a session opened by another one is not the brief as written: the app puts reminder blocks before it, then «Background (from the session …):» with the `background`, then «Task:» with the `prompt`, then a paragraph about shared files. The lines of the brief are whole | FACT for the transcript, INFERENCE for the payload of the hook | probe 0.3, about 240 first messages; the reader accepts the text with and without the frame |

## Decisions

### D1. Five modules, the hook that already exists
`session_roles.py` already means «which session of the supervision is this», so the new names are:

- `work_role.py`: record, signals, transitions and the verdict for one checkout;
- `work_gate.py`: what the hooks do with it, and what the session is told;
- `work_role_cmd.py`: the `role` and `steps` commands and the text of the listings;
- `work_steps.py`: reading the steps of a change from disk;
- `shell_writes.py`: the files a shell command changes. No dependency on the other modules.

`hooks/supervised-skills-gate` calls `child_skills.gate` and, when it says nothing, `work_gate.gate`, each in its own
`try`. No new registration: the matcher already has every tool concerned. A second hook would cost one more process
before each tool call of every session of the machine.

### D2. Two different «who»
The skills control stays as it is: live lock only. `judge` cannot serve both: it and `session_roles.session_role` drop
old locks, take the folder where the session was opened and hold a child of the supervisor in any folder. The role
control has its own `work_role.Session` and `place_of`: exempt if owner of any lock, headless, helper
(`child_skills._helper`) or in fallback mode; otherwise a work session of the project whose lock file, of any age,
contains the checkout of `path`.

The project is the one of the file being changed. So a session opened elsewhere that writes in a supervised project
counts, and a child of the supervisor that works in an unsupervised folder does not.

A released lock leaves no file, so its project is free again, as `test_a_released_lock_lets_go_at_once` has it for
skills.

### D3. Only changes are held
Questions, reading, tests, searches and launching subagents never meet this control. That is what lets it apply to every
session without asking anything of the ones that only talk. Files outside every checkout, ignored by git or under
`openspec/changes/` or `.git/` are free. Another repository without a lock is free. The OpenSpec tree is the nearest one above the
file, so nested trees work. In a supervised folder without git every file counts, only the changes the session created
are new, and there is no comparison at the end of the turn.

### D4. The record
`<supervisor home>/session-roles/<id>.json`, where `<id>` is the app id, or the CLI id for a session without one. When a
session first known by its CLI id gets an app id, the record moves. Written under a lock file and replaced atomically,
because parallel calls run parallel hooks.

```json
{"role": "feature", "slug": "x", "by": "self|brief|supervisor|developer|signal", "by_id": "…", "why": "…", "at": "…",
 "signal": {"kind": "branch|change", "value": "…"}, "released": [{"kind": "…", "value": "…", "by": "…", "why": "…", "at": "…"}],
 "confirmed_order": "…", "order": "…", "order_at": 0, "created_changes": ["…"], "seen": {"<tree>": ["…"]},
 "home": {"top": "…", "tree": "…", "linked": true, "branch": "…", "main": "…"}, "last": "…", "under": "…", "held_for": "…", "denied": 0, "touched": ["…"], "history": []}
```

`home` is where the feature is worked on, `last` where a change was last denied, `seen` the new changes already known
per tree, so that another one is noticed. Two more folders hold what is not worth keeping: `who/<cli id>.json`, what a
session is, for five minutes, because working it out costs a tenth of a second; and `turn/<cli id>.json`, the state of
the worktrees when the turn began (D9). An id of a session whose app record is archived is remembered there.

`touched` holds up to 200 product files; the listing shows the count for a support session, which is how the supervisor
sees a «small fix» that has grown. `under` names the feature session that gave a support by a brief. No number of files
forces a role: none could be grounded. Records unused for 180 days go.

### D5. Signals
- **Branch:** HEAD of the checkout that holds the file, read from its file, against `feature_branch_globs`
  (`feature/*`, `feat/*`).
- **New change:** in a linked worktree, a folder under `openspec/changes/` (not `archive`) that `git cat-file` does not
  find at the merge base with any integration branch: `origin/HEAD`, `main`, `master`, `develop`. One branch is not
  enough: where `develop` is ahead of `main`, its changes would look new. Their copies in `origin` count too, and where
none of those names exists, the branch of the main checkout. In the main checkout, which sessions share,
  only the folders in `created_changes`: this session wrote the first file there, or ran `openspec new change`.

Signals are read when a product file is about to change and at the end of the turn. If the change of the branch already
has its steps, being forced costs nothing, so a delegated piece on a prepared feature branch works at once.

A release covers the signals that stand when it is given. The branch released beforehand (SR9) is the first feature
branch the session works on, and only that one.

The change is read where it was recorded when the checkout of the file does not have it, so a feature session that also
touches another worktree is not asked for its steps twice.

The branch signal is spent for a session once the change it recorded there is finished (SR21). A session that arrives at
an already merged feature branch for a small fix has two ways out: another branch, or a release.

### D6. Changes through the shell
Recognised: `>`, `>>`, `&>`, `>|`; `tee`, `sed -i`, `perl -i`, `cp`, `mv`, `rm`, `install`, `ln`, `touch`, `truncate`,
`dd of=`, `patch`; `git apply`, `am`, `cherry-pick`, `rm`, `mv`; and `git commit`, judged by what it would commit. The
walk follows `cd`, `git -C`, assignments, wrappers, `bash -c`, `eval`, substitutions and heredocs a shell reads. `global/scripts/lib/heavy_job_classifier.py` and `actions_launch_detect.py` read shell too, but both drop the
redirections and the first costs 30 ms to import, so the reader is new and stands alone. `find … -exec` and `-delete`
count as a change in the folder they start from; the names `xargs` gives to a command that writes are left out. Tried on
8000 real commands of one machine: no error, 2 ms at the 99th percentile.

It answers a list of paths. What it cannot resolve is left out and never denied: denying on doubt would hold reading and
testing. A program that writes files (`python3 script.py`, a formatter, a generator) is not recognised at the call. Two
nets catch it: the commit, and the end of the turn (D9). `git restore`, `checkout -- <path>` and `reset` undo work and
are not held.

With `MERGE_HEAD` present a commit is judged by the files that differ from both parents, and `--amend` by what is staged
against HEAD. `git add` and `git stage` change nothing by themselves, but a commit later in the same command records what
they add, and at the call it is not staged yet. So the walk keeps their pathspecs as written and git resolves them:
changed files against HEAD, plus the untracked ones (ignored ones only with `--force`). An added file that git would
refuse to add is not told apart.

A commit whose files cannot be known from the text is the one doubt that denies. An operand from a substitution, an unset
variable, `read` or `xargs`, a `--pathspec-from-file`, a loop over too many names or a folder that is not known make it
count every changed file it could take: untracked ones too when the doubt is in `git add`. Otherwise
`git add $(git ls-files -m) && git commit` was the way around. If no product file is changed it still passes, and the
denial says how to go on: write the paths. An ignored file added by force that way is not seen. Git resolves the set with
the rest of the commit, so a folder without a supervisor starts no program. Up to 5000 files of the commits are looked at, those
under `openspec/changes/` last, so that many notes hide no code.

A pattern of file names is looked up only for a command that may change what it names, one level per `*`: `**` is read as
the plain `*` of a shell without `globstar`, because following it down reads the whole disk below. At most 2000 matches are
read. With more than 60 the pattern itself stands for those left out, and git reads it as a pathspec, which also goes down
into folders and takes hidden files. The walk also recognises `supervisor-lock role`, `acquire` and `reclaim`, and writes to the record folder.

### D7. Declaring and releasing

| From | To | Who |
|------|----|-----|
| none | support | the session, if no signal stands; a brief; the supervisor; the developer |
| none, support | feature | anybody, and any signal |
| feature | support | the lock owner (`--session`, `--why`), or the developer's words typed in the calling session (`--order`: his presence by `developer_presence.ordered_here`, the quote by `human_turns.typed_since`) |

The caller is the CLI id of the environment, resolved to its app id. The lock owner counts at any age of the lock. An
unattended session wrongly forced, with nobody to release it, does the steps: in doubt, feature. With `--order` the words
are looked for in the session that runs the command, also when `--session` names another one. Presence alone proved
nothing: after any message of his, invented words released a feature. So the quote has to be in what he typed, compared
without case, accents or punctuation. Fewer than three words count only as the whole message, or a common word would do.
To make a session support, the quote has to name it (apoyo, soporte, support): a piece of the order that asked for the
feature is not a release. Only a message the app marks as typed by a person counts; `[Request interrupted by user]` and a
brief carry no such mark. What the quote means is not checked («no es de apoyo» names it too): the record keeps it for
whoever reviews. A session that is refused still has its supervisor and its steps.

A session that declares again a support given by a feature keeps `under`. Dropping it let the child of a held feature free
itself with one command. A support given by the supervisor or the developer does drop it.

A subagent carries its parent's id, so the hook, which sees `agent_id`, denies `supervisor-lock role` with a role to it.

`supervisor-lock reclaim` checks only the old owner's id, and an owner is exempt. So the hook denies `acquire` and
`reclaim` to a session with a feature role unless the developer has typed in it within `presence_min`.

### D8. What each step needs

| Step | Done when | Blocks product changes |
|------|-----------|------------------------|
| prepara-tarea | `proposal.md`, `tasks.md`, at least one `specs/**/spec.md`, and `VERIFY.md` with text that is not a heading | only `VERIFY.md` |
| repasa-spec | `GAPS.md` with its canonical pending line, and `READY-TO-APPLY.md` whose first verdict after the title (pattern of F10) is ready or applied | the verdict, and `GAPS.md` when the change is new |
| run-spec | the verdict row of `RUN-LOOP.md` holds exactly one value, `READY TO DEPLOY` or `DEPLOYED (…)` | no |

The two files of the request block. `GAPS.md` is added because the verdict alone does not prove a review (F13): it is
the first thing repasa-spec writes, before any code. It blocks only for a new change, so the one in ten that lacks it
(F11) goes on. The rest is shown as missing at each end of turn, in the listing and by `steps`.

`VERIFY.md` blocks and the flow does not order it (F12). Without SR27 the control would stop sessions that followed
every step, so the texts of the flow change in the same delivery, before the gate is on. An older change without it
writes one when it is next worked on.

«First verdict» and not «contains»: a title always says ready (F10). In a line that starts with «Verdict» or
«Veredicto» the word counts in any case and also as «listo para aplicar»; elsewhere only in capitals, because prose says
«sin código aplicado». A file without a verdict word is not ready; the
denial gives the exact line that repasa-spec writes.

The folder that is read is the checkout that holds the change (the home of the record), also when the file edited is in
another worktree or the change was declared with `--slug` from another one.

`steps` also says whether prepara-tarea, repasa-spec and run-spec were started in that session, from the evidence folder
that already notes each Skill call. It is information and not a condition: another session may have done them.

A change recorded before its archive is followed there. A slug whose tasks are all ticked is refused when declared, so
an old finished change is no cover; a change that finishes during the session keeps covering its last fixes until a new
order arrives (SR21). `[prod-verify]` tasks do not count as open.

Under a supervisor the last step is `run-spec <slug> --no-deploy`: the session publishes its branch and the supervisor
integrates and deploys. Without a live supervisor, the rules of the project decide, and it still takes no lock.

### D9. The end of the turn
At each message, and the first time a tree is used in a turn, the head and the changed product files (size and time) of
the linked worktree are noted, only while the role or a blocking step is missing. At Stop they are compared. A
difference holds the turn once per set of files, through `child_skills.with_reason`, so that there is one block. Commits
reachable from an integration branch, and files equal to theirs, do not count: updating a branch is not a change. Nor do
commits older than the turn, which another branch brings, nor those a rebase only moves (`git log --cherry-pick`). A
worktree with more than 5000 changed files is not watched, nor a sixth one in a turn. The
main checkout is left out: its changes may belong to another session, and the commit check covers it.

The line about missing steps goes as `systemMessage` in the same JSON, on the first Stop and on the one after a hold;
`with_reason` has to keep it. It appears at the end of every turn of a feature
session until its steps are done, so whatever the session says of itself stands beside what the disk says. Probe 0.1
proved that the app gets it, not that it draws it (F16), so the same line also goes in the context of the next message,
and the listing stays the reference.

### D10. Listing, `steps` and closing
`… | <title> | rol=feature x faltan=repasa-spec,run-spec | SINSKILL`. Without a record there is no column, except for a
session whose change was denied: `rol=sin declarar`. `closable` adds the missing steps to its line. `integrate` runs
what it is given and does not judge it, so the integration reference asks for `steps --session <id>` first, whose exit
code serves in a chain.

### D11. Briefs
`session_role_marker` is `[rol de la sesión]`. The line is exact, so reading it guesses nothing. start_session looks at
the folder of its input or, without one, of the caller; hand_off_to_session at the caller's. The title of a helper session exempts it. Denying costs one retry;
letting it pass would move the cost to the child, that has less context to choose.

The marker is looked for in every line of the text, once the reminder blocks are out, because the app frames the brief
(F19). `background` and `prompt` are both text of the brief.

The child records its role from its own first message (F8), so a card that the developer accepts days later works the
same. It is «the supervisor's» when `spawnedFrom` names the lock owner. A fork copies the transcript of its parent but
has its own app id, so it does not inherit the role. A support given by a feature session is judged by the steps of that
session, as a subagent is: otherwise opening a child would be the way around. For the same reason that support answers only
to the session recorded in `under`: a marker of any other one, whatever its role, is only more work, which the session
answers by declaring support again and stays under the same one. The supervisor and the developer do change it. A text that starts with
`/supervisa-sesiones` opens a supervisor and needs no marker.

The sender of a later message is the id of the app's frame (`from-session`, else `from`); a frame that is not exact has
no authority. A marker that names a finished change gives the role without the change (SR8).

### D12. One order, one support
Without this, a session that declared support for a small fix could be given a feature an hour later and nothing would
ask. The cost is one command per order that ends in a change. The text of the message cannot decide, so the control does
not try. Orders of other sessions count too, because that is how a supervisor gives new work to an idle session. The
message is first taken out of its frame with `session_message.unframed`; what is left is an automatic notice if it
starts with a configured marker or with a prefix of `human_turns.NOT_HUMAN_PREFIXES`, minus the two of a message from
another session, which would exempt the supervisor's orders. A message that only says to go on
(`developer._RE_JUST_GO_ON`) is no order. An answer of the supervisor to a question does count: it cannot be told apart
from new work, and costs one command.

A subagent at work when the order came does not see it: it was launched for the order before, it cannot declare, and
denying it would lose its work. One launched later works on the new order, so it waits for the role as its session does.
`order_at` keeps when the first order that still waits came. The transcript of the subagent tells them apart: it has to
hold something older than that, and no instruction after its last answer, which would mean that it had ended and was sent
to work again. Without that proof it is denied, ends, and its session declares. It is read only while an order waits. The session still has to declare before its own next change. An order that reaches an unfinished feature is covered by it, also once it is finished.

### D13. Skills that cannot be loaded
`_loadable` looks at the skill and the command of that name, global and of the project, and returns the reason when none
can be started. A skill only a person can start does not hide a command of its name: a real session is offered the
command, checked in the list of skills it is given. Project folders are those from the folder of the session up to the
top of its checkout. The name still holds nobody, as `test_only_what_the_session_can_load_is_asked_for` demands, but the
start of the session and `sessions` (on stderr, so rows and JSON stay clean) say it. For the steps, a command of the
same name is not taken as the step (F5): the denial names the `SKILL.md` to read and follow, and `steps` says when it is
not installed.

### D14. Configuration
In the `supervision` piece: `session_roles` (true), `feature_branch_globs`, `session_role_free_paths` (empty),
`session_role_marker`. In a project's override, `session_roles` and `session_role_free_paths` are of class *grant*: the
owner approves the exact file. Default on, because the order is a standing one.

### D15. Cost
A call that changes nothing ends before the supervision library is imported, except the first one of a turn in a linked
worktree, which notes how it is (D9). A judged call reads the lock names, one
record, HEAD and one folder; git runs for `check-ignore`, and for the new changes of a worktree while neither HEAD nor
their list was seen in the last five minutes. For a commit in a shell command git runs only when its folder belongs to a
project whose supervisor concerns the session. Target: 100 ms at the 95th percentile for a judged call. Measured in task
5.6 (`VERIFY.md`): met in processor time; the clock depends on the load of the machine.

### D16. Failure
Every entry point fails open into `hook-errors.log`, as its neighbour does. An error here does not skip the skills
check.

## Why subagents are judged

The order says that subagents are not to be hindered. The code shows that leaving them out would empty the control: a
session without its steps would delegate the same edit and pass (F7, and the flow itself is built on delegating). So a
subagent is asked nothing, no launch is held, and only its change to the product answers to the role of its session. In
a support session, a prepared feature or a supervisor, the subagent notices nothing.

## Risks

| Risk | Answer |
|------|--------|
| A small fix on a feature branch is forced into the flow | the supervisor or the developer releases it; a supervisor who knows it in advance says support, with the reason, in the brief |
| Too much asking | one command per order and only when it ends in a change; `rol` counts let the supervisor see it; one key turns it off |
| A long shell line is misread and a reader is denied | the parser is tested with a list of real reading commands (task 3.4); an unresolved target passes |
| Older `READY-TO-APPLY.md` files without a verdict | the denial gives the line to write |
| Text only in the override of a machine | task 9.2 updates it; until then the denial text is enough by itself |
| Changes in progress without `VERIFY.md` stop at the next edit | intended; the denial names the skill that writes it, and the reload message says it beforehand |

## What this cannot guarantee

- That the steps were done well. It proves that their files exist and say ready. A session that writes them by hand
  passes; `steps` shows that it never started the step.
- That «support» is true. A session that calls a feature a small fix, on a branch and without a change that betray it,
  is not stopped. The supervisor sees the reason and the number of files in each round.
- A file written by a program, at the moment it is written: it is found at the commit or at the end of the turn, and in
  the main checkout only at the commit. Files written by a connector's tool, the same.
- The supervisor's own session, a project in fallback mode, headless runs, and a project whose lock was released.
- That the change named is the right one: a session can name another prepared change with open tasks. The listing shows
  it.
- A path that the shell only knows when it runs, in a command that writes files (what `xargs` reads, a computed variable, `**`
  with `globstar`): the same as a program. In a commit it counts (D6), unless the folder of the `git commit` itself is
  the one that is not known.
- An order that starts with the prefix of an automatic notice: it is taken as a notice and asks for no new declaration.
- Code written in a clone outside every checkout and brought in by a merge.
- A session without a role that takes the supervision lock instead of declaring one. The takeover is visible.
- A session that falsifies the identity variables of its environment.
- Anything when the hook itself fails: it lets the call through and logs it.

## Choices that no source settles

1. A project whose supervisor released its lock is free (D2). The alternative is to keep holding it from its history.
2. Which branch names mean feature (D5): the two prefixes are a convention, not a rule found in writing.
3. Subagents are judged (see above), against the letter of one requirement of the request.
4. Support is confirmed for each new order (D12), and a finished feature gives way to a new declaration (SR21). The
   alternative is one declaration per session, with the hole it leaves.
5. `GAPS.md` blocks for a new change, one file more than the request names; `RUN-LOOP.md` never blocks (D8).
6. A project without `openspec/` has roles but no steps (SR12). The alternative is to demand that OpenSpec be set up.
7. 180 days to keep a record, 200 files in `touched`, 100 ms: working values.

## Testing strategy

Unit tests per module and end-to-end tests that run the real hook and the real command in a synthetic home, as
`SkillsBase` does. Each scenario of the spec has a test; `VERIFY.md` maps them. The behaviour contract gets one entry
per requirement, added with its test. The complete suite runs in the cloud.
