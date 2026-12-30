"""Modules that an install took out of this machine, told once to a supervisor: what a session can leave out of the
override must not go without anybody hearing of it. The installer writes the note (apply.py)."""
import json
import os
import time

from . import census, lock, util


def path():
    return os.path.expanduser('~/.claude/state/toolkit-removed.json')


def gate(payload):
    """The context line for a prompt of a session that supervises, or ''."""
    if payload.get('hook_event_name') != 'UserPromptSubmit' or payload.get('agent_id') or not os.path.exists(path()):
        return ''
    sid, locks = payload.get('session_id'), lock.read_locks()
    if sid not in locks and census.local_owner_of(sid, locks) not in locks:
        return ''
    notes = util.read_json(path())
    os.remove(path())
    names = sorted({str(name) for one in notes or [] if isinstance(one, dict) for name in one.get('modules') or []})
    when = max((one.get('at', 0) for one in notes or [] if isinstance(one, dict)), default=time.time())
    text = (f'Un install del toolkit quitó de esta máquina: {", ".join(names) or "módulos que no se pueden leer"} '
            f'({time.strftime("%d/%m %H:%M", time.localtime(when))}). Sus registros se borraron. Si él no lo ha '
            'ordenado, dilo y vuelve a instalarlo.')
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}})
