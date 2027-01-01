"""Past the most of its kind, the hour of work that no other session supervises is signed by another agent (R16e)."""
import os
import time

from .. import stalls, util
from . import worklist

CALL_S = 600                    # how old the record of the call that signs may be
CALL_WAIT_S = 2                 # the CLI may write that record a moment after the command begins
SIGN = (' Pasado su máximo nadie aprueba su propio trabajo. Da por parada o relevada la tarea con `--decide stopped|relieved`, o pide a otro '
        'agente, que no la haya lanzado, que mire qué produce y firme él mismo `~/.claude/scripts/supervisor-lock review --session {session} '
        '--task <id> --decide justified --until HH:MM --reason "…"`. Lo que nadie decide en una hora se avisa al dueño del equipo.')


def caller(asker, cwd, task_id, now):
    """(transcript of the thread whose call is running this answer or '', whether it is the main one), from what the CLI
    wrote of the call."""
    deadline = time.monotonic() + CALL_WAIT_S
    while True:
        main, paths = worklist.records_of(asker, cwd)
        found = []
        for path in filter(None, [main, *paths]):
            if now - util.file_mtime(path) > CALL_S:
                continue
            for call in (stalls.scan(path, now, main=path == main) or {}).get('pending') or []:
                if call['name'] == 'Bash' and '--decide' in call['command'] and task_id in call['command']:
                    found.append((call['start'], path, path == main))
        if found:
            return max(found)[1:]
        if time.monotonic() >= deadline:
            return '', False
        time.sleep(0.2)


def lineage(path, paths):
    """The thread of `path` and those that launched it, one above the other, as the CLI names them in the record of each helper."""
    named, found = {os.path.basename(p)[len('agent-'):-len('.jsonl')]: p for p in paths}, []
    while path and path not in found:
        found.append(path)
        path = named.get(stalls.meta_of(path)[0].get('parentAgentId'))
    return found


def unsigned(task, session, cwd, now):
    """Why an hour for work past its most that no other session supervises is not signed by another agent, or ''."""
    asker = os.environ.get('CLAUDE_CODE_SESSION_ID') or session
    path, main = caller(asker, cwd, task['id'], now)
    if not path:
        return ('no se ve qué agente lo firma: tiene que ejecutar la orden él mismo, con `--decide` y el id de la tarea escritos en ella')
    if main and asker == session:
        return 'pasado su máximo nadie aprueba su propio trabajo: que lo firme otro agente, o dalo por parado o relevado'
    paths = worklist.records_of(session, cwd)[1]
    if path in lineage(task.get('path') or task.get('parent'), paths) or task.get('path') and task['path'] in lineage(path, paths):
        return 'quien firma es la propia tarea, quien la lanzó o un ayudante suyo: tiene que ser otro agente'
    return ''
