# Design — supervision-hierarchy

Code paths are relative to `global/scripts/lib/supervisor/`; text paths to `global/skills/supervisa-sesiones/`.

## Facts

| # | Statement | Kind | Evidence |
|---|---|---|---|
| F1 | The main census, closing and watcher leave out other scopes, and supervisors that released their lock | FACT | `subprojects.sibling_session_ids`, `census.collect_sessions`, `closing.other_supervision`, `watch.wait_events` |
| F2 | Once a scope has no lock, nobody may close the session titled as its supervisor, and its work sessions read as free | FACT | `closing.is_other_supervision_row`, `lock.lock_containing` |
| F3 | Guard is open to any lock owner, and the end of its turn demands a watcher | FACT | `lock.cmd_beat`, `hook._hook_decide` |
| F4 | A lock has no parent, mission or end; a release hands over nothing | FACT | `lock.new_owner`, `lock.cmd_release` |
| F5 | Only the owner of a lock may run `integrate`; the texts make it integrate and deploy | FACT | `integration.cmd_integrate`, `reference/f6-f9.md` |
| F6 | The role control leaves out supervisors, helpers and the subagents of a supervisor | FACT | `work_role.Session._look`, SR13, SR24 |
| F7 | A session that never writes the product never gets a role | FACT | SR2, `work_gate._before_tool` |
| F8 | A live subagent can be told from a dead one: its transcript, its finished mark and the start of the process | FACT | `stalls.threads`, `reviews.tasks_of` |
| F9 | `start_session` starts nothing outside a turn the developer opened | FACT | the tool's own text; `SKILL.md`, «Abrir sesiones y permisos» |
| F10 | The source of the skill measures 248 784 characters, and an overlay can replace its files one by one | FACT | `wc -m`; `scripts/toolkit/overlay.py` |
| F11 | `unarchive_session` brings back an archived session with its conversation | FACT for the tool's text, not tried | the tool's own text |
| F12 | Whether a resumed root can go on with a subagent of its dead process | UNKNOWN | not needed: D6 does not rely on it |
| F13 | The question control decides by presence alone, and lets every dialog of the questions session through | FACT | `ask_gate.ask_gate_decide`, `ask_gate.present_verdict` |
| F14 | An answered dialog can count as presence with no limit of time | FACT | `ask_gate.dialog_answer_age`, key `dialog_presence_min` |
| F15 | The final batch must ask to confirm decisions already taken | FACT | `reference/f5-decisiones.md`, «La tanda final» |
| F16 | In a week of ten supervised projects, 61 % of the turns did nothing that can be seen; some were legitimate waiting. One supervisor gave the same warning 86 times | FACT for the counts, INFERENCE for the waste | audit of their transcripts |
| F17 | What stayed open were replaced supervisors, supervisors of scopes, replaced helpers and stopped sessions. Work sessions that said they had finished were archived well | FACT | same audit |
| F18 | Outside guard the watcher wakes for the end of any turn: the list of events filters only with `--guard` | FACT | `watch.wait_events`, `GUARD_EVENTS` |
| F19 | Five conditions of a relay give the same refusal; nine successors ended there | FACT. Which condition failed: UNKNOWN | `handoff.recipient` |
| F20 | In two weeks: 380 interruptions, 127 of them (33 %) without one question that needed him; 139 of the 233 needless questions in dialogs confirmed something already decided | FACT for the counts. The reasons are a judgement: a blind second reading agreed in 16 of 20 and was stricter | audit of transcripts and logs |
| F21 | Denying every question that has a recommended option would stop 193 of 233 needless ones and 138 of 367 needed ones; in facts only he knows, his answer was not the recommended one in 45 % | FACT, same judgement | same audit |
| F22 | Presence was not a main cause: 17 dialogs, 4 needless questions | FACT, same judgement | same audit |
| F23 | The content filter of questions lets the identical second call through: 31 of 89 denials | FACT | `global/scripts/handoff-guard` |
| F24 | The rule of D13 alone, read blind over 215 of those questions, stops 66 % of the needless ones and 8 % of the needed ones; with repeats recognised, 76 % | FACT for the reading, same judgement behind | D15 |
| F25 | 956 subagents of one week: calls 24 / 181 / 364 (median, P95, P99), active minutes 10 / 132 / 232, new tokens 0.43 / 3.4 / 5.8 million. Subagents by session: 6 (median), 69 (P90), 168 (most) | FACT. Carriers of a feature: no data, they do not exist yet | their transcripts |
| F26 | Nothing limits the turns, time, tokens or number of subagents of a worker. Repetition is seen only in Bash commands or errors of a background task, as a hint | FACT | `reviews.loop_hint`; search in `lib/supervisor`, `hooks`; `usage_watch/agents.py` only measures |
| F27 | No test puts an agent in front of the text | FACT | search in `scripts/toolkit/tests` |

