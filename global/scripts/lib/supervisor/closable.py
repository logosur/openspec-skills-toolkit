"""Finished sessions to close: report, holds, cache and Stop block."""
import glob
import json
import os
import time
from datetime import datetime

from . import askdue, census, closing, human_turns, interrupted, kinds, lock as lock_mod, projects, providers, settings, subprojects, transcripts, unshown, usage_role, util, verdicts


# ---------------------------------------------------------------- finished sessions (F4b, mechanical)
# Left to judgment, finished sessions stay open: an old registry line, a label nobody re-checks, a child kept "waiting
# for another piece". `closable` decides it from facts, and the Stop hook enforces it.
CLOSE_IDLE_S = 7200          # quiet for 2 h with nothing of its own running: finished, whoever opened it
SUBAGENT_RECENT_S = 600      # a subagent transcript written this recently means the session is still working
HOLD_DEFAULT_H, HOLD_MAX_H = 6, 12
CLOSABLE_CACHE_FRESH_S = 1200
CLOSABLE_BLOCK_EVERY_S = 600


def background_work(pid, kids):
    """pid of a Bash-tool command or heavy-job still running under the CLI process `pid`, or None."""
    stack, seen = list(kids.get(pid, [])), set()
    while stack:
        child = stack.pop()
        if child in seen:
            continue
        seen.add(child)
        try:
            with open(f'/proc/{child}/cmdline', 'rb') as fh:
                argv = fh.read()
        except OSError:
            continue
        if b'shell-snapshots' in argv or b'heavy-job' in argv:
            return child
        stack.extend(kids.get(child, []))
    return None


def holds_path(key):
    return os.path.join(util.home(), 'holds', key + '.json')


def read_holds(key, now=None, expired=False):
    """Holds of a lock: {target id: {reason, until, by, first_epoch, renewals}}; expired ones are dropped unless
    `expired` (cmd_hold keeps them for a while so a re-hold does not reset first_epoch)."""
    now = time.time() if now is None else now
    try:
        with open(holds_path(key)) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items()
            if isinstance(v, dict) and (expired or (util.num(v.get('until_epoch')) or 0) > now)}


HOLD_HISTORY_S = 48 * 3600  # an expired hold is remembered this long: holding it again counts as a renewal


def holds_for(project, now):
    """The holds that park a session in this view (`subprojects.scope_keys`)."""
    found = {}
    for key in subprojects.scope_keys(project):
        found.update(read_holds(key, now))
    return found


# ---------------------------------------------------------------- what a session's work says about closing it (H14)
KEEP, ENDED = 'keep', 'ended'     # never a candidate for now; a candidate without waiting CLOSE_IDLE_S
UNREADABLE = 'unreadable'


def queue_items(project):
    """The items of the project's question queue, None on a machine without ask-queue, UNREADABLE when it cannot be
    told."""
    try:
        queue = providers.ask_queue_module()
    except FileNotFoundError:
        return None
    except Exception:  # pylint: disable=broad-except
        return UNREADABLE
    try:
        return queue.read_items(queue.queue_path(queue.project_root(project['checkout'])))
    except Exception:  # pylint: disable=broad-except
        return UNREADABLE


def asked_in(items, r, ids):
    """The ids of the questions shown to him in that session that still hold it: until its clock passes, unless its dialog is
    gone; after it, only with its dialog there and nothing done since. Without it, the question goes on by its own clock."""
    def holds(i):
        if i.get('status') == 'asked' and not providers.ask_queue_module().clock_passed(i):
            return on_screen(r, i.get('asked_ts')) is not False
        since = i.get({'asked': 'asked_ts', 'open': 'asked_lost_ts'}.get(i.get('status')))
        return bool(since and on_screen(r, since, True))
    return [str(i.get('id')) for i in items or ()
            if (i.get('asked_to') in ids or not i.get('asked_to') and {i.get('session'), i.get('host_session')} & ids) and holds(i)]


def on_screen(r, since, idle=False):
    """Whether a dialog opened in a session from `since` on is still before him; None when it opened none that can be seen. With
    `idle`, one without a result counts only if the session did nothing after it: a switch of account leaves it like that."""
    from . import recycle
    if not r['live']:
        return False
    path = transcripts.session_files(r.get('cli'), r.get('cwd'))[0] if r.get('cli') else None
    found = recycle.dialogs(path, (util.parse_ts(since) or 0) - 1)
    return any(found.values()) and not (idle and recycle.went_on(path)) if found else None


