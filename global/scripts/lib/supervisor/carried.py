"""The mission of a session that carries one reaches it at the end of its turn, also when no message could: one whose
thread was replaced is refused as a recipient, and the order to it is lost. Said once; the text stays in the transcript,
so `mission step <id> order` takes it as received. A mission left without anybody whose last carrier this session took
over from is given to it then: the record of the handoff proves who it is.

It imports none of the modules that call it: what it needs of them comes in as a parameter (`Ports`)."""
import os
import time
from typing import NamedTuple

from . import handed, human_turns, missions, settings, transcripts, turn_budget, util


class Ports(NamedTuple):
    """The modules of the caller that this one needs and does not import."""
    census: object
    lock: object
    providers: object
    reached: object         # (transcript, words, since): the words are in it
    asleep: object          # (record): its scope or carrier is asleep by order


def _path(key):
    return os.path.join(util.home(), 'carried', f'{key}.json')


def _told(key):
    found = util.read_json(_path(key), {})
    return found if isinstance(found, dict) else {}


def _keep(ports, key, mission_id, carrier):
    """False when it cannot be recorded: what cannot be recorded is not said, or it would be said at every turn."""
    try:
        with ports.lock.Store():
            util.write_json_atomic(_path(key), {**_told(key), mission_id: carrier})
        return True
    except OSError:
        util.hook_log('hook-errors.log', f'carried: {mission_id} was not kept')
        return False


def _open_of(ports, ids, locks):
    """(key, record) of the open missions that one of `ids` carries as a session."""
    for key in sorted({ports.lock.base_key_of(one) for one in locks.values()}):
        for rec in missions.all(key):
            carrier = missions.carrier_of(rec) or {}
            if rec['state'] == missions.OPEN and carrier.get('kind') == 'session' and carrier.get('id') in ids:
                yield key, rec


def _left_to(ports, ids, locks):
    """(key, record as it will be) of the newest open mission that nobody has and no launch awaits, whose last carrier
    the session of `ids` took over from."""
    left = []
    for key in sorted({ports.lock.base_key_of(one) for one in locks.values()}):
        for rec in missions.all(key):
            past = rec['past_carriers'][-1:]
            if (rec['state'] == missions.OPEN and past and past[0].get('kind') == 'session'
                    and not missions.carrier_of(rec) and not missions.pending_of(rec)):
                left.append((str(past[0].get('until')), key, rec))
    items = handed.read() if left else {}
    for _, key, rec in sorted(left, key=lambda one: one[0], reverse=True):
        heir = handed.successor(items, ports.census.session_aliases(rec['past_carriers'][-1]['id']))
        if heir in ids:
            return [(key, dict(rec, carrier={'kind': 'session', 'id': heir, 'host': None}))]
    return []


def _give(key, rec):
    """False when the mission was not left to it after all: somebody has it by now, or it cannot be recorded."""
    def change(one):
        if one['state'] == missions.OPEN and not missions.carrier_of(one) and not missions.pending_of(one):
            missions.set_carrier(one, 'session', rec['carrier']['id'])
    try:
        return (missions.carrier_of(missions.update(key, rec['id'], change)) or {}).get('id') == rec['carrier']['id']
    except (missions.MissionError, OSError):
        util.hook_log('hook-errors.log', f'carried: {rec["id"]} was not given to {rec["carrier"]["id"]}')
        return False


def _quiet(ports, rec, cwd):
    """True when nothing automatic is said there: a paused project, or a session or scope asleep by order."""
    return bool(ports.providers.pause_of(rec.get('repo')) or ports.providers.pause_of(cwd) or ports.asleep(rec))


def _text(rec):
    place = f'\nCopia de trabajo: {rec["worktree"]} (rama {rec.get("branch") or "-"})' if rec.get('worktree') else ''
    return (f'Llevas un cometido abierto y no consta que su línea te haya llegado.\nMission: {rec["id"]}\n'
            f'Objetivo: {rec.get("goal")}\nFinal: {", ".join(rec.get("finish") or ())}{place}\n'
            f'Cuando esté cumplido, decláralo con `~/.claude/scripts/supervisor-lock mission done {rec["id"]} --dir '
            f'{rec.get("repo")}`.')


def _due(payload, locks, ports):
    session, cwd = payload.get('session_id'), payload.get('cwd') or ''
    ids = set(ports.census.session_aliases(session))
    if any(one.get('session_id') in ids and not one.get('subproject') for one in locks.values()):
        return ''           # the root carries the missions of nobody: it directs them
    said, path = [], None
    mine = list(_open_of(ports, ids, locks))
    left = [] if mine else _left_to(ports, ids, locks)     # one that carries a mission takes no other
    for key, rec in mine or left:
        carrier = rec['carrier']['id']
        if _told(key).get(rec['id']) == carrier or _quiet(ports, rec, cwd):
            continue
        if path is None:
            path = payload.get('transcript_path') or transcripts.session_files(session, cwd)[0]
            # what cannot be read may hold a message of his of a moment ago: nothing is said
            if not path or human_turns.human_seen_since(path, time.time() - settings.PRESENCE_MIN * 60):
                return ''
        arrived = ports.reached(path, f'Mission: {rec["id"]}', 0)
        turn_budget.seal()
        if left and not _give(key, rec):
            continue
        if _keep(ports, key, rec['id'], carrier) and not arrived:
            said.append(_text(rec))
    return '\n\n'.join(said)


def reason(payload, locks, ports, deadline=None):
    """What the end of the turn of a carrier is held with; '' when there is nothing to say. Never raises."""
    try:
        if deadline is None:
            return _due(payload, locks, ports)
        left = deadline - time.monotonic()
        return turn_budget.bounded(lambda: _due(payload, locks, ports), left)[1] if left >= turn_budget.LEAST_S else ''
    except Exception:       # pylint: disable=broad-except  # a hook never fails the session
        util.hook_log('hook-errors.log', f'carried: {payload.get("session_id")} was not looked at')
        return ''
