"""One look at the machine (find, measure, judge), and the pass that remembers it.

`look` reads and changes nothing. `one_pass(now, maker)` is what the timer and a watcher run: a look with limits of time,
merged into the memory, and the notice of the owner of the machine. `notice(supervisor)` is what the watcher of a
supervisor, or the end of its turn, prints: its `UNACCOUNTED` line, once. Neither stops nor wakes anything."""
import contextlib
import io
import os
import signal
import threading
import time

from .. import projects, providers, settings
from . import memory, rules, sources

MODES = ('off', 'shadow', 'on')
PASS_BUDGET_S, SOURCE_BUDGET_S, THING_BUDGET_S = 20, 8, 2
OLDEST_SHOWN = 3
NAMED_TOGETHER = 10


NUMBERS = ('gap_min', 'repeat_min', 'owner_after_min', 'owner_repeat_min', 'pass_budget_s', 'source_budget_s',
           'thing_budget_s', 'together_min', 'together_window_min')


def config():
    """The `inventory` key of `supervision.json`. What has the wrong shape is left out, so the code's value counts."""
    value = settings.load_raw('supervision').get('inventory')
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items()
            if k in ('mode', 'limits') or k in NUMBERS and isinstance(v, (int, float)) and not isinstance(v, bool)}


def checkout_of(path):
    """The main checkout of a project, so that any of its worktrees names it."""
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return projects.resolve(path)['checkout']
    except SystemExit:
        return os.path.realpath(path)


class TooLong(BaseException):
    """Not an Exception: whatever a source catches, its time is up."""


def _limited(seconds, call):
    if not seconds or threading.current_thread() is not threading.main_thread():
        return call()

    def stop(*_):
        raise TooLong(f'took more than {seconds} s')
    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return call()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def _measured(source, ref, ctx, seconds=None):
    try:
        thing = _limited(seconds, lambda: source.measure(ref, ctx))
        if not isinstance(thing, sources.Thing):
            raise TypeError(f'not a thing: {type(thing).__name__}')
        return thing
    except (Exception, TooLong) as exc:      # one that breaks is said; the others are still looked at
        return sources.Thing(id=f"session:{ref['id']}", kind='supervisor' if ref['lock'] else 'session', state='rest',
                             project=ref['project'], error=f'{type(exc).__name__}: {exc}')


def look(project=None, supervisors_only=False, brief=False):
    """(things, {id: Verdict}, problems, [what was not read], seconds). OSError when the machine cannot be read.

    With `brief` what costs is looked at only for the rows that are in alarm without it, and then judged again."""
    ctx = sources.context()
    ctx.brief = brief
    began = time.monotonic()
    things, looked, unread = [], [], []
    for source in sources.sources():
        try:
            refs = source.find(ctx, supervisors_only=supervisors_only)
        except Exception as exc:
            raise OSError(f'the {source.NAME} could not be listed: {type(exc).__name__}: {exc}')
        for ref in refs:
            if project and ref['project'] != project or supervisors_only and not ref['lock']:
                continue
            things.append(_measured(source, ref, ctx))
            looked.append((source, ref))
    verdicts, problems = rules.judge(things, ctx.now, config())
    if brief:
        ctx.brief = False
        things = [_measured(*one, ctx) if verdicts[thing.id].reason else thing for thing, one in zip(things, looked)]
        verdicts, problems = rules.judge(things, ctx.now, config())
    unread.extend(f'{t.id}: {t.error}' for t in things if t.error)
    return things, verdicts, problems, unread, time.monotonic() - began


def mode():
    value = config().get('mode', 'off')
    return value if value in MODES else 'off'


def _refs(source, ctx, seconds):
    refs = _limited(seconds, lambda: source.find(ctx, supervisors_only=False))
    if not isinstance(refs, list) or not all(isinstance(r, dict) and r.get('id') for r in refs):
        raise TypeError(f'not a list of things: {type(refs).__name__}')
    return refs


def _seen(now, before):
    """What a pass found. `before` are the rows it remembers: the longest unread are looked at first."""
    settled = config()
    seen = {'things': [], 'failed': {}, 'not_looked': [], 'lost': ''}
    try:
        ctx = sources.context(now)
    except OSError as exc:
        seen['failed']['processes'] = str(exc)
        seen['not_looked'] = list(before)
        return seen
    ctx.brief = True
    end = time.monotonic() + settled.get('pass_budget_s', PASS_BUDGET_S)
    per_source = settled.get('source_budget_s', SOURCE_BUDGET_S)
    per_thing = min(settled.get('thing_budget_s', THING_BUDGET_S), per_source)
    found = []
    for source in sources.sources():
        try:
            refs = _refs(source, ctx, per_source)
        except (Exception, TooLong) as exc:
            seen['failed'][source.NAME] = f'{type(exc).__name__}: {exc}'
            continue
        refs.sort(key=lambda r: (before.get(f"session:{r['id']}") or {}).get('looked_at') or 0)
        for ref in refs:
            if time.monotonic() > end:
                seen['not_looked'].append(f"session:{ref['id']}")
                continue
            ctx.brief = True
            thing = _measured(source, ref, ctx, per_thing)
            found.append((source, ref, thing))
    things = [thing for _, _, thing in found]
    verdicts = rules.judge(things, ctx.now, settled)[0]
    ctx.brief = False                                   # the waits, only of what is in alarm without them
    for n, (source, ref, thing) in enumerate(found):
        if verdicts[thing.id].reason and not thing.error:
            found[n] = (source, ref, _measured(source, ref, ctx, per_thing))
    things = [thing for _, _, thing in found]
    verdicts = rules.judge(things, ctx.now, settled)[0]
    seen['things'] = [(source.NAME, thing, verdicts[thing.id], _answers(thing, things)) for source, _, thing in found]
    return seen


