"""The clock of each open mission (H45 of supervision-hierarchy): where its time went, and what stops it now.

Everything is read from what is already on disk, and nothing is stored here: the transcripts of its carriers, the wait
recorded in the mission, the project's queue of questions, the machine queue and its history, the ledger of cloud runs
and the stored readings of the usage windows.

  clock(key, rec, now)       worked, waiting by cause and lost by cause, and what is going on now
  findings(key, checkout)    (subject, facts, text) of what the round has to say
  report_lines(key, now)     one line for each mission, for the report to the developer

Time with nobody, and time after what was waited for ended, is lost from its first minute.
"""
import glob
import hashlib
import json
import os
import statistics
import sys
import time
import traceback

from . import (carriers, census, machine_queue, mission_progress, missions, providers, reloaddigest, settings, stalls,
               transcripts, util)

IDLE_GAP_S = 300                # a longer silence between two records of a transcript is not work
SLOT_FREE_S = 300               # a job waiting this long with a slot free is not just settling
HISTORY_S = 14 * 24 * 3600      # how far back the usual length of a job is looked for
PACE_WINDOW_S = 3600            # the readings the pace is measured over
PACE_MIN_SPAN_S = 600
PACE_STALE_S = 1800
WAITS = {'cloud': 'cloud', 'job': 'local queue', 'mission': 'another mission', 'third': 'third party'}
MARK_BYTES = 256                # the end of what was read, by which a rewritten transcript is known
_READ = {}                      # transcript -> what was read of it (`_fresh`)
_CODE = []
_SPENT = {}                     # (window reset, ten minutes) -> who spends


def _log(what):
    util.hook_log('hook-errors.log', f'mission clock: {what}\n{traceback.format_exc().rstrip()}')


def _span(seconds):
    return f'{int(seconds // 60)} min'


def dated(stamp):
    """The moment of a stamp of a record, or None when it has none: absent, unreadable, or of the first day of the clock, which
    is how «due at once» is written and what a machine without its hour writes. Without a date nobody knows since when."""
    at = util.parse_ts(stamp)
    return at if at and at >= 86400 else None


def _hour(epoch):
    return time.strftime('%H:%M', time.localtime(epoch))


# ------------------------------------------------------------------------------------------------- the transcripts

def _fresh():
    """Nothing of a transcript read yet: `work` and `waits` are the spans between two of its records, which no later
    record can change; `last` is its newest record, whose span is still open."""
    return {'offset': 0, 'seen': None, 'ino': None, 'mark': '', 'pending': {}, 'last': None, 'newest': 0, 'work': [],
            'waits': []}


def _version():
    """What a span depends on besides the transcript: the code that tells a wait from work."""
    if not _CODE:
        here = os.path.dirname(os.path.abspath(__file__))
        _CODE.append(reloaddigest.digest((os.path.join(glob.escape(here), name) for name in
                                          ('mission_clock.py', 'stalls.py', 'waits.py', 'waitparse.py', 'transcripts.py'))))
    return _CODE[0]


def _kept_path(path):
    return os.path.join(util.home(), 'cache', 'clock', hashlib.sha1(path.encode('utf-8', 'replace')).hexdigest()[:20] + '.json')


def _span_of(start, end, after):
    """(kind, span) of what the session did from `start` to `end`, None when that was a silence."""
    if after and after[0] == 'limit':
        return 'waits', [start, after[1] or end, 'usage limit']
    if after:
        cause = _wait_command(*after[1], end - start)
        if cause is None:
            return 'work', [start, end]
        return ('waits', [start, end, cause]) if cause != 'nobody' else None
    return ('work', [start, end]) if end - start <= IDLE_GAP_S else None


def _add(state, kind, span):
    """`span` at the end of the list, joined to the one before when it goes on from it with the same cause."""
    spans = state[kind]
    if spans and spans[-1][0] <= spans[-1][1] == span[0] <= span[1] and spans[-1][2:] == span[2:] and span[2:] != ['usage limit']:
        spans[-1] = [spans[-1][0], *span[1:]]
    else:
        spans.append(span)