def driven(r, now):
    """Why it is his for now: he typed in it less than presence_min ago, or that cannot be told. '' otherwise."""
    path = transcripts.session_files(r.get('cli'), r.get('cwd'))[0] if r.get('cli') else None
    if not path:
        return ''
    try:
        seen = human_turns.human_seen_since(path, now - settings.PRESENCE_MIN * 60)
    except TimeoutError:
        return 'not known: its conversation could not be read in time'
    except (OSError, ValueError) as err:       # the rest of the project goes on
        return f'not known: its conversation cannot be read ({type(err).__name__})'
    return f'he typed in it less than {settings.PRESENCE_MIN} min ago' if seen else ''


def mission_standing(r, key, idle):
    """(state, words) of the mission the session carries: (None, None) without one."""
    from . import mission_progress, missions
    try:
        found = [missions.for_session(key, one) for one in (r.get('id'), r.get('cli'))]
    except missions.MissionError:
        return KEEP, 'not known: a mission record cannot be read'
    rec = next((one for one in found if one), None)
    if not rec:
        return None, None
    name, state = rec.get('id'), rec.get('state')
    if state == 'done':
        return KEEP, f'its mission {name} is done: close it first (mission close)'
    if state == 'closed':
        tree = rec.get('worktree')
        if tree and tree != rec.get('repo') and os.path.isdir(tree):
            shown = projects.git(['status', '--porcelain'], tree)
            if shown is None:
                return KEEP, f'not known: the worktree of mission {name} cannot be read'
            if shown.strip():
                names = ', '.join(os.path.basename(line.split()[-1]) for line in shown.splitlines()[:3])
                return KEEP, f'unsaved work in the worktree of mission {name} ({names})'
        return ENDED, 'misión cerrada'
    if state == 'open' and rec.get('kind') == missions.ANSWER:
        if r['live'] and (idle is None or idle < settings.PRESENCE_MIN * 60):
            return KEEP, None
        wrong = mission_progress.missing(rec)
        if not wrong:
            return ENDED, 'pregunta contestada'
        return KEEP, f'its question {name} still lacks: {"; ".join(wrong)}'
    return KEEP, None


def standing(r, project, items, idle):
    """(state, words): what closing must know of a session beyond how quiet it is."""
    ids = {one for one in (r.get('id'), r.get('cli')) if one}
    if items == UNREADABLE:
        return KEEP, 'not known: the question queue cannot be read'
    asked = asked_in(items, r, ids)
    if asked:
        return KEEP, f'question {", ".join(asked)} was asked in it and has no answer'
    return mission_standing(r, project.get('base_key', project['key']), idle)


def former_carriers(key):
    """The sessions that a mission had and has no longer."""
    from . import missions
    records = missions.all(key)
    former = {one.get('id') for rec in records for one in rec.get('past_carriers') or ()}
    return former - {(missions.carrier_of(rec) or {}).get('id') for rec in records}


def replaced(r, key, former):
    """True when another session does its work now (H18): the carrier of a mission, a supervisor or a helper."""
    return bool(kinds.ids_of(r) & former) or kinds.role(r, key).name == kinds.REPLACED


def only_watchers(pid, kids):
    """True when all that runs under the session's process is the wait of its watcher."""
    stack, seen, found = list(kids.get(pid, [])), set(), []
    while stack:
        child = stack.pop()
        if child in seen:
            continue
        seen.add(child)
        stack.extend(kids.get(child, []))
        try:
            with open(f'/proc/{child}/cmdline', 'rb') as fh:
                argv = fh.read()
        except OSError:
            continue
        if b'shell-snapshots' in argv or b'heavy-job' in argv:
            found.append(b'supervisor-lock' in argv and b'wait' in argv and b'heavy-job' not in argv)
    return bool(found) and all(found)


