"""The watchdog: stale or dead supervisors, alerts and nudges."""
import glob
import os
import sys
import time
import traceback
from datetime import datetime

from . import (
    asleep, census, cloud, lock as lock_mod, memory_gate, providers, reports, revival, settings, subprojects, titles, transcripts,
    util,
)


def release_every():
    """How often the memory cap lets one supervisor through, in words for a notice: a time window, or each pass."""
    window = memory_gate.release_window_min()
    return f'cada {window:g} min' if window > 0 else 'por pasada'


def stale_reason(rec, now, window):
    """Why an alive owner with an old heartbeat is quiet: (reason, event epoch or None, detail) or None when busy.

    rec is its CLI record (None when unknown). busy: a transcript was touched within `window` s. api/limit: the
    newest record is an API error. human: a human-bound tool call nobody answered. idle: none of those.
    """
    main, subs = transcripts.session_files(rec.get('sessionId'), rec.get('cwd')) if rec else (None, [])
    if not main:
        return 'unknown', None, ''
    if any(now - util.file_mtime(path) <= window for path in [main, *subs]):
        return None
    recs = transcripts.conv_records(main)
    if recs and recs[-1]['type'] == 'assistant' and recs[-1].get('isApiErrorMessage'):
        text = next((it.get('text') for it in transcripts.content_items(recs[-1]) if it.get('type') == 'text'), '')
        return ('limit' if recs[-1].get('error') == 'rate_limit' else 'api'), recs[-1]['_ts'], str(text or '').strip()[:100]
    hit = transcripts.waiting_on_human(recs, now)
    if hit:
        return 'human', now - hit[1], hit[0]
    return 'idle', None, ''


PUSHED_TAIL = 'Ya la he empujado yo: no tienes que hacer nada.'


def stale_text(reason, title, hh, detail, pushed=False):
    """Desktop notification text for a STALE incident. `pushed`: the nudge of this run already woke the session, so the
    text says nothing needs doing instead of asking the developer to open it and type «reanuda»."""
    if pushed:
        what = {'api': f'se paró a las {hh} por un error de conexión con la API («{detail}»).',
                'limit': f'se paró a las {hh} al agotar el límite de uso («{detail}»).',
                'human': f'esperaba una respuesta tuya ({detail}) desde las {hh}.',
                'idle': f'estaba quieta desde las {hh}: terminó un turno sin dejar armado su vigilante.'
                }.get(reason, f'no daba señales desde las {hh}.')
        return f'La sesión «{title}» {what} {PUSHED_TAIL}'
    if reason == 'api':
        return (f'La sesión «{title}» se paró a las {hh} por un error de conexión con la API («{detail}»). '
                f'Ábrela y escribe «reanuda».')
    if reason == 'limit':
        return (f'La sesión «{title}» se paró a las {hh} al agotar el límite de uso («{detail}»). '
                f'Cuando se renueve o cambies de cuenta, ábrela y escribe «reanuda».')
    if reason == 'human':
        return f'La sesión «{title}» espera una respuesta tuya ({detail}) desde las {hh}. Ábrela y contéstala.'
    if reason == 'idle':
        return (f'La sesión «{title}» está quieta desde las {hh}: terminó un turno sin dejar armado su vigilante. '
                f'Ábrela y escribe «reanuda».')
    return (f'La sesión «{title}» no da señales desde las {hh} y no encuentro su transcripción. '
            f'Ábrela: si está parada, escribe «reanuda».')


def alert_due(owner, kind, reason, realert_after):
    """True when this incident needs a notification: once per stop, never a reminder by default.

    A stop lasts until the owner is healthy or busy again (the alert fields are then cleared). Within it, only a
    new STALE reason (its transcript has a newer event) notifies again; STALE <-> DEAD is the same stop, and time
    alone re-alerts only with --realert-after > 0.
    """
    if not kind:
        return False
    if not owner.get('alerted_at'):
        return True
    if kind == 'STALE' and owner.get('alert_kind') == 'STALE' and owner.get('alert_reason') != reason:
        return True
    return realert_after > 0 and util.age_seconds(owner.get('alerted_at')) > realert_after