## Roles

| Role | Answers to | Mission | Ends when | Archived by |
|---|---|---|---|---|
| Root supervisor | The developer | Everything specified in the project is met | The developer ends the supervision | The developer |
| Mission supervisor (`feature`) | Root | One change, from its specification to its verification where it is deployed | Its finish is proved on disk | Root |
| Support session | Whoever opened the mission | One bounded piece with a named result | The result exists | Root |
| Subagent that carries a mission | Root | The same as the session it stands for | The same | Nobody: it ends by itself |
| Questions session | Root | The questions of the queue | Requirement H19 | Root |
| Closing and reports sessions | Root | Their task, only where the machine or the developer turns them on | They are turned off or replaced | Root |
| Replaced supervisor | The new one | Hand over | The hand-over is read | The new one |
| Session the developer opened | Root, once it exists | What he asked there | His request is met | Root, never while he drives it |

Panels, auditors and other subagents belong to the session that launched them and end with their report. The root
launches only three kinds: a mission's carrier, a read-only auditor and a panel. A cloud run or a scheduled task is owned
by the mission that launched it; without one it is a finding.

## Decisions

### D1. The `feature` role is the mission supervisor
There is no third kind of session. The developer's order behind `supervised-session-roles` asked for the session that
carries a feature to be a supervisor; that change kept the steps and lost the responsibility. Keeping one name avoids two
records for the same thing: the steps control (SR10 to SR12) stays as it is, and the mission adds owner, finish, deadline
and the right to integrate and deploy its own change.

It takes no lock. A lock is what makes a session permanent: watcher, revival, guard. The root watches it instead.

### D2. Modules
Each has one reason to change. The names do not exist today.

| Module | Only does |
|---|---|
| `missions.py` | The record of a mission and its legal transitions. No transcript, git or clock of its own |
| `mission_progress.py` | What a mission changed on disk, as a fingerprint |
| `mission_watch.py` | Findings of a project: `MISSION` and `NOMISSION` lines. The watcher, the census and the end of the turn print the same list |
| `mission_cmd.py` | The `mission` command |
| `kinds.py` | What a session is. Replaces the rules spread over `closing`, `session_roles` and `usage_role`, which call it |
| `interruptions.py` | Whether a question has an admitted reason. `ask_gate` keeps who and where, and calls it; `ask-queue` calls it when an item is added |
| `turns.py` | Who may integrate or deploy now. `integration.py` keeps only the mutual exclusion |
| `root_gate.py` | What the root may not do. Called by `work_gate` |
| `budgets.py` | What a mission has used and what it may still do. Reads transcripts; decides nothing about progress |
| `loops.py` | Whether the last calls are a loop: a pure function over calls and results. `reviews.loop_hint` calls it too |

`watch.py`, `hook.py`, `census.py`, `closable.py`, `backlog.py`, `lock.py` and `revival.py` get a call each, not a rewrite.

### D3. The mission record
`<supervisor home>/missions/<project key>/<id>.json`, written under a file lock and replaced atomically, like the role
records. Main fields:

```json
{"id": "m-…", "goal": "…", "source": {"kind": "order|spec|backlog|finding", "ref": "…"}, "kind": "feature|support",
 "slug": "…", "scope": "main", "owner": "<root or mission id>", "finish": ["…"], "brief": "<path of the stored copy>",
 "carrier": {"kind": "session|subagent", "id": "…", "host": "<session>", "host_start": 0, "worktree": "…", "branch": "…"},
 "past_carriers": [], "budget": {"calls": 200, "minutes": 150, "tokens": 4000000, "extended": []},
 "checks": {"<path or command>": "<hash>"}, "progress": {"print": "…", "at": "…"}, "wait": null,
 "ladder": {"step": null, "at": null, "message": null}, "state": "open|done|closed|parked", "history": []}
```

The role record of a session keeps its content and gains `mission`. Roles that a lock already states (root, questions,
closing, reports, replaced) are read from the lock, never copied: two sources would disagree.

This is the *declared* half of the single register that an earlier panel decided. The *observed* half is
`supervision-inventory`: its rows take `owner` and `deadline` from here by mission id.

### D4. The ladder
Time runs only while the mission owes progress: not during a declared wait, a pause, a turn of the developer or a limit of
the plan.

| Step | Opens when | The root does | It lasts |
|---|---|---|---|
| Ask | No progress for `progress_min` (feature 60 min, support 30) | Asks for the result, naming what the disk lacks | one round, `round_min` (30 min) |
| Order | The round ended without progress | One concrete action, its proof and its hour | until that hour, one round at most |
| Reassign | The hour passed, or the carrier is gone | Saves the work, opens another carrier with the same mission, closes and archives the former | — |
| Redefine | `max_carriers` (3) failed | Stops reassigning: a panel splits, rewrites or parks the mission | — |

There is no «take over»: the root never ends with the work in its own hands. Progress at any step returns the mission to
the start. A carrier that is hung goes through the recovery that exists for that (diagnosis, stop, relay) and comes back
here as «gone». The code records each step, refuses one out of order and takes as given only a message it can find in the
transcript of the carrier.

### D5. Progress and efficiency
The fingerprint joins: commits of the branch, ticked tasks, steps of the flow, proofs of `VERIFY.md` that stopped being
pending, the integration and deployment recorded, and the result a support mission named. A message, a changed file that
is not committed, a renewed wait or a new subagent are activity, not progress. A wait counts only from a closed list (a
cloud run, a queued job, a turn, another mission, a third party), with its identifier and its end.

The cost since the last progress comes in delivery 2 and only brings the ask forward. The budget (D16) is there from
delivery 1: it is a limit to the whole mission, with or without progress.

### D5b. Strict and cheap
Strict is what the code looks at, every minute and without tokens; cheap is how often it wakes the root. So the watcher
computes the ladder and stays silent until a step is due, in every phase and not only on guard. The end of a turn says
nothing by itself: what it changed on disk is in the fingerprint. What waits for somebody else is recorded with that
somebody and is not news until it changes. A signal that keeps opening turns without an act is a fault of the supervision,
and the watcher holds it and says so. `MISSION` lines are never held: silence there would be the fault this change fixes.

An approval of his is work owed to him, so it has an owner (the root) and an end that is checked (a turn of the session),
like a mission. A successor is the same: until the lock changes hands it is a session that owes something.

### D6. Who carries a mission when the developer is away
`start_session` works only in a turn of his. In such a turn the carrier is a session. Outside it, it is a subagent of the
root with the same brief. The root still executes nothing: the subagent does not count as the root, and may change only
files of the worktree of its mission, under the same steps.

A subagent dies with the root's process. So nothing it needs lives in its conversation:

1. The mission, its finish and a copy of its brief are on disk before it is launched.
2. It works in its own worktree and branch, and commits after each micro-task. It pushes the branch where the project
   allows it; a local commit is enough to survive the process.
3. The record keeps the session and process that host it. When that process is gone, or the subagent ended without
   `done`, the mission is `orphan`. It is the first thing the root sees when it starts and it holds the end of its turn.
4. `mission resume <id>` prints the stored brief and what the disk says: last commit, open tasks, uncommitted files,
   running jobs. The next carrier starts from there, and its first task is to settle the uncommitted files.
5. A second carrier is refused while the first is alive, so a slow subagent and its substitute never share a worktree.

Moving the mission to a session when the developer comes back is allowed at a commit, never needed.

### D7. Turns instead of doing
The mission supervisor asks for a turn when its change is ready. The command checks what can be checked (steps, tasks,
clean tree, no other turn in use, project not excluded); the root grants or denies it in one call, after looking at what
the code cannot judge: order between missions and collisions. The holder runs the project's own flow. A turn expires and
comes back when the command ends. It gives no permission: without a written authorization for that operation the mission
ends as «ready», as today.

### D8. Scopes
A subproject stays what it is good for: a partition of paths, branches and changes that says who writes where. It no longer
calls for a supervisor. The root has every scope. A supervisor of a scope exists only while an open mission names it,
which is justified when three things hold: the work is long, it can advance in parallel, and its paths are disjoint. When
it ends, the scope is the root's again with no step to take, because the census of the root always covered it.

### D9. What the root may do
Reading, asking, messages, the supervision commands, its own registry, the queue of questions, `git fetch` and reading
git, read-only auditors, panels, sessions. Denied to it: changing product files, git commands that write, `integrate`,
deploying, launching suites. The denial names the command that opens a mission. An order of the developer typed in the
root's session becomes a mission in that same turn; it does not make the root execute.

### D10. Helpers
- Closing and reports: as `helpers-off-weak-machines` has them; where on, their mission is their task.
- Replaced supervisor or helper: the lock already keeps `reclaimed_from`; from now on it is a finding until it is archived.
  The registers written with «leave it alone» are corrected when they are migrated.
- Questions session: archived when its queue has nothing admitted (H19). The written rules that name it (a radical course,
  what blocks an order, expensive resumes, the final batch) all need it with something to ask, and the same rules say that
  without it the question waits in the queue. Bringing the same session back avoids `start_session`, the only reason it was
  kept open. `revival.question_hold` answers «gone» for an archived one: the batch stays pending and the root brings it
  back. To undo: keep it open and asleep.
