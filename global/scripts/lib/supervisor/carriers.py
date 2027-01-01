"""Who makes a call, and whether the carrier of a mission is still at work (supervision-hierarchy, H11, H39).

A command cannot tell a subagent from the session that launched it; a hook can: the event names the subagent, and the CLI
keeps next to its transcript the identifier of the call that launched it and its parent. From there `who` finds the mission,
going up the parents. A launch is pending until that metadata exists, because another gate may refuse the call afterwards.

  who(event, key)     ROOT, a mission (its record), OTHER (a session with no mission) or UNKNOWN (metadata not readable)
  launch(event, key)  the denial of a launch by the root, or None; with an id it records the launch before it happens
  state(mission, now) what the disk says of the carrier: Carrier(alive, ended, started, transcript, agent)
  gone(mission, now)  True when that carrier will do no more, which is what every caller decides on

`key` is the key of the repository, never the scoped one. `missions` never imports this module.
"""
import glob
import json
import os
import re
import time
from collections import namedtuple

from . import util

ROOT, OTHER, UNKNOWN = 'root', 'other', 'unknown'
LAUNCHERS = ('Agent', 'Task')
LINE = re.compile(r'^[ \t>*-]*Mission:[ \t]*([\w.-]+)[ \t.]*$', re.M | re.I)
NO_MISSION = 'none'
WRITING_S = 300             # a transcript written this recently, under its own process, is a carrier at work
MAX_PARENTS = 12
FIRST_LINES = 200
COMMAND = '~/.claude/scripts/supervisor-lock'

# alive: True, False, or None when nothing proves it either way (`gone` decides); ended: its last turn is closed (a session:
# archived); started: its metadata or its transcript exists; agent: the id of a subagent
Carrier = namedtuple('Carrier', 'alive ended started transcript agent', defaults=(None, None))

_ID = re.compile(r'[\w-]{1,128}')
_OUTPUT = re.compile(r'written to: ([^\s"]+\.output)')


# ------------------------------------------------------------------------------------------------------- the metadata

def projects_dir():
    """`transcripts.projects_dir`, without loading that module and the twenty it brings before every tool."""
    return os.path.expanduser(os.environ.get('SUPERVISOR_PROJECTS_DIR', '~/.claude/projects'))


def _folders(session, transcript=None):
    """The folders where the subagents of a CLI session are kept."""
    if not isinstance(session, str) or not _ID.fullmatch(session):
        return []
    near = []
    if isinstance(transcript, str) and os.path.basename(transcript) == session + '.jsonl':
        near = [os.path.join(transcript[:-len('.jsonl')], 'subagents')]
        if os.path.isdir(near[0]):
            return near
    return near + sorted(glob.glob(os.path.join(glob.escape(projects_dir()), '*', session, 'subagents')))


def _meta(folders, agent):
    """The metadata of a subagent, or None when it cannot be read."""
    if not isinstance(agent, str) or not _ID.fullmatch(agent):
        return None
    for folder in folders:
        found = util.read_json(os.path.join(folder, f'agent-{agent}.meta.json'))
        if isinstance(found, dict):
            return found
    return None


def launched_by(tool_use_id, session, transcript=None):
    """(agent id, path of its metadata, metadata) of the subagent that this call of a CLI session started, or None."""
    if not isinstance(tool_use_id, str) or not tool_use_id:
        return None
    mark = tool_use_id.encode()
    for folder in _folders(session, transcript):
        for path in glob.iglob(os.path.join(glob.escape(folder), 'agent-*.meta.json')):
            try:
                with open(path, 'rb') as fh:
                    text = fh.read()
                found = json.loads(text) if mark in text else None
            except (OSError, ValueError):
                continue
            if isinstance(found, dict) and found.get('toolUseId') == tool_use_id:
                return os.path.basename(path)[len('agent-'):-len('.meta.json')], path, found
    return None


def _cli_of(host):
    """The CLI id of a host, which may have been written with its app id."""
    if not isinstance(host, str) or not host.startswith('local_'):
        return host
    return (_app_record(host) or {}).get('cliSessionId')


def _app_record(local):
    from . import census
    if not _ID.fullmatch(local):
        return None
    return next(census.read_json_files(os.path.join(os.path.dirname(census.app_glob()), local + '.json')), None)


