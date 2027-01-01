"""Supervisors, and any session an API error cut, to wake through the app task, and the record of each wake-up."""
import contextlib
import copy
import fcntl
import glob
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback

from . import (
    app_death, asleep, census, cold_wake, lint, lock as lock_mod, memory_gate, projects, providers, reports, settings, subprojects, transcripts,
    resume_admit, unattended, util, wake_budget,
)
import notice_client   # scripts/lib: settings puts it on the path
from helper_policy import REPORTS, enabled as helper_on, retired_ids


# ---------------------------------------------------------------- revive
# A supervisor whose process died (the app restarted, a crash) ends its turn normally, so no hook and no watcher of its
# own wakes it. Only the app can start a session without a process: a scheduled task of the app (optional, not part of
# the toolkit) runs `revive --plan` every few minutes and sends each target its text. The cross-project message gate lets
# the marker through only for a target this plan named in the last REVIVE_VALID_S.
REVIVE_MARKER = settings.REVIVE_MARKER
REVIVE_MAX_ATTEMPTS = 3
REVIVE_RETRY_S = 10 * 60
REVIVE_VALID_S = settings.REVIVE_VALID_S
DEAD_ALERT_GRACE_S = 50 * 60  # a DEAD supervisor reaches the developer only after the reviver had its chances
# A supervisor whose turn was cut (the account's usage limit, an API error) keeps its process alive and idle: it is not
# dead, and nothing wakes it once the account has usage again. `revive` wakes a live, idle supervisor whose lock is
# running in a working phase (not `guardia`, where a still heartbeat is normal) and whose heartbeat is older than
# STALLED_AFTER_S, the 45 min the skill allows without attending; only while the account has usage. A turn cut by the
# usage limit (its newest record is the limit's error) counts after LIMIT_CUT_AFTER_S instead, on guard too: the
# wake-up turn of a guard supervisor can be the one the limit cuts.
STALLED_AFTER_S = 45 * 60


def revive_path():
    return os.path.join(util.home(), 'revive.json')


