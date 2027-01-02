"""The watcher: waits for an event of the supervised sessions."""
from datetime import datetime
import glob
import json
import os
import re
import sys
import time
import traceback

from . import (
    accounting, actions, askdue, backlog, census, closable, cloud, event_delivery, human_turns, interrupted,
    lint, lock as lock_mod, machine_queue, mission_watch, projects, providers, order_rows, questions_wake,
    rc, recycle, reports, resume_admit, revival, root_effects, subprojects, transcripts, settings, unshown, util, verdicts, wake_budget, wakes,
)
import standing_orders   # scripts/lib: settings puts it on the path


def registry_big_line(project, owner_id, limit):
    """REGISTRY_BIG line when `owner_id` holds the lock and its registry file is over `limit` bytes, else None.

    The lock's `registry` is a file, or a directory: then the newest SUPERVISOR-*.md (HISTORIAL-*.md are logs).
    """
    lock = lock_mod.Store().read(project['key'])
    registry = os.path.expanduser((lock or {}).get('registry') or '')
    if lock is None or lock.get('session_id') != owner_id or not registry:
        return None
    if os.path.isdir(registry):
        files = glob.glob(os.path.join(glob.escape(registry), 'SUPERVISOR-*.md'))
        registry = max(files, key=util.file_mtime, default='')
    name = os.path.basename(registry)
    try:
        size = os.stat(registry).st_size
    except OSError:
        return None
    if not name or name.startswith('HISTORIAL-') or size <= limit:
        return None
    stamp = name[len('SUPERVISOR-'):] if name.startswith('SUPERVISOR-') else name
    return (f'REGISTRY_BIG {registry} {size} (move closed history to HISTORIAL-{stamp} next to it; '
            f'keep only the state sections)')


PRINTED = []   # the stdout lines of the current wait, in order: what the wake journal records


def emit(line):
    """Print one line of the watcher's stdout and remember it for the journal."""
    print(line)
    PRINTED.append(line)


def journal_wake(args, started):
    """Append this wake to the journal of the project's lock. Never changes how wait ends."""
    try:
        wakes.record(projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.owner)['key'],
                     args.owner, started, time.time(), PRINTED)
    except Exception:
        util.hook_log('wait-errors.log', traceback.format_exc().rstrip())


def cmd_wait(args):
    """Wait (see wait_events); with --owner, an oversized registry adds one advisory line at the end, and the wake
    (what was printed) is appended to the journal before the watcher exits."""
    started = time.time()
    PRINTED.clear()
    finished = False
    try:
        code = wait_events(args)
        finished = True
        if args.owner:
            try:
                line = registry_big_line(projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.owner),
                                         args.owner, args.registry_max)
            except Exception:
                line = None  # advisory only: never changes how wait ends
            if line:
                emit(line)
        return code
    finally:
        census.end_pass()
        cloud.drop_round()
        if args.owner and (finished or PRINTED):
            journal_wake(args, started)


def usage_back_line(project, owner_id):
    """USAGE line when `owner_id` holds the project lock, paused for the usage limit (not for a third party), and the
    account has usage now; else None. The lock is read first: the usage answer may need the network (cached)."""
    lock = lock_mod.Store().read(project['key'])
    if lock is None or lock.get('session_id') != owner_id or not lock_mod.paused_for_limit(lock):
        return None
    if providers.account_has_usage() is not True:
        return None
    return (f'USAGE {project["key"]} (la cuenta tiene uso ahora y tu cerrojo sigue en pausa por el límite de uso: '
            f'mira get_usage, supervisor-lock beat --session {owner_id} --state running y sigue el ciclo desde F1; si lo '
            f'único que queda espera a un tercero, --state paused --third-party "<qué espera y de quién>")')


def hold_while_paused(project, interval):
    """While the developer keeps the project paused (optional `project-pause`), the watcher neither times out nor
    reports: it holds, so nothing wakes the supervisor. When the pause ends it prints RESUMED and returns True."""
    marker = providers.pause_of(project['checkout'])
    if not marker:
        return False
    while providers.pause_of(project['checkout']):
        time.sleep(max(5.0, float(interval or 30)))
    emit(f'RESUMED {project["key"]} (pausa levantada; estaba en pausa desde {marker.get("paused_at")})')
    return True


def fallback_watch_path(key):
    return os.path.join(util.home(), 'fallback', f'{key}.json')


def fallback_root():
    return os.environ.get('FALLBACK_MODE_HOME') or os.path.expanduser('~/.claude/state/fallback-mode')


def project_runs(project):
    """The reserve runs of the project's scope: (run id, metadata, result). Only `run.json` and `result.json` are
    read: never a brief and never a log. A lock reports only the runs of its own scope (D3 of supervisor-subprojects)."""
    root = fallback_root()
    try:
        names = sorted(os.listdir(os.path.join(root, 'runs')))
    except OSError:
        names = []
    checkout = os.path.realpath(project['checkout'])
    own_run = subprojects.worktree_scope_fn(project)
    for run_id in names:
        meta = util.read_json(os.path.join(root, 'runs', run_id, 'run.json'), {})
        if not isinstance(meta, dict) or not meta.get('project') \
                or os.path.realpath(str(meta['project'])) != checkout:
            continue
        if 'subproject' in project and not own_run(meta.get('cwd'), meta.get('branch')):
            continue
        result = util.read_json(os.path.join(root, 'runs', run_id, 'result.json'), {})
        yield run_id, meta, result if isinstance(result, dict) else {}


def fallback_end_details(project, episode):
    """Run outcomes and held sessions for FALLBACK_END, read from the fallback module's private state.

    The prompt gate writes one JSON object per line to held-<episode>.jsonl. Run metadata stays authoritative for the
    pending state; a finished run's outcome comes from result.json when available.
    """
    root = fallback_root()
    runs = []
    for run_id, meta, result in project_runs(project):
        status = meta.get('status')
        if status != 'pending' and status not in ('done', 'failed', 'blocked', 'stopped', 'cancelled'):
            continue
        runs.append(f'{run_id}:{result.get("outcome") or status}')
    held = set()
    own_session = subprojects.held_scope_fn(project)
    try:
        with open(os.path.join(root, f'held-{episode}.jsonl')) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    session = row.get('session_id') or row.get('session') or row.get('local')
                    if session and own_session(str(session)):
                        held.add(str(session))
    except OSError:
        pass
    return f' runs={",".join(runs) or "none"} held={",".join(sorted(held)) or "none"}'


