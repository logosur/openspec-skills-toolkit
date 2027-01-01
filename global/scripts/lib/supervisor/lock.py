"""The lock of a project: one supervisor, its heartbeat, its release and its listing."""
import fcntl
import glob
import json
import os
import socket
import sys
import time
from datetime import datetime

from . import census, lint, projects, providers, session_roles, settings, subprojects, util, workmode
from helper_policy import CLOSER, REPORTS, enabled as helper_on   # scripts/lib: settings puts it on the path


TTL = {'running': 1800, 'paused': 7200}


# ---------------------------------------------------------------- lock storage

class Store:
    """Exclusive flock on <home>/.flock for the whole read-modify-write."""

    def __enter__(self):
        os.makedirs(os.path.join(util.home(), 'locks'), exist_ok=True)
        self.fh = open(os.path.join(util.home(), '.flock'), 'w')
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()

    @staticmethod
    def path(key):
        return os.path.join(util.home(), 'locks', key + '.json')

    def read(self, key):
        try:
            with open(self.path(key)) as fh:
                return json.load(fh)
        except (FileNotFoundError, ValueError):
            return None

    def write(self, key, owner):
        path = self.path(key)
        tmp = path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(owner, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, path)

    def delete(self, key):
        try:
            os.remove(self.path(key))
        except FileNotFoundError:
            pass


def is_stale(owner):
    return util.age_seconds(owner.get('heartbeat')) > TTL.get(owner.get('state'), TTL['running'])


def subproject_of(owner):
    """None for main, including legacy records with no scope field; otherwise the declared id."""
    return owner.get('subproject') if isinstance(owner, dict) else None


def new_owner(project, args, **extra):
    stamp = util.now_iso()
    owner = {
        'key': project['key'], 'project': project['name'], 'checkout': project['checkout'],
        'common_dir': project['common_dir'], 'session_id': args.session,
        'title': args.title or settings.supervisor_title(project['name'], subprojects.scope_label(project)),
        'host': socket.gethostname(), 'registry': args.registry or project['registry_dir'],
        'state': 'running', 'phase': '', 'round': 0, 'started': stamp, 'heartbeat': stamp,
    }
    # No `skill_seen` here: taking the lock does not mean the skill was read. Only `beat --skill-seen` records it.
    if 'subproject' in project:
        owner['subproject'] = project['subproject']
    owner.update(extra)
    return owner


def stamp_host(owner):
    """Name the machine the lock's owner works on now: a supervision can move to another one, and `app-relaunch` ignores
    the locks that name another host. Only for the owner's own resume and heartbeats; a standby machine writes none."""
    if not providers.machine_standby():
        owner['host'] = socket.gethostname()


def status_word(owner):
    return 'STALE' if is_stale(owner) else 'HELD'


NO_MAILBOX_FLAG = 'SIN SESIÓN DE PREGUNTAS'
NO_MAILBOX_GRACE_S = 600     # a young lock still has time to open and register its questions session
NO_MAILBOX_ALERT_EVERY_S = 3600  # one desktop alert per lock and hour


def lacks_mailbox(owner):
    """True for a running supervision that has not registered its questions session (`beat --mailbox`) and has something to
    ask in one (H19)."""
    if owner.get('state') != 'running' or owner.get('mailbox'):
        return False
    from . import askdue     # lazily: askdue imports this module
    return not askdue.nothing_to_ask(owner)


NO_REPORTS_FLAG = 'SIN SESIÓN DE INFORMES'


def lacks_reports(owner):
    """True for a running supervision of an active project that has no registered, live reports session (the detector
    lives in `reports`; this wrapper keeps `lock` free of an import cycle)."""
    if not settings.REPORTS_ON:
        return False
    from . import reports
    return reports.lacks_reports(owner)


SCOPE_LOST_FLAG = 'SCOPE-LOST'


def base_key_of(owner):
    """The repository key of a lock: the work mode is per repository, so a subproject lock (`<key>--<id>`) reads and
    sets it under the key without the scope."""
    key = owner.get('key')
    sub = owner.get('subproject')
    suffix = f'--{sub}' if sub else None
    return key[:-len(suffix)] if suffix and isinstance(key, str) and key.endswith(suffix) else key


def repository_of(cwd):
    """The repository key of the project in a folder, or None when it is not a repository any more."""
    try:
        return base_key_of(projects.resolve(cwd))
    except (OSError, SystemExit):
        return None


def scope_lost(owner, cache):
    """True for a scoped lock whose repository's `subprojects` declaration no longer validates: every session of the
    repository then reads as main and the lock's scope is gone (the reason is in hook-errors.log). `cache` maps a
    checkout to the answer, so a list asks once per repository."""
    if 'subproject' not in owner or not os.path.isdir(owner.get('checkout') or ''):
        return False
    checkout = owner['checkout']
    if checkout not in cache:
        try:
            cache[checkout] = subprojects.declaration_error(projects.resolve(checkout)) is not None
        except (OSError, SystemExit):
            cache[checkout] = False
    return cache[checkout]