@contextlib.contextmanager
def revive_locked():
    if util.looking():
        yield   # a look reads the last plan whole (it is replaced, never rewritten) and leaves no file, not even the lock
        return
    os.makedirs(util.home(), exist_ok=True)
    with open(revive_path() + '.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def revive_load():
    try:
        with open(revive_path()) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def revive_save(data):
    if util.looking():
        return
    tmp = revive_path() + f'.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, revive_path())


def live_hosts():
    live = {}
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if census.pid_alive(rec.get('pid')) and rec.get('hostSessionId'):
            live[rec['hostSessionId']] = rec
    return live


def dead_supervisors(dead_after):
    """(key, owner) of every lock whose owner has no process and no heartbeat for `dead_after` s, paused projects out.
    A project in the fallback mode is not left out of the deaths: its dead supervisor is woken once per supervisor and
    episode (the gate admits that turn in place of the signal of the watcher, which died with it), and a project that
    stays on the plan is woken as if there were no episode at all."""
    live = live_hosts()
    store = lock_mod.Store()
    out = []
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        key = os.path.basename(path)[:-5]
        owner = store.read(key)
        if not owner or not owner.get('session_id') or providers.pause_of(owner.get('checkout')) or asleep.lock(owner):
            continue
        if owner.get('session_id') not in live and util.age_seconds(owner.get('heartbeat')) > dead_after:
            out.append((key, owner))
    return out


def cli_ids(session):
    """The CLI session ids a session answers to (the prompt gate keys its records by them, a plan entry names its
    target by them too), or [] when none is known. Never raises."""
    try:
        return [a for a in census.session_aliases(session) if a != session and not str(a).startswith('local_')]
    except Exception:
        return []


def revived_this_episode(owner):
    """Whether `fallback-gate` already let a wake-up through for this supervisor in the machine's current episode,
    while its project is subject to the mode: the gate admits one wake per supervisor and episode, so another send
    would only be held, and planning it would spend an attempt on it. A project that stays on the plan is never
    held. Any doubt answers False."""
    state = providers.fallback_of(project=owner.get('checkout'))
    if not state:
        return False
    return providers.gate_admitted(cli_ids(owner.get('session_id')), state.get('episode', 0), 'REVIVE',
                                   state.get('since'))


def scope_note(owner):
    """One sentence naming the subproject lock a wake-up is for, so a supervisor of one scope never answers for another;
    empty for main and for a repository without subprojects (the text is then exactly the legacy one)."""
    if not owner.get('subproject'):
        return ''
    return f' Tu cerrojo es el de «{subprojects.lock_project_name(owner)}»: solo supervisas ese ámbito.'


def rearm(owner):
    """The watcher command a woken supervisor rearms: its own scope's, `--subproject` included for a subproject lock."""
    return f'`supervisor-lock wait{subprojects.watcher_flag(owner)}`'


def app_death_note(now=None):
    """One plain sentence when the app closed for lack of memory less than an hour ago (the record `app-relaunch` keeps),
    with a leading space; '' otherwise, so the text stays exactly what it was without the record."""
    try:
        death = app_death.recent_oomd(now)
        return ' ' + app_death.sentence(app_death.facts(death)) if death else ''
    except Exception:
        return ''


def revive_text(owner):
    since = util.clock(owner.get('heartbeat'))
    return (f'{REVIVE_MARKER} Tu proceso murió hacia las {since} (un reinicio de la app u otro corte) y nadie te '
            f'despertó.{scope_note(owner)}{app_death_note()} Te despierta la tarea programada de reanimación, no el desarrollador.\n\n'
            'Antes de seguir: haz el censo de F1 (pudiste morir a mitad de un merge, un deploy o un test), mira '
            'get_usage antes de dar por vigente un límite de uso que anotaste (la cuenta pudo cambiar), vuelve a '
            f'armar tu vigilante ({rearm(owner)}) y sigue tu ciclo desde donde lo dejaste, sin repetir lo hecho.'
            + rc_check_note(owner))


def rc_check_note(owner):
    """With Remote Control always on: the woken supervisor checks it for its sessions in this same turn (they lost it
    with their processes, and the scheduled task only observes it). Empty with the option off."""
    try:
        from . import rc   # lazily: rc imports titles, which imports census
        if not rc.eligible(owner):
            return ''
    except Exception:
        return ''
    return ('\n\nEn este mismo turno, antes de quedarte esperando: tus sesiones perdieron el Remote Control con su '
            'proceso y la tarea de reanimación no lo activa (solo lo observa). Ejecuta `supervisor-lock rc` y actívalo '
            'como dice la fila `RCOFF` de vigilancia.md: primero en las que tienen proceso; despierta solo las que te '
            'proponga el aviso (pasaron la admisión de memoria), la sesión de preguntas la primera.')


def stalled_supervisors(stalled_after, now=None):
    """[(key, owner, verdict)] of live owners (project not paused) whose lock is running with a heartbeat older than
    `stalled_after` s, or older than LIMIT_CUT_AFTER_S when its main transcript ends in the usage limit's error
    (limit_cut). A supervisor on guard (phase `guardia`) counts only for that cut: a quiet heartbeat is normal there,
    but a watcher wake-up turn cut by the limit leaves it silent for good, because its process stays alive.
    verdict is ('busy', None, '') when the session works now (its CLI status, or a transcript touched within
    `stalled_after`), else the watchdog's (reason, epoch, detail)."""
    from . import backlog, watchdog  # imported here: both import this module
    now = time.time() if now is None else now
    live = live_hosts()
    store = lock_mod.Store()
    out = []
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        key = os.path.basename(path)[:-5]
        owner = store.read(key)
        rec = live.get((owner or {}).get('session_id'))
        short = min(LIMIT_CUT_AFTER_S, stalled_after)
        if (not owner or not rec or owner.get('state') != 'running' or asleep.lock(owner)
                or util.age_seconds(owner.get('heartbeat')) <= short or (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')))):
            continue
        # a turn cut by the usage limit shows at once in the main transcript (its newest record is the limit's error),
        # so it needs no 45 min of silence, and neither the CLI's busy status nor the transcripts of background
        # subagents hide it: they work through the limit while the supervisor itself stays cut. Without this, a cut
        # shortly before the window renews, a watcher cut again just before it, or subagents still at work kept the
        # supervisor still for up to 45 min (or until a subagent finished) after the account had usage again
        cut = limit_cut(rec, now, short)
        if cut:
            out.append((key, owner, cut))
            continue
        if backlog.on_guard(owner) or util.age_seconds(owner.get('heartbeat')) <= stalled_after:
            continue
        verdict = None if rec.get('status') == 'busy' else watchdog.stale_reason(rec, now, stalled_after)
        out.append((key, owner, verdict or ('busy', None, '')))
    return out


LIMIT_CUT_AFTER_S = 5 * 60  # quiet time after which a turn cut by the usage limit counts as stalled


def limit_cut(rec, now, quiet):
    """('limit', event epoch, detail) when the main transcript of CLI record `rec` ends in the usage limit's error and
    has been quiet `quiet` s, else None. Subagent transcripts and the CLI status do not count (see stalled_supervisors)."""
    from . import transcripts  # imported here, as backlog and watchdog in stalled_supervisors
    main, _ = transcripts.session_files(rec.get('sessionId'), rec.get('cwd')) if rec else (None, [])
    if not main or now - util.file_mtime(main) <= quiet:
        return None
    recs = transcripts.conv_records(main)
    last = recs[-1] if recs else {}
    if last.get('type') != 'assistant' or not last.get('isApiErrorMessage') or last.get('error') != 'rate_limit':
        return None
    text = next((it.get('text') for it in transcripts.content_items(last) if it.get('type') == 'text'), '')
    return 'limit', last['_ts'], str(text or '').strip()[:100]


def stalled_text(owner, reason, ts, detail):
    since = time.strftime('%H:%M', time.localtime(ts)) if ts else util.clock(owner.get('heartbeat'))
    quiet = int(util.age_seconds(owner.get('heartbeat')) / 60)
    what = {'limit': f'tu turno se cortó hacia las {since} al agotarse el límite de uso de la cuenta («{detail}»)',
            'api': f'tu turno se cortó hacia las {since} por un error de la API («{detail}»)',
            'idle': f'terminaste un turno hacia las {since} sin dejar armado tu vigilante',
            }.get(reason, f'no das señales desde las {since}')
    return (f'{REVIVE_MARKER} No es que tu proceso muriera: sigue vivo, pero {what}, y llevas {quiet} min sin atender '
            f'la supervisión de {subprojects.lock_project_name(owner)} (fase {owner.get("phase") or "-"}). La cuenta tiene '
            'uso ahora. Te despierta la tarea programada de reanimación, no el desarrollador.\n\n'
            'Antes de seguir: haz el censo de F1 (el corte pudo dejar a medias un merge, un deploy o un test), mira '
            'get_usage antes de dar por vigente un límite de uso que anotaste (la cuenta pudo cambiar), vuelve a '
            f'armar tu vigilante ({rearm(owner)}) y sigue tu ciclo desde donde lo dejaste, sin repetir lo hecho.')


def paused_limit_supervisors():
    """[(key, owner, busy)] of live owners (project not paused, not on guard) whose lock is paused for the usage limit
    (lock.paused_for_limit), whatever the heartbeat's age: a paused supervisor that ticks every few minutes keeps it
    fresh. busy is the CLI status only: such a supervisor touches its transcript at every tick."""
    from . import backlog  # imported here, as in stalled_supervisors
    live = live_hosts()
    store = lock_mod.Store()
    out = []
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        key = os.path.basename(path)[:-5]
        owner = store.read(key)
        rec = live.get((owner or {}).get('session_id'))
        if (not owner or not rec or not lock_mod.paused_for_limit(owner) or backlog.on_guard(owner) or asleep.lock(owner)
                or (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')))):
            continue
        out.append((key, owner, rec.get('status') == 'busy'))
    return out


def paused_limit_text(owner):
    since = util.clock(owner.get('paused_at') or owner.get('heartbeat'))
    sid = owner.get('session_id')
    return (f'{REVIVE_MARKER} La cuenta tiene uso ahora (lo dice el uso real, no la hora del límite que anotaste) y tu '
            f'cerrojo de {subprojects.lock_project_name(owner)} sigue en pausa por el límite de uso desde las {since}. El '
            'límite de uso no es motivo de pausa. Te despierta la tarea programada de reanimación, no el desarrollador.\n\n'
            f'Ahora: mira get_usage, ejecuta `supervisor-lock beat --session {sid} --state running`, haz el censo de F1, '
            f'vuelve a armar tu vigilante ({rearm(owner)}) y sigue tu ciclo desde donde lo dejaste, sin repetir '
            'lo hecho. Si lo único que queda espera a un tercero, dilo con '
            '`--state paused --third-party "<qué espera y de quién>"`.')


# ---------------------------------------------------------------- recycled
# A supervisor whose conversation was recycled (`recycle`, session recycling) starts a fresh context after a clear that the
# app does. Nothing wakes a cleared session by itself, so this reason names it, with the whole pick-up text: the same one
# the SessionStart hook gives when it fires, which no trace shows it does. It stops when the supervisor confirms the
# pick-up (`recycle --picked-up`), after REVIVE_MAX_ATTEMPTS notices, or when the marker expires; with the option off no
# supervisor is listed. The notice outranks `dead`, `stalled` and the rest for that lock (it brings the skill reading).


def recycled_text(owner, marker):
    from . import recycle_hook  # lazily: it imports the hooks' modules
    if util.num(marker.get('expired_at')) is not None and util.num(marker.get('cleared_at')) is None:
        return f'{REVIVE_MARKER} ' + recycle_hook.expired_text(owner, owner['session_id'])
    return f'{REVIVE_MARKER} ' + recycle_hook.pickup_text(owner, owner['session_id'])


def plan_recycled(data, now, recycled, lines, targets):
    """Plans the pick-up notices of `recycled` ({key: (owner, marker)}) into `data` (revive.json), `targets` and `lines`,
    and forgets the entries of locks that picked up (or expired)."""
    for key, (owner, marker) in sorted(recycled.items()):
        sid = owner['session_id']
        expired = util.num(marker.get('cleared_at')) is None
        incident = f'expired:{marker.get("applied_at")}' if expired else str(marker.get('cleared_at'))
        entry = data.get(key) or {}
        if entry.get('kind') != 'recycled' or entry.get('session') != sid or entry.get('incident') != incident:
            entry = {'session': sid, 'kind': 'recycled', 'incident': incident, 'attempts': 0}
        if entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            lines.append(f'GIVEUP-RECYCLED {sid} {key} attempts={entry["attempts"]}: the pick-up never came, the watchdog tells '
                         'the developer')
        elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
            lines.append(f'WAIT-RECYCLED {sid} {key} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            entry['attempts'] += 1
            entry['planned_at'] = now
            entry.pop('delivery', None)
            targets.append({'session_id': sid, 'project': subprojects.lock_project_name(owner, key), 'key': key,
                            'reason': 'recycled', 'expired': expired,
                            'cleared_at': time.strftime('%H:%M', time.localtime(util.num(marker.get('cleared_at')) or 0)),
                            'applied_at': time.strftime('%H:%M', time.localtime(util.num(marker.get('applied_at')) or 0)),
                            'attempt': entry['attempts'], 'message': recycled_text(owner, marker)})
            util.hook_log('revive.log', f'PLAN-RECYCLED {key} {sid} attempt={entry["attempts"]}')
        data[key] = entry
    for key in [k for k in data if (data[k] or {}).get('kind') == 'recycled' and k not in recycled]:
        del data[key]   # picked up, expired or released: the next recycle is a new incident


# ---------------------------------------------------------------- skill
# Every supervisor reloads the skill after a change, active or not, in a paused project or not: watching the sessions of
# its project is its responsibility. A live watcher delivers SKILL_CHANGED and a dead process is woken by `dead`, but a
# paused project's watcher holds and nothing else reaches it. `revive` therefore names, with its own reason `skill`, every
# lock whose proof of having read the skill is older than the change by more than SKILL_RELOAD_AFTER_S (and whose lock is
# older than that too), paused projects included, once per skill version and lock: the text is a reload and nothing else,
# it is never a resumption (the pause brake of project-pause lets exactly this planned text through).
SKILL_RELOAD_AFTER_S = settings.SKILL_RELOAD_AFTER_MIN * 60


def skill_supervisors(after_s=None, now=None):
    """[(key, owner, changed_at, paused)] of every lock whose owner has not reloaded the skill within `after_s` s of
    its last change. Active projects use the text-only check (supervisa-sesiones skill files, global rules, config);
    paused projects keep the old broad check (including supervisor-lock scripts, owner's standing order).
    A lock younger than `after_s` is left to its own first reading. Paused projects are included, with paused=True."""
    after_s = SKILL_RELOAD_AFTER_S if after_s is None else after_s
    now = time.time() if now is None else now
    store = lock_mod.Store()
    out = []
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        key = os.path.basename(path)[:-5]
        owner = store.read(key)
        if not owner or not owner.get('session_id') or asleep.lock(owner):
            continue
        paused = bool(providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')))
        changed = lint.skill_newer(owner, include_scripts=lint.broad_reload(owner.get('checkout')))
        if changed is None or now - changed <= after_s or util.age_seconds(owner.get('started')) <= after_s:
            continue
        out.append((key, owner, changed, paused))
    return out


def skill_text(owner, changed_at, paused):
    since = time.strftime('%H:%M', time.localtime(changed_at))
    sid = owner.get('session_id')
    project = subprojects.lock_project_name(owner)
    what = ('La skill supervisa-sesiones, una regla global o el código de supervisor-lock' if paused
            else 'La skill supervisa-sesiones o una regla global')
    head = (f'{REVIVE_MARKER} {what} cambiaron '
            f'hacia las {since} y tu cerrojo de {project} no los ha recargado desde entonces.{scope_note(owner)} '
            'Vigilar a las sesiones de tu proyecto es responsabilidad tuya, y con la skill vieja las vigilas mal. Te '
            'avisa la tarea programada de reanimación, no el desarrollador.\n\n')
    reload = ('invoca la skill con la herramienta Skill, aplica lo nuevo de `reference/cambios.md` (solo lo posterior a '
              f'tu última lectura) y ejecuta `supervisor-lock beat --session {sid} --skill-seen`.')
    if paused:
        return (head + f'El proyecto sigue en pausa por orden del desarrollador y este aviso NO la levanta. Solo recarga: {reload} '
                'No reanudes el proyecto, no lances ni escribas a otras sesiones, no toques rutinas ni retomes trabajo: la '
                'reanudación es decisión suya, con `project-pause resume --order`. Cuando termines de recargar, '
                f'termina el turno; tu vigilante ({rearm(owner)}) duerme durante la pausa.')
    return (head + f'Ahora: {reload} Después sigue tu ciclo desde donde lo dejaste, sin repetir lo hecho; si tu vigilante '
            f'no está armado, vuelve a armarlo ({rearm(owner)}).')


def plan_skill(data, now, owners, excluded, lines, targets, after_s=None):
    """Plans the skill reload notices into `data` (revive.json), `targets` and `lines`, and forgets the entries of
    locks that reloaded. `owners` is skill_supervisors(); `excluded` the lock keys another reason already names this
    run (that wake reads the skill on its own first turn). One notice per skill version and lock: once it was
    delivered (or queued) the entry is kept and not planned again until the version changes."""
    wanted = set()
    digests = {}
    for key, owner, changed, paused in owners:
        if key in excluded:
            wanted.add(key)    # named by another reason this run: its skill entry (if any) is kept as it is
            continue
        broad = lint.broad_reload(owner.get('checkout'))
        if broad not in digests:
            digests[broad] = lint.reload_digest(include_scripts=broad)
        digest = digests[broad]
        wanted.add(key)
        if providers.fallback_of(project=owner.get('checkout')):
            # an episode wakes only a dead supervisor of a project the mode holds: no notice is planned, no attempt is
            # spent and its entry is kept as it is; the next run after the episode names it as before
            lines.append(f'HOLD-SKILL {owner["session_id"]} {key}: fallback mode, the reload notice waits for the end of '
                         'the episode')
            continue
        sid = owner['session_id']
        entry = data.get(key) or {}
        if entry.get('kind') != 'skill' or entry.get('session') != sid or entry.get('incident') != digest:
            entry = {'session': sid, 'kind': 'skill', 'incident': digest, 'attempts': 0}
        tag = 'paused' if paused else 'active'
        if entry.get('delivery') in ('delivered', 'queued'):
            lines.append(f'DONE-SKILL {sid} {key} {tag}: told once for this version, not told again')
        elif entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            lines.append(f'GIVEUP-SKILL {sid} {key} {tag} attempts={entry["attempts"]}')
        elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
            lines.append(f'WAIT-SKILL {sid} {key} {tag} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            entry['attempts'] += 1
            entry['planned_at'] = now
            entry.pop('delivery', None)
            message = skill_text(owner, changed, paused)
            entry['message_len'] = len(message.strip())   # the pause brake compares the text inside the message (lib/session_message.py)
            targets.append({'session_id': sid, 'project': subprojects.lock_project_name(owner, key), 'key': key,
                            'reason': 'skill', 'paused': paused, 'changed_at': time.strftime('%H:%M', time.localtime(changed)),
                            'attempt': entry['attempts'], 'message': message})
            util.hook_log('revive.log', f'PLAN-SKILL {key} {sid} {tag} attempt={entry["attempts"]}')
        data[key] = entry
    for key in [k for k in data if (data[k] or {}).get('kind') == 'skill' and k not in wanted]:
        del data[key]   # reloaded (or released): the next change is a new incident


# ---------------------------------------------------------------- report
# The reports session is woken with the report itself (status-report-session D7): one target per supervision whose
# newest generated slot is neither published nor superseded, spaced `retry_min` apart, `max_attempts` times, then the
# slot is `giveup` and the supervisor's own rung takes over. The attempt counter lives in the slot's state file; the
# entry here (`report:<lock key>`) only lets the message gate recognise the planned text.
REPORT_KEY = 'report:'


def plan_report(data, now, live, skip, lines, targets):
    """Plans the report wakes into `data` (revive.json), `targets` and `lines`. `skip` is the set of session ids another
    reason already names this run. Entries of locks with nothing to deliver are forgotten. Never raises."""
    wanted = set()
    try:
        cfg = settings.REPORTS
        clock = reports.clock()
        for _, owner in reports.locks_for(every=True):
            sid = owner.get('reports')
            if not reports.generating(owner) or not sid or sid in skip or not helper_on(owner, REPORTS):
                continue
            record = reports.reports_record(owner)
            if record is None:
                continue
            key = REPORT_KEY + owner['key']
            if providers.fallback_of(project=owner.get('checkout')):
                # an episode wakes only a dead supervisor of a project the mode holds: the slot is not touched (plan_wake
                # would spend an attempt on it) and its entry is kept as it is; a project on the plan is not held
                wanted.add(key)
                lines.append(f'HOLD-REPORT {sid} {owner["key"]}: fallback mode, its report waits for the end of the '
                             'episode')
                continue
            plan = reports.plan_wake(owner, clock, (live.get(sid) or {}).get('status') == 'busy')
            if plan is None:
                continue
            wanted.add(key)
            slot = plan[1]
            if plan[0] == 'busy':
                lines.append(f'BUSY {sid} {owner["key"]}: working now, its report is not sent')
            elif plan[0] == 'wait':
                lines.append(f'WAIT-REPORT {sid} {owner["key"]} {slot} last_attempt_min={plan[2]}')
            elif plan[0] == 'giveup':
                lines.append(f'GIVEUP-REPORT {owner["key"]} {slot}: not answered {cfg["max_attempts"]} times; the '
                             f'supervisor delivers it')
                util.hook_log('revive.log', f'GIVEUP-REPORT {owner["key"]} {sid} {slot}')
            else:
                _, _, attempt, message = plan
                entry = {'session': sid, 'cli': record.get('cliSessionId'), 'kind': 'report', 'slot': slot,
                         'attempts': attempt, 'planned_at': time.time(), 'message_sha': message_sha(message),
                         'project': subprojects.lock_project_name(owner, owner['key']),
                         'checkout': owner.get('checkout')}   # the message gate looks at its pause again when it sends
                data[key] = entry
                targets.append({'session_id': sid, 'project': entry['project'], 'key': key, 'lock_key': owner['key'],
                                'reason': 'report', 'slot': slot, 'attempt': attempt, 'message': message})
                util.hook_log('revive.log', f'PLAN-REPORT {owner["key"]} {sid} {slot} attempt={attempt}')
    except Exception:
        reports.log_error('plan_report\n' + traceback.format_exc())
        wanted = {k for k, e in data.items() if k.startswith(REPORT_KEY)}   # a failed run forgets nothing
    for key in [k for k in data if k.startswith(REPORT_KEY) and k not in wanted]:
        del data[key]   # published, superseded, given up, paused or released: the next slot is a new plan


# ---------------------------------------------------------------- apierr
# Any session of the app (a supervisor, on guard too, or a worker of any project) whose turn a transient API error
# killed (a network drop: «Can't reach the API server … (EAI_AGAIN)», an overloaded or failing server) stays still
# for good: its process lives on, idle, and nothing that reaches a session in bypass wakes it (session-nudge's socket
# message is held by the app). `revive` names it APIERR_AFTER_S after the error, only when the API answers now
# (api_answers: DNS and TCP, twice), at most APIERR_MAX_WAKES per run (the newest cuts first) and at most
# REVIVE_MAX_ATTEMPTS times in a row without progress (an assistant record without error after the last wake).
# Scheduled-task runs, questions sessions and paused projects are left out.
APIERR_AFTER_S = 2 * 60
APIERR_MAX_AGE_S = settings.APIERR_WINDOW_H * 3600   # an older cut is not retried; its revive.json entry is forgotten
APIERR_MAX_WAKES = settings.APIERR_MAX_WAKES_PER_RUN
APIERR_KEY = 'apierr:'           # revive.json key prefix: one entry per session (its app `local_…` id)
TRANSIENT_API_ERRORS = transcripts.TRANSIENT_API_ERRORS
RESOLVE_TIMEOUT_S = 3
API_PROBE_GAP_S = 5              # between the two probes of api_answers


def api_host():
    """The API server whose name must resolve before a cut session is woken: $SUPERVISOR_API_HOST (tests) or the
    supervision piece's `api_host`."""
    return os.environ.get('SUPERVISOR_API_HOST') or settings.API_HOST


def api_port():
    """The port the TCP probe of api_reachable(tcp=True) connects to: $SUPERVISOR_API_PORT (tests) or 443."""
    try:
        return int(os.environ.get('SUPERVISOR_API_PORT') or 443)
    except ValueError:
        return 443


def api_reachable(host=None, timeout=RESOLVE_TIMEOUT_S, tcp=False):
    """(True, '') when the API server's name resolves within `timeout` s (and, with `tcp`, a TCP connection to its
    port opens within the same budget), else (False, why). getaddrinfo has no timeout of its own, so the probe runs in
    a daemon thread that is abandoned past the budget."""
    host = host or api_host()
    result = {}

    def probe():
        try:
            ok = bool(socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP))
            if ok and tcp:
                socket.create_connection((host, api_port()), timeout=timeout).close()
            result['ok'] = ok   # set last: a probe abandoned half way never reads as reachable
        except (OSError, UnicodeError) as exc:
            result['error'] = str(exc) or exc.__class__.__name__
    worker = threading.Thread(target=probe, daemon=True)
    worker.start()
    worker.join(timeout * (2 if tcp else 1))
    if result.get('ok'):
        return True, ''
    return False, result.get('error') or f'no answer in {timeout:g} s'


def api_answers(gap=None, prior=False):
    """(True, '') when the API answers twice in a row, `gap` s apart (API_PROBE_GAP_S, or $SUPERVISOR_API_PROBE_GAP_S
    in tests): its name resolves and a TCP connection to its port opens (api_reachable(tcp=True)). One probe is enough
    when `prior` says it answered a moment ago (the watcher's poll before). The one network test of every path that
    wakes a session an API error cut: the app task (`revive`), the watcher (`wait`) and the Stop hook (cut_block)."""
    ok, why = api_reachable(tcp=True)
    if ok and not prior:
        if gap is None:
            try:
                gap = max(0.0, float(os.environ.get('SUPERVISOR_API_PROBE_GAP_S') or API_PROBE_GAP_S))
            except ValueError:
                gap = API_PROBE_GAP_S
        time.sleep(gap)
        ok, why = api_reachable(tcp=True)
    return ok, why


def message_sha(text):
    """The digest a revive.json entry keeps of the message planned for it: the message gate lets through only that text."""
    return hashlib.sha256(str(text or '').strip().encode('utf-8')).hexdigest()


transient_cut = transcripts.transient_cut


def progress_after(recs, since):
    """True when the transcript has an assistant record without error newer than `since` (the last wake)."""
    return any(r.get('type') == 'assistant' and not r.get('isApiErrorMessage') and r['_ts'] > since for r in recs)


def app_sessions():
    """sessionId -> the newest app record of every session not archived (the app keeps one copy per account folder)."""
    out = {}
    for rec in census.read_json_files(census.app_glob(), live_only=True):
        sid = rec.get('sessionId')
        if not isinstance(sid, str) or not sid.startswith('local_'):
            continue
        old = out.get(sid)
        if old is None or (util.num(rec.get('lastActivityAt')) or 0) >= (util.num(old.get('lastActivityAt')) or 0):
            out[sid] = rec
    return out


def archived_anywhere(sid):
    """True when any account folder's copy of the session's record is archived (the census skipped those copies)."""
    for path in glob.glob(os.path.join(os.path.dirname(census.app_glob()), glob.escape(sid) + '.json')):
        if census.archived_in_head(path):
            return True
    return False


def project_label(cwd):
    """The name of the repository a cwd belongs to (its main checkout's folder), else the cwd's own folder name."""
    common = projects.common_dir_of(cwd) if isinstance(cwd, str) else None
    if common and os.path.basename(common) == '.git':
        return os.path.basename(os.path.dirname(common))
    return os.path.basename(str(cwd or '').rstrip('/')) or '-'


def is_questions_title(title):
    """True for the title of a questions session, which waits for the developer by design."""
    return any(util.fold_text(m) in util.fold_text(title or '') for m in settings.QUESTIONS_TITLES)


def apierr_candidate(sid, rec, now, live):
    """The candidate dict of one app session record (see apierr_candidates), or None when its turn was not cut by a
    transient API error or the session is left out."""
    cli, cwd = rec.get('cliSessionId'), rec.get('cwd')
    if not isinstance(cli, str) or not isinstance(cwd, str) or rec.get('scheduledTaskId') or notice_client.explanation(cwd):
        return None  # a run of an app scheduled task, or the explanation of a notice: the next one comes on its own
    title = rec.get('title') or ''
    if is_questions_title(title):
        return None  # a questions session waits for the developer by design
    if sid in retired_ids():
        return None  # closing sessions are off here: its supervisor archives it, nobody makes it go on
    main, _ = transcripts.session_files(cli, cwd)
    if not main or now - util.file_mtime(main) > APIERR_MAX_AGE_S:
        return None
    recs = transcripts.conv_records(main)
    cut = transient_cut(recs)
    if not cut or now - cut[0] > APIERR_MAX_AGE_S:
        return None
    if (providers.pause_of(cwd) or providers.fallback_of(project=cwd)) or archived_anywhere(sid):
        return None  # paused by the developer or by the fallback mode, or archived from another account's folder
    return {'sid': sid, 'cli': cli, 'cwd': cwd, 'title': title, 'recs': recs, 'cut': cut,
            'busy': (live.get(sid) or {}).get('status') == 'busy'}


def apierr_candidates(now):
    """[dict] of the app's sessions whose turn a transient API error cut: `sid`, `cli`, `cwd`, `title`, `recs`,
    `cut` (transient_cut) and `busy` (the CLI says it works now). Reads only the tail of each candidate's main
    transcript, and only of transcripts written in the last APIERR_MAX_AGE_S."""
    live = live_hosts()
    out = []
    for sid, rec in sorted(app_sessions().items()):
        cand = apierr_candidate(sid, rec, now, live)
        if cand:
            out.append(cand)
    return out


WAKERS = {'task': 'la tarea programada de reanimación', 'supervisor': 'tu supervisora',
          'watcher': 'tu propio vigilante'}


def apierr_text(cand, owner, attempt, waker='task'):
    when = time.strftime('%H:%M', time.localtime(cand['cut'][0]))
    again = f' Es el intento {attempt} de {REVIVE_MAX_ATTEMPTS}.' if attempt > 1 else ''
    if owner:
        resume = ('Antes de seguir: haz el censo de F1 (el corte pudo dejar a medias un merge, un deploy o un test), '
                  f'vuelve a armar tu vigilante ({rearm(owner)}), relanza lo que muriera en segundo plano y sigue tu '
                  'ciclo desde donde lo dejaste, sin repetir lo hecho.')
        scope = scope_note(owner)
    else:
        resume = ('Sigue donde lo dejaste, sin repetir lo hecho. Antes comprueba si el corte dejó algo a medias (un '
                  'merge, un deploy, un test) y vuelve a lanzar lo que muriera en segundo plano: esperas, monitores y '
                  'subagentes (los trabajos de `heavy-job jobs` lanzados con --detach sí sobreviven).')
        scope = ''
    return (f'{REVIVE_MARKER} Tu turno se cortó hacia las {when} por un error de conexión con la API («{cand["cut"][2]}»), '
            f'no por tu trabajo, y nadie lo retomó. La conexión ya vuelve a funcionar.{scope}{again} Te despierta '
            f'{WAKERS.get(waker, WAKERS["task"])}, no el desarrollador.\n\n'
            f'{resume} Este aviso no cambia lo que tenías autorizado.')


def apierr_due_soon(cands, now):
    """True when a candidate may be woken in this run (not busy, cut APIERR_AFTER_S ago or more): only then is the
    network probed, before revive.json is locked."""
    return any(not c['busy'] and now - c['cut'][0] >= APIERR_AFTER_S for c in cands)


def plan_apierr(data, now, cands, net, dead_sessions, lock_owners, lines):
    """Targets for the sessions a transient API error cut (`cands`, from apierr_candidates, read before the lock),
    updating their revive.json entries in `data`. `net` is api_answers() probed before the lock, or None when it was
    not probed. At most APIERR_MAX_WAKES targets, the newest cuts first; the rest wait for the next run. Returns
    (targets, handled): `handled` is the set of session ids this run deals with (named, busy, given up, waiting for
    their next try, their turn or the network), so no other reason wakes them in the same run."""
    targets, handled = [], set()
    for key in [k for k, e in data.items() if k.startswith(APIERR_KEY)
                and now - (util.num((e or {}).get('planned_at')) or util.num((e or {}).get('incident')) or 0)
                > APIERR_MAX_AGE_S]:
        del data[key]   # an old streak (or one never planned): its session recovered long ago or was given up
    due = []
    for cand in sorted((c for c in cands if c['sid'] not in dead_sessions), key=lambda c: -c['cut'][0]):
        sid, (ts, error, _text) = cand['sid'], cand['cut']
        if cand['busy']:
            handled.add(sid)
            lines.append(f'BUSY {sid} apierr: working now, not woken')
            continue
        key = APIERR_KEY + sid
        entry = data.get(key) or {}
        if entry.get('session') != sid or progress_after(cand['recs'], util.num(entry.get('planned_at')) or 0):
            entry = {'session': sid, 'kind': 'apierr', 'attempts': 0}   # progress since the last wake: a new streak
        entry.update(cli=cand['cli'], incident=ts, error=error)
        data[key] = entry
        if now - ts < APIERR_AFTER_S:
            handled.add(sid)
            lines.append(f'WAIT-APIERR {sid} cut {int(now - ts)} s ago: the CLI may still be retrying')
        elif entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            handled.add(sid)
            lines.append(f'GIVEUP-APIERR {sid} attempts={entry["attempts"]}: woken {REVIVE_MAX_ATTEMPTS} times without '
                         'progress, not woken again until it moves')
        elif now - (util.num(entry.get('planned_at')) or 0) < REVIVE_RETRY_S:
            handled.add(sid)
            lines.append(f'WAIT-APIERR {sid} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            handled.add(sid)
            due.append((cand, key, entry))
    if not due:
        return targets, handled
    reachable, why = net if net is not None else (False, 'not probed')
    if not reachable:
        lines.append(f'NONET {len(due)} session(s) cut by an API error wait: {api_host()} does not answer ({why})')
        return targets, handled
    for cand, key, entry in due[APIERR_MAX_WAKES:]:
        lines.append(f'LATER-APIERR {cand["sid"]}: over {APIERR_MAX_WAKES} wakes in this run, woken in the next one')
    for cand, key, entry in due[:APIERR_MAX_WAKES]:
        sid = cand['sid']
        lock_key, owner = lock_owners.get(sid, (None, None))
        entry['attempts'] += 1
        entry['planned_at'] = now
        entry.pop('delivery', None)
        entry.pop('sent_at', None)
        project = subprojects.lock_project_name(owner, lock_key) if owner else project_label(cand['cwd'])
        entry['project'] = project
        message = apierr_text(cand, owner, entry['attempts'])
        entry['message_sha'] = message_sha(message)
        targets.append({'session_id': sid, 'project': project, 'key': key, 'reason': 'apierr',
                        'role': 'supervisor' if owner else 'session', 'cli': cand['cli'], 'error': cand['cut'][1],
                        'cut_at': time.strftime('%H:%M', time.localtime(cand['cut'][0])),
                        'attempt': entry['attempts'], 'message': message})
        util.hook_log('revive.log', f'PLAN-APIERR {sid} cli={cand["cli"]} error={cand["cut"][1]} '
                                    f'attempt={entry["attempts"]}')
    return targets, handled


def lock_owners_by_session():
    """session id -> (lock key, owner) of every supervision lock."""
    out = {}
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        owner = lock_mod.Store().read(os.path.basename(path)[:-5])
        if owner and owner.get('session_id'):
            out[owner['session_id']] = (os.path.basename(path)[:-5], owner)
    return out


def record_apierr_wake(cand, by, now=None, owners=None):
    """Count a wake of the cut session `cand` that does not go through the app task (its supervisor sends the text,
    or its own watcher ends): the same revive.json entry, attempts and give-up as plan_apierr, so the task does not
    wake it a second time within REVIVE_RETRY_S. Returns (attempt, owner, lock key, message): the message is the text
    to send (by='supervisor'; its digest is kept for the message gate), None for the watcher, which sends nothing.
    attempt is None when it was already woken REVIVE_MAX_ATTEMPTS times without progress."""
    now = time.time() if now is None else now
    owners = lock_owners_by_session() if owners is None else owners
    lock_key, owner = owners.get(cand['sid'], (None, None))
    with revive_locked():
        data = revive_load()
        key = APIERR_KEY + cand['sid']
        entry = data.get(key) or {}
        if entry.get('session') != cand['sid'] or progress_after(cand['recs'], util.num(entry.get('planned_at')) or 0):
            entry = {'session': cand['sid'], 'kind': 'apierr', 'attempts': 0}
        if entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            return None, owner, lock_key, None
        entry.update(cli=cand['cli'], incident=cand['cut'][0], error=cand['cut'][1], attempts=entry['attempts'] + 1,
                     planned_at=now, by=by,
                     project=subprojects.lock_project_name(owner, lock_key) if owner else project_label(cand['cwd']))
        entry.pop('delivery', None)
        entry.pop('sent_at', None)
        message = None if by == 'watcher' else apierr_text(cand, owner, entry['attempts'], waker=by)
        if message is None:
            entry.pop('message_sha', None)
        else:
            entry['message_sha'] = message_sha(message)
        data[key] = entry
        revive_save(data)
    util.hook_log('revive.log', f'WAKE-APIERR {cand["sid"]} by={by} error={cand["cut"][1]} attempt={entry["attempts"]}')
    return entry['attempts'], owner, lock_key, message


def cmd_revive_text(args):
    """`revive --text <local_id>`: the wake-up text for one session a transient API error cut, for its supervisor to
    send (the watcher's `APIERR <id>` line); the wake is counted like one of the app task."""
    sid = args.text
    rec = app_sessions().get(sid)
    cand = apierr_candidate(sid, rec, time.time(), live_hosts()) if rec else None
    if not cand:
        print(f'NOT-CUT {sid}: its newest record is not a transient API error (it moved on, or it is left out: '
              'paused, archived, a questions session or a scheduled run)')
        return 1
    attempt, _, _, message = record_apierr_wake(cand, 'supervisor')
    if attempt is None:
        print(f'GIVEUP-APIERR {sid}: woken {REVIVE_MAX_ATTEMPTS} times without progress, not woken again until it moves')
        return 1
    if args.json:
        print(json.dumps({'session_id': sid, 'error': cand['cut'][1], 'attempt': attempt, 'message': message},
                         ensure_ascii=False, indent=1))
    else:
        print(message)
    return 0


def revive_exhausted(key, owner):
    entry = revive_load().get(key) or {}
    return entry.get('incident') == owner.get('heartbeat') and entry.get('attempts', 0) >= REVIVE_MAX_ATTEMPTS


def account_switch_rescue():
    """account-switch's rescue_due(): {event, since, sessions, resume_task, due_in, command} when an account switch is
    pending and nobody claimed it (2026-12-11: the app spawned the resume task's session and never gave it its prompt),
    else None. Advisory: an absent or older account-switch, or any error, gives None."""
    try:
        again = getattr(providers.account_switch_module(), 'catch_up', None)
        if callable(again) and not util.looking():
            again()      # it may owe a wake it did not know of: a supervisor cut after the close, or listed late
        due = getattr(providers.account_switch_module(), 'rescue_due', None)
        found = due() if callable(due) else None
        return found if isinstance(found, dict) and found.get('command') else None
    except Exception:
        try:
            util.hook_log('revive-errors.log', traceback.format_exc().rstrip())
        except OSError:
            pass
        return None


def account_switch_admission_cap(now):
    """account-switch's revive_admission_cap(now): (cap, note) when an account switch happened in the last 30 min on a
    low-cap plan (or without a usage reading), else (None, None). Advisory: never raises."""
    try:
        fn = getattr(providers.account_switch_module(), 'revive_admission_cap', None)
        res = fn(now) if callable(fn) else (None, None)
        if isinstance(res, tuple) and len(res) == 2:
            return res
    except Exception:
        try:
            util.hook_log('revive-errors.log', traceback.format_exc().rstrip())
        except OSError:
            pass
    return None, None


def drop_asleep(targets, data, before, lines):
    """The targets without those he ordered to leave asleep, whose entries stay as they were before this pass."""
    kept = []
    for target in targets:
        if not asleep.holds(target['session_id']):
            kept.append(target)
            continue
        _put_back(target, data, before)
        lines.append(f'ASLEEP {target["session_id"]} {target["key"]}: asleep by his order; not named')
    return kept


def drop_ended(targets, data, before, lines, cwds):
    """The targets without whoever ended its mission (H17). `cwds`: session id -> folder, for those that hold no lock. What he
    approved is not asked here: his yes is owed (H27)."""
    from . import mission_watch     # lazily: it imports the readers of the census
    owners, kept = lock_owners_by_session(), []
    for target in targets:
        sid = target['session_id']
        if target['reason'] == 'report' or not mission_watch.at_rest(sid, cwds.get(sid), owners.get(sid, (None, None))[1]):
            kept.append(target)
            continue
        _put_back(target, data, before)
        lines.append(f'ENDED {sid} {target["key"]}: its mission is over; not named')
    return kept


def _put_back(target, data, before):
    if target['key'] in before:
        data[target['key']] = copy.deepcopy(before[target['key']])
    else:
        data.pop(target['key'], None)


def approval_gate(targets, data, before, lines):
    """The approval of resumes (resume-approval `admit --peek`): a target the ledger does not grant is put back exactly
    like a trimmed one (a DEFER line, no attempt spent) and its text is kept for the batch. The gate spends the approval
    at the send, so this only looks. The skill-reload notices ask as `skill-reload`, so that the batch and the log say a
    rule change is what would wake a stopped supervisor; every other reason asks as `revive`. With the piece off, or not
    installed, it is a no-op."""
    if util.looking():   # asking stores the text and opens the batch of his question
        if targets and resume_admit.command() is not None:
            lines.append('LOOK the approval and the budget of wakes are not asked: a target named here may still have to wait')
        return targets
    kept = list(targets)
    for source in ('skill-reload', 'revive'):
        group = [t for t in targets if (t.get('reason') == 'skill') == (source == 'skill-reload')]
        answer = resume_admit.admit(source, [t['session_id'] for t in group], peek=True,
                                    text={t['session_id']: t['message'] for t in group})
        for target in group:
            verdict = (answer or {}).get(target['session_id'])
            if verdict is not None:
                memory_gate._restore(target, data, before, lines, 'approval: ' + resume_admit.reason_text(verdict))
                kept.remove(target)
    return kept


QUESTION_KEY = 'resume-question:'     # revive.json key prefix: one entry per questions session (its app `local_…` id)
QUESTION_PREFIX = '[reanudación]'      # what the sender gate and the questions session know the text by
QUESTION_CHOICE = 'Reanudar todas'     # the first option of its dialog (`resume_batch.dialog`)


def approval_wakes(refresh=None):
    """The `[reanudación]` wakes of the open batches, delivered or not (`resume-approval wake`), or None when the approval
    is not in use or cannot answer. `refresh` names batches: the ledger judges their sessions again first, and one with nothing
    left to decide is not in the answer."""
    argv = resume_admit.command()
    if argv is None:
        return None
    args = argv + ['wake', '--json', '--delivered'] + (['--refresh', *refresh] if refresh else [])
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=resume_admit.TIMEOUT_S * 2,
                             stdin=subprocess.DEVNULL)
        rows = json.loads(out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        rows = None
    if not isinstance(rows, list):
        util.hook_log('resume-approval.log', 'resume-approval-error: the owed questions could not be read')
        return None
    return [r for r in rows if isinstance(r, dict) and r.get('batch') and r.get('session') and r.get('text')]


def question_text(wakes):
    """The text for one questions session: the stored one for a single batch, else one message that names them all."""
    if len(wakes) == 1:
        return wakes[0]['text']
    rows = '\n'.join(f"- {w.get('project')}: `~/.claude/scripts/resume-approval show {w['batch']} --dialog`" for w in wakes)
    return f'{QUESTION_PREFIX} hay {len(wakes)} tandas de reanudaciones que decidir, una detrás de otra:\n{rows}'


def process_start(rec):
    """When the process of a CLI record started (epoch s), or None when the record does not say."""
    started = util.num(rec.get('startedAt'))
    return started / 1000 if started else None


def question_shown_since(recs, since):
    """Whether this question reached the conversation after `since`: its message, or its dialog (another notice may have
    made the session present it again)."""
    for rec in recs:
        if rec['_ts'] < since:
            continue
        if rec['type'] == 'user' and QUESTION_PREFIX in json.dumps((rec.get('message') or {}).get('content'),
                                                                   ensure_ascii=False):
            return True
        if any(it.get('type') == 'tool_use' and it.get('name') == 'AskUserQuestion'
               and QUESTION_CHOICE in json.dumps(it.get('input'), ensure_ascii=False)
               for it in transcripts.content_items(rec)):
            return True
    return False


def question_lost(wake, app, live):
    """('LOST', which) when the question of a delivered wake can no longer be on screen, because the process that got it is
    gone (the app was closed, and maybe opened again); ('UNKNOWN', why) when that cannot be told; else None.

    `which` names the loss, so that it is asked about again once: the start of the process that never got the question,
    or, without a process, the last thing the session wrote. In the process that got it a dialog he dismissed stays
    dismissed."""
    sid, delivered = wake['session'], wake['delivered_at']
    rec = live.get(sid)
    record = rec or app.get(sid) or {}
    path, _ = transcripts.session_files(record.get('sessionId') if rec else record.get('cliSessionId'), record.get('cwd'))
    recs = transcripts.conv_records(path) if path else []
    if rec is None:
        return 'LOST', f'gone:{int(recs[-1]["_ts"]) if recs else 0}'
    started = process_start(rec)
    if started is None:
        return 'UNKNOWN', 'its process does not say when it started, so the question is not asked again'
    if started <= delivered or question_shown_since(recs, started):
        return None
    return 'LOST', f'process:{int(started)}'


def questions_due(rows, app, live, lines=None):
    """The wakes to deliver among `rows`: the owed ones, and the delivered ones whose question was lost (`lost`)."""
    due = []
    for wake in rows:
        if not wake.get('delivered_at'):
            due.append(wake)
            continue
        found = question_lost(wake, app, live)
        if found and found[0] == 'LOST':
            due.append(dict(wake, lost=found[1]))
        elif found and lines is not None:
            lines.append(f'UNKNOWN-QUESTION {wake["session"]} batch={wake["batch"]}: {found[1]}')
    return due


def question_incident(wakes):
    """What a message is about: each batch, when its wake was asked for and, for a lost question, which loss."""
    return sorted(' '.join(str(p) for p in (w['batch'], w.get('requested_at'), w.get('lost')) if p is not None) for w in wakes)


def question_hold(sid, wakes, app, live, now):
    """(tag, why) when a questions session must not be told now, else None. A dialog that is open in a live process would
    be answered by the message, so it is left alone; one asked before that process started was lost with an older one."""
    record = app.get(sid)
    if record is None or archived_anywhere(sid):
        return 'GONE', 'the questions session does not exist or is archived'
    for cwd in [record.get('cwd')] + [w.get('cwd') for w in wakes]:
        paused, fallback = providers.pause_of(cwd), providers.fallback_of(project=cwd)
        if paused or fallback:
            return 'HOLD', 'paused project' if paused else 'fallback mode, the question waits for the end of the episode'
    rec = live.get(sid)
    if rec is not None:
        if rec.get('status') == 'busy':
            return 'BUSY', 'working now, not told'
        path, _ = transcripts.session_files(rec.get('sessionId'), rec.get('cwd'))
        waiting = transcripts.waiting_on_human(transcripts.conv_records(path), now) if path else None
        if waiting and now - waiting[1] >= (process_start(rec) or 0):
            return 'HUMAN', f'its dialog is open ({waiting[0]}), not told'
    return None


def plan_resume_questions(data, now, live, targets, lines):
    """The questions the approval of expensive resumes owes to the questions sessions: one target of kind
    `resume-question` per session, naming every batch it has to ask about. This task delivers them because the
    supervisor of the project cannot be relied on: it is often one of the sessions that wait for the answer. The
    question asks for no approval itself, and goes first in the plan: it is what lets the expensive ones out.
    One already delivered is due again when the app was closed with it unanswered (`question_lost`). The batch keeps its
    `delivered_at` meanwhile: what the store knows as told does not change until the new message is delivered.
    Returns `targets` with the questions in front."""
    rows = approval_wakes()
    if rows is None:
        return targets   # not in use, or no answer: nothing is planned and nothing is forgotten
    planned, app = {t['session_id'] for t in targets}, app_sessions() if rows else {}
    by_session = {}
    for wake in questions_due(rows, app, live, lines):
        by_session.setdefault(wake['session'], []).append(wake)
    due = {}
    for sid, wakes in sorted(by_session.items()):
        key = QUESTION_KEY + sid
        entry = data.get(key) or {}
        # a wake asked for again (its batch grew, its dialog was lost) is a new incident; the spacing between two messages stays
        incident = question_incident(wakes)
        if set(incident) - set(entry.get('incident') or []):
            entry = {'session': sid, 'kind': 'resume-question', 'attempts': 0, 'planned_at': entry.get('planned_at', 0)}
        entry['incident'] = incident
        data[key] = entry
        # one batch of a paused project does not hold back the ones of another project (a shared questions session)
        free = [w for w in wakes if question_hold(sid, [w], app, live, now) is None]
        hold = None if free else question_hold(sid, wakes, app, live, now)
        if sid in planned:
            lines.append(f'WAIT-QUESTION {sid} {key}: woken for another reason in this run')
        elif hold:
            lines.append(f'{hold[0]}-QUESTION {sid} {key}: {hold[1]}')
        elif all(w.get('blocked') for w in wakes):     # the gate would refuse it: no plan, no attempt
            lines.append(f'LONG-QUESTION {sid} {key}: {wakes[0]["blocked"]}; its supervisor opens a fresh one '
                         '(`supervisor-lock handoff --questions`), or the first session he types in asks him')
        elif entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            lines.append(f'GIVEUP-QUESTION {sid} {key} attempts={entry["attempts"]}: the desktop notice named the batch')
        elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
            lines.append(f'WAIT-QUESTION {sid} {key} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            due[sid] = {w['batch'] for w in free}
    waiting = {w['session'] for w in rows}
    for key in [k for k, e in data.items() if (e or {}).get('kind') == 'resume-question' and e.get('session') not in waiting]:
        del data[key]   # answered or closed: the next question is a new incident
    if not due:
        return targets
    # to judge the sessions of a batch again writes in it: a look takes the batch as it stands
    fresh = rows if util.looking() else approval_wakes(refresh=sorted(set().union(*due.values())))
    if fresh is None:
        lines.append('HOLD-QUESTION the approval did not answer: its questions wait for the next run')
        return targets
    fresh, questions = questions_due(fresh, app, live), []
    for sid in sorted(due):
        key, entry = QUESTION_KEY + sid, data[QUESTION_KEY + sid]
        wakes = [w for w in fresh if w['session'] == sid]
        if not wakes:
            lines.append(f'NONE-QUESTION {sid} {key}: nothing is left to decide')
            continue
        message = question_text(wakes)
        entry.update(attempts=entry['attempts'] + 1, planned_at=now, batches=[w['batch'] for w in wakes],
                     incident=question_incident(wakes),
                     project=', '.join(sorted({w.get('project') or '' for w in wakes})),
                     # the message gate looks at their pause and their reserve mode again when it sends
                     checkouts=sorted({c for c in [app[sid].get('cwd')] + [w.get('cwd') for w in wakes] if c}))
        entry.pop('delivery', None)
        questions.append({'session_id': sid, 'project': entry['project'], 'key': key, 'reason': 'resume-question',
                          'batches': entry['batches'], 'attempt': entry['attempts'], 'message': message})
        util.hook_log('revive.log', f'PLAN-QUESTION {key} {sid} batches={",".join(entry["batches"])} '
                                    f'attempt={entry["attempts"]}')
    return questions + targets


def questions_told(entry):
    """The question reached its session: every batch its message named owes no wake any more."""
    argv = resume_admit.command()
    for batch in (entry.get('batches') or []) if argv else []:
        try:
            subprocess.run(argv + ['wake', '--done', batch], capture_output=True, text=True,
                           timeout=resume_admit.TIMEOUT_S, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            util.hook_log('resume-approval.log', f'resume-approval-error: wake --done {batch}: {type(exc).__name__}')


def plan_approved(data, now, targets, lines):
    """The wakes he approved and that nobody has delivered (D6): one target of kind `approved` each, with the text the
    waker that asked stored, so that this task delivers it when the waker's own window has closed. The attempts and the
    spacing are those of every revive reason; the entry goes when the approval is spent (the gate spends it) or settled."""
    planned = {t['session_id'] for t in targets}
    rows = resume_admit.approved()
    wanted = set()
    for row in rows or []:
        sid = row['target']
        key = f'approved:{sid}'
        wanted.add(key)
        text = str(row.get('text') or '')
        if sid in planned:
            continue   # named by another reason this run: that text goes, and its send spends the approval
        if providers.fallback_of(project=row.get('cwd')):
            # an episode wakes only a dead supervisor of a project the mode holds (the reserve-mode gate lets a planned
            # send through whoever it is for): his approval waits, unspent and unplanned, for the end of the episode
            lines.append(f'HOLD-APPROVED {sid} {key}: fallback mode, the wake he approved waits for the end of the episode')
            continue
        if not text.strip():
            lines.append(f'NOTEXT-APPROVED {sid} {key}: approved, but the waker stored no text; it delivers on its own pass')
            continue
        entry = data.get(key) or {}
        if entry.get('kind') != 'approved' or entry.get('session') != sid or entry.get('incident') != row.get('at'):
            entry = {'session': sid, 'kind': 'approved', 'incident': row.get('at'), 'attempts': 0}
        if entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            lines.append(f'GIVEUP-APPROVED {sid} {key} attempts={entry["attempts"]}')
        elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
            lines.append(f'WAIT-APPROVED {sid} {key} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            entry['attempts'] += 1
            entry['planned_at'] = now
            entry.pop('delivery', None)
            message = text if REVIVE_MARKER in text else f'{REVIVE_MARKER} {text}'
            entry['project'] = row.get('project')
            targets.append({'session_id': sid, 'project': row.get('project') or '', 'key': key, 'reason': 'approved',
                            'batch': row.get('batch'), 'attempt': entry['attempts'], 'message': message})
            util.hook_log('revive.log', f'PLAN-APPROVED {key} {sid} batch={row.get("batch")} attempt={entry["attempts"]}')
        data[key] = entry
    if rows is not None:
        for key in [k for k in data if (data[k] or {}).get('kind') == 'approved' and k not in wanted]:
            del data[key]   # spent, settled or expired: nothing is owed


def plan_project_resumes(data, now, targets, lines):
    """The resumes he ordered (`project-pause resume`) that no sender got through: held for use or for its turn, or never
    sent. One target each; the approval below holds it until it may go, so it goes out by itself."""
    pause = providers.pause_module()
    try:
        owed = pause.resume_owed(now) if pause else []
    except Exception as exc:
        util.hook_log('revive.log', f'project resumes not read: {type(exc).__name__}')
        return
    wanted, planned = set(), {t['session_id'] for t in targets}
    for row in owed:
        sid = row['session']
        key = f'project-resume:{sid}'
        wanted.add(key)
        if sid in planned or _ran_after(sid, row['resumed_at'], now) or providers.fallback_of():
            continue
        entry = data.get(key) or {}
        if entry.get('incident') != row['resumed_at']:
            entry = {'session': sid, 'kind': 'project-resume', 'incident': row['resumed_at'], 'attempts': 0}
        if entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
            lines.append(f'GIVEUP-RESUME {sid} {key} attempts={entry["attempts"]}')
        elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
            lines.append(f'WAIT-RESUME {sid} {key} last_attempt_min={int((now - entry["planned_at"]) / 60)}')
        else:
            entry['attempts'] += 1
            entry['planned_at'] = now
            entry.pop('delivery', None)
            if not util.looking():
                pause.resume_held(sid)     # the sender gate lets it through after its window too
            targets.append({'session_id': sid, 'project': row['name'], 'key': key, 'reason': 'project-resume',
                            'attempt': entry['attempts'], 'message': f'{REVIVE_MARKER} {row["text"]}'})
        data[key] = entry
    for key in [k for k in data if (data[k] or {}).get('kind') == 'project-resume' and k not in wanted]:
        del data[key]   # delivered, paused again or gone: nothing is owed


def _ran_after(sid, stamp, now):
    """The session is at work, or something reached it after `stamp`: its resume is not owed."""
    try:
        import resume_cost  # scripts/lib: settings puts it on the path
        stopped = resume_cost.supervisor_module('stopped')
        import switch_pass
        info = stopped.stopped_info(sid, now=now)
        return not info['stopped'] or info['busy'] or switch_pass.delivered(info, {'at': stamp})
    except Exception:
        return False


def approved_first(targets, before):
    """`targets` with the supervisors he approved in front, whatever reason names them: his yes is given, and after the
    task that claimed an account switch has finished this task is the only one that can deliver it. Those nobody has tried
    go before one whose send failed, then the oldest yes first, so that with a cap of P targets per pass N of them are all
    sent in ceil(N / P) passes."""
    said = {row['target']: util.num(row.get('at')) or 0 for row in resume_admit.approved() or []} if targets else {}
    owners = lock_owners_by_session() if said else {}
    first = [t for t in targets if t['session_id'] in said and t['session_id'] in owners]
    first.sort(key=lambda t: (util.num((before.get(t['key']) or {}).get('attempts')) or 0, said[t['session_id']]))
    return first + [t for t in targets if t not in first]


def cmd_revive(args):
    """`--look` answers what the next pass would name and changes nothing. Without it (`--plan`) the pass is real: the plan
    is what the sender gate lets through, and each name on it has one attempt less."""
    if not getattr(args, 'look', False):
        return _revive(args)
    if args.plan or args.sent or args.text:
        print('revive: --look only looks; it goes alone (or with --json)', file=sys.stderr)
        return 2
    with util.look_only():
        return _revive(args)


def _revive(args):
    now = time.time()
    if getattr(args, 'text', None):
        return cmd_revive_text(args)
    if args.sent:
        with revive_locked():
            data = revive_load()
            # the entry planned last for that session: an older one (another reason, another incident) may share it
            mine = sorted(((util.num((e or {}).get('planned_at')) or 0, k) for k, e in data.items()
                           if isinstance(e, dict) and e.get('session') == args.sent), reverse=True)
            if mine:
                key = mine[0][1]
                entry = data[key]
                entry['delivery'] = args.delivery or 'unknown'
                entry['sent_at'] = now
                revive_save(data)
                if entry.get('kind') == 'resume-question' and entry['delivery'] in ('delivered', 'queued'):
                    questions_told(entry)
                if entry.get('kind') == 'project-resume' and entry['delivery'] in ('delivered', 'queued'):
                    pause = providers.pause_module()
                    if pause:
                        pause.mark_delivered(args.sent)
                util.hook_log('revive.log', f'SENT {key} {args.sent} delivery={entry["delivery"]} '
                                       f'attempt={entry.get("attempts")}')
                print(f'recorded {key} delivery={entry["delivery"]}')
                return 0
        print(f'unknown target {args.sent}', file=sys.stderr)
        return 2
    targets, lines = [], []
    recovery = getattr(args, 'recovery', None)   # given by the command; not imported here
    if providers.machine_standby():
        lines.append('HOLD this machine is on standby (machine-role): no supervisor is woken from here')
        if args.json:
            print(json.dumps({'targets': targets, 'notes': lines, 'account_switch': None}, ensure_ascii=False,
                             indent=1))
        else:
            print('\n'.join(lines))
            print('NONE nothing to revive')
        return 0
    # An episode no longer holds the whole pass: the dead supervisors of every project are woken (a project that
    # stays on the plan as if there were no episode, a project subject to the mode once per supervisor and episode,
    # which is what the gate admits). Everything else below keeps checking its own project, so an episode still names
    # no stalled, paused or unattended supervisor of a project the mode holds.
    if providers.fallback_of():
        lines.append('NOTE fallback mode: only dead supervisors are woken during the episode, once per supervisor '
                     'and episode; every other reason keeps waiting for its own project')
    has_usage = providers.account_has_usage()
    # an account switch the app's resume task left unclaimed: this task claims it (account-switch brief --rescue); not
    # held by the memory gate, which spaces wake-ups of supervisors: a switch left every session stopped
    switch = account_switch_rescue() if has_usage is not False else None
    if switch:
        lines.append(f'SWITCH event={switch["event"]} since={switch["since"]} sessions={switch["sessions"]} '
                     f'resume_task={switch["resume_task"]} due_in={switch["due_in"]}s: run `{switch["command"]}` '
                     'and follow it')
    memory_held = (False, None) if has_usage is False else memory_gate.hold_for_memory(lines)   # (held, cap)
    if has_usage is False:
        lines.append('HOLD the account is out of usage: nobody is woken until it has usage again')
    elif memory_held[0]:
        pass   # memory is not GO: nobody is planned and revive.json is left as it is (memory_gate)
    else:
        # the sessions an API error cut, and the network, are read before revive.json is locked: the probe takes up
        # to a few seconds, and the watcher and `revive --text` wait on that lock
        api_cands = apierr_candidates(now)
        net = api_answers() if apierr_due_soon(api_cands, now) else None
        from . import recycle_hook  # lazily: it imports the hooks' modules
        recycled = {k: (o, m) for k, o, m in recycle_hook.recycled_supervisors(now)
                    if not (providers.pause_of(o.get('checkout')) or providers.fallback_of(project=o.get('checkout')))}
        with revive_locked():
            data = revive_load()
            before = memory_gate.snapshot(data)
            dead = [(k, o) for k, o in dead_supervisors(args.dead_after) if k not in recycled]
            dead_keys = {k for k, _ in dead}
            for key in [k for k in data if k not in dead_keys
                        and (data[k] or {}).get('kind') not in ('unattended', 'stalled', 'paused-limit', 'apierr', 'skill',
                                                                'recycled', 'report', 'approved',
                                                                'resume-question', 'recover')]:
                del data[key]  # alive again (or released): the next death is a new incident
            for key, owner in dead:
                entry = data.get(key) or {}
                if entry.get('incident') != owner.get('heartbeat') or entry.get('session') != owner['session_id']:
                    entry = {'session': owner['session_id'], 'incident': owner.get('heartbeat'), 'attempts': 0}
                if revived_this_episode(owner):
                    lines.append(f'HOLD-EPISODE {owner["session_id"]} {key}: the gate already let a wake-up through '
                                 'for it in this episode, and admits one per supervisor and episode; none is planned')
                elif entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
                    lines.append(f'GIVEUP {owner["session_id"]} {key} attempts={entry["attempts"]}: the watchdog tells '
                                 'the developer')
                elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
                    lines.append(f'WAIT {owner["session_id"]} {key} last_attempt_min='
                                 f'{int((now - entry["planned_at"]) / 60)}')
                else:
                    entry['attempts'] += 1
                    entry['planned_at'] = now
                    entry.pop('delivery', None)
                    targets.append({'session_id': owner['session_id'], 'project': subprojects.lock_project_name(owner, key),
                                    'key': key, 'reason': 'dead', 'dead_since': util.clock(owner.get('heartbeat')),
                                    'attempt': entry['attempts'], 'message': revive_text(owner)})
                    util.hook_log('revive.log', f'PLAN {key} {owner["session_id"]} attempt={entry["attempts"]}')
                data[key] = entry
            # a supervisor whose conversation was recycled and has not picked up its baton: its pick-up text, before the others
            plan_recycled(data, now, recycled, lines, targets)
            # any session (a supervisor in any phase, or a worker) whose turn a transient API error cut: named once
            # the API answers again; one message per session and run, after `dead` and before the others
            lock_owners = lock_owners_by_session()
            api_targets, api_handled = plan_apierr(data, now, api_cands, net, {o['session_id'] for _, o in dead},
                                                   lock_owners, lines)
            targets.extend(api_targets)
            # a live, idle supervisor whose turn was cut (usage limit, API error) and that nobody woke: the same
            # attempts and give-up as a death, one incident per heartbeat; only while the account has usage
            stalled_keys = set()
            if has_usage is True:
                stalled = stalled_supervisors(args.stalled_after, now)
                for key, owner, (reason, ts, detail) in stalled:
                    if owner['session_id'] in api_handled or key in recycled:
                        continue   # its API cut is handled above (named, or waiting for its next try or the network)
                    if reason == 'busy':
                        lines.append(f'BUSY {owner["session_id"]} {key}: working now, not woken')
                        continue
                    if reason == 'human':
                        # a question to the developer is pending: a message would answer it; the watchdog tells him
                        lines.append(f'HUMAN {owner["session_id"]} {key}: waits on the developer ({detail}), not woken')
                        continue
                    stalled_keys.add(key)
                    entry = data.get(key) or {}
                    if (entry.get('kind') != 'stalled' or entry.get('incident') != owner.get('heartbeat')
                            or entry.get('session') != owner['session_id']):
                        entry = {'session': owner['session_id'], 'kind': 'stalled', 'incident': owner.get('heartbeat'),
                                 'attempts': 0}
                    if entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
                        lines.append(f'GIVEUP-STALLED {owner["session_id"]} {key} attempts={entry["attempts"]}: the '
                                     'watchdog tells the developer')
                    elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
                        lines.append(f'WAIT-STALLED {owner["session_id"]} {key} last_attempt_min='
                                     f'{int((now - entry["planned_at"]) / 60)}')
                    else:
                        entry['attempts'] += 1
                        entry['planned_at'] = now
                        entry.pop('delivery', None)
                        targets.append({'session_id': owner['session_id'], 'project': subprojects.lock_project_name(owner, key),
                                        'key': key, 'reason': 'stalled', 'cause': reason,
                                        'quiet_since': util.clock(owner.get('heartbeat')), 'attempt': entry['attempts'],
                                        'message': stalled_text(owner, reason, ts, detail)})
                        util.hook_log('revive.log', f'PLAN-STALLED {key} {owner["session_id"]} cause={reason} '
                                               f'attempt={entry["attempts"]}')
                    data[key] = entry
                for key in [k for k in data if (data[k] or {}).get('kind') == 'stalled' and k not in stalled_keys]:
                    del data[key]  # attended again (or busy, on guard, released): the next cut is a new incident
            else:
                lines.append('HOLD-STALLED the account usage is unknown: no live supervisor with a cut turn is woken')
                stalled_keys = {k for k in data if (data[k] or {}).get('kind') == 'stalled'}  # kept as they are
            # a live supervisor whose lock is still paused for the usage limit although the account has usage again: the
            # same attempts and give-up, one incident per pause (`paused_at`, never the heartbeat, which a paused
            # supervisor that ticks keeps fresh, so the attempts would start anew every run)
            paused_keys = set()
            if has_usage is True:
                for key, owner, busy in paused_limit_supervisors():
                    if key in dead_keys or key in stalled_keys or key in recycled or owner['session_id'] in api_handled:
                        continue
                    paused_keys.add(key)
                    entry = data.get(key) or {}
                    same = entry.get('kind') == 'paused-limit' and entry.get('session') == owner['session_id']
                    incident = owner.get('paused_at') or (entry.get('incident') if same else None) or f'seen {util.now_iso()}'
                    if not same or entry.get('incident') != incident:
                        entry = {'session': owner['session_id'], 'kind': 'paused-limit', 'incident': incident, 'attempts': 0}
                    if busy:
                        lines.append(f'BUSY {owner["session_id"]} {key}: working now, not woken')
                    elif entry['attempts'] >= REVIVE_MAX_ATTEMPTS:
                        lines.append(f'GIVEUP-PAUSED {owner["session_id"]} {key} attempts={entry["attempts"]}: its watcher '
                                     '(USAGE) and the Stop hook keep telling it')
                    elif now - entry.get('planned_at', 0) < REVIVE_RETRY_S:
                        lines.append(f'WAIT-PAUSED {owner["session_id"]} {key} last_attempt_min='
                                     f'{int((now - entry["planned_at"]) / 60)}')
                    else:
                        entry['attempts'] += 1
                        entry['planned_at'] = now
                        entry.pop('delivery', None)
                        targets.append({'session_id': owner['session_id'], 'project': subprojects.lock_project_name(owner, key),
                                        'key': key, 'reason': 'paused-limit', 'cause': 'limit',
                                        'paused_since': util.clock(owner.get('paused_at') or owner.get('heartbeat')),
                                        'attempt': entry['attempts'], 'message': paused_limit_text(owner)})
                        util.hook_log('revive.log', f'PLAN-PAUSED {key} {owner["session_id"]} cause=limit '
                                               f'attempt={entry["attempts"]}')
                    data[key] = entry
                for key in [k for k in data if (data[k] or {}).get('kind') == 'paused-limit' and k not in paused_keys]:
                    del data[key]  # running again, paused for a third party or released: the next pause is a new incident
            else:
                lines.append('HOLD-PAUSED the account usage is unknown: no live supervisor paused for the limit is woken')
                paused_keys = {k for k in data if (data[k] or {}).get('kind') == 'paused-limit'}  # kept as they are
            # a live supervisor that leaves sessions of its project unattended (cloud sessions to check, finished
            # sessions, ...) for UNATTENDED_AFTER_S is woken the same way, with the same marker and gate (the plan
            # names it, fresh)
            live = live_hosts()
            pending = {k: (o, items) for k, o, items in unattended.unattended_supervisors(now)
                       if k not in dead_keys and k not in stalled_keys and k not in paused_keys and k not in recycled
                       and o.get('session_id') not in api_handled}  # one wake per supervisor: its F1 census sees them
            for key in [k for k in data if (data[k] or {}).get('kind') == 'unattended' and k not in pending]:
                del data[key]
            for key, (owner, items) in sorted(pending.items()):
                ids = sorted(i for i, _ in items)
                entry = data.get(key) or {}
                if (entry.get('kind') != 'unattended' or entry.get('session') != owner['session_id']
                        or set(ids) - set(entry.get('items') or [])):
                    entry = {'session': owner['session_id'], 'kind': 'unattended', 'attempts': 0}  # new items: anew
                entry['items'] = ids
                if (live.get(owner['session_id']) or {}).get('status') == 'busy':
                    lines.append(f'BUSY {owner["session_id"]} {key}: working now, not woken')
                elif now - entry.get('planned_at', 0) < (unattended.UNATTENDED_RETRY_S if entry['attempts'] < unattended.UNATTENDED_MAX_ATTEMPTS
                                                         else unattended.UNATTENDED_SLOW_RETRY_S):
                    # no silent give-up: after UNATTENDED_MAX_ATTEMPTS wakes an hour apart it keeps waking it every
                    # UNATTENDED_SLOW_RETRY_S, saying how many it has ignored
                    lines.append(f'WAIT-UNATTENDED {owner["session_id"]} {key} last_attempt_min='
                                 f'{int((now - entry["planned_at"]) / 60)} attempts={entry["attempts"]}')
                else:
                    entry['attempts'] += 1
                    entry['planned_at'] = now
                    entry.pop('delivery', None)
                    targets.append({'session_id': owner['session_id'], 'project': subprojects.lock_project_name(owner, key),
                                    'key': key, 'reason': 'unattended', 'items': len(ids),
                                    'attempt': entry['attempts'],
                                    'message': unattended.unattended_text(owner, items, entry['attempts'])})
                    util.hook_log('revive.log', f'PLAN-UNATTENDED {key} {owner["session_id"]} attempt={entry["attempts"]} '
                                           f'items={",".join(ids)[:300]}')
                data[key] = entry
            # every supervisor that has not reloaded the skill after a change, a paused project's too: a notice to reload
            # and nothing else. Only the keys no other reason named this run (that wake reads the skill on its own)
            skill_after = getattr(args, 'skill_after', None)
            plan_skill(data, now, skill_supervisors(None if skill_after is None else skill_after * 60, now),
                       dead_keys | stalled_keys | paused_keys | set(recycled) | set(pending) | {t['key'] for t in targets}, lines, targets)
            plan_report(data, now, live, set(api_handled), lines, targets)
            plan_project_resumes(data, now, targets, lines)
            # whatever reason named it, what he ordered to leave asleep is put back and asks nothing
            targets = drop_asleep(targets, data, before, lines)
            targets = drop_ended(targets, data, before, lines, {c['sid']: c['cwd'] for c in api_cands})
            # resume-approval (change resume-cost-approval, D7): what was planned asks first, before the caps, so that every
            # expensive wake reaches his batch in one pass; then the wakes he already approved are added (D6)
            targets = approval_gate(targets, data, before, lines)
            targets = plan_resume_questions(data, now, live, targets, lines)   # after it: the batches of this pass count
            plan_approved(data, now, targets, lines)
            recovering = recovery.busy() if recovery else ()
            for target in [t for t in targets if t['session_id'] in recovering]:
                targets.remove(target)
                memory_gate._restore(target, data, before, lines, 'an open attempt of recovery: only its message goes')
            data.update((key, entry) for key, entry in before.items()   # what an attempt wrote stays as it was
                        if (entry or {}).get('kind') == 'recover' and entry.get('session') in recovering)
            targets = drop_asleep(targets, data, before, lines)
            targets = approved_first(targets, before)   # the caps below cut from the end
            targets = memory_gate.trim(targets, data, before, lines, memory_held[1])   # at most revive_max_per_pass, the rest kept
            switch_cap, switch_note = account_switch_admission_cap(now)
            if switch_note:
                lines.append(switch_note)
            if switch_cap is not None and len(targets) > switch_cap:
                for target in targets[switch_cap:]:
                    memory_gate._restore(target, data, before, lines, 'account-switch quota admission')
                targets = targets[:switch_cap]
            # last, the cold-wake budget of the machine (heavy-job wake-admit), after the memory gate and the caps: a target
            # it does not grant is put back exactly like a trimmed one, so a deferral never spends an attempt
            # only a cold start spends the budget: a notice to a session that has a process asks for nothing
            cold = set(cold_wake.cold_only([t['session_id'] for t in targets]))
            granted = None if util.looking() else wake_budget.admit(
                'revive', [t['session_id'] for t in targets if t['session_id'] in cold])
            if granted is not None:
                for target in [t for t in targets if granted.get(t['session_id'])]:
                    memory_gate._restore(target, data, before, lines,
                                         f'wake budget: {wake_budget.reason_text(granted[target["session_id"]])}')
                targets = [t for t in targets if not granted.get(t['session_id'])]
            episode = providers.fallback_of()
            for t in targets:   # one plan, one text: the message gate lets through only this text, and only once
                entry = data.get(t['key'])
                if isinstance(entry, dict):
                    entry['message_sha'] = message_sha(t['message'])
                    entry.pop('sent_at', None)
                    # the episode the plan was made in (its number and its start) and the CLI ids of its target: the
                    # reserve-mode gate lets the send and the wake-up through only in that episode and only for that
                    # target, so a plan outlives neither its episode nor its recipient
                    if episode:
                        entry['episode'] = episode.get('episode', 0)
                        entry['since'] = episode.get('since')
                    else:
                        entry.pop('episode', None)
                        entry.pop('since', None)
                    clis = cli_ids(t.get('session_id'))
                    if clis:
                        entry['clis'] = clis
                        entry.setdefault('cli', clis[0])
            for t in targets:   # only now is a report attempt spent: a wake any hold above took back cost nothing
                if t['reason'] == 'report' and not util.looking():
                    reports.count_attempt(t['lock_key'], t['slot'], reports.clock())
            revive_save(data)
    recover = recovery.task_field(lines) if recovery and not util.looking() else []   # outside the plan lock it takes
    if args.json:
        print(json.dumps({'targets': targets, 'notes': lines, 'account_switch': switch,
                          **({'recover': recover} if recover else {})}, ensure_ascii=False, indent=1))
        return 0
    for t in targets:
        if t.get('reason') == 'apierr':
            print(f'APIERR {t["session_id"]} {t["project"]} role={t["role"]} error={t["error"]} cut_at={t["cut_at"]} '
                  f'attempt={t["attempt"]}/{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'stalled':
            print(f'STALLED {t["session_id"]} {t["key"]} cause={t["cause"]} quiet_since={t["quiet_since"]} '
                  f'attempt={t["attempt"]}/{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'paused-limit':
            print(f'PAUSED {t["session_id"]} {t["key"]} cause={t["cause"]} paused_since={t["paused_since"]} '
                  f'attempt={t["attempt"]}/{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'skill':
            print(f'SKILL {t["session_id"]} {t["key"]} {"paused" if t["paused"] else "active"} '
                  f'changed_at={t["changed_at"]} attempt={t["attempt"]}/{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'recycled' and t.get('expired'):
            print(f'RECYCLE-EXPIRED {t["session_id"]} {t["key"]} applied_at={t["applied_at"]} attempt={t["attempt"]}/'
                  f'{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'recycled':
            print(f'RECYCLED {t["session_id"]} {t["key"]} cleared_at={t["cleared_at"]} attempt={t["attempt"]}/'
                  f'{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'report':
            print(f'REPORT {t["session_id"]} {t["lock_key"]} {t["slot"]} attempt={t["attempt"]}/'
                  f'{settings.REPORTS["max_attempts"]}')
            continue
        if t.get('reason') == 'resume-question':
            print(f'QUESTION {t["session_id"]} batches={",".join(t["batches"])} attempt={t["attempt"]}/'
                  f'{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'project-resume':
            print(f'PROJECT-RESUME {t["session_id"]} {t["key"]} attempt={t["attempt"]}/{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'approved':
            print(f'APPROVED {t["session_id"]} {t["key"]} batch={t.get("batch")} attempt={t["attempt"]}/'
                  f'{REVIVE_MAX_ATTEMPTS}')
            continue
        if t.get('reason') == 'unattended':
            print(f'UNATTENDED {t["session_id"]} {t["key"]} items={t["items"]} attempt={t["attempt"]}')
            continue
        print(f'REVIVE {t["session_id"]} {t["key"]} dead_since={t["dead_since"]} attempt={t["attempt"]}/'
              f'{REVIVE_MAX_ATTEMPTS}')
    for one in recover:
        print(f'RECOVER {json.dumps(one, ensure_ascii=False)}')
    print('\n'.join(lines))
    if not targets and not recover:
        print('NONE nothing to revive')
    return 0