def fallback_line(active):
    """`FALLBACK <episode> five_hour=<%> seven_day=<%> paid=<on|off|unknown> extra=<%|unknown>`, with the figures of
    the state file and no reading of usage: what the reading does not carry is `unknown`, never read as zero or off."""
    usage = active.get('usage') if isinstance(active.get('usage'), dict) else {}
    extra = active.get('extra') if isinstance(active.get('extra'), dict) else {}

    def figure(value):
        return f'{value:g}%' if isinstance(value, (int, float)) and not isinstance(value, bool) else 'unknown'

    enabled = extra.get('enabled')
    paid = 'on' if enabled is True else 'off' if enabled is False else 'unknown'
    return (f'FALLBACK {active.get("episode", 0)} five_hour={figure(usage.get("five_hour"))} '
            f'seven_day={figure(usage.get("seven_day"))} paid={paid} extra={figure(extra.get("utilization"))}')


# The endings of a reserve run that reach the supervisor; a run back in the queue counts only when credit refused it.
RUN_SIGNALS = ('done', 'failed', 'blocked', 'stopped')


def run_signal(run_id, meta, result):
    """`FALLBACK_RUN <id> <status> [reason]` for a run the supervisor must hear of, else None."""
    status = meta.get('status')
    if status == 'pending':
        if meta.get('reason') == 'credit_refused':
            return f'FALLBACK_RUN {run_id} pending credit_refused'
        return None
    if status not in RUN_SIGNALS:
        return None
    # A reason the run could have written never reaches the supervisor's prompt (design D16.3): only a runner token.
    reason = meta.get('reason')
    if reason and not (isinstance(reason, str) and re.fullmatch(r'[a-z_]{1,40}', reason)):
        reason = 'untrusted_text'
    outcome = result.get('outcome') or status
    if not (isinstance(outcome, str) and re.fullmatch(r'[a-z_]{1,40}', outcome)):
        outcome = status
    return f'FALLBACK_RUN {run_id} {outcome}' + (f' {reason}' if reason else '')


def _after(value, since):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and isinstance(since, (int, float)) and not isinstance(since, bool) and value >= since)


def pending_run_signal(project, episode, active, seen, path, held=None):
    """The signal of the first run of the episode this watcher has not delivered yet (the marker remembers them, so
    a run that ended between two watchers is delivered by the next one). Writes the marker and returns the line.
    `held(line)` says the gate would hold that line for the supervisor's session: it is marked delivered and never
    printed, because a printed line the gate holds ends the watcher without waking anyone."""
    delivered = seen.get('delivered')
    delivered = dict(delivered) if isinstance(delivered, dict) else {}
    since = active.get('since')
    waiting = []
    for run_id, meta, result in project_runs(project):
        # A run of the episode: queued in it, or started or ended since it began.
        if not (meta.get('episode') == episode or _after(meta.get('ended_at'), since)
                or _after(meta.get('started_at'), since)):
            continue
        line = run_signal(run_id, meta, result)
        if line and delivered.get(run_id) != line:
            waiting.append(((meta.get('ended_at') or meta.get('started_at') or 0), run_id, line))
    for _at, run_id, line in sorted(waiting):
        delivered[run_id] = line
        if held is not None and held(line):
            continue
        util.write_json_atomic(path, dict(seen, active=True, episode=episode, delivered=delivered))
        return line
    if waiting:
        util.write_json_atomic(path, dict(seen, active=True, episode=episode, delivered=delivered))
    return None


def owner_cli_ids(owner):
    """The CLI session ids the prompt gate sees for the supervisor `owner` (its app `local_...` id): the gate keys its
    records by them. Empty when none is known."""
    ids = []
    try:
        env_cli = os.environ.get('CLAUDE_CODE_SESSION_ID')
        if env_cli and owner in (os.environ.get('CLAUDE_CODE_HOST_SESSION_ID'), env_cli):
            ids.append(env_cli)
        for alias in census.session_aliases(owner):
            if alias not in ids and not str(alias).startswith('local_'):
                ids.append(alias)
    except Exception:
        pass
    return ids


def hold_while_fallback(project, interval, owner=None):
    """Signal each machine-wide fallback episode once, hold without a timeout, then report its end.

    While it holds, each poll looks for a reserve run of the project that ended or went back to the queue for credit
    and, once per run, exits with its `FALLBACK_RUN` line. Signals that `fallback-gate` would hold (such as
    `SKILL_CHANGED`, or a `FALLBACK` or `FALLBACK_RUN` line that session already received in this episode) are
    never printed during an episode, so the watcher survives it; `SKILL_CHANGED` comes after `FALLBACK_END`. The per-project
    marker survives the wait process: after a signal returns, the next wait holds instead of emitting the same lines
    again. With the optional script absent no marker is read or written and behavior is unchanged.
    """
    if not providers.fallback_installed():
        return False
    path = fallback_watch_path(project['key'])

    def held(episode, since=None):
        """Would the gate hold this line for the owner's session? It admits each signal once per session and episode,
        and only while that episode started at `since` (a number handed out twice is not the same episode); a project
        that left `plan_projects` mid-episode is told of the episode only if it was not told before."""
        ids = owner_cli_ids(owner) if owner else []
        return lambda line: providers.gate_would_hold(ids, episode, line, since)

    while True:
        seen = util.read_json(path, {})
        seen = seen if isinstance(seen, dict) else {}
        active = providers.fallback_of(project=project.get('checkout'))
        if active:
            episode = active.get('episode', 0)
            since = active.get('since')
            if not seen.get('active') or seen.get('episode') != episode or seen.get('since') != since:
                util.write_json_atomic(path, {'active': True, 'episode': episode, 'since': since, 'delivered': {}})
                line = fallback_line(active)
                if held(episode, since)(line):
                    continue   # the session was told of this episode already: stay armed, announce the runs and the end
                emit(line)
                return True
            line = pending_run_signal(project, episode, active, seen, path, held(episode, since))
            if line:
                emit(line)
                return True
            time.sleep(max(0.05, float(interval or 30)))
            continue
        if seen.get('active'):
            reading = providers.fallback_state()
            if reading is None or reading.get('unusable'):
                # Unknown is not an episode end. Keeping the marker also prevents a duplicate start if the same
                # episode becomes fresh again; only fresh anthropic state below closes it.
                time.sleep(max(0.05, float(interval or 30)))
                continue
            episode = seen.get('episode', 0)
            target = owner or project['key']
            if not resume_admit.admit_one('fallback-end', target, peek=True)[0]:
                # the same turn is a resume of a stopped supervisor (resume-approval): asked first, and only looking, so that
                # a wake he has not approved never spends a grant of the budget below; on WAIT the marker stays and the
                # poll asks again
                time.sleep(max(0.05, float(interval or 30)))
                continue
            if not wake_budget.admit_one('fallback-end', target)[0]:
                # The end of the episode starts the supervisor's turn (checks, agents, jobs): one cold wake, drawn from
                # the budget. On WAIT the marker stays as it is and this poll asks again, so the watcher stays armed;
                # a project that left the episode through its override takes this same branch.
                time.sleep(max(0.05, float(interval or 30)))
                continue
            if not resume_admit.admit_one('fallback-end', target)[0]:
                # it starts in a live process, so no message gate sees it and this ask spends the approval; it can only
                # refuse when the answer changed since the look above
                time.sleep(max(0.05, float(interval or 30)))
                continue
            util.write_json_atomic(path, {'active': False, 'episode': episode})
            emit(f'FALLBACK_END {episode}' + fallback_end_details(project, episode))
            return True
        return False


