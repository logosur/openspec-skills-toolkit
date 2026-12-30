"""Jobs of a project that wait in, or hold, the machine queue."""
import os
import time

from . import census, cloud, detectors, fairness, projects, providers, settings, subprojects, util


QUEUED_AFTER_S = 20 * 60       # a job of the project waiting this long in the machine queue
QUEUED_REANNOUNCE_S = settings.QUEUED_REANNOUNCE_MIN * 60   # config `queued_reannounce_min`
SLOTHELD_AFTER_S = 60 * 60     # a job of the project holding a slot this long while others queue
SLOTHELD_REANNOUNCE_S = settings.SLOTHELD_REANNOUNCE_MIN * 60   # config `slotheld_reannounce_min`
HEAVY_POLL_S = 60
QUEUED_EXIT_AFTER_S = settings.QUEUED_EXIT_AFTER_MIN * 60   # config `queued_exit_after_min`
SLOT_DECISION_AFTER_S = settings.SLOT_STREAK_DECISION_MIN * 60   # config `slot_streak_decision_min`


def proc_cwd(pid):
    try:
        return os.readlink(f'/proc/{int(pid)}/cwd')
    except (OSError, ValueError, TypeError):
        return None


def vitals_fields(job):
    """` vitals=<verdict> cpu=<n>% rss=<n>GiB output=<age>` from the `vitals` of a holder in heavy-job's JSON, the only
    liveness the supervision states about a job: it comes from the job's whole process tree and its output, never from
    the parent process alone. A holder without vitals (an older heavy-job) says `vitals=unknown`."""
    v = job.get('vitals') if isinstance(job.get('vitals'), dict) else {}
    parts = [f' vitals={v.get("verdict") if v.get("verdict") in ("progressing", "stalled") else "unknown"}']
    if util.num(v.get('tree_cpu_pct')) is not None:
        parts.append(f'cpu={round(v["tree_cpu_pct"])}%')
    if util.num(v.get('tree_rss_kib')) is not None:
        parts.append(f'rss={v["tree_rss_kib"] / 1048576:.1f}GiB')
    if util.num(v.get('output_age_s')) is not None:
        parts.append('output=' + util.span(v['output_age_s']).replace(' ', ''))
    return ' '.join(parts)


def job_key(item):
    """The name a job is recorded under: its detached id (it survives a re-queue), else its pid."""
    return str(item.get('detached') or item.get('pid'))


def project_view(project, state, now=None, streaks=False):
    """What the machine queue says about the project, per pool. `queued` and `holders` list the project's own jobs as
    {'job', 'item', 'waited'|'held', 'pool', 'ahead'}; `waiting` is every waiter of every pool (legacy shape);
    `pools[name]` has the pool's waiters, its holders, the repository that holds every slot (if one does) and, with
    `streaks`, how long it has (this writes the machine-wide streak file)."""
    now = time.time() if now is None else now
    in_repository = projects.project_dir_matcher(project)
    in_scope = subprojects.cwd_scope_fn(project)

    def match(cwd):
        return bool(in_repository(cwd)) and in_scope(cwd)
    repos = {}
    view = {'queued': [], 'holders': [], 'slots_text': [], 'waiting': [], 'pools': {}}
    for name, pool in (('cpu', state), ('light', state.get('light') or {})):
        info = {'waiting': [], 'holders': [], 'repo': None, 'streak_s': 0, 'pool': pool}
        view['pools'][name] = info
        for index, q in enumerate(pool.get('queue') or []):
            waited = now - (util.parse_ts(q.get('queued')) or now)
            info['waiting'].append((q, waited))
            view['waiting'].append((q, waited))
            if match(q.get('cwd') or proc_cwd(q.get('pid'))):
                view['queued'].append({'job': job_key(q), 'item': q, 'waited': waited, 'pool': name, 'ahead': index})
        for j in pool.get('jobs') or []:
            held = now - (util.num(j.get('started_ts')) or util.parse_ts(j.get('started')) or now)
            alive = census.pid_alive(j.get('pid'))
            info['holders'].append((j, held))
            view['slots_text'].append(
                f'hueco {",".join(str(s) for s in j.get("shown_slots") or j.get("slots") or [])} '
                f'«{(j.get("label") or "-")[:60]}» de {j.get("project") or "?"} desde hace {util.span(held)}'
                f'{vitals_fields(j)}{"" if alive else " (SU PROCESO NO EXISTE)"}')
            if match(j.get('cwd')):
                view['holders'].append({'job': job_key(j), 'item': j, 'held': held, 'pool': name})
        if streaks:
            info['repo'], info['streak_s'] = fairness.pool_streak(name, pool, repos, now)
        else:
            info['repo'] = fairness.pool_all_repo(pool, repos)[0]
    view['repos'] = repos
    return view