def closable_report(project, owner, rows=None, kids=None, now=None, budget_s=None, kept=None):
    """(candidates, held, working, cut): sessions of the project that F4b must close now, oldest first.

    A candidate is any non-archived app session (census.is_app_session) except the lock owner and its questions
    session (by lock field or title) that is not busy, not awaiting the developer, has no Bash/heavy-job process
    running under its CLI process, no subagent transcript written in the last 10 min, and has been quiet for
    CLOSE_IDLE_S, or has no process at all. `held` are candidates the owner parked with `hold` (reason and expiry);
    `working` the quiet ones that still run something of their own (for the report). `cut` are sessions whose last
    record is an API error: not finished, never candidates (entries {id, title, idle_s, reason: limit|api, since,
    text}); a held one is in `held`.
    While the project has deliverables nobody has shown the developer (`unshown`), there are no candidates at all.
    A session whose last message is the /cierra-sesion verdict «Sí, puedes cerrar» is a candidate at once, whatever
    its idle time, and a hold does not park it (entry `verdict`: when it said so).

    `budget_s` bounds the time classifying the waits of all the sessions may take (a Stop hook passes one): past it a
    session with commands running counts as working, never as stuck, so it is not closed on a guess (review m5)."""
    now = time.time() if now is None else now
    from . import own_sessions
    rows = census.collect_sessions(project, False, {}) if rows is None else rows
    ports = own_sessions.Ports(census, lock_mod, projects, closing, human_turns)
    rows = own_sessions.with_children(ports, project, list(rows))
    kids = census.children_map() if kids is None else kids
    pids = {}
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if isinstance(rec.get('sessionId'), str) and census.pid_alive(rec.get('pid')):
            pids[rec['sessionId']] = rec['pid']
    holds = holds_for(project, now)
    mine = {i for i in ((owner or {}).get('session_id'),) if i}
    candidates, held, working, cut = [], [], [], []
    scan = {}
    other = closing.other_supervision(project)
    items = queue_items(project)
    root = subprojects.whole_project(project)
    base = project.get('base_key', project['key'])
    former = former_carriers(base)
    supervising = [l for l in lock_mod.all_lock_files() if lock_mod.base_key_of(l) == base and l.get('subproject')
                   and lock_mod.lock_still_supervises(l)] if root else []

    def stuck_on(cli_pid):
        """The dead waits when every command alive under the CLI process is one (design D10), else None. One /proc pass
        per report, taken when the first session with commands needs it."""
        from . import waits   # lazily: the module reads /proc only when it is used
        if not scan:
            snap = waits.snapshot()
            scan.update(snap=snap, env=waits.Env(snap, now, budget_s=budget_s))
        return waits.stuck_waits(cli_pid, scan['snap'], scan['env'])

    by_switch = providers.switch_cuts()
    for r in rows:
        if not census.is_app_session(r) or r['id'] in mine or r.get('cli') in mine or usage_role.is_usage_row(r):
            continue
        if r['live'] and (r.get('status') not in (None, 'idle') or r.get('awaiting')):
            continue
        foreign = closing.is_other_supervision_row(r, other)
        gone = (root or not foreign) and replaced(r, base, former)
        first, ended = None, None
        if gone:
            if r['live'] and (r.get('idle_s') is None or r.get('idle_s') < settings.PRESENCE_MIN * 60):
                continue
            ended = 'reemplazada'
        else:
            box = next((l for l in (owner, *other[2]) if l and closing.is_mailbox_row(r, l)), None)
            if box:
                # the questions session is archived like any other once its queue has nothing to ask (H19)
                if not isinstance(items, list) or any(askdue.still_to_ask(i) and (
                        not box.get('subproject') or i.get('subproject') == box['subproject']) for i in items):
                    continue
            elif closing.is_helper_row(r, owner):
                continue
            elif foreign:
                if not root:
                    continue
                # a scope's supervisor is nobody's while it holds the lock of an open mission; otherwise the root's
                lock = next((l for l in supervising if l.get('session_id') in kinds.ids_of(r)), None)
                if lock:
                    if mission_standing(r, base, r.get('idle_s'))[0] != ENDED:
                        continue
                    first = 'end its lock first: release --handover'
                elif any(closing.is_helper_row(r, l) for l in supervising):
                    continue
        idle = r.get('idle_s')
        retired = closing.retired_role(r, owner)   # a helper whose role is off here: close it, never resume it
        stop = None if retired else interrupted.cut_info(r) or by_switch.get(r['id'])
        if stop and r.get('child_of'):
            continue        # resuming it would be writing to another folder
        verdict = None if stop else verdicts.close_verdict(r)
        state, words = (None, None) if stop else (ENDED, ended) if ended else standing(r, project, items, idle)
        if not stop and not verdict and not words and r['live'] and (idle is None or idle < CLOSE_IDLE_S):
            continue
        entry = {'id': r['id'], 'title': r.get('title') or '-', 'idle_s': idle,
                 'reason': 'dijo «Sí, puedes cerrar»' if verdict else ('ociosa' if r['live'] else 'sin proceso')}
        if retired:
            entry['reason'] = closing.RETIRED_WORDS[retired]
        if state == ENDED:
            entry['reason'] = words
        if r.get('child_of'):
            entry['child_of'] = r['child_of']
            first = first or 'launched in another folder: look and close only, nothing is written to it'
        if first:
            entry['first'] = first
        if verdict:
            entry['verdict'] = verdict['since']
        pid = pids.get(r.get('cli'))
        bg = background_work(pid, kids) if pid else None
        subs = transcripts.session_files(r.get('cli'), r.get('cwd'))[1] if r.get('cli') else []
        busy_subagent = any(now - util.file_mtime(p) < SUBAGENT_RECENT_S for p in subs)
        dead = stuck_on(pid) if bg and not busy_subagent and not stop else None
        if dead and verdict:
            entry['reason'] = 'deadwait'   # finished: the leftover loop is not work, the closing session reads its text
            bg = None
        elif dead:
            working.append(dict(entry, pid=dead[0]['pid'], stuck={'class': dead[0]['class'], 'pid': dead[0]['pid'],
                                                                   'proof': dead[0]['proof']}))
            continue
        if bg and state == ENDED and not busy_subagent and only_watchers(pid, kids):
            entry['first'], bg = 'end its watcher first', None
        if bg or busy_subagent:
            working.append(dict(entry, pid=bg))
            continue
        hold = holds.get(r['id'])
        fell = hold and own_sessions.hold_fell(providers, human_turns, r, hold)
        if fell:
            entry.update(hold_fell=fell, reason=f'{entry["reason"]}; {fell}')
            hold = None
        if verdict and (settings.ARCHIVE_PREAUTHORISED or not settings.archive_queued(hold)):
            hold = None   # a verdict is the end of the work: only a queued archiving decision parks it
        if hold:
            held.append(dict(entry, hold=hold))
            continue
        if stop:
            cut.append({'id': r['id'], 'title': entry['title'], 'idle_s': idle, **stop})
            continue
        why = words if state == KEEP else driven(r, now)
        if state == KEEP or why:
            if why and kept is not None:
                kept.append(dict(entry, why=why))
            continue
        candidates.append(entry)
    key = lambda e: -(e['idle_s'] or 0)
    hooked = budget_s is not None   # a Stop hook has a few seconds: it trusts what the watcher found, or lets it pass
    if candidates and unshown.blocking(project, budget_s=1.5 if hooked else 8, ttl_s=unshown.gate_ttl() if hooked else None):
        candidates = []   # a result the developer has not been shown is not closed behind him: `HOLD-UNSHOWN` says it
    return sorted(candidates, key=key), sorted(held, key=key), working, sorted(cut, key=lambda e: e['since'])


