"""What the hooks do with the role of a work session (work_role): hold a change to the product, read the role in a brief
or a message, and compare the worktrees at the end of the turn.

  gate            PreToolUse and UserPromptSubmit, from hooks/supervised-skills-gate, when child_skills says nothing
  start_context   SessionStart, from hook.py
  at_stop         Stop, from hook.py: the decision of the other controls with what this one adds

Only a recognised change to a product file is held. Reading, asking and testing never load more than this module, the
record of the session and the reader of shell commands. A subagent is asked nothing, but its changes answer to the role
of its session: else a session without its steps would delegate the same edit.

Every entry point fails open into hook-errors.log.
"""
import copy
import hashlib
import json
import os
import re
import time

from . import child_skills, util, work_role, work_steps
from .child_skills import _context, _deny, _fails_open

FILE_TOOLS = {'Write': 'file_path', 'Edit': 'file_path', 'MultiEdit': 'file_path', 'NotebookEdit': 'notebook_path'}
SHELL_TOOLS = ('Bash', 'Monitor')
OPENERS = {'__start_session': ('background', 'prompt'), '__hand_off_to_session': ('remaining_plan',)}
COMMAND = '~/.claude/scripts/supervisor-lock'
SUPERVISION = '/' + child_skills.SUPERVISION_SKILL
OWES = f'Hasta prepara-tarea y repasa-spec no se toca el producto. Los pasos salen del disco: `{COMMAND} steps`.'
MAX_TREES = 5              # linked worktrees watched in a turn
MAX_DIRTY = 5000           # a worktree with more changed files than this is not watched
MAX_PATHS = 500            # files of one command looked at
MAX_COMMITTED = 5000       # and of its commits, those of `openspec/changes/` last
FIRST_LINES = 1 << 20      # how much of a transcript is read to know whether the session has answered yet


# ---------------------------------------------------------------------------------------------------- what is said

def _named(paths, top):
    shown = [util.clip(os.path.relpath(path, top), 90) for path in paths[:3]]
    return ', '.join(shown) + (f' y {len(paths) - 3} más' if len(paths) > 3 else '')


def _step_file(name, top):
    """The skill that writes the files of a step. A command of the same name may be something else."""
    for base, shown in ((os.path.expanduser('~/.claude'), '~/.claude'), (os.path.join(top or '', '.claude'), '.claude')):
        if os.path.isfile(os.path.join(base, 'skills', name, 'SKILL.md')):
            return f'lee y sigue `{shown}/skills/{name}/SKILL.md` (un comando del mismo nombre puede ser otra cosa)'
    return f'la skill {name} no está instalada aquí: pídesela a la supervisora'


def _lacks(standing):
    """What a feature lacks before it may change the product."""
    slug = util.clip(standing.slug or '', 60)
    if standing.state == 'nochange':
        return 'todavía no tiene un cambio de OpenSpec'
    if standing.state == 'choose':
        return f'hay varios cambios que pueden ser el suyo ({", ".join(util.clip(one, 50) for one in standing.options[:4])})'
    steps = '; '.join(f'{step["name"]} ({", ".join(step["missing"])})' for step in work_steps.blocking(standing.steps))
    return f'a su cambio «{slug}» le falta {util.clip(steps, 260)}'


def _next(standing, top):
    slug = util.clip(standing.slug or '', 60)
    if standing.state == 'choose':
        return f'Di cuál es: `{COMMAND} role feature --slug <cambio>`.'
    if standing.state == 'nochange':
        return (f'Prepáralo: {_step_file(work_steps.PREPARE, top)}. Si ya existe, nómbralo: `{COMMAND} role feature '
                f'--slug <cambio>`.')
    step = work_steps.blocking(standing.steps)[0]['name']
    return f'Ahora, {step} de «{slug}»: {_step_file(step, top)}.'


