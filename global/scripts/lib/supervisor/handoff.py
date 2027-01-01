"""A fresh Desktop session takes over only after proving its identity, scope, parent and model."""
import json
import os
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path

import safe_state

from . import (census, ctxread, handoff_context, lock, projects, recycle, stopped,
               subprojects, titles, transcripts, util)

TTL = 600
TOLD_FOR = 86400   # how long a refusal waits for the original's next turn
AWAKE = 'La sesión original ya está despierta y sigue ella con el trabajo.'
DUPLICATE = (' No hagas nada del trabajo ni lo intentes otra vez: esta sesión es un duplicado. Ponte el título «Relevo no '
             'usado» y archívate con archive_session. La original recibe el aviso en su próximo turno.')
MARK = '[relevo-sonnet]'


class Refused(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def state():
    import resume_cost as cost
    return Path(cost.state_dir()) / 'handoffs.json'


def valid(items):
    return isinstance(items, dict) and all(
        isinstance(t, dict) and isinstance(t.get('old'), str) and isinstance(t.get('cli'), str) for t in items.values())


def read():
    import resume_ledger as ledger
    return safe_state.read(str(state()), {}, kind=valid, on_damage=lambda kept: ledger._say_damaged(
        'handoffs.json', kept, 'un relevo en curso hay que pedirlo otra vez, y una sesión ya relevada puede recibir un aviso.'))


def save(items):
    path = state()
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(items, stream)
    safe_state.copy(str(path), items)
    os.replace(stream.name, path)


def redirected(items, ids):
    return any(t.get('to') and (t['old'] in ids or t['cli'] in ids) for t in items.values())


def protected(ids):
    """Even a normally exempt notification must not wake an old or oversized mailbox."""
    import resume_cost as cost
    import resume_ledger as ledger
    if redirected(read(), ids):
        return True
    cfg = cost.load()
    if not cfg.get('fresh_context_tokens'):
        return False
    pending = ledger._read_json('pending.json', {})
    if any(cost.needs_fresh((pending.get(i, {}).get('estimate') or {}).get('tokens'), cfg) for i in ids):
        return True
    for cli in ids:
        if not re.fullmatch(r'[\w-]+', cli) or cli.startswith('local_'):
            continue
        path, _ = transcripts.session_files(cli, None)
        if path and cost.needs_fresh((ctxread.read(path) or {}).get('ctx_now'), cfg):
            return True
    return False


def record(session):
    require(isinstance(session, str) and re.fullmatch(r'[\w-]+', session), 'Identificador inválido.')
    aliases = [session] if session.startswith('local_') else census.session_aliases(session)
    matches = [r for r in titles.app_records(aliases).values()
               if session in (r['sessionId'], r.get('cliSessionId'))]
    require(len(matches) == 1, 'Desktop no ha confirmado una sesión única.')
    rec = matches[0]
    require(rec.get('cwd') and os.path.isdir(rec['cwd']) and re.fullmatch(r'[\w-]+', rec.get('cliSessionId') or ''),
            'Falta el directorio o la identidad de Desktop.')
    return rec


def background_work(sid, cli, cwd):
    """Reuse the task-review inventory. It filters out the toolkit's own watchers."""
    import time
    process = recycle.cli_record(sid)
    if not process:
        return False
    from . import reviews, stalls
    tasks = reviews.tasks_of(cli, cwd, time.time(), stalls.Machine(ask=dict), {})
    return bool(tasks) if tasks is not None else bool(recycle.running_subagents(process))


def source(rec, questions=False):
    """Who the original is and that it can be replaced now. With `questions` it is a stopped questions session: a dialog it
    left open in a process that is gone cannot be answered any more, and holds nothing."""
    sid, cwd = rec['sessionId'], os.path.realpath(rec['cwd'])
    require(stopped._paused_marker(cwd) is None, 'Proyecto en pausa o reserva.')
    require(not background_work(sid, rec['cliSessionId'], cwd), 'Trabajo en segundo plano en curso.')
    path, _ = transcripts.session_files(rec['cliSessionId'], cwd)
    require(questions and not recycle.cli_record(sid) or not recycle.open_dialog(path), 'Hay una pregunta en curso.')
    from helper_policy import retired_ids
    owners = lock.all_lock_files()
    damaged = lock.damaged_lock_files()
    require(not damaged, f"No se puede leer el cerrojo de supervisión {', '.join(damaged)}: no se sabe de quién es la "
                         'responsabilidad.')
    require(sid not in retired_ids(owners), 'Sesión auxiliar desactivada.')
    roles = [(owner, field) for owner in owners for field, _, _ in titles.ROLES
             if owner.get(field) == sid]
    require(len(roles) <= 1, 'Responsabilidad ambigua.')
    owner, field = roles[0] if roles else ({}, None)
    require(owner.get('state') != 'paused', 'Supervisión en pausa.')
    project = projects.resolve_supervision(cwd, (owner.get('subproject') or 'main') if owner else None, sid)
    require(not owner or owner['key'] == project['key'], 'El ámbito cambió.')
    return project, owner, dict(old=sid, cli=rec['cliSessionId'], cwd=cwd, key=project['key'],
                                field=field, owner=owner.get('session_id'), started=owner.get('started'))


def in_project(cwd, project):
    """Whether a folder is of this project: its checkout or one of its worktrees."""
    try:
        return projects.resolve(cwd)['key'] == project.get('base_key', project['key'])
    except SystemExit:
        return False


def openers(project, identity, batch):
    parents = [identity['old']]
    if batch:
        candidates = [q['local'] for q in batch['questions_sessions'] if q.get('local')]
        parents = [sid for sid, parent in titles.app_records(candidates).items() if parent.get('cwd')
                   and os.path.realpath(parent['cwd']) == project['checkout']]
        if batch.get('desk'):     # the session of the project he answered in, when no questions session could ask (`resume_desk`)
            parents.append(batch['desk'])
        require(parents and projects.resolve(batch['cwd'])['key'] == project.get('base_key', project['key']),
                'Falta una sesión de preguntas del proyecto.')
    return parents


def require_asleep(target, batch, now):
    """A relay asked for in the questions session replaces a stopped session. One that woke up meanwhile keeps its work. (A
    ticket the original asks for in its own turn is another case: it is awake by definition.)"""
    info = stopped.stopped_info(target, now=now) if batch else None
    require(info is None or info['stopped'], AWAKE)
    return info


def refused_notice(payload, now):
    """What the original is told, once, of a relay that was refused: any turn it runs will do."""
    import resume_ledger as ledger
    sid = payload.get('session_id')
    if not sid or payload.get('agent_id') or not any(
            t.get('refused') and not t.get('told') and sid in (t['old'], t['cli']) for t in read().values()):
        return ''
    with ledger._lock():
        items, said = read(), []
        for ticket in items.values():
            if ticket.get('refused') and not ticket.get('told') and sid in (ticket['old'], ticket['cli']):
                ticket['told'] = now
                said.append(ticket['refused'])
        save(items)
    return '\n'.join(f"El relevo a la sesión {r['child']} se ha rechazado: {r['why']} El trabajo sigue siendo tuyo, no hay "
                     f"nadie más con él. Si esa sesión sigue abierta, archívala con archive_session." for r in said)


def reserve(target, model, now, batch=None, opener=None):
    """A ticket is not a wake grant. The stopped source stays pending until the child accepts. `opener` is the supervisor that
    replaces its own stopped questions session (`reserve_questions`)."""
    import resume_ledger as ledger
    import resume_cost as cost
    require(cost.sonnet_version(model), 'Falta configurar required_sonnet.')
    rec = record(target)
    require_asleep(target, batch or opener, now)
    project, owner, identity = source(rec, questions=bool(opener))
    parents = [opener] if opener else openers(project, identity, batch)
    with ledger._lock():
        items = {k: v for k, v in read().items() if v.get('to') or v['expires'] > now
                 or (v.get('refused') and not v.get('told') and v['refused']['at'] > now - TOLD_FOR)}
        require(not redirected(items, [identity['old'], identity['cli']]), 'Sesión ya relevada.')
        require(not any(t['old'] == identity['old'] and not t.get('refused') for t in items.values()), 'Hay un relevo en curso.')
        require(not any(t.get('to') == identity['old'] and t['expires'] > now for t in items.values()),
                'La sesión acaba de recibir un relevo.')
        waiting = ledger._read_json('pending.json', {}).get(target)
        require(not batch or waiting, 'Ya no está pendiente.')
        nonce = secrets.token_hex(16)
        items[nonce] = dict(identity, model=model, created=now, expires=now + TTL, parents=parents,
                            batch=batch.get('id') if batch else None, target=target,
                            notice=batch['desk'] if batch and batch.get('by_notice') else None,
                            event=waiting.get('event') if waiting else None, questions=bool(opener))
        save(items)
    when, last = 'solo en turno del usuario', 'No dupliques el trabajo ni cierres el original.'
    if opener:
        when, last = 'ahora', ('Cuando `supervisor-lock status` nombre la nueva en `mailbox`, archiva la anterior con '
                               'archive_session. No le envíes ningún mensaje a ninguna de las dos.')
    extra = ('Incluye un resumen de hasta 1600 caracteres con la petición actual, decisiones, restricciones, '
             'archivos, pruebas, trabajos en curso, bloqueos y próximo paso. Omite secretos.' if not batch and not opener else
             'No envíes el contexto de la sesión de preguntas.')
    title = next((title for _, sid, title in titles.expected_titles(owner) if sid == identity['old']), None)
    label = json.dumps(title, ensure_ascii=False) if title else 'según el objetivo del trabajo'
    return (f"Para {identity['old']} {when}, abre una sesión limpia con start_session, "
            f"modelo Sonnet más reciente disponible (mínimo {model}), mismo directorio {json.dumps(identity['cwd'])}, "
            f"título {label} y permisos sin ampliar. Sin fork, --resume, clear ni mensajes al origen. "
            f"El prompt debe empezar por «{MARK} Antes de trabajar, identifica tu ID local con get_session self y ejecuta "
            f"~/.claude/scripts/supervisor-lock handoff --accept {nonce} --session <tu-ID-local>. "
            "Solo con RELEVO OK continúa desde el resumen y Obsidian. En otro caso detente». "
            f"{extra} Si no puedes transferir el trabajo de forma segura, avisa y déjalo pendiente. "
            f"{last}")


def reserve_questions(session, now):
    """The ticket of a fresh questions session, for the supervisor whose registered one is stopped with a long thread: no
    notice reopens that thread, so what it had to ask him would never be asked. It needs no message of his: nothing is
    woken, and the fresh session only asks."""
    import resume_cost as cost
    cfg = cost.load()
    require(cfg['enabled'] and cfg['fresh_context_tokens'] > 0, 'Relevo desactivado.')
    rec = record(session)
    sid, cli = rec['sessionId'], rec['cliSessionId']
    require(os.environ.get('CLAUDE_CODE_SESSION_ID', cli) == cli
            and os.environ.get('CLAUDE_CODE_HOST_SESSION_ID', sid) == sid, 'Identidad distinta.')
    boxes = {o['mailbox'] for o in lock.all_lock_files() if o.get('session_id') == sid and o.get('mailbox')}
    require(len(boxes) == 1, 'Solo la supervisora releva a su sesión de preguntas registrada.')
    box = record(boxes.pop())
    require(protected([box['sessionId'], box['cliSessionId']]), 'La sesión de preguntas no tiene un hilo largo: no hace falta.')
    require(stopped.stopped(box['sessionId'], now=now)[0], 'La sesión de preguntas está despierta: pregunta ella.')
    return reserve(box['sessionId'], usable_model(cfg), now, opener=sid)


def usable_model(cfg):
    """The newest Sonnet seen on this machine, never under the configured floor; None without a floor."""
    import resume_cost as cost
    import resume_ledger as ledger
    floor, seen = cfg['required_sonnet'], ledger._read_json('sonnet.json', {}).get('model')
    return max((floor, seen), key=cost.sonnet_version) if cost.sonnet_version(floor) else None


def prompt(payload):
    import resume_cost as cost
    cfg = cost.load()
    sid = payload.get('session_id')
    path = payload.get('transcript_path')
    if not (cfg['enabled'] and cfg['fresh_context_tokens'] > 0 and sid and path
            and Path(path).name == sid + '.jsonl' and not payload.get('agent_id')):
        return ''
    if payload['prompt'].lstrip().startswith(('/', MARK)):
        return ''
    info = ctxread.read(path)
    if not cost.needs_fresh((info or {}).get('ctx_now'), cfg):
        return ''
    try:
        return reserve(sid, usable_model(cfg), cost.now_of(None))
    except Refused as exc:
        return f'Contexto largo. {exc} Evita duplicar trabajo o releer la conversación.'


def require_successor(ticket, rec):
    """One refusal for each condition of the new session, with what its record says and what the ticket expects (F19)."""
    sid, cli, opener = rec['sessionId'], rec['cliSessionId'], titles.opener_of(rec)
    created, fork = (util.num(rec.get('createdAt')) or 0) / 1000, rec.get('forkedFrom') or rec.get('isFork')
    hour = lambda at: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at)) if at else 'sin fecha'
    require(sid != ticket['old'], f'La sesión que acepta es {sid}, la misma que se releva. Tiene que ser otra, recién abierta.')
    require(cli != ticket['cli'], f'La conversación que acepta es {cli}, la misma que se releva. Tiene que ser otra, recién abierta.')
    require(opener in ticket['parents'], f"A {sid} la abrió {opener or 'nadie que conste'}. Tenía que abrirla "
                                         f"{' o '.join(ticket['parents'])}: ábrela desde ahí con start_session.")
    require(created >= ticket['created'], f"{sid} se creó a las {hour(created)}. Tenía que crearse después de este relevo, "
                                          f"pedido a las {hour(ticket['created'])}.")
    require(not fork, f"{sid} es una bifurcación de {fork if isinstance(fork, str) else 'otra conversación'}. Tenía que ser "
                      'una sesión nueva, sin conversación anterior.')


