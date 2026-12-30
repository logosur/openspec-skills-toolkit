"""The watcher: waits for an event of the supervised sessions."""
from datetime import datetime
import glob
import json
import os
import re
import time
import traceback

from . import (
    actions, askdue, backlog, census, closable, cloud, conditions, detectors, interrupted,
    lint, lock as lock_mod, machine_queue, projects, providers, questions_wake,
    rc, recycle, reports, resume_admit, revival, subprojects, told, transcripts, settings, unshown, util, verdicts, wake_budget,
    wakes,
)
from .conditions import nowake_line
from .signals import GUARD_EVENTS, SIGNALS
from .told import fallback_root, fallback_watch_path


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
    told.send(line)
    PRINTED.append(line)


def deliver(rnd, lines):
    """Print the lines of a round, then save what was told by those that got out."""
    out = []
    try:
        for line in lines:
            emit(line)
            out.append(line)
    finally:
        rnd.printed(out)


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
            registry_lines(args)
        return code
    except told.OutputClosed:
        told.close_output()
        return 1
    finally:
        if args.owner and (finished or PRINTED):
            journal_wake(args, started)


def registry_lines(args):
    """Print the advisory REGISTRY_BIG line, or the failure to find it out."""
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.owner)
    found = detectors.Round(project['key'], args.owner)
    found.add('registry', lambda: registry_big_line(project, args.owner, args.registry_max))
    deliver(found, found.finish())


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