def cmd_closable(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    with lock_mod.Store() as store:
        owner = store.read(project['key'])
    kept = []
    candidates, held, working, cut = closable_report(project, owner, kept=kept)
    pending = unshown.blocking(project)
    if args.json:
        print(json.dumps({'key': project['key'], 'closable': candidates, 'held': held, 'working': working, 'cut': cut,
                          'unshown': pending, **({'kept': kept} if kept else {})}, indent=2))
        return 0
    for e in pending:
        print(unshown.hold_line(e))
    for e in cut:
        print(f'CUT {e["id"]} {e["reason"]} desde {time.strftime("%H:%M", time.localtime(e["since"]))}: '
              f'{"la cortó un cambio de cuenta: decide si la reanudas" if e["reason"] == "switch" else "reanudar, no cerrar"} | {e["title"]}')
    from . import work_role_cmd   # lazily: only this listing needs it
    for e in candidates:
        owed = work_role_cmd.owed(e['id'], project['checkout'])
        notes = ''.join(f' | {note}' for note in (owed, e.get('first')) if note)
        print(f'CLOSABLE {e["id"]} {e["reason"]} {util.hours(e["idle_s"])} | {e["title"]}{notes}')
    for e in held:
        hold = e['hold']
        since = util.num(hold.get('first_epoch'))
        age = (f', aparcada desde hace {util.hours(time.time() - since)}'
               f'{", " + str(hold.get("renewals")) + " renovaciones" if hold.get("renewals") else ""}') if since else ''
        print(f'HOLD {e["id"]} hasta {hold.get("until") or "-"}{age}: {hold.get("reason")} | {e["title"]}')
    for e in working:
        if e.get('stuck'):
            print(f'STUCK {e["id"]} {e["stuck"]["class"]} pid={e["stuck"]["pid"]} quieta {util.hours(e["idle_s"])}: solo '
                  f'tiene esperas muertas ({e["stuck"]["proof"]}); no ha leído su resultado, no se cierra | {e["title"]}')
            continue
        print(f'WORKING {e["id"]} quieta {util.hours(e["idle_s"])} pero con trabajo propio en marcha'
              f'{" (pid " + str(e["pid"]) + ")" if e.get("pid") else " (subagente)"} | {e["title"]}')
    for e in kept:
        print(f'KEPT {e["id"]} {e["why"]} | {e["title"]}')
    stuck = sum(1 for e in working if e.get('stuck'))
    print(f'closable: {len(candidates)} to close now (F4b), {len(held)} on hold, {len(working) - stuck} quiet but working, '
          f'{stuck} stuck on dead waits, {len(cut)} cut (resume, never close)')
    return 0


def disk_print(cwd):
    """What is on disk in the checkout of a session, to tell whether anything new came of a hold. None: not known."""
    if not cwd or not os.path.isdir(cwd):
        return None
    head, status = projects.git(['rev-parse', 'HEAD'], cwd), projects.git(['status', '--porcelain'], cwd)
    return None if head is None or status is None else f'{head}\n{status}'


def cmd_hold(args):
    """Owner only: park one finished session for a while, with the written rule that forbids closing it."""
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    if not args.clear and not (args.reason or '').strip():
        util.die('--reason is required: the written rule or fact that forbids closing this session now', 2)
    from . import own_sessions
    if not args.clear and own_sessions.refused_hold(providers, args.reason):
        util.die(own_sessions.refused_hold(providers, args.reason), 2)
    if not args.clear and verdicts._RE_REMOTE_CONTROL.search(args.reason):
        util.die('Remote Control no es motivo para aparcar una sesión: puede estar encendido en casi todas sin que el '
                 'desarrollador lo pida, y no impide cerrarla.'
                 + (' Archívala con archive_session.' if settings.ARCHIVE_PREAUTHORISED else
                    ' Si archivarla espera autorización, regístralo en ask-queue y aparca con ese motivo.'), 2)
    row = None
    if not args.clear:
        rows = own_sessions.with_children(own_sessions.Ports(census, lock_mod, projects, closing), project,
                                          census.collect_sessions(project, False, {}))
        row = next((r for r in rows if args.target in (r['id'], r.get('cli'))), None)
        if row and verdicts.close_verdict(row) and settings.ARCHIVE_PREAUTHORISED:
            util.die(f'«{row.get("title") or args.target}» ya contestó «Sí, puedes cerrar» a /cierra-sesion: se archiva '
                     f'ahora con archive_session, no se aparca: ese veredicto es el final de su trabajo.', 2)
        if row and verdicts.close_verdict(row) and settings.QUEUED_MARK not in args.reason:
            util.die(f'«{row.get("title") or args.target}» ya contestó «Sí, puedes cerrar» a /cierra-sesion. Archivarla '
                     f'necesita la autorización escrita del desarrollador o de una regla del proyecto: registra la '
                     f'decisión con ask-queue add y apárcala con --reason "ask-queue <id>: …".', 2)
    hours_ = min(max(float(args.hours or HOLD_DEFAULT_H), 0.25), HOLD_MAX_H)
    with lock_mod.Store() as store:
        owner = store.read(project['key'])
        if not closing.acts_for(owner, args.session):
            return lock_mod.not_owner(project['key'])
        path = holds_path(project['key'])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        now = time.time()
        data = {k: v for k, v in read_holds(project['key'], now, expired=True).items()
                if (util.num(v.get('until_epoch')) or 0) > now - HOLD_HISTORY_S}
        if args.clear:
            data.pop(args.target, None)
            word = 'UNHELD'
        else:
            # a hold renewed every 12 h would keep a session open for ever; keep when it started and how often it was
            # renewed, so `closable` and the round report show it
            prev = data.get(args.target) or {}
            seen, reason = disk_print((row or {}).get('cwd')), args.reason.strip()
            same = (int(util.num(prev.get('same')) or 0) + 1
                    if seen is not None and (prev.get('print'), prev.get('reason')) == (seen, reason) else 1)
            if same > 2 and settings.QUEUED_MARK not in reason:
                util.die(f'held twice already for this reason and there is nothing new on disk: {args.target} is not '
                         f'parked a third time. Close it, or say what changed.', 3)
            until = now + hours_ * 3600
            data[args.target] = {'reason': args.reason.strip(), 'by': args.session, 'until_epoch': until,
                                 'until': datetime.fromtimestamp(until).astimezone().isoformat(timespec='minutes'),
                                 'first_epoch': util.num(prev.get('first_epoch')) or now, 'at_epoch': now,
                                 'renewals': int(util.num(prev.get('renewals')) or 0) + 1 if prev else 0,
                                 'print': seen, 'same': same}
            word = 'HELD'
        tmp = path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    extra = ''
    if not args.clear:
        hold = data[args.target]
        extra = f' until {hold["until"]}'
        if hold['renewals']:
            extra += (f' (renewal {hold["renewals"]}, held since {util.hours(time.time() - hold["first_epoch"])} ago: '
                      f'say why it is still not closable in the round report)')
    print(f'{word} {args.target}{extra}')
    return 0


def closable_cache_path(key):
    return os.path.join(util.home(), 'closable', key + '.json')


def write_closable_cache(project, owner_id, rows):
    """Called by `wait --owner` each round (its census is already read, with the json memo): the Stop hook only
    reads this file, so the check costs the hook nothing. Returns (candidates, resumable cut sessions); the cache holds
    both, so the hook never asks the network."""
    with lock_mod.Store() as store:
        owner = store.read(project['key'])
    candidates, _, _, cut = closable_report(project, owner, rows=list(rows))
    cuts = interrupted.resumable_cuts(cut)
    path = closable_cache_path(project['key'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + f'.{os.getpid()}.tmp'
    with open(tmp, 'w') as fh:
        json.dump({'time': time.time(), 'owner': owner_id, 'closable': candidates, 'cut': cuts}, fh)
    os.replace(tmp, path)
    return candidates, cuts


def read_closable_cache(key, local):
    """The cache `wait --owner` wrote for this lock, or None when it is missing, older than CLOSABLE_CACHE_FRESH_S or
    written by a previous owner's watcher (reclaim: this owner's own `wait` rewrites it within a round)."""
    try:
        with open(closable_cache_path(key)) as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(cache, dict) or time.time() - (util.num(cache.get('time')) or 0) > CLOSABLE_CACHE_FRESH_S:
        return None
    return cache if cache.get('owner') == local else None


def closable_block(owner, local):
    """Stop-hook reason for the oldest finished session still open, or ''. Reads the cache written by `wait`;
    re-checks holds and the app's archived flag; at most one block per CLOSABLE_BLOCK_EVERY_S per lock. Without the
    developer's written authorisation to archive (config archive_preauthorised) it asks to queue the decision and park
    the session, which ends the block: it never demands what the supervisor may not do."""
    key = owner.get('key')
    cache = read_closable_cache(key, local)
    if cache is None:
        return ''
    stamp = os.path.join(util.home(), 'closable', key + '.blocked')
    if time.time() - util.file_mtime(stamp) < CLOSABLE_BLOCK_EVERY_S:
        return ''
    holds = read_holds(key)
    pending = []
    for e in cache.get('closable') or []:
        if not isinstance(e, dict):
            continue
        if e.get('id') in holds and not e.get('hold_fell') and (not e.get('verdict') or (not settings.ARCHIVE_PREAUTHORISED
                                                               and settings.archive_queued(holds[e.get('id')]))):
            continue
        recs = list(census.read_json_files(os.path.join(os.path.dirname(census.app_glob()), glob.escape(str(e.get('id'))) + '.json')))
        if any(rec.get('isArchived') for rec in recs):
            continue
        pending.append(e)
    if not pending:
        return ''
    open(stamp, 'w').close()
    pending.sort(key=lambda e: 0 if e.get('verdict') else 1)  # a session that already said it is done goes first
    e = pending[0]
    if e.get('child_of'):
        return (f'Antes de terminar el turno: «{e.get("title")}» ({e.get("id")}) la lanzó una sesión de {owner.get("project")} en '
                f'otra carpeta, sin supervisora propia, y ya no hace nada. Comprueba en disco que lo suyo está guardado y '
                f'archívala con archive_session (archivar se deshace); no se le escribe.')
    queue = (f'registra la decisión con `~/.claude/scripts/ask-queue add --project "$PWD" --question "¿Archivo la sesión '
             f'«{e.get("title")}»?" --default "No archivarla" --default-kind not-done --why … --blocks "nada: solo su archivado"` y apárcala con '
             f'~/.claude/scripts/supervisor-lock hold --session {local} --target {e.get("id")} --reason "ask-queue <id>: '
             f'espera autorización" --hours <hasta {HOLD_MAX_H}>')
    if e.get('verdict'):
        more = (f' Quedan {len(pending) - 1} más; `~/.claude/scripts/supervisor-lock closable` las lista.'
                if len(pending) > 1 else '')
        if not settings.ARCHIVE_PREAUTHORISED:
            return (f'Antes de terminar el turno: «{e.get("title")}» ({e.get("id")}) de {owner.get("project")} ya '
                    f'contestó «Sí, puedes cerrar» a /cierra-sesion. Archivarla necesita la autorización escrita del '
                    f'desarrollador o de una regla del proyecto, y no consta: no la archives. Comprueba en disco que su '
                    f'trabajo está publicado y es recuperable, {queue}. Con eso el turno puede terminar.{more}')
        return (f'Antes de terminar el turno, archiva «{e.get("title")}» ({e.get("id")}) de {owner.get("project")}: ya '
                f'contestó «Sí, puedes cerrar» a /cierra-sesion. Archívala ahora con archive_session y anótala ARCHIVED '
                f'en Liberaciones; no le mandes otro /cierra-sesion ni la aparques. Remote Control activo no es motivo '
                f'para dejarla abierta, y su archivado no va a la tanda final: ese veredicto es el final de su trabajo, '
                f'y una sesión que lo ha dado y sigue abierta solo estorba.{more}')
    more = (f' Quedan {len(pending) - 1} más; `~/.claude/scripts/supervisor-lock closable` las lista (una por turno, '
            f'sin ráfagas).') if len(pending) > 1 else ''
    if not settings.ARCHIVE_PREAUTHORISED:
        return (f'Antes de terminar el turno, revisa una sesión terminada de {owner.get("project")}: «{e.get("title")}» '
                f'({e.get("id")}), {e.get("reason")} desde hace {util.hours(e.get("idle_s"))} y sin nada suyo en marcha. '
                f'Hazlo por F4b: comprueba en disco que lo suyo está publicado y es recuperable y mándale `/cierra-sesion` '
                f'(si no tiene proceso, haz tú esas comprobaciones en disco). Archivarla necesita la autorización escrita '
                f'del desarrollador o de una regla del proyecto: si no consta, {queue}. Si una regla escrita impide '
                f'cerrarla ahora: ~/.claude/scripts/supervisor-lock hold --session {local} --target {e.get("id")} '
                f'--reason "<regla y motivo>" --hours <hasta {HOLD_MAX_H}>.{more}')
    return (f'Antes de terminar el turno, cierra una sesión terminada de {owner.get("project")}: «{e.get("title")}» '
            f'({e.get("id")}), {e.get("reason")} desde hace {util.hours(e.get("idle_s"))} y sin nada suyo en marcha. '
            f'Toda sesión del proyecto que ha terminado se cierra y se archiva, la abriera quien la abriera: abierta solo '
            f'ocupa memoria y atención. '
            f'Hazlo por F4b: comprueba en disco que lo suyo está publicado; mándale `/cierra-sesion` (si no tiene '
            f'proceso, haz tú esas comprobaciones en disco); con «Sí, puedes cerrar», archívala con archive_session y '
            f'anótala ARCHIVED en Liberaciones. Esperar a otra pieza no es motivo para dejarla abierta: pasa lo que le '
            f'quede a Trabajo en vuelo sin dueño, con su brief, para otra sesión cuando se desbloquee, y díselo en el '
            f'mensaje de /cierra-sesion. Una línea antigua del registro («nada se archiva sin que el desarrollador lo '
            f'elija», «no se toca», un ON HOLD sin motivo vigente) no cuenta: corrígela. Solo si una regla escrita impide '
            f'cerrarla ahora: ~/.claude/scripts/supervisor-lock hold --session {local} --target {e.get("id")} '
            f'--reason "<regla y motivo>" --hours <hasta {HOLD_MAX_H}>.{more}')