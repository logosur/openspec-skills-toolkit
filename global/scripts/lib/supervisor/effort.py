"""Effort that matches the goal (change `proportionate-effort`): the budget of a piece of work, what was spent of it, and
what is said when the two part ways. Nothing here stops a process or raises a permission."""
import json
import os
import re
import statistics
import time
import traceback

from . import carriers, census, effort_window, resource_owner, mission_clock, mission_progress, missions, settings, stalls, transcripts, util, waits
from .bounded import goals

CLASSES = ('answer', 'small', 'normal', 'large')
DAMAGE = ('low', 'high')
LEVELS = ('touched', 'full')
BY_KIND = {missions.ANSWER: 'answer', missions.SUPPORT: 'small', missions.FEATURE: 'normal'}
MTOK = 1_000_000
LEARN_FROM, LEARN_LAST = 5, 10
REVIEW = re.compile(r'^\W*Review:\s*(.+?)\s*$', re.I | re.M)
ASKS = re.compile(r'\b(?:cloud-tests|heavy-job|gh\s+run)\b')
ASKED = re.compile(r'(?<![\w-])(\d{8}-\d{6}-[0-9a-f]{4,6})(?![\w-])')     # a job or a cloud run, by its id
GH_RUN = re.compile(r'\bgh\s+run\b')
GH_ID = re.compile(r'(?<![\w/.-])([1-9]\d{8,})(?![\w/.-])')     # a run of Actions: a bare number, never a piece of a path
USAGE = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')
LOOK_S = 300                    # how often the watcher of the root measures
ENOUGH_MIN = 15                 # the work a mission may go on with once its finish is proved
STANDING_S = 600                # a watcher this old is a standing one
HOLDS = 'holds'                 # the last fact of a line that holds the end of the turn of the root
UP_KEEP_S = 1800                # what a session no longer renews is not told to the root
TEST_FILE = re.compile(r'(?:^|[./])test_\w+(?:\.py)?$|(?:_test\.(?:py|go)|\.(?:test|spec)\.[cm]?[jt]sx?|Test\.php)$')
PARALLEL = re.compile(r'(?:^|\s)(?:-n\s*(?:\d|auto)|-j\s*\d|-P\s*\d|--parallel|--workers|xargs|parallel)\b')
LINE = re.compile(r'^\W*Budget:\s*(\d+)\s*min(?:\W+(\d+(?:\.\d+)?)\s*Mtok)?(?:\W+check\s+(touched|full))?', re.I | re.M)


def configured(name):
    """(minutes, tokens) the configuration gives the class `name`, or `helper`."""
    return int(settings.effort('classes', name, 'minutes')), int(settings.effort('classes', name, 'mtok') * MTOK)


def default(key, name):
    """(minutes, tokens, where they come from): the median of the last ten of the class once there are five, never under
    half nor over one and a half times the configured value, so that waste does not become the norm."""
    minutes, tokens = configured(name)
    rows = [budget['spent'] for budget in (rec.get('budget') or {} for rec in (missions.all(key) if key else ()))
            if budget.get('size') == name and budget.get('spent')]
    rows = sorted(rows, key=lambda row: str(row.get('at')))[-LEARN_LAST:]
    if len(rows) < LEARN_FROM:
        return minutes, tokens, 'default'

    def median(field, base):
        return int(min(max(statistics.median(util.num(row.get(field)) or 0 for row in rows), base * 0.5), base * 1.5))

    return median('minutes', minutes), median('tokens', tokens), 'learned'


def new(key, kind, size=None, damage=None, check=None, why=None, by=missions.ROOT):
    """The budget a mission is opened with. What is above the default of its kind needs a reason."""
    by_kind = BY_KIND.get(kind, 'small')
    size, damage = size or by_kind, damage or 'low'
    level = check or ('full' if damage == 'high' else 'touched')
    if damage == 'high' and level != 'full':
        _refuse('with `--damage high` the check is `full`; it is not lowered')
    if not why and CLASSES.index(size) > CLASSES.index(by_kind):
        _refuse(f'`--size {size}` is above `{by_kind}`, the class of this mission: say why with `--why`')
    if not why and level == 'full' and damage != 'high':
        _refuse(f'`--check full` is above the level of class `{size}` with damage {damage}, which is `touched`: '
                'say why with `--why`')
    minutes, tokens, origin = default(key, size)
    return {'size': size, 'damage': damage, 'check': level, 'minutes': minutes, 'tokens': tokens,
            'since': util.now_iso(), 'from': f'{by}: {util.clip(why)}' if why else origin, 'exits': []}