def warn_no_mailbox(flagged, every):
    """Desktop alert for each lock in `flagged` (key, owner) that has none within the hour; clears the mark of the rest.

    The mark is `nomailbox_alerted_at` in the lock, the only field this touches (re-read under the flock)."""
    flagged_keys = {key for key, _ in flagged}
    for key, owner in every:
        mark = owner.get('nomailbox_alerted_at')
        if key in flagged_keys:
            if mark and util.age_seconds(mark) <= lock_mod.NO_MAILBOX_ALERT_EVERY_S:
                continue
            title, project = owner.get('title') or owner.get('session_id'), owner.get('project') or key
            text = (f'La supervisión «{title}» lleva en marcha sin sesión de preguntas: al acabar no tendrá dónde '
                    f'presentarte la tanda final. Que abra «{settings.questions_title(project, subprojects.lock_label(owner))}» y la registre '
                    f'con `supervisor-lock beat --mailbox`.')
            if not providers.notify(f'Supervisión sin sesión de preguntas: {subprojects.lock_project_name(owner, key)}', text):
                continue
            new_mark = util.now_iso()
        elif mark:
            new_mark = None  # it has its mailbox now (or stopped running): the next gap alerts at once
        else:
            continue
        with lock_mod.Store() as locked:
            current = locked.read(key)
            if current is None or current.get('session_id') != owner.get('session_id'):
                continue
            if new_mark:
                current['nomailbox_alerted_at'] = new_mark
            else:
                current.pop('nomailbox_alerted_at', None)
            locked.write(key, current)


def warn_unseen_reports(unseen):
    """The last rung of the reports ladder: one desktop notice per report turn for the whole machine (`report-notice.json`),
    naming every project whose report of that turn he has not seen and those without a reports session. A notice is
    not a delivery: the slots stay unpublished (`notified_at` in each). Never raises."""
    try:
        if not unseen:
            return
        turn = max(slot for _, slot, _ in unseen)
        if reports.noticed_turn() == turn:
            return
        items = [(owner, slot, why) for owner, slot, why in unseen if slot == turn]
        title, text = reports.turn_notice(turn, items)
        if providers.notify(title, text):
            now = reports.clock()
            reports.record_noticed(turn, now)
            for owner, slot, _ in items:
                reports.mark_notified(owner['key'], slot, now)
    except Exception:
        reports.log_error('warn_unseen_reports\n' + traceback.format_exc())


def cmd_watchdog(args, pushed=frozenset()):
    """Report supervisor locks whose owner is gone (DEAD) or silent (STALE, with the reason); --notify tells the developer once.

    `pushed`: CLI session ids the nudge of this very run woke; a STALE alert for one of them says nothing needs doing."""
    live = {}
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if census.pid_alive(rec.get('pid')) and rec.get('hostSessionId'):
            live[rec['hostSessionId']] = rec
    incidents, no_mailbox, unseen = [], [], []
    store = lock_mod.Store()  # reads need no lock: writes are atomic replaces
    now = time.time()
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        key = os.path.basename(path)[:-5]
        owner = store.read(key)
        if not owner:
            continue
        owner.setdefault('key', key)
        use_cloud = os.environ.get('SUPERVISOR_WATCHDOG_CLOUD', '1') != '0'
        reports.ensure_for(owner, cloud_enabled=use_cloud)   # its own pause and standby checks; silent, never raises, never changes this output
        if (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))) or asleep.lock(owner):
            continue  # a project the developer paused, or a supervision he left asleep, is quiet on purpose: no alert, no incident
        from . import mission_watch    # lazily: it imports the readers of the census
        if mission_watch.at_rest(owner.get('session_id'), owner=owner):
            continue  # its mission is over (H17)
        if use_cloud and owner.get('checkout'):
            cloud.refresh_cloud_snapshot(owner)  # the Stop hook's cloud block reads it
        beat_age = util.age_seconds(owner.get('heartbeat'))
        alive = owner.get('session_id') in live
        limit = args.stale_after * (2 if owner.get('state') == 'paused' else 1)
        kind = 'DEAD' if not alive and beat_age > args.dead_after else 'STALE' if alive and beat_age > limit else None
        reason = ts = None
        detail = ''
        if kind == 'STALE':
            found = stale_reason(live[owner['session_id']], now, args.stale_after)
            if found is None:
                kind = None  # a long turn: it only beats while its wait runs
            else:
                reason, ts, detail = found
        if kind:
            print(f'{kind} {key} {owner.get("title") or "-"} since {owner.get("heartbeat")}'
                  + (f' reason={reason}' if reason else ''))
        elif (alive and lock_mod.lacks_mailbox(owner) and owner.get('started')
              and util.age_seconds(owner.get('started')) > lock_mod.NO_MAILBOX_GRACE_S):  # no `started`: age unknown, no warning
            # a healthy supervisor with no questions session has nowhere to present the final batch
            print(f'NOMAILBOX {key} {owner.get("title") or "-"} since {owner.get("started")}')
            no_mailbox.append((key, owner))
        if lock_mod.lacks_reports(owner):
            adopted = reports.adopt_one(owner)   # the most recent session with the reports title: registered, no open
            for line in reports.adoption_lines(key, adopted):
                print(line)
            if not adopted and owner.get('started'):
                print(f'NOREPORTS {key} {owner.get("title") or "-"} since {owner.get("started")}')
        for slot, why in reports.unseen_slots(owner, reports.clock()):
            print(f'REPORTUNSEEN {key} {slot}')
            unseen.append((owner, slot, why))
        incidents.append((key, owner, kind, reason, ts, detail, (live.get(owner.get('session_id')) or {}).get('sessionId') in pushed))
    if not args.notify:
        return 0
    warn_no_mailbox(no_mailbox, [(k, o) for k, o, *_ in incidents])
    warn_unseen_reports(unseen)
    by_switch = switch_supervisors() if any(kind for _, _, kind, *_ in incidents) else set()
    for key, owner, kind, reason, ts, detail, was_pushed in incidents:
        if kind and owner.get('session_id') in by_switch:
            continue  # an account switch stopped it: `switch_lines` tells it, with the reason, once
        stamp = datetime.fromtimestamp(ts).strftime('%H:%M') if ts else util.clock(owner.get('heartbeat'))
        title, project = owner.get('title') or owner.get('session_id'), subprojects.lock_project_name(owner, key)
        delivered = False
        if kind == 'DEAD' and util.age_seconds(owner.get('heartbeat')) < revival.DEAD_ALERT_GRACE_S \
                and not revival.revive_exhausted(key, owner):
            continue  # the scheduled revive task wakes it; the developer hears of it only if that fails
        if alert_due(owner, kind, reason, args.realert_after):
            held = memory_gate.held_state() if kind == 'DEAD' and not revival.revive_exhausted(key, owner) else None
            if getattr(args, 'recovery', None) and owner.get('session_id') in args.recovery.busy():
                text = (f'La sesión «{title}» está colgada desde las {stamp} y se está recuperando. No hace falta '
                        'escribir en ella.')
            elif held is not None and held['verdict'] == 'UNKNOWN':   # the memory cannot be read: not "nothing to do"
                since = datetime.fromtimestamp(held['unknown_since']).strftime('%H:%M') if held['unknown_since'] else stamp
                text = (f'La sesión «{title}» no tiene proceso desde las {stamp}. No se pudo leer la memoria del equipo '
                        f'desde las {since} (`heavy-job memory` no contesta) y la reanimación lleva {int(held["minutes"])} '
                        f'min retenida; pasado el tope despierta una sesión {release_every()} aunque no se lea. Si la '
                        'lectura sigue fallando, hay que mirar `heavy-job memory`.')
            elif held is not None:   # the reviver is waiting for memory, not failing: say so and ask for nothing
                text = (f'La sesión «{title}» no tiene proceso desde las {stamp}. La reanimación lleva {int(held["minutes"])} min '
                        'retenida porque la memoria del equipo no está libre; se despertará sola en cuanto lo esté. '
                        'No hace falta hacer nada.')
            elif kind == 'DEAD' and revival.app_death_note():
                # the app itself closed for lack of memory a moment ago: say that instead of asking whether it is open
                death = revival.app_death.recent_oomd()
                back = bool(death and death.get('back_at'))
                text = (f'La sesión «{title}» no tiene proceso desde las {stamp} y la tarea programada de reanimación no la '
                        f'ha podido despertar.{revival.app_death_note()} '
                        + ('Escribe «reanuda» en la sesión.' if back else 'Si no se abre sola, ábrela y escribe «reanuda».'))
            else:
                text = (f'La sesión «{title}» no tiene proceso desde las {stamp} y la tarea programada de reanimación no la '
                        f'ha podido despertar (¿está abierta la app?). Ábrela y escribe «reanuda».' if kind == 'DEAD'
                        else stale_text(reason, title, stamp, detail, pushed=was_pushed))
            delivered = providers.notify(f'Supervisión parada: {project}', text)
        if not delivered and not (kind is None and ('alerted_at' in owner or 'alert_kind' in owner)):
            continue
        with lock_mod.Store() as locked:  # re-read under flock: only the alert fields are ever touched
            current = locked.read(key)
            if current is None or current.get('session_id') != owner.get('session_id'):
                continue
            current.pop('alert_reason', None)
            if delivered:
                current.update(alerted_at=util.now_iso(), alert_kind=kind)
                if reason:
                    current['alert_reason'] = reason
            else:
                current.pop('alerted_at', None)
                current.pop('alert_kind', None)
            locked.write(key, current)
    return 0