def recipient(ticket, session, directory, cfg, items):
    import resume_cost as cost
    rec = record(session)
    sid, cli = rec['sessionId'], rec['cliSessionId']
    require_successor(ticket, rec)
    require(os.environ.get('CLAUDE_CODE_SESSION_ID', cli) == cli
            and os.environ.get('CLAUDE_CODE_HOST_SESSION_ID', sid) == sid, 'Identidad distinta.')
    require(os.path.realpath(directory) == os.path.realpath(rec['cwd']) == ticket['cwd'], 'Directorio distinto.')
    require(cost.sonnet_version(cfg['required_sonnet'])
            and cost.sonnet_version(rec.get('model')) >= cost.sonnet_version(ticket['model'])
            and cost.sonnet_version(rec.get('model')) >= cost.sonnet_version(cfg['required_sonnet']),
            'Desktop no confirma la versión requerida de Sonnet.')
    require(not redirected(items, [sid, cli]) and not any(t.get('to') == sid for t in items.values()),
            'El destino no es nuevo.')
    require(not any(o.get(k) == sid for o in lock.all_lock_files() for k, _, _ in titles.ROLES),
            'El destino ya tiene otra responsabilidad.')
    return rec


def transfer(store, project, owner, items, ticket, sid):
    field = ticket['field']
    if field:
        original = owner.copy()
        owner[field] = sid
        if field == 'session_id':
            for key in list(owner):
                if key.startswith(('skill_seen', 'skill_text_', 'alert')):
                    del owner[key]
            former = {k: original.get(k) for k in ('session_id', 'heartbeat', 'state', 'registry')}
            owner.update(heartbeat=util.now_iso(), reclaimed_from=former)     # as `reclaim` writes it
        store.write(project['key'], owner)
    ticket['to'] = sid
    try:
        save(items)
    except OSError:
        if field:
            store.write(project['key'], original)
        raise
    return field


