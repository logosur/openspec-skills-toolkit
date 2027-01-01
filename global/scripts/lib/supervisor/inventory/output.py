"""`supervisor-lock inventory`: the listing a person reads and the rows other code reads (format 1).

A row, times in whole seconds since 1970: format, row, project, app_session, cli_session, pid, pid_started, reason,
since, last_step {at, kind}, open_order {kind, since, has_process}, watcher {pid}, limit_until, background
[{row, kind, label, folder, pid, pid_started, step_at}], told. Any of last_step, open_order, watcher, pid and
limit_until may be null. A null `background` could not be read and never means empty. With `--project` the row of every
session of that project, each with `alarm`."""
import json
import sys
import time

from . import memory, run

FORMAT = 1
HUNG = ('quiet', 'no-product', 'approval', 'dead', 'vacant', 'no-watcher')
NOT_LOOKED_AT = ('Not looked at in this version: helpers and background commands as rows of their own, processes '
                 'without a session, the queue of heavy work and cloud runs.')


def _int(value):
    return None if value is None else int(value)


def row(thing, verdict, kept=None):
    evidence = thing.evidence
    step, order = evidence.get('last_step'), evidence.get('open_order')
    background = evidence.get('background')
    return {'format': FORMAT, 'row': thing.id, 'project': thing.project, 'app_session': evidence.get('app_session'),
            'cli_session': evidence.get('cli_session'), 'pid': evidence.get('pid'),
            'pid_started': evidence.get('pid_started'), 'reason': verdict.reason, 'since': _int(verdict.since),
            'last_step': step and {'at': _int(step['at']), 'kind': step['kind']},
            'open_order': order and {'kind': order['kind'], 'since': _int(order['since']),
                                     'has_process': order['has_process']},
            'watcher': evidence.get('watcher'), 'limit_until': _int(evidence.get('limit_until')),
            'background': background if background is None else [dict(b, step_at=_int(b['step_at']))
                                                                  for b in background],
            'told': [{'party': t['party'], 'at': _int(t['at'])} for t in (kept or {}).get('told', [])]}


def _clock(at):
    return '-' if at is None else time.strftime('%d-%m %H:%M', time.localtime(at))


def _listing(things, verdicts, problems, unread, took, kept):
    alarms = [t for t in things if verdicts[t.id].reason]
    lines = [f'{len(things)} sessions, {len(alarms)} in alarm, looked at in {took:.1f} s']
    for thing in sorted(things, key=lambda t: (not verdicts[t.id].reason, t.project, t.id)):
        verdict, step = verdicts[thing.id], thing.evidence.get('last_step')
        if verdict.reason:
            state = f'ALARM {verdict.reason} since {_clock(verdict.since)}' + (', repeating' if verdict.repeats else '')
        elif verdict.excused:
            state = f'waiting ({verdict.excused})'
        elif verdict.deadline:
            state = f'in time until {_clock(verdict.deadline)}'
        else:
            state = 'in time'
        if kept.get(thing.id, {}).get('undelivered'):
            state += ', its notice could not be shown'
        last = f"{step['kind']} {_clock(step['at'])}" if step else '-'
        lines.append(f'{thing.id} | {thing.kind} {thing.state} | {thing.project} | {thing.label or "-"} | '
                     f'last step: {last} | {state}')
    lines += [f'Setting ignored: {name} ({problem})' for problem, name in problems]
    lines += [f'Not read: {what}' for what in unread]
    return '\n'.join(lines + [NOT_LOOKED_AT])


def _would():
    entries = memory.read()[0]['would']
    lines = [f"{_clock(e['at'])} {e['party']} | {e['row']} | {e['reason']}" for e in entries]
    return '\n'.join(lines or ['Nobody would have been told of anything.'])


def cmd_inventory(args):
    if args.would:
        print(_would())
        return 0
    if args.maker:
        run.one_pass(maker=args.maker)
        return 0
    project = run.checkout_of(args.project or args.dir) if args.project or args.dir else None
    try:
        things, verdicts, problems, unread, took = run.look(project, supervisors_only=args.hung, brief=args.hung)
    except OSError as exc:
        print(f'supervisor-lock inventory: {exc}', file=sys.stderr)
        return 1
    if args.hung:
        things = [t for t in things if verdicts[t.id].reason in HUNG]
    kept = memory.read()[0]['rows']
    if args.json:
        rows = [row(t, verdicts[t.id], kept.get(t.id)) for t in things]
        if project and not args.hung:
            rows = [dict(r, alarm=verdicts[t.id].reason is not None) for r, t in zip(rows, things)]
        print(json.dumps(rows, ensure_ascii=False))
        for what in unread:
            print(f'supervisor-lock inventory: not read: {what}', file=sys.stderr)
    else:
        print(_listing(things, verdicts, problems, unread, took, kept))
    return 0