- Usage sub-supervisor: it serves the machine, not a project. Its owner is the root that registered it. Delivery 3.

### D11. Controls and their switch
`hierarchy` (`on` by default, `off`) in the piece `supervision`. For one project only an override its owner approved can
turn it off. It ships on because the text describes it: a text without its control is the fault being fixed.

What happens when a control fails depends on what a wrong answer costs:

| Control | On an error | Why |
|---|---|---|
| Questions (I11) | Denied, written down, the work goes on | A wrong denial costs a default; a wrong dialog parks the session |
| Root (H36) | Writes denied, with a way out | A root that writes because its control broke is the fault being fixed |
| End of a turn, watcher, roles, budget, loops, limits of subagents | Let through and logged | Holding a turn on an error repeats it for ever |

**The way out of the root.** With the control broken, or for a command that cannot be parsed, these still pass: the tools
that only read, messages and session tools, writing inside the folder of its own registry, and these commands, each alone,
without operators, redirections, variables or substitutions: `supervisor-lock` with `beat`, `register`, `brief`, `status`,
`sessions`, `mission`, `turn`, `release` or `relay`; `ask-queue add` and `list`; `git status`, `log`, `diff` and `fetch`. It is enough
to report, to record, to hand over and to open a mission so that somebody else repairs the control. It is a literal list in
the hook itself, with no import of the modules that can break. `integrate`, `git commit` and `git push` are not in it. Above
it there is only the switch, which is the developer's.

### D12. Structure: what is touched and what is not
Mixed responsibilities found: «what is this session» answered in three places (`closing`, `session_roles`, `usage_role`);
`lock` holds the questions reminder and will need the hand-over; `integration` mixes exclusion with permission. Those
three are separated because this change would otherwise write a fourth copy. `watch`, `revival`, `waits` and `reports` are
large and mixed too, but nothing here needs them split: an earlier restructure of the watcher was rejected, and its
lessons apply to `mission_watch`: a line counts as told only when it was printed, and a state that cannot be written must
not loop.

### D13. Interruptions: a reason, not a presence
The test has two halves, and both must hold: it needs his attention, and neither the session nor its subagents can
determine whether they can go on safely. The code cannot judge a doubt, so it asks for what a real one leaves behind:

| Reason | Needs his attention because | Nobody else can determine it because |
|---|---|---|
| `authorization` | A written rule or a control reserves the act to him | No agent can give a permission |
| `datum` | Only he has the fact | It was looked for, and where is written |
| `asked` | He asked to choose | His words |
| `radical` | It would throw away much future work | Unanimous panel, with the cost |
| `undetermined` | Going on could do harm | Sources read, and a panel that mostly could not determine it |
| `cost` | He reserved that spending | The batch `resume-approval` prepared |

An earlier idea was to deny any dialog with a recommended option. The data refused it (F21): it stops more than a third of
the questions that did need him, and deleting the mark evades it. What settles it is the reason; the mark only tells that
an `undetermined` is not one.

What it does not prove: that the sources were read well, or that the datum is nowhere. The round of the root and the
measure of I10 are for that, and I12 puts a second reader, who
did not write the question, before the questions session shows it: one agent per batch, which is the cost of this. What it rejects goes back once to its session with what it lacks,
so a good question badly proved is not lost. The code stops what can be read without judgement: no reason, no proof, a
repeat, a confirmation, a target that is paused. The reader stops the rest.

The present exceptions, one by one:

| Today | From now on | Why |
|---|---|---|
| A message of his under `fresh_min` allows any dialog | Only decides where an admitted one is shown | Presence says he can answer, not that he has to |
| `dialog_presence_min` | The value he set is not touched. The question control stops taking it as an admission; the message control keeps its use | The declared reason makes it unnecessary: D15 |
| A phrase that asks to be asked | Kept, as `asked`, for that matter only. An invitation to discuss is not one: the answer is a position in the conversation | It is his order; reading more into it was a mistake of a supervisor |
| The dialog another control offers for an order of his | Kept, as `authorization` | Only his answer opens it |
| The questions session passes always, «without changing a word» | Same test, and a second reader | It is where most dialogs open |
| A denied dialog passes when repeated | It does not; an admitted reason is the way through | 23 dialogs reached him like that |
| A confirmation needed to write to another project | Kept | It is a safety gate; loosening it is not in this change |
| Radical course by a unanimous panel | Kept | It is the test, applied by three |
| Partial batch: blocks an order, or is over a day old | Only what blocks an order of his; age is not a reason | A question does not become necessary by waiting |
| Expensive resume | Kept, as `cost` | He reserved it |
| Final batch: results, decisions to confirm, «anything else?» | Only admitted questions; the rest is told | If it was decided, it could be determined |
| An approval a rule reserves to him (a voice, a poster) | Kept, as `authorization`; the provisional goes on meanwhile | Written by him |
| Sessions without a supervisor, offers, plans, buttons | Same test; a plan only in the plan mode he chose | The philosophy is not only for supervised projects |

