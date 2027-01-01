"""The live session of each project that asks for the approvals its questions session cannot ask about (change
account-switch-wakes).

A batch is asked about in its project's questions session. After an account switch that session is usually stopped too, or is
itself one of the sessions that wait, or nobody is left to wake it: the question never reached the developer. `take` gives
those batches to ONE session of that same project he is in: the caller proves that he typed there (the prompt hook, or
`resume-approval desk`). A session is never given a batch of another project, also when he orders it there: while he types in
no session of a project, its batch stays open and its desktop notice says where it is answered. While a session holds the place
of its project no other one of it is told and no wake is owed for those batches. The place passes on when its session has no
process, or after HOLD_S without the question on its screen. Holding it approves nothing: `resume_batch.answer` asks for his
message in that session.
"""
import os
import resume_cost as cost
import resume_ledger as ledger

FILE = 'desk.json'      # {'places': {project root: {session, ids, batches, at}}}; an older file is one place for every project
HOLD_S = 3600      # how long a place lasts without a dialog on screen
OWED_S = 300       # a wake owed to a live questions session for longer than this is not going to be delivered
GONE, PAUSED = 'su carpeta ya no existe', 'su proyecto está en pausa'      # why no session of a project can ask
CALLER_ENV = ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_HOST_SESSION_ID')


def caller():
    """The ids of the session that runs this command (empty in a terminal of the owner)."""
    ids = {os.environ.get(name) for name in CALLER_ENV} - {None, ''}
    return {alias for i in ids for alias in cost.supervisor_module('census').session_aliases(i)}


def _rows():
    return list(cost.supervisor_module('cold_wake').registry_rows())


def _alive(session, rows):
    cold_wake = cost.supervisor_module('cold_wake')
    return bool(session) and cold_wake.alive(cold_wake.matching(rows, [session]))


def can_ask(batch, rows, now):
    """Whether a questions session of this batch is there to ask: it runs, it can be told (`resume_batch.blocked`), it does not
    wait for his yes itself, and the question has reached it or was only just sent."""
    import resume_batch
    if resume_batch.blocked(batch):
        return False
    wake = batch.get('wake') or {}
    reached = wake.get('delivered_at') or now - (wake.get('requested_at') or 0) <= OWED_S
    waits = resume_batch._askers(batch) & (set(batch.get('targets') or []) | set(ledger.pending()))
    return bool(reached) and not waits and any(_alive(s.get('local'), rows) or _alive(s.get('cli'), rows)
                                               for s in batch.get('questions_sessions') or [])


def _held(place, rows, now):
    """Whether the place still belongs to the session that took it."""
    if not isinstance(place.get('at'), (int, float)) or not _alive(place.get('session'), rows):
        return False
    if now - place['at'] < HOLD_S:
        return True
    path, _ = cost.supervisor_module('transcripts').session_files(place['session'], None)
    return cost.supervisor_module('recycle').open_dialog(path)


class _Roots(dict):
    """{folder: root of its project, as the queue names it (a worktree is its checkout, a folder without a project is its own), or
    None when it is gone}. Kept for one operation: each answer asks git."""

    def __missing__(self, cwd):
        self[cwd] = found = self._root(cwd)
        return found

    @staticmethod
    def _root(cwd):
        root = cost.project_of_cwd(cwd)[1]
        if not root:
            return None
        try:
            return cost.supervisor_module('providers').ask_queue_module().project_root(root)
        except (OSError, ImportError):      # no queue installed
            return os.path.realpath(root)


    def place(self, cwd):
        """What tells one project from another: the path of its root, also of one that is gone. Two may have the same name."""
        if self[cwd] or not isinstance(cwd, str):
            return self[cwd]
        shared = cost._SHARED_WORKTREE.match(cwd)
        return os.path.join(shared.group('base'), shared.group('project')) if shared else cwd


def other_project(one, other):
    """Whether two folders are of two projects. One that is not known is not another."""
    roots = _Roots()
    one, other = roots.place(one), roots.place(other)
    return bool(one and other) and one != other


def own_targets(batch):
    """The sessions of a batch, without those of another project with its name: an older version kept them together."""
    roots, pending = _Roots(), ledger.pending()
    return [t for t in batch.get('targets') or []
            if roots.place((pending.get(t) or {}).get('cwd') or batch.get('cwd')) == roots.place(batch.get('cwd'))]


def nobody_asks(batch):
    """Why no session of its project can be given a batch, or ''."""
    root = _Roots()[batch.get('cwd')]
    return GONE if not root else PAUSED if _paused(root) else ''


def _root_of_session(ids, rows, roots):
    cold_wake, stopped = cost.supervisor_module('cold_wake'), cost.supervisor_module('stopped')
    ids = sorted(ids)
    return next((roots[cwd] for cwd in (stopped.identity(i, cold_wake.matching(rows, ids))[1] for i in ids) if cwd), None)