def _advance(state, chunk, upto=None):
    """Take the whole lines of `chunk` into `state`, records later than `upto` left aside."""
    pending = state['pending']
    for line in chunk.splitlines():
        try:
            rec = json.loads(line)
            at = util.parse_ts(rec.get('timestamp'))
        except (ValueError, AttributeError):
            continue
        if not at or rec.get('type') not in ('assistant', 'user'):
            continue
        after = None
        for item in transcripts.content_items(rec):
            if item.get('type') == 'tool_use':
                pending[item.get('id')] = [item.get('name'), item.get('input') or {}]
            elif item.get('type') == 'tool_result':
                pending.pop(item.get('tool_use_id'), None)
        state['newest'] = max(state['newest'], at)
        if upto is not None and at > upto:
            continue
        if rec.get('apiError') == 'usage_limit_reached' or rec.get('isApiErrorMessage') and rec.get('error') == 'rate_limit':
            info = (rec.get('apiErrorParams') or {}).get('rate_limit_info') or {}
            after = ['limit', util.num(info.get('resetsAt'))]
        elif pending:
            after = ['tool', next(iter(pending.values()))]
        if state['last']:
            found = _span_of(state['last'][0], at, state['last'][1])
            if found:
                _add(state, *found)
        state['last'] = [at, after]


def _kept(path):
    """The state of a transcript brought up to date, reading only what was added since anyone last read it: what was read
    is kept on disk, where every watcher and the next one find it. A file that is not the one read is read anew."""
    state = _READ.get(path)
    if state is None:
        stored = util.read_json(_kept_path(path), {})
        state = stored['state'] if isinstance(stored, dict) and stored.get('code') == _version() else _fresh()
    try:
        st = os.stat(path)
        if state['offset'] and state['seen'] == [st.st_size, st.st_ino, st.st_mtime_ns]:
            _READ[path] = state
            return state                        # nothing new: it is not even opened
        with open(path, 'rb') as fh:
            st = os.fstat(fh.fileno())
            offset = state['offset']
            if offset:
                fh.seek(max(0, offset - MARK_BYTES))
                same = st.st_ino == state['ino'] and st.st_size >= offset \
                    and hashlib.sha1(fh.read(min(offset, MARK_BYTES))).hexdigest() == state['mark']
                if not same:
                    state, offset = _fresh(), 0
            fh.seek(offset)
            chunk = fh.read()
            state['seen'] = [st.st_size, st.st_ino, st.st_mtime_ns]
            end = chunk.rfind(b'\n') + 1
            if end:
                _advance(state, chunk[:end])
                state['offset'], state['ino'] = offset + end, st.st_ino
                fh.seek(max(0, state['offset'] - MARK_BYTES))
                state['mark'] = hashlib.sha1(fh.read(min(state['offset'], MARK_BYTES))).hexdigest()
                try:
                    util.write_json_atomic(_kept_path(path), {'code': _version(), 'path': path, 'state': state})
                except OSError:
                    pass
    except OSError:
        pass
    _READ[path] = state
    return state


def _paths(rec):
    """The transcripts of whoever carries or carried the mission."""
    paths = set()
    for one in [*(rec.get('past_carriers') or []), missions.carrier_of(rec), missions.pending_of(rec)]:
        if not one:
            continue
        if one.get('kind') == 'session':
            record = carriers._app_record(one['id']) or {}
            main, subagents = transcripts.session_files(record.get('cliSessionId') or one['id'], record.get('cwd') or '')
            paths.update(filter(None, [main, *subagents]))
        else:
            found = carriers.launched_by(one.get('id'), carriers._cli_of(one.get('host')))
            if found:
                paths.add(found[1][:-len('.meta.json')] + '.jsonl')
    return paths