# After the final batch the supervisor keeps its lock and waits on guard, so a project is never left unsupervised.
# Only what needs it wakes it: a turn ending or a status flip in one of a dozen sessions the developer drives would wake
# it hundreds of times a day.
GUARD_EVENTS = ('NEW', 'GONE', 'AWAITING', 'CRASH', 'HUNG', 'MODE', 'WAITING', 'MODELSTALL', 'HANDOFF', 'IDLE',
                'CLOSABLE', 'CUT', 'APIERR', 'SUBAGENT_SILENT', 'WAITLOOP', 'TASKREVIEW', 'REVIEWLATE', 'TASKOVERDUE', 'NOWAKE', 'REF', 'CLOUD', 'QUEUED', 'QUEUESTALL', 'SLOTHELD', 'BACKLOG', 'ASKDUE',
                'ANSWERED', 'FALLBACK', 'FALLBACK_RUN', 'FALLBACK_END', 'ACTIONS', 'RCOFF', 'RECYCLE', 'RECYCLE-EXPIRED',
                'RECYCLE-ROLE', 'REPORTDUE', 'DEADWAIT', 'HOLD-UNSHOWN', 'MISSION', 'NOMISSION', 'CLOCK', 'ORDER',
                'UNACCOUNTED', 'ROOT', 'MAIN', 'ORDERUNMET', 'BUDGET')
REPORTS_ADOPT_EVERY_S = 600   # the watcher tries to adopt a reports session at most this often
UNSHOWN_QUIET_S = 300    # with nothing unshown: a new delivery is still found before it settles
UNSHOWN_POLL_S = 180          # deliverables nobody has shown the developer: scanned at most this often per watcher
HEAVY_SHARE_S = 45            # the state of the machine queue one watcher read serves the others this long
UNSHOWN_REANNOUNCE_S = 10 ** 9   # each delivery (folder and last write) is announced once: the Stop hook keeps asking
REPORTDUE_REANNOUNCE_S = 10 ** 9   # a slot is announced once: the Stop hook asks for it at most twice

# Every first word the supervision code can print as a signal: the guard events, the ones that never wake a guard, and the
# ones of `titles`, `beat` and the skill check. `skill-lint` compares this list with the first column of the signal table
# of `reference/vigilancia.md` both ways, so a signal cannot be emitted without a documented remedy nor documented
# without code that emits it.
SIGNALS = GUARD_EVENTS + ('TURN', 'STATUS', 'ALLIDLE', 'USAGE', 'RESUMED', 'TIMEOUT', 'SKILL_CHANGED', 'WATCHER_REARM',
                          'RENAME', 'PENDING', 'DETACH', 'REPORTLINT', 'REPORTCMD', 'REPORTFULL', 'REPORTARCHIVE',
                          'REPORTUNSEEN', 'SIN', 'PICKUP-FAILED')


# A turn a transient API error cut (a network drop) ends with no process exit and no message the app lets through, but
# the exit of a background task of that session still starts a new turn. So the watcher of a supervisor ends itself
# (`APIERR self …`) once its owner's newest record is such an error at least APIERR_SELF_MIN_S old and the API answers
# (name resolves and TCP connects) on two probes in a row, a poll apart; once per error record. A child of the project
# cut the same way is announced as `APIERR <id> …` under the same condition (never as CUT); the supervisor sends it
# the text of `supervisor-lock revive --text <id>`. The app task `revive` stays as the net when no watcher runs.
APIERR_SELF_MIN_S = interrupted.APIERR_WAKE_MIN_S


def apierr_self_path(key):
    return os.path.join(util.home(), 'apierr-self', key + '.json')


def apierr_self_seen(key, owner_id, since):
    """True when the watcher of `owner_id` already ended for the error record written at `since`."""
    try:
        with open(apierr_self_path(key)) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get(owner_id) == int(since)


def apierr_self_mark(key, owner_id, since):
    path = apierr_self_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + f'.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump({owner_id: int(since)}, fh)
    os.replace(tmp, path)


ALLIDLE_ACTIVITY_TOLERANCE_S = 5   # idle_s is an integer: the same last activity reads a second apart between polls
ALLIDLE_QUEUE_CHECK_S = 30


def allidle_path(key):
    return os.path.join(util.home(), 'announced', f'{key}.allidle.json')


