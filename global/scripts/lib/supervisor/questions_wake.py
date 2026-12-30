"""ANSWERED: the supervisor learns that its questions session got an answer.

The questions session lives at the top level of the app's sidebar, so the app no longer tells the supervisor when it
ends a turn. The watcher (`wait --owner`, also on guard and with the questions session in `--exclude`) prints one
`ANSWERED` line instead, from two triggers:

- the queue: an item of the project's ask-queue became `answered` within ANSWERED_WINDOW_S; each id once, recorded in
  <home>/announced/<key>.answered.json through cloud.announce_once (its 48 h history outlives the window);
- the turn: the questions session registered in the lock completed more turns than last recorded in
  <home>/announced/<key>.questions-turns.json (first sight, another id or fewer turns are recorded silently).

While the questions session is live and busy the queue trigger is held (it records each answer, then ends its turn), so
one batch of answers wakes the supervisor once, with the turn; an answer held longer than ANSWERED_HOLD_S fires alone.
The two files the census reads (the CLI status and the app's turn count) are written by different processes, so a
poll can see the session idle before its turn count moved (or a half-written status file as not busy): a busy-to-idle
change with no turn yet keeps the answers held for ANSWERED_SETTLE_S more (`memory`, kept by the watcher between its
polls); if no turn arrives by then they fire alone.
What is announced is recorded before it is printed, under the store lock, so a later poll or wait never repeats it.
Advisory: the caller logs any failure and prints nothing for it.
"""
import os
import time

from . import closable, cloud, human_turns, lock as lock_mod, providers, subprojects, told, util

ANSWERED_WINDOW_S = 24 * 3600   # an answer older than this is never announced
ANSWERED_HOLD_S = 600           # an answer held while the questions session is busy fires alone after this long
ANSWERED_SETTLE_S = 5           # after busy -> idle, answers wait this long for the turn count, written by another process


def queue_source(project):
    """(ask-queue module, the project's queue file, its scope), resolved once per wait (`project_root` runs git);
    (None, None, None) when no ask-queue is installed. The scope is `main` or a subproject id for a scoped project
    and None for an unscoped one (the whole queue, as before)."""
    try:
        q = providers.ask_queue_module()
    except (OSError, ImportError):
        return None, None, None
    return q, q.queue_path(q.project_root(project['checkout'])), subprojects.queue_scope(project)


def recent_answers(source, now):
    """{id: answered epoch} for the items of the queue answered within ANSWERED_WINDOW_S, of the source's scope."""
    q, path = source[0], source[1]
    scope = source[2] if len(source) > 2 else None
    if q is None or not path or not os.path.isfile(path):
        return {}
    found = {}
    for item in q.read_items(path):
        if item.get('status') != 'answered' or (scope is not None and not q.in_scope(item, scope)):
            continue
        when = q.parse_ts(item.get('answered_ts'))
        if when is None:
            continue
        stamp = when.timestamp()
        if now - stamp <= ANSWERED_WINDOW_S:
            found[str(item['id'])] = stamp
    return found


def announced_path(key, name):
    return os.path.join(util.home(), 'announced', f'{key}.{name}.json')


def unannounced(key, answers):
    """The ids of `answers` not announced yet (read without recording)."""
    data = util.read_json(announced_path(key, 'answered'), {})
    data = data if isinstance(data, dict) else {}
    return {i: t for i, t in answers.items() if i not in data}


def answer_since(row, since):
    """The epoch of the newest genuine developer input in the questions session's transcript after `since` (a typed
    message or an answered dialog, `human_turns.last_human_input`: a turn a session or a scheduled task opened, such as the
    wake line of a supervisor, is not one), None when there is none, and True when it cannot be told (no transcript on
    the row, or a read that failed): then the turn count alone decides, as it always did."""
    path = row.get('transcript') if row else None
    if not path:
        return True
    try:
        return human_turns.last_human_input(path, since + 0.001)
    except (OSError, TimeoutError):
        return True