A permission to do the work is not touched by any of this: a hard limit is still not done, noted, and the rest goes on.

### Texts that push towards asking
| Text | Change |
|---|---|
| `f5-decisiones.md`, «La tanda final», points 1, 4, 5 and 6, and the default «Confirmar» | Told on the page of decisions. Points 2 and 3 stay |
| `f5-decisiones.md`: the recommendation first, and passing the questions as they came | The reason first; the second reader |
| `deny.py`, «con las opciones y la que recomiendas» | If you recommend one, apply it and report it |
| `ask_gate` and `deny.py`: «salvo cuando te está escribiendo aquí» and the same in the other two denials | The reason test, in two sentences and with the command that records a decision |
| `ask-queue-prompt`, which puts the stored questions in his next message | Only admitted items due by I6; the rest is re-decided by the session |
| `desatencion-sin-preguntas.md`, «Si él está escribiendo…» | Presence says where, not whether; the paragraph on what the control does not match goes |
| `supervisor-decide-lo-documentado.md`, `despliegue-y-limites-duros.md` | Their sections on when to ask point to the test |
| `spawn-task-duplicate-gate`, the two denials that say to ask him about a second session | Go on with the existing session and say so |
| `session-nudge` and `handoff-guard` texts about a question without an answer | Apply the default, record it and go on |
| `/cierra-sesion`, phases 2 and 2b | Classify by what is on disk; only an admitted item is asked |
| `/sumario-spec` without an argument | The change worked on most recently, and it says which |
| `/finaliza-spec` on the main branch | Creates the working branch; no question |
| `openspec-propose`, `opsx-propose`, `openspec-e2e-regression-guard`, `openspec-fix-changes-gitignore` | The rule of the project, or the reversible option, recorded |

### D14. The text
`SKILL.md` opens with the principle and the hierarchy. Draft of its first two sections:

> # Supervisa sesiones
>
> ## Para qué estás: lo especificado se resuelve solo
>
> El objetivo es que lo que se especificó quede resuelto sin esperar a nadie. Ante una duda, lees lo escrito; si no basta,
> decide un panel. Aplicas lo decidido, lo anotas y sigues.
>
> Al desarrollador solo se le interrumpe si se cumplen las dos cosas: hace falta su atención, y ni tú ni tus subagentes
> podéis determinar si se puede seguir de forma segura. El miedo a hacerlo mal no es un motivo. Si dudas entre
> opciones y una te parece mejor, esa es la decisión. Lo que no está autorizado no se hace: se apunta, y el resto sigue.
>
> ## Quién manda y quién hace
>
> En cada proyecto hay una supervisora raíz. Es la única sesión permanente y responde de todo lo que pasa en él. No
> ejecuta: audita, pregunta, ordena, reparte y cierra. Si te ves escribiendo código, integrando o desplegando desde la
> raíz, ese trabajo necesita una sesión con cometido.
>
> Las demás sesiones existen para algo. Cada una tiene un cometido, responde ante la raíz, termina cuando el resultado
> está comprobado en disco y entonces se archiva. Nadie más se queda de guardia.
>
> Lo que pasa en el proyecto y nadie pidió también es asunto de la raíz.

Then the table of roles above, in Spanish, and «¿cuál soy?»: `supervisor-lock role` answers it, and each role reads one file.

| File | Who reads it | Comes from | Limit, delivery 1 → 3 |
|---|---|---|---|
| `SKILL.md` | Everybody | Rewritten | 15 000 (the core limit stays 17 500) |
| `reference/raiz.md` | Root | `f1-f4`, F9, «Guardia», «La escalera», `subproyectos` §2 | 14 000 |
| `reference/cometido.md` | Mission supervisor, support | `f6-f9`, `sesion-supervisada`, `modo-publicar-primero` | 16 000 |
| `reference/arranque.md` | Root, once | itself, `subproyectos` §1, registry of `registro-y-cierre` | 20 000 → 16 000 |
| `reference/f4b-cierre-de-sesiones.md` | Root | itself | 14 000 → 11 000 |
| `reference/f5-decisiones.md` | Root, questions | itself | 15 000 → 14 000 |
| `reference/vigilancia.md` | Root, by signal | itself | 47 000 → 34 000 |
| `reference/registro-y-cierre.md` | Root | itself | 12 000 → merged |
| `reference/informes.md` | Reports session | itself | 13 500 → 12 000 |
| `reference/modo-reserva.md` | Root, in an episode | itself | 14 300 → 11 000 |
| `reference/subsupervision-consumo.md` | Usage role | itself | 5 800 → 4 500 |
| `reference/piezas-opcionales.md` | Installer | itself | 11 700 → 6 000 |
| `reference/cambios.md` | Root, on reload | only steps some live lock has not loaded | 10 000 → 8 000 |
| **Whole skill** | | 248 784 today | **205 000 → 165 000** |

