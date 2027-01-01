"""The end of the ladder (R16e, R16f): long work that nobody decided or cut in an hour more is told to the owner of the machine,
once, because its supervision failed; from then on it is in the periodic report, as what somebody did decide."""
import glob
import hashlib
import os
import re
import time

from .. import appindex, census, projects, providers, reviews, settings, stalls, util
from . import engine, first, goals, left, limits, programs, share
from .limits import cap

AFTER_S = 3600                  # without a decision, from the most of the work or from its last hour
AGAIN_S = 86400
SHOWN = 5
UNREAD = 'no se puede leer qué hace'


# ---------------------------------------------------------------- what nobody decided

def undecided(task, now):
    """(since when it goes on past its most, or past its last hour, and nobody decided or cut it; its age) or None."""
    rec, mine = task['rec'], task.get('left')
    if mine is not None:
        start = left.began(mine, rec['start'])
        return max(start + cap(settings.SERVICE_MAX_MIN), mine.get('edge') or 0), now - start
    view = task['view']
    if rec.get('loose') or view['aside'] or not view['old']:
        return None
    edge = (task['found']['clock'].get('acc') or {}).get('edge') or 0
    return max(now - view['counted'] + limits.longest(view['mode']), edge), view['counted']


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


def died(case, session, snap):
    """The title of a session whose process was lost: nobody closed, archived or stopped it, nor did an account switch. Those
    let the CLI end, and it takes its record of the process away; one that is killed leaves it behind. A record of an
    earlier boot says nothing: everything ended with the machine."""
    if not any(rec.get('sessionId') == session and rec.get('pid') == case.get('pid_of') and (rec.get('startedAt') or 0) / 1000 >= snap.boot
               for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json'))):
        return ''
    records = appindex.by_cli(session, census.app_glob())
    return '' if not records or any(r['archived'] for r in records) else records[0]['title'] or 'sin título'


def lost(session, cwd, table, snap, now):
    """[item] of the long work that was cut because its session died by itself, in a project that nobody supervises."""
    found = []
    for entry in engine.cases_of(session, table):
        case = entry['case']
        if case.get('env') and case.get('ran', 0) > cap(settings.TASK_REVIEW_MIN) and now - case['at'] >= AFTER_S:
            title = died(case, session, snap)
            if title:
                found.append({'name': f'case {session} {case["id"]}', 'session': session, 'title': 'Se ha cortado un trabajo', 'text':
                              f'«{case["title"]}», del proyecto {project_name(cwd)}, se cortó a las {at(case["at"])}, cuando llevaba '
                              f'{util.span(case["ran"])}, porque la sesión «{title}» se cerró sola. No tienes que decidir nada: si todavía '
                              'hace falta, se puede volver a pedir en esa sesión.'})
    return found


def at(moment):
    return time.strftime('%H:%M', time.localtime(moment))


def notice_key(name):
    return 'work:' + hashlib.sha1(name.encode()).hexdigest()[:16]


def send(items, now):
    """The names of those that were delivered. The notice center groups them; without it, what waits for a decision goes in one."""
    sent = [i for i in items if 'text' in i and providers.notify(i['title'], i['text'], notice_key(i['name']), ttl=AGAIN_S)]
    asked = [i for i in items if 'text' not in i]
    more = {'needs': f'hand:{TRIED}', 'until_resolved': True}
    if providers.notices_grouped():
        sent += [i for i in asked if providers.notify(f'{FAILED}: {i["what"][0]}', words([i['what']]), notice_key(i['name']), **more)]
    elif asked and providers.notify(FAILED, words([i['what'] for i in asked]), 'work:undecided', state=f'{now:.0f}', **more):
        sent += asked
    return sent


FAILED = 'La supervisión ha fallado'
TRIED = 'se ha dicho a su sesión y a quien la supervisa, y nadie lo ha parado ni ha dicho hasta qué hora sigue'


def words(items):
    lines = [f'«{title}», del proyecto {project}, {what}' for title, project, what in items[:SHOWN]]
    more = f'; y {len(items) - SHOWN} más' if len(items) > SHOWN else ''
    return (f'{"; ".join(lines)}{more}. Quien lo supervisa tenía que haberlo parado o haber dicho hasta qué hora sigue, y no lo ha hecho. '
            'No tienes que decidir nada del trabajo: basta con pedir en la sesión de ese proyecto que lo paren y guarden lo hecho. No se te '
            'vuelve a avisar de él; queda en el informe periódico hasta que se cierre.')


def tell(now=None):
    """What nobody decided, what could not be looked at for as long (R13) and what died with its session, to the owner: how many
    it tells. What was decided or is gone is taken away from the screen."""
    now = time.time() if now is None else now
    if settings.TASK_REVIEW_MIN <= 0:
        return 0
    machine, found, blind, unseen = stalls.Machine(), {}, {}, set()

    def item(name, session, *what):
        return {'name': name, 'session': session, 'what': what}

    for session, cwd in sessions(machine.snap, now).items():
        try:
            if reviews.kept_still(cwd):
                unseen.add(session)
                continue
        except (Exception, SystemExit):
            pass                                        # not known to be still: it is looked at
        try:
            with engine.session_file(session, now, machine) as state, engine.ledger(cwd, now, machine) as table:
                for task in engine.look(session, cwd, state, table, now, machine):
                    name = f'{goals.key_of(cwd)} {share.mark(task["rec"])}'
                    if task.get('broken'):
                        blind[name] = item(name, session, task['title'] or 'un ayudante', project_name(cwd), UNREAD)
                    seen = undecided(task, now)
                    if seen and now - first.since(seen[0], now) >= AFTER_S:
                        busy = f', en medio de {task["under_way"]} que no se debe cortar' if task.get('under_way') else ''
                        found[name] = item(name, session, task['title'], project_name(cwd), f'lleva {util.span(seen[1])}{busy}')
                if session not in machine.cli_pids and engine.party(session, cwd) == 'alone':
                    found.update({i['name']: i for i in lost(session, cwd, table, machine.snap, now)})
        except (Exception, SystemExit) as error:
            unseen.add(session)
            name = f'session {session}'
            blind[name] = item(name, session, 'el trabajo en segundo plano de una sesión', project_name(cwd), UNREAD)
            util.hook_log('hook-errors.log', f'bounded-owner {session}: {type(error).__name__}: {error}')
    with engine.State('owner', ('told', 'blind'), now, machine.snap.boot) as data:
        since, told = {name: data['blind'].get(name) or {'at': now} for name in blind}, data['told']
        data['blind'] = since
        found = {**{name: i for name, i in blind.items() if now - since[name]['at'] >= AFTER_S}, **found}
        # decided or gone: only what could be looked at says so
        over = [name for name, v in told.items() if name not in found and name not in blind and not v.get('over') and v.get('session') not in unseen]
        if over and providers.notice_over(*map(notice_key, over)):
            for name in over:
                told[name]['over'] = True
        for name in [n for n, v in told.items() if v.get('over') and now - v['at'] >= 2 * AGAIN_S]:
            del told[name]
        new = [i for name, i in found.items() if name not in told]        # each piece of work, once
        for name in filter(told.get, found):
            told[name].pop('over', None)
        sent = send(new, now) if new else []
        told.update({i['name']: {'at': now, 'session': i['session'], **({'title': i['what'][0], 'project': i['what'][1]} if 'what' in i else {})}
                     for i in sent})
    return len(sent)


# ---------------------------------------------------------------- the periodic report

def unstopped(key, now):
    """[{title, at}] of the work of a project that its supervision did not cut in time and goes on, with when it was told."""
    told = (util.read_json(engine.base_path('owner') + '.json', {}) or {}).get('told') or {}
    return [{'title': v['title'], 'at': v['at']} for name, v in told.items() if name.startswith(f'{key} ') and v.get('title') and not v.get('over')]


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
    return [{'title': d.get('title') or 'un proceso suelto', 'until': d['until'], 'reason': d.get('reason') or '', 'order': d.get('order')}
            for d in sorted(found, key=lambda d: d.get('until') or 0) if d.get('how') == 'justified' and d['until'] > now]


def cut(key, now):
    """[{title, at}] of the work of a project that was cut in the last day with a session that is not there any more."""
    path, live = os.path.join(util.home(), 'reviews', re.sub(r'[^\w.-]', '_', f'goals-{key}') + '.json'), None
    found = []
    for entry in ((util.read_json(path, {}) or {}).get('goals') or {}).values():
        case = entry.get('case') or {}
        if case.get('env') and now - case['at'] < AGAIN_S:
            live = stalls.Machine().cli_pids if live is None else live
            if case['session'] not in live:
                found.append({'title': case['title'], 'at': case['at']})
    return sorted(found, key=lambda c: c['at'])