def status_line(owner, with_checkout=False, asking=None):
    """`asking` is the session that asks: the owner reads MINE for its own live lock, never the HELD of «another»."""
    word = status_word(owner)
    if asking and word == 'HELD' and owner.get('session_id') == asking:
        word = 'MINE'
    line = (f'{word} {owner["key"]} session={owner.get("session_id")} state={owner.get("state")} '
            f'phase={owner.get("phase") or "-"} round={owner.get("round")} '
            f'heartbeat_age_s={util.age_seconds(owner.get("heartbeat"))} title={owner.get("title") or "-"}')
    if 'subproject' in owner:
        line += f' subproject={owner.get("subproject") or "main"}'
    if owner.get('mailbox'):
        line += f' mailbox={owner["mailbox"]}'
    elif lacks_mailbox(owner):
        line += f' {NO_MAILBOX_FLAG}'
    mode = workmode.read_mode(base_key_of(owner)).get('mode') if owner.get('key') else None
    if mode and mode != 'normal':
        line += f' mode={mode}'
    if owner.get('scope_lost'):
        line += f' {SCOPE_LOST_FLAG}'
    if owner.get('reports'):
        line += f' reports={owner["reports"]}'
    line += f' checkout={owner.get("checkout")}' if with_checkout else ''
    return line + (f' {NO_REPORTS_FLAG}' if lacks_reports(owner) else '')


def report_held(owner, always_held=False):
    word = 'HELD' if always_held else status_word(owner)
    print(f'{word} {owner["key"]}')
    print(json.dumps(owner, indent=2, sort_keys=True))
    print(f'heartbeat_age_s={util.age_seconds(owner.get("heartbeat"))}')
    return 3 if word == 'HELD' else 4


def refuse_title(title):
    """Exit code 2 (and a message) when `title` looks like `supervisor-lock` output; None when it is fine or absent."""
    why = util.title_refusal(title) if title else None
    if why:
        print(f'TITLE REFUSED: {why}', file=sys.stderr)
        return 2
    return None


def cmd_acquire(args):
    standby = providers.standby_refusal('acquire')
    if standby:
        return standby
    refused = refuse_title(args.title)
    if refused:
        return refused
    from . import handover   # lazily: it imports modules that import this one
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with Store() as store:
        owner = store.read(project['key'])
        if owner is None:
            refused = handover.acquire_refusal(project)
            if refused:
                print(refused, file=sys.stderr)
                return handover.NO_MISSION
            store.write(project['key'], new_owner(project, args))
            print(f'ACQUIRED {project["key"]}')
            return 0
        if owner.get('session_id') == args.session:
            owner.update(state='running', heartbeat=util.now_iso())
            stamp_host(owner)
            clear_pause(owner)
            if args.title:
                owner['title'] = args.title
            if args.registry:
                owner['registry'] = args.registry
            store.write(project['key'], owner)
            print(f'RESUMED {project["key"]}')
            return 0
        return report_held(owner)


def cmd_reclaim(args):
    standby = providers.standby_refusal('reclaim')
    if standby:
        return standby
    refused = refuse_title(args.title)
    if refused:
        return refused
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with Store() as store:
        owner = store.read(project['key'])
        if owner is not None and owner.get('session_id') != args.from_id:
            return report_held(owner, always_held=True)
        extra = {}
        if owner is not None:
            extra['reclaimed_from'] = {k: owner.get(k) for k in ('session_id', 'heartbeat', 'state', 'registry')}
        store.write(project['key'], new_owner(project, args, **extra))
        print(f'RECLAIMED {project["key"]}')
        return 0


def not_owner(key):
    print(f'NOT OWNER {key}', file=sys.stderr)
    return 5


SKILL_NOT_LOADED = 8   # `beat --skill-seen` without a load of the skill in the session's transcript
PAUSE_REFUSED = 9      # `beat --state paused` without --third-party while the account has usage
HELPER_REFUSED = 10    # `beat --closer|--reports <id>` where that role is off (helper_policy)


# ---------------------------------------------------------------- why a lock is paused
# A supervisor may pause only when all that is left waits on a third party (`--third-party`). A pause for the usage
# limit is recorded as such and lasts only while the account has no usage: `beat` refuses it once usage is back, and
# the watcher (USAGE), `revive` (paused-limit) and the Stop hook push a limit pause back to work.
PAUSE_THIRD_PARTY = 'third-party'
PAUSE_LIMIT = 'limit'
PAUSE_FIELDS = ('pause_cause', 'pause_why', 'paused_at')


