"""The limits of background work: how old a piece of work may get, what counts as progress, and what closes a case.

`reviews` asks the session that launched a task. This module decides what an answer can and cannot do:

- the age belongs to the goal (project and command, or assignment of a helper), not to the process: no review resets it,
  and a try that was cut adds up with the next one, whichever session launches it and whatever its label;
- past its limit a task has to end, move to the cloud or be parked while its session really works. A running test has the
  time declared for it, and more time is given only for progress that this module measured;
- a sentence never closes a case. Work that was killed stays open until its replacement is seen, or somebody writes why
  nobody needs it.

The ledger of a project (`reviews/goals-<key>.json`) keeps the goals. See the change `bound-background-work`."""
import contextlib
import hashlib
import io
import json
import os
import re
import zlib

from . import human_turns, reviews, settings, stalls, transcripts, util, waits

GONE_S = 5 * 60                 # how long the notice of the end of a task may take to be written
SEEN_S = 5 * 60                 # a task seen this recently is alive; a test seen this recently still is one
START_SLACK_S = 60
HORIZON_S = 2 * 3600
SEARCH_BYTES = 8 * 1024 * 1024
OUTPUT_BYTES = 256 * 1024
LINES_KEPT = 400
SAME_ERROR = 3
CLOUD_ALIVE = ('queued', 'sent')
EXITS = ('cloud', 'park', 'replaced', 'not-needed')
KILLED = stalls.QUEUE_EXITS + (124,)            # never got its turn, or `timeout` stopped it; from 128 on, a signal
STATUS = re.compile(rb'<status>(\w+)</status>')
CODE = re.compile(rb'exit code (\d+)', re.I)
QUEUE_WRAPPER = re.compile(r'^\S*heavy-job["\']?\s+(?:run|hold)\b.*?\s--\s+', re.S)
WRAPPER = re.compile(r'^(?:(?:timeout|nice|nohup|setsid|env|stdbuf)\s+(?:-\S+\s+)*(?:\d+[smhd]?\s+)?|\w+=\S*\s+)')
REDIRECT = re.compile(r'\s*(?:\d?>{1,2}\s*&?\s*\S+|&\s*$)')
COUNTER = re.compile(r'(?<![\d/.])(\d{1,7})\s*(?:/|of|de)\s*(\d{1,7})(?![\d/])|(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?%')
STUCK = re.compile(r'\b(?:error|fail(?:ed|ure)?|retry(?:ing)?|attempt|timed? ?out|waiting|refused|denied|reintent\w*|'
                   r'esperando|queued?|cola|puesto|position)\b', re.I)
# orders that only leave a note or look at the machine: never the work of a session
NOTES = re.compile(r'^\S*(?:supervisor-lock|vault-search|ask-queue|cloud-tests|heavy-job["\']?\s+(?!run\b|hold\b))')
HOOK_TURN = ('Stop hook feedback', '<task-notification>\n<summary>Stop hook feedback')
_KEYS, _ADVANCES, _AWAKE, _QUIET = {}, {}, {}, {}


def limit_s():
    return settings.TASK_HARD_LIMIT_MIN * 60


# ---------------------------------------------------------------- the ledger of a project

def key_of(cwd):
    """The key of the project of a folder; a folder outside any project is its own."""
    from . import projects
    here = os.path.realpath(cwd or os.getcwd())
    if here not in _KEYS:
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                _KEYS[here] = projects.resolve(here)['key']
        except SystemExit:
            _KEYS[here] = 'folder-' + hashlib.sha1(here.encode()).hexdigest()[:12]
    return _KEYS[here]


@contextlib.contextmanager
def ledger(cwd, now):
    """{goal: {cuts, told, n, live, at}} of the project of `cwd`, saved at the end."""
    with reviews.State('goals-' + key_of(cwd)) as data:
        goals = data['goals'] = {k: g for k, g in (data.get('goals') or {}).items()
                                 if isinstance(g, dict) and now - (g.get('at') or 0) < settings.GOAL_MEMORY_MIN * 60}
        yield goals