def yield_note(job):
    """` yield-late` when the runner asked this job to yield its slots and it has not, past the grace."""
    return ' yield-late' if job.get('yield_late') else ''


def heavy_job_items(project, state, now=None):
    """Queue and slot facts of the project: ([queued], [long holders], text of the slots, [waiting]) from heavy-job's
    JSON, each queued or held job as (item, seconds)."""
    view = project_view(project, state, now)
    return ([(e['item'], e['waited']) for e in view['queued']], [(e['item'], e['held']) for e in view['holders']],
            view['slots_text'], view['waiting'])


def project_job_queued(project, state=None, now=None):
    """True when a job of the project waits in the machine queue and the supervisor has not been told to act on it: it
    has waited less than `queued_exit_after_min`, or has a valid `queue-exit` record. Fails safe: without heavy-job,
    or when its answer cannot be read, False."""
    state = providers.heavy_job_state() if state is None else state
    if not isinstance(state, dict):
        return False
    now = time.time() if now is None else now
    try:
        return any(e['waited'] < QUEUED_EXIT_AFTER_S or fairness.valid_record(project['key'], 'exits', e['job'], now)
                   for e in project_view(project, state, now)['queued'])
    except Exception as error:
        detectors.failed(error)
        return False


def holder_note(cwd):
    """` holder paused` / ` holder unsupervised` for the job that holds the slots, from its working directory: the
    waiting supervisor cannot count on that project answering for it."""
    if not isinstance(cwd, str) or not cwd:
        return ''
    if providers.pause_of(cwd) or providers.fallback_of(project=cwd):   # in a fallback episode no session answers either
        return ' holder paused'
    from . import lock as lock_mod
    locks = [lock for lock in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(lock)]
    return '' if lock_mod.lock_containing(cwd, locks) else ' holder unsupervised'