def _choice(standing):
    begin = ('Ha llegado trabajo nuevo desde que esta sesión declaró su papel: decláralo otra vez.' if standing.why == 'order'
             else 'Esta sesión trabaja en un proyecto con supervisora y no ha declarado su papel.')
    return (f'{begin}\n- feature: algo nuevo que se pide entero. Antes del código van prepara-tarea y repasa-spec, y después '
            f'run-spec. `{COMMAND} role feature [--slug <cambio>]`\n- apoyo: un arreglo, una revisión o una pieza suelta. '
            f'`{COMMAND} role support --why "<motivo concreto>"`\nEn caso de duda, feature.')


def denial(standing, session, place, paths, subagent=False, commit=False, vague=False):
    """Why a change to the product is denied, and what to do. `vague`: the command does not say which files it commits."""
    what = ('Commit con ficheros del producto: ' if commit else 'Cambio del producto: ') + _named(paths, place.top) + '.'
    if commit and vague:
        what += (' La orden no dice qué ficheros entran, así que cuentan todos los cambiados: si solo quieres algunos, '
                 'escribe sus rutas.')
    if subagent:
        reason = ('la sesión que te lanzó ha recibido trabajo nuevo y no ha vuelto a declarar su papel'
                  if standing.state == 'none' and standing.why == 'order' else
                  'la sesión que te lanzó no ha declarado su papel' if standing.state == 'none' else
                  f'la sesión que te lanzó lleva una feature y {_lacks(standing)}')
        return (f'{what} No se puede todavía: {reason}. No lo intentes de otra forma ni declares el papel por ella. Termina '
                f'ahora y devuélvele este motivo tal cual.')
    if standing.state == 'none':
        return f'{what} {_choice(standing)} Luego repite la llamada.'
    if standing.under:
        return (f'{what} El papel de apoyo se lo dio a esta sesión otra ({standing.under}) que lleva una feature, y '
                f'{_lacks(standing)}. Hasta que esa sesión haga sus pasos, esta no cambia el producto. Díselo y termina.')
    forced = ''
    if standing.forced:
        one = standing.forced
        said = f'la rama {one["value"]}' if one['kind'] == 'branch' else f'el cambio nuevo {os.path.basename(one["value"])}'
        forced = f' (lo dice {util.clip(said, 80)})'
    return (f'{what} Esta sesión lleva una feature{forced} y {_lacks(standing)}. {_next(standing, place.top)} Mientras '
            f'tanto, `openspec/changes/` se puede escribir. Si de verdad no es una feature, solo la pasa a apoyo la '
            f'supervisora: `{COMMAND} role support --session {session.app or session.cli} --why "<motivo>"`.')


def status(rec, place):
    """One line with the change of a feature and its steps, '' when it owes nothing or there is nothing to check."""
    seen = work_role.view(rec, place)
    if seen.role != work_role.FEATURE or not seen.missing:
        return ''
    done = [name for name in work_steps.STEPS if name not in seen.missing]
    return (f'Feature «{util.clip(seen.slug, 60)}»' if seen.slug else 'Feature sin cambio todavía') + (
        f': hecho {", ".join(done) or "nada"}; falta {", ".join(seen.missing)}.')


# --------------------------------------------------------------------------------------------------- before a tool

def _paths(path):
    """A path where it is and, through a link, where it ends: a command may do either."""
    return dict.fromkeys((work_steps.real(path), os.path.realpath(path)))


def _in_store(paths):
    """True when a change would touch the records, which only the `role` command writes."""
    home = os.path.realpath(util.home())
    kept = os.path.join(home, 'session-roles')
    return any(path in (home, home + '/*') or work_role._inside(path, kept) for path in paths)


def _on_somewhere(known):
    from . import settings
    return any(settings.session_roles_on(lock.get('checkout')) for lock in known)


