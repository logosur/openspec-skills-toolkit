"""What the timer reads of the records (design D22, R12): the holds, to end the ones that are over and to find a held
session that woke cold without his yes, and the automatic turns, which the list of typed forms has to cover."""
import glob
import importlib.util
import json
import os
import time

from . import hold, probe, texts
from .. import settings, stopped, transcripts, util

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DAY = 86400
BACK_S = 30 * DAY
PASSES = ('granted', 'gate-off')


def _first_part():
    spec = importlib.util.spec_from_file_location('recovery_hold_first', os.path.join(LIB, 'recovery_hold_first.py'))
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def app_sessions():
    """The records of the application's sessions, as {app id: record}."""
    found = {}
    for path in glob.glob(os.path.expanduser(settings.APP_SESSIONS_GLOB)):
        record = util.read_json(path, None)
        if isinstance(record, dict):
            found[record.get('sessionId') or os.path.basename(path)[:-len('.json')]] = record
    return found


def _records(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh:
            if '"assistant"' not in line and '"user"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                yield record


def _answer(record):
    return (record.get('type') == 'assistant' and not record.get('isApiErrorMessage')
            and (record.get('message') or {}).get('model') != '<synthetic>')


def _turn(record):
    """(text, attached) of a record of the person's side; None for the result of a tool."""
    content = (record.get('message') or {}).get('content')
    if isinstance(content, str):
        return content, False
    blocks = [one for one in content or () if isinstance(one, dict)]
    if any(one.get('type') == 'tool_result' for one in blocks):
        return None
    return ('\n'.join(str(one.get('text') or '') for one in blocks if one.get('type') == 'text'),
            any(one.get('type') in ('image', 'document') for one in blocks))


def _origin(record):
    origin = record.get('origin')
    return origin.get('kind') if isinstance(origin, dict) else origin


def turns(since):
    """The turns opened after `since` in the sessions that the application has a record of."""
    for cli in sorted({one.get('cliSessionId') for one in app_sessions().values()} - {None}):
        path = transcripts.session_files(cli, '')[0]
        try:
            if not path or os.path.getmtime(path) < since - 60:    # a file's clock lags a little
                continue
            answered, scheduled = False, []
            for record in _records(path):
                if _answer(record):
                    answered = True
                    content = (record.get('message') or {}).get('content')
                    scheduled += [str((one.get('input') or {}).get('prompt') or '') for one in content or ()
                                  if isinstance(one, dict) and one.get('name') in ('ScheduleWakeup', 'CronCreate')]
                    continue
                if record.get('type') != 'user' or (util.parse_ts(record.get('timestamp')) or 0) < since:
                    continue
                said = _turn(record)
                if said:
                    yield {'text': said[0], 'attached': said[1], 'scheduled': scheduled, 'app_record': True,
                           'answered_before': answered, 'turnOrigin': record.get('turnOrigin'),
                           'origin': _origin(record), 'entrypoint': record.get('entrypoint')}
        except OSError:
            continue


def check(now=None):
    """Pass the turns that are new over lines 2 to 6 of the hook; all of the last 30 days when the list or the hook
    changed, or the result is void by them."""
    now = now or time.time()
    first, data = _first_part(), probe.load() or {}
    of = [probe.hook_digest(), first.phrases()]
    fresh = data.get('checked_of') == of and not data.get('void')
    since = data.get('checked') if fresh and data.get('checked') else now - BACK_S

    def typed(turn):
        return first.line_of(turn['text'], turn['attached'], turn['scheduled']) in (4, 5)

    probe.check_records(turns(since), typed, of, at=now)


def daily(now=None):
    """The check of the timer, once a day and only where a probe was made."""
    now = now or time.time()
    data = probe.load()
    if data and data.get('results') and now - (data.get('checked') or 0) >= DAY:
        check(now)


def _after(path, since):
    """The first answer of the model after `since`, as (epoch, tokens, the record that opened that turn) or None."""
    opener = None
    for record in _records(path):
        when = util.parse_ts(record.get('timestamp')) or 0
        if when <= since:
            continue
        if record.get('type') == 'user' and _turn(record):
            opener = record
        elif _answer(record):
            usage = (record.get('message') or {}).get('usage') or {}
            tokens = sum(usage.get(key) or 0 for key in
                         ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
            return when, tokens, opener
    return None


def _let_in(cli, until):
    try:
        with open(hold.path(cli)[:-len('.json')] + '.log', encoding='utf-8') as fh:
            rows = [json.loads(line) for line in fh]
    except (OSError, ValueError):
        return False
    return any(row.get('passed') and row.get('line') in PASSES and row.get('at', 0) <= until for row in rows)


def sweep(machine):
    """End each hold that is over. One where the model answered cold, in a turn that is not his nor let in by the gate,
    voids the probe and he is told what it cost."""
    names = [os.path.basename(one)[:-len('.json')] for one in glob.glob(os.path.join(glob.escape(hold.folder()), '*.json'))]
    apps = app_sessions() if names else {}
    for cli in names:
        data = hold.read(cli)
        if not data:
            continue
        if data.get('probe'):
            if machine.now() - data['since'] > DAY:
                hold.release(cli)
            continue
        record = apps.get(data.get('session'))
        if apps and (record is None or record.get('isArchived')):
            hold.release(cli)
            continue
        path = transcripts.session_files(cli, '')[0]
        found = _after(path, data['since']) if path else None
        if not found:
            continue
        when, tokens, opener = found
        cold = data.get('answered') is None or when - data['answered'] >= stopped.stale_after_s()
        his = opener is not None and 'human' in (opener.get('turnOrigin'), _origin(opener))
        if cold and not his and not _let_in(cli, when):
            probe.void(f'a held session woke cold without his yes ({tokens} tokens)', by='unasked')
            machine.notify(*texts.notice('unasked', data.get('project'), {'cause': tokens}))
        hold.release(cli)