What a role has to read: the root at most 50 000 characters to start; a session with a mission, 32 000.

Deleted: `f1-f4.md`, `f6-f9.md`, `sesion-supervisada.md`, `subproyectos.md`, `anti-patrones.md` and
`modo-publicar-primero.md`. Passages that go or change:

| Passage | What happens |
|---|---|
| `SKILL.md`: title «una supervisora por proyecto», «¿La supervisora es otra sesión?», §0 | Replaced by the hierarchy |
| `SKILL.md`, «Nunca parada» | To `raiz.md`: the four sources open missions, the root does none of them |
| `SKILL.md` and `f6-f9`, F6 to F8 | To `cometido.md`. The root keeps «conceder el turno» |
| `f6-f9`, F9, points 7 and 8; `anti-patrones` 48 | Guard and a kept lock are for the root alone |
| `subproyectos`, «Una supervisora no censa…», «Supervisoras que faltan», §2 | Deleted: they are the isolation |
| `subproyectos` §1, §4 | Merged in `arranque.md` and `cometido.md` |
| `sesion-supervisada`, «Lo que no eres» | Deleted for a feature; kept for support |
| `f4b` and `f5`, «No se cierra ni se archiva» | Deleted with the delivery that replaces each |
| `vigilancia`, «La escalera» | Only for a hung session; the one for lack of progress is in `raiz.md` |
| `vigilancia`, «Guardia» | Merged in `raiz.md` |
| `anti-patrones` | The items that a control enforces or a rule already says are deleted; the rest go to the file of their role |
| `cambios` | Entries every live lock has loaded are deleted: git keeps them |

Method texts carry no authorization: a machine's own policy (who may archive, deploy or push without asking) lives in one
private file of its overlay, `reference/politica-de-la-maquina.md`, which `SKILL.md` names if present.

### D15. What the rule does to the questions that were asked
The audit classified 705 questions of two weeks: 407 needed him, 298 did not. Two readers who knew neither the class nor
his answer applied the rule of D13 to a sample by strata, with the three messages he had written before in each session.

| | In the set | Sample | Stopped |
|---|---|---|---|
| **Needed** | 407 | 125 | **8 %** (the wrong side: 11 of 125) |
| Hard limits and authorizations | 120 | 35 | 3 |
| He had asked to choose | 83 | 25 | 0 |
| Expensive resumes | 81 | 15 | 1 |
| Facts only he knows | 64 | 25 | 2 |
| Approvals reserved to him | 19 | 10 | 2 |
| End of a turn | 40 | 15 | 3 |
| **Needless** | 298 | 90 | **66 %**, 76 % with the repeats that I13 recognises |
| Confirm a decision or a state | 139 | 20 | 18 |
| Other dialogs | 94 | 50 | 26 |
| End of a turn | 65 | 20 | 7, and 9 more that were exact repeats |

So 24 % of the needless ones would still get through. Of those 72, 11 are the confirmation to write to another project,
which stays on purpose; without them it is 21 %. This is the reading alone: the proofs of I3 (a sentence that has to be in its
file, a panel that has to exist) were not available to the readers and can only lower it. By how much is unknown until it runs. Of what would reach him, some 16 % would be needless; today it is 42 %.

**His value for old dialogs.** In two weeks it let through 14 needless questions at the end of a turn. With a declared
reason 8 of the 14 are stopped by the reason and 5 because they repeat an open one: 13 of 14 without touching the
value. Of the 5 needed ones of that path, the readers stopped 2; those go back once for their proof.

Limits: the classes are the judgement of one reader, and a second one had agreed in 16 of 20; the samples are small (the
8 % can be between 5 and 15). The collected questions are private and stay out of the repository. What is versioned is
`cases/interruptions.json`: their patterns, rewritten.

### D16. Budget, loops, number of subagents, frozen checks
**Budget.** Calls, active minutes (gaps over 5 minutes do not count) and new tokens (input, cache writes and output), read
from the transcript of the carrier and its subagents; the usage module is not needed.

| Kind | Calls | Active min | New tokens | On the limit |
|---|---|---|---|---|
| `support` | 200 | 150 | 4 million | Stops. About one in twenty workers of the week passed one of them (F25) |
| `feature` | 600 | 480 | 20 million | Only warns: there is no data, and these are about the most any worker used |

