"""Who signs a mission that was checked (`mission sign`) and who signs a question that nothing can prove (change supervision-hierarchy, I19).

Who asks never decides alone that he is needed: another agent reads the item and signs it. Who each one is comes from the
event of the hook that saw the command (`note`), because nothing in the environment of a command tells a subagent from its
session; a command that no hook saw signs nothing (`taken`). In a project whose root can answer the root signs; where there is
none, or it is dead, asleep or paused, or it is the one who asks, a subagent that did not add the item (`refusal`)."""
import fcntl
import json
import os
import re
import time

from . import util

TICKET_S = 900          # from the hook that sees a command to the command itself
KEEP = 200
ID = re.compile(r'\b(?:q[\w-]{6,}|m-[0-9a-f]{8}|(?<=budget )root\b)')
VERB = re.compile(r'\b(?:ask-queue|mission)\b[\s\'"]+(add|sign|reword|budget)\b')
CRITERION = ('a él se le pregunta solo si ni la sesión ni sus subagentes pueden determinar si se puede seguir con seguridad. El miedo '
             'a hacerlo mal no es motivo: si tú puedes decidirlo, decídelo, anótalo y ciérralo')


def _path():
    return os.path.join(os.path.expanduser(os.environ.get('ASK_QUEUE_DIR', '~/.claude/state/ask-queue')), 'who-signs.json')


def _change(change):
    """`change(tickets)` under the lock of their file; what it returns is returned."""
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = time.time()
        kept = util.read_json(path, [])
        kept = [t for t in kept if isinstance(t, dict) and isinstance(t.get('at'), (int, float)) and now - t['at'] < TICKET_S] \
            if isinstance(kept, list) else []
        result = change(kept)
        util.write_json_atomic(path, kept[-KEEP:])
        os.chmod(path, 0o600)
        return result


def note(payload):
    """The hook saw this call: remember who makes it when it adds, signs or writes a question again."""
    command = (payload.get('tool_input') or {}).get('command') if isinstance(payload.get('tool_input'), dict) else None
    if not isinstance(command, str) or not VERB.search(command):
        return
    verbs = sorted(set(VERB.findall(command)))
    if verbs and payload.get('session_id'):
        ticket = {'session': payload['session_id'], 'agent': str(payload.get('agent_id') or ''), 'at': time.time(),
                  'verbs': verbs, 'ids': ID.findall(command), 'said': _words(command)[:8000]}
        _change(lambda tickets: tickets.append(ticket))


def _words(text):
    return re.sub(r'(?:\\n|[\W_])+', ' ', str(text or '').casefold()).strip()


def askers(session, *texts):
    """[{session, agent}] of who may be adding this question from this session: those whose command has its texts,
    whatever session the command says. With no such command seen, the program that asks by itself and says its name
    (ASK_QUEUE_PROGRAM), or else somebody of the session and it is not known who (agent None), and then nobody of it signs."""
    try:
        seen = [t for t in _change(list) if {'add', 'reword'} & set(t.get('verbs') or [])]
    except OSError:
        seen = []
    own = [t for t in seen if all(_words(one) in (t.get('said') or '') for one in texts)]
    program = os.environ.get('ASK_QUEUE_PROGRAM')
    return [{'session': one, 'agent': agent} for one, agent in sorted({(t.get('session') or '', t.get('agent') or '') for t in own})] \
        or [{'session': session, 'agent': f'program {program}' if program else None}]


def taken(session, item_id, *said, verb='sign'):
    """The agent of this session that the hook saw signing this item (or running `verb` on it) with these words ('' for the session itself), or None:
    nobody, or several at once. Who only read it, without the words of a signature, left no ticket for one. A ticket is used once,
    also when what it asks for is refused."""
    def take(tickets):
        mine = [t for t in tickets if t.get('session') == session and verb in t.get('verbs', ()) and item_id in t.get('ids', ())
                and all(_words(one) in (t.get('said') or '') for one in said if one)]
        for ticket in mine:
            ticket['ids'] = [one for one in ticket['ids'] if one != item_id]
        found = {t.get('agent') or '' for t in mine}
        return found.pop() if len(found) == 1 else None
    return _change(take)


def root_of(project, subproject=None):
    """(the live lock whose root can sign for this project or scope now, or None; every lock that is its root)."""
    from . import asleep, lock, providers
    place = os.path.realpath(str(project or ''))
    locks = [one for one in lock.all_lock_files() if os.path.realpath(str(one.get('checkout') or '')) == place
             and one.get('subproject') in (None, '', 'main', subproject)]
    locks.sort(key=lambda one: one.get('subproject') != subproject)
    # a root whose project is paused or in reserve mode reads no round either: another signs
    awake = [one for one in locks if not lock.is_stale(one) and not asleep.lock(one)
             and not (providers.pause_of(one.get('checkout')) or providers.fallback_of(project=one.get('checkout')))]
    return (awake[0] if awake else None), locks


def refusal(item, session, agent):
    """Why this agent does not sign this item, '' when it does."""
    from . import census
    own = set(census.session_aliases(session)) | {session}
    asked = [one for one in item.get('asked_by') or [] if isinstance(one, dict)]
    asks_here = [one.get('agent') for one in asked if one.get('session') in own]
    alive, _ = root_of(item.get('project'), item.get('subproject'))
    root_ids = set() if not alive else {alive.get('session_id')} | set(census.session_aliases(alive.get('session_id')))
    if alive and own & root_ids and not agent:
        return '' if '' not in asks_here and None not in asks_here else \
            'la ha registrado esta misma sesión: la firma un subagente que no sea quien la registró, no quien pregunta'
    if alive and not any(one.get('session') in root_ids and not one.get('agent') for one in asked):
        return (f'este proyecto tiene supervisora («{alive.get("title") or alive.get("session_id")}»), y la firma ella. Ya la ve en su '
                'próxima ronda')
    if not agent:
        return 'la firma un subagente que no sea quien la registró, no la sesión que pregunta. Lánzalo con este encargo: leer la ' \
               'entrada entera, aplicar el criterio y firmarla o decidirla'
    if agent in asks_here:
        return 'la ha registrado este mismo agente: la firma otro'
    if None in asks_here:
        return ('no consta quién la registró, porque ningún control vio esa orden: que quien la hizo la registre otra vez, con '
                '`ask-queue add` y el texto escrito en la propia orden')
    return ''
