"""Machine-queue fairness (design D11-D12): repository streaks, the recorded way out of a stalled queue (`queue-exit`),
the decision of the project that holds every slot (`slot-decision`) and the Stop checks that ask for them.

Nothing here moves a ticket, changes a weight or stops a job: it only makes a supervisor answer, in a record, what it
does about a queue that does not move. Arrival order and memory admission stay `heavy-job`'s.

State, all under <home>/queue/: `streaks.json` (machine-wide: per pool, the repository holding every slot and since
when), `<key>.records.json` (the exits and decisions of a project) and `<key>.cache.json` (what the watcher found
owing, for the hooks, which must not run `heavy-job`)."""
import json
import os
import time

from . import settings, util

QUEUE_EXITS = ('cloud', 'other-work', 'park')
DECISIONS = ('continue', 'yield', 'cloud', 'stop-own')
MIN_REASON = 20
CACHE_FRESH_S = 15 * 60
HEAVY_POLL_S = 60


def qdir():
    return os.path.join(util.home(), 'queue')


def path_of(key, name):
    return os.path.join(qdir(), f'{key}.{name}.json')


def compact(seconds):
    """`12h25m`, `45m`: a duration with no spaces, for one field of a signal line."""
    seconds = max(0, int(seconds or 0))
    if seconds >= 3600:
        return f'{seconds // 3600}h{seconds % 3600 // 60:02d}m'
    return f'{seconds // 60}m'


def repo_of(cwd, cache):
    """The repository a working directory belongs to: its git common dir (so every worktree of a repository is one),
    else the directory itself. None for no directory at all."""
    from . import projects
    if not isinstance(cwd, str) or not cwd:
        return None
    real = os.path.realpath(cwd)
    if real not in cache:
        cache[real] = (projects.common_dir_of(real) if os.path.isdir(real) else None) or real
    return cache[real]


# ---------------------------------------------------------------- streaks

def pool_all_repo(pool, cache):
    """(repository, holders) when ONE repository holds every slot of the pool, else (None, []). The slots of
    `heavy-job status --json` decide; a state without them is read from the jobs and their weights."""
    count = pool.get('slot_count')
    if not isinstance(count, int) or count < 1:
        return None, []
    slots = pool.get('slots')
    if isinstance(slots, list) and len(slots) >= count:
        held = [e.get('holder') for e in slots if isinstance(e, dict) and e.get('held')]
        full = len(held) >= count
    else:
        held = [j for j in pool.get('jobs') or [] if isinstance(j, dict)]
        full = sum(j.get('weight') if isinstance(j.get('weight'), int) and j['weight'] > 0 else 1
                   for j in held) >= count
    if not full or any(not isinstance(h, dict) for h in held):
        return None, []
    repos = {repo_of(h.get('cwd'), cache) for h in held}
    if len(repos) != 1 or None in repos:
        return None, []
    return repos.pop(), held


def pool_streak(pool_name, pool, cache, now):
    """(repository, seconds) the repository that holds every slot of the pool has held them; (None, 0) when none does."""
    repo, held = pool_all_repo(pool, cache)
    if repo is None:
        return None, 0
    return repo, update_streak(pool_name, repo, held, now) or 0


def update_streak(pool_name, repo, holders, now):
    """Seconds the repository `repo` has held every slot of `pool_name` (None when nobody does). A streak goes on while
    a poll finds the repository holding everything again within `streak_gap_s` (plus one poll, because the gap can lie
    anywhere between two polls); otherwise a new one starts at the earliest start of the current holders."""
    from . import lock as lock_mod
    if repo is None:
        return None
    path = os.path.join(qdir(), 'streaks.json')
    started = [util.num(h.get('started_ts')) for h in holders if util.num(h.get('started_ts')) is not None]
    with lock_mod.Store():
        data = util.read_json(path, {})
        data = data if isinstance(data, dict) else {}
        cur = data.get(pool_name) if isinstance(data.get(pool_name), dict) else None
        if cur and cur.get('repo') == repo and 0 <= now - (util.num(cur.get('last')) or 0) <= \
                settings.STREAK_GAP_S + HEAVY_POLL_S:
            cur['last'] = now
        else:
            cur = {'repo': repo, 'start': min(started) if started else now, 'last': now}
        cur['start'] = min(util.num(cur.get('start')) or now, now)
        data[pool_name] = cur
        util.write_json_atomic(path, data)
    return now - cur['start']