def goal_of(task):
    """What a task is for, without what changes from one try to the next: folder, label, wrapper, numbers."""
    if task['type'] == 'agent':
        return 'agent ' + reviews.alike(task['title']) if task['title'] else ''
    command = task['commands'][0][1]
    wait = waits.parse_wait(command)
    named = sorted([*wait['jobs'], *wait['runs']]) if wait else []
    if named:
        return 'wait ' + ' '.join(named)
    text, before = stalls.LEAD.sub('', command) or command, None
    while text != before:
        before, text = text, WRAPPER.sub('', QUEUE_WRAPPER.sub('', text, count=1), count=1)
    return reviews.alike(REDIRECT.sub('', text))


# ---------------------------------------------------------------- progress

def read_output(rec, path, now):
    """Bring `rec` up to date with what a task wrote. Only a line never seen before advances; a counter that stays where
    it was, an error and a word about waiting do not, whatever comes with them."""
    try:
        size = os.stat(path).st_size
        begin = rec.get('pos') or 0
        begin = 0 if size < begin else begin
        with open(path, 'rb') as fh:
            fh.seek(max(begin, size - OUTPUT_BYTES))
            text = fh.read(OUTPUT_BYTES).decode('utf-8', 'replace')
    except OSError:
        return
    rec.update(pos=size, readable=True)
    seen, best = rec.setdefault('lines', []), rec.setdefault('counters', {})
    for line in re.split(r'[\r\n]+', text):
        moved, counted = False, False
        for done, total, share in COUNTER.findall(line):
            value, name = (float(share), '%') if share else (int(done), total)
            if share or value <= int(total):
                counted = True
                if value > best.get(name, -1):
                    best[name], moved = value, True
        if not line.strip() or STUCK.search(line):
            continue
        mark = zlib.crc32(reviews.alike(line).encode())
        if moved or (not counted and mark not in seen):
            rec['advanced'] = now
        if mark not in seen:
            seen.append(mark)
    del seen[:-LINES_KEPT]


def output_of(task):
    """The file that tells what a command, or the job it waits for, has done; '' when nobody can read it."""
    wait = waits.parse_wait(task['commands'][0][1])
    for job in wait['jobs'] if wait else ():
        return os.path.join(waits.detached_root(), job, 'log')
    return task['output']


def advance(path, now, main=False):
    """When a thread last got further, or None: a file written or an order that did work and ended. The same order again
    with nothing in between, and anything done while the same error keeps coming back, is not further."""
    sig = (util.file_mtime(path), os.path.getsize(path) if os.path.exists(path) else 0)
    hit = _ADVANCES.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    newest, last = (stalls.scan(path, now, main=main) or {}).get('progress'), None
    if newest is not None:
        orders, error, times = set(), '', 0
        for call in reversed(stalls.scan(path, now, main=main, since=newest - HORIZON_S, whole=True)['every']):
            failed = reviews.alike(call['error'])
            if failed:
                times = times + 1 if failed == error else 1
                error = failed
            elif call['done'] and call['name'] == 'Bash' and call['kind'] == 'work':
                error, times = '', 0
            if not call['done'] or times >= SAME_ERROR or NOTES.match(stalls.LEAD.sub('', call['command'])):
                continue
            order = reviews.alike(call['command'])
            if call['name'] == 'Bash' and order in orders:
                continue
            orders = orders | {order} if call['name'] == 'Bash' else set()
            last = max(last or 0, call['done'])
    _ADVANCES[path] = (sig, last)
    return last


def worked(session, cwd, now, but=''):
    """When a session, or a helper of it, last got further, leaving out the task `but`; 0 for never."""
    main, subs = transcripts.session_files(session, cwd)
    paths = [(p, p == main) for p in [main, *subs] if p and now - util.file_mtime(p) < HORIZON_S
             and os.path.basename(p) != f'agent-{but}.jsonl']
    found = [advance(p, now, first) or 0 for p, first in paths]
    data = util.read_json(reviews.base_path(session) + '.json', {})
    tasks = data.get('tasks') if isinstance(data, dict) else None
    found += [rec.get('advanced') or 0 for name, rec in (tasks or {}).items() if name != but and isinstance(rec, dict)]
    return max(found, default=0)