def _refuse(text):
    raise missions.MissionError(missions.EXIT_REFUSED, text)


def line(budget):
    """The line for the brief of whoever spends it."""
    return (f'Budget: {budget["minutes"]} min, {budget["tokens"] / MTOK:g} Mtok, check {budget["check"]} '
            f'({budget["size"]}, damage {budget["damage"]})')


def from_brief(text):
    """The budget of the `Budget:` line of a launch, as far as it says one; else that of a helper."""
    minutes, tokens = configured('helper')
    found = LINE.search(text or '')
    if not found:
        return {'minutes': minutes, 'tokens': tokens, 'check': 'touched'}
    return {'minutes': int(found[1]), 'tokens': int(float(found[2]) * MTOK) if found[2] else tokens,
            'check': (found[3] or 'touched').lower()}


# ------------------------------------------------------------------------------------------------------------- spending

def _log(what):
    util.hook_log('hook-errors.log', f'effort: {what}\n{traceback.format_exc().rstrip()}')


def _stamp(at):
    return time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(at))


def state_path(key):
    return os.path.join(util.home(), 'effort', f'{key}.json')


def load(key):
    """What the last look left. A file that cannot be read is logged and counted again."""
    try:
        with open(state_path(key)) as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError('not a record')
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _log('the file of spending cannot be read')
        return {}


def save(key, state):
    util.write_json_atomic(state_path(key), state)


def read(path, seen):
    """Adds to `seen` what the transcript says since the last look. A file that did not grow is not opened. True when
    something was read."""
    try:
        size = os.path.getsize(path)
        if size < seen.get('at', 0):
            seen.clear()
        if size == seen.get('at', 0):
            return False
        with open(path, 'rb') as fh:
            fh.seek(seen.get('at', 0))
            chunk = fh.read()
    except OSError:
        return False
    end = chunk.rfind(b'\n') + 1
    seen['at'] = seen.get('at', 0) + end
    for raw in chunk[:end].splitlines():
        try:
            _note(seen, json.loads(raw))
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
    return True


