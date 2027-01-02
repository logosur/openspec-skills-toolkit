"""The hook entry: PreToolUse, SessionStart and Stop decisions."""
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime

from . import (
    accounting, actions, appindex, ask_gate, backlog, brief, carried, census, child_skills, closable, closing, cloud,
    deny, developer, fairness, guard_report, interrupted, language, lint,
    lock as lock_mod, meanwhile, mission_watch, own_sessions, providers, question_hook, rc, recycle, recycle_hook, recycle_unseen, reports_stop, reviews,
    session_roles, subprojects, supervised, titles, turn_budget, unshown, util, waits, watchdog,
    work_gate,
)


def _guarded(name, check):
    try:
        return check()
    except Exception:
        util.hook_log('hook-errors.log', f'stop-block {name}\n' + traceback.format_exc().rstrip())
        return ''


def first_block(blocks, key=None, deadline=None):
    """The first non-empty reason of `blocks` ((name, thunk) pairs, in order). A block that raises is logged and counts
    as empty: it must not silence the ones after it. With a `deadline`, what does not fit is left for the next turn of
    the lock `key` (turn_budget)."""
    if deadline is not None:
        return turn_budget.first_reason(blocks, key, deadline, _guarded)
    for name, check in blocks:
        reason = _guarded(name, check)
        if reason:
            return reason
    return ''


def _finished(owner, local):
    """`mission_watch.ended`; an error of it leaves the session with the controls of before (H24)."""
    try:
        return mission_watch.ended(owner, local)
    except Exception:
        util.hook_log('hook-errors.log', 'mission ended\n' + traceback.format_exc().rstrip())
        return False


def in_selftest_sandbox(pid, sandbox):
    """True when process `pid` runs inside the self-test sandbox `sandbox` (its environment names it)."""
    try:
        with open(f'/proc/{pid}/environ', 'rb') as fh:
            return f'SUPERVISOR_SELFTEST_SANDBOX={sandbox}'.encode() in fh.read().split(b'\0')
    except OSError:
        return False


def wait_armed_in_proc(owner_id):
    """Fallback when the hook payload has no background_tasks: look for `supervisor-lock wait --owner ID`.

    Inside the self-test sandbox only the processes of that same sandbox count: a fake watcher of another self-test
    run on the machine must not arm this one's owner."""
    sandbox = os.environ.get('SUPERVISOR_SELFTEST_SANDBOX')
    for entry in os.listdir('/proc'):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            with open(f'/proc/{entry}/cmdline', 'rb') as fh:
                argv = fh.read().decode('utf-8', 'replace').split('\0')
        except OSError:
            continue
        # older supervisors arm `wait --exclude <own id>`, which is the same watcher
        if 'wait' in argv and any(os.path.basename(a) == 'supervisor-lock' for a in argv) and any(
                a in (f'--owner={owner_id}', f'--exclude={owner_id}')
                or (a in ('--owner', '--exclude') and i + 1 < len(argv) and argv[i + 1] == owner_id)
                for i, a in enumerate(argv)):
            if sandbox and not in_selftest_sandbox(entry, sandbox):
                continue
            return True
    return False


# the watcher as a session writes it: the script by its path or through a variable (`L=…/supervisor-lock; $L wait …`),
# never `wait-closer`, which is another session's watcher
_RE_WAIT_COMMAND = re.compile(r'supervisor-lock(?![\w-]).*?(?<![\w-])wait(?![\w-])', re.S)


def wait_armed(payload, owner_id):
    tasks = payload.get('background_tasks')
    if not isinstance(tasks, list):
        return wait_armed_in_proc(owner_id)
    for task in tasks:
        if not isinstance(task, dict) or str(task.get('status') or 'running').lower() not in ('running', 'pending'):
            continue
        for field in ('command', 'description'):
            text = task.get(field)
            if isinstance(text, str) and owner_id in text and _RE_WAIT_COMMAND.search(text):
                return True
    # a watcher armed through a wrapper or an alias does not name the script in its command: the process does
    return wait_armed_in_proc(owner_id)


def paused_limit_block(owner, local):
    """Stop-hook reason for an owner whose lock is still paused for the usage limit while the account has usage, or ''.
    Bounded like the other reasons of the chain: one block per turn (stop_hook_active)."""
    if not lock_mod.paused_for_limit(owner) or providers.account_has_usage() is not True:
        return ''
    return (f'Tienes el cerrojo de supervisor de {owner.get("project")} en pausa por el límite de uso, pero la cuenta '
            f'tiene uso ahora (lo dice el uso real, no la hora del límite). El límite de uso no es motivo de pausa: antes '
            f'de terminar el turno, mira get_usage, ejecuta supervisor-lock beat --session {local} --state running y '
            f'sigue el ciclo desde F1. Si lo único que queda espera a un tercero, dilo con --state paused --third-party '
            f'"<qué espera y de quién>".')


GATE_LIMIT_S = 4     # what supervisor-stop-gate gives a run (env SUPERVISOR_STOP_GATE_TIMEOUT; more at a Stop)
GATE_RESERVE_S = 1   # kept from that for this process's own start and for the checks after a slow script
QUEUE_SHARE_S = 45   # the age of the machine queue a watcher read that the end of a turn takes as its own: a reading costs
LINKS_LEAST_S = 0.3  # the reports links come after the checks and have at least this


def answer_deadline():
    """The time.monotonic() by which a slow optional script must have answered this run; None without a limit."""
    try:
        limit = float(os.environ.get('SUPERVISOR_STOP_GATE_TIMEOUT') or GATE_LIMIT_S)
    except ValueError:
        limit = GATE_LIMIT_S
    return time.monotonic() + limit - GATE_RESERVE_S if limit > 0 else None


def script_deadline():
    """`answer_deadline` for an optional script such as usage-watch: a longer limit of the run gives it no more patience,
    what it would eat is for the checks."""
    deadline = answer_deadline()
    return None if deadline is None else min(deadline, time.monotonic() + GATE_LIMIT_S - GATE_RESERVE_S)


def turn_deadline():
    """The time.monotonic() by which the checks of the end of a turn must have answered, when the caller that kills the
    run says its limit (the stop gate does); None otherwise: every check runs to its end."""
    try:
        limit = float(os.environ.get('SUPERVISOR_STOP_GATE_TIMEOUT') or 0)
    except ValueError:
        limit = GATE_LIMIT_S
    return time.monotonic() + max(limit - GATE_RESERVE_S, limit / 2) if limit > 0 else None


def _missions_block(owner, local):
    """The missions of the root and what holds every turn about them. The sessions he opened are read first, which is
    cheap: they are said even when the rest of the missions does not fit in this turn."""
    his = own_sessions.held(owner, local, '', mission_watch.session_findings, mission_watch.ports())
    turn_budget.keep(his)
    share, providers.SHARE_S = providers.SHARE_S, providers.SHARE_S or QUEUE_SHARE_S
    try:
        reason = mission_watch.stop_block(owner, local)
    finally:
        providers.SHARE_S = share
    return '\n\n'.join(filter(None, (reason, his)))


def hook_decide(raw):
    """What the hook prints for a payload (a json string): '' or a json document."""
    session_roles.MEMO = {}  # one role lookup per session in this run
    try:
        # one listing of the app records and one parse of their index in this run, which answers before the gate kills it
        with appindex.one_run(), backlog.answer_by(script_deadline()):
            return _hook_decide(raw)
    finally:
        session_roles.MEMO = None


def _hook_decide(raw):
    deadline = turn_deadline()
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError('hook payload is not a json object')
    event = payload.get('hook_event_name')
    if event == 'PreToolUse' and payload.get('tool_name') in unshown.GATED_TOOLS:
        # a supervisor clearing itself over what the developer has not seen; closing sessions behind unshown deliverables
        return recycle_unseen.gate_decide(payload) or unshown.gate_decide(payload)
    if event == 'PreToolUse':       # only a question needs the lock and gate lookups
        return question_hook.decide(payload, lock_mod.read_locks()) if ask_gate.asks_developer(payload) else ''
    if event == 'SessionStart' and payload.get('agent_id'):
        # compacting a subagent fires SessionStart with its parent's session id: only `agent_id` tells them apart
        return ''
    if event == 'SessionStart' and payload.get('source') == 'clear':
        child_skills.reset(payload.get('session_id'))   # an empty context has no skill loaded, supervised or not
    locks = lock_mod.read_locks()
    if not locks:
        # nobody supervises anything: a turn may still not end on a question that is not for him
        return supervised.stop_question(payload) if event == 'Stop' and not payload.get('stop_hook_active') else ''
    session = payload.get('session_id')
    local = census.local_owner_of(session, locks)
    if local is None:
        if event == 'SessionStart':
            text = recycle_hook.helper_session_start(payload, locks)
            text = '\n'.join(filter(None, (text, child_skills.start_context(payload, helper_told=bool(text)),
                                           work_gate.start_context(payload))))
            return recycle_hook.additional_context(text) if text else ''
        if event == 'Stop':
            # the reports session's answer is compared with the stored report on every Stop, retries included
            reports_id, reports_lock = reports_stop.reports_lock_of(session, locks)
            if reports_id:
                reason = reports_stop.session_stop(reports_lock, payload, session)
                if reason:
                    return json.dumps({'decision': 'block', 'reason': reason})
        if event == 'Stop' and recycle_hook.helper_exempt(payload, locks):
            return ''   # the applying turn of a recycled helper: its queued clear must not be reopened
        if event == 'Stop' and not payload.get('stop_hook_active'):
            closer, closer_lock = closing.closer_lock_of(session, locks)
            if closer:
                try:
                    reason = (closing.closer_stop(closer, closer_lock, payload) or language.english_block(payload, session)
                              or waits.stop_own(payload, closer_lock))
                except Exception:
                    util.hook_log('hook-errors.log', traceback.format_exc().rstrip())
                    reason = ''
                return child_skills.with_reason(json.dumps({'decision': 'block', 'reason': reason}) if reason else '',
                                                child_skills.stop_reason(payload))
            # a supervised session may not end its turn on a question, nor in English, nor without its skills
            decision = child_skills.with_reason(
                supervised.stop_question(payload) or supervised.stop_supervised_english(payload)
                or waits.stop_supervised(payload), child_skills.stop_reason(payload))
            # nor without the line of the mission it carries, which a message may have failed to bring
            decision = child_skills.with_reason(decision, carried.reason(payload, locks, mission_watch.carried_ports(), deadline))
            return work_gate.at_stop(decision, payload)      # nor with changes its role does not allow
        if event == 'Stop':
            return work_gate.at_stop('', payload)
        return ''
    owner = locks[local]
    if event == 'Stop':
        # before every block and whatever stop_hook_active says: a report resets the report clock even on a turn the
        # hook blocks for something else, so the report block stays at most one per turn (never raises)
        try:
            guard_report.record_report(owner, payload, session)
        except Exception:
            util.hook_log('hook-errors.log', traceback.format_exc().rstrip())
        # the same for a status report of the reports session that the supervisor itself delivered. Reading the final
        # text can raise (a transcript scan over its budget): that must never cost the controls behind this one
        try:
            reports_stop.note_final_text(owner, language.final_text(payload, session))
        except Exception:
            util.hook_log('hook-errors.log', 'reports-final-text\n' + traceback.format_exc().rstrip())
        recycle_unseen.note_shown(local, payload, session)
    paused = (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))) \
        if event in ('Stop', 'SessionStart') else None
    fallback = paused if paused and 'mode' in paused and 'episode' in paused else None
    if paused or fallback:
        # A pause and machine-wide fallback both let the supervisor end its turn. Fallback still needs its watcher.
        if event == 'SessionStart':
            if fallback:
                context = (f'El proyecto {owner.get("project")} está en modo fallback (episodio '
                           f'{fallback.get("episode", 0)}). No retomes trabajo ni armes otras tareas o sesiones: deja el '
                           f'trabajo en runs y termina el turno. Arma solo supervisor-lock wait --owner {local} en '
                           f'segundo plano; FALLBACK_END te devolverá la revisión cuando acabe el episodio.')
            else:
                context = (f'El proyecto {owner.get("project")} está en pausa por orden del desarrollador desde '
                           f'{paused.get("paused_at")}. No retomes la supervisión por tu cuenta ni lances sesiones, y no '
                           f'levantes la pausa: solo él, con `project-pause resume --order`. Lo que él te escriba aquí '
                           f'pasa y es una orden: haz su primer paso en este mismo turno, en primer plano. Rearma '
                           f'supervisor-lock wait --owner {local} en segundo plano: duerme durante la pausa y devuelve '
                           f'RESUMED. Una pausa no te exime de recargar la skill: si cambia, la tarea de reanimación te lo '
                           f'avisa con «[reanimar supervisora]» y solo recargas (la skill, `reference/cambios.md` y '
                           f'`supervisor-lock beat --session {local} --skill-seen`); ese aviso no es una reanudación.')
            return json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': context}})
        return ''
    if event in ('Stop', 'SessionStart') and _finished(owner, local):
        # H17: whoever ended its mission can rest; neither its start nor the end of its turn asks it to watch or report
        if event == 'SessionStart':
            return recycle_hook.additional_context(mission_watch.release_text(owner, local))
        reason = '' if payload.get('stop_hook_active') else mission_watch.release_notice(owner, local)
        return json.dumps({'decision': 'block', 'reason': reason}) if reason else ''
    if event == 'Stop' and recycle_hook.exempt_stop(owner, local, payload):
        return ''   # the applying turn of a recycle: exactly one Stop passes with no block of any kind
    where = (f'{owner.get("project")} (cerrojo {owner.get("key")}, fase {owner.get("phase") or "-"}, '
             f'ronda {owner.get("round")}')
    if event == 'SessionStart':
        head = (f'Esta sesión es la supervisora de {where}, último latido hace '
                f'{util.age_seconds(owner.get("heartbeat")) // 60} min). ')
        picked = recycle_hook.session_start_context(owner, local, payload)
        if picked:
            return recycle_hook.additional_context(head + picked)
        if payload.get('source') in ('compact', 'resume'):
            try:
                summary = brief.resume(owner)
                if summary:
                    head += summary + '\n'
            except (Exception, SystemExit):
                util.hook_log('hook-errors.log', 'session brief unavailable')
        if payload.get('source') == 'compact':  # the skill core is still whole in the context: do not load it twice
            context = (head + f'El contexto se ha compactado: la vigilancia anterior ya no existe, pero el núcleo de la '
                       f'skill supervisa-sesiones sigue entero en tu contexto, así que no la vuelvas a invocar. Rearma '
                       f'supervisor-lock wait --owner {local} en segundo plano y haz un tick. Para el detalle de una fase, '
                       f'lee solo su fichero de referencia (el índice está en el núcleo). Del registro, lee solo las '
                       f'secciones de estado, nunca el fichero entero.')
            try:
                context += developer.developer_context(payload)
            except Exception:
                util.hook_log('hook-errors.log', traceback.format_exc().rstrip())
        else:
            context = (head + f'Si el proceso es nuevo o el contexto se ha compactado, la vigilancia anterior ya no existe: '
                       f'antes de nada, vuelve a invocar la skill supervisa-sesiones, rearma supervisor-lock wait --owner '
                       f'{local} en segundo plano y haz un tick. Del registro, lee solo las secciones de estado, nunca el '
                       f'fichero entero.')
        return json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': context}})
    if event == 'Stop' and not payload.get('stop_hook_active'):
        # text-only check: only skill files, global rules or config ask for a skill reload; script-only changes are
        # handled by the running watcher's WATCHER_REARM signal without making the supervisor reload the skill
        mtime = lint.skill_newer(owner)
        reread = recycle_hook.skill_missing_after_clear(owner, local)   # a fresh context must prove the skill again
        if reread and mtime is None:
            mtime = lint.skill_mtime() or time.time()
        if mtime is not None and (reread or util.num(owner.get('skill_seen')) is None):
            reason = (f'Tienes el cerrojo de supervisor de {subprojects.lock_project_name(owner)} y no consta que hayas cargado la skill '
                      f'supervisa-sesiones. Antes de terminar el turno: invócala con la herramienta Skill, sigue su '
                      f'arranque (incluido abrir la sesión de preguntas y registrarla con beat --mailbox) y confirma con '
                      f'supervisor-lock beat --session {local} --skill-seen. Si no vas a supervisar, libera el cerrojo '
                      f'con supervisor-lock release.')
            return json.dumps({'decision': 'block', 'reason': reason + recycle_hook.baton_after_clear(owner, local)})
        if mtime is not None and not lint.settling(owner, mtime):
            reason = (f'La skill supervisa-sesiones cambió en disco ({datetime.fromtimestamp(mtime).strftime("%H:%M")}) '
                      f'después de que la cargaras. Antes de terminar el turno: vuelve a invocarla, vuelve a leer las '
                      f'referencias que estés usando, aplica lo nuevo a tu supervisión y confirma con '
                      f'supervisor-lock beat --session {local} --skill-seen. Rearma también '
                      f'el vigilante: el que tienes arrancó con el código anterior.')
            return json.dumps({'decision': 'block', 'reason': reason + recycle_hook.baton_after_clear(owner, local)})
    if event != 'Stop':
        return ''
    if wait_armed(payload, local):
        # only once the watcher check passed, so this block never uses up the one block of the turn
        if not payload.get('stop_hook_active'):
            # the developer's own messages first; a cut is resumed, never closed. Every block stands alone: one that
            # raises (a corrupt state file) is logged and skipped, never the end of the chain (review C3)
            reason = first_block((
                ('developer', lambda: developer.developer_block(owner, local, payload)),
                # the supervisor of a scope may carry a mission of the root
                ('carried', lambda: carried.reason(payload, locks, mission_watch.carried_ports()) if owner.get('subproject') else ''),
                ('recycle-unseen', lambda: recycle_unseen.stop_block(owner, local)),
                ('paused-limit', lambda: paused_limit_block(owner, local)),
                ('cut', lambda: interrupted.cut_block(owner, local)),
                ('waits', lambda: waits.stop_block(owner, local)),
                ('queue', lambda: fairness.queue_block(owner, local)),
                ('overdue', lambda: reviews.held_for_supervisor(payload.get('cwd') or owner.get('checkout'))),
                ('slots', lambda: fairness.slot_block(owner, local)),
                ('titles', lambda: titles.stop_block(owner, local)),
                ('recycle-role', lambda: recycle.role_text_block(owner, local)),
                ('recycle', lambda: recycle.stop_block(owner, local)),
                ('actions', lambda: actions.stop_block(owner, local)),
                ('rc', lambda: rc.stop_block(owner, local)),
                ('unshown', lambda: unshown.stop_block(owner, local)),
                ('closable', lambda: '' if closing.closer_attending(owner) else closable.closable_block(owner, local)),
                ('cloud', lambda: cloud.cloud_block(owner, local)),
                ('backlog-guard', lambda: backlog.guard_block(owner, local)),
                ('backlog-idle', lambda: backlog.idle_block(owner, local, payload)),
                ('english', lambda: language.english_block(payload, session)),
                ('report', lambda: mission_watch.with_minutes(
                    owner, guard_report.report_block(owner, local, payload, session))),
                # last: the missions never take the place of another control, and what they hold waits its turn
                ('missions', lambda: _missions_block(owner, local))), owner.get('key'), deadline)
            # the reports session's links ride on whatever block the turn gets, or stand alone: one block per turn
            def links():
                return reports_stop.stop_reasons(owner, local, payload, session)
            try:
                if deadline is None:
                    extra = links()
                else:
                    extra = turn_budget.bounded(links, max(LINKS_LEAST_S, deadline - time.monotonic()))[1]
            except Exception:
                util.hook_log('hook-errors.log', traceback.format_exc().rstrip())
                extra = ''
            if extra:
                reason = f'{reason}\n\n{extra}' if reason else extra
            if reason:
                return json.dumps({'decision': 'block', 'reason': reason})
        return ''
    if not payload.get('stop_hook_active'):
        reason = (f'Eres el supervisor de {where}) y vas a terminar el turno sin vigilante: nada te despertaría. '
                  f'Antes de terminar, arma en segundo plano (run_in_background: true): '
                  f'~/.claude/scripts/supervisor-lock wait --owner {local} --timeout 600. Si la supervisión terminó '
                  f'de verdad, con todos sus objetivos verificados, libera el cerrojo: '
                  f'~/.claude/scripts/supervisor-lock release --session {local} --verdict <VEREDICTO>.')
        said = accounting.line(local, may_pass=False)          # without a watcher, the end of its turn says it
        return json.dumps({'decision': 'block', 'reason': f'{reason}\n\n{said}' if said else reason})
    util.hook_log('hook.log', f'{owner.get("key")} {local} stopped twice without a watcher armed; not blocked again')
    watchdog.tell_unwatched(owner, local)
    return ''


def cmd_hook(args):
    """`hook` of the command line, for a caller that did not come through `question_hook.main`."""
    return answer(sys.stdin.read())


def answer(raw):
    """Stop / SessionStart / PreToolUse hook: never fails the session, prints only a decision or context."""
    try:
        out = hook_decide(raw)
    except Exception:
        trace = traceback.format_exc().rstrip()
        try:
            util.hook_log('hook-errors.log', trace)
        except Exception:
            pass
        if 'PreToolUse' in raw:
            ask_gate.ask_gate_error(trace)  # nothing printed: for a question, the wrapper denies
        return 0
    if out:
        print(out)
    return 0
