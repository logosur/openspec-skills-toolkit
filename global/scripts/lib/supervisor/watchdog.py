"""The watchdog: stale or dead supervisors, alerts and nudges."""
import glob
import os
import sys
import time
import traceback
from datetime import datetime

from . import (
    asleep, askdue, census, cloud, lock as lock_mod, memory_gate, providers, reports, revival, settings, subprojects, titles, transcripts,
    util,
)
import standing_orders   # scripts/lib: settings puts it on the path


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


HAND_AFTER_S = 3600     # a stop that the automatic wake-ups did not end in this time needs a person
LIMIT_HAND_AFTER_S = 6 * 3600   # one of a usage limit ends with its window, of five hours
TURN_TAIL_S = 60        # the app still writes in the transcript for a moment after the hook that ends a turn


def stopped_key(key):
    return f'supervision:stopped:{key}'


def no_questions_key(key):
    return f'supervision:no-questions:{key}'


def _check(kind, key):
    return ['~/.claude/scripts/supervisor-lock', 'watchdog', '--still', f'{kind}:{key}']


def quiet_on_purpose(owner):
    """A project the developer paused, a supervision he left asleep, or one whose mission is over (H17): no alert, no incident."""
    from . import mission_watch    # lazily: it imports the readers of the census
    return bool(providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))
                or asleep.lock(owner) or mission_watch.at_rest(owner.get('session_id'), owner=owner))


def still(what):
    """Whether what was notified of a lock holds now: the notice center asks before it shows it. A stop is over with any sign
    of life after the alert (a beat, or a turn that did not end in an API error)."""
    kind, _, key = what.partition(':')
    owner = lock_mod.Store().read(key)
    if not owner or quiet_on_purpose({'key': key, **owner}):
        return False
    rec = next((r for r in live_records() if r.get('hostSessionId') == owner.get('session_id')), None)
    if kind == 'no-questions':
        return bool(rec) and lock_mod.lacks_mailbox(owner)
    alerted = util.parse_ts(owner.get('alerted_at'))
    if not alerted or (util.parse_ts(owner.get('heartbeat')) or 0) > alerted:
        return False
    main = transcripts.session_files(rec.get('sessionId'), rec.get('cwd'))[0] if rec else None
    tail = TURN_TAIL_S if owner.get('alert_turn_end') else 0     # a stop that the watchdog found had been quiet for long
    return not main or util.file_mtime(main) <= alerted + tail or (stale_reason(rec, time.time(), -1) or ('',))[0] in ('api', 'limit')


def live_records():
    return [rec for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json'))
            if census.pid_alive(rec.get('pid')) and rec.get('hostSessionId')]


def mark_alerted(key, owner, **fields):
    """Write only these alert fields of a lock, if it is still of the same session (None: take it out)."""
    with lock_mod.Store() as locked:
        current = locked.read(key)
        if current is None or current.get('session_id') != owner.get('session_id'):
            return
        for name, value in fields.items():
            if value is None:
                current.pop(name, None)
            else:
                current[name] = value
        locked.write(key, current)


def forget_alert(key, owner):
    """The stop that was told is over, and so is its notice."""
    if 'alerted_at' in owner or 'alert_kind' in owner:
        providers.notice_over(stopped_key(key))
        mark_alerted(key, owner, alerted_at=None, alert_kind=None, alert_reason=None, alert_needs=None, alert_turn_end=None)


def tell_unwatched(owner, local):
    """A supervisor ended its turn twice without a watcher. It only goes in the list: the watchdog takes it away when the
    session is alive again, and asks for a person if nothing wakes it."""
    key = owner.get('key')
    if providers.notify(f'Supervisión sin vigilante: {owner.get("project")}',
                        f'La sesión «{owner.get("title") or local}» ha terminado el turno sin vigilante armado y no se la ha '
                        f'vuelto a bloquear. Ábrela y escribe «reanuda».', stopped_key(key), state='no-watcher',
                        severity='low', until_resolved=True, check=_check('stopped', key), project=owner.get('checkout') or ''):
        mark_alerted(key, owner, alerted_at=util.now_iso(), alert_kind='STALE', alert_reason='idle', alert_needs=False,
                     alert_turn_end=True)


def what_was_tried(kind, reason, age, pushed, held):
    """Why only a person can go on with this stop, or '' while something else may still wake it."""
    if kind == 'DEAD':
        return '' if held is not None else 'the scheduled revive task could not wake it'
    if reason == 'human' and not pushed:
        return 'it waits for an answer of the developer, and no automatic wake-up gives it'
    if pushed or age < (LIMIT_HAND_AFTER_S if reason == 'limit' else HAND_AFTER_S):
        return ''
    return 'the automatic wake-ups did not end the stop'