def pause_cause(owner):
    """'third-party' or 'limit' for a paused lock, None for any other state. A paused lock without a cause (written
    before the field existed) counts as a limit pause."""
    if (owner or {}).get('state') != 'paused':
        return None
    return PAUSE_THIRD_PARTY if owner.get('pause_cause') == PAUSE_THIRD_PARTY else PAUSE_LIMIT


def paused_for_limit(owner):
    return pause_cause(owner) == PAUSE_LIMIT


def clear_pause(owner):
    for field in PAUSE_FIELDS:
        owner.pop(field, None)


def apply_pause(owner, cause, why=None):
    """Record a pause with its cause; `paused_at` is set when a pause of that cause starts and kept while it lasts."""
    same = pause_cause(owner) == cause and owner.get('paused_at')
    owner['state'] = 'paused'
    owner['pause_cause'] = cause
    if not same:
        owner['paused_at'] = util.now_iso()
    if why:
        owner['pause_why'] = why
    else:
        owner.pop('pause_why', None)


def pause_refusal(key, owner):
    return (f'PAUSE REFUSED {key}: la cuenta tiene uso ahora (lo dice el uso real de la cuenta, no la hora a la que se '
            f'agotó el límite), así que el cerrojo sigue en «{owner.get("state")}». El límite de uso no es motivo de '
            f'pausa: sigue el ciclo desde F1. Si lo único que queda espera a un tercero, dilo con '
            f'--state paused --third-party "<qué espera y de quién>".')


def skill_seen_refusal(key, session, floor, include_scripts=False):
    stamp = datetime.fromtimestamp(floor).strftime('%d-%m %H:%M') if floor else '?'
    what = 'de la skill, de una regla global o de supervisor-lock' if include_scripts else 'de la skill o de una regla global'
    return (f'SKILL SEEN REFUSED {key}: tu transcripción no muestra que hayas cargado la skill {lint.skill_name()} '
            f'después del último cambio {what} ({stamp}). Ejecutar '
            f'beat --skill-seen no la carga: invócala con la herramienta Skill, aplica lo nuevo y repite '
            f'supervisor-lock beat --session {session} --skill-seen.')


def cmd_beat(args):
    from . import backlog, handover   # lazily: they import modules that import this one, and a question needs neither
    refused = refuse_title(getattr(args, 'title', None))
    if refused:
        return refused
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    third_party = ' '.join((getattr(args, 'third_party', None) or '').split())
    if getattr(args, 'third_party', None) is not None and (args.state != 'paused' or len(third_party) < backlog.BACKLOG_WHY_MIN):
        print(f'USAGE: --state paused --third-party "<qué espera y de quién; {backlog.BACKLOG_WHY_MIN} caracteres o más>"',
              file=sys.stderr)
        return 2
    # before the flock: the transcript scan reads a file of up to hundreds of MB, and it does not need the lock.
    # What gets recorded as seen (the skill's mtime and the content digests) is read once, here and before the proof,
    # never again inside the lock: a file changed after the proof must still read as unseen.
    broad = lint.broad_reload(project.get('checkout')) if args.skill_seen else False
    seen_mtime = lint.skill_mtime() if args.skill_seen else None
    seen_hash = lint.reload_digest(include_scripts=True) if seen_mtime is not None else None
    seen_text_hash = lint.reload_digest(include_scripts=False) if seen_mtime is not None else None
    proof = ((lint.skill_load_proof(args.session, include_scripts=True) if broad
              else lint.skill_load_proof(args.session)) if seen_mtime is not None else None)
    # also before the flock: the usage answer may come from the network (cached for a couple of minutes)
    has_usage = providers.account_has_usage() if args.state == 'paused' and not third_party else None
    refused_pause = False
    refused_helpers = []
    wanted = {role: getattr(args, role, None) for role in (CLOSER, REPORTS)}
    with Store() as store:
        owner = store.read(project['key'])
        if owner is None or owner.get('session_id') != args.session:
            return not_owner(project['key'])
        owner['heartbeat'] = util.now_iso()
        stamp_host(owner)
        if getattr(args, 'no_work', None):
            why = ' '.join(args.no_work.split())
            order = owner.pop('guard_order', None)
            if len(why) < backlog.BACKLOG_WHY_MIN:
                print(f'USAGE: --no-work "<por qué el mensaje del desarrollador no pide trabajo; {backlog.BACKLOG_WHY_MIN} '
                      f'caracteres o más>"',
                      file=sys.stderr)
                return 2
            util.hook_log('hook.log', f'{project["key"]} {args.session} no-work «{(order or {}).get("text", "")[:200]}»: {why[:300]}')
        if args.phase is not None and not str(args.phase).strip().lower().startswith('guardia'):
            owner.pop('guard_order', None)  # leaving guard is the outcome of the developer's message
        if args.phase is not None and str(args.phase).strip().lower().startswith('guardia'):
            refusal = (handover.guard_refusal(owner, args.session)
                       or backlog.guard_refusal(dict(owner, phase=args.phase), args.session))
            if refusal:
                store.write(project['key'], owner)  # the heartbeat (and a --no-work) still count
                print(f'GUARD REFUSED {project["key"]}: {refusal}.', file=sys.stderr)
                return 7
        if args.state == 'running':
            owner['state'] = 'running'
            clear_pause(owner)
        elif args.state == 'paused' and third_party:
            apply_pause(owner, PAUSE_THIRD_PARTY, third_party)
        elif args.state == 'paused' and has_usage is True:
            refused_pause = True  # the state stays as it is; the heartbeat and the other fields of this beat still count
        elif args.state == 'paused':
            apply_pause(owner, PAUSE_LIMIT)
        if args.phase is not None:
            owner['phase'] = args.phase
        if args.round is not None:
            owner['round'] = args.round
        round_lines = handover.close_round(owner, args.round, getattr(args, 'saw', None))
        if args.mailbox:
            owner['mailbox'] = args.mailbox
        for role, sid in wanted.items():
            if sid == 'none':
                unregister_helper(owner, role)
            elif sid and not helper_on(owner, role):
                refused_helpers.append(role)   # the heartbeat and the other fields of this beat still count
            elif sid and role == REPORTS:
                register_reports(owner, sid)
            elif sid:
                owner[role] = sid
        if getattr(args, 'reports_declined', None):
            # a claim, not a fact: only the app's own answer in the transcript (the Stop gate) records a refusal
            owner['reports_declined_claim'] = ' '.join(args.reports_declined.split())[:300]
        if getattr(args, 'title', None):
            owner['title'] = args.title
        if args.skill_seen and proof is not None:
            verdict, when = proof
            if verdict == 'not-loaded':
                # the marker is the proof the message gate and the Stop hook trust: only a load in the session's own
                # transcript sets it. The heartbeat and the other fields of this beat still count.
                store.write(project['key'], owner)
                if refused_pause:
                    print(pause_refusal(project['key'], owner), file=sys.stderr)
                print(skill_seen_refusal(project['key'], args.session, when, include_scripts=broad), file=sys.stderr)
                return SKILL_NOT_LOADED
            mtime = seen_mtime
            if mtime is not None:
                owner['skill_seen'] = mtime
                owner['skill_seen_hash'] = seen_hash
                owner['skill_text_hash'] = seen_text_hash
                # when it was read: the message gate counts as a new update only what changed after this moment
                owner['skill_seen_at'] = time.time()
                # where the proof came from: the load's time, or none when no transcript could be read (fail open)
                owner['skill_seen_proof'] = (datetime.fromtimestamp(when).astimezone().isoformat(timespec='seconds')
                                             if verdict == 'loaded' else 'unverified')
                if verdict == 'no-transcript':
                    util.hook_log('hook.log', f'{project["key"]} {args.session} skill-seen unverified: no transcript found')
                    print(f'SKILL SEEN UNVERIFIED {project["key"]}: no encuentro la transcripción de {args.session}; '
                          f'se anota sin comprobar que la skill se cargó.', file=sys.stderr)
        store.write(project['key'], owner)
        print(f'BEAT {project["key"]}')
    for line in round_lines:
        print(line, file=sys.stderr)    # supervisors call `beat … >/dev/null`
    generate_reports(owner)   # outside the flock; silent, and a failure changes nothing of this command
    registered = [args.mailbox, *(sid for role, sid in wanted.items() if sid != 'none' and role not in refused_helpers)]
    if 'subproject' in project and any(registered):
        # registering a helper is the owner's deliberate act: the helper belongs to this lock's scope
        subprojects.write_assignments(project, registered, project['subproject'] or 'main')
    if refused_pause:
        util.hook_log('hook.log', f'{project["key"]} {args.session} paused beat refused: the account has usage')
        print(pause_refusal(project['key'], owner), file=sys.stderr)  # stdout goes to /dev/null
        return PAUSE_REFUSED
    if refused_helpers:
        for role in refused_helpers:
            print(HELPER_REFUSAL[role].format(key=project['key'], sid=wanted[role]), file=sys.stderr)
        return HELPER_REFUSED
    return beat_hints(project, owner, args)


def beat_hints(project, owner, args):
    if getattr(args, 'beat_notice', None):
        args.beat_notice(owner)
    from . import closing   # lazily: closing imports this module
    hint = closing.leftover_hint(owner)
    if hint:
        print(hint, file=sys.stderr)
    hint = no_mailbox_hint(project, owner)
    if hint:
        print(hint, file=sys.stderr)  # supervisors call `beat … >/dev/null`: stdout never reaches them
    hint = reports_hint(owner)
    if hint:
        print(hint, file=sys.stderr)
    askdue_hint(project, owner)
    rename_hint(owner)
    actions_hint(owner)
    recycle_hint(owner, args.session)
    return 0