def allidle_line(key, rows, now, base_s, cap_s, started, blocked=None):
    """`ALLIDLE <s>s` when nobody of the project works and the quiet time has reached the current threshold, else None.

    The quiet time runs from the project's last activity (now minus the smallest idle_s), so re-arming the watcher does
    not restart it. The first report of a quiet stretch comes `base_s` after the watcher first saw the project quiet
    (a project already idle for hours is not reported at the first poll). Each report after that needs twice the quiet
    time (up to `cap_s`) and also waits as long as the previous threshold after the last report, so a long stretch
    cannot repeat at once. Any newer activity starts a new stretch. The state lives in
    <home>/announced/<key>.allidle.json. `blocked()` (a job of the project holds a slot or waits in the machine queue)
    is asked only once the threshold is reached, and a blocked report is not recorded."""
    if base_s <= 0 or any(r['live'] and r['status'] == 'busy' for r in rows):
        return None
    idles = [r['idle_s'] for r in rows if r['idle_s'] is not None]
    activity = now - min(idles) if idles else None
    cap_s = max(cap_s, base_s)
    path = allidle_path(key)
    with lock_mod.Store():
        state = util.read_json(path, {})
        state = state if isinstance(state, dict) else {}
        last_activity, last_at = util.num(state.get('activity')), util.num(state.get('at'))
        seen, count = util.num(state.get('seen')), int(util.num(state.get('count')) or 0)
        if activity is None:
            activity = last_activity if last_activity is not None else started
        elif last_activity is not None and activity <= last_activity + ALLIDLE_ACTIVITY_TOLERANCE_S:
            activity = last_activity   # the same last activity: keep the recorded one
        if last_activity is None or activity != last_activity or seen is None:
            # a new stretch: nothing has been reported for this activity yet
            count, seen, last_at = 0, now, None
            util.write_json_atomic(path, {'activity': activity, 'seen': seen, 'at': None, 'count': 0})
        count = min(count, 30)
        need = min(base_s * 2 ** count, cap_s)
        quiet = now - activity
        if count:
            previous = min(base_s * 2 ** (count - 1), cap_s)
            due = quiet >= need and now - (last_at or 0) >= previous
        else:
            due = quiet >= need and now - seen >= need
        if not due:
            return None
    if blocked is not None and blocked():   # outside the lock: it runs `heavy-job`
        return None
    with lock_mod.Store():
        util.write_json_atomic(path, {'activity': activity, 'seen': seen, 'at': now, 'count': count + 1})
    return f'ALLIDLE {int(quiet)}s'


NOWAKE_REANNOUNCE_S = settings.QUEUED_REANNOUNCE_MIN * 60


def nowake_minute(r):
    """The minute of a row's last activity, the same in every re-armed wait while the session stays silent."""
    last = r.get('last_activity')
    return int(last) // 60 if last is not None else int(time.time() - (r.get('idle_s') or 0)) // 60


def nowake_line(sid, r, found, now, quiet_s):
    """`NOWAKE <id> <idle>` for a live session that is idle and has been silent for `quiet_s` s with nothing that would
    wake the supervisor: not busy, no dialog (WAITING), no hand-back (HANDOFF) or on-guard IDLE already reported for it,
    and no subagent transcript written to inside that window. Such a session stopped waiting for something that may
    never come (a job that died, a watcher nobody armed), and no other event is due for it."""
    if not r['live'] or not r.get('transcript') or r['status'] == 'busy' or (r.get('idle_s') or 0) < quiet_s:
        return None
    if any((kind, sid) in found for kind in ('WAITING', 'HANDOFF', 'IDLE')):
        return None
    if r.get('awaiting'):
        return None
    try:
        recs = transcripts.conv_records(r['transcript'])
        if transcripts.waiting_on_human(recs, now) or (transcripts.closing_text(recs) and providers.handoff_fragment(
                transcripts.closing_text(recs))):
            return None
        if any(now - util.file_mtime(path) < quiet_s for path in transcripts.session_files(r['cli'], r['cwd'])[1]):
            return None
    except Exception:
        return None
    return f'NOWAKE {sid} {int(r["idle_s"])}s'