def take_over(ticket, rec, items, store, now):
    """The checks of the original and the transfer. Refused leaves it as it was."""
    import resume_ledger as ledger
    sid, cli = rec['sessionId'], rec['cliSessionId']
    info = require_asleep(ticket['target'], ticket['batch'] or ticket.get('questions'), now)
    project, owner, identity = source(record(ticket['old']), questions=bool(ticket.get('questions')))
    require(all(ticket[k] == v for k, v in identity.items()), 'El origen o la supervisión cambió.')
    pending = ledger._read_json('pending.json', {})
    entry = pending.get(ticket['target'])
    if ticket['batch']:
        parent = record(titles.opener_of(rec))
        # where his press on the notice of the batch was answered is a folder of no project
        require(in_project(parent['cwd'], project) or ticket.get('notice') == parent['sessionId'], 'Otro proyecto.')
        require(entry and info['event'] == ticket['event'] == entry.get('event'), 'La parada o la aprobación cambió.')
    packet = handoff_context.render(project, owner, ticket, entry)
    if 'subproject' in project:
        scope = project.get('subproject') or 'main'
        require(all(subprojects.read_assignment(project, i) in (None, scope) for i in (sid, cli)),
                'Otro subproyecto ya asignado.')
        subprojects.write_assignments(project, [sid, cli], scope)
    field = transfer(store, project, owner, items, ticket, sid)
    for key in {ticket['old'], ticket['cli']}:
        pending.pop(key, None)
    ledger._write_json('pending.json', pending)
    return project, field, packet


