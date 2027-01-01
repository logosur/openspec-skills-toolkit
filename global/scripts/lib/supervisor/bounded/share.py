"""Whether the limits speak, and what is written down while they do not (R16, R16a, D15).

`rule` is the whole of what is only recorded: one look at one task over the clock in which each review counts as answered.
The watchers run it over the work that is alive, and the replay over the work that was (`replay`)."""
import contextlib
import os
import re

from .. import settings, waits
from . import exits, goals, limits, overdue, progress, programs, record, worklist
from .limits import cap

RULE = record.RULE
folder = record.folder


def speaks():
    """True when the setting asks for the notices and the check passed for this version of the rule. The setting alone
    never switches them on."""
    return record.speaks()


def recorded_words():
    """What the list of tasks and the check say while part of the notices is only written down, or ''."""
    if speaks():
        return ''
    asked = ' El ajuste `limits_mode` los pide, pero sin esa comprobación no basta.' if settings.CONFIG['limits_mode'] == 'on' else ''
    return (f'Hasta que pase `supervisor-lock limits-check`, solo se registra, y no se avisa, lo que parece colgado por debajo de '
            f'{settings.TASK_MAX_MIN} min, lo que da vueltas, los intentos cortados y los procesos '
            f'sueltos por debajo de {settings.SERVICE_MAX_MIN} min.{asked}')


# ---------------------------------------------------------------- the rule

def refusal(clock, view, seen, loop, gone, now):
    """Why `correcto` would be refused, as one word, or ''."""
    if not exits.untrue(clock, view, seen, loop, gone, now):
        return ''
    still = clock.get('reviewed') and (seen.get('advanced') or 0) <= clock['reviewed']
    return 'old' if view['old'] and not view.get('allowed') else 'loop' if loop else 'gone' if gone else 'still' if still else 'past'


def given(found, clock, view, seen, start, now, party):
    """Count as given the time that this party could give (R6, R6b). Work that never showed a measure gets none: nobody
    could say that it advances, and a hang would hide behind it."""
    if view['aside'] or not (view['mode'] == 'service' or seen.get('measured')):
        return False
    top = limits.longest(view['mode']) if party == 'session' else view['counted'] + cap(settings.TASK_HARD_LIMIT_MIN)
    return not limits.declare(found, clock, view, int(top // 60), party, seen, start, now)


def rule(found, clock, view, seen, start, loop, gone, now):
    """One look: [what would be written down]. It moves `clock` as if the session had answered and time had been given."""
    rows = []
    if view['due']:
        clock.setdefault('due', view['owed'])
    else:
        clock.pop('due', None)
        clock.pop('ruled', None)
    if 'due' in clock and now - (clock.get('asked') or 0) >= cap(settings.TASK_REVIEW_MIN):
        why = refusal(clock, view, seen, loop, gone, now)
        # a service, or a test that advances, gets the time it needs from its own session
        if not view['old'] and not loop and (view['mode'] == 'service' or view['mode'] == 'test' and view['past']) \
                and given(found, clock, view, seen, start, now, 'session'):
            why = ''
        elif not why:
            limits.approved(clock, view, (seen.get('advanced') or 0) > (clock.get('reviewed') or start), now)
        else:
            clock.update(asked=now, answered=now)
        rows.append({'e': 'answer', 'why': why})
    if overdue.due(clock, view, now):
        clock.update(told=now, ruled=now)
        rows.append({'e': 'notice', 'cls': 'recorded', 'fact': 'limit'})
        given(found, clock, view, seen, start, now, 'supervisor')
    return rows


# ---------------------------------------------------------------- what was seen

def kind_of(task, loop):
    """How the work looks: it repeats (`loop`), it waits (`wait`) or nothing moves (`still`)."""
    if loop:
        return 'loop'
    command = task.get('command') or ''
    return 'wait' if task.get('nothing') or command and (programs.clock_wait(command) or waits.parse_wait(command)) else 'still'


def project_of(rec):
    """The key of the project, from the folder that its goal begins with."""
    words = (rec.get('goal') or '').split(' ')
    folder = next((' '.join(words[:n]) for n in range(1, len(words)) if os.path.isdir(' '.join(words[:n]))), words[0])
    with contextlib.suppress(Exception, SystemExit):
        return goals.key_of(folder)
    return ''


def name(session, rec):
    return {'id': rec['id'], 'type': rec['type'], 'session': session, 'project': rec.get('project') or project_of(rec),
            'start': rec['start'], 'loose': bool(rec.get('loose'))}


def measured(rec, seen):
    """True when the program could read whether the work advances."""
    return rec['type'] == 'agent' or bool(seen.get('measured'))


def tree(task):
    """{'tree': whether nobody launched a loose process as work}, read below the shells that start it, where the list does not
    look; {} for anything else."""
    snap = task.get('snap')
    if not task['rec'].get('loose') or not snap or not task['commands'] or task['commands'][0][0] not in snap.procs:
        return {}
    pid = task['commands'][0][0]
    while programs.name_of(programs.exe_of(snap, pid)) in programs.SHELLS and len(snap.children.get(pid) or ()) == 1:
        pid = next(iter(snap.children[pid]))
    return {'tree': worklist.nobody_s(snap, pid, task.get('cwd'))}


def facts(session, task, view):
    rec, seen, loop = task['rec'], task['seen'], progress.stuck(task['seen'])
    return dict(name(session, rec), **tree(task), kind=kind_of(task, loop), measured=measured(rec, seen), advanced=seen.get('advanced') or 0,
                top=max((c[0] for file in (seen.get('counts') or {}).values() for c in file.values()), default=0), news=len(seen.get('lines') or []), procs=len(task.get('pids') or ()),
                line=view['pool'] if view['queued'] and view['pool'] else session,
                **{k: view[k] for k in ('mode', 'age', 'counted', 'limit', 'tries', 'queued', 'moving', 'aside')})


def certain(session, task, now):
    """The notice that the supervisor got about a live task since the last look."""
    rec, mine, view = task['rec'], task['found']['clock'], task['view']
    at = mine.get('told') or 0
    if at < rec['start'] or at <= rec.get('noted', 0):
        return
    rec['noted'] = at
    fact = 'nothing' if task.get('nothing') else 'old' if view['counted'] - (now - at) >= limits.longest(view['mode']) else 'account'
    row = facts(session, task, view)
    row.update(e='notice', cls='certain', fact=fact, age=view['age'] - (now - at), counted=view['counted'] - (now - at))
    record.write(now, [dict(row, t=at)])


# ---------------------------------------------------------------- what the engine calls

def step(session, task, shadow, view, gone, now):
    """One look at a live task while the rule is only recorded."""
    rec = task['rec']
    rec.setdefault('project', project_of(rec))
    record.looked(now)
    table = record.opened(session)
    if table.pop(mark(rec), None):              # it is alive again: its cut try is not open
        record.keep_open(session, table, now)
    certain(session, task, now)
    rows = rule(task['found'], shadow, view, task['seen'], rec['start'], progress.stuck(task['seen']), gone, now)
    if rows:
        seen = facts(session, task, view)
        record.write(now, [dict(seen, **row) for row in rows])


def answered(session, task, why, now):
    """A real `correcto`, once the limits speak: `why` is '', the word of what refused it, or `account`."""
    record.write(now, [dict(facts(session, task, task['view']), e='answer', why=why)])


def blind(session, error, now):
    """The supervisor was told that a session could not be looked at (R13)."""
    record.write(now, [{'e': 'notice', 'cls': 'certain', 'fact': 'look', 'id': session, 'type': 'session', 'session': session,
                        'line': session, 'error': error, 'age': 0, 'counted': 0}])


def ended(session, rec, found, how, code, at, now):
    told = (found.get('clock') or {}).get('told') or 0
    rows = []
    if told > max(rec.get('noted', 0), rec['start']) and not speaks():
        rows.append(dict(name(session, rec), t=told, e='notice', cls='certain', fact='account', line=session,
                         age=told - rec['start'], counted=told - rec['start']))
    rows.append(dict(name(session, rec), e='ended', at=at, code=code, how=how, tested=rec.get('tested') or 0,
                     measured=measured(rec, rec.get('seen') or {})))
    record.write(now, rows)


def mark(rec):
    """What tells one goal from another, without its command."""
    return str(progress.mark_of(rec['goal']))


def case(session, rec, found, now):
    """A case was opened. What is not certain of it is only written down: `told` does it when its moment comes."""
    opened = found['case']
    row = dict(name(session, rec), how=opened['how'], sure=opened['sure'], at=opened['at'])
    record.write(now, [dict(row, e='case')])
    if not opened['sure'] and not speaks():
        shadow = found['shadow']                # the minutes of `overdue.case_due`
        at = shadow['told'] + overdue.every() if shadow.get('told') else \
            min(shadow.get('due') or opened['at'], opened['at']) + cap(settings.TASK_REVIEW_GRACE_MIN)
        age = sum(c['seconds'] for c in found['cuts'])
        notice = dict(row, e='notice', cls='recorded', fact='case', line=session, age=age, counted=age)
        table = dict(record.opened(session), **{mark(rec): [at, notice]})
        record.keep_open(session, table, now)


NAMED = re.compile(r'(ayudante|orden) (\S+) «')


def told(session, items, now):
    """What the supervisor was told in this poll. Of live work, while the rule is only recorded, the next look writes it."""
    record.looked(now)
    table = record.opened(session)
    due = [name for name, (at, _) in table.items() if at <= now]
    rows = [table.pop(name)[1] for name in due]
    if due:
        record.keep_open(session, table, now)
    for item in items:
        found = NAMED.match(item['name'])
        if not found or item.get('live') and not item.get('left') and not speaks():
            continue
        certain_one = item.get('left') or not item.get('live')
        rows.append({'e': 'notice', 'cls': 'certain' if certain_one else 'recorded', 'line': session, 'session': session,
                     'fact': 'old' if item.get('left') else 'limit' if item.get('live') else 'end', 'id': found[2],
                     'type': 'agent' if found[1] == 'ayudante' else 'command', 'age': item['age'], 'counted': item['age'],
                     **({'loose': True, 'start': item['start']} if item.get('left') else {}), **item.get('tree', {})})
    record.write(now, rows)