def nudge_stuck():
    """Wake stopped desktop sessions through `session-nudge stuck --send` ($SUPERVISOR_NUDGE overrides the command).

    Covers every live app session, not only lock owners: a question nobody answered for 15 min, a turn killed by a
    usage limit whose reset has passed. session-nudge keeps its own once-per-2-h state and the 6-per-run cap.
    Returns its exit code; a missing or failing command only prints a line (the watchdog must never fail on it).
    """
    code, lines, _ = providers.run_nudge()
    print('\n'.join(lines)) if lines else None
    return code


def record_plan_reading():
    """One calibration reading of the current account (change resume-cost-approval, D3), at every tick: what the
    percent-of-window estimates are derived from. Nothing when the piece is off, when the account cannot be told
    (no account-switch, an org-mismatch, no answer), or when the state cannot be written: a reading never fails the
    watchdog."""
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import resume_calibration
        resume_calibration.record_reading()
    except Exception:
        pass


def resume_batch_lines():
    """The `RESUME-WAKE` lines of the approval batches (change resume-cost-approval, D5): at every tick the pending
    approvals are brought into the ask-queue of their project and a batch whose questions session still has to be
    woken is named, with the text to send. Nothing when the piece is off or the library is absent; never raises."""
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import resume_batch
        return resume_batch.tick_lines()
    except Exception:
        return []


def switch_supervisors():
    """The session ids of the supervisors whose stop account-switch tells itself (its told_by_switch()). Empty on any error."""
    try:
        fn = getattr(providers.account_switch_module(), 'told_by_switch', None)
        return set(fn()) if callable(fn) else set()
    except Exception:
        return set()


def switch_lines():
    """The `SWITCH-STOPPED` lines of the supervisors an account switch left stopped (account-switch's supervisors_notice(),
    which tells the owner once). Nothing without account-switch or on any error: advisory, like the rest."""
    try:
        fn = getattr(providers.account_switch_module(), 'supervisors_notice', None)
        return list(fn()) if callable(fn) else []
    except Exception:
        return []


def cmd_watchdog_with_nudge(args):
    if providers.machine_standby():
        # a standby machine only reports: no wake-up, no desktop notice, no rename of the remote copies
        args.nudge = args.notify = False
        import machine_role   # providers.machine_standby() found it
        machine_role.notice('STANDBY this machine is on standby: the watchdog only reports, it wakes, notifies and '
                            'renames nothing', os.path.join(util.home(), 'standby-watchdog.stamp'))
        return cmd_watchdog(args)
    # nudge first, so the alert of an incident can say the session was already pushed; its lines still print after
    # the watchdog's own
    woken, lines = frozenset(), []
    # in an episode the nudger itself holds every project but those that stay on the plan, so it still runs when any is listed
    if args.nudge and (not providers.fallback_of() or providers.plan_projects_listed()):
        _, lines, woken = providers.run_nudge()
    code = cmd_watchdog(args, frozenset(woken))
    if lines:
        print('\n'.join(lines))
    record_plan_reading()   # after its own output: a reading never changes the watchdog's contract
    batch_lines = resume_batch_lines()
    if batch_lines:
        print('\n'.join(batch_lines))
    stopped = switch_lines() if args.notify else []
    if stopped:
        print('\n'.join(stopped))
    recovery = getattr(args, 'recovery', None)
    for line in recovery.timer_pass() if recovery and args.notify else []:
        print(line)
    try:
        titles.watchdog_sync()   # `titles --fix`: it never changes the watchdog's output contract or exit code
    except Exception as err:
        print(f'TITLES-FAILED {str(err)[:200] or type(err).__name__}')
    return code
