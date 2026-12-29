"""Session recycling, applying: the marker, the app's answer, the observed clear, the pick-up and the helpers' text.

`--apply` re-checks the blockers (and, for a supervisor, the baton lint), writes the marker `recycle/<id>.json` and prints
what to do next: the app's clear on `"self"`, or the message that asks a helper to clear itself. It never calls the app
(a script cannot) and never touches the lock's `skill_seen`. A clear counts only when it is observed in the app record
(`cliSessionId` null or another id than the marker kept), never on the session's word.

Marker fields (epoch seconds): applied_at, queued_at, cleared_at, picked_up_at, declined_at, not_cleared_at, expired_at,
error, role, trigger, ctx_before, cli_before, transcript_before, baton_path, baton_sha, ctx_after (the context once
reloaded), ctx_floor (the `ctx_after` of the recycle before). With texts carried over
for the developer (`recycle_unseen`): unread_path, unread_probes, unread_shown_at, unread_stops.

A recycle with neither a clear nor a pick-up `pickup_deadline_min` after `--apply` fails by itself (`expired_at`, review
defect 3): its trigger episodes are re-armed, B11 lifts, the Stop hook demands the watcher again, `wait` prints
`RECYCLE-EXPIRED` and the revival task names a supervisor left without a watcher. A clear observed later still counts.

A helper that was cleared is owed its role text until the text is delivered after the clear (`role_text_due`, review
defect 4): the clear dropped the brief the supervisor once sent it, and nothing else brings it back.
"""
import hashlib
import json
import os
import subprocess
import sys
import time

from . import (baton, ctxread, developer, lock as lock_mod, projects, recycle, recycle_unseen, settings, titles, transcripts,
               util)
from helper_policy import CLOSER, enabled, off_note   # scripts/lib: settings puts it on the path

EXIT_REFUSED = 7
FRESH_S = 24 * 3600
MESSAGE_MARKER = '[reciclar sesión]'
HELPER_ROLES = ('questions', 'closer', titles.CHILD_ROLE)   # the roles whose recycle ends with a role text


def log_line(lock, text):
    util.hook_log('recycle.log', f'{lock.get("key")} {text}')
    history = os.path.join(util.home(), 'history')
    os.makedirs(history, exist_ok=True)
    with open(os.path.join(history, f'{lock.get("key")}.log'), 'a') as fh:
        fh.write(f'{util.now_iso()} recycle {text}\n')


def write_marker(sid, marker):
    util.write_json_atomic(recycle.marker_path(sid), marker)


def is_fresh(marker, now):
    applied = util.num(marker.get('applied_at'))
    return applied is not None and now - applied < FRESH_S and util.num(marker.get('picked_up_at')) is None \
        and marker.get('declined_at') is None and not marker.get('error') \
        and util.num(marker.get('not_cleared_at')) is None and util.num(marker.get('expired_at')) is None


def deadline_s():
    return settings.RECYCLE['pickup_deadline_min'] * 60


def observe(sid, record, now, data=None):
    """Update the marker of a session from what can be observed (the app record, the transcript) and return it.

    Sets `cleared_at` when the record no longer shows the CLI session id the marker kept; sets `not_cleared_at` when a
    developer message arrived after `applied_at` while the clear never happened (the app dropped the queued clear).
    `data` is the detector's state when the caller already holds its lock (`evaluate`): flock is not re-entrant."""
    marker = recycle.read_marker(sid)
    applied = util.num(marker.get('applied_at'))
    expired = util.num(marker.get('expired_at')) is not None
    if applied is None or util.num(marker.get('cleared_at')) is not None \
            or not is_fresh(dict(marker, expired_at=None) if expired else marker, now):
        return marker
    changed = False
    cli = (record or {}).get('cliSessionId')
    cli = cli if isinstance(cli, str) and cli else None
    before = marker.get('cli_before')
    if before and cli != before and record is not None:
        marker['cleared_at'] = now
        if expired:   # the clear came after all: the recycle runs again (B11, the pick-up), its episodes served again
            del marker['expired_at']
            serve(sid, marker, data)
        changed = True
    elif not expired:
        path = marker.get('transcript_before')
        if path and any(ts > applied for ts, _, _ in developer.developer_messages(path, now)):
            marker['not_cleared_at'] = now
            changed = True
            unserve(sid, marker, data)
        elif now - applied > deadline_s():
            marker['expired_at'] = now
            changed = True
            unserve(sid, marker, data)
            util.hook_log('recycle.log', f'{marker.get("lock")} expired {sid} role={marker.get("role")} no clear and no '
                                         f'pick-up {int((now - applied) // 60)} min after the apply')
    if changed:
        write_marker(sid, marker)
    return marker


