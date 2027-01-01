"""All the time that agents can give one piece of work, however many sign and however often (R16f): then it is cut. Only an
order of the owner, named by the id of the message that he typed, lets it go on."""
import contextlib
import json
import os
import re

from .. import human_turns, providers, recycle, settings, util
from . import account, limits, programs, worklist

SHOWN = 3
SAME_S = 600                    # the CLI may write one message of his twice, each time with its own id
USED = 'used-orders'            # the messages of his that were already a yes, for the whole machine; nothing deletes it
GIT = {'merge', 'rebase', 'cherry-pick', 'revert', 'am'}
GIT_WITH_VALUE = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path'}
DEPLOY = re.compile(r'(?:[\w.]+[:-])?(?:deploy|despliegue|desplegar)', re.I)
ORDERS = {'make', 'npm', 'pnpm', 'yarn', 'bun', 'composer', 'ddev'}        # they run the order that their first word names
MENTIONS = (('un despliegue', re.compile(r'deploy|desplieg|desplegar', re.I)),
            ('un merge o un rebase', re.compile(r'(?<![a-z])merge|rebase|cherry-pick|(?<![a-z])revert', re.I)))


def last(view, now):
    """The latest hour that agents can give, one after the other."""
    return now - view['counted'] + limits.total(view['mode'])


def over(view):
    """True when its time is spent and no order of its owner lets it go on."""
    return bool(view['spent'] and not view['allowed'] and not view['aside'])


def parts(task, tasks, snap):
    """(the work and the commands of a helper, its processes)."""
    mine = [task] + [t for t in tasks if t['type'] == 'command' and task.get('path') and t.get('parent') == task['path']]
    return mine, {p for t in mine for pid, _ in t['commands'] for p in snap.subtree(pid) if p in snap.procs}


def runs(words):
    """What these words run when they are, whole, a merge, a rebase or a deploy, or ''. A word among the arguments of another
    program is not one: `git merge-base`, or a reader of `deploy.log`."""
    name, rest = programs.program(words)
    if name == 'git':
        n = 0
        while n < len(rest) and rest[n].startswith('-'):
            n += 2 if rest[n] in GIT_WITH_VALUE else 1
        return 'un merge o un rebase' if rest[n:n + 1] and rest[n] in GIT else ''
    said = [w for w in rest if not w.startswith('-') and w not in ('run', 'run-script', 'exec')]
    if DEPLOY.fullmatch(name) or name in ORDERS and said and DEPLOY.fullmatch(said[0]):
        return 'un despliegue'
    line = ' '.join(words[len(words) - len(rest) - 1:]) if name else ''
    first = len(line.split(' ')[0])
    return 'un despliegue' if any(found and found.start() < first for found in (
        re.search(pattern, line) for pattern in providers.deploy_patterns())) else ''


def under_way(task, tasks, snap):
    """What the work is proved to be in the middle of, which is never cut whatever its hour, or '': what it runs is one, or git
    says so in the folder where it runs."""
    mine, pids = parts(task, tasks, snap)
    for words in [programs.simple(command) for t in mine for _, command in t['commands']] + [snap.procs[p]['argv'] for p in pids]:
        found = runs(words or [])
        if found:
            return found
    folders = {task['cwd'], last_folder(task['path']) if task.get('path') else ''} | {snap.cwd(pid) for pid in pids}
    return 'un merge o un rebase' if recycle.git_busy(filter(None, folders), limits.cap(settings.TASK_MAX_MIN)) else ''


def mentions(task, tasks, snap):
    """What its command or its name only speaks of, so that whoever is told looks before cutting, or ''."""
    mine, pids = parts(task, tasks, snap)
    text = '\n'.join([t.get(k) or '' for t in mine for k in ('title', 'command')] + [' '.join(snap.procs[p]['argv']) for p in pids])
    return next((name for name, word in MENTIONS if word.search(text)), '')


def state_of(task, tasks, snap):
    """{under_way, mentions}: proved, in doubt, or neither (R16f)."""
    found = under_way(task, tasks, snap)
    return {'under_way': found, 'mentions': '' if found else mentions(task, tasks, snap)}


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


@contextlib.contextmanager
def used_orders():
    """The messages already used, in one file of the machine, under its lock. ValueError when it is there and cannot be read:
    which of his messages are spent is not known then."""
    from . import engine
    with engine.State(USED, ('used',)) as data:
        path = engine.base_path(USED) + '.json'
        if os.path.exists(path):
            with open(path) as fh:
                kept = json.load(fh)
            if not isinstance(kept, dict) or not isinstance(kept.get('used'), dict) \
                    or not all(isinstance(v, dict) and util.num(v.get('at')) is not None for v in kept['used'].values()):
                raise ValueError('it is not the table of used messages')
        yield data['used']


def order(args, written, used, since):
    """(the message of the owner that `--order` names among those `written` and not `used`, '') or (None, why not). What it means
    is not judged here: it is kept whole, it gives one hour and no more, and the periodic report shows it."""
    known = [m for m in written
             if m['id'] not in used
             and not any(m['text'] == u.get('text') and abs(m['at'] - u['at']) <= SAME_S for u in used.values())]
    named = next((m for m in known if m['id'] == args.order), None)
    if named:
        return named, ''
    some = '; '.join(f'{m["id"]}, de las {account.clock_time(m["at"])}: «{util.clip(m["text"], 80)}»' for m in known[:SHOWN])
    return None, (f'gastó a las {account.clock_time(since)} todo el tiempo que se le puede dar: párala, guarda lo hecho y da lo que queda a '
                  'otro nuevo. Solo sigue por una orden del dueño: un mensaje suyo posterior a esa hora que hable de este trabajo, con '
                  '`--order <id del mensaje>`, y cada uno vale una vez, para un solo trabajo. '
                  + (f'Ha escrito después: {some}' if some else 'No ha escrito nada después'))


def give(args, acc, until, top, session, cwd, now):
    """'' when `until` is within what agents can give, or an order of the owner gives it; else why not."""
    acc.pop('order', None)
    if until <= top:
        return ''
    if top > now:
        return (f'entre todos solo se le puede dar hasta las {account.clock_time(top)}: di esa hora o una anterior, y que para entonces haya '
                'acabado o esté repartido')
    # read before the lock: it may take longer than another signer waits for the table
    written = messages(os.environ.get('CLAUDE_CODE_SESSION_ID') or session, session, cwd, top)
    try:
        with used_orders() as used:
            named, why = order(args, written, used, top)
            if named:
                used[named['id']] = {'at': named['at'], 'text': named['text'], 'used': now}
                acc['order'] = named
            return why
    except TimeoutError:
        return ('otra sesión está firmando en este momento y no se ha podido mirar qué mensajes del dueño se usaron ya. El tuyo no se ha '
                'gastado: vuelve a intentarlo con la misma orden. Por esto no se para el trabajo')
    except (OSError, ValueError) as error:
        util.hook_log('hook-errors.log', f'bounded-orders {session}: {type(error).__name__}: {error}')
        return ('ningún mensaje del dueño vale ahora como permiso: no se puede leer cuáles se usaron ya '
                f'({os.path.join(util.home(), "reviews", USED)}.json). Este trabajo no sigue: páralo y guarda lo hecho')