def _root_of_batch(batch, roots):
    """The project of a batch, or None when it cannot be told or its sessions are of several (one of an older version)."""
    pending = ledger.pending()
    found = {roots[cwd] for cwd in (batch.get('cwd'), *((pending.get(t) or {}).get('cwd') for t in batch.get('targets') or []))
             if cwd} - {None}
    return found.pop() if len(found) == 1 else None


def _places(rows, now, roots):
    """{project root: the place a session of it holds}."""
    found = ledger._read_json(FILE, {})
    listed = found['places'].values() if isinstance(found.get('places'), dict) else [found]
    places = {}
    for one in listed:
        if isinstance(one, dict) and isinstance(one.get('ids'), list) and isinstance(one.get('batches'), list) \
                and _held(one, rows, now):
            root = _root_of_session(one['ids'], rows, roots)
            if root:
                places.setdefault(root, one)
    return places


def _held_batches(now, wanted):
    """The open batches of the places that `wanted` accepts, each only in a session of its own project."""
    import resume_batch
    roots, opened = _Roots(), resume_batch.open_batches()
    return [b for root, one in _places(_rows(), cost.now_of(now), roots).items() if wanted(one) and not _paused(root)
            for b in one['batches'] if b in opened and _root_of_batch(opened[b], roots) == root]


def _paused(root):
    return bool(cost.supervisor_module('providers').pause_of(root))


def held_elsewhere(ids=(), now=None):
    """The batches another session than `ids` is asking about now."""
    return set(_held_batches(now, lambda one: not set(ids) & set(one['ids'])))


def held_by(ids, now=None):
    """The open batches the session `ids` holds, oldest first."""
    return _held_batches(now, lambda one: set(ids) & set(one['ids']))


def take(session, now=None, only=None):
    """The open batches of its own project that `session` has to ask him about now. The caller has checked that he is in it.
    `only` names one batch he ordered about there: it is his, whatever its questions session could do, if it is of that project."""
    import resume_batch
    now = cost.now_of(now)
    opened = resume_batch.open_batches()
    if not opened or not session:
        return []
    ids = cost.supervisor_module('census').session_aliases(session)
    rows, roots = _rows(), _Roots()
    root = _root_of_session(ids, rows, roots)
    asleep = cost.supervisor_module('asleep')
    opened = {bid: b for bid, b in opened.items() if root and _root_of_batch(b, roots) == root
              and not all(asleep.holds(t, b.get('cwd')) for t in b.get('targets') or [])}
    if not opened or _paused(root):
        return []
    with ledger._lock():
        places = _places(rows, now, roots)
        found = places.get(root) or {}
        mine = bool(set(ids) & set(found.get('ids') or []))
        if found and not mine and not only:
            return []
        kept = set(found.get('batches') or []) if mine else set()
        due = sorted(b for b, batch in opened.items() if
                     b in kept or b == only or not (set(ids) & resume_batch._askers(batch) or can_ask(batch, rows, now)))
        if due and not (mine and due == found['batches']):
            places[root] = {'session': session, 'ids': ids, 'batches': due, 'at': now}
            ledger._write_json(FILE, {'places': places})
    return due


def of_another_project(session, folder):
    """Whether `session` is of another project than `folder`, where it may be working for a moment."""
    roots = _Roots()
    mine = _root_of_session(cost.supervisor_module('census').session_aliases(session), _rows(), roots)
    return bool(mine) and mine != roots.place(folder)


def answered_where(batch, now=None):
    """Where the question of a batch is answered, for a session of another project that names it; '' in a session that may."""
    import resume_batch
    ids = caller()
    if not ids or ids & resume_batch._askers(batch) or any(b == batch.get('id') for b in held_by(ids, now)):
        return ''
    roots = _Roots()
    mine, its = _root_of_session(ids, _rows(), roots), _root_of_batch(batch, roots)
    if its and mine == its:
        return ''
    return f"Estas sesiones paradas son de «{batch.get('project')}»: aquí no se le preguntan. {resume_batch.where(batch)}"


def instructions():
    """What the session that holds the place of its project is told to do."""
    return ('Reanudaciones pendientes: este proyecto tiene sesiones paradas que esperan el visto bueno del desarrollador, y su '
            'sesión de preguntas no puede preguntarle. Se lo preguntas tú, aquí, una sola vez. Primero lanza en segundo plano, o '
            'termina, lo que pide en su mensaje. Después ejecuta '
            '`~/.claude/scripts/resume-approval show desk --dialog` y preséntalo en UN AskUserQuestion legible '
            '(`~/.claude/rules/dialogos-de-preguntas-legibles.md`), con su línea «Mientras tanto: …». Tras su respuesta, y '
            'solo con ella, ejecuta `~/.claude/scripts/resume-approval answer desk --approve <id> ... --deny <id> ...` y '
            'sigue lo que indique. Si no contesta, no apruebes nada: siguen paradas.')