def heavy_events(project, state, now=None):
    """`QUEUED` for a job of the project waiting > QUEUED_AFTER_S, with who holds the slots; `QUEUESTALL` when it has
    waited `queued_exit_after_min` with no valid way out recorded; `SLOTHELD` for a job of the project holding a slot >
    SLOTHELD_AFTER_S while others queue, or owing a decision. Persisted once-per-item announcements; what is owed is
    also written for the Stop hooks (fairness.write_cache)."""
    if not state:
        return []
    now = time.time() if now is None else now
    key = project['key']
    view = project_view(project, state, now, streaks=True)
    slots = '; '.join(view['slots_text']) or 'ninguno ocupado'
    items = []
    stalls, owed = [], []
    for entry in view['queued']:
        q, waited = entry['item'], entry['waited']
        if waited >= QUEUED_AFTER_S:
            items.append((f'Q{q.get("pid")}@{q.get("queued")}',
                          f'QUEUED pid={q.get("pid")} {util.span(waited)} en cola, puesto {q.get("position")} '
                          f'«{(q.get("label") or "-")[:60]}» — huecos: {slots}'))
        if waited >= QUEUED_EXIT_AFTER_S and not fairness.valid_record(key, 'exits', entry['job'], now):
            pool = view['pools'][entry['pool']]
            lead = max(pool['holders'], key=lambda pair: pair[1])[0] if pool['holders'] else {}
            stalls.append({'job': entry['job'], 'pid': q.get('pid'), 'detached': q.get('detached'),
                           'waited_s': int(waited)})
            items.append((f'X{entry["job"]}@{q.get("queued")}#{fairness.generation(key, "exits", entry["job"])}',
                          f'QUEUESTALL {q.get("pid")} {util.span(waited)} pos={q.get("position")} '
                          f'ahead={entry["ahead"]} holder=«{(lead.get("label") or "-")[:60]}» of '
                          f'{lead.get("project") or "?"} streak={fairness.compact(pool["streak_s"])} '
                          f'vitals={(lead.get("vitals") or {}).get("verdict") if (lead.get("vitals") or {}).get("verdict") in ("progressing", "stalled") else "unknown"}'
                          f'{holder_note(lead.get("cwd"))}'))
    for entry in view['holders']:
        j, held = entry['item'], entry['held']
        pool = view['pools'][entry['pool']]
        waiting = pool['waiting']
        stalled = (j.get('vitals') or {}).get('verdict') == 'stalled'
        if not waiting:
            # Nobody queues behind it, so no decision is owed and nothing is asked of the holder: a job that holds a
            # slot and is stalled by heavy-job's own constants is only reported to its project's supervisor.
            if stalled and not (providers.pause_of(j.get('cwd')) or providers.fallback_of(project=j.get('cwd'))):
                # its own announcement key: when somebody queues later, the line that owes a decision is not held back
                # by the 120 min that this informative one was announced for
                items.append((f'S{j.get("pid")}@{j.get("started")}#{fairness.generation(key, "decisions", entry["job"])}:idle',
                              f'SLOTHELD pid={j.get("pid")} {util.span(held)} con hueco «{(j.get("label") or "-")[:60]}»'
                              f'{vitals_fields(j)}{yield_note(j)} waiting=0 sin nadie en cola: parado, revisarlo '
                              f'(informativo: no se registra decisión; no se para ni se reordena nada)'))
            continue
        mine_repo = fairness.repo_of(j.get('cwd'), view['repos'])
        everything = pool['repo'] is not None and pool['repo'] == mine_repo
        streak = pool['streak_s'] if everything else 0
        paused = bool(providers.pause_of(j.get('cwd')) or providers.fallback_of(project=j.get('cwd')))
        needs = not paused and ((everything and streak >= SLOT_DECISION_AFTER_S) or stalled)
        if held < SLOTHELD_AFTER_S and not needs:
            continue
        record = fairness.valid_record(key, 'decisions', entry['job'], now)
        if needs and not record:
            owed.append({'job': entry['job'], 'pid': j.get('pid'), 'detached': j.get('detached'),
                         'waiting': len(waiting), 'streak_s': int(streak), 'stalled': stalled})
        others = [(q, w) for q, w in waiting if not any(q is mine['item'] for mine in view['queued'])]
        names = '; '.join(f'«{(q.get("label") or "-")[:40]}» de {q.get("project") or "?"} ({util.span(w)})'
                          for q, w in (others or waiting)[:4])
        oldest = max(w for _, w in waiting)
        decision = f' decision={record["decision"]}' if record else (' decision=needed' if needs else '')
        items.append((f'S{j.get("pid")}@{j.get("started")}#{fairness.generation(key, "decisions", entry["job"])}',
                      f'SLOTHELD pid={j.get("pid")} {util.span(held)} con hueco «{(j.get("label") or "-")[:60]}»'
                      f'{vitals_fields(j)}{yield_note(j)} streak={fairness.compact(streak)} all={"yes" if everything else "no"} '
                      f'waiting={len(waiting)} oldest={fairness.compact(oldest)}{decision} '
                      f'mientras esperan {len(waiting)}: {names}'))
    try:
        fairness.write_cache(key, {'stalls': stalls, 'slots': owed}, now)
    except Exception:
        util.hook_log('wait-errors.log', 'fairness cache: could not be written')
    reannounce = {'Q': QUEUED_REANNOUNCE_S, 'X': QUEUED_REANNOUNCE_S, 'S': SLOTHELD_REANNOUNCE_S}
    lines = []
    for prefix in ('Q', 'X', 'S'):
        lines += cloud.announce_once(key, 'heavy-' + prefix, [i for i in items if i[0].startswith(prefix)],
                                     reannounce[prefix], now)
    return lines