def _answers(thing, things):
    found = rules.owner(thing, things)
    return found.split(':', 1)[-1]


def one_pass(now=None, maker='timer'):
    """One remembered pass; the memory it leaves, or None when the inventory is off or another pass keeps the lock."""
    level = mode()
    if level == 'off':
        return None
    now = time.time() if now is None else now
    try:
        with memory.locked():
            data, lost = memory.read()
            error = ''
            try:
                seen = _seen(now, data['rows'])
            except Exception as exc:
                error = f'{type(exc).__name__}: {exc}'
                data['makers'][maker] = {'end': now, 'error': error}
                memory.write(data)
                return data
            seen['lost'] = lost
            memory.merge(data, seen, now, config())
            complete = not seen['failed'] and not seen['not_looked']
            if complete:
                data['complete_at'] = now
            data['makers'][maker] = {'end': now, 'error': ', '.join(seen['failed'])}
            _tell_owner(data, now) if level == 'on' else _shadow(data, now)
            memory.write(data)
            return data
    except OSError:
        return None


def _shadow(data, now):
    for row in data['rows'].values():
        new = [party for party in row['tell'] if party not in row.get('would', [])]
        if new:
            row['would'] = row.get('would', []) + new
            data['would'] += [{'at': now, 'party': party, 'row': row['id'], 'reason': row['alarm']['reason']}
                              for party in new]
    data['would'] = data['would'][-memory.WOULD_KEPT:]


def _day(at):
    return time.strftime('%d-%m %H:%M', time.localtime(at))


def _line(rows):
    """One entry for each alarm, the oldest first: the rows that stopped together are one."""
    alarms, together = [], {}
    for row in sorted(rows, key=lambda r: r['alarm']['since']):
        if row.get('group'):
            together.setdefault(row['kind'], []).append(row)
        else:
            since = row['alarm']['since']
            alarms.append((since, f"{row['id']} {row['label']!r} ({row['alarm']['reason']} since {_day(since)})"))
    for kind, members in together.items():
        group = members[0]['group']
        more = len(members) - NAMED_TOGETHER
        alarms.append((group['since'], f"{len(members)} {kind}{'s' if len(members) > 1 else ''} of {group['of']} that "
                       f"stopped together since {_day(group['since'])} (look for the common cause): "
                       + ', '.join(r['id'] for r in members[:NAMED_TOGETHER]) + (f' and {more} more' if more > 0 else '')))
    shown = '; '.join(text for _, text in sorted(alarms)[:OLDEST_SHOWN])
    more = len(alarms) - OLDEST_SHOWN
    return f'{len(alarms)} not advancing: {shown}' + (f'; and {more} more' if more > 0 else '')


def _tell_owner(data, now):
    """One grouped notice on the desktop. What could not be shown is not told, and is sent again."""
    settled = config()
    due = [r for r in data['rows'].values() if memory.due(r, 'owner', now, settled)]
    if not due:
        return
    told = providers.notify('Supervision: something is not advancing', _line(due), 'supervision:inventory')
    for row in due:
        if told:
            memory.mark_told(row, 'owner', now)
            row.pop('undelivered', None)
        else:
            row['undelivered'] = now


def notice(supervisor, now=None, said=None):
    """The line a supervisor has to hear now, or None. Giving it counts as telling it.

    `said(seconds)` gives the ids of the sessions that other signals named in that time: their rows count as told."""
    if mode() != 'on':
        return None
    now = time.time() if now is None else now
    settled = config()
    try:
        with memory.locked():
            data = memory.read()[0]
            rows = [r for r in data['rows'].values() if r['answers'] == supervisor and 'supervisor' in r['tell']]
            due = [r for r in rows if memory.due(r, 'supervisor', now, settled)]
            if not due:
                return None
            named = said(settled.get('repeat_min', memory.REPEAT_MIN) * 60) if said else set()
            heard = [r for r in rows if r['id'].split(':', 1)[-1] in named]
            rows = [r for r in rows if r not in heard]
            for row in heard:
                if row in due:
                    memory.mark_told(row, 'supervisor', now)
            told = any(r in due for r in rows)
            for row in rows if told else []:
                memory.mark_told(row, 'supervisor', now)
            memory.write(data)
            return f'UNACCOUNTED {_line(rows)}' if told else None
    except OSError:
        return None