class _Change:
    """The files one call changes, by checkout."""

    def __init__(self, session, paths, commits=(), vague=False):
        self.session, self.commits, self.vague, self.groups, self.created = session, set(commits), vague, {}, []
        for path in paths:
            place = work_role.place_of(path, session.locks)
            if place is None or not session.concerns(place.lock):
                continue
            change = work_steps.change_of(path)
            if change is None:
                self.groups.setdefault((place.top, place.tree), []).append(place)
            elif change[1] and not os.path.isdir(work_role.change_path(*change)):
                self.created.append((place._replace(tree=change[0]), change[1]))

    def product(self):
        """(place, product files) of each checkout; git is asked about each file only until one is found."""
        for places in self.groups.values():
            first = next((i for i, one in enumerate(places) if work_role.is_product(one, one.path in self.commits)), None)
            if first is not None:
                yield places[first], [one.path for one in places[first:] if work_role.is_product(one, True)]


def _goes_on(session, payload):
    """True for a subagent that may finish under the role it was launched with, although an order waits."""
    rec = work_role.read(*session.ids) or {}
    return work_role.order_pending(rec) and work_role.at_work_since(rec, session, payload.get('cwd'), payload['agent_id'])


def _judge_change(change, payload):
    """The denial of a change, or ''."""
    session, subagent = change.session, bool(payload.get('agent_id'))
    if change.created:
        def note(rec):
            for place, slug in change.created:
                work_role.note_created(rec, place, slug)
        work_role.change(session.ids, note)
    for place, files in change.product():
        def after(rec, standing, place=place, files=files):
            free = standing.state in work_role.FREE
            if rec.get('role') == work_role.FEATURE:
                work_role.remember_home(rec, place)
            if free:
                fresh = [one for one in files if one not in rec.get('touched', ())]
                if fresh and len(rec.get('touched', ())) < work_role.MAX_TOUCHED:
                    rec['touched'] = [*rec.get('touched', ()), *fresh][:work_role.MAX_TOUCHED]
            else:
                rec.update(denied=rec.get('denied', 0) + 1, last=place.top)
        standing = work_role.settle(session, place, after, subagent and _goes_on(session, payload))
        if standing.state not in work_role.FREE:
            return denial(standing, session, place, files, subagent, files[0] in change.commits, change.vague)
    return ''


def _lock_command(calls, session, subagent, cwd):
    """The denial of a `supervisor-lock` that this session may not run, or ''."""
    for args in calls:
        if subagent and args[:1] == ['role'] and {'feature', 'support'} & set(args[1:]):
            return ('Un subagente no declara el papel de su sesión. Termina y dile a la sesión que te lanzó que lo declare '
                    'ella.')
        if args[:1] in (['acquire'], ['reclaim']) and not session.outside:
            rec = work_role.read(*session.ids) or {}
            place = work_role.home_place(rec, session.locks, cwd)
            if not place or not session.concerns(place.lock) or work_role.role_of(rec, place.tree) != work_role.FEATURE:
                continue
            from . import settings
            from .work_role_cmd import READERS, ordered_here
            if not ordered_here(READERS, settings.PRESENCE_MIN, session_id=session.cli)[0]:
                ends = ('integra y despliega su cambio con su misión y sin cerrojo, con `integrate` desde su copia de trabajo, '
                        'donde esté autorizado por escrito' if settings.hierarchy_on(place.lock.get('checkout')) else
                        'publica su rama y la supervisora la integra y la despliega')
                return (f'Esta sesión lleva una feature y no toma el cerrojo de supervisión: {ends}. Solo se releva a la '
                        'supervisora si el desarrollador lo escribe en esta sesión.')
    return ''


def _brief(payload, tool):
    """The denial of a call that opens a session without saying its role, or ''."""
    from . import settings
    given = payload.get('tool_input') or {}
    fields = next(names for end, names in OPENERS.items() if tool.endswith(end))
    texts = [given[name] for name in fields if isinstance(given.get(name), str) and given[name].strip()]
    if not texts or any(text.strip().split()[0] == SUPERVISION for text in texts):
        return ''
    if work_role.marker_in('\n'.join(texts)):
        return ''
    session = work_role.Session(payload.get('session_id'), payload.get('cwd'))
    folder = given.get('cwd') if isinstance(given.get('cwd'), str) else payload.get('cwd')
    place = work_role.place_of(os.path.realpath(folder), session.locks) if folder else None
    if place is None or not session.applies(place.lock):
        return ''
    title = given.get('title') if isinstance(given.get('title'), str) else ''
    if title and child_skills._helper({'id': None, 'cli': None, 'title': title, 'cwd': folder}, [place.lock])[0]:
        return ''
    return (f'El encargo de una sesión de {util.clip(place.lock.get("project"), 60)} tiene que decir su papel en una línea '
            f'propia, y a este le falta. Añade una de estas dos y repite la llamada:\n'
            f'{work_role.marker_line(work_role.FEATURE, "<cambio o nueva>", "<objetivo>")}\n'
            f'{work_role.marker_line(work_role.SUPPORT, why="<motivo concreto>")}\n'
            f'Feature es algo nuevo que se pide entero: irá por prepara-tarea, repasa-spec y run-spec. Apoyo es un arreglo, '
            f'una revisión o una pieza suelta. En caso de duda, feature. {settings.SESSION_ROLE_MARKER} se escribe tal cual.')


def _supervised(session, folder):
    """True when what is done in this folder can matter to the control. Elsewhere a commit starts no git."""
    place = work_role.place_of(os.path.realpath(folder), session.locks) if os.path.isdir(folder) else None
    return place is not None and session.concerns(place.lock)


def _before_tool(payload):
    tool, given = payload.get('tool_name'), payload.get('tool_input') or {}
    if not isinstance(tool, str) or not isinstance(given, dict) or not child_skills.lock_names():
        return ''
    if tool.endswith(tuple(OPENERS)):
        return _brief(payload, tool)
    cwd, found, commits, vague = payload.get('cwd'), None, [], False
    if tool in FILE_TOOLS:
        path = given.get(FILE_TOOLS[tool])
        if not isinstance(path, str) or not path.strip():
            return ''
        paths = list(_paths(os.path.join(cwd or '/', os.path.expanduser(path))))
        folders = [work_steps.existing(paths[-1])]
    elif tool in SHELL_TOOLS or child_skills.TERMINAL_TOOL.fullmatch(tool):
        from . import shell_writes
        found = shell_writes.changes(given.get('command'), given.get('cwd') or cwd)
        paths = [one for path in found.paths[:MAX_PATHS] for one in _paths(path)]
        folders = found.folders
    else:
        return ''
    subagent = bool(payload.get('agent_id'))
    session = work_role.Session(payload.get('session_id'), cwd)
    if paths and _in_store(paths) and _on_somewhere(session.locks):
        return ('Los registros del papel de las sesiones no se editan a mano, tampoco desde la supervisora ni desde un '
                f'subagente. El papel se declara con `{COMMAND} role feature [--slug <cambio>]` o `{COMMAND} role support '
                '--why "<motivo>"`.')
    _watch(session, folders)
    if not paths and not found:
        return ''
    if found and found.lock_calls:
        refused = _lock_command(found.lock_calls, session, subagent, cwd)
        if refused:
            return refused
    if found and (found.commits or found.created) and not session.outside:
        judged = [commit for commit in found.commits if _supervised(session, commit.folder)]
        vague = any(commit.vague for commit in judged)
        commits = sorted((one for commit in judged for one in shell_writes.committed(commit)),
                         key=lambda one: work_steps.change_of(one) is not None)[:MAX_COMMITTED]
        paths += commits + [os.path.join(os.path.realpath(folder), work_steps.CHANGES, name, 'proposal.md')
                            for folder, name in found.created]
    return _judge_change(_Change(session, paths, commits, vague), payload)