def _wait_command(name, args, took):
    """The cause of a tool call that is only a wait, or None when it is work."""
    if name == 'AskUserQuestion':
        return 'his approval'
    kind, command = stalls.kind_of(name, args, took)
    if kind != 'wait':
        return None
    return 'cloud' if 'cloud-tests' in command else 'local queue' if 'heavy-job' in command else 'nobody'


def _read_spans(path, now):
    """(work, waits) of one transcript: [(start, end)] and [(start, end, cause)]."""
    state = _kept(path)
    if state['newest'] > now:       # asked about a moment before its last record: read up to there, and keep nothing
        state = _fresh()
        try:
            with open(path, 'rb') as fh:
                chunk = fh.read()
        except OSError:
            chunk = b''
        _advance(state, chunk[:chunk.rfind(b'\n') + 1], upto=now)
    work, waited = list(state['work']), list(state['waits'])
    if state['last']:
        found = _span_of(state['last'][0], now, state['last'][1])
        if found:
            (work if found[0] == 'work' else waited).append(found[1])
    return ([tuple(span) for span in work],
            [(start, min(end, now), cause) for start, end, cause in waited])


# ------------------------------------------------------------------------------------------------------- the clock

def approvals(key, rec, checkout):
    """The questions to the developer, without an answer, that name this mission in what they block."""
    try:
        queue = providers.ask_queue_module()
        items = queue.read_items(queue.queue_path(queue.project_root(checkout)))
    except Exception:           # pylint: disable=broad-except  # no queue installed: nothing is known
        return []
    names = [name for name in (rec.get('id'), rec.get('slug')) if name]
    return [item for item in items if item.get('status') in queue.UNANSWERED
            and any(name in str(item.get('blocks') or '') for name in names)]


def _recorded_wait(rec, now):
    wait = rec.get('wait')
    if not isinstance(wait, dict) or wait.get('kind') not in WAITS:
        return []
    at, until = util.parse_ts(wait.get('at')), util.parse_ts(wait.get('until'))
    if not at or not until:
        return []
    end = min(until, now)
    if now < until and not mission_progress.waiting(rec, now):
        end = carriers._ended_at(wait['kind'], str(wait.get('id') or '')) or util.parse_ts(
            (rec.get('progress') or {}).get('at')) or at
    return [(at, max(at, end), WAITS[wait['kind']])]


def _cut(spans, start, end):
    return [(max(a, start), min(b, end), *rest) for a, b, *rest in spans if min(b, end) > max(a, start)]


def clock(key, rec, now=None):
    """{opened, worked, waiting, lost, ran, cause, resets}: seconds, with what was waited for; `ran` is the last moment
    something ran and `cause` is what it has been doing since."""
    now = time.time() if now is None else now
    work, waited = [], []
    for path in _paths(rec):
        of_work, of_waits = _read_spans(path, now)
        work += of_work
        waited += of_waits
    checkout = rec.get('repo') or ''
    waited += _recorded_wait(rec, now)
    waited += [(util.parse_ts(item.get('ts')) or now, now, 'his approval') for item in approvals(key, rec, checkout)] \
        if checkout else []
    opened = dated(rec.get('opened')) or min((span[0] for span in work), default=now)
    work, waited = _cut(work, opened, now), _cut(waited, opened, now)
    marks = sorted({opened, now, *(moment for span in work + waited for moment in span[:2])})
    order = ('usage limit', 'his approval', 'cloud', 'local queue', 'another mission', 'third party')
    out = {'opened': opened, 'worked': 0, 'waiting': {}, 'lost': {}, 'ran': opened, 'cause': None, 'resets': None}
    ended = None                # what was waited for and is over, until something runs again
    for start, end in zip(marks, marks[1:]):
        if any(a <= start and end <= b for a, b in work):
            out['worked'] += end - start
            out['ran'], out['cause'], ended = end, None, None
            continue
        causes = {cause for a, b, cause in waited if a <= start and end <= b}
        if causes:
            cause = next(one for one in order if one in causes)
            bucket, ended = 'waiting', cause
        else:
            cause = f'after {ended}' if ended else 'nobody'
            bucket = 'lost'
        out[bucket][cause] = out[bucket].get(cause, 0) + end - start
        out['cause'] = cause
    limits = [b for _a, b, cause in waited if cause == 'usage limit']
    out['resets'] = max(limits, default=None)
    return out