# ---------------------------------------------------------------- records

def read_records(key):
    data = util.read_json(path_of(key, 'records'), {})
    data = data if isinstance(data, dict) else {}
    return {kind: data.get(kind) if isinstance(data.get(kind), dict) else {} for kind in ('exits', 'decisions')}


def record_of(key, kind, job):
    rec = read_records(key)[kind].get(job)
    return rec if isinstance(rec, dict) and util.num(rec.get('at')) is not None else None


def renew_s(kind):
    return (settings.QUEUED_EXIT_RENEW_MIN if kind == 'exits' else settings.SLOT_DECISION_RENEW_MIN) * 60


def valid_record(key, kind, job, now=None):
    """The record of `job` while it holds (`queued_exit_renew_min` / `slot_decision_renew_min`), else None. A way out of
    the queue holds only while it is true."""
    now = time.time() if now is None else now
    rec = record_of(key, kind, job)
    if not rec or not 0 <= now - rec['at'] < renew_s(kind):
        return None
    return rec if kind != 'exits' or not limits_speak() or still_true(key, rec, now) else None


def limits_speak():
    """Whether the limits of background work refuse and tell, or only record (R16): until then an exit is as it was."""
    from .bounded import share
    return share.speaks()


def produces(sessions, cwd, now):
    """True when one of these sessions, or a helper of it, produced something not long ago (R8)."""
    from . import transcripts
    from .bounded import progress
    idle = settings.OTHER_WORK_IDLE_MIN * 60
    for session in sessions:
        main, helpers = transcripts.session_files(session, cwd)
        for path in ([main] if main else []) + helpers:
            seen = {}
            if now - util.file_mtime(path) <= idle:
                progress.thread(seen, path, now)
            if now - (seen.get('product') or 0) <= idle:
                return True
    return False


def still_true(key, rec, now):
    """False once the program no longer sees the way out: the cloud run ended, or nobody works on anything else.
    Fails open: what cannot be read keeps the record."""
    from . import waits
    try:
        if rec.get('exit') == 'cloud' and rec.get('checkout'):
            return waits.cloud_run_state(rec.get('run'), rec['checkout'], rec.get('base_key') or key) in ('queued', 'sent')
        return rec.get('who') is None or produces(rec['who'], rec.get('checkout'), now)
    except (Exception, SystemExit):
        return True


def launcher_of(job):
    """The CLI session that launched a queued job (a pid or a detached id), or None."""
    from . import stalls, waits
    if not str(job).isdigit():
        info = util.read_json(os.path.join(waits.detached_root(), str(job), 'job.json'), None)
        return info.get('session') if isinstance(info, dict) else None
    machine = stalls.Machine()
    return next((session for session, pid in machine.cli_pids.items() if int(job) in machine.snap.subtree(pid)), None)


def answering(args, job, checkout, now):
    """The sessions whose other work makes `other-work` or `park` true: the one named with `--by`, or the one that
    launched the job. Refused when none of them produces anything."""
    from . import census
    by = (getattr(args, 'by', None) or '').strip()
    launcher = None if by else launcher_of(job)
    who = census.session_aliases(by) if by else [launcher] if launcher else []
    if not produces(who, checkout, now):
        util.die(f'--exit {args.exit}: ni la sesión que lanzó el trabajo ni la de --by ha producido otra cosa en los '
                 f'últimos {settings.OTHER_WORK_IDLE_MIN} min; nombra con --by la sesión que sí trabaja, pásalo a la nube '
                 'o déjalo en la cola', 2)
    return who


def generation(key, kind, job):
    """Which renewal a job stands in: the time of its newest record (valid or expired), 0 before any."""
    rec = record_of(key, kind, job)
    return int(rec['at']) if rec else 0


def write_record(key, kind, job, rec):
    from . import lock as lock_mod
    with lock_mod.Store():
        data = read_records(key)
        data[kind][job] = rec
        util.write_json_atomic(path_of(key, 'records'), data)