def pending_run_signal(project, episode, active, seen, path, held=None, tell=None):
    """The signal of the first run of the episode this watcher has not delivered yet (the marker remembers them, so
    a run that ended between two watchers is delivered by the next one). Says it with `tell`, then writes the marker.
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
        if tell is not None:
            tell(line)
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


def say_episode(path, marker, line, held):
    """Say that an episode began, unless the gate would hold the line; the marker is saved after it. True when said."""
    said = not held(line)
    if said:
        emit(line)
    util.write_json_atomic(path, marker)
    return said


def unwritable(found):
    """True when what is told cannot be saved, which is a failure to tell."""
    if told.writable():
        return False
    found.log_failure('runner', PermissionError('what is told cannot be saved'))
    return True


def poll_pause(late, interval):
    """The wait before the next poll. A wait that cannot remember puts its first one off, so as not to loop."""
    return float(os.environ.get('SUPERVISOR_UNWRITABLE_DELAY_S') or UNWRITABLE_DELAY_S) if late else interval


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
                marker = {'active': True, 'episode': episode, 'since': since, 'delivered': {}}
                if say_episode(path, marker, fallback_line(active), held(episode, since)):
                    return True
                continue   # the session was told of this episode already: stay armed, announce the runs and the end
            if pending_run_signal(project, episode, active, seen, path, held(episode, since), tell=emit):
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
            emit(f'FALLBACK_END {episode}' + fallback_end_details(project, episode))
            util.write_json_atomic(path, {'active': False, 'episode': episode})
            return True
        return False


UNWRITABLE_DELAY_S = 600   # the first poll of a wait that cannot save what it tells
REPORTS_ADOPT_EVERY_S = 600   # the watcher tries to adopt a reports session at most this often
UNSHOWN_POLL_S = 60           # deliverables nobody has shown the developer: scanned at most this often per watcher
UNSHOWN_REANNOUNCE_S = 10 ** 9   # each delivery (folder and last write) is announced once: the Stop hook keeps asking
REPORTDUE_REANNOUNCE_S = 10 ** 9   # a slot is announced once: the Stop hook asks for it at most twice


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
    def save():
        with lock_mod.Store():
            util.write_json_atomic(path, {'activity': activity, 'seen': seen, 'at': now, 'count': count + 1})
    told.after(save)
    return f'ALLIDLE {int(quiet)}s'


NOWAKE_REANNOUNCE_S = settings.QUEUED_REANNOUNCE_MIN * 60


def backlog_lines(project):
    """A guard with documented work left is woken for it (a park that expired, a change that appeared)."""
    if providers.pause_of(project.get('checkout')):
        return []
    work, _ = backlog.backlog_state(project['key'], project['checkout'], project=project)
    items = [(f'{w["id"]}:{w["digest"]}', f'BACKLOG {w["id"]} open={w["open"]} «{w["first"]}»') for w in work]
    return cloud.announce_once(project['key'], 'backlog', items, backlog.BACKLOG_REANNOUNCE_S)


def askdue_lines(project):
    """Questions of the queue that block work and were never presented: the partial batch (also on guard)."""
    return [] if providers.pause_of(project.get('checkout')) else askdue.askdue_events(project)


def unshown_lines(project):
    """A result the developer must see or judge that nobody has shown him: the supervisor's own work, and what keeps
    `closable` empty (also on guard); each delivery is announced once."""
    if providers.pause_of(project.get('checkout')):
        return []
    items = [(f'{e["dir"]}@{int(e["newest"])}', unshown.hold_line(e)) for e in unshown.blocking(project)
             if time.time() - e['newest'] >= unshown.settle_s()]
    return cloud.announce_once(project['key'], 'unshown', items, UNSHOWN_REANNOUNCE_S)


def reportdue_lines(project, owner, polled):
    """The report slot that is due, written by the machine: silent, it never changes what `wait` reports."""
    current = lock_mod.Store().read(project['key']) or {}
    if current.get('session_id') != owner:
        return []
    reports.ensure_for(current)
    # rung 2: a slot the reports session cannot deliver is the supervisor's own to show (also on guard)
    current.setdefault('key', project['key'])
    due = reports.due_slots(current, reports.clock())
    if any(why == 'no-session' for _, why in due) \
            and time.monotonic() - polled.get('reports_adopt', -1e9) >= REPORTS_ADOPT_EVERY_S:
        # a session with the reports title is adopted before anyone is told there is none (it reads every app record,
        # so at most once every REPORTS_ADOPT_EVERY_S, and only while one is missing)
        polled['reports_adopt'] = time.monotonic()
        if reports.adopt_one(current):
            due = reports.due_slots(current, reports.clock())
    # no usable reports session: nobody wakes a resting supervisor only to paste a report, its Stop gate hands the
    # report over in its next natural turn and the next slot replaces what is left
    due = reports.waking_slots(due)
    return cloud.announce_once(project['key'], 'reportdue', [(slot, f'REPORTDUE {slot} {why}') for slot, why in due],
                               REPORTDUE_REANNOUNCE_S)


def change_lines(before, after):
    """What happened to each session between the first census and this one."""
    events = [f'NEW {sid}' for sid in sorted(after.keys() - before.keys())]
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
    return events


def hung_lines(after, quiet, hung_after):
    """`quiet` holds the sessions already told or already past the threshold when the wait started."""
    events = []
    for sid, r in sorted(after.items()):
        idle = r['idle_s']
        if idle is None or idle < hung_after:
            quiet.discard(sid)
        elif sid not in quiet:
            line = conditions.hung_line(sid, r)
            if line:
                events.append(line)
    return events


def silent_once(found, key, current, rows):
    """NOWAKE is announced once per (session, last activity) and again every NOWAKE_REANNOUNCE_S while it lasts, also
    when it already held at the start of the wait. The key is the recorded time of the last activity: one rebuilt as
    now - idle_s (whole seconds) drifted across a minute between two re-arms and announced the same silence again."""
    silent = [(f'{subject}@{conditions.last_minute(rows[subject])}', line)
              for (kind, subject), line in current.items() if kind == 'NOWAKE' and subject in rows]
    if silent:
        found.add('nowake', lambda: cloud.announce_once(key, 'nowake', silent, NOWAKE_REANNOUNCE_S))


def stand(found, key, owner, current, rows):
    """Hand the standing conditions of this census to the round."""
    conditions_now = found.run('standing', lambda: conditions.standing_items(key, owner, current, rows, closable.read_holds(key)))
    found.stand(conditions.unsorted_items(owner, current) if conditions_now is None else conditions_now)


def session_levels(rnd, out, sid, r, now, args):
    """The level conditions of one session, each run by itself."""
    rnd.one(out, ('MODE', sid), 'mode', lambda: conditions.mode_line(sid, r))
    if not r['live'] or not r.get('transcript'):
        return
    recs = rnd.run('transcript', lambda: transcripts.conv_records(r['transcript']))
    if recs is None:
        return
    hit = rnd.run('waiting', lambda: transcripts.waiting_on_human(recs, now))
    rnd.one(out, ('WAITING', sid), 'waiting',
            lambda: conditions.waiting_line(sid, r, hit, now, args.waiting_after, args.away_after))
    rnd.one(out, ('MODELSTALL', sid), 'modelstall',
            lambda: conditions.stall_line(sid, r, recs, now, args.model_stall_after))
    if args.away_after <= 0 or hit or r['status'] == 'busy':
        return
    fragment = rnd.run('handback', lambda: conditions.handed_back(recs))
    if fragment:
        rnd.one(out, ('HANDOFF', sid), 'handback',
                lambda: conditions.handoff_line(sid, r, fragment, now, args.away_after))
    elif args.guard:
        rnd.one(out, ('IDLE', sid), 'idle', lambda: conditions.idle_line(sid, r, args.away_after))


def levels(rnd, rows, visible, now, args):
    """Conditions that hold until someone fixes them: (kind, subject) -> event line."""
    out = {}
    for sid, r in sorted(visible.items()):
        session_levels(rnd, out, sid, r, now, args)
    nowake_s = settings.NOWAKE_MIN * 60
    for sid, r in sorted(visible.items()):
        rnd.one(out, ('NOWAKE', sid), 'nowake', lambda sid=sid, r=r: nowake_line(sid, r, out, now, nowake_s))
    owner_row = rows.get(args.owner) if args.owner else None
    silent = rnd.run('helpers', lambda: conditions.silent_helpers(owner_row, now, args.subagent_silent_after), {})
    rnd.declared('helpers', silent.values())
    out.update(silent)
    return out


def wait_events(args):
    """Block until something worth waking the supervisor happens; print one line per event."""
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.owner)
    rnd = detectors.Round(project['key'], args.owner)   # what fails before the first poll is told by it
    if rnd.run('pause', lambda: hold_while_paused(project, args.interval)):
        return 0
    if rnd.run('fallback', lambda: hold_while_fallback(project, args.interval, args.owner)):
        return 0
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
        current = lock_mod.Store().read(project['key']) or {}
        excluded.update(util.reports_ids(current))
    rnd.run('reports_session', hide_reports_session)

    def everyone():
        return {r['id']: r for r in census.collect_sessions(project, False, cache, activity=True)}

    def visible(rows):
        return {i: r for i, r in rows.items() if i not in excluded}

    def tick(value):
        return f'{value:g}'

    queue_check = {'at': -1e9, 'queued': False}

    def project_queued():
        """A job of the project waits in the machine queue (checked at most every 30 s: `heavy-job` is a process)."""
        if time.monotonic() - queue_check['at'] >= ALLIDLE_QUEUE_CHECK_S:
            queue_check['at'] = time.monotonic()
            try:
                queue_check['queued'] = machine_queue.project_job_queued(project)
            except Exception as error:
                detectors.failed(error)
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

    def state_lines(found):
        """A state of the owner's own lock to act on: the skill text changed, a pause for the limit outlived it, or the
        scripts changed under this watcher. The first one that holds is the only one."""
        for name, detect in (('skill', lambda: lint.skill_changed_line(project, args.owner)),
                             ('usage', lambda: usage_back_line(project, args.owner)),
                             ('rearm', watcher_rearm_line)):
            before = len(found.lines)
            if args.owner:
                found.add(name, detect)
            if len(found.lines) > before:
                deliver(found, found.finish())
                return True
        return False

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

    if state_lines(rnd):   # a state to act on: reported at once, not only when it changes
        return 0
    cut_now = []   # resumable cut sessions of the latest round (the same census as the closable cache)
    verdict_now = []  # closable sessions whose last message is «Sí, puedes cerrar» (same census)

    def closable_cache(rows):
        """Writes the Stop hook's cache; on guard also returns the CLOSABLE levels (F4b due: nothing else wakes a
        guard for a session that finished and stayed quiet 2 h). It also leaves the resumable cut sessions in `cut_now`
        for the CUT events: one census, one cache."""
        cut_now[:], verdict_now[:] = [], []
        candidates, cuts = closable.write_closable_cache(project, args.owner, rows.values())
        cut_now[:] = [e for e in cuts if e['id'] not in excluded]
        verdict_now[:] = [e for e in candidates if e.get('verdict') and e['id'] not in excluded]
        if not args.guard:
            return {}
        return {('CLOSABLE', e['id']): conditions.closable_line(e) for e in candidates if e['id'] not in excluded}

    deadline = time.monotonic() + args.timeout  # counts the first snapshot, which resolves every cwd once
    before, quiet, quiet_levels, heads_before = None, set(), set(), rnd.run('refs', heads)

    def baseline(rows, found):
        """What the first census that could be read is compared against, and the levels it holds. Sessions already past
        the hung threshold are not reported, nor is a helper gone silent or a finished session already there now. Standing
        conditions are not muted: their memory says when each is due."""
        nonlocal before
        due = found.run('closable', lambda: closable_cache(rows), {}) if args.owner else {}
        before = visible(rows)
        quiet.update(i for i, r in before.items() if r['idle_s'] is not None and r['idle_s'] >= args.hung_after)
        current = levels(found, rows, before, time.time(), args)
        quiet_levels.update(set(current) | set(due))
        return current

    first = rnd.run('census', everyone)
    if first is not None:
        baseline(first, rnd)
    last_beat = time.monotonic()
    polled = {'cloud': -1e9, 'heavy': -1e9, 'backlog': -1e9, 'askdue': -1e9, 'actions': -1e9, 'rc': -1e9, 'recycle': -1e9,
              'reports': -1e9, 'waits': -1e9, 'unshown': -1e9}

    heavy = {'at': -1e9, 'state': None}

    def heavy_state():
        """The state of the machine queue, read at most once every HEAVY_POLL_S: `heavy-job` is a process, and slow on a
        loaded machine."""
        if time.monotonic() - heavy['at'] >= machine_queue.HEAVY_POLL_S:
            heavy['state'] = providers.heavy_job_state()
            heavy['at'] = time.monotonic()
        return heavy['state']

    def every(name, seconds):
        if time.monotonic() - polled[name] < seconds:
            return False
        polled[name] = time.monotonic()
        return True

    def machine_events(found, rows):
        """Cloud sessions of the project and its jobs in the machine queue, polled every few minutes and announced once
        per item (persisted), even when already true at the start of the wait."""
        if not args.owner:
            return
        if every('cloud', cloud.CLOUD_POLL_S):
            found.add('cloud', lambda: cloud.cloud_events(project))
        if args.guard and every('backlog', cloud.CLOUD_POLL_S):
            found.add('backlog', lambda: backlog_lines(project))
        if every('askdue', askdue.ASKDUE_POLL_S):
            found.add('askdue', lambda: askdue_lines(project))
        if every('unshown', UNSHOWN_POLL_S):
            found.add('unshown', lambda: unshown_lines(project))
        if every('actions', actions.ACTIONS_POLL_S):   # a workflow that runs on its own (option actions_manual_only)
            found.add('actions', lambda: actions.events(project))
        if every('rc', rc.RC_POLL_S):   # a session of the supervision that stays without Remote Control
            found.add('rc', lambda: rc.events(project))
        if every('recycle', recycle.RECYCLE_POLL_S):   # a context worth renewing that nothing holds
            found.add('recycle', lambda: recycle.events(project, args.timeout))
        if settings.REPORTS_ON and every('reports', settings.REPORTS['poll_s']):
            found.add('reportdue', lambda: reportdue_lines(project, args.owner, polled))
        if rows is not None and every('waits', settings.WAITS_POLL_S):
            wait_lines(found, rows)
        if every('heavy', machine_queue.HEAVY_POLL_S):
            found.add('machine_queue', lambda: machine_queue.heavy_events(project, heavy_state()))

    def wait_lines(found, rows):
        """Waits that cannot end well in any session of the project (own subtree of each CLI process), once per
        (wait, step) and again, a step higher, while the wait outlives its announcement. Then the background work: each
        session reviews its own; here only the supervisor's own, what another session left without review, and a session
        whose own thread does nothing but wait."""
        watched = [r for r in rows.values() if r['id'] not in excluded - {args.owner}]

        def snapshot():
            if providers.pause_of(project.get('checkout')):
                return None
            from . import waits   # lazily: the launch gate loads that module on its own
            return waits.snapshot()
        snap = found.run('waits', snapshot)
        if snap is None:
            return
        from . import reviews, stalls, waits
        found.add('waits', lambda: waits.poll(project, args.owner, watched, snap=snap))
        found.add('reviews', lambda: reviews.poll(project, args.owner, watched, snap=snap, ask=heavy_state))
        found.add('stalls', lambda: stalls.poll(project, args.owner, watched, snap=snap, ask=heavy_state))
    answer_source = (None, None)
    answered_memory = {}

    def first_questions():
        """The queue file is resolved once per wait (`project_root` runs git), and whether the questions session was
        busy at the first census, for a change seen by the first poll."""
        nonlocal answer_source
        answer_source = questions_wake.queue_source(project)
        mailbox = (lock_mod.Store().read(project['key']) or {}).get('mailbox')
        answered_memory['busy'] = questions_wake.is_busy(first.get(mailbox) if first and mailbox else None)
    if args.owner:
        rnd.run('answered', first_questions)

    def answered_events(rows):
        """The ANSWERED line of this poll (one at most), from the unfiltered census: the questions session is usually
        in --exclude, and only this event sees past it. Nothing while the project is paused."""
        if not args.owner or providers.pause_of(project.get('checkout')):
            return []
        lock = lock_mod.Store().read(project['key']) or {}
        if lock.get('session_id') != args.owner:
            return []  # a watcher left over from a former owner must not use up the current owner's announcements
        line = questions_wake.answered_line(project['key'], lock.get('mailbox'), rows, answer_source, time.time(),
                                            answered_memory)
        return [line] if line else []

    rows = None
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
        told.after(lambda: apierr_self_mark(project['key'], args.owner, cut[0]))
        try:
            attempt = revival.record_apierr_wake({'sid': args.owner, 'cli': row['cli'], 'cwd': row.get('cwd'),
                                                  'recs': recs, 'cut': cut}, 'watcher')[0]
        except Exception as error:
            detectors.failed(error)
            attempt = 1
        if attempt is None:
            return None   # woken REVIVE_MAX_ATTEMPTS times without progress: the watchdog tells the developer
        return f'APIERR self {cut[1]} {int(now - cut[0])}s'

    def cut_lines():
        # not a quiet level: the supervisor re-arms right after a shared limit, when every child is already cut, and must
        # hear about them then. Once per (id, since). A transient API cut is APIERR, only once the API answers again
        now = time.time()
        plain = [e for e in cut_now if not interrupted.is_transient(e)]
        transient = [e for e in cut_now if interrupted.is_transient(e) and not revival.is_questions_title(e.get('title'))]
        if transient and api_back():
            plain += [dict(e, line=f'APIERR {e["id"]} {e["error"]} {int(now - e["since"])}s') for e in transient]
        return interrupted.announce_cuts(project['key'], plain)

    def verdict_lines(found):
        # a child that answered «Sí, puedes cerrar» is announced at once, in any phase and even when it said so before
        # the wait started (not a quiet level); once per (id, verdict time)
        before = len(found.lines)
        found.add('closable', lambda: sorted(verdicts.announce_verdicts(project['key'], verdict_now)))
        said = {line.split(' ')[1] for line in found.lines[before:]}
        found.lines[:before] = [e for e in found.lines[:before]
                                if not (e.startswith('CLOSABLE ') and e.split(' ')[1] in said)]

    def session_events(found, rows):
        """Everything this census says about the sessions."""
        due = found.run('closable', lambda: closable_cache(rows), {}) if args.owner else {}
        after = visible(rows)
        found.add('changes', lambda: change_lines(before, after))
        found.add('hung', lambda: hung_lines(after, quiet, args.hung_after))
        current = {**levels(found, rows, after, time.time(), args), **due}
        quiet_levels.intersection_update(current)  # a condition that went away may fire again later
        found.lines.extend(line for key, line in current.items()
                           if key not in quiet_levels and key[0] not in ('NOWAKE', *conditions.STANDING))
        silent_once(found, project['key'], current, after)
        stand(found, project['key'], args.owner, current, after)
        if args.owner and cut_now:
            found.add('cuts', cut_lines)
        if args.owner and verdict_now:
            verdict_lines(found)
        if not args.guard:
            found.add('allidle', lambda: all_idle(after))

    def poll(found):
        """One look at everything; the lines that may wake this supervisor."""
        found.add('cuts', lambda: self_apierr(rows, time.time()) if rows is not None else None)
        if rows is not None and before is None:
            current = baseline(rows, found)   # the first census that could be read: nothing is new against it
            stand(found, project['key'], args.owner, current, before)
        elif rows is not None:
            session_events(found, rows)
        machine_events(found, rows)
        heads_now = found.run('refs', heads)
        if heads_now is not None and heads_before is not None:
            found.add('refs', lambda: [f'REF {name} {(heads_before[name] or "-")[:8]}->{(heads_now[name] or "-")[:8]}'
                                       for name in refs if heads_now[name] != heads_before[name]])
        if rows is not None:
            found.add('answered', lambda: answered_events(rows))
        events = found.finish()
        return [e for e in events if e.split(' ', 1)[0] in GUARD_EVENTS] if args.guard else events

    late = unwritable(rnd)   # everything is due in such a wait
    ready = os.environ.get('SUPERVISOR_WAIT_READY')
    if ready:  # tests: the first snapshot is taken, so a change made from now on is an event
        open(ready, 'w').close()
    hold = os.environ.get('SUPERVISOR_WAIT_HOLD')
    while hold and os.path.exists(hold) and time.monotonic() < deadline:
        time.sleep(0.02)  # tests: several changes made after the first snapshot are seen in one poll, not half of them
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 and not late:
            if rnd:
                deliver(rnd, rnd.finish())   # no poll was reached: still told
            emit(f'TIMEOUT {tick(args.timeout)}s')
            return 0
        time.sleep(max(0.0, min(poll_pause(late, args.interval), remaining)))
        late = False
        rnd = rnd or detectors.Round(project['key'], args.owner)
        if rnd.run('fallback', lambda: hold_while_fallback(project, args.interval, args.owner)):
            return 0
        if args.owner and time.monotonic() - last_beat >= args.beat_every:
            rnd.run('beat', lambda: lock_mod.beat_owner(project, args.owner))
            last_beat = time.monotonic()
        if state_lines(rnd):
            return 0
        reach['last'], reach['ok'] = bool(reach['ok']), None
        rnd.run('reports_session', hide_reports_session)
        rows = rnd.run('census', everyone)
        events = poll(rnd)
        if events:
            deliver(rnd, events)
            return 0
        rnd = None