HELPER_REFUSAL = {
    CLOSER: 'CLOSER OFF {key}: aquí las sesiones de cierre están desactivadas y {sid} no se registra (`supervisor-lock closer` '
            'dice por qué). F4b es tuyo. Solo se activan con la orden del desarrollador.',
    REPORTS: 'REPORTS OFF {key}: aquí las sesiones de informes están desactivadas y {sid} no se registra (`supervisor-lock '
             'reports-session` dice por qué). El informe lo enseñas tú cuando el hook de fin de turno te lo pida. Solo se '
             'activan con la orden del desarrollador.'}


def unregister_helper(owner, role):
    """`beat --closer none` and `beat --reports none`. A reports session moves to `reports_previous`, so it is still asked
    to be archived (REPORTARCHIVE) and never counts as work."""
    old = owner.pop(role, None)
    if role == REPORTS and isinstance(old, str) and old:
        previous = [i for i in (owner.get('reports_previous') or []) if isinstance(i, str) and i != old]
        owner['reports_previous'] = previous + [old]


def register_reports(owner, local_id):
    """`beat --reports <id>`: the new id is the lock's reports session; the one it replaces (and a previous list entry
    that is the new id) moves to `reports_previous`; a refusal on record is forgotten, the session exists now."""
    old = owner.get('reports')
    previous = [i for i in (owner.get('reports_previous') or []) if isinstance(i, str) and i != local_id]
    if isinstance(old, str) and old and old != local_id:
        previous.append(old)
    owner['reports'] = local_id
    if previous:
        owner['reports_previous'] = previous
    for field in ('reports_declined_at', 'reports_declined_text', 'reports_declined_claim'):
        owner.pop(field, None)


def reports_hint(owner):
    """The SIN SESIÓN DE INFORMES line on stderr (every beat), naming the existing sessions with the exact title when
    there are some, as the questions-session hint does. Empty when the lock has one, the option is off or the project
    is paused. A failure prints nothing."""
    try:
        if not lacks_reports(owner):
            return ''
        from . import reports
        adopted = reports.adopt_one(owner)   # a session with the reports title is registered, not asked for again
        if adopted:
            return '\n'.join(reports.adoption_lines(owner.get('key'), adopted))
        return reports.hint_text(owner)
    except Exception:
        return ''


def generate_reports(owner):
    """Write the report slot that is due for this lock, if it is missing. Never raises: the lines of `report --ensure`
    are for that command; a beat only makes sure the file exists, and repeats REPORTCMD while the section is missing."""
    try:
        from . import reports  # lazily: reports imports this module
        reports.ensure_for(owner)
        for hint in (reports.section_hint(owner), reports.full_hint(owner), reports.archive_hint(owner)):
            if hint:   # the project's own section failed or was refused, the reports session is full, or earlier ones wait to be archived: told on every beat
                print(hint, file=sys.stderr)
    except Exception:
        pass


def askdue_hint(project, owner):
    """The ASKDUE lines on stderr: a question that waits for a fresh questions session (`askdue.long_questions`), and the
    project's partial batch of blocking questions when it may be sent now (ask-queue decides). Every beat, like the NOMAILBOX hint: it
    costs no wake. Only reads; a failure prints nothing."""
    try:
        from . import askdue  # lazily: askdue imports cloud, which imports this module
        for line in [text for _, text in askdue.long_questions(owner) + askdue.waiting_batches(owner)] \
                + [askdue.askdue_line(project, owner=owner)]:
            if line:
                print(line, file=sys.stderr)
    except Exception:
        pass


def rename_hint(owner):
    """The RENAME, ADOPT and DETACH lines of the project's supervisor, questions and closing sessions (and of the
    children a full scan already found), so a supervisor sees on its next heartbeat which of them carry another title,
    which closing session is not its child, and whether the questions session hangs from a session instead of living at
    the top level. It records them in the registry of pending renames that the Stop gate reads; it never reads every
    app record. A failure never changes what `beat` returns."""
    if not settings.TITLES_SYNC:
        return
    try:
        from . import titles  # lazily: titles imports this module
        for line in titles.beat_lines(owner):
            print(line, file=sys.stderr)
    except Exception:
        pass


def actions_hint(owner):
    """The AUTO lines on stderr: workflows of the project that run on their own (option `actions_manual_only`). Silent
    with the option off; a failure prints nothing."""
    try:
        from . import actions  # lazily: actions imports this package
        for line in actions.beat_lines(owner):
            print(line, file=sys.stderr)
    except Exception:
        pass