# ----------------------------------------------------------------------------------------------------- a message

def _sent_by(payload, text, session, rec):
    """(who, id, body): `developer`, `session` (another one), `brief` (the first message of a session another one
    opened) or None for a notice that nobody wrote for this session."""
    from . import human_turns, settings
    import session_message   # scripts/lib: settings puts it on the path
    if session_message.opens_like_message(text):
        body = session_message.unframed(text)
        frame = session_message.FRAME_RE.match(text) or session_message.BARE_RE.match(text)
        attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', frame.group('attrs'))) if frame and body is not None else {}
        who, sender = 'session', attrs.get('from-session') or attrs.get('from')
        body = text if body is None else body
    elif text.startswith('Background (from the session') or _is_first(payload, session, rec):
        return 'brief', session.parent, text
    else:
        who, sender, body = 'developer', None, text
    notices = [one for one in human_turns.NOT_HUMAN_PREFIXES if not session_message.opens_like_message(one)]
    if not body or body.startswith((*notices, *settings.NOTICE_MARKERS, 'Stop hook feedback', '(Re-invocation')):
        return None, None, body
    return who, sender, body


def _is_first(payload, session, rec):
    """True for the first message of a session that another one opened. A fork carries the answers of its parent, so there
    the record says whether it has begun."""
    if session.forked:
        return not rec.get('started')
    if not session.parent:
        return False
    try:
        with open(payload.get('transcript_path') or '', errors='replace') as fh:
            return '"type":"assistant"' not in fh.read(FIRST_LINES).replace('"type": "', '"type":"')
    except (OSError, ValueError):
        return True


def _hear(rec, session, place, who, sender, body):
    """Note in the record what a message says of the role, or that other work arrived."""
    from . import developer
    if who is None:
        return
    if session.forked:
        rec['started'] = True
    marker = work_role.marker_in(body)
    boss = who == 'developer' or bool(work_role.speaks_for([sender], place, session.locks))
    by = 'developer' if who == 'developer' else 'supervisor' if boss else 'brief'
    # a support given in a brief answers to who gave it: from any other session a marker is only more work
    if marker and (boss or rec.get('under') in (None, sender)):
        role, slug, why = marker
        if role == work_role.FEATURE:
            if slug and place and work_steps.finished(work_role.holding(place, slug) or place.tree or '', slug):
                slug = None                                  # a finished change covers nothing new
            work_role.set_role(rec, role, by, why, by_id=sender, slug=slug)
            work_role.go_to_change(rec, place, session.locks)
            return
        if boss:
            work_role.grant_support(rec, by, why, by_id=sender, place=place)
            return
        if work_role.role_of(rec, place and place.tree) != work_role.FEATURE:
            work_role.set_role(rec, role, by, why, by_id=sender, under=sender)
            return
    # an unfinished feature covers what arrives while it goes on
    asks = rec.get('role') == work_role.SUPPORT or work_role.change_finished(rec, place and place.tree)
    if asks and not developer._RE_JUST_GO_ON.match(util.fold_text(body)):
        work_role.new_order(rec)


def _carry(session, place, who, sender, body):
    """Make this session the carrier of the mission its brief, its supervisor or the developer names in a line (H4). A line for
    the session when it cannot be, else ''."""
    from . import carriers, lock as lock_mod, missions
    ids = [one for one in carriers.named(body) if one != carriers.NO_MISSION] if who and place else []
    if len(ids) != 1:
        return ''
    key = lock_mod.base_key_of(place.lock)
    try:
        mission = missions.get(key, ids[0]) if missions._ID.fullmatch(ids[0]) else None
        if mission is None or carriers.carried_by(mission, session):
            return '' if mission else f'El mensaje nombra la misión {util.clip(ids[0], 60)}, que no existe en este proyecto.'
        above = missions.get(key, mission['owner']) if mission.get('owner') not in (None, missions.ROOT) else None
        if not (who == 'developer' or who == 'brief' and sender is None
                or work_role.speaks_for([sender], place, session.locks)
                or sender and (missions.carrier_of(above) or {}).get('id') == sender):
            return ''                                       # only who directs it gives a mission to somebody
        other = next(filter(None, (missions.for_session(key, one) for one in session.ids)), None)
        why = f'esta sesión ya lleva {other["id"]}' if other and other.get('state') == missions.OPEN else \
            '' if mission.get('state') == missions.OPEN else f'no está abierta ({mission.get("state")})'
        if not why and who != 'brief' and missions.pending_of(mission) and not missions.pending_expired(mission):
            why = 'se acaba de lanzar para otro'
        if not why:
            mission = carriers.promote(key, mission)
            why = 'ya tiene quien la lleva' if missions.carrier_of(mission) and not carriers.gone(mission) else ''
        if why:
            return f'Esta sesión no lleva la misión {ids[0]}: {why}. Díselo a la supervisora antes de empezar.'

        former = missions.carrier_of(mission)
        if former:                                          # it is gone; whoever takes the place first has it
            missions.update(key, ids[0], lambda rec: missions.drop_carrier(rec) if missions.carrier_of(rec) == former else None)
        missions.update(key, ids[0], lambda rec: missions.set_carrier(rec, 'session', session.app or session.cli))
    except missions.MissionError as exc:
        util.hook_log('hook-errors.log', f'mission {ids[0]} not given to {session.cli}: {exc.text}')
        return f'Esta sesión no lleva la misión {util.clip(ids[0], 60)}: {exc.text}. Díselo a la supervisora antes de empezar.'
    work_role.change(session.ids, lambda rec: rec.update(mission=ids[0], mission_key=key))
    return ''


def _message(payload):
    session = work_role.Session(payload.get('session_id'), payload.get('cwd'))
    if payload.get('agent_id') or not session.locks or not isinstance(payload.get('prompt'), str):
        return ''
    from . import human_turns, settings
    if session.outside:
        return ''
    rec = work_role.read(*session.ids) or {}
    place = work_role.home_place(rec, session.locks, payload.get('cwd'))
    text, said = human_turns.strip_reminders(payload['prompt']), ''
    if place and 'mission:' in text.lower() and settings.hierarchy_on(place.lock.get('checkout')):
        said = _carry(session, place, *_sent_by(payload, text, session, rec))
    if place and not session.concerns(place.lock):
        return said
    if place or rec or settings.SESSION_ROLE_MARKER in text:
        who, sender, body = _sent_by(payload, text, session, rec)
        if rec.get('role') or session.forked or settings.SESSION_ROLE_MARKER in body:
            rec = work_role.change(session.ids, lambda one: _hear(one, session, place, who, sender, body))
    _watch(session, [payload.get('cwd')], fresh=True)
    line = status(rec, place)
    return '\n'.join(filter(None, (said, line and f'{line} {OWES}')))


@_fails_open('')
def gate(payload):
    """What hooks/supervised-skills-gate prints for a PreToolUse or a UserPromptSubmit payload."""
    event = payload.get('hook_event_name')
    if event == 'UserPromptSubmit':
        text = _message(payload) if child_skills.lock_names() else ''
        return _context(event, text) if text else ''
    reason = _before_tool(payload) if event == 'PreToolUse' else ''
    if not reason:
        return ''
    util.hook_log('hook.log', f'work-role deny {payload.get("session_id")} {payload.get("tool_name")}'
                              f'{" (subagent)" if payload.get("agent_id") else ""}: {util.clip(reason, 160)}')
    return _deny(reason)


# -------------------------------------------------------------------------------------- the start and the end of a turn