def write_cache(key, owing, now):
    from . import lock as lock_mod
    with lock_mod.Store():
        util.write_json_atomic(path_of(key, 'cache'), dict(owing, time=now))


def read_cache(key, now=None):
    now = time.time() if now is None else now
    cache = util.read_json(path_of(key, 'cache'), None)
    if not isinstance(cache, dict) or now - (util.num(cache.get('time')) or 0) > CACHE_FRESH_S:
        return None
    return cache


# ---------------------------------------------------------------- Stop checks

def quiet(owner):
    """Paused projects and fallback episodes keep every session still: nothing is asked of them."""
    from . import providers
    return bool(providers.pause_of((owner or {}).get('checkout')) or providers.fallback_of(project=(owner or {}).get('checkout')))


def queue_block(owner, local, now=None):
    """Stop-hook reason while a queued job of the project has waited `queued_exit_after_min` with no valid way out. At
    most `waits_stop_blocks_max` blocks per (job, renewal). Fails open on anything unreadable."""
    from . import waits
    now = time.time() if now is None else now
    key = owner.get('key')
    if quiet(owner):
        return ''
    cache = read_cache(key, now)
    if cache is None:
        return ''
    for item in cache.get('stalls') or []:
        if not isinstance(item, dict) or not item.get('job') or valid_record(key, 'exits', item['job'], now):
            continue
        if not waits.bump(path_of(key, 'qblocks'), f'{item["job"]}#{generation(key, "exits", item["job"])}',
                          settings.WAITS_STOP_BLOCKS_MAX, now):
            continue
        job = item.get('detached') or item.get('pid')
        return (f'Antes de terminar el turno: el trabajo {item.get("pid")} de {owner.get("project")} lleva '
                f'{compact(item.get("waited_s"))} en la cola de la máquina y no hay una salida registrada. '
                f'Elige una y regístrala (vale {settings.QUEUED_EXIT_RENEW_MIN} min): '
                f'`~/.claude/scripts/supervisor-lock queue-exit --session {local} --job {job} --exit cloud --run <id>` '
                f'(la suite tiene receta en la nube y ya la pediste), `--exit other-work --reason "<qué sesión o '
                f'tarea lanzas mientras>"` o `--exit park --reason "<por qué se aparca y quién lo retoma>"` '
                f'(motivos de al menos {MIN_REASON} caracteres; las dos valen solo mientras la sesión que lanzó el trabajo, '
                f'o la que nombres con `--by`, produce otra cosa). No toca el orden de la cola.')
    return ''


def slot_block(owner, local, now=None):
    """Stop-hook reason while the project's job holds every slot (or is stalled) with others waiting and no valid
    `slot-decision`. Same bound and quiet rules as `queue_block`."""
    from . import waits
    now = time.time() if now is None else now
    key = owner.get('key')
    if quiet(owner):
        return ''
    cache = read_cache(key, now)
    if cache is None:
        return ''
    for item in cache.get('slots') or []:
        if not isinstance(item, dict) or not item.get('job') or valid_record(key, 'decisions', item['job'], now):
            continue
        if not waits.bump(path_of(key, 'sblocks'), f'{item["job"]}#{generation(key, "decisions", item["job"])}',
                          settings.WAITS_STOP_BLOCKS_MAX, now):
            continue
        job = item.get('detached') or item.get('pid')
        why = 'está parado' if item.get('stalled') else \
            f'lleva {compact(item.get("streak_s"))} con todos los huecos de su cola'
        return (f'Antes de terminar el turno: el trabajo {item.get("pid")} de {owner.get("project")} {why} mientras '
                f'esperan {item.get("waiting")} y no hay una decisión registrada. Decide y regístrala (vale '
                f'{settings.SLOT_DECISION_RENEW_MIN} min): `~/.claude/scripts/supervisor-lock slot-decision --session '
                f'{local} --job {job} --decision continue|yield|cloud|stop-own --reason "<por qué>"` (`yield` solo para '
                f'un trabajo lanzado con --resumable y con la cesión encendida; `cloud` necesita `--run <id>`; '
                f'`stop-own` se hace después con `heavy-job stop <id>`). No toca el orden de la cola.')
    return ''


# ---------------------------------------------------------------- the commands