def recycle_hint(owner, caller):
    """The RECYCLE lines on stderr: one per runnable recycle of the lock (option `recycle.enabled`). Silent with the option
    off; a failure prints nothing."""
    try:
        from . import recycle  # lazily: recycle imports this module
        for line in recycle.beat_lines(owner, caller):
            print(line, file=sys.stderr)
    except Exception:
        pass


def no_mailbox_hint(project, owner):
    """The NOMAILBOX desktop alert reaches only the developer, never the supervisor, which may run for hours with no
    registered questions session and learn it only when its AskUserQuestion is denied at the final batch. `beat` tells
    the owner itself, naming an existing questions session of the project (exact title) when there is one."""
    if not lacks_mailbox(owner):
        return ''
    if owner.get('started') and util.age_seconds(owner.get('started')) <= NO_MAILBOX_GRACE_S:
        return ''
    root = os.path.realpath(project.get('checkout') or '')
    found = []
    for rec in census.read_json_files(census.app_glob(), live_only=True):
        title, cwd = rec.get('title'), rec.get('cwd')
        if rec.get('isArchived') or not isinstance(title, str) or not isinstance(cwd, str) or not rec.get('sessionId'):
            continue
        if not any(util.fold_text(m) in util.fold_text(title) for m in session_roles.ASK_GATE_MAILBOX_TITLES):
            continue
        if not session_roles.title_in_lock_scope(title, owner):   # another subproject's questions session is not ours
            continue
        real = os.path.realpath(cwd)
        if root and (real == root or real.startswith(root + os.sep)):
            found.append((rec.get('lastActivityAt') or 0, rec['sessionId'], title))
    register = f'supervisor-lock beat --session {owner.get("session_id")} --mailbox <local_id>'
    if found:
        _, local_id, title = max(found, key=lambda f: util.num(f[0]) or 0)
        return (f'{NO_MAILBOX_FLAG}: la tanda final no tiene dónde abrirse. Ya existe «{title}» ({local_id}): '
                f'regístrala ahora con `{register.replace("<local_id>", local_id)}`; la tanda final se le presenta ahí, '
                f'cuando toque.')
    from . import askdue
    back = askdue.bring_back(owner)
    if back:
        return f'{NO_MAILBOX_FLAG}: hay algo que preguntarle.{back}'
    return (f'{NO_MAILBOX_FLAG}: la tanda final no tiene dónde abrirse. Abre la sesión '
            f'«{settings.questions_title(project.get("name"), subprojects.scope_label(project))}» (F0b) y regístrala con `{register}`.')


def cmd_open(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), getattr(args, 'session', None))
    with Store() as store:
        owner = store.read(project['key'])
    rows = census.open_sessions(project, owner)
    if args.json:
        print(json.dumps({'key': project['key'], 'count': len(rows), 'open': rows}, indent=2))
    else:
        for line in census.open_lines(rows):
            print(line)
        print(f'open: {len(rows)} session(s) besides the supervisor and its questions session')
    return 6 if rows else 0