def works_now(session, cwd, now, but='', since=0):
    last = worked(session, cwd, now, but)
    return last >= since and now - last < settings.OTHER_WORK_IDLE_MIN * 60


# ---------------------------------------------------------------- how a task ended

def ending(session, cwd, name):
    """('result' | 'cut', when) from the notice the CLI writes at the end of a task, or (None, None) without one."""
    main, subs = transcripts.session_files(session, cwd)
    mark = f'<task-id>{name}</task-id>'.encode()
    for path in ([main] if main else []) + sorted(subs, key=util.file_mtime, reverse=True)[:5]:
        seen = 0
        for line in human_turns.iter_lines_reverse(path):
            seen += len(line)
            if seen > SEARCH_BYTES:
                break
            at = line.find(mark)
            if at < 0:
                continue
            text = line[at:line.find(b'</summary>', at)]
            status, code = STATUS.search(text), CODE.search(text)
            status, code = status and status.group(1).decode(), code and int(code.group(1))
            cut = status in ('stopped', 'killed') or (status == 'failed' and code is None) or (
                code is not None and (code in KILLED or code >= 128))
            return ('cut' if cut else 'result'), transcripts._line_ts(line)
    return None, None


def settle(state, found, session, cwd, now, goals):
    """What became of the tasks that are no longer alive: one that ended by itself closes its goal; one that was cut adds
    its time to the goal and, if somebody had been asked about it, stays as an open case."""
    alive = {t['id'] for t in found}
    gone, cases = state.setdefault('gone', {}), state.setdefault('cases', {})
    for name, rec in state['tasks'].items():
        if name not in alive and rec.get('asked'):
            gone[name] = dict(rec, left=now)
    for name, rec in list(gone.items()):
        how, at = ending(session, cwd, name)
        if how is None and rec.get('path'):
            how = 'result' if (stalls.scan(rec['path'], now) or {}).get('ended') else None
        if how is None and now - rec['left'] < GONE_S:
            continue
        del gone[name]
        if how == 'result' or (how is None and ':' in name):    # a command without a task id leaves no notice
            goals.pop(rec['goal'], None)
            continue
        cut(goals, rec, at or rec['sample'][0], now)
        if (rec.get('due') or rec.get('open')) and (rec.get('exit') or {}).get('way') != 'cloud':
            cases[name] = {'title': rec.get('title') or name, 'goal': rec['goal'], 'asked': rec['asked'], 'cut': at or rec['left'],
                           'due': now}
    for name, case in list(cases.items()):
        live = (goals.get(case['goal']) or {}).get('live') or {}
        again = any(t['goal'] == case['goal'] for t in found) or (
            live.get('id') != name and now - (live.get('at') or 0) < SEEN_S and live.get('start', 0) >= case['cut'] - START_SLACK_S)
        if again or now - case['cut'] > settings.GOAL_MEMORY_MIN * 60:
            del cases[name]


def cut(goals, rec, at, now):
    goal = goals.setdefault(rec['goal'], {})
    goal['cuts'] = (goal.get('cuts') or [])[-49:] + [[at, max(0, at - rec['began'])]]
    goal['at'] = now


def bury(session, cwd, now):
    """The process of a session is over: what it had alive was cut, and whoever goes on with it takes over the age."""
    if not os.path.exists(reviews.base_path(session) + '.json'):
        return
    with reviews.State(session) as state:
        if not state['tasks']:
            return
        with ledger(cwd, now) as goals:
            for rec in state['tasks'].values():
                if rec.get('asked'):
                    cut(goals, rec, rec['sample'][0], now)
        state['tasks'] = {}


# ---------------------------------------------------------------- the clocks of one session