def clear_on_record(marker):
    """True when this recycle happened: its clear was observed (`cleared_at`) or its role text reached the fresh context
    (`picked_up_at`). A `declined_at` or `error` written on the marker afterwards answers a later signal and undoes
    neither."""
    return util.num(marker.get('cleared_at')) is not None or util.num(marker.get('picked_up_at')) is not None


def reloaded_ctx(sid, role, marker, record):
    """The context the session held once it had reloaded after its last recycle, else None (never measured).

    A supervisor's is `ctx_after`, read at its `--picked-up`. A helper confirms nothing: its is what the first turn of the
    conversation that replaced the cleared one ended with, read once and kept as `ctx_after`. While the newest recycle has
    no measurement of its own (not cleared yet; refused or expired without a clear) the one of the recycle before still
    holds (`ctx_floor`)."""
    measured = util.num(marker.get('ctx_after'))
    cli, before = (record or {}).get('cliSessionId'), marker.get('cli_before')
    failed = not clear_on_record(marker) \
        and any(marker.get(key) for key in ('declined_at', 'error', 'not_cleared_at', 'expired_at'))
    if measured is None and role in HELPER_ROLES and not failed and before and isinstance(cli, str) and cli \
            and cli != before:
        path = transcripts.session_files(cli, record.get('cwd'))[0]
        measured = ctxread.first_turn(path) if path else None
        if measured is not None:
            marker['ctx_after'] = measured
            write_marker(sid, marker)
    return measured if measured is not None else util.num(marker.get('ctx_floor'))


def expired_unseen(marker, now):
    """True for a recycle that failed by itself in the last 24 h and was not followed by a clear, a pick-up or an answer."""
    applied = util.num(marker.get('applied_at'))
    return util.num(marker.get('expired_at')) is not None and applied is not None and now - applied < FRESH_S \
        and util.num(marker.get('cleared_at')) is None and util.num(marker.get('picked_up_at')) is None \
        and marker.get('declined_at') is None and not marker.get('error')


def role_text_due(role, marker, now):
    """True for a helper whose clear was observed and whose role text has not been delivered after it (review defect 4).
    The clear killed the conversation that held its brief; the next message of the supervisor has to start with the text."""
    cleared = util.num(marker.get('cleared_at'))
    return role in HELPER_ROLES and cleared is not None and now - cleared < FRESH_S \
        and util.num(marker.get('picked_up_at')) is None and marker.get('declined_at') is None and not marker.get('error')


def pickup_failed(marker, role, now):
    """True for a supervisor whose clear was observed and who did not confirm the pick-up within the deadline."""
    if role != 'supervisor' or util.num(marker.get('picked_up_at')) is not None or marker.get('declined_at') is not None:
        return False
    cleared = util.num(marker.get('cleared_at'))
    return cleared is not None and now - cleared > settings.RECYCLE['pickup_deadline_min'] * 60 \
        and now - cleared < FRESH_S


def worktree_blocker(cwd):
    """`dirty-worktree` or `unpushed-commits` for a child's worktree, else None."""
    if not cwd or not os.path.isdir(cwd):
        return None
    try:
        dirty = subprocess.run(['git', '-C', cwd, 'status', '--porcelain'], capture_output=True, text=True, timeout=20)
        if dirty.returncode == 0 and dirty.stdout.strip():
            return 'dirty-worktree'
        remote = subprocess.run(['git', '-C', cwd, 'remote'], capture_output=True, text=True, timeout=20).stdout.strip()
        if remote:
            ahead = subprocess.run(['git', '-C', cwd, 'rev-list', '--count', '@{u}..HEAD'], capture_output=True, text=True,
                                   timeout=20)
            if ahead.returncode != 0 or (ahead.stdout.strip().isdigit() and int(ahead.stdout.strip()) > 0):
                return 'unpushed-commits'
    except (OSError, subprocess.SubprocessError):
        return 'dirty-worktree'
    return None