def cmd_release(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    if args.open_ok is not None and not args.open_ok.strip():
        util.die('--open-ok needs a non-empty reason', 2)
    if args.handover:
        return release_scope(project, args)
    with Store() as store:
        owner = store.read(project['key'])
        if owner is None:
            print(f'ALREADY FREE {project["key"]}')
            return 0
        if owner.get('session_id') != args.session:
            return not_owner(project['key'])
        try:
            rows = census.of_own_scope(project, census.collect_sessions(project, False, {}))
        except Exception as exc:  # fail open: an unreadable census must not trap the lock
            print(f'supervisor-lock: warning: could not read the session census ({exc!r}); releasing without the checks',
                  file=sys.stderr)
            rows = []
        # the questions session is expected to be busy presenting the final batch when the supervisor lets go
        busy = [r for r in rows
                if r['live'] and r['status'] == 'busy' and r['id'] != args.session and r['id'] != owner.get('mailbox')
                and r['id'] not in util.reports_ids(owner)]
        if busy and not args.force_close:
            for r in busy:
                print(f'OPEN WORK {r["id"]} status=busy idle_s={"-" if r["idle_s"] is None else r["idle_s"]} '
                      f'title={r["title"] or "-"}')
            print('release refused: finish or close those sessions, or pass --force-close REASON', file=sys.stderr)
            return 6
        # every session of the project must be closed and archived first, whoever opened it
        still_open = census.open_sessions(project, owner, rows)
        if still_open and not args.force_close and not args.open_ok:
            for line in census.open_lines(still_open):
                print(line)
            print('release refused: close (/cierra-sesion) and archive every session of the project first, whoever '
                  'opened it, or pass --open-ok "<reason>" for one that a rule forbids archiving', file=sys.stderr)
            return 6
        more = {}
        if args.force_close:
            more.update(force_close=args.force_close, open_work=[r['id'] for r in busy])
        if still_open and args.open_ok and not args.force_close:
            more.update(open_ok=args.open_ok, open_sessions=[r['id'] for r in still_open])
        entry = log_release(project, args, owner, **more)
        store.delete(project['key'])
        note = f' (forced: {args.force_close})' if args.force_close else ''
        if 'open_ok' in entry:
            note += f' (open-ok: {args.open_ok}; left open: {", ".join(entry["open_sessions"])})'
        print(f'RELEASED {project["key"]}' + note)
        return 0


def release_scope(project, args):
    """`release --handover`: what this lock has passes to the root, or to the next one, and its sessions keep working (H13)."""
    from . import handover
    with Store() as store:
        owner = store.read(project['key'])
        if owner is None:
            print(f'ALREADY FREE {project["key"]}')
            return 0
        if owner.get('session_id') != args.session:
            return not_owner(project['key'])
        try:
            lines = handover.give(project, owner)
        except (OSError, ValueError) as exc:
            print(f'release refused: what it has could not be handed over ({exc}). The lock is kept; repeat it',
                  file=sys.stderr)
            return 6
        left = handover.sessions(project, owner)
        log_release(project, args, owner, handover=lines + left)
        store.delete(project['key'])
    print(f'RELEASED {project["key"]}: it passes to ' + ('the root' if project.get('subproject') else 'the next supervisor'))
    for line in [*lines, *left] or ['nothing was left']:
        print(line)
    return 0


def log_release(project, args, owner, **more):
    entry = {'time': util.now_iso(), 'key': project['key'], 'project': project['name'], 'session': args.session,
             'verdict': args.verdict, **more}
    if 'subproject' in project:
        entry['subproject'] = project['subproject']
    if owner.get('mailbox'):
        entry['mailbox'] = owner['mailbox']  # the questions session keeps asking after the release (ask gate)
    closed = os.path.join(util.home(), 'closed')
    os.makedirs(closed, exist_ok=True)
    with open(os.path.join(closed, project['key'] + '.json'), 'a') as fh:
        fh.write(json.dumps(entry, sort_keys=True) + '\n')
    return entry


def with_age(owner):
    return dict(owner, status=status_word(owner), heartbeat_age_s=util.age_seconds(owner.get('heartbeat')))


def cmd_status(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with Store() as store:
        owner = store.read(project['key'])
    if owner is not None and 'subproject' in project:
        owner = dict(owner)
        owner.setdefault('subproject', project['subproject'])
    deferred = rc_deferred(owner)
    from . import unshown   # lazily: the module needs projects and transcripts, which import this one
    waiting = unshown.peek(project)
    if args.json:
        free = {'key': project['key'], 'status': 'FREE'}
        if 'subproject' in project:
            free['subproject'] = project['subproject']
        shown = free if owner is None else with_age(owner)
        if deferred:
            shown = dict(shown, rc_deferred=deferred)
        if waiting:
            shown = dict(shown, unshown=len(waiting))
        print(json.dumps(shown, indent=2, sort_keys=True))
    else:
        print(f'FREE {project["key"]}' if owner is None else status_line(owner, asking=args.session))
        for row in deferred:
            print(f'RC-DEFERRED {row["session_id"]} {row["role"]} {row["deferred"]}: {row["text"]}')
        line = unshown.status_line(project)
        if line:
            print(line)
    return 0


def rc_deferred(owner):
    """The sessions of this supervision whose wake for Remote Control was deferred (memory, or the cap of a pass):
    shown by `status`, never a failure. [] with the option off or no lock."""
    if owner is None or not settings.RC_ALWAYS:
        return []
    try:
        from . import rc   # lazily: rc imports this module
        return [dict(row, text=rc.DEFERRED_KINDS[row['deferred']]) for row in rc.deferred_rows(owner.get('key'))]
    except Exception:
        return []


def _display_scope(owner):
    """Report `main` for the main lock of a repository that declares subprojects, as `status` does; an undeclared
    repository keeps its record exactly as stored (no new key, same value)."""
    if owner.get('subproject') or not os.path.isdir(owner.get('checkout') or ''):
        return owner
    try:
        project = projects.resolve(owner['checkout'])
    except (OSError, SystemExit):
        return owner
    return dict(owner, subproject='main') if subprojects.declarations(project) else owner


def cmd_list(args):
    selected = None
    if getattr(args, 'subproject', None) is not None:
        selected = projects.resolve_supervision(args.dir, args.subproject)
    rows = []
    lost_cache = {}
    with Store() as store:
        for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
            owner = store.read(os.path.basename(path)[:-5])
            if owner and (selected is None or owner.get('key') == selected['key']):
                shown = _display_scope(owner)
                rows.append(dict(shown, scope_lost=True) if scope_lost(owner, lost_cache) else shown)
    legacy = os.path.join(util.home(), 'MASTER.lock.d')
    has_legacy = os.path.isdir(legacy)
    from . import usage_role  # the machine-wide usage role (usage-watch), null when free
    role = usage_role.with_age(usage_role.read())
    if args.json:
        print(json.dumps({'locks': [with_age(o) for o in rows], 'legacy': legacy if has_legacy else None,
                          'usage_role': role}, indent=2, sort_keys=True))
        return 0
    for owner in rows:
        print(status_line(owner, with_checkout=True))
    if role:
        print(f'USAGE-ROLE {role["status"]} session={role.get("session_id")} heartbeat_age_s={role["heartbeat_age_s"]} '
              f'home={role.get("home_project") or "-"}')
    if has_legacy:
        print(f'LEGACY {legacy} present (old multi-project supervisor)')
    return 0


def beat_owner(project, owner_id):
    """Refresh the heartbeat of the project lock when `owner_id` holds it; state/phase/round stay as they are."""
    try:
        with Store() as store:
            owner = store.read(project['key'])
            if owner is not None and owner.get('session_id') == owner_id:
                owner['heartbeat'] = util.now_iso()
                stamp_host(owner)
                store.write(project['key'], owner)
    except OSError:
        pass


STALE_LOCK_SUPERVISED_S = 86400  # a stale, unreleased lock still supervises (ask gate, Stop) up to 24 h after its heartbeat


def read_locks():
    """{owner local id: lock} of every lock file that names an owner session."""
    locks = {}
    for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json'))):
        owner = Store().read(os.path.basename(path)[:-5])
        if owner and owner.get('session_id'):
            locks[owner['session_id']] = owner
    return locks


def all_lock_files():
    """Every lock file as a dict (live or stale), in file-name order."""
    store = Store()
    return [lock for lock in (store.read(os.path.basename(path)[:-5])
                              for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json')))) if isinstance(lock, dict)]


def damaged_lock_files():
    """The names of the lock files that exist and cannot be read: who supervises those projects is not known."""
    return [os.path.basename(path) for path in sorted(glob.glob(os.path.join(util.home(), 'locks', '*.json')))
            if not isinstance(util.read_json(path, None), dict) and os.path.exists(path)]


def lock_containing(cwd, locks, session=None):
    """The most specific lock whose project contains `cwd`, else None (the logic of collect_sessions).

    When several locks of one repository tie (the scopes of declared subprojects), the session's own D3 scope picks
    among them (`session` gives its explicit assignment or registered helper role, `cwd` its directory and branch): a
    sibling lock alone never supervises it, so a session of a scope nobody holds gets None.

    A git lock matches when the git common dir of `cwd` is its own (so a worktree counts). A workspace lock (no git
    common dir) matches when `cwd` is inside its checkout, or when the common dir of `cwd` is (a nested repo or a
    worktree of it that lives elsewhere). A git match beats a workspace one, and a deeper workspace beats a shallower."""
    if not cwd or not isinstance(cwd, str) or not os.path.isdir(cwd):
        return None
    real = os.path.realpath(cwd)
    common = projects.common_dir_of(cwd)
    best, rank, tied = None, None, []
    for lock in locks:
        checkout = lock.get('checkout') if isinstance(lock.get('checkout'), str) else None
        if lock.get('common_dir'):
            if common != lock['common_dir']:
                continue
            found = (1, len(checkout or ''))
        else:
            if not checkout:
                # an old lock file without checkout/common_dir: only its key says which project it is (the old rule)
                try:
                    if lock.get('key') and lock['key'] == projects.resolve(cwd)['key'] and (rank is None or (1, 0) > rank):
                        best, rank, tied = lock, (1, 0), [lock]
                except SystemExit:
                    pass
                continue
            root = os.path.realpath(checkout)
            if not (real == root or real.startswith(root + '/')
                    or (common and (common == root or common.startswith(root + '/')))):
                continue
            found = (0, len(root))
        if rank is None or found > rank:
            best, rank, tied = lock, found, [lock]
        elif found == rank:
            tied.append(lock)
    if best is None or not any('subproject' in lock for lock in tied):
        return best
    # scoped locks: the scope is the session's, never the first lock that happens to match the repository
    try:
        view = projects.resolve_supervision(cwd, None, session)
    except SystemExit:
        return None
    wanted = view.get('subproject') if 'subproject' in view else None
    return next((lock for lock in tied if subproject_of(lock) == wanted), None)


def lock_still_supervises(lock):
    """True while a lock (live, or stale but not released) is at most STALE_LOCK_SUPERVISED_S past its last heartbeat."""
    return not is_stale(lock) or util.age_seconds(lock.get('heartbeat')) <= STALE_LOCK_SUPERVISED_S