def alert_due(owner, kind, reason, realert_after, tried=''):
    """True when this incident needs a notification: once per stop, never a reminder by default, and once more if it is no
    longer something that solves itself (`tried`).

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
    if tried and not owner.get('alert_needs'):     # one alerted before there was a list does not say it, and is not in it
        return True
    return realert_after > 0 and util.age_seconds(owner.get('alerted_at')) > realert_after


def warn_no_mailbox(flagged, every):
    """A notice for each lock in `flagged` (key, owner) that has none within the hour; clears the mark of the rest. It only goes
    in the list: the supervisor opens that session, and until then its questions wait in `ask-queue`.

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
            if not providers.notify(f'Supervisión sin sesión de preguntas: {subprojects.lock_project_name(owner, key)}', text,
                                    no_questions_key(key), severity='low', until_resolved=True, check=_check('no-questions', key),
                                    project=owner.get('checkout') or ''):
                continue
            new_mark = util.now_iso()
        elif mark:
            new_mark = None  # it has its mailbox now (or stopped running): the next gap alerts at once
            providers.notice_over(no_questions_key(key))
        else:
            continue
        mark_alerted(key, owner, nomailbox_alerted_at=new_mark)


def warn_unseen_reports(unseen):
    """The last rung of the reports ladder: one desktop notice per report turn for the whole machine (`report-notice.json`),
    naming every project whose report of that turn he has not seen and those without a reports session. A notice is
    not a delivery: the slots stay unpublished (`notified_at` in each). Never raises."""
    try:
        if not unseen:
            if reports.noticed_turn():
                providers.notice_over('supervision:reports')
            return
        turn = max(slot for _, slot, _ in unseen)
        if reports.noticed_turn() == turn:
            return
        items = [(owner, slot, why) for owner, slot, why in unseen if slot == turn]
        title, text = reports.turn_notice(turn, items)
        if providers.notify(title, text, 'supervision:reports', state=str(turn), until_resolved=True):
            now = reports.clock()
            reports.record_noticed(turn, now)
            for owner, slot, _ in items:
                reports.mark_notified(owner['key'], slot, now)
    except Exception:
        reports.log_error('warn_unseen_reports\n' + traceback.format_exc())


def cmd_watchdog(args, pushed=frozenset()):
    """Report supervisor locks whose owner is gone (DEAD) or silent (STALE, with the reason); --notify tells the developer once.

    `pushed`: CLI session ids the nudge of this very run woke; a STALE alert for one of them says nothing needs doing."""
    live = {rec['hostSessionId']: rec for rec in live_records()}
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
        if quiet_on_purpose(owner):
            if args.notify:     # its notice is over: if the supervision is still stopped afterwards, that is a new incident
                forget_alert(key, owner)
            continue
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
        held = memory_gate.held_state() if kind == 'DEAD' and not revival.revive_exhausted(key, owner) else None
        recovering = bool(getattr(args, 'recovery', None) and owner.get('session_id') in args.recovery.busy())
        tried = what_was_tried(kind, reason, now - ts if ts else util.age_seconds(owner.get('heartbeat')), was_pushed, held) \
            if kind and not recovering else ''
        if alert_due(owner, kind, reason, args.realert_after, tried):
            if recovering:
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
            # while something may still wake it there is nothing for him to do: it only goes in the list
            delivered = providers.notify(f'Supervisión parada: {project}', text, stopped_key(key), state=reason or kind,
                                         needs=f'hand:{tried}' if tried else '', severity='high' if tried else 'low',
                                         until_resolved=True, check=_check('stopped', key), project=owner.get('checkout') or '')
        if delivered:
            mark_alerted(key, owner, alerted_at=util.now_iso(), alert_kind=kind, alert_reason=reason or None,
                         alert_needs=bool(tried), alert_turn_end=None)
        elif kind is None and owner.get('alert_reason') == 'idle' and still(f'stopped:{key}'):
            pass    # its last beat is recent, but it ended the turn without a watcher and nothing has moved since
        elif kind is None:
            forget_alert(key, owner)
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


def tell_undecided():
    """One desktop notice to the owner about long background work that nobody decided (`bounded/owner.py`). Never raises."""
    try:
        from .bounded import owner
        owner.tell()
    except (Exception, SystemExit):
        util.hook_log('hook-errors.log', 'bounded-owner\n' + traceback.format_exc().rstrip())


def cmd_watchdog_with_nudge(args):
    if getattr(args, 'still', None):
        return 0 if still(args.still) else 1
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
    for line in askdue.each(resume_batch_lines, standing_orders.daily):
        print(line)
    if args.notify:
        tell_undecided()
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