# a questions session declined recycle after recycle over Remote Control without ever calling the clear
CLEAR_WITH_RC = ('Llámala aunque tengas Remote Control activado: con él activado el vaciado funciona. Solo vale declinar '
                 'después de llamarla y que la propia app la rechace (si la deniega un control, haz lo que diga su aviso)')


def target_message(lock, sid, role):
    """The message the supervisor sends to a helper so it clears itself; it starts with the automatic marker."""
    return (f'{MESSAGE_MARKER} Tu contexto es grande y no te hace falta para seguir. Cuando acabes lo que tienes entre '
            f'manos: 1) `~/.claude/scripts/supervisor-lock recycle --done {sid} --result queued`; 2) vacía tu propia '
            f'conversación con la herramienta de la app clear_session y session_id "self" (nadie puede vaciarte desde fuera); '
            f'3) termina el turno sin más. {CLEAR_WITH_RC}: entonces, `recycle --done {sid} --result declined --why '
            f'<lo que contestó la app>`. '
            f'Tu estado vive en disco; la próxima vez que te escriba la supervisora, su mensaje empieza por tu texto de '
            f'rol.')


def self_instructions(sid):
    return (f'CLEAR self: ahora llama a la herramienta de la app clear_session con session_id "self" y, solo si la app lo '
            f'aceptó, `~/.claude/scripts/supervisor-lock recycle --done {sid} --result queued`; no armes ningún vigilante y '
            f'termina el turno sin nada que el desarrollador tenga que leer, porque el vaciado lo borra: ocurre al terminar el '
            f'turno y la tarea programada despierta el contexto nuevo. '
            f'{CLEAR_WITH_RC}: entonces, `recycle --done {sid} --result declined --why <lo que contestó la app>` y sigues '
            f'como siempre, con tu vigilante. '
            f'Sin ese `queued`, el fin de turno te exigirá el vigilante como cualquier otro.')


def _served(sid, marker, data, change):
    episodes = marker.get('episodes')
    if not isinstance(episodes, dict) or not episodes:
        return
    if data is not None:
        change(data['sessions'].setdefault(sid, {}).setdefault('served', {}), episodes)
        return
    with recycle.state_locked() as locked:
        change(locked['sessions'].setdefault(sid, {}).setdefault('served', {}), episodes)


def _unserve_into(served, episodes):
    for trigger, episode in episodes.items():
        if served.get(trigger) == episode:
            del served[trigger]


def serve(sid, marker, data=None):
    """Mark the trigger episodes of a recycle as answered (they are not announced again)."""
    _served(sid, marker, data, lambda served, episodes: served.update(episodes))


def unserve(sid, marker, data=None):
    """A recycle that did not happen (refused, errored, dropped, expired) re-arms the trigger episodes it had answered."""
    _served(sid, marker, data, _unserve_into)


def refuse(code, text):
    print(text, file=sys.stderr)
    return code