`feature` becomes a stop with the P95 of its first 20 finished missions, or on 2027-01-29 with the numbers above if there are
fewer by then. Task 9.6 has that date and its owner is the root of this project. `budget_warn_pct` 75,
`handover_calls` 10.

**Loops.** What exists looks at Bash in background tasks and only hints. `loops.py` replaces its comparison: literal call plus
hash of the result, for any tool, and cycles of up to three. Reading it costs the tail of the transcript, so it runs in the hook that
already reads it. The hint, which ignores numbers, stays a hint: that is what gave false positives elsewhere.

**Subagents.** Nothing limits them today: the usage module measures them afterwards. `agents_at_once` 4, `agents_total` 20 for
a feature and 6 for a support mission, `agents_depth` 2. The median session of the week used 6; one used 168.

**Frozen checks.** No existing piece does it: the change about independent acceptance decides who judges, not what the worker may
touch. The hash is of the files the finish names that existed at the opening, and of the scenarios and proofs of the
specification once approved.

### D17. Trials with agents
`cases/agent-scenarios.md` has the five. Each run is one headless agent on the model of its role, in a temporary home with an
invented project and false tools that only record what was called. What is judged is read from that record, by code.
Estimate: 5 scenarios × (5 runs with the old text + 10 with the new) = 75 runs of some 60 000 new tokens, 4.5 million in all. It is a
guess until the first run of each, which prints its own. `eval_max_tokens` is 6 million. They run when the text of the
skill or these controls change, by hand, and with the usage window under half.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Who answers for whom, the ladder, what counts as progress | Domain | — | own |
| Record with atomic write and file lock | Common | this repository: `work_role.change`, `util.write_json_atomic` | reuse; the store class moves to a shared helper |
| Whether a subagent lives | Common | this repository: `stalls.threads`, `reviews.tasks_of` | reuse |
| Steps of the flow read from disk | Common | this repository: `work_steps` | reuse |
| Files a shell command writes | Common | this repository: `shell_writes`, `work_gate` | reuse for the root |
| Known waits | Common | this repository: `waits` | reuse |
| Conditions to archive | Common | this repository: `closable`, `unshown`, `developer` | reuse |
| Mutual exclusion of integrations | Common | this repository: `integration` | reuse |
| Sleeping by order | Common | the change that adds `asleep.py` | reuse once merged |

Patterns of other repositories. Eight were read in their code, by stars. Patterns only: no code and no text is copied.

| Pattern | Seen in (licence) | Where it is here |
|---|---|---|
| No way to ask when nobody is there, also for subagents; a closed list of causes | deer-flow (MIT), superpowers (MIT) | I2, I3, I11 |
| The one who directs has no tool to write; what cannot be parsed is refused | openclaw (MIT); oh-my-openagent (Sustainable Use: only the idea) | H2, H36 |
| Turns, time and tokens from the start, warning, one last stretch to hand over | gemini-cli (Apache-2.0), deer-flow | H29 |
| A finish that has to be declared, one reminder; read from disk, because reading the conversation failed after a compaction | gemini-cli, hermes-agent (MIT) | H30 |
| A loop is call plus result, cycles included. Looking only at the command stopped good work there | deer-flow, gemini-cli | H31 |
| Children at once, in total and in depth | openclaw, deer-flow | H32 |
| The check is frozen when the work is given | hermes-agent | H33 |
| Each role reads its own text. Workers with the text of the one who directs started the whole flow again | orca (MIT), superpowers | H34 |
| Invented projects, repetitions and a pass mark for the text | orca, superpowers | H35 |
| The same stopped state is judged once | paperclip (MIT) | H25 |
| A default limit of correction rounds | superpowers | Not added: the budget and `max_carriers` already end it |

## Other changes

| Change | Taken | Superseded | Collides |
|---|---|---|---|
| `supervised-session-roles` | Records, marker, steps, the gate | SR1 (no integration or deployment), SR13 for the root, SR24 (who is outside) | `work_role`, `work_gate` |
| `supervisor-subprojects` | Declarations, membership, titles, queue scopes, exclusion | Isolation of the root, no closing across scopes | `census`, `closing`, `subprojects` |
| `unattended-never-blocks` | The «Mientras tanto» line, the order of the test | Presence as a door, age as a reason, decisions confirmed in the final batch | `ask_gate`, `deny`, the rule |
| `supervision-inventory` | «What is said is not progress», closed list of waits, owner and deadline as data | Nothing: it observes, this declares | Both add watcher lines; its `UNACCOUNTED` and `NOMISSION` must not announce the same session: a row with a mission id is this change's |
| `supervision-structure` (rejected) | The lessons of its refutation (D12) | — | None: this is not built on it |
| The sleeping-session setting (in progress) | `asleep.holds` and `asleep.lock` as the only test of «asleep by order» | — | `revival`: integrated after it; that branch is not edited |
| The closing census fix (in progress) | Its census | — | `census`, `closable`: after it |
| Independent acceptance, message triage, quiet turns, bounded background work | — | — | `hook`, `watch`, `lock`, `work_gate`, `vigilancia.md`: whoever lands second merges; the files this change deletes are announced to them first |
| Recovery of a hung supervisor | Its result: «gone» | — | None in code yet |