@_fails_open('')
def start_context(payload):
    """The SessionStart text: the role this session has. `/clear` leaves a support behind, a feature goes on."""
    session = work_role.Session(payload.get('session_id'), payload.get('cwd'))
    if payload.get('agent_id') or not session.locks:
        return ''
    rec = work_role.read(*session.ids)
    if not rec or not rec.get('role') or session.outside:
        return ''
    if payload.get('source') == 'clear' and rec['role'] == work_role.SUPPORT:
        work_role.change(session.ids, lambda one: [one.pop(key, None) for key in (
            'role', 'by', 'by_id', 'why', 'at', 'under', 'order', 'order_at', 'confirmed_order')])
        return ''
    place = work_role.home_place(rec, session.locks, payload.get('cwd'))
    if place and not session.concerns(place.lock):
        return ''
    if rec['role'] == work_role.SUPPORT:
        return f'Papel de esta sesión: apoyo ({util.clip(rec.get("why") or "sin motivo escrito", 200)}).'
    line = status(rec, place)
    if line:
        return f'Papel de esta sesión: feature. {line} {OWES}'
    return f'Papel de esta sesión: feature, cambio «{util.clip(rec.get("slug") or "-", 60)}», sin pasos pendientes.'


def _turn_name(session):
    return os.path.join('turn', session.cli) if work_role._safe(session.cli) else None


def _z(text):
    return [one for one in (text or '').split('\0') if one]


def _dirty(top):
    """{path: [size, time]} of what a worktree has changed and not committed, or None when it cannot be known."""
    changed = work_steps.git(top, 'diff', '--name-only', '--no-renames', '--no-ext-diff', '-z', 'HEAD')
    fresh = work_steps.git(top, 'ls-files', '-o', '--exclude-standard', '-z')
    if changed is None or fresh is None:
        return None
    names = _z(changed) + _z(fresh)
    if len(names) > MAX_DIRTY:
        return None
    out = {}
    for name in names:
        try:
            st = os.lstat(os.path.join(top, name))
            out[name] = [st.st_size, st.st_mtime_ns]
        except OSError:
            out[name] = []
    return out


def _held_now(session, place, rec):
    """True while this session may not change the product of the checkout of `place`, or that depends on the file (an
    OpenSpec tree below the top)."""
    return work_role.judge(copy.deepcopy(rec), place).state not in ('support', 'ready')


def _watch(session, folders, fresh=False):
    """Note how a linked worktree is, once a turn, before this session works in it. `fresh`: a turn begins, and the
    worktrees of the one before are noted too. Nothing is noted while the session may change the product."""
    name = _turn_name(session)
    tops = []
    for folder in folders:
        found = work_steps.checkout_of(os.path.realpath(folder)) if folder and os.path.isdir(folder) else None
        if found and found[1] and found[0] not in tops:
            tops.append(found[0])
    if not name or not (tops or fresh):
        return
    turn = work_role._load(name) or {}
    before = turn.get('trees') or {}
    if fresh:
        tops += [top for top in before if top not in tops and os.path.isdir(top)]
    trees = {} if fresh else dict(before)
    todo = [top for top in tops if top not in trees][:max(0, MAX_TREES - len(trees))]
    if not todo and (not fresh or not before):
        return
    rec = work_role.read(*session.ids) or {} if todo else {}
    for top in todo:
        place = work_role.place_of(top, session.locks)
        watched = place and session.concerns(place.lock) and _held_now(session, place, rec)
        dirty = _dirty(top) if watched else None
        head = (work_steps.git(top, 'rev-parse', 'HEAD') or '').strip() if dirty is not None else ''
        trees[top] = {'head': head, 'dirty': dirty, 'at': int(time.time())} if head else None
    util.write_json_atomic(os.path.join(work_role.folder(), name + '.json'), {**turn, 'trees': trees})


def _tips(top):
    listed = work_steps.git(top, 'for-each-ref', '--format=%(objectname)', *work_steps.INTEGRATION)
    return list(dict.fromkeys((listed or '').split()))


