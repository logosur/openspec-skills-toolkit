"""All the time that agents can give one piece of work, however many sign and however often (R16f): then it is cut. Only an
order of the owner, named by the id of the message that he typed, lets it go on."""
import contextlib
import os
import re

from .. import human_turns, recycle, settings, util
from . import account, limits, worklist

SHOWN = 3
SAME_S = 600                    # the CLI may write one message of his twice, each time with its own id
GIT = re.compile(r'\bgit(?:\s+-[Cc]\s+\S+|\s+-\S+)*\s+(?:merge|rebase|cherry-pick|revert|am)\b')
DEPLOY = re.compile(r'^(?:[\w.]+[:-])?(?:deploy|despliegue|desplegar)(?![a-z])', re.I)


def last(view, now):
    """The latest hour that agents can give, one after the other."""
    return now - view['counted'] + limits.total(view['mode'])


def over(view):
    """True when its time is spent and no order of its owner lets it go on."""
    return bool(view['spent'] and not view['allowed'] and not view['aside'])


def under_way(task, tasks, snap):
    """What the work is in the middle of, which is never cut whatever its hour, or ''."""
    mine = [task] + [t for t in tasks if t['type'] == 'command' and task.get('path') and t.get('parent') == task['path']]
    pids = {p for t in mine for pid, _ in t['commands'] for p in snap.subtree(pid) if p in snap.procs}
    for line in (' '.join(snap.procs[p]['argv']) for p in pids):
        if GIT.search(line):
            return 'un merge o un rebase'
        if any(DEPLOY.match(os.path.basename(word)) for word in re.split(r'[\s;&|\'"()]+', line)):
            return 'un despliegue'
    if task['type'] != 'agent':
        return ''
    folders = {task['cwd'], last_folder(task['path'])} | {snap.cwd(pid) for t in mine for pid, _ in t['commands']}
    return 'un merge o un rebase' if recycle.git_busy(filter(None, folders), limits.cap(settings.TASK_MAX_MIN)) else ''


def last_folder(path):
    """The folder in which a helper last was, as the CLI writes it in each record, or ''."""
    for line in human_turns.readable(path):
        named = re.search(rb'"cwd":\s*"([^"]+)"', line)
        if named:
            return named[1].decode('utf-8', 'replace')
        if line.strip():
            break
    return ''


def messages(asker, session, cwd, since):
    """[{id, at, text}] of what the owner typed after `since` in the session that signs or in that of the work, newest first."""
    found = []
    for path in filter(None, dict.fromkeys(worklist.records_of(s, cwd)[0] for s in (asker, session))):
        with contextlib.suppress(OSError, TimeoutError):        # what could be read before is his all the same
            for at, rec in human_turns.typed_records(path, since):
                if rec.get('uuid') and at > since:
                    found.append({'id': rec['uuid'], 'at': at, 'text': human_turns.human_text(rec)})
    return sorted(found, key=lambda m: -m['at'])


def order(args, used, session, cwd, since):
    """(the message of the owner that `--order` names, '') or (None, why not). What it means is not judged here: it is kept
    whole, it gives one hour and no more, and the periodic report shows it."""
    asker = os.environ.get('CLAUDE_CODE_SESSION_ID') or session
    known = [m for m in messages(asker, session, cwd, since)
             if not any(m['id'] == u['id'] or m['text'] == u['text'] and abs(m['at'] - u['at']) <= SAME_S for u in used)]
    named = next((m for m in known if m['id'] == args.order), None)
    if named:
        return named, ''
    some = '; '.join(f'{m["id"]}, de las {account.clock_time(m["at"])}: «{util.clip(m["text"], 80)}»' for m in known[:SHOWN])
    return None, (f'gastó a las {account.clock_time(since)} todo el tiempo que se le puede dar: párala, guarda lo hecho y da lo que queda a '
                  'otro nuevo. Solo sigue por una orden del dueño: un mensaje suyo posterior a esa hora que hable de este trabajo, con '
                  '`--order <id del mensaje>`, y cada uno vale una vez. '
                  + (f'Ha escrito después: {some}' if some else 'No ha escrito nada después'))


def give(args, acc, until, top, session, cwd, now):
    """'' when `until` is within what agents can give, or an order of the owner gives it; else why not."""
    acc.pop('order', None)
    if until <= top:
        return ''
    if top > now:
        return (f'entre todos solo se le puede dar hasta las {account.clock_time(top)}: di esa hora o una anterior, y que para entonces haya '
                'acabado o esté repartido')
    named, why = order(args, acc.get('orders') or [], session, cwd, top)
    if named:
        acc.update(order=named, orders=(acc.get('orders') or []) + [named])
    return why