def measure_all(session, cwd, state, found, now, machine, goals):
    """Age, limit and progress of the live tasks, and the open cases of the ones that were cut, as more tasks."""
    for task in found:
        rec, task['goal'] = task['rec'], goal_of(task)
        begin = max(task['start'], rec.get('run') or 0)
        goal = goals.setdefault(task['goal'], {})
        cuts = [c for c in goal.get('cuts') or [] if c[0] <= begin + START_SLACK_S]
        asked = begin - sum(c[1] for c in cuts)
        if task['type'] == 'agent':
            rec.update(path=task['thread']['path'], readable=True, advanced=advance(task['thread']['path'], now) or 0)
        else:
            read_output(rec, output_of(task), now)
        if task['testing']:
            rec['ran'] = rec.get('ran') or (now if rec.get('asked') else begin)
            rec['tested_at'] = now
        rec.update(goal=task['goal'], title=task['title'], began=begin, asked=asked)
        goal.update(at=now, live={'session': session, 'id': task['id'], 'start': begin, 'at': now})
        task.update(tries=len(cuts) + 1, asked=asked, service=serves(task, machine, now),
                    own=now - (rec['ran'] - (begin - asked) if task['testing'] else asked))
    settle(state, found, session, cwd, now, goals)
    for task in found:
        rec = task['rec']
        was = now - (rec.get('tested_at') or 0) <= SEEN_S
        expect = rec.get('expect') or {}
        task['limit'] = expect['min'] * 60 if expect and (not expect['testing'] or was) else limit_s()
        task['declared'] = task['limit'] != limit_s()
        task['over'] = task['own'] >= task['limit'] or (not task['service'] and now - task['asked'] >= settings.TASK_MAX_MIN * 60)
        task['out'] = bool(rec.get('exit')) and holds(rec['exit'], session, cwd, now, task['id'])
        if task['out']:
            task['over'] = False
        else:
            rec.pop('exit', None)
    return found + [{'id': name, 'type': 'cut', 'title': case['title'], 'goal': case['goal'], 'start': case['asked'], 'commands': [],
                     'asked': case['asked'], 'tries': len((goals.get(case['goal']) or {}).get('cuts') or [0]), 'rec': case,
                     'testing': False, 'service': False, 'out': False, 'declared': False, 'limit': limit_s(),
                     'over': now - case['asked'] >= limit_s()} for name, case in state['cases'].items()]


def serves(task, machine, now):
    if task['type'] != 'command' or task['testing']:
        return False
    pid, command = task['commands'][0]
    found = stalls.process_state(machine.snap.subtree(pid), machine, now)
    return bool(stalls.SERVICES.search(command) or (found and found[0] == 'service'))


def due(task, now):
    """Whether somebody has to look at a task now, whatever was answered before."""
    rec = task['rec']
    if task['out']:
        return False
    if task['over'] or rec.get('open') or task['type'] == 'cut':
        return True
    if task['testing'] or (task['service'] and task['declared']):
        return False
    return now - max(task['asked'], rec.get('reviewed') or 0) >= reviews.limit_s()


# ---------------------------------------------------------------- the ways out

def holds(way, session, cwd, now, but=''):
    """Whether a recorded way out is still true: the cloud run is in flight, or the session goes on working."""
    if way['way'] == 'cloud':
        return waits.cloud_run_state(way['run'], cwd) in CLOUD_ALIVE
    return 0 <= now - way['at'] < settings.QUEUED_EXIT_RENEW_MIN * 60 and works_now(session, cwd, now, but)


def take_exit(args, task, tasks, session, cwd, goals, now):
    """Try the way out of `args`: '' when it is recorded, else why not."""
    way, cutoff = args.exit, task['type'] == 'cut'
    if way in ('replaced', 'not-needed'):
        if not cutoff:
            return f'{task["id"]} sigue viva: párala antes, y di después qué la sustituye o por qué no hace falta'
        if way == 'not-needed':
            return 'di en --reason por qué ya no hace falta, con palabras que solo sirvan para esta tarea' \
                if reviews.vague(args.reason or '') else ''
        return follow(task, args.by or '', tasks, cwd, goals, now)
    if cutoff:
        return 'se cortó: hace falta --exit replaced --by <lo que la sustituye>, o --exit not-needed --reason "<por qué>"'
    entry = {'way': way, 'run': args.run or '', 'at': now}
    if not holds(entry, session, cwd, now, task['id']):
        return (f'la ejecución {args.run or "(falta --run)"} no está en marcha en la nube' if way == 'cloud' else
                f'el programa no ve otro trabajo de esta sesión en los últimos {settings.OTHER_WORK_IDLE_MIN} min '
                '(ficheros escritos u órdenes que hayan hecho algo; las revisiones no cuentan)')
    task['rec']['exit'] = entry
    return ''