def _owner_of(project, session):
    """The lock when `session` is the owner of the project's supervision, else None."""
    from . import lock as lock_mod
    with lock_mod.Store() as store:
        owner = store.read(project['key'])
    return owner if owner and owner.get('session_id') == session else None


def _check_reason(args, required=True):
    reason = (getattr(args, 'reason', None) or '').strip()
    if required and len(reason) < MIN_REASON:
        util.die(f'--reason must say what is done and why, at least {MIN_REASON} characters', 2)
    return reason


def _check_run(args, project):
    from . import waits
    run = (getattr(args, 'run', None) or '').strip()
    if not run:
        util.die('--run <cloud run id> is required with cloud: the suite must already be requested there', 2)
    state = waits.cloud_run_state(run, project.get('checkout'), project.get('base_key') or project['key'])
    if state is None:
        util.die(f'--run {run}: cloud-tests has no run with that id for this project (a run of another project does not count, or its ledger cannot be read)', 2)
    if state not in ('queued', 'sent') and limits_speak():
        util.die(f'--run {run}: that run is {state}, not queued or sent: it takes nothing off the queue', 2)
    return run


def _find(project, state, job, kind):
    """The queued ticket (`kind` 'queue') or the slot holder ('jobs') of the project that `job` (a pid or a detached
    id) names, or None."""
    from . import machine_queue
    view = machine_queue.project_view(project, state)
    for entry in view[kind]:
        item = entry['item']
        if str(item.get('pid')) == str(job) or (item.get('detached') and item.get('detached') == job):
            return entry
    return None


def cmd_queue_exit(args):
    from . import lock as lock_mod, projects, providers
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    owner = _owner_of(project, args.session)
    if owner is None:
        return lock_mod.not_owner(project['key'])
    if args.exit not in QUEUE_EXITS:
        util.die(f'--exit is one of {", ".join(QUEUE_EXITS)}', 2)
    run = _check_run(args, project) if args.exit == 'cloud' else ''
    reason = _check_reason(args, required=args.exit != 'cloud')
    entry = _find(project, providers.heavy_job_state(), args.job, 'queued')
    if entry is None:
        util.die(f'--job {args.job}: no job of this project waits in the machine queue with that pid or id', 2)
    now = time.time()
    who = None if args.exit == 'cloud' or not limits_speak() else answering(args, entry['job'], project.get('checkout'), now)
    write_record(project['key'], 'exits', entry['job'], {
        'exit': args.exit, 'run': run, 'reason': reason, 'session': owner.get('session_id'), 'at': now, 'who': who,
        'checkout': project.get('checkout'), 'base_key': project.get('base_key')})
    until = time.strftime('%H:%M', time.localtime(now + renew_s('exits')))
    print(f'QUEUE-EXIT {args.job} {args.exit} hasta {until}')
    return 0


def cmd_slot_decision(args):
    from . import lock as lock_mod, projects, providers
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    owner = _owner_of(project, args.session)
    if owner is None:
        return lock_mod.not_owner(project['key'])
    if args.decision not in DECISIONS:
        util.die(f'--decision is one of {", ".join(DECISIONS)}', 2)
    state = providers.heavy_job_state()
    entry = _find(project, state, args.job, 'holders')
    if entry is None:
        util.die(f'--job {args.job}: no job of this project holds a slot with that pid or id '
                 f'(a job of another repository is not decided here)', 2)
    reason = _check_reason(args)
    run = _check_run(args, project) if args.decision == 'cloud' else ''
    item = entry['item']
    if args.decision == 'yield':
        yield_cfg = (state or {}).get('yield') if isinstance((state or {}).get('yield'), dict) else {}
        if not item.get('resumable') or not yield_cfg.get('enabled'):
            util.die('yield is only for a job launched with --resumable while the owner has turned the yield on '
                     '(heavy-job config `yield.enabled`); this one is not', 2)
    now = time.time()
    write_record(project['key'], 'decisions', entry['job'], {
        'decision': args.decision, 'run': run, 'reason': reason, 'session': owner.get('session_id'), 'at': now})
    until = time.strftime('%H:%M', time.localtime(now + renew_s('decisions')))
    print(f'SLOT-DECISION {args.job} {args.decision} hasta {until}')
    return 0