def report_lines(key, now=None):
    now = time.time() if now is None else now
    lines = []
    for rec in missions.all(key):
        if rec['state'] not in (missions.OPEN, missions.DONE):
            continue
        measured = clock(key, rec, now)
        parts = [f'{_span(measured["worked"])} trabajando']
        for name, word in (('waiting', 'esperando'), ('lost', 'perdidos')):
            spans = measured[name]
            if spans:
                listed = ', '.join(f'{cause} {int(s // 60)}' for cause, s in sorted(spans.items(), key=lambda p: -p[1]))
                parts.append(f'{int(sum(spans.values()) // 60)} {word} ({listed})')
        budget = rec.get('budget')
        if budget:
            from . import effort        # it reads the clock of this module
            used = budget.get('spent') or effort.spent(key, rec, effort.load(key), now)
            parts.append(f'presupuesto: {used["minutes"]} de {budget["minutes"]} min')
        lines.append(f'«{rec.get("goal")}» ({rec["id"]}): {", ".join(parts)}')
    return lines


# ------------------------------------------------------------------------------------------------------ the findings

def _action(rec, measured, now):
    cause = measured['cause']
    step = f'`mission step {rec["id"]} order`'
    if cause == 'usage limit':
        when = _hour(measured['resets']) if measured['resets'] else 'cuando se reponga'
        return f'nada puede correr hasta las {when}: cambia de cuenta o deja armada la orden para esa hora'
    if cause == 'his approval':
        return 'pregúntaselo ahora (`ask-queue list --due`) y sigue con lo demás'
    if cause and cause.startswith('after '):
        return f'lo que esperaba ya terminó: manda a quien la lleva a seguir ({step})'
    if not missions.carrier_of(rec):
        return f'no la lleva nadie: dásela a alguien (`mission step {rec["id"]} replace`)'
    return f'manda a quien la lleva su siguiente paso ({step})'


def _of_mission(key, rec, checkout, step, now):
    out = []
    asked = [item for item in approvals(key, rec, checkout) if item.get('status') == 'open']
    for item in asked:
        out.append((f'{rec["id"]} approval {item["id"]}', (item['id'],),
                    f'CLOCK {rec["id"]} approval {item["id"]}: solo él puede darlo: pregúntaselo ya y sigue con lo demás'))
    measured = clock(key, dict(rec, repo=rec.get('repo') or checkout), now)
    allowed = settings.progress_min(rec.get('kind') or 'support', checkout) * 60
    total = now - measured['opened']
    idle = now - measured['ran']
    if idle >= allowed and not mission_progress.waiting(rec, now):
        cause = measured['cause'] or 'nobody'
        action = _action(rec, measured, now)
        if step and cause not in ('usage limit', 'his approval'):
            action = f'es el paso de su línea `MISSION {rec["id"]} {step}`'
        out.append((f'{rec["id"]} stalled', (cause, int(measured['ran'])),
                    f'CLOCK {rec["id"]} stalled {cause} {_span(idle)}: {action}'))
    elif total >= allowed and (total - measured['worked']) * 100 > total * settings.wait_share_max_pct(checkout):
        spans = {**measured['waiting'], **measured['lost']}
        cause = max(spans, key=spans.get, default='nobody')
        share = round(100 * (total - measured['worked']) / total)
        out.append((f'{rec["id"]} waiting', (cause,),
                    f'CLOCK {rec["id"]} waiting {share}% ({cause}): quita esa espera: '
                    f'{_action(rec, dict(measured, cause=cause), now)}'))
    return out