def follow(task, name, tasks, cwd, goals, now):
    """Check that `name` exists, and hand the age of the goal over to it."""
    name = re.sub(r'^agent-', '', name)
    goal = next((t['goal'] for t in tasks if t['id'] == name and t['type'] != 'cut'), None) or next(
        (g for g, e in goals.items() if (e.get('live') or {}).get('id') == name and now - e['live']['at'] < SEEN_S
         and name != task['id']), None)
    if goal is None:
        if name and (waits.cloud_run_state(name, cwd) in CLOUD_ALIVE + ('done',)
                     or waits.detached_state(name, stalls.Machine().snap)[0] in ('queued', 'running', 'finished')):
            return ''
        return f'no se ve «{name}»: --by es el id de una tarea viva, de un trabajo de heavy-job o de una ejecución en la nube'
    if goal != task['goal']:
        old, new = goals.get(task['goal']) or {}, goals[goal]
        start = new['live']['start']
        new.update(cuts=[[min(at, start), spent] for at, spent in old.get('cuts') or []] + (new.get('cuts') or []),
                   told=old.get('told') or 0, n=old.get('n') or 0)
        goals.pop(task['goal'], None)
    return ''


def extend(task, wanted, other, now):
    """Give a task until `wanted` minutes, or say why not. Only new progress that was measured moves a limit; what cannot
    be measured is extended by the supervisor of the session, never by the session itself."""
    rec, own = task['rec'], task['own'] / 60
    if task['type'] == 'cut':
        return 'se cortó: no hay nada que prolongar'
    top = settings.SERVICE_MAX_MIN if task['service'] else settings.TASK_MAX_MIN if task['testing'] else min(
        settings.TASK_MAX_MIN, own + settings.TASK_HARD_LIMIT_MIN)
    if not own < wanted <= top:
        return f'--expect-min tiene que estar entre los {own:.0f} min que ya lleva y {top:.0f}'
    before = rec.get('expect') or {}
    if task['service']:
        if before and not other:
            return 'su plazo ya se declaró: solo lo prolonga quien supervisa esta sesión'
    elif not (rec.get('advanced') or 0) > max(before.get('at') or 0, rec['began'] - 1, now - reviews.limit_s()):
        if rec.get('readable') or not other:
            return ('el programa no ha medido ningún avance nuevo (repetir el mismo paso, el mismo error o el mismo contador no '
                    'lo es)' if rec.get('readable') else 'su avance no se puede leer: solo la prolonga quien supervisa esta sesión')
    rec['expect'] = {'min': wanted, 'at': now, 'testing': task['testing']}
    return ''


def refusal(args, task, session, cwd, now):
    """Why the word «correcto» is not enough here, or ''."""
    rec = task['rec']
    if args.verdict != 'correcto' or args.exit or args.expect_min:
        return ''
    if task['over']:
        return (f'ha pasado su límite de {task["limit"] / 60:.0f} min y una respuesta no lo alarga: tiene que terminar, pasar a la '
                'nube (--exit cloud --run <id>), quedar aparcada mientras esta sesión trabaja de verdad en otra cosa (--exit '
                'park) o, si avanza, declarar cuánto necesita (--expect-min N)')
    if rec.get('reviewed') and not task['service'] and (rec.get('advanced') or 0) <= rec['reviewed']:
        return 'el programa no ha medido ningún avance desde la revisión anterior: cambia algo o para la tarea'
    if still(session, cwd, [task], now):
        return f'esta sesión lleva {settings.NO_PROGRESS_MIN} min o más sin ningún avance: cambia algo antes de aprobar'
    return ''


# ---------------------------------------------------------------- a session that does not advance