# ------------------------------------------------------------------------------------------------------- who makes a call

def owns(session, key):
    """The lock of the repository `key` that this work_role.Session holds, or None: the one that makes it the root. Who holds the
    lock of a subproject is not the root, but the carrier of the mission of that scope, if it has one."""
    from . import kinds
    return kinds.root_lock(set(session.ids), key, session.locks)


def who(event, key, session=None):
    """ROOT, the record of the mission this call is made for, OTHER or UNKNOWN. `session`: its work_role.Session, when the
    caller already has it. Sessions are found by their app or their CLI id."""
    from . import missions, work_role
    session = session or work_role.Session(event.get('session_id'), event.get('cwd'))
    try:
        return _who(event, key, session, missions)
    except missions.MissionError as exc:        # a record that cannot be read says nothing of who calls
        util.hook_log('hook-errors.log', f'who calls is not known, {key}: {exc.text}')
        return UNKNOWN


def _who(event, key, session, missions):
    agent = event.get('agent_id')
    if agent:
        folders = _folders(event.get('session_id'), event.get('transcript_path'))
        for _ in range(MAX_PARENTS):
            meta = _meta(folders, agent)
            if meta is None or not meta.get('toolUseId'):
                return UNKNOWN
            found = missions.for_launch(key, meta['toolUseId'])
            if found:
                return promote(key, found, True)
            agent = meta.get('parentAgentId')
            if not agent:
                if (util.num(meta.get('spawnDepth')) or 1) > 1:
                    return UNKNOWN              # a nested one that does not say whose it is
                break
        else:
            return UNKNOWN
    if owns(session, key):
        return ROOT
    return next(filter(None, (missions.for_session(key, one) for one in session.ids)), None) or OTHER


def carried_by(mission, session):
    """True when this work_role.Session, or a subagent it hosts, is the carrier of the mission."""
    from . import missions
    one = missions.carrier_of(mission) or {}
    return bool({one.get('id') if one.get('kind') == 'session' else one.get('host')} & set(session.ids))


def promote(key, mission, seen=None, now=None):
    """The mission with its pending launch made the carrier, when its metadata exists (`seen`: the caller has read it)."""
    from . import missions
    pending = missions.pending_of(mission)
    if not pending or not (seen or launched_by(pending['id'], _cli_of(pending.get('host')))):
        return mission

    def change(rec):
        if (missions.pending_of(rec) or {}).get('id') == pending['id']:
            missions.set_carrier(rec, 'subagent', pending['id'], host=pending.get('host'))
    try:
        return missions.update(key, mission['id'], change)
    except missions.MissionError as exc:
        util.hook_log('hook-errors.log', f'carrier of {mission["id"]} not recorded: {exc.text}')
        return mission


def _first_message(session):
    """The first message of a CLI session, or None when it cannot be read: for one that another opened, its brief."""
    from . import human_turns, transcripts
    path = transcripts.session_files(session, os.getcwd())[0]
    try:
        with open(path or '', 'rb') as fh:
            for _ in range(FIRST_LINES):
                line = fh.readline()
                if not line:
                    break
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and rec.get('type') in ('user', 'attachment') and not rec.get('isMeta'):
                    text = human_turns.human_text(rec)
                    if text:
                        return text
    except OSError:
        pass
    return None


def unlinked(mission_id, session):
    """Why a CLI session does not check a mission whose launch is not yet linked to anybody, or '': the one that the launch
    started got the line of the mission in its first message."""
    text = _first_message(session)
    if text is None:
        return ('nobody can know who carries it yet: its launch is not recorded as carrier and the first message of this '
                'session cannot be read. The session that launched it signs it, or another whose first message can be read')
    return 'whoever carries a mission does not sign it: another one checks it' if mission_id in named(text) else ''


# ------------------------------------------------------------------------------------------------------- launching one

def named(text):
    """The mission ids a text names in lines of their own, without repetition; `none` among them in lower case."""
    found = [one.rstrip('.') for one in LINE.findall(text if isinstance(text, str) else '')]
    return list(dict.fromkeys(one.lower() if one.lower() == NO_MISSION else one for one in found))