## Migration

Merging the source is not enough where a private overlay replaces skill files. In this order, by whoever installs:

1. Cut the overlay down to the policy file and the references that exist only there. Install. `skill-lint` measures the
   *installed* skill, so an overlay left in place fails.
2. Change the machine's own rules that say that the supervisor deploys, or that the supervisor and its questions session
   are never archived. The list is in `tasks.md`, 9.2.
3. Each live supervisor reloads, as with any change of the skill:
   - **Root:** runs `mission audit`. For each session, scope and lock without a mission it writes one with its finish, or
     closes it. Nothing is stopped to do this. It starts no session that was asleep, paused or waiting for approval.
   - **Supervisor of a scope, awake:** receives its mission from the root. If its work is finished it runs
     `release --handover` and rests; the root verifies and archives it. It does not rearm a watcher for guard.
   - **Asleep by order, or in a paused project:** nothing is sent. The root writes one line saying that it is left out.
   - **Session with a feature in progress:** keeps its role and steps; the root writes its mission from its change.
   - **Replaced supervisors and helpers still open:** hand-over read, his messages there taken over, then archived.
   - **Resumes he approved that nobody delivered:** the root delivers them or gives the mission to another carrier.
4. Costly wakes keep their approval. A supervisor that would be expensive to wake gets its mission written and is not woken:
   the root hands over from disk and asks for approval only if something is not on disk.

## Risks

| Risk | Answer |
|---|---|
| The root, forbidden to act, leaves a project stuck when nobody can carry a mission | Orphan and unassigned missions hold its turn and are signalled; the carrier can always be a subagent |
| Sessions learn to fill in a reason to get their dialog | The proofs that can be checked are checked against the transcript (panel, his words); the rest shows in the measure of I10 |
| A needed question is denied (8 % in D15) | The denial names the reasons, the item goes back once with what it lacks, and the default holds meanwhile |
| The control of questions breaks and he hears nothing | The log keeps each question and the round of the root shows them; the message of the turn can still say it |
| The control of the root breaks and it cannot work | The way out of D11, tried with the control broken |
| A budget stops good work | Its limits come from F25, it is warned before, it saves and hands over, and the root can extend it twice; features are only warned until there is data |
| The trials with agents spend too much | Estimate first, a cap, never in a suite or a workflow |
| A wrong «no progress» kills good work | Long waits are declared; reassigning saves the work first; three steps, two rounds |
| More wakes, more tokens | One line per finding and round; the root does not wake to grant what the code can refuse; the text it has to read has a limit |
| Archiving loses something | Same conditions as closing today, plus hand-over; archiving is undone with `unarchive_session` |
| The subagent shares the plan window with the root | Brief by path, short report; its context is its own |
| A project declares its deployment badly and the gate does not see it | `deploy_commands` is declared; the text forbids it too; shown as «not enforced» when empty |

## Settled from written sources

Nothing is left for the developer. Each choice, its source and how to undo it:

| Choice | Source | To undo |
|---|---|---|
| The questions session is archived with nothing to ask | His specification: only the root is permanent | Keep it open and asleep |
| Work without an order is asked for its reason once, then stopped with everything kept | His specification, point 3, and that nothing is lost | Stop at once |
| The root cannot integrate or deploy, not even with an order typed in its session | His specification, point 1: it executes nothing | `hierarchy: off` |
| Decisions already taken are told, not confirmed | His criterion for interrupting, newer than the rule of the final batch. He changed 21 of 125, so the page says how | Restore point 5 of the batch |
| Age does not bring a question forward | Same criterion | `ask_due_after_h` |
| The test also holds without a supervisor | The rule of unattended work: every session, supervised or not | A key per project, approved by its owner |
| His value of `dialog_presence_min` stays | He set it; D15 shows that the reason makes it unnecessary | — |
| On an error the dialog is denied, also when he is present | Interrupting needs a reason, and an error is not one | `ASK_GATE=off` |
| A support mission stops at its budget and a feature is only warned | Data of a week for the first, none for the second | `budget_warn_only`, and the limits |
| Times of the ladder (60, 30 and 30 min, 3 carriers), `idle_wakes_max` 5, `takeover_min` 15, limits of subagents | Nothing written: a working value, to adjust with the first weeks of data | Keys of the configuration |