def awake_since(path, now):
    """When the present stretch of activity of a session began: the first record after a silence as long as the limit."""
    sig, hit = util.file_mtime(path), _AWAKE.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    last = None
    for line in human_turns.iter_lines_reverse(path):
        at = transcripts._line_ts(line)
        if at is None:
            continue
        if last is not None and last - at > settings.NO_PROGRESS_MIN * 60:
            break
        last = at
        if at < now - HORIZON_S:
            break
    _AWAKE[path] = (sig, last)
    return last


def still(session, cwd, tasks, now):
    """Since when a session with something in hand has got nowhere, once it is `no_progress_min` ago; else 0. A test in
    its time, work in the cloud, an open dialog and the words of the owner are not standing still."""
    main = transcripts.session_files(session, cwd)[0]
    if not main or any(t['out'] or (t['testing'] and not t['over']) for t in tasks):
        return 0
    turn = stalls.scan(main, now, main=True) or {}
    working = turn.get('ended') is False and now - util.file_mtime(main) < stalls.LIVE_FILE_S
    if turn.get('dialog') or not (working or any(not t['service'] and t['type'] != 'cut' for t in tasks)):
        return 0
    since = max(awake_since(main, now) or now, worked(session, cwd, now), max((t['rec'].get('advanced') or 0 for t in tasks), default=0))
    if now - since < settings.NO_PROGRESS_MIN * 60:
        return 0
    try:
        return 0 if human_turns.human_seen_since(main, now - settings.NO_PROGRESS_MIN * 60) is not None else since
    except TimeoutError:
        return 0


# ---------------------------------------------------------------- the supervisor

def signal(row, state, tasks, goals, now, machine):
    """The `TASKOVERDUE` line of one session, or '': every `task_review_min` minutes until the program sees a change."""
    over = [t for t in tasks if t['over']]
    if over:
        entries = [goals.setdefault(t['goal'], {'at': now}) for t in over]
    else:
        since = still(row['cli'], row.get('cwd'), tasks, now)
        if not since:
            state.pop('still', None)
            return ''
        entries = [state.setdefault('still', {})]
    if all(now - (e.get('told') or 0) < reviews.limit_s() for e in entries):
        return ''
    for e in entries:
        e.update(told=now, n=(e.get('n') or 0) + 1)
    count = max(e['n'] for e in entries)
    facts = ' '.join(reviews.measure(t, now, machine) for t in over) if over else (
        f'lleva {util.span(now - since)} sin ningún avance (desde las {reviews.clock(since)}): solo espera, lee o responde revisiones.')
    head = f'{len(over)} tarea(s) por encima de su límite' if over else 'sin avance'
    return (f'TASKOVERDUE {row["id"]} {head}, aviso {count} sin que el programa vea un cambio: {facts} Haz que cambie ahora: '
            'llevarla a la nube, pararla y rehacerla de otra forma, o dar otro trabajo a esa sesión. Una respuesta no la cierra; '
            f'si tienes una salida, regístrala con `supervisor-lock review --session {row["cli"]} --task <id> … --exit …`.')


def owing_path(key):
    return os.path.join(util.home(), 'reviews', f'owing-{key}.json')


def write_owing(key, items, now):
    """What the watcher found open, for the end of a turn, which cannot look at the machine."""
    if items or os.path.exists(owing_path(key)):
        os.makedirs(os.path.dirname(owing_path(key)), exist_ok=True)
        util.write_json_atomic(owing_path(key), {'time': now, 'items': items})


def owed(row, state, tasks, goals, line, before):
    """The entry of one session for `write_owing`: its last line, while something in it is still open."""
    over = [t for t in tasks if t['over']]
    entries = [goals.get(t['goal']) or {} for t in over] or [state.get('still') or {}]
    count = max(e.get('n') or 0 for e in entries)
    text = line or next((i['text'] for i in before if i.get('id') == row['id']), '')
    return [{'id': row['id'], 'cli': row['cli'], 'tasks': [t['id'] for t in over], 'n': count, 'text': text}] if count and text else []