def present(ticket, rec, now):
    """What a fresh questions session has to ask at once: the batches of the one it replaces, which are its own from now on."""
    import resume_batch
    fresh = {'local': rec['sessionId'], 'cli': rec['cliSessionId'], 'title': rec.get('title')}
    moved = resume_batch.new_asker((ticket['old'], ticket['cli']), fresh, now)
    resume_batch.sync_quiet(now=now)       # the original leaves the list: nobody asks about it any more
    return ''.join(f'Pregúntale ahora: ejecuta `~/.claude/scripts/resume-approval show {bid} --dialog` y preséntaselo en un '
                   'diálogo.\n' for bid in moved if bid in resume_batch.open_batches())


def accept(nonce, session, now, directory):
    import resume_cost as cost
    import resume_ledger as ledger
    cfg = cost.load()
    require(cfg['enabled'] and cfg['fresh_context_tokens'] > 0, 'Relevo desactivado.')
    with ledger._lock(), lock.Store() as store:
        items = read()
        ticket = items.get(nonce)
        require(ticket and not ticket.get('to') and not ticket.get('refused') and ticket['created'] <= now < ticket['expires'],
                'Relevo caducado, desconocido o ya aceptado.')
        rec = recipient(ticket, session, directory, cfg, items)
        try:
            project, field, packet = take_over(ticket, rec, items, store, now)
        except Refused as exc:   # it is the expected session: this ticket is over, and both sides are told
            ticket['refused'] = {'at': now, 'why': str(exc), 'child': rec['sessionId']}
            save(items)
            raise Refused(f'{exc}{DUPLICATE}') from exc
    if ticket['batch']:
        import resume_batch
        resume_batch.settle_handoff(ticket['batch'], ticket['target'], now)
    if field == 'mailbox':
        packet = present(ticket, rec, now) + packet
    role = {k: role for k, role, _ in titles.ROLES}.get(field, 'sesión de trabajo')
    instructions = (' Carga supervisa-sesiones, confirma el beat y rearma la espera para tu ID.'
                    if field == 'session_id' else '')
    return f'RELEVO OK · {role} · {project["key"]}.{instructions}\n{packet}'


def cmd_handoff(args):
    import resume_cost as cost
    try:
        now = cost.now_of(None)
        print(reserve_questions(args.session, now) if args.questions else accept(args.accept, args.session, now, os.getcwd()))
        return 0
    except (OSError, ValueError) as err:
        print(f'Relevo pendiente. {err}', file=sys.stderr)
        return 1