def _lock_of(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with lock_mod.Store() as store:
        return store.read(project['key']), project


def cmd_apply(args):
    """`recycle --apply --session S --target T|self`."""
    if not recycle.enabled():
        return refuse(EXIT_REFUSED, 'RECYCLE-OFF session recycling is off (recycle.enabled)')
    lock, project = _lock_of(args)
    if lock is None:
        return refuse(EXIT_REFUSED, f'NO LOCK {project["key"]}')
    caller = args.session
    target = caller if args.target == 'self' else args.target
    role = recycle.role_of(lock, target)
    now = time.time()
    if role is None or (role == titles.CHILD_ROLE and 'child' not in settings.RECYCLE['roles']) \
            or (role != titles.CHILD_ROLE and role not in settings.RECYCLE['roles']):
        return refuse(EXIT_REFUSED, f'held=B12 {target} is not a recyclable session of {lock["key"]}')
    if role == 'supervisor' and target != caller:
        return refuse(EXIT_REFUSED, 'held=B12 only the supervisor itself recycles the supervisor')
    rows = recycle.evaluate(lock, now, caller=caller, project=project, look=recycle.COMMAND_LOOK)
    row = next((r for r in rows if r['session'] == target), None)
    if row is None or not row['due']:
        return refuse(EXIT_REFUSED, f'NOT-DUE {target}')
    if row['held']:
        return refuse(EXIT_REFUSED, f'held={row["held"]} {target}' + (f': {row["held_why"]}' if row['held_why'] else ''))
    if role == titles.CHILD_ROLE:
        record = titles.app_records([target]).get(target) or {}
        blocked = worktree_blocker(record.get('cwd'))
        if blocked:
            return refuse(EXIT_REFUSED, f'held={blocked} {target}')
    baton_file, sha = None, None
    if role == 'supervisor':
        findings = baton.lint(lock, role, target, now)
        if findings:
            for code, detail in findings:
                print(f'BATON {code} {detail}'.rstrip(), file=sys.stderr)
            return EXIT_REFUSED
        baton_file = baton.baton_path(lock, role)
        with open(baton_file, 'rb') as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
    record = titles.app_records([target]).get(target) or {}
    cli = record.get('cliSessionId') if isinstance(record.get('cliSessionId'), str) else None
    path = transcripts.session_files(cli, record.get('cwd'))[0] if cli else None
    floor = reloaded_ctx(target, role, recycle.read_marker(target), record)   # before this marker replaces the last one
    marker = {'applied_at': now, 'role': role, 'trigger': row['trigger'], 'ctx_before': row['ctx_now'], 'ctx_floor': floor,
              'cli_before': cli, 'transcript_before': path, 'baton_path': baton_file, 'baton_sha': sha,
              'lock': lock.get('key'), 'target': target, 'episodes': row['episodes']}
    if role == 'supervisor' and path:
        try:
            marker.update(recycle_unseen.keep(lock, target, path))
        except Exception as err:
            util.hook_log('hook-errors.log', f'recycle_unseen.keep failed: {err!r}'[:300])
            return refuse(EXIT_REFUSED, f'held={recycle_unseen.UNREAD} {target}: no se han podido guardar tus mensajes para '
                                        'el desarrollador; sigue con tu conversación')
    serve(target, marker)
    write_marker(target, marker)
    log_line(lock, f'applied {target} role={role} trigger={row["trigger"]} ctx={row["ctx_now"]}')
    print(f'APPLIED {target} {role} {row["trigger"]} ctx={row["ctx_now"]}')
    print(self_instructions(target) if target == caller else target_message(lock, target, role))
    if target != caller:
        # review defect 4: the helper's next context does not know its job, and the hook may never fire for it
        print(f'ROLE-TEXT {target}: cuando conste que esa sesión se vació, tu siguiente mensaje a ella tiene que empezar '
              f'por el texto que imprime `~/.claude/scripts/supervisor-lock recycle --wake-text {target}`; el hook de fin '
              f'de turno te lo exigirá hasta que lo entregues.')
    return 0


def cmd_done(args):
    """`recycle --done T --result queued|cleared|declined|error [--why W] --session S`."""
    if not recycle.enabled():
        return refuse(EXIT_REFUSED, 'RECYCLE-OFF session recycling is off (recycle.enabled)')
    target = args.session if args.done == 'self' else args.done
    marker = recycle.read_marker(target)
    if util.num(marker.get('applied_at')) is None:
        return refuse(EXIT_REFUSED, f'NO-MARKER {target}')
    if args.result == 'cleared' and (args.done == 'self' or target == args.session):
        return refuse(EXIT_REFUSED, 'a self-clear is only queued: record `--result queued`; `cleared_at` comes only from '
                      'observing the clear')
    now = time.time()
    if args.result == 'queued':
        marker['queued_at'] = now
    elif args.result == 'cleared':
        marker['cleared_at'] = marker.get('cleared_at') or now
    elif args.result == 'declined':
        marker['declined_at'] = now
        marker['declined_why'] = (args.why or '')[:300]
        unserve(target, marker)
    else:
        marker['error'] = (args.why or 'error')[:300]
        unserve(target, marker)
    write_marker(target, marker)
    lock, _ = _lock_of(args)
    log_line(lock or {}, f'done {target} result={args.result}' + (f' why={args.why}' if args.why else ''))
    print(('DECLINED ' if args.result == 'declined' else 'DONE ') + target)
    return 0


def cmd_picked_up(args):
    """`recycle --picked-up --session S`."""
    if not recycle.enabled():
        return refuse(EXIT_REFUSED, 'RECYCLE-OFF session recycling is off (recycle.enabled)')
    marker = recycle.read_marker(args.session)
    now = time.time()
    if util.num(marker.get('applied_at')) is None or now - util.num(marker['applied_at']) >= FRESH_S \
            or util.num(marker.get('picked_up_at')) is not None:
        return refuse(EXIT_REFUSED, f'NO-FRESH-MARKER {args.session}')
    marker['picked_up_at'] = now
    record = titles.app_records([args.session]).get(args.session) or {}
    cli = record.get('cliSessionId') if isinstance(record.get('cliSessionId'), str) else None
    path = transcripts.session_files(cli, record.get('cwd'))[0] if cli else None
    info = recycle.ctxread.read(path) if path else None
    marker['ctx_after'] = info['ctx_now'] if info else None
    write_marker(args.session, marker)
    lock, _ = _lock_of(args)
    log_line(lock or {}, f'picked-up {args.session} ctx_after={marker["ctx_after"]}')
    print(f'PICKED-UP {args.session}')
    return 0


def helper_text(lock, sid, role):
    """The role text of a recycled helper (it starts the supervisor's next message to it)."""
    project = lock.get('project')
    rc_note = (' Vuelve a activar Remote Control (set_remote_control con enabled true y '
               '`supervisor-lock rc --report <tu id> --state on`).' if settings.RC_ALWAYS else '')
    if role == 'questions':
        return (f'[rol tras reciclar] Eres el buzón de preguntas del proyecto {project} (cerrojo {lock.get("key")}). '
                f'Tu estado vive en la cola de preguntas (`~/.claude/scripts/ask-queue`), no en tu conversación. Tu '
                f'encargo está en la skill de supervisión, reference/f5-decisiones.md, sección «La sesión de preguntas»: '
                f'léela primero.{rc_note}')
    if role == CLOSER and not enabled(lock, CLOSER):
        return f'[rol tras reciclar] Eras la sesión de cierre de la supervisión de {project}. {off_note(lock, CLOSER)}'
    if role == 'closer':
        return (f'[rol tras reciclar] Eres la sesión de cierre de la supervisión de {project} (cerrojo {lock.get("key")}). '
                f'Tu encargo está en la skill de supervisión, reference/f4b-cierre-de-sesiones.md: léela primero. El vaciado '
                f'mató tu vigilante: vuelve a armar `~/.claude/scripts/supervisor-lock wait-closer --session {sid}`.{rc_note}')
    return (f'[rol tras reciclar] Eres una sesión hija de la supervisión de {project}. Tu encargo es el último mensaje de '
            f'la supervisora y las tareas abiertas de `tasks.md`; empieza por leerlos.{rc_note}')


def cmd_wake_text(args):
    """`recycle --wake-text TARGET --session S`: the role text of a helper with a fresh marker; exit 7 when none.

    The text counts as delivered (the marker is picked up) only when it is printed after the helper's clear was observed:
    printed before, it lives in the old context and dies with it, so it is printed once more after the clear."""
    if not recycle.enabled():
        return refuse(EXIT_REFUSED, 'RECYCLE-OFF session recycling is off (recycle.enabled)')
    lock, project = _lock_of(args)
    if lock is None:
        return refuse(EXIT_REFUSED, f'NO LOCK {project["key"]}')
    role = recycle.role_of(lock, args.wake_text)
    record = titles.app_records([args.wake_text]).get(args.wake_text) or {}
    now = time.time()
    marker = observe(args.wake_text, record, now)
    applied = util.num(marker.get('applied_at'))
    cleared = util.num(marker.get('cleared_at'))
    if role is None or role == 'supervisor' or applied is None or now - applied >= FRESH_S \
            or marker.get('declined_at') is not None or marker.get('error') or util.num(marker.get('picked_up_at')) is not None:
        return EXIT_REFUSED
    if cleared is None and util.num(marker.get('text_before_at')) is not None:
        return EXIT_REFUSED   # already printed once for the old context
    print(helper_text(lock, args.wake_text, role))
    if cleared is None:
        marker['text_before_at'] = now
    else:
        marker['picked_up_at'] = now   # delivered to the fresh context: the next message to the helper starts normally
    write_marker(args.wake_text, marker)
    return 0