def stop_block(owner, local, now=None):
    """The reason that holds the turn of the supervisor while a case of its project is open: at most
    `waits_stop_blocks_max` times for each step, so it never locks it in and never lets go for good either."""
    import time
    from . import fairness
    now = time.time() if now is None else now
    if fairness.quiet(owner):
        return ''
    data = util.read_json(owing_path(owner.get('key')), {})
    if not isinstance(data, dict) or now - (util.num(data.get('time')) or 0) > fairness.CACHE_FRESH_S:
        return ''
    for item in data.get('items') or []:
        saved = util.read_json(reviews.base_path(item['cli']) + '.json', {})
        recs = [((saved.get('tasks') or {}).get(name) or {}) for name in item['tasks']]
        if recs and all((r.get('exit') or r.get('expect') or {}).get('at', 0) > data['time'] for r in recs):
            continue
        if waits.bump(owing_path(owner['key'] + '.blocks'), f'{item["id"]}#{",".join(item["tasks"])}#{item["n"]}',
                      settings.WAITS_STOP_BLOCKS_MAX, now):
            return f'Antes de terminar el turno: {item["text"]}'
    return ''


# ---------------------------------------------------------------- «other work» for a queued job

def session_of(item, snap=None):
    """(CLI session, folder) that launched a queued job: by its processes, else the only live session of its folder."""
    from . import census
    snap = snap or waits.snapshot()
    above = snap.ancestors(item.get('pid')) if item.get('pid') in snap.procs else set()
    cwd = item.get('cwd')
    mine = [cli for cli, pid in waits.cli_pids(snap).items() if pid in above]
    if not mine and cwd:
        mine = sorted({r['sessionId'] for r in census.read_json_files(os.path.join(census.cli_dir(), '*.json'))
                       if isinstance(r.get('sessionId'), str) and r.get('pid') in snap.procs
                       and os.path.realpath(str(r.get('cwd'))) == os.path.realpath(cwd)})
    return (mine[0], cwd) if len(mine) == 1 else (None, cwd)


def exit_holds(rec, key, now):
    """Whether the recorded way out of a queued job is still true. One recorded without its evidence is not."""
    if rec.get('exit') == 'cloud':
        return waits.cloud_run_state(rec.get('run') or '-', key=rec.get('key') or key) in CLOUD_ALIVE
    return bool(rec.get('cli')) and works_now(rec['cli'], rec.get('cwd'), now)


# ---------------------------------------------------------------- answering is not activity

def opener(rec):
    """'hook' for a record in which a review or a hook opens a turn, 'turn' for any other opening, '' inside a turn."""
    content = (rec.get('message') or {}).get('content')
    if isinstance(content, list):
        if any(i.get('type') == 'tool_result' for i in content if isinstance(i, dict)):
            return ''
        content = ' '.join(str(i.get('text') or '') for i in content if isinstance(i, dict))
    return 'hook' if str(content or '').startswith(HOOK_TURN) or rec.get('hookText') else 'turn'


def resting_since(path, now):
    """When a session whose last turns only answered reviews last did anything else, or None when its last turn is its
    own or did some work."""
    sig, hit = util.file_mtime(path), _QUIET.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    end, skipped, seen, out = None, False, 0, None
    for line in human_turns.iter_lines_reverse(path):
        seen += len(line)
        if seen > SEARCH_BYTES:
            break
        if b'"assistant"' not in line and b'"user"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get('type') not in ('assistant', 'user'):
            continue
        end = end or util.parse_ts(rec.get('timestamp'))
        if rec['type'] == 'assistant':
            calls = [i for i in transcripts.content_items(rec) if i.get('type') == 'tool_use']
            if any(own_call(c) for c in calls):
                break
            continue
        kind = opener(rec)
        if kind == 'hook':
            end, skipped = None, True
        elif kind == 'turn':
            break
    if skipped:
        out = end
    _QUIET[path] = (sig, out)
    return out


def own_call(item):
    args = item.get('input') if isinstance(item.get('input'), dict) else {}
    kind, command = stalls.kind_of(str(item.get('name') or ''), args, 0)
    return kind in ('work', 'mixed') and not NOTES.match(stalls.LEAD.sub('', command))