def _usual(now):
    """{label: usual seconds} of the jobs of the machine queue, from its history."""
    import heavy_job_history
    ran = {}
    for job in heavy_job_history.fold(heavy_job_history.read(now - HISTORY_S)).values():
        if job.run_s and job.label and not job.code:
            ran.setdefault(job.label, []).append(job.run_s)
    return {label: statistics.median(times) for label, times in ran.items()}


def _queue(key, checkout, now):
    state = providers.heavy_job_state()
    if not state:
        return []
    view = machine_queue.project_view({'key': key, 'checkout': checkout}, state, now)
    out = []
    if view['queued']:
        _paths_of_lib()
        usual = _usual(now)
    for entry in view['queued']:
        job, waited, pool = entry['item'], entry['waited'], view['pools'][entry['pool']]
        label = str(job.get('label') or '-')[:60]
        free = util.num(pool['pool'].get('free_effective')) or 0
        needs = usual.get(job.get('label'))
        subject = f'queue {entry["pool"]} {job.get("queued")}'
        if free >= 1 and waited >= SLOT_FREE_S:
            why = (pool['pool'].get('admission') or {}).get('text') or 'sin motivo que lo diga'
            out.append((subject, (label, 'free'),
                        f'CLOCK queue: «{label}» espera {_span(waited)} con un hueco libre ({why}): míralo con '
                        f'`heavy-job status` y `heavy-job scan` y quita lo que lo frena'))
        elif needs and waited > needs:
            lead = max(pool['holders'], key=lambda pair: pair[1], default=None)
            behind = f', detrás de «{str(lead[0].get("label") or "-")[:60]}» ({_span(lead[1])})' if lead else ''
            out.append((subject, (label, 'long'),
                        f'CLOCK queue: «{label}» lleva {_span(waited)} esperando para {_span(max(needs, 60))} de '
                        f'trabajo{behind}: lánzalo con `heavy-job run --short`, o para el de delante si ya no sirve'))
    return out


def _cloud(checkout, now):
    folder = os.environ.get('CLOUD_TESTS_STATE', os.path.expanduser('~/.claude/state/cloud-tests'))
    common = os.path.realpath(os.path.join(checkout, '.git'))
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), '*.json'))):
        data = util.read_json(path)
        if not isinstance(data, dict) or os.path.realpath(str(data.get('common') or '')) != common:
            continue
        runs = [run for run in (data.get('runs') or {}).values() if isinstance(run, dict)]
        for name, run in sorted((data.get('runs') or {}).items()):
            if not isinstance(run, dict) or run.get('state') != 'queued':
                continue
            times = [done['finished'] - done['dispatched'] for done in runs if done.get('suite') == run.get('suite')
                     and done.get('state') == 'done' and done.get('finished') and done.get('dispatched')]
            waited = now - (util.num(run.get('queued_at')) or now)
            if times and waited > statistics.median(times):
                out.append((f'queue cloud {name}', ('cloud',),
                            f'CLOCK queue: la suite de nube «{run.get("suite")}» lleva {_span(waited)} esperando para '
                            f'{_span(statistics.median(times))} de trabajo: mira `cloud-tests status` y cancela lo que '
                            f'vaya delante y ya no sirva'))
    return out


def _paths_of_lib():
    lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if lib not in sys.path:
        sys.path.append(lib)


def calibration():
    """`resume_calibration`, which holds the stored readings of the usage windows and lives next to this package."""
    _paths_of_lib()
    import resume_calibration
    return resume_calibration