def turn_trigger(key, mailbox, row):
    """(old, new) when the registered questions session completed more turns than last recorded and the developer
    answered in between, else None. Records the current count in every case it can read one (first sight, another id,
    fewer turns, a turn nobody answered: silently); `human_at` is the newest developer input already accounted for."""
    if not mailbox or not row or row.get('turns') is None:
        return None
    turns = int(row['turns'])
    path = announced_path(key, 'questions-turns')
    state = util.read_json(path, {})
    state = state if isinstance(state, dict) else {}
    old = util.num(state.get('turns'))
    human_at = util.num(state.get('human_at'))
    grown = state.get('id') == mailbox and old is not None and turns > old
    answered = None
    if grown:
        answered = answer_since(row, human_at if human_at is not None else util.file_mtime(path))
    with lock_mod.Store():
        # the file may have changed since it was read: the count of the one that wrote last is the one that counts
        state = util.read_json(path, {})
        state = state if isinstance(state, dict) else {}
        if state.get('id') != mailbox or util.num(state.get('turns')) != old:
            grown, answered, old = False, None, util.num(state.get('turns'))
        fired = (int(old), turns) if grown and answered is not None else None
        if not fired:
            write_count(path, state, mailbox, turns, human_at, answered)
    if fired:   # the turn is told: its count waits for the line
        told.after(lambda: save_told_turn(path, mailbox, turns, human_at, answered))
    return fired


def write_count(path, state, mailbox, turns, human_at, answered):
    """Record the count of `turns` when the file, read as `state`, says another; the caller holds the lock."""
    if state.get('id') != mailbox or util.num(state.get('turns')) != turns:
        if state.get('id') != mailbox or human_at is None:
            human_at = time.time()   # first sight or another session: what is already there is not new
        elif isinstance(answered, float):
            human_at = answered
        util.write_json_atomic(path, {'id': mailbox, 'turns': turns, 'human_at': human_at})


def save_told_turn(path, mailbox, turns, human_at, answered):
    with lock_mod.Store():
        state = util.read_json(path, {})
        state = state if isinstance(state, dict) else {}
        if state.get('id') != mailbox or (util.num(state.get('turns')) or 0) < turns:
            write_count(path, state, mailbox, turns, human_at, answered)


def is_busy(row):
    """True when the questions session is live and in the middle of a turn."""
    return bool(row and row.get('live') and row.get('status') == 'busy')


def answered_line(key, mailbox, rows, source, now, memory=None):
    """The ANSWERED line of this poll, or None. `rows` are the unfiltered census rows {local id: row}. `memory` is a
    dict the caller keeps between the polls of one wait; without it every poll stands alone."""
    row = rows.get(mailbox) if mailbox else None
    turn = turn_trigger(key, mailbox, row)
    pending = unannounced(key, recent_answers(source, now))
    busy = is_busy(row)
    held = busy and turn is None and pending and now - min(pending.values()) < ANSWERED_HOLD_S
    if memory is not None:
        if memory.get('busy') and not busy:
            memory['settle_until'] = now + ANSWERED_SETTLE_S
        memory['busy'] = busy
        if turn is None and pending and now < memory.get('settle_until', 0):
            held = True   # busy -> idle seen before the turn count moved: give the other file a moment
    ids = []
    if pending and not held:
        ids = sorted(cloud.announce_once(key, 'answered', [(i, i) for i in sorted(pending)], closable.HOLD_HISTORY_S, now))
    if turn is None and not ids:
        return None
    parts = [f'ANSWERED {mailbox or "-"}']
    if turn is not None:
        parts.append(f'turno {turn[0]}->{turn[1]}')
    if ids:
        parts.append(f'contestadas {",".join(ids)}')
    return (' '.join(parts) + ' (la sesión de preguntas tiene respuesta del desarrollador: lee el resultado con '
            'list_events de esa sesión y sigue según f5-decisiones.md, «La sesión de preguntas»)')