def _note(seen, rec):
    """Tokens by minute, the times each run or job was asked about with no other work between, and the reviews launched."""
    if rec.get('type') != 'assistant':
        return
    message = rec['message']
    usage = message.get('usage') or {}
    count = int(sum(util.num(usage.get(name)) or 0 for name in USAGE))
    if count and message.get('id') != seen.get('msg'):            # one message comes as one record for each of its blocks
        minute = int((util.parse_ts(rec.get('timestamp')) or 0) // 60 * 60)
        minutes = seen.setdefault('minutes', [])
        if minutes and minutes[-1][0] == minute:
            minutes[-1][1] += count
        else:
            minutes.append([minute, count])
        seen['msg'] = message.get('id')
    for item in transcripts.content_items(rec):
        if item.get('type') != 'tool_use':
            continue
        name, args = item.get('name'), item.get('input') or {}
        if name in ('Agent', 'Task'):
            reviews = seen.setdefault('reviews', {})
            for piece in REVIEW.findall(str(args.get('prompt') or '')):
                reviews[piece] = reviews.get(piece, 0) + 1
        kind, command = stalls.kind_of(name, args, 0)
        asked = asked_ids(command)
        for one in asked:
            entry = seen.setdefault('asks', {}).setdefault(one, [0, 0])
            entry[0], entry[1] = entry[0] + 1, entry[1] + count
        if not asked and kind == 'work':
            seen.pop('asks', None)


def asked_ids(command):
    """The jobs and runs a command asks about."""
    if not ASKS.search(command):
        return set()
    return set(ASKED.findall(command)) | set(GH_ID.findall(command) if GH_RUN.search(command) else ())


def asks_of(seen):
    """What was counted, without what an earlier reading took for an id."""
    return [(run, entry) for run, entry in (seen.get('asks') or {}).items() if ASKED.fullmatch(run) or GH_ID.fullmatch(run)]


def tokens_since(seen, since):
    return sum(count for minute, count in seen.get('minutes') or () if minute + 60 > since)


def _root_files(local):
    """Resolve the root and its helpers from a single session snapshot."""
    record = carriers._app_record(local) or {}
    return transcripts.session_files(record.get('cliSessionId') or local, record.get('cwd') or '')


def budget_now(key, rec, state, now):
    """The budget that holds: the one of the record, or, for a mission opened before this change, the default of its kind
    counted from the first look."""
    if rec.get('budget'):
        return rec['budget']
    since = state.setdefault('since', {}).setdefault(rec['id'], _stamp(now))
    size = BY_KIND.get(rec.get('kind'), 'small')
    minutes, tokens, origin = default(key, size)
    return {'size': size, 'damage': 'low', 'check': 'touched', 'minutes': minutes, 'tokens': tokens, 'since': since,
            'from': origin, 'exits': []}


def spent(key, rec, state, now):
    """{minutes, tokens, budget} of a mission: its carriers and their helpers, since its budget started. Time of a usage
    limit, of the developer's approval, of another mission and of a third party does not count."""
    budget = budget_now(key, rec, state, now)
    since = util.parse_ts(budget.get('since')) or now
    opened = max(mission_clock.dated(rec.get('opened')) or since, since)
    clock = mission_clock.clock(key, dict(rec, opened=_stamp(opened)), now)
    seconds = (clock['worked'] + sum(clock['lost'].values()) + clock['waiting'].get('cloud', 0)
               + clock['waiting'].get('local queue', 0))
    tokens, paths = 0, state.setdefault('paths', {})
    for path in mission_clock._paths(rec):
        seen = paths.setdefault(path, {})
        read(path, seen)
        tokens += tokens_since(seen, since)
    return {'minutes': int(seconds // 60), 'tokens': tokens, 'budget': budget, 'worked': int(clock['worked'] // 60)}


def root_spent(local, state, now):
    """The tokens of the root's own thread in the last hour."""
    main, _ = _root_files(local)
    return _root_window(main, state, now)


def _root_window(main, state, now):
    paths = state.setdefault('paths', {})
    if not main:
        return 0
    cursor = paths.setdefault(main, {})
    read(main, cursor)
    return tokens_since(cursor, now - 3600)


def _worker_paths(records):
    for rec in records:
        if rec.get('state') != missions.OPEN:
            continue
        try:
            yield from mission_clock._paths(rec)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            _log(rec.get('id'))  # an unreadable worker must not silence the root budget


# ------------------------------------------------------------------------------------------------------------- findings

def settle(key, mission_id):
    """An exit was recorded: what the last look said of the mission holds nothing any more."""
    state = load(key)
    state.get('proved', {}).pop(mission_id, None)
    state['found'] = [one for one in state.get('found') or () if one[0].split()[0] != mission_id]
    state['looked'] = 0
    save(key, state)


def ended(key, rec, now=None):
    """The budget of a mission that ends, with what was spent of it: what the next of its class learns from. None, and the
    end goes on, when it cannot be measured."""
    now = time.time() if now is None else now
    try:
        got = spent(key, rec, load(key), now)
    except Exception:           # pylint: disable=broad-except
        _log(rec.get('id'))
        return None
    return dict(got['budget'], spent={'minutes': got['minutes'], 'tokens': got['tokens'], 'at': _stamp(now)})


def findings(key, owner, records, skip, now, measure=True):
    """[(kind, subject, facts, text)] of what parted from its budget. Measuring is the watcher's, every `LOOK_S`; whoever
    only ends a turn reads what the last look left."""
    state = load(key)
    if measure and abs(now - state.get('looked', 0)) >= LOOK_S:
        found = []
        for rec in records:
            if rec.get('state') == missions.OPEN and not skip(rec):
                try:
                    found += _of_one(key, missions.get(key, rec['id']) or rec, state, now)
                except Exception:       # pylint: disable=broad-except  # one record never silences the rest
                    _log(rec.get('id'))
        for part in (_of_root, _of_watchers):
            try:
                found += part(owner, records, state, now)
            except Exception:           # pylint: disable=broad-except
                _log(part.__name__)
        state.update(found=found, looked=now)
        save(key, state)
    known = {'root', 'watchers'} | {rec['id'] for rec in records if rec.get('state') == missions.OPEN}
    decided = {f'{rec["id"]} task {task}' for rec in records for task in ((rec.get('budget') or {}).get('tasks') or {})}
    return [('BUDGET', subject, tuple(facts), text) for subject, facts, text in [*(state.get('found') or ()), *_up(key, now)]
            if subject.split()[0] in known and subject not in decided]


def _hour(at):
    return time.strftime('%H:%M', time.localtime(at))


def _twice(times, allowed, may_hold):
    """The mark of a line that holds the turn: twice what is allowed, and nobody has recorded an exit yet."""
    return [HOLDS] if may_hold and times >= 2 * allowed else []


def _asked(subject, seens, may_hold=False):
    """The runs and jobs asked about more than `wait_asks` times with no other work between."""
    allowed = settings.effort('wait_asks')
    return [[f'{subject} ask {run}', [run, *_twice(times, allowed, may_hold)],
             f'BUDGET {subject} asked {times} times about {run} with no other work in between, {reread / MTOK:.1f} Mtok '
             'read again: wait once, with a limit']
            for seen in seens for run, (times, reread) in asks_of(seen) if times > allowed]


def _of_one(key, rec, state, now):
    got = spent(key, rec, state, now)
    budget, minutes, tokens, mid = got['budget'], got['minutes'], got['tokens'], rec['id']
    since, out = budget.get('since'), []
    # with no token and no minute of work since the budget started there is nothing to audit: the ladder says who is idle
    if (tokens or got['worked']) and (minutes >= budget['minutes'] or tokens >= budget['tokens']):
        progressed = util.parse_ts((rec.get('progress') or {}).get('at')) or 0
        advancing = now - progressed < settings.progress_min(rec.get('kind'), rec.get('repo')) * 60
        twice = minutes >= 2 * budget['minutes'] or tokens >= 2 * budget['tokens']
        holds = [HOLDS] if twice or not advancing else []
        text = (f'BUDGET {mid} {minutes} of {budget["minutes"]} min, {tokens / MTOK:.1f} of {budget["tokens"] / MTOK:g} '
                f'Mtok, {"advancing, product at" if advancing else "no product since"} {_hour(progressed)}')
        if holds:
            text += f': record an exit with `mission budget {mid}`'
        out.append([mid, [since, twice, *holds], text])
    proved = state.setdefault('proved', {})
    if rec.get('finish') and not mission_progress.missing(rec):
        if (proved.get(mid) or [None])[0] != since:
            proved[mid] = [since, got['worked']]
        more = got['worked'] - proved[mid][1]
        if more >= ENOUGH_MIN:
            out.append([f'{mid} enough', [since], f'BUDGET {mid} enough: its finish is proved and it went on for {more} '
                        f'min of work: end it with `mission budget {mid} --decide enough`'])
    else:
        proved.pop(mid, None)
    seens = [state['paths'][path] for path in sorted(mission_clock._paths(rec)) if path in state.get('paths', {})]
    open_ = not budget.get('exits')
    out += _asked(mid, seens, open_)
    rounds = {}
    for seen in seens:
        for piece, times in (seen.get('reviews') or {}).items():
            rounds[piece] = rounds.get(piece, 0) + times
    allowed = int(settings.effort('review_rounds')) + (budget['size'] == 'large' or budget['damage'] == 'high')
    out += [[f'{mid} review {piece}', [times, *_twice(times, allowed, open_)], f'BUDGET {mid} review «{util.clip(piece, 60)}»: {times} of {allowed} '
             'rounds: one more needs a case of the order or of the finish that fails; rare cases are noted, not done']
            for piece, times in rounds.items() if times > allowed]
    return out


def _acted(records, since):
    """True when a mission was opened, ordered, replaced, signed or closed since then."""
    return any((util.parse_ts(stamp) or 0) >= since for rec in records for stamp in (
        *(one.get('at') for one in rec.get('history') or ()), (rec.get('order') or {}).get('at'),
        *(one.get('at') for one in (rec.get('signed') or {}).values() if isinstance(one, dict))))


def _of_root(owner, records, state, now):
    local = owner.get('session_id')
    main, helpers = _root_files(local)
    tokens = _root_window(main, state, now)
    limit = int(settings.effort('root_hour_mtok') * MTOK)
    out = _asked('root', [state['paths'][main]] if main else [])
    if now < (state.get('root_until') or 0):
        return out                              # another agent justified this hour
    direct, workers = effort_window.usage((helpers, _worker_paths(records)), now - 3600, state['paths'],
                                          read, tokens_since, exclude=(main,))
    delegated = direct + workers
    reason = effort_window.reason(tokens, delegated, limit, _acted(records, now - 3600))
    if not reason:
        state.pop('root_since', None)
        return out
    since = state.setdefault('root_since', now)
    return [*out, ['root', [since, HOLDS], f'BUDGET root {tokens / MTOK:.1f} of {limit / MTOK:g} Mtok in the last hour, '
                   f'{delegated / MTOK:.1f} delegated, {reason}: only a subagent justifies it '
                   '(`mission budget root`)']]


def standing_watchers():
    """[(age s, CPU s)] of the `supervisor-lock wait` processes of the developer, their ended children included."""
    tick, found, snap = os.sysconf('SC_CLK_TCK'), [], waits.Snapshot()
    for pid, proc in snap.procs.items():
        argv = proc['argv']
        if not any(one.endswith('supervisor-lock') and argv[at + 1:at + 2] == ['wait'] for at, one in enumerate(argv)):
            continue
        try:
            with open(os.path.join(snap.root, str(pid), 'stat')) as fh:
                fields = fh.read().rsplit(')', 1)[1].split()
        except (OSError, IndexError):
            continue
        found.append((time.time() - proc['start'], sum(map(int, fields[11:15])) / tick))
    return found


def _of_watchers(_owner, _records, _state, now):
    block = settings.CONFIG.get('effort')
    where = block.get('standing_to') if isinstance(block, dict) else None
    locks = resource_owner.read_locks(util.home(), util.read_json)
    if not resource_owner.responsible(_owner, where, now, locks, util.parse_ts):
        return []
    old = [(age, cpu) for age, cpu in standing_watchers() if age > STANDING_S]
    cores, limit = sum(cpu / age for age, cpu in old), len(old) * settings.effort('standing_cores')
    if not old or cores <= limit:
        return []
    return [['watchers', [time.strftime('%Y-%m-%d', time.localtime(now))],
             f'BUDGET watchers {len(old)} standing watchers use {cores:.1f} cores of the {limit:.2f} budgeted: its exit '
             'is a mission of support']]


# ------------------------------------------------------------------------------------- the helpers and checks of a carrier

def _session_file(key, session):
    return os.path.join(util.home(), 'effort', key, re.sub(r'[^\w-]', '_', str(session)) + '.json')


def _up(key, now):
    """The lines of the helpers and checks at twice their budget, which their carriers left for the root."""
    folder, out = os.path.join(util.home(), 'effort', key), []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        data = util.read_json(os.path.join(folder, name), {})
        if isinstance(data, dict) and now - (util.num(data.get('at')) or 0) < UP_KEEP_S:
            out += data.get('up') or []
    return out


def _brief_of(path):
    """The first thing a helper was told: its launch."""
    try:
        with open(path, 'rb') as fh:
            head = fh.read(1 << 16)
    except OSError:
        return ''
    for line in head.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get('type') == 'user':
            content = (rec.get('message') or {}).get('content')
            return content if isinstance(content, str) else ' '.join(
                str(one.get('text') or '') for one in transcripts.content_items(rec))
    return ''


def usual_of(command, cwd, now):
    """The seconds this command, job or cloud suite takes when it goes well, or None when it is not known."""
    wait = waits.parse_wait(command)
    for run in (wait or {}).get('runs') or ():
        base = waits.cloud_state_dir()
        # only the ledgers: the folder also holds locks and logs, and a lock holds a number
        for name in sorted(n for n in os.listdir(base) if n.endswith('.json')) if os.path.isdir(base) else ():
            ledger = util.read_json(os.path.join(base, name), {})
            runs = ledger.get('runs') if isinstance(ledger, dict) else None
            if not isinstance(runs, dict) or not isinstance(runs.get(run), dict):
                continue
            times = [util.num((one.get('result') or {}).get('duration_s')) for one in runs.values()
                     if isinstance(one, dict) and one.get('suite') == runs[run].get('suite')
                     and (one.get('result') or {}).get('exit') == 0]
            return statistics.median(filter(None, times)) if any(times) else None
    ledger = util.read_json(os.path.join(util.home(), 'reviews', f'goals-{goals.key_of(cwd)}.json'), {})
    found = (ledger.get('goals') or {}).get(goals.goal_of({'type': 'command', 'cwd': cwd, 'command': command}))
    if found and found.get('durations'):
        return goals.usual(found)
    label = re.search(r'--label[ =](?:\'([^\']*)\'|"([^"]*)"|(\S+))', command)
    if label:
        try:
            return mission_clock._usual(now).get(next(filter(None, label.groups())))
        except Exception:               # pylint: disable=broad-except  # no queue installed: nothing is known
            return None
    return None


def serial_files(command):
    """The test files a command runs in one process, or 0 when it runs them in parallel."""
    return 0 if PARALLEL.search(command) else len({word for word in command.split() if TEST_FILE.search(word)})


def _busy(task, cwd, machine):
    """True when the command runs a test or a build now or waits for one that runs: a service or a queue is not a check."""
    if 'testing' in task:
        return task['testing']
    from . import reviews       # it calls this module
    machine = machine or stalls.Machine()
    return any(reviews.testing(command, pid, machine, cwd) for pid, command in task.get('commands') or ())


def of_tasks(session, cwd, tasks, now, renew, machine=None):
    """What the carrier of a mission is told about its live helpers and checks, each thing once. Those at twice their
    budget are left for the root too."""
    key = goals.key_of(cwd)
    rec = next(filter(None, (missions.for_session(key, one) for one in census.session_aliases(session))), None)
    if not rec or rec.get('state') != missions.OPEN:
        return ''
    path, mid = _session_file(key, session), rec['id']
    state = util.read_json(path, {})
    told, seens = state.get('told') or {}, state.get('paths') or {}
    level = (rec.get('budget') or {}).get('check') or 'touched'
    lines, up = [], []
    for task in tasks or ():
        start = max(task['start'], (task.get('rec') or {}).get('run') or 0)      # a resumed one starts again
        tid, age, tokens, said = task['id'], now - start, 0, {}
        if task['type'] == 'agent':
            transcript = task.get('path') or task['thread']['path']
            budget = from_brief(_brief_of(transcript))
            seen = seens.setdefault(transcript, {})
            read(transcript, seen)
            limit = budget['minutes'] * 60
            tokens = sum(count for minute, count in seen.get('minutes') or () if minute >= start // 60 * 60)
            for run, (times, reread) in asks_of(seen):
                if times > settings.effort('wait_asks'):
                    said['ask'] = (f'asked {times} times about {run} with no other work in between, '
                                   f'{reread / MTOK:.1f} Mtok read again: wait once, with a limit')
            spent_ = f'{int(age // 60)} of {budget["minutes"]} min, {tokens / MTOK:.1f} of {budget["tokens"] / MTOK:g} Mtok'
            over = age >= limit or tokens >= budget['tokens']
            twice = age >= 2 * limit or tokens >= 2 * budget['tokens']
        else:
            command = task['commands'][0][1] if task.get('commands') else task.get('command') or ''
            limit = settings.effort('check_min', level) * 60
            usual = usual_of(command, cwd, now)
            if level != 'full' and usual and usual > limit:
                said['level'] = (f'it usually takes {int(usual // 60)} min and the check of this mission is `{level}` '
                                 f'({int(limit // 60)} min): run only what that level asks')
            files = serial_files(command)
            if files > settings.effort('serial_files'):
                said['serial'] = f'{files} test files in one process: split them in parallel'
            if level == 'full':                 # a complete suite is what this mission asks for: its usual length rules
                limit = max(limit, 1.5 * (usual or 0))
            allowed = max(limit, 1.5 * usual) if usual and usual <= limit else limit
            spent_ = f'{int(age // 60)} of {int(limit // 60)} min of a check'
            over = age > allowed and _busy(task, cwd, machine)
            twice = over and age >= 2 * limit
        decided = tid in ((rec.get('budget') or {}).get('tasks') or {})
        if over and not decided:
            said['over'] = f'{spent_}: decide with `mission budget {mid} --task {tid}`'
        if twice and not decided:
            up.append([f'{mid} task {tid}', [tid, HOLDS], f'BUDGET {mid} task {tid} «{util.clip(task["title"], 60)}»: '
                       f'{spent_}, twice its budget with no decision of its carrier'])
        for what, text in said.items():
            if not renew or what not in told.get(tid, []):
                lines.append(f'BUDGET {mid} task {tid} {text}')
                told.setdefault(tid, []).append(what)
    live = {task['id'] for task in tasks or ()}
    if renew:
        util.write_json_atomic(path, {'at': now, 'up': up, 'paths': seens,
                                      'told': {tid: whats for tid, whats in told.items() if tid in live}})
    return '\n'.join(lines)