def _spenders(now, names):
    """«who 60%, who 30%»: who spent most in the last hour, by the list price of its calls."""
    try:
        import resume_cost as cost
        usage = cost.usage_watch()
        config = cost.usage_config()
        prices = config.get('prices') or {}
        spent = {}
        for call in cost.call_store(usage.path(config, 'state_dir')).between(now - PACE_WINDOW_S, now):
            if call.get('ts'):
                weights = cost.price_of(call.get('model'), prices)
                price = sum(cost.price_tokens(call.get(field), weights, field) or 0
                            for field in ('in', 'cw5', 'cw1h', 'cr', 'out')) if weights else call.get('out') or 0
                spent[call.get('session')] = spent.get(call.get('session'), 0) + price
        total = sum(spent.values())
        if not total:
            return None
        top = sorted(spent.items(), key=lambda pair: -pair[1])[:3]
        return ', '.join(f'{names.get(session, session)} {round(100 * value / total)}%' for session, value in top)
    except Exception:           # pylint: disable=broad-except
        _log('who spends')
        return None


def _pace(records, now):
    open_ = [rec for rec in records if rec['state'] == missions.OPEN]
    if not open_:
        return []
    readings = calibration()
    import resume_cost as cost
    rows = readings.read_readings(now)
    if not rows:
        if not cost.load()['enabled']:
            return []           # nothing measures the windows on this machine
        return [('pace unknown', (), 'CLOCK pace unknown: no hay ninguna lectura de la ventana de uso: mírala con '
                                     '`resume-approval` o en la app')]
    last = rows[-1]
    if now - last['at'] > PACE_STALE_S:
        return [('pace unknown', (), f'CLOCK pace unknown: la última lectura de la ventana de uso es de las '
                                     f'{_hour(last["at"])}: míralo en la app antes de lanzar más')]
    out = []
    names = {}
    for rec in open_:
        one = missions.carrier_of(rec) or {}
        if one.get('kind') == 'session':
            names[(carriers._app_record(one['id']) or {}).get('cliSessionId')] = f'«{rec.get("goal")}»'
    for window in sorted({row['window'] for row in rows if row['account'] == last['account']}):
        same = [row for row in rows if row['account'] == last['account'] and row['window'] == window]
        end = same[-1]
        recent = [row for row in same if row['at'] >= end['at'] - PACE_WINDOW_S
                  and row.get('resets_at') == end.get('resets_at')]
        span = end['at'] - recent[0]['at']
        rise = end['utilization'] - recent[0]['utilization']
        resets = util.parse_ts(end.get('resets_at'))
        if span < PACE_MIN_SPAN_S or rise <= 0 or not resets:
            continue
        used_up = end['at'] + (100 - end['utilization']) * span / rise
        if used_up >= resets:
            continue
        seen = window, end.get('resets_at'), int(now // 600)
        if seen not in _SPENT:
            if len(_SPENT) > 8:
                _SPENT.clear()
            _SPENT[seen] = _spenders(now, names)
        who = _SPENT[seen]
        out.append((f'pace {window}', (end.get('resets_at'),),
                    f'CLOCK pace {window}: {round(end["utilization"])} % gastado a {round(rise * 3600 / span)} %/h: se '
                    f'acaba a las {_hour(used_up)} y no se repone hasta las {_hour(resets)}, con {len(open_)} '
                    f'misión(es) abierta(s); más gasto en la última hora: {who or "no se pudo leer"}. Recorta: deja en '
                    f'marcha solo lo que él ordenó y para primero a quien más gasta sin orden'))
    return out


def findings(key, checkout, records, skipped, ladder, now):
    """(subject, facts, text) of the clocks of the open missions, the queues and the pace of the usage windows. A part
    that cannot be read is logged and says nothing; `skipped` tells which missions are left alone and `ladder` the step
    already asked for each one."""
    out = []
    parts = [lambda rec=rec: _of_mission(key, rec, checkout, ladder.get(rec['id']), now) for rec in records
             if rec['state'] == missions.OPEN and not skipped(rec)]
    parts += [lambda: _queue(key, checkout, now), lambda: _cloud(checkout, now), lambda: _pace(records, now)]
    for part in parts:
        try:
            out += part()
        except Exception:       # pylint: disable=broad-except  # what cannot be measured takes nothing else with it
            _log('a part of the clock')
    return out
