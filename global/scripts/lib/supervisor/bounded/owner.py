"""The end of the ladder (R16e): long work that nobody decided in an hour more is told to the owner of the machine, once a
day; and what somebody did decide goes in the periodic report."""
import glob
import os
import re
import time

from .. import projects, providers, reviews, settings, stalls, util
from . import engine, goals, left, limits, programs, share
from .limits import cap

AFTER_S = 3600                  # without a decision, from the most of the work or from its last hour
AGAIN_S = 86400
SHOWN = 5
UNREAD = 'no se puede leer qué hace'


# ---------------------------------------------------------------- what nobody decided

def undecided(task, now):
    """(since when it goes on past its most with no decision, the last decision, its age) or None."""
    rec, mine = task['rec'], task.get('left')
    if mine is not None:
        edge = mine.get('edge') or 0
        return max(rec['start'] + cap(settings.SERVICE_MAX_MIN), edge), edge, now - rec['start']
    view = task['view']
    if rec.get('loose') or view['aside'] or not view['old']:
        return None
    edge = (task['found']['clock'].get('acc') or {}).get('edge') or 0
    return max(now - view['counted'] + limits.longest(view['mode']), edge), edge, view['counted']


def sessions(snap, now):
    """{session: folder} of those with work that was seen alive, with a case open, or that left old processes behind."""
    found = {}
    for path in glob.glob(os.path.join(util.home(), 'reviews', '*.bounded.json')):
        data = util.read_json(path, {})
        if isinstance(data, dict) and data.get('cwd') and (data.get('tasks') or data.get('left')):
            found[os.path.basename(path)[:-len('.bounded.json')]] = data['cwd']
    for path in glob.glob(os.path.join(util.home(), 'reviews', 'goals-*.json')):
        for entry in ((util.read_json(path, {}) or {}).get('goals') or {}).values():
            case = entry.get('case') or {}
            if case.get('cwd'):
                found.setdefault(case['session'], case['cwd'])
    for session, tops in programs.started_by(snap).items():
        cwd = snap.cwd(tops[0])
        if session not in found and cwd and any(left.old(snap.procs[pid]['start'], now) for pid in tops):
            found[session] = cwd
    return found


def project_name(cwd):
    try:
        return projects.resolve(cwd)['name']
    except (Exception, SystemExit):
        return os.path.basename(os.path.realpath(cwd))


def words(items):
    lines = [f'«{title}», del proyecto {project}, {what}' for title, project, what in items[:SHOWN]]
    more = f'; y {len(items) - SHOWN} más' if len(items) > SHOWN else ''
    return (f'{"; ".join(lines)}{more}. Nadie ha dicho hasta qué hora sigue ni lo ha parado. Di en la sesión de ese proyecto si tiene '
            'que seguir o pararse. Mañana se te vuelve a avisar si sigue igual.')


def tell(now=None):
    """One notice for everything that nobody decided, and for what could not be looked at for as long (R13): how many it names."""
    now = time.time() if now is None else now
    if settings.TASK_REVIEW_MIN <= 0:
        return 0
    machine, found, blind = stalls.Machine(), [], {}
    for session, cwd in sessions(machine.snap, now).items():
        try:
            if reviews.kept_still(cwd):
                continue
        except (Exception, SystemExit):
            pass                                        # not known to be still: it is looked at
        try:
            with engine.session_file(session, now, machine) as state, engine.ledger(cwd, now, machine) as table:
                for task in engine.look(session, cwd, state, table, now, machine):
                    name, edge = f'{goals.key_of(cwd)} {share.mark(task["rec"])}', (task['found']['clock'].get('acc') or {}).get('edge') or 0
                    if task.get('broken'):
                        blind[name] = edge, (task['title'] or 'un ayudante', project_name(cwd), UNREAD)
                    seen = undecided(task, now)
                    if seen and now - seen[0] >= AFTER_S:
                        found.append((name if task.get('left') is None else f'loose {task["id"]}', seen[1],
                                      (task['title'], project_name(cwd), f'lleva {util.span(seen[2])}')))
                if session not in machine.cli_pids and engine.party(session, cwd) == 'alone':
                    found += [(f'case {session} {f["case"]["id"]}', 0, (f['case']['title'], project_name(cwd),
                               f'se cortó hace {util.span(now - f["case"]["at"])} y su sesión ya no está'))
                              for f in engine.cases_of(session, table) if now - f['case']['at'] >= AFTER_S]
        except (Exception, SystemExit) as error:
            blind[f'session {session}'] = 0, ('el trabajo en segundo plano de una sesión', project_name(cwd), UNREAD)
            util.hook_log('hook-errors.log', f'bounded-owner {session}: {type(error).__name__}: {error}')
    with engine.State('owner', ('told', 'blind'), now, machine.snap.boot) as data:
        since = data['blind'] = {name: data['blind'].get(name) or {'at': now} for name in blind}
        named = {name for name, *_ in found}
        found += [(name, *said) for name, said in blind.items() if now - since[name]['at'] >= AFTER_S and name not in named]
        named = {name for name, *_ in found}
        told = data['told'] = {k: v for k, v in data['told'].items() if k in named or now - v['at'] < 2 * AGAIN_S}
        # what was cut does not change, and nobody is left to close it: it is said once
        new = [(name, edge, item) for name, edge, item in found if name not in told or not name.startswith('case ')
               and now - told[name]['at'] >= AGAIN_S or told[name]['edge'] != edge]
        if not new or not providers.notify('Trabajo sin decidir', words([item for *_, item in new])):
            return 0
        told.update({name: {'at': now, 'edge': edge} for name, edge, _ in new})
    return len(new)


# ---------------------------------------------------------------- the periodic report

def justified(key, now):
    """[{title, until, reason}] of the work of a project that goes on until an hour that somebody gave."""
    folder, found = os.path.join(util.home(), 'reviews'), []
    table = (util.read_json(os.path.join(folder, re.sub(r'[^\w.-]', '_', f'goals-{key}') + '.json'), {}) or {}).get('goals') or {}
    for entry in table.values():
        found.append(((entry.get('clock') or {}).get('acc') or {}).get('decided') or {})
    for path in glob.glob(os.path.join(folder, '*.bounded.json')):
        data = util.read_json(path, {}) or {}
        if data.get('left') and data.get('cwd') and goals.key_of(data['cwd']) == key:
            found += data['left'].values()
    return [{'title': d.get('title') or 'un proceso suelto', 'until': d['until'], 'reason': d.get('reason') or ''}
            for d in sorted(found, key=lambda d: d.get('until') or 0) if d.get('how') == 'justified' and d['until'] > now]
