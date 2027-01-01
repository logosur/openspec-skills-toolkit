"""The one live session that asks for the approvals no questions session can ask about (change account-switch-wakes).

A batch is asked about in its project's questions session. After an account switch that session is usually stopped too, or is
itself one of the sessions that wait, or nobody is left to wake it: the question never reached the developer. `take` gives
those batches, of every project, to ONE session he is in: the caller proves that he typed there (the prompt hook, or
`resume-approval desk`). While that session holds the place no other one is told and no wake is owed for them. The place
passes on when its session has no process, or after HOLD_S without the question on its screen. Holding it approves nothing:
`resume_batch.answer` asks for his message in that session.
"""
import os
import resume_cost as cost
import resume_ledger as ledger

FILE = 'desk.json'
HOLD_S = 3600      # how long a place lasts without a dialog on screen
OWED_S = 300       # a wake owed to a live questions session for longer than this is not going to be delivered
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


def place(now=None):
    """The place somebody holds: {session, ids, batches, at}, or {}."""
    found = ledger._read_json(FILE, {})
    return found if found and _held(found, _rows(), cost.now_of(now)) else {}


def held_elsewhere(ids=(), now=None):
    """The batches another session than `ids` is asking about now."""
    found = place(now)
    return set() if not found or set(ids) & set(found['ids']) else set(found['batches'])


def held_by(ids, now=None):
    """The open batches the session `ids` holds, oldest first."""
    import resume_batch
    found = place(now)
    mine = found['batches'] if found and set(ids) & set(found['ids']) else []
    return [b for b in mine if b in resume_batch.open_batches()]


def take(session, now=None, only=None):
    """The open batches `session` has to ask him about now. The caller has checked that he is in it. `only` names one batch
    he ordered about there: it is his, whatever its questions session could do."""
    import resume_batch
    now = cost.now_of(now)
    opened = resume_batch.open_batches()
    if not opened or not session:
        return []
    ids = cost.supervisor_module('census').session_aliases(session)
    rows = _rows()
    with ledger._lock():
        found = ledger._read_json(FILE, {})
        mine = bool(set(ids) & set(found.get('ids') or []))
        if found and not mine and not only and _held(found, rows, now):
            return []
        kept = set(found.get('batches') or []) if mine else set()
        due = sorted(b for b, batch in opened.items() if batch.get('targets') and (
            b in kept or b == only or not (set(ids) & resume_batch._askers(batch) or can_ask(batch, rows, now))))
        if due and due != found.get('batches') or due and not mine:
            ledger._write_json(FILE, {'session': session, 'ids': ids, 'batches': due, 'at': now})
    return due


def instructions(count):
    """What the session that holds the place is told to do."""
    return (f'Reanudaciones pendientes: {count} proyecto(s) tienen sesiones paradas que esperan el visto bueno del '
            'desarrollador, y sus sesiones de preguntas no pueden preguntarle. Se lo preguntas tú, aquí, una sola vez y por '
            'todos a la vez. Primero lanza en segundo plano, o termina, lo que pide en su mensaje. Después ejecuta '
            '`~/.claude/scripts/resume-approval show desk --dialog` y preséntalo en UN AskUserQuestion legible '
            '(`~/.claude/rules/dialogos-de-preguntas-legibles.md`), con su línea «Mientras tanto: …». Tras su respuesta, y '
            'solo con ella, ejecuta `~/.claude/scripts/resume-approval answer desk --approve <id> ... --deny <id> ...` y '
            'sigue lo que indique. Si no contesta, no apruebes nada: siguen paradas.')