def wait_events(args):
    """Block until something worth waking the supervisor happens; print one line per event."""
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.owner)
    if hold_while_paused(project, args.interval):
        return 0
    if hold_while_fallback(project, args.interval, args.owner):
        return 0
    # H25: the root is woken only for what it has to decide, so in every phase it watches as a guard does
    root = mission_watch.watches_as_root(project, args.owner)
    guard = args.guard or root
    cache = {}
    excluded = set(args.exclude or [])
    if args.owner:
        excluded.add(args.owner)
    refs = [x.strip() for x in (args.refs or '').split(',') if x.strip()]
    started = time.time()
    started_scripts = lint.script_digest() if args.owner else None

    def hide_reports_session():
        """The lock's reports session (and the previous ones) is a helper: never a subject of TURN, STATUS, ALLIDLE,
        NOWAKE, IDLE, HUNG, HANDOFF or CLOSABLE, with or without --exclude. Read again on every poll, because the
        supervisor registers it while this watcher runs."""
        if not settings.REPORTS_ON:
            return
        try:
            current = lock_mod.Store().read(project['key']) or {}
            excluded.update(util.reports_ids(current))
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
    hide_reports_session()

    kept_in = set()     # sessions that work for the project, excluded by hand: the root watches them all the same

    def everyone():
        rows = {r['id']: r for r in census.collect_sessions(project, False, cache, activity=True)}
        if root:
            from . import own_sessions
            work = own_sessions.excluded_work(mission_watch.ports(), project, args.owner, rows, excluded)
            excluded.difference_update(work)
            kept_in.update(work)
        return rows

    def visible(rows):
        return {i: r for i, r in rows.items() if i not in excluded}

    def tick(value):
        return f'{value:g}'

    def driving(r, now):
        """True while the developer has written in this session within --away-after s (unknown counts as away, like
        the ask gate: a dialog there was only allowed after a successful scan)."""
        if args.away_after <= 0:
            return False
        try:
            return human_turns.human_seen_since(r['transcript'], now - args.away_after) is not None
        except TimeoutError:
            return False

    def levels(rows, now):
        """Conditions that hold until someone fixes them: (kind, subject) -> event line."""
        out = {}
        for sid, r in sorted(visible(rows).items()):
            if r['live'] and r.get('mode') and r['mode'] not in ('bypassPermissions', 'plan'):
                # a session the developer opened by hand is born in their default mode and stops at permission
                # prompts while nobody watches; the supervisor learns it (whether a mode may be raised is the
                # developer's choice). plan is a mode picked on purpose, so it is left alone
                out[('MODE', sid)] = f'MODE {sid} {r["mode"]}'
            if not r['live'] or not r.get('transcript'):
                continue
            recs = transcripts.conv_records(r['transcript'])
            hit = transcripts.waiting_on_human(recs, now)
            if hit and hit[1] > args.waiting_after and not driving(r, now):
                # a dialog in a session the developer is driving is for them, and they are in front of it; it
                # becomes WAITING once they have not written there for --away-after s
                out[('WAITING', sid)] = f'WAITING {sid} {hit[0]} {hit[1]}s'
            stall = transcripts.model_stall_age(recs, now) if r['status'] == 'busy' else None
            if stall is not None and stall > args.model_stall_after:
                subs = transcripts.session_files(r['cli'], r['cwd'])[1]
                if all(now - util.file_mtime(path) > args.model_stall_after for path in subs):
                    out[('MODELSTALL', sid)] = f'MODELSTALL {sid} {stall}s'
            if args.away_after > 0 and not hit and r['status'] != 'busy':
                # a closing message that hands work back to the developer («cuando me confirmes, sigo») leaves a
                # session idle, and prose is no WAITING; this level fires once the developer has not written there
                # for --away-after s, so a session they are driving is left alone while they are in front of it
                closing = transcripts.closing_text(recs)
                fragment = providers.handoff_fragment(closing) if closing else None
                if fragment:
                    try:
                        seen_input = human_turns.human_seen_since(r['transcript'], now - args.away_after)
                    except TimeoutError:
                        seen_input = now  # unknown: counted as present, so nothing fires on a guess
                    if seen_input is None:
                        out[('HANDOFF', sid)] = f'HANDOFF {sid} «{fragment}»'
                elif guard and not r.get('awaiting') and (r.get('idle_s') or 0) >= args.away_after:
                    # on guard TURN is filtered out, so a hand-back the patterns miss, or a session that simply
                    # stopped, would stay invisible until TIMEOUT. Once per idle stretch, without any pattern: idle_s
                    # counts the developer's messages too, so this is also --away-after s without their input
                    out[('IDLE', sid)] = f'IDLE {sid} {int(r["idle_s"])}s'
        nowake_s = settings.NOWAKE_MIN * 60
        for sid, r in sorted(visible(rows).items()):
            line = nowake_line(sid, r, out, now, nowake_s)
            if line:
                out[('NOWAKE', sid)] = line
        owner_row = rows.get(args.owner) if args.owner else None
        if owner_row and owner_row.get('cli'):
            from . import reviews
            for path in transcripts.session_files(owner_row['cli'], owner_row['cwd'])[1]:
                silent = transcripts.subagent_silent_age(path, now)
                if silent is not None and silent > args.subagent_silent_after \
                        and not reviews.covers(owner_row['cli'], os.path.basename(path)[:-len('.jsonl')], now):
                    out[('SUBAGENT_SILENT', path)] = f'SUBAGENT_SILENT {os.path.basename(path)} {silent}s'
        return out

    queue_check = {'at': -1e9, 'queued': False}

    def project_queued():
        """A job of the project waits in the machine queue (checked at most every 30 s: `heavy-job` is a process)."""
        if time.monotonic() - queue_check['at'] >= ALLIDLE_QUEUE_CHECK_S:
            queue_check['at'] = time.monotonic()
            try:
                queue_check['queued'] = machine_queue.project_job_queued(project)
            except Exception:
                queue_check['queued'] = False
        return queue_check['queued']

    def all_idle(after):
        return allidle_line(project['key'], list(after.values()), time.time(), args.all_idle_after,
                            settings.ALL_IDLE_BACKOFF_MAX_MIN * 60, started,
                            lambda: providers.heavy_job_busy(project) or project_queued())

    def ref_target(name):
        """(repo dir, branch): in a workspace `<subdir>:<branch>` names a nested repo."""
        if project['kind'] == 'workspace' and ':' in name:
            sub, branch = name.split(':', 1)
            return os.path.join(project['checkout'], sub), branch
        return project['checkout'], name

    def heads():
        return {name: projects.git(['rev-parse', '--verify', '-q', 'refs/heads/' + ref_target(name)[1]], ref_target(name)[0])
                for name in refs}

    def skill_line():
        """A state of the owner's own lock to act on: the skill text changed, or a pause for the limit outlived it."""
        if not args.owner:
            return None
        line = lint.skill_changed_line(project, args.owner)
        if line:
            return line
        try:
            return usage_back_line(project, args.owner)
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            return None

    def watcher_rearm_line():
        """WATCHER_REARM line when supervisor-lock scripts changed on disk while this watcher was running and
        `args.owner` still holds the lock, else None. The supervisor does not reload the skill; it only rearms."""
        if not args.owner or started_scripts is None:
            return None
        if lint.script_digest() == started_scripts:
            return None
        lock = lock_mod.Store().read(project['key'])
        if lock is None or lock.get('session_id') != args.owner:
            return None
        when = lint.script_mtime() or time.time()
        stamp = datetime.fromtimestamp(when).astimezone().isoformat(timespec='seconds')
        guard_flag = ' --guard' if args.guard else ''
        return (f'WATCHER_REARM {stamp} (only supervisor-lock scripts changed, not the skill or rules: do not re-invoke '
                f'supervisa-sesiones or run beat --skill-seen; just rearm the watcher with one call: '
                f'supervisor-lock wait --owner {args.owner}{subprojects.watcher_flag(lock)}{guard_flag})')

    line = skill_line()  # a state to act on: reported at once, not only when it changes
    if line:
        emit(line)
        return 0
    cut_now = []   # resumable cut sessions of the latest round (the same census as the closable cache)
    verdict_now = []  # closable sessions whose last message is «Sí, puedes cerrar» (same census)

    def closable_cache(rows):
        """Writes the Stop hook's cache; on guard also returns the CLOSABLE levels (F4b due: nothing else wakes a
        guard for a session that finished and stayed quiet 2 h). It also leaves the resumable cut sessions in `cut_now`
        for the CUT events: one census, one cache."""
        try:
            candidates, cuts = closable.write_closable_cache(project, args.owner, rows.values())
            cut_now[:] = [e for e in cuts if e['id'] not in excluded]
            verdict_now[:] = [e for e in candidates if e.get('verdict') and e['id'] not in excluded]
        except Exception:
            cut_now[:] = []
            verdict_now[:] = []
            return {}  # advisory for the Stop hook: never changes what wait reports
        if not guard:
            return {}
        return {('CLOSABLE', e['id']): f'CLOSABLE {e["id"]} {util.hours(e["idle_s"])}'
                for e in candidates if e['id'] not in excluded}

    deadline = time.monotonic() + args.timeout  # counts the first snapshot, which resolves every cwd once
    census.begin_pass()
    first = everyone()
    for line in cloud.announce_once(project['key'], 'excluded', [(sid, f'EXCLUDE_IGNORED {sid}: es una sesión de trabajo '
                                    'del proyecto; --exclude solo deja fuera auxiliares') for sid in sorted(kept_in)],
                                    closable.HOLD_HISTORY_S):
        emit(line)
    due = closable_cache(first) if args.owner else {}
    before = visible(first)
    # sessions already past the hung threshold when the wait starts are not reported
    quiet = {i for i, r in before.items() if r['idle_s'] is not None and r['idle_s'] >= args.hung_after}
    # same for every level condition (MODE, WAITING, MODELSTALL, HANDOFF, IDLE, CLOSABLE, SUBAGENT_SILENT) that is
    # already true now; a MODE already true is in the census (`sessions`, column mode=), and staying quiet here avoids
    # a wait that returns at once every round when a raise did not take
    quiet_levels = set(levels(first, time.time())) | set(due)
    heads_before = heads()
    last_beat = time.monotonic()
    polled = {'cloud': -1e9, 'heavy': -1e9, 'backlog': -1e9, 'askdue': -1e9, 'actions': -1e9, 'rc': -1e9, 'recycle': -1e9,
              'reports': -1e9, 'waits': -1e9, 'unshown': -1e9, 'missions': -1e9, 'effects': -1e9}

    providers.SHARE_S = min(HEAVY_SHARE_S, 3 * args.interval)
    heavy = {'at': -1e9, 'state': None}
    found_last = {'reviews': {}, 'unshown': False}   # what the last look found: nothing makes the next one less often

    def heavy_state():
        """The state of the machine queue, read at most once every HEAVY_POLL_S: `heavy-job` is a process, and slow on a
        loaded machine."""
        if time.monotonic() - heavy['at'] >= machine_queue.HEAVY_POLL_S:
            heavy['state'] = providers.heavy_job_state()
            heavy['at'] = time.monotonic()
        return heavy['state']

    def machine_events(rows=None):
        """Cloud sessions of the project and its jobs in the machine queue, polled every few minutes and
        announced once per item (persisted), even when already true at the start of the wait."""
        out = []
        if not args.owner:
            return out
        if time.monotonic() - polled['cloud'] >= cloud.CLOUD_POLL_S:
            polled['cloud'] = time.monotonic()
            try:
                out += cloud.cloud_events(project)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if guard and time.monotonic() - polled['backlog'] >= cloud.CLOUD_POLL_S:
            # a guard with documented work left is woken for it (a park that expired, a change that appeared)
            polled['backlog'] = time.monotonic()
            try:
                if not providers.pause_of(project.get('checkout')):
                    work, _ = backlog.backlog_state(project['key'], project['checkout'], project=project)
                    out += cloud.announce_once(project['key'], 'backlog',
                                         [(f'{w["id"]}:{w["digest"]}', f'BACKLOG {w["id"]} open={w["open"]} «{w["first"]}»')
                                          for w in work], backlog.BACKLOG_REANNOUNCE_S)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if time.monotonic() - polled['askdue'] >= askdue.ASKDUE_POLL_S:
            # questions of the queue that block work and were never presented: the partial batch (also on guard)
            polled['askdue'] = time.monotonic()
            try:
                if not providers.pause_of(project.get('checkout')):
                    out = askdue.each(lambda: order_rows.repeated_events(project), lambda: askdue.sign_events(project),
                                      lambda: standing_orders.events(project, cloud.announce_once)) + out \
                        + askdue.each(lambda: askdue.askdue_events(project))
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        every = max(UNSHOWN_POLL_S, min(UNSHOWN_QUIET_S, unshown.settle_s())) if found_last['unshown'] else UNSHOWN_POLL_S
        if time.monotonic() - polled['unshown'] >= every:
            # a result the developer must see or judge that nobody has shown him: the supervisor's own work, and what
            # keeps `closable` empty (also on guard); each delivery is announced once
            polled['unshown'] = time.monotonic()
            try:
                if not providers.pause_of(project.get('checkout')):
                    unfinished = []
                    entries = unshown.blocking(project, unfinished=unfinished)
                    found_last['unshown'] = not entries and not unfinished
                    out += cloud.announce_once(
                        project['key'], 'unshown',
                        [(f'{e["dir"]}@{int(e["newest"])}', unshown.hold_line(e)) for e in entries
                         if time.time() - e['newest'] >= unshown.settle_s()],
                        UNSHOWN_REANNOUNCE_S)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if time.monotonic() - polled['actions'] >= actions.ACTIONS_POLL_S:
            # a workflow that runs on its own (option actions_manual_only), once per distinct set
            polled['actions'] = time.monotonic()
            out += actions.events(project)
        if time.monotonic() - polled['rc'] >= rc.RC_POLL_S:
            # a session of the supervision that stays without Remote Control (option remote_control_always), once per set
            polled['rc'] = time.monotonic()
            out += rc.events(project)
        if time.monotonic() - polled['recycle'] >= recycle.RECYCLE_POLL_S:
            # a session of the supervision whose context is worth renewing and nothing holds (option recycle.enabled)
            polled['recycle'] = time.monotonic()
            out += recycle.events(project, args.timeout)
        if settings.REPORTS_ON and time.monotonic() - polled['reports'] >= settings.REPORTS['poll_s']:
            # the report slot that is due, written by the machine: silent, it never changes what `wait` reports
            polled['reports'] = time.monotonic()
            try:
                current = lock_mod.Store().read(project['key']) or {}
                if current.get('session_id') == args.owner:
                    reports.ensure_for(current)
                    # rung 2: a slot the reports session cannot deliver is the supervisor's own to show (also on guard)
                    current.setdefault('key', project['key'])
                    due = reports.due_slots(current, reports.clock())
                    if any(why == 'no-session' for _, why in due) \
                            and time.monotonic() - polled.get('reports_adopt', -1e9) >= REPORTS_ADOPT_EVERY_S:
                        # a session with the reports title is adopted before anyone is told there is none (it reads
                        # every app record, so at most once every REPORTS_ADOPT_EVERY_S, and only while one is missing)
                        polled['reports_adopt'] = time.monotonic()
                        if reports.adopt_one(current):
                            due = reports.due_slots(current, reports.clock())
                    # no usable reports session: nobody wakes a resting supervisor only to paste a report, its Stop
                    # gate hands the report over in its next natural turn and the next slot replaces what is left
                    due = reports.waking_slots(due)
                    out += cloud.announce_once(project['key'], 'reportdue',
                                               [(slot, f'REPORTDUE {slot} {why}') for slot, why in due], REPORTDUE_REANNOUNCE_S)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if rows is not None and time.monotonic() - polled['waits'] >= settings.WAITS_POLL_S:
            # waits that cannot end well in any session of the project (own subtree of each CLI process), once per
            # (wait, step) and again, a step higher, while the wait outlives its announcement
            polled['waits'] = time.monotonic()
            watched, snap = [r for r in rows.values() if r['id'] not in excluded - {args.owner}], None
            try:
                if not providers.pause_of(project.get('checkout')):
                    from . import waits   # lazily: the launch gate loads that module on its own
                    snap = waits.snapshot()
                    out += waits.poll(project, args.owner, watched, snap=snap)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            try:
                # each session reviews its own background work; here only the supervisor's own, what another session
                # left without review, and a session whose own thread does nothing but wait
                if snap is not None:
                    from . import reviews, stalls
                    try:
                        out += reviews.poll(project, args.owner, watched, snap=snap, ask=heavy_state,
                                            known=[r.get('cli') for r in rows.values()], quiet=found_last['reviews'])
                    except TimeoutError:      # another watcher holds the file: this look waits for the next round
                        util.hook_log('wait-errors.log', 'reviews: the review file is busy, looked at in the next round')
                    out += stalls.poll(project, args.owner, watched, snap=snap, ask=heavy_state)
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if not polled.get('folder gone') and not os.path.isdir(project['checkout']):
            polled['folder gone'] = True
            gone = f'supervisor-lock: the folder of this project is gone: {project["checkout"]}'
            print(gone, file=sys.stderr, flush=True)
            util.hook_log('wait-errors.log', gone)
        if time.monotonic() - polled['heavy'] >= machine_queue.HEAVY_POLL_S:
            polled['heavy'] = time.monotonic()
            try:
                out += machine_queue.heavy_events(project, heavy_state())
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        return out
    def mission_news():
        """What the root has not been told about its missions and about what belongs to none (H7, H16), every POLL_S."""
        if not root or time.monotonic() - polled['missions'] < mission_watch.POLL_S:
            return []
        polled['missions'] = time.monotonic()
        try:
            return mission_watch.news(project['key'])
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            return []

    def root_news():
        """What the root did itself, every POLL_S, and once in each round what reached the main branch without a mission (H53)."""
        if not root or time.monotonic() - polled['effects'] < mission_watch.POLL_S:
            return []
        polled['effects'] = time.monotonic()
        try:
            return root_effects.news(project['key'], project, every=settings.round_min(project.get('checkout')) * 60)
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            return []

    def mission_told(fresh):
        """Their lines are printed: only now do they count as told. Then the line about what is left out."""
        try:
            mission_watch.mark(project['key'], fresh)
            line = mission_watch.left_out(project['key'])
            if line:
                emit(line)
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())

    answer_source = (None, None)
    if args.owner:
        try:  # the queue file is resolved once per wait: project_root runs git
            answer_source = questions_wake.queue_source(project)
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())

    answered_memory = {}
    if args.owner:  # whether the questions session was busy at the first snapshot, for a change seen by the first poll
        try:
            mailbox = (lock_mod.Store().read(project['key']) or {}).get('mailbox')
            answered_memory['busy'] = questions_wake.is_busy(first.get(mailbox) if mailbox else None)
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())

    def answered_events(rows):
        """The ANSWERED line of this poll (one at most), from the unfiltered census: the questions session is usually
        in --exclude, and only this event sees past it. Nothing while the project is paused or when reading fails."""
        if not args.owner:
            return []
        try:
            if providers.pause_of(project.get('checkout')):
                return []
            lock = lock_mod.Store().read(project['key']) or {}
            if lock.get('session_id') != args.owner:
                return []  # a watcher left over from a former owner must not use up the current owner's announcements
            line = questions_wake.answered_line(project['key'], lock.get('mailbox'), rows, answer_source, time.time(),
                                                answered_memory)
            return [line] if line else []
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            return []
    reach = {'ok': None, 'last': False}   # the API probe: this poll's verdict (None: not probed yet) and the last one

    def api_back():
        """The API answered twice in a row (revival.api_answers, the same double probe as the app task and the Stop
        hook): on this poll and the one before, or, when the poll before did not probe (the first poll of a wait,
        which may end on another event), twice now, the gap capped at one interval. Probed once per poll, and only on
        polls that have a cut to wake."""
        if reach['ok'] is None:
            gap = None if os.environ.get('SUPERVISOR_API_PROBE_GAP_S') else min(args.interval, revival.API_PROBE_GAP_S)
            reach['ok'] = revival.api_answers(gap=gap, prior=reach['last'])[0]
        return reach['ok']

    def self_apierr(rows, now):
        """`APIERR self <error> <age>s` when the owner's own turn was cut by a transient API error and the API answers
        again; once per error record, and counted as a wake in revive.json so the app task does not repeat it."""
        row = rows.get(args.owner) if args.owner else None
        if not row or not row.get('cli'):
            return None
        main = transcripts.session_files(row['cli'], row.get('cwd'))[0]
        recs = transcripts.conv_records(main) if main else []
        cut = transcripts.transient_cut(recs)
        if not cut or now - cut[0] < APIERR_SELF_MIN_S or apierr_self_seen(project['key'], args.owner, cut[0]):
            return None
        if not api_back():
            return None
        apierr_self_mark(project['key'], args.owner, cut[0])
        try:
            attempt = revival.record_apierr_wake({'sid': args.owner, 'cli': row['cli'], 'cwd': row.get('cwd'),
                                                  'recs': recs, 'cut': cut}, 'watcher')[0]
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            attempt = 1
        if attempt is None:
            return None   # woken REVIVE_MAX_ATTEMPTS times without progress: the watchdog tells the developer
        return f'APIERR self {cut[1]} {int(now - cut[0])}s'

    delivery = event_delivery.spool(util.home(), project['key'], args.owner)
    if event_delivery.retry(delivery, emit, sys.stdout.flush, util.hook_log):
        return 0
    ready = os.environ.get('SUPERVISOR_WAIT_READY')
    if ready:  # tests: the first snapshot is taken, so a change made from now on is an event
        open(ready, 'w').close()
    hold = os.environ.get('SUPERVISOR_WAIT_HOLD')
    while hold and os.path.exists(hold) and time.monotonic() < deadline:
        time.sleep(0.02)  # tests: several changes made after the first snapshot are seen in one poll, not half of them
    while True:
        census.end_pass()       # a listing never outlives its pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            emit(f'TIMEOUT {tick(args.timeout)}s')
            return 0
        time.sleep(min(args.interval, remaining))
        census.begin_pass()
        if hold_while_fallback(project, args.interval, args.owner):
            return 0
        if args.owner and time.monotonic() - last_beat >= args.beat_every:
            lock_mod.beat_owner(project, args.owner)
            last_beat = time.monotonic()
        line = skill_line() or watcher_rearm_line()
        if line:
            emit(line)
            return 0
        reach['last'], reach['ok'] = bool(reach['ok']), None
        hide_reports_session()
        cloud.begin_round()
        rows = everyone()
        due = closable_cache(rows) if args.owner else {}
        after = visible(rows)
        events = []
        try:
            line = self_apierr(rows, time.time())
        except Exception:
            util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
            line = None
        if line:
            events.append(line)
        for sid in sorted(after.keys() - before.keys()):
            events.append(f'NEW {sid}')
        for sid in sorted(before):
            old, new = before[sid], after.get(sid)
            if new is None or (old['live'] and not new['live']):
                events.append(f'GONE {sid}')
                continue
            if old['status'] and new['status'] and old['status'] != new['status']:
                events.append(f'STATUS {sid} {old["status"]}->{new["status"]}')
            if old['turns'] is not None and new['turns'] is not None and old['turns'] != new['turns']:
                events.append(f'TURN {sid} {old["turns"]}->{new["turns"]}')
            if new['awaiting'] and not old['awaiting']:
                events.append(f'AWAITING {sid}')
            if new['crashes'] > old['crashes']:
                events.append(f'CRASH {sid} {old["crashes"]}->{new["crashes"]}')
        for sid, r in sorted(after.items()):
            idle = r['idle_s']
            if idle is None or idle < args.hung_after:
                quiet.discard(sid)
            elif sid not in quiet and r['live'] and r['status'] == 'busy':
                events.append(f'HUNG {sid} idle_s={idle}')
        current = {**levels(rows, time.time()), **due}
        quiet_levels &= set(current)  # a condition that went away may fire again later
        events.extend(line for key, line in current.items() if key not in quiet_levels and key[0] != 'NOWAKE')
        # NOWAKE is announced once per (session, last activity) and again every NOWAKE_REANNOUNCE_S while it lasts,
        # also when it already held at the start of the wait: a quiet level would never name a session that went
        # silent before the supervisor re-armed, and a plain level would end every wait at once. The key is the
        # recorded time of the last activity: one rebuilt as now - idle_s (whole seconds, read before this poll's
        # work) drifted across a minute between two re-arms and announced the same silence again.
        silent = [(f'{key[1]}@{nowake_minute(after[key[1]])}', line)
                  for key, line in current.items() if key[0] == 'NOWAKE' and key[1] in after]
        if silent:
            try:
                events.extend(cloud.announce_once(project['key'], 'nowake', silent, NOWAKE_REANNOUNCE_S))
            except Exception:
                util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        if args.owner and cut_now:
            # not a level subject to quiet_levels: the supervisor re-arms right after a shared limit, when
            # every child is already cut, and that is exactly when it must hear about them. Once per (id, since).
            # A transient API cut is APIERR, and only once the API answers again (until then it is not announced)
            try:
                now = time.time()
                plain = [e for e in cut_now if not interrupted.is_transient(e)]
                transient = [e for e in cut_now if interrupted.is_transient(e)
                             and not revival.is_questions_title(e.get('title'))]
                if transient and api_back():
                    plain += [dict(e, line=f'APIERR {e["id"]} {e["error"]} {int(now - e["since"])}s') for e in transient]
                events.extend(interrupted.announce_cuts(project['key'], plain))
            except Exception:
                pass
        if args.owner and verdict_now:
            # a child that answered «Sí, puedes cerrar» is announced at once, in any phase and even when it
            # said so before the wait started (not a quiet level); once per (id, verdict time)
            try:
                said = {line.split(' ')[1] for line in verdicts.announce_verdicts(project['key'], verdict_now)}
                events = [e for e in events if not (e.startswith('CLOSABLE ') and e.split(' ')[1] in said)]
                events.extend(f'CLOSABLE {i} cierre-ok' for i in sorted(said))
            except Exception:
                pass
        line = None if guard else all_idle(after)
        if line:
            events.append(line)
        events.extend(machine_events(rows))
        heads_now = heads()
        for name in refs:
            if heads_now[name] != heads_before[name]:
                events.append(f'REF {name} {(heads_before[name] or "-")[:8]}->{(heads_now[name] or "-")[:8]}')
        events.extend(answered_events(rows))
        fresh = mission_news()
        events.extend(finding.text for finding in fresh)
        events.extend(root_news())
        line = accounting.line(args.owner, events=events)   # after the others: what they name is not said twice
        if line:
            events.append(line)
        if guard:
            events = [e for e in events if e.split(' ', 1)[0] in GUARD_EVENTS]
        if events:
            event_delivery.deliver(delivery, events, emit, sys.stdout.flush, util.hook_log)
        cloud.end_round()
        if events:
            if fresh:
                mission_told(fresh)
            return 0
