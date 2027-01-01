"""`supervisor-lock limits-check`: whether the records allow the notices to be switched on (R16b, R16c, D15).

The ceilings are part of the order and are never raised to pass. The notices are switched on here and nowhere else."""
import glob
import json
import os
import time
from collections import Counter, defaultdict

from .. import settings, transcripts
from . import goals, record, share, worklist
from .limits import cap

HUNG_MAX = 0.05                 # of the tasks that ended well, those told as hung
LINES_MAX = 8                   # lines a day about them, for one project
LINES_DAYS = 0.1                # the days in which there may be more
ACCEPTED = ('', 'account')       # the rule accepts it, though the words or the account of R16d may be missing
REFUSED_MAX = 0.05              # of the `correcto` of helpers that ended well, those refused
KINDS = {'still': 'una que se para', 'loop': 'una que da vueltas', 'wait': 'una que espera para siempre'}
LATE_S = 60
NAMES = 60


def hhmm(at):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(at))


def percent(part, of):
    return f'{100 * part / of:.1f} %' if of else '0 %'


def listed(names):
    names = sorted(names)
    return ', '.join(names[:NAMES]) + (f' y {len(names) - NAMES} más' if len(names) > NAMES else '')


# ---------------------------------------------------------------- the figures

def well(row):
    """True for a task that ended with 0, also when the rule took its end for a cut. That of a helper says it in `how`."""
    return row.get('code') == 0 and (row['how'] in ('result', 'neither') or row['how'] == 'cut' and row['type'] != 'agent')


def key(row):
    return row.get('session'), row['id']


def false_ones(rows):
    """The certain notices that a later record proves untrue: [{id, at, said, then}]."""
    out, ends, lives = [], defaultdict(list), defaultdict(list)
    cases = {key(r): r for r in rows if r['e'] == 'case'}
    for row in rows:
        if row['e'] == 'ended':
            ends[key(row)].append(row)
        elif row['e'] in ('notice', 'answer') and row.get('fact') != 'end':
            lives[key(row)].append(row)
    seen = set()
    for row in rows:
        if row['e'] != 'notice' or row.get('cls') != 'certain' or (key(row), row['fact'] == 'end') in seen:
            continue
        then = ''
        if row['fact'] == 'end':
            how = (cases.get(key(row)) or {}).get('how', 'lost')
            said = f'acabó sin que nadie viera cómo ({how}), a las {hhmm(row["t"])}'
            begun = (cases.get(key(row)) or {}).get('start')
            # a helper may be woken again after it failed: what was said of it was true
            alive = [r for r in lives[key(row)] if r['t'] > row['t'] and r.get('start') == begun] if row['type'] != 'agent' else []
            then = f'seguía viva a las {hhmm(alive[0]["t"])}' if alive else seen_end(row, how)
        else:
            said = f'seguía en marcha a las {hhmm(row["t"])}, con {int(row["age"] // 60)} min'
            over = next((r for r in ends[key(row)] if r.get('start', 0) <= row['t'] and r['at'] < row['t'] - LATE_S), None)
            if over and over['at'] >= row['t'] - row['age'] - LATE_S:
                then = f'había acabado a las {hhmm(over["at"])}'
        if then:
            seen.add((key(row), row['fact'] == 'end'))
            out.append({'id': row['id'], 'at': row['t'], 'said': said, 'then': then})
    return out


def seen_end(row, how):
    """What the record of the task says now of an end that was told as not seen, when it is dated before the notice."""
    folder = transcripts.projects_dir()
    main = glob.glob(os.path.join(folder, '*', glob.escape(row['session']) + '.jsonl'))
    below = glob.glob(os.path.join(folder, '*', glob.escape(row['session']), 'subagents', '**', 'agent-*.jsonl'), recursive=True)
    if row['type'] == 'agent':
        path = next((p for p in below if os.path.basename(p) == f'agent-{row["id"]}.jsonl'), None)
        try:
            end = path and worklist.helper_end(path, row['id'], time.time(), True)
        except OSError:
            end = None
        return f'acabó bien a las {hhmm(end[1])}' if end and end[0] == 'result' and end[1] < row['t'] else ''
    told = goals.notice(main + below, row['id']) if how in ('lost', 'environment') else None
    if told and told[2] and told[2] < row['t']:
        return f'su registro dice que acabó a las {hhmm(told[2])}' + (f' con código {told[0]}' if told[0] is not None else '')
    return ''


