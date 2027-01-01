"""What the supervisor of a scope leaves to the root when it ends, and what a scope needs to have one (supervision-hierarchy,
H1, H13, H15).

`release --handover` moves the questions, the parked work, the holds and the cloud sessions of the scope to `main` and
prints them with its sessions, which keep working: a scope without a lock is the root's own. A root that is relieved moves
nothing, because all of it is of the project already; it gets the same list."""
import json
import os
import time

from . import backlog, census, closable, cloud, missions, projects, providers, settings, subprojects, util

NO_MISSION = 12     # `acquire --subproject` of a scope that no open mission names


def acquire_refusal(project):
    """Why nobody may take the lock of this scope now, or ''. A record that cannot be read refuses nothing."""
    scope = project.get('subproject')
    if not scope or not settings.hierarchy_on(project.get('checkout')):
        return ''
    try:
        if missions.damaged(project['base_key']) or any(one.get('scope') == scope for one in _open(project['base_key'])):
            return ''
    except missions.MissionError as exc:
        util.hook_log('hook-errors.log', f'acquire of {project["key"]}: {exc.text}')
        return ''
    return (f'NO MISSION {project["key"]}: ninguna misión abierta nombra el ámbito «{scope}», y un ámbito sin misión es de la '
            f'sesión raíz. La raíz la abre con `supervisor-lock mission open --scope {scope} …` y da su línea `Mission: <id>` '
            f'a quien la lleva.')


def _open(key):
    return [one for one in missions.all(key) if one.get('state') == missions.OPEN]


def guard_refusal(owner, local):
    """Why this lock may not be on guard by what the hierarchy says, or ''. Only the root has a guard, and only when no
    mission is open. Never raises."""
    checkout = owner.get('checkout')
    try:
        if not settings.hierarchy_on(checkout):
            return ''
        if owner.get('subproject'):
            return (f'la guardia es solo de la sesión raíz. Cuando tu misión esté hecha y comprobada, ciérrala con '
                    f'`supervisor-lock mission done <id>`, suelta el ámbito con `supervisor-lock release --session {local} '
                    f'--handover`, que pasa a la raíz lo que quede, y descansa')
        if providers.pause_of(checkout) or providers.fallback_of(project=checkout):
            return ''
        from . import mission_watch    # lazily: it imports the lock
        asleep = mission_watch._asleep_entries(checkout)
        left = [one for one in _open(owner.get('key')) if not mission_watch._skipped(one, asleep)]
    except missions.MissionError as exc:
        util.hook_log('hook-errors.log', f'guard of {owner.get("key")}: {exc.text}')
        return ''
    if not left:
        return ''
    named = '; '.join(f'{one["id"]} «{util.clip(one["goal"], 80)}»' for one in left[:6])
    return (f'quedan misiones abiertas: {named}{f" y {len(left) - 6} más" if len(left) > 6 else ""}. Da a cada una su paso '
            f'(`supervisor-lock mission show <id>`): sigue con su ronda, o ciérrala si ya está hecha')


def close_round(owner, number, saw):
    """The lines the round of the root prints, and its record: a round is done with the free line of what it saw (H7),
    and tells what the control of the root counted since the last one (H38)."""
    checkout = owner.get('checkout')
    if number is None or owner.get('subproject') or not settings.hierarchy_on(checkout):
        return []
    from . import askdue, root_gate
    last = owner.get('round_done') or {}
    since = util.parse_ts(last.get('at') or owner.get('started')) or 0
    lines = [root_gate.round_line(owner.get('key'), settings, since, cwd=checkout), *askdue.undecided_line(checkout),
             *askdue.failures_line(checkout, since)]
    saw = ' '.join(str(saw or '').split())
    if saw:
        owner['round_done'] = {'round': number, 'at': util.now_iso(), 'saw': saw[:300]}
    else:
        lines.append(f'RONDA {number} SIN CERRAR: falta la línea libre. Repite el latido con --saw "<lo que has visto y no cabe en '
                     f'ninguna lista, o «nada»>"')
    return lines


def give(project, owner):
    """Move what the scope has to `main`. Returns the lines to print. Raises OSError before anything is lost: what was
    already moved is the root's and is not moved twice."""
    lines = []
    try:
        queue = providers.ask_queue_module()
    except FileNotFoundError:       # no queue is installed here
        queue = None
    scope = project.get('subproject')
    for item in queue.hand_over(project['checkout'], scope) if queue else ():
        lines.append(f'QUESTION {item["id"]} {item.get("status")} «{util.clip(item.get("question"), 120)}»')
    key, base = project['key'], project.get('base_key', project['key'])
    for name, park in _move(backlog.backlog_path(key), backlog.backlog_path(base)).items():
        lines.append(f'PARKED {name} as={_of(park, "kind")} «{util.clip(_of(park, "why"), 120)}»')
    for name, hold in _move(closable.holds_path(key), closable.holds_path(base)).items():
        if (util.num(_of(hold, 'until_epoch')) or 0) > time.time():
            lines.append(f'HOLD {name} until={_of(hold, "until")} «{util.clip(_of(hold, "reason"), 120)}»')
    runs, why = _cloud(project)
    lines += [f'CLOUD {one["id"]} {one.get("verdict")} «{util.clip(one.get("title"), 80)}»' for one in runs]
    if scope:
        subprojects.write_assignments(project, [one['id'] for one in runs], 'main')
    if why:
        lines.append(f'CLOUD not read: {why}')
    return lines


def _of(record, name):
    return (record.get(name) if isinstance(record, dict) else None) or '-'


def _cloud(project):
    try:
        rows, why = cloud.cloud_rows(project)
    except Exception as exc:
        return [], f'{type(exc).__name__}: {exc}'
    return rows or [], None if why == cloud.UNAVAILABLE else why


def _move(source, target):
    """The entries of one file of the scope, added to that of `main`, where an entry of its own stays as it is."""
    found = util.read_json(source, {})
    if not isinstance(found, dict) or not found:
        return {}
    if source == target:
        return found
    own = util.read_json(target, {})
    tmp = f'{target}.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump({**found, **(own if isinstance(own, dict) else {})}, fh, indent=2, sort_keys=True)
    os.replace(tmp, target)
    os.remove(source)
    return found


def sessions(project, owner):
    """The lines of the sessions that keep working, its own helpers among them."""
    try:
        return census.open_lines(census.open_sessions(project, owner))
    except Exception as exc:
        return [f'SESSIONS not read: {exc}']