def _needs_line(count):
    begin = ('El encargo nombra varias misiones y un subagente lleva una.' if count else
             'Cada subagente que lanza la supervisora dice en una línea propia de su encargo qué misión lleva, y a este le '
             'falta.')
    return (f'{begin} Deja una de estas dos líneas y repite la llamada:\nMission: <id>\nMission: none\nLa primera, para hacer '
            f'el trabajo de una misión abierta (`{COMMAND} mission list`). La segunda, para un panel, una auditoría o una '
            f'lectura: no cambia, integra ni despliega nada.')


def launch(event, key, session=None, now=None, holds=True):
    """The text that denies a launch of a subagent, or None. With a mission it records the launch as pending, by the
    identifier of this call, before it happens (H11). `holds`: a refusal stops the call; without it, a mission that lacks its
    worktree goes ahead, and this is its launch like any other."""
    from . import missions
    given = event.get('tool_input')
    if event.get('tool_name') not in LAUNCHERS or not isinstance(given, dict):
        return None
    ids, caller = named(given.get('prompt')), who(event, key, session)
    if caller in (OTHER, UNKNOWN):
        return None
    mine = caller['id'] if isinstance(caller, dict) else None
    if len(ids) != 1:
        # what a subagent launches answers to the chain of its parents
        return _needs_line(len(ids)) if ids or mine is None and not event.get('agent_id') else None
    if ids[0] in (NO_MISSION, mine):
        return None
    try:
        mission = missions.get(key, ids[0])
    except missions.MissionError as exc:
        missions.damaged(key)               # raises when it is the whole store: that denies nothing (H24)
        return f'No se puede lanzar a nadie para la misión {ids[0]}: {exc.text}.'
    if mission is None:
        return f'No hay ninguna misión {ids[0]} en este proyecto: `{COMMAND} mission list` da las que hay.'
    if mine and mission.get('owner') != mine:
        return f'La misión {ids[0]} no cuelga de {mine}, que es la tuya: solo la lanza quien la dirige.'
    if mission.get('state') != missions.OPEN:
        return (f'La misión {ids[0]} no está abierta ({mission.get("state")}): no se le da a nadie. Si de verdad queda '
                f'trabajo, `{COMMAND} mission reopen {ids[0]}`, o abre otra.')
    homeless = None
    if not mission.get('worktree') and mission.get('kind') != missions.ANSWER:
        homeless = (f'La misión {ids[0]} no dice en qué copia de trabajo se hace. Dilo antes de lanzarla: `{COMMAND} mission step '
                    f'{ids[0]} --worktree <ruta> --branch <rama> --brief <fichero>`.')
        if holds:
            return homeless
    if not event.get('tool_use_id'):
        util.hook_log('hook-errors.log', f'launch for {ids[0]} not recorded: the event names no tool_use_id')
        return homeless
    now = time.time() if now is None else now
    mission = promote(key, mission)
    left = gone(mission, now) if missions.carrier_of(mission) else None
    try:
        missions.update(key, ids[0], lambda rec: missions.set_pending(
            rec, event['tool_use_id'], host=event.get('session_id'), alive=None if left is None else not left, started=False,
            now=now))             # a pending one with metadata was promoted just above
    except missions.MissionError as exc:
        if exc.code == missions.EXIT_STORE:
            raise
        return _taken(mission)
    return homeless


def _taken(mission):
    """That a mission already has who does it, and who that is."""
    from . import missions
    one = missions.carrier_of(mission)
    if one:
        kind = 'la sesión' if one.get('kind') == 'session' else 'el subagente que lanzó la llamada'
        return (f'La misión {mission["id"]} ya la lleva {kind} {one["id"]}: no se lanza a otro. Escríbele a ese, o si sabes que '
                f'ya no sigue, `{COMMAND} mission step {mission["id"]} replace` y repite.')
    pending = (missions.pending_of(mission) or {}).get('id') or 'otra'
    return (f'La misión {mission["id"]} se acaba de lanzar en la llamada {pending}. Si en un minuto no ha empezado, queda libre y '
            f'se puede repetir.')


# ------------------------------------------------------------------------------------------------------- is it at work

def _process(cli):
    """(found, start) of the process of a CLI session: (None, 0) when no record names it, (False, 0) when it died."""
    from . import census
    found = None
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if cli and rec.get('sessionId') == cli:
            if census.process_alive(rec):
                return True, _started(rec.get('pid'))
            found = False
    return found, 0