def trees(rows):
    """The loose processes that a notice named, by what the watchers read of them: {nobody launched them, all of them}."""
    read = [r for r in rows if r['e'] == 'notice' and 'tree' in r]
    return {'trees': sorted({r['id'] for r in read if r['tree']}), 'trees_read': len({key(r) for r in read})}


def figures(rows, days):
    """Everything that the ceilings are compared with."""
    ends = {}
    for row in rows:
        if row['e'] == 'ended':
            ends[key(row)] = row
    good = {k: r for k, r in ends.items() if well(r)}
    notices = [r for r in rows if r['e'] == 'notice']
    hung = {key(r) for r in notices if r['fact'] in ('limit', 'old', 'case')} & set(good)
    blind = sum(not good[k].get('measured') for k in hung)
    lines, about = defaultdict(set), defaultdict(set)
    for row in notices:
        if key(row) in good:
            place = record.day_of(row['t']), row.get('project') or good[key(row)].get('project') or ''
            lines[place].add((int(row['t'] // 60), row.get('line')))
            about[place].add(row['id'])
    answers = [r for r in rows if r['e'] == 'answer' and r['type'] == 'agent' and key(r) in good]
    table = defaultdict(dict)
    for (day, project), found in lines.items():
        table[project][day] = len(found)
    return {'rule': record.RULE, 'days': sorted(days), 'tasks': len(ends), 'well': len(good),
            # `unmeasured`: past their limit and nobody can say whether they advanced; they count against the rule (R16b)
            'hung': {'told': len(hung), 'of': len(good), 'unmeasured': blind, 'known': len(hung) - blind, 'known_of': len(good) - blind,
                     'ids': sorted(k[1] for k in hung)},
            'lines': {p: dict(sorted(d.items())) for p, d in table.items()},
            'about': {f'{day} {project}': sorted(ids) for (day, project), ids in about.items()},
            'refused': {'told': sum(r['why'] not in ACCEPTED for r in answers), 'of': len(answers),
                        'ids': sorted({r['id'] for r in answers if r['why'] not in ACCEPTED})},
            **trees(notices),
            'certain': dict(Counter(r['fact'] for r in notices if r.get('cls') == 'certain')),
            'false': false_ones(rows)}


# ---------------------------------------------------------------- the verdict

def provoked(rows, names):
    """({task: the kind of its hang, or None}, what is wrong with them). Only what the live watchers wrote counts."""
    found, wrong = {}, []
    for task in dict.fromkeys(names):
        told = [r for r in rows if r['e'] == 'notice' and r['id'] == task and r['fact'] in ('limit', 'old', 'nothing')]
        first = min(told, key=lambda r: r['t'], default=None)
        found[task] = None
        if first is None:
            wrong.append(f'la tarea provocada {task} no tiene ningún aviso: la regla no la habría visto')
            continue
        limit = max(first.get('limit') or 0, cap(settings.TASK_HARD_LIMIT_MIN)) + cap(settings.TASK_REVIEW_GRACE_MIN)
        if first['counted'] > limit + LATE_S:
            wrong.append(f'el aviso de la tarea provocada {task} llegó tarde: a los {int(first["counted"] // 60)} min')
            continue
        found[task] = first.get('kind') or 'still'
    lacking = [words for kind, words in KINDS.items() if kind not in found.values()]
    if lacking:
        wrong.append('faltan cuelgues provocados, con `--provoked <tarea>`: ' + ', '.join(lacking))
    return found, wrong


def problems(seen):
    """What is missing or over, in words."""
    out, hung, refused = [], seen['hung'], seen['refused']
    if len(seen['days']) < settings.LIMITS_DAYS_MIN:
        out.append(f'faltan días medidos: {len(seen["days"])} de {settings.LIMITS_DAYS_MIN}')
    if seen['tasks'] < settings.LIMITS_TASKS_MIN:
        out.append(f'faltan tareas terminadas: {seen["tasks"]} de {settings.LIMITS_TASKS_MIN}')
    if hung['told'] > HUNG_MAX * hung['of']:
        blind = (f', {hung["unmeasured"]} de ellas sin medir: no se sabe si avanzaban. De las que sí se sabe, {hung["known"]} de '
                 f'{hung["known_of"]} ({percent(hung["known"], hung["known_of"])})') if hung['unmeasured'] else ''
        out.append(f'avisadas como colgadas y acabaron bien: {hung["told"]} de {hung["of"]} ({percent(hung["told"], hung["of"])}; '
                   f'máximo 5 %){blind}: {listed(hung["ids"])}')
    for project, days in seen['lines'].items():
        over = {day: n for day, n in days.items() if n > LINES_MAX}
        if len(over) > LINES_DAYS * max(1, len(seen['days'])):
            for day, n in over.items():
                out.append(f'{n} líneas sobre trabajo sano el {day} en {project or "un proyecto"} (máximo {LINES_MAX} en nueve días '
                           f'de cada diez): {listed(seen["about"][f"{day} {project}"])}')
    if refused['told'] > REFUSED_MAX * refused['of']:
        out.append(f'`correcto` rechazados a ayudantes que acabaron bien: {refused["told"]} de {refused["of"]} '
                   f'({percent(refused["told"], refused["of"])}; máximo 5 %): {listed(refused["ids"])}')
    if seen['trees']:
        out.append(f'avisos sobre procesos que nadie lanzó como trabajo: {listed(seen["trees"])}')
    return out


def false_words(found):
    if not found:
        return []
    return [(f'{len(found)} aviso seguro falso' if len(found) == 1 else f'{len(found)} avisos seguros falsos')
            + ': ' + '; '.join(f'{f["id"]}: se dijo que {f["said"]}; {f["then"]}' for f in found)]


def cmd_limits_check(args):
    now = time.time()
    rows, days = record.read(now)
    live, notes = rows, []
    if args.replay:
        from . import replay
        rows, days, notes = replay.rebuilt(now, settings.LIMITS_DAYS_MIN)
    seen = figures(rows, days)
    if args.replay:
        seen['false'] = false_ones(live)        # a rebuilt record has no certain notices of its own, nor loose processes
        seen.update(trees(live))
    seen['provoked'], wrong = provoked(live, args.provoked or [])
    seen['problems'] = problems(seen) + wrong + false_words(seen['false'])
    seen['notes'], seen['passed'] = notes, not seen['problems']
    if seen['passed']:
        record.switch_on(now, {k: seen[k] for k in ('days', 'tasks')} | {'hung': seen['hung']['told'], 'of': seen['hung']['of']})
    if args.json:
        print(json.dumps(seen, indent=2, ensure_ascii=False))
        return 0 if seen['passed'] else 1
    print(f'limits-check: {"PASA" if seen["passed"] else "NO PASA"} (regla {record.RULE}, {len(seen["days"])} días medidos, '
          f'{seen["tasks"]} tareas terminadas, {"registros rehechos" if args.replay else "registros de los vigilantes"})')
    for text in seen['problems']:
        print(f'- {text}')
    for text in notes:
        print(f'· {text}')
    print(f'· {seen["hung"]["told"]} de {seen["hung"]["of"]} que acabaron bien, avisadas como colgadas; {seen["refused"]["told"]} de '
          f'{seen["refused"]["of"]} `correcto` de ayudantes, rechazados; avisos seguros: {sum(seen["certain"].values())}')
    print('· ' + (f'{seen["trees_read"]} procesos sueltos con aviso, ' + (f'{len(seen["trees"])} que nadie lanzó como trabajo' if
                  seen['trees'] else 'ninguno era de los que nadie lanza como trabajo') if seen['trees_read'] else
                  'procesos sueltos: limits-check no tiene datos para este techo, ningún vigilante ha registrado un aviso sobre uno'))
    if share.recorded_words():
        print(share.recorded_words())
    return 0 if seen['passed'] else 1