def _changed(top, was):
    """The files of a worktree changed since it was noted, by hand or in commits made since then, without what an
    integration branch already has."""
    tips, now = _tips(top), _dirty(top) or {}
    names = [name for name, sign in now.items() if was['dirty'].get(name, 0) != sign]
    fresh = set(_z(work_steps.git(top, 'ls-files', '-o', '--exclude-standard', '-z'))) if names and tips else set()
    for tip in tips if names else ():
        listed = work_steps.git(top, 'diff', '--name-only', '--no-renames', '--no-ext-diff', '-z', tip, '--')
        if listed is not None:
            differ = fresh.union(_z(listed))
            names = [one for one in names if one in differ]
    head = (work_steps.git(top, 'rev-parse', 'HEAD') or '').strip()
    if head and head != was['head']:
        # a commit rebased from before counts as the old one, and one brought from another branch keeps its date
        log = work_steps.git(top, 'log', '--cherry-pick', '--right-only', '--cc', '--no-renames', '--no-ext-diff', '-z',
                             '--name-only', '--format=%x01%ct%x02', f'{was["head"]}...HEAD', *('^' + tip for tip in tips))
        for commit in (log or '').split('\x01')[1:]:
            when, _, files = commit.partition('\x02')
            if when.isdigit() and int(when) >= was['at']:
                names += [one.strip('\n') for one in files.split('\0') if one.strip('\n')]
    return sorted(set(names))


def _stop_reason(session):
    """Why the turn may not end yet: files changed in a worktree that the role does not allow. Once per set of files."""
    name = _turn_name(session)
    turn = work_role._load(name) if name else None
    rec = work_role.read(*session.ids) or {}
    for top, was in ((turn or {}).get('trees') or {}).items():
        if not was or not os.path.isdir(top):
            continue
        change = _Change(session, [os.path.join(top, one) for one in _changed(top, was)][:MAX_PATHS])
        for place, files in change.product():
            standing = work_role.judge(copy.deepcopy(rec), place)
            if standing.state in work_role.FREE:
                continue
            key = hashlib.sha1('\0'.join(files).encode('utf-8', 'surrogateescape')).hexdigest()
            held = turn.get('held_for') or []
            if key in held:
                continue
            util.write_json_atomic(os.path.join(work_role.folder(), name + '.json'),
                                   {**turn, 'held_for': [*held, key][-MAX_TREES:]})
            work_role.settle(session, place, lambda one, _: one.update(denied=one.get('denied', 0) + 1, last=place.top))
            util.hook_log('hook.log', f'work-role hold {session.cli} at the end of the turn: {_named(files, top)}')
            return ('En este turno han cambiado ficheros del producto sin que el papel de la sesión lo permita. '
                    + denial(standing, session, place, files).replace(' Luego repite la llamada.', '')
                    + ' Si esos cambios no son tuyos, termina el turno sin más.')
    return ''


@_fails_open(('', ''))
def _at_stop(payload):
    session = work_role.Session(payload.get('session_id'), payload.get('cwd'))
    if payload.get('agent_id') or not session.locks or session.outside:
        return '', ''
    reason = '' if payload.get('stop_hook_active') else _stop_reason(session)
    rec = work_role.read(*session.ids) or {}
    place = work_role.home_place(rec, session.locks, payload.get('cwd')) if rec.get('role') == work_role.FEATURE else None
    return reason, status(rec, place) if place and session.concerns(place.lock) else ''


def at_stop(decision, payload):
    """A Stop decision (its JSON, or '') with what this control adds: one more reason to hold the turn, and the line that
    says which steps are missing, shown also when nothing is held."""
    reason, line = _at_stop(payload)
    decision = child_skills.with_reason(decision, reason)
    return json.dumps({**(json.loads(decision) if decision else {}), 'systemMessage': line}) if line else decision