def _started(pid):
    """When a process began, in epoch seconds; 0 when it cannot be known."""
    from . import census
    try:
        with open('/proc/stat', encoding='ascii', errors='replace') as fh:
            boot = next(int(line.split()[1]) for line in fh if line.startswith('btime '))
        return boot + int(census.proc_start(pid)) / os.sysconf('SC_CLK_TCK')
    except (OSError, ValueError, TypeError, StopIteration):
        return 0


def _of_subagent(tool_use_id, host, now):
    from . import stalls
    cli = _cli_of(host)
    found = launched_by(tool_use_id, cli)
    if not found:
        return Carrier(None, False, False)
    agent, path, meta = found
    transcript = path[:-len('.meta.json')] + '.jsonl'
    last, noted = util.file_mtime(transcript) or 0, util.file_mtime(path) or 0
    transcript = transcript if last else None
    if meta.get('finished') and last <= noted + 5:
        return Carrier(False, True, True, transcript, agent)
    seen = stalls.scan(transcript, now) if transcript else None
    if seen and seen['ended']:
        return Carrier(False, True, True, transcript, agent)
    process, start = _process(cli)
    if process is False or process and start and max(last, noted) < start:
        return Carrier(False, False, True, transcript, agent)       # it died with the process that launched it
    return Carrier(True if process and last and now - last <= WRITING_S else None, False, True, transcript, agent)


def _of_session(local):
    from . import transcripts
    record = _app_record(local) if isinstance(local, str) else None
    cli = (record or {}).get('cliSessionId') or (local if record is None else None)
    transcript = transcripts.session_files(cli, (record or {}).get('cwd') or '')[0] if cli else None
    if (record or {}).get('isArchived'):
        return Carrier(False, True, True, transcript)
    alive, _start = _process(cli)
    return Carrier(True if alive else None, False, bool(record or transcript), transcript)


def state(mission, now=None):
    """What the disk says of the carrier of a mission, or of its launch while it is pending. A launch with no metadata has
    not started. A missing `finished` mark is no proof of life: `alive` is None unless the transcript moves. A session that is
    open with no process can be woken, so that is None too."""
    from . import missions
    now = time.time() if now is None else now
    one, pending = missions.carrier_of(mission), missions.pending_of(mission)
    if one and one.get('kind') == 'session':
        return _of_session(one['id'])
    if one or pending:
        found = _of_subagent((one or pending)['id'], (one or pending).get('host'), now)
        if one or found.started or not missions.pending_expired(mission, now):
            return found
    return Carrier(False, False, False)


def gone(mission, now=None, found=None):
    """True when the carrier will do no more: it ended, died with its process, or nothing proves it alive and it has been
    silent for the minutes its kind of mission may go without progress. The silence of one that waits for its own work counts
    from the end of that wait. An unknown carrier never holds a mission for ever."""
    from . import settings
    now = time.time() if now is None else now
    found = found or state(mission, now)
    one = mission.get('carrier') or mission.get('pending') or {}
    # a subagent that closed its turn comes back when what it left in the background ends; any other that ended does not
    resting = found.alive is False and found.ended and found.agent is not None and _process(_cli_of(one.get('host')))[0] is not False
    if found.alive is not None and not resting:
        return not found.alive
    waiting, moved = _waits(mission, found, _cli_of(one.get('host')) if found.agent else None, now)
    if waiting:
        return False
    if resting and moved is None:
        return True
    last = util.file_mtime(found.transcript) if found.transcript else None
    last = last or util.parse_ts(one.get('at')) or util.parse_ts((mission.get('progress') or {}).get('at')) or 0
    return now - max(last, moved or 0) >= settings.progress_min(mission.get('kind') or 'support', mission.get('repo')) * 60


# ------------------------------------------------------------------------------------------------------- is it waiting

def _waits(mission, found, cli, now):
    """(True, None) while the carrier waits for something that goes on; otherwise (False, the moment the last of its waits
    ended, or None). What cannot be read about a wait goes on until the limit it declared, never longer."""
    ends = []
    try:
        on, end = _declared(mission, now)
        if on:
            return True, None
        ends.append(end)
        if found.transcript:
            cli = cli or os.path.basename(found.transcript)[:-len('.jsonl')]
            for on, end in _own_work(found, cli, now):
                if on:
                    return True, None
                ends.append(end)
    except Exception as exc:        # pylint: disable=broad-except  # the silence of its transcript decides then
        util.hook_log('hook-errors.log', f'waits of the carrier of {mission.get("id")} not read: {exc!r}')
    return False, max(filter(None, ends), default=None)


def _declared(mission, now):
    """(on, end) of the wait recorded in the mission."""
    from . import mission_progress, waits
    wait = mission.get('wait')
    until = util.parse_ts(wait.get('until')) if isinstance(wait, dict) else None
    if not until:
        return False, None
    if mission_progress.waiting(mission, now):
        return True, None
    if now >= until:
        return False, until
    one = str(wait.get('id') or '')
    unread = wait.get('kind') == 'cloud' and waits.cloud_run_state(one) is None \
        or wait.get('kind') == 'job' and waits.detached_state(one, waits.snapshot())[0] == 'unknown'
    return unread, None if unread else _ended_at(wait.get('kind'), one)


def _ended_at(kind, one):
    """When what was waited for ended, or None."""
    from . import waits
    if kind == 'job':
        return util.file_mtime(os.path.join(waits.detached_root(), one, 'exit.json'))
    for path in glob.iglob(os.path.join(glob.escape(waits.cloud_state_dir()), '*.json')) if kind == 'cloud' else ():
        runs = (util.read_json(path) or {}).get('runs')
        if isinstance(runs, dict) and isinstance(runs.get(one), dict):
            return util.num(runs[one].get('finished'))
    return None


def _own_work(found, cli, now):
    """(on, end) of each command the carrier launched and has no answer of, and of each subagent of its own."""
    from . import stalls, waits
    for path in glob.iglob(os.path.join(glob.escape(os.path.dirname(found.transcript)), 'agent-*.meta.json')) if found.agent else ():
        meta = util.read_json(path)
        if isinstance(meta, dict) and meta.get('parentAgentId') == found.agent and not meta.get('finished'):
            last = util.file_mtime(path[:-len('.meta.json')] + '.jsonl') or 0
            yield now - last <= WRITING_S, last
    calls = _unanswered(found.transcript)
    if not calls:
        return
    machine = stalls.Machine()
    pid = machine.cli_pids.get(cli)
    live = {command.strip(): one for one, command in waits.commands_under(machine.snap, pid)} if pid else {}
    for command, start, output in calls:
        if stalls.SERVICES.search(command):
            continue                        # it stays up by design: nobody waits for it
        wait, one = waits.parse_wait(command), live.get(command)
        limit = start + wait['bound_s'] if wait and wait['bound_s'] is not None else None
        if pid and one is None:
            yield False, util.file_mtime(output) if output else start
        elif one is not None and (wait is None or stalls.process_state(machine.snap.subtree(one), machine, now)
                                  or stalls.target_state(wait, one, machine, now, machine.snap.cwd(one), command)):
            yield True, None
        else:
            yield bool(limit and now < limit), limit or start


def _unanswered(transcript):
    """[(command, start, output file)] of the commands of a transcript that run, or went to the background and did not
    notify their end."""
    from . import human_turns, stalls, transcripts
    answered, outputs, out, seen = set(), {}, [], 0
    for line in human_turns.iter_lines_reverse(transcript):
        seen += len(line)
        if seen > stalls.LAUNCH_MAX_BYTES:
            break
        if b'"tool_use"' not in line and b'"tool_result"' not in line:
            if b'<task-notification>' in line:
                answered.update(one.decode() for one in stalls.NOTICE.findall(line))
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        for item in transcripts.content_items(rec) if isinstance(rec, dict) else ():
            if item.get('type') == 'tool_result':
                one = item.get('tool_use_id')
                if stalls.result_of(item)['background']:
                    path = _OUTPUT.search(json.dumps(item.get('content'), ensure_ascii=False))
                    outputs[one] = path.group(1) if path else None
                else:
                    answered.add(one)
            elif item.get('type') == 'tool_use' and item.get('id') not in answered:
                command, start = (item.get('input') or {}).get('command'), transcripts._line_ts(line)
                if isinstance(command, str) and start:
                    out.append((command.strip(), start, outputs.get(item['id'])))
    return out
