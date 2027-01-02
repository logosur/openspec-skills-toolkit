"""The `mission` command (supervision-hierarchy, H4, H8, H13, H14, H22, H46, H47): open, list, show, step, wait, done,
close, reopen, park, audit, and the orders of the developer (orders, order-add, order-accept). `register` hangs it from a parser; `python3 -m supervisor.mission_cmd` runs it by itself.

It writes the record and looks at the disk. Who may run each command is decided by the hook (H39), which sees the subagent
that calls; nothing here checks it. Exit 2: something is missing in the command. 3: not now. 5: a record cannot be used.
6: not proved on disk.
"""
import argparse
import json
import os
import re
import shlex
import sys
import time

from . import (asleep, carriers, census, effort, effort_cmd, lock as lock_mod, mission_progress, missions, order_rows, projects, providers,
               settings, signing, util, work_role, work_steps)

FEATURE_FINISH = ('steps', 'tasks', 'integration', 'deployment', 'proofs')
THIRD_PARTY_PARTS = ('deployment', 'proofs')    # what may still wait on somebody else when the work of the mission is done
SELF = ('me', 'self', 'myself')
ASKED_OF_HIM = ('developer', 'the developer', 'him', 'user', 'the user', 'owner', 'the owner', 'el desarrollador', 'él')
MIN_MESSAGE = 12
LONG_AGO = '1970-01-01T00:00:00+00:00'
NO_ORDER = {'at': None, 'until': None, 'message': None}
VOTES = ('steps', 'direct')    # the three steps of the flow, or straight to the change
SEEN_PRINTS = 50
PARK_MAX_S = 24 * 3600          # a pause nobody but the root decided: longer than a day is not a pause


def _fail(code, text):
    raise missions.MissionError(code, text)


def _stamp(at):
    return time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(at))


def _local(at):
    """An hour as he reads it on his clock."""
    return time.strftime('%H:%M (%d-%m)', time.localtime(at))


def _project(args):
    project = projects.resolve(args.dir)
    return project, project['key']


def _existing(key, mission_id):
    found = missions.get(key, mission_id)
    if found is None:
        _fail(missions.EXIT_USAGE, f'there is no mission {mission_id}: `mission list` shows them')
    return found


def _open_one(key, mission_id):
    found = _existing(key, mission_id)
    if found['state'] != missions.OPEN:
        _fail(missions.EXIT_REFUSED, f'mission {mission_id} is {found["state"]}')
    return found


def _caller_ids():
    ids = []
    for name in ('CLAUDE_CODE_HOST_SESSION_ID', 'CLAUDE_CODE_SESSION_ID'):
        ids += census.session_aliases(os.environ.get(name, '').strip())
    return list(dict.fromkeys(ids))


def _note(entry, rec):
    rec['history'].append({'at': util.now_iso(), **entry})


# ------------------------------------------------------------------------------------------------- rejected deliveries

def _peers(key, rec):
    """The missions of the same change, this one included: a new record does not forget what he rejected."""
    if not rec.get('slug'):
        return [rec]
    found = [one for one in missions.all(key) if one.get('slug') == rec['slug']]
    return found if any(one['id'] == rec['id'] for one in found) else [*found, rec]


def _not_before_he_saw_it(key, rec, code=missions.EXIT_REFUSED):
    """H49. `shown` counts the rejections it came after, so no clock decides whether it is the last delivery he saw."""
    peers = _peers(key, rec)
    times = sum(len(one.get('rejected') or ()) for one in peers)
    if times < 2 or any((one.get('shown') or {}).get('after') == times for one in peers):
        return
    last = max((one for one in peers if one.get('rejected')), key=lambda one: one['rejected'][-1]['at'])
    _fail(code, f'he rejected {times} deliveries of this: the next one is shown to him before anything else changes. Show '
                f'it, then `mission present {last["id"]} --what <file or address>`')


def cmd_reject(args):
    _, key = _project(args)
    rec = _existing(key, args.id)
    at = _typed_by_him(args, args.his_words, _since_opened(rec))
    if not at:
        _fail(missions.EXIT_REFUSED, f'«{args.his_words}» is not, letter by letter, in a message he typed since this mission '
                                     f'was opened (at least {MIN_MESSAGE} characters; --session names where)')
    if any(at <= one['said'] for one in rec.get('rejected') or ()):
        _fail(missions.EXIT_REFUSED, 'that message already counted as a rejection')

    taken = _free_carrier(key, rec)

    def change(one):
        if taken:
            missions.drop_carrier(one)
        one['rejected'] = [*(one.get('rejected') or ()),
                           {'at': util.now_iso(), 'said': at, 'words': order_rows.words_of(args.his_words)}]
        one.update(state=missions.OPEN, wait=None, order=dict(NO_ORDER), remaining=None, park=None, signed=None,
                   discarded=None)
        one['progress']['at'] = LONG_AGO
        _note({'what': 'rejected by him', 'words': args.his_words}, one)
    missions.update(key, rec['id'], change)
    print(f'REJECTED {rec["id"]}')
    _dropped(taken)
    return 0


def cmd_present(args):
    _, key = _project(args)
    rec = _existing(key, args.id)
    what = args.what.strip()
    if not what.startswith(('http://', 'https://')) and not os.path.exists(what):
        _fail(missions.EXIT_USAGE, f'--what: the file or the address he was shown; «{what}» is not there')
    times = sum(len(one.get('rejected') or ()) for one in _peers(key, rec))

    def change(one):
        one['shown'] = {'at': util.now_iso(), 'what': what, 'after': times}
        _note({'what': 'shown to him', 'shown': what}, one)
    missions.update(key, rec['id'], change)
    print(f'SHOWN {rec["id"]}: {what}')
    return 0


# ---------------------------------------------------------------------------------------------------------------- open

def _workplace(args):
    """The fields that say where the work is done, checked."""
    given = {}
    if args.worktree:
        if not os.path.isdir(args.worktree):
            _fail(missions.EXIT_USAGE, f'--worktree: {args.worktree} is not a folder')
        given['worktree'] = os.path.realpath(args.worktree)
    if args.branch:
        given['branch'] = args.branch.strip()
    return given


def _brief(args):
    if not args.brief:
        return None
    try:
        with open(args.brief, encoding='utf-8') as fh:
            text = fh.read()
    except (OSError, ValueError) as exc:
        _fail(missions.EXIT_USAGE, f'--brief: {args.brief} cannot be read: {exc}')
    if not text.strip():
        _fail(missions.EXIT_USAGE, f'--brief: {args.brief} is empty')
    return text


def _store_brief(key, mission_id, text):
    path = missions.brief_path(key, mission_id)
    with open(path + '.tmp', 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(path + '.tmp', path)
    return path


def _paths(given, project, rec=None):
    """The paths a mission will change, as the repository names them."""
    roots = [os.path.realpath(one) for one in ((rec or {}).get('worktree'), project['checkout']) if one]
    out = []
    for one in given:
        path = os.path.normpath(one.strip())
        if os.path.isabs(path):
            real = os.path.realpath(path)
            root = next((top for top in roots if real == top or real.startswith(top + os.sep)), None)
            path = os.path.relpath(real, root) if root else real
        out.append(path)
    return list(dict.fromkeys(out))


def _shared(mine, theirs):
    """The narrower of two paths when one holds the other, else None."""
    if mine == theirs or theirs == '.' or mine.startswith(theirs + '/'):
        return mine
    return theirs if mine == '.' or theirs.startswith(mine + '/') else None


def _tell_shared(key, paths, but=None):
    """H48: name every open mission that changes one of these too."""
    for rec in missions.all(key):
        if rec['state'] != missions.OPEN or rec['id'] == but:
            continue
        both = dict.fromkeys(filter(None, (_shared(a, b) for a in paths for b in rec.get('paths') or [])))
        if both:
            print(f'SHARES {", ".join(both)} with {rec["id"]} ({util.clip(str(rec.get("goal")), 80)}): agree who goes first')
    for one in missions.damaged(key):
        print(f'NOT KNOWN whether {one} changes any of these: its record cannot be read')


def _default_finish(project, vote):
    deploys = settings.DEPLOY_PREAUTHORISED and project['name'] not in settings.EXCLUDED_PROJECTS
    wanted = FEATURE_FINISH if vote == 'steps' else ('integration', 'deployment')     # direct: there is no change folder
    return [part for part in wanted if part != 'deployment' or deploys]


def _vote(given):
    """H50: how big the process of a feature is gets voted by three or five agents, never chosen by one session."""
    votes = list(given or ())
    if len(votes) not in (3, 5) or not set(votes) <= set(VOTES):
        _fail(missions.EXIT_USAGE, f'the vote is missing: --votes with one of {"|".join(VOTES)} for each of three or five '
                                   'agents (the panel-de-decision skill)')
    return {'votes': votes, 'result': max(VOTES, key=votes.count)}


def _decided(args):
    """R9: the process he decided himself counts instead of the vote."""
    if not args.his_words or not _typed_by_him(args, args.his_words):
        _fail(missions.EXIT_REFUSED, f'the vote is missing: `--process` counts only with `--his-words`, and '
              f'«{args.his_words or ""}» is not, letter by letter, in a message he typed here or in the `--session` named. '
              'Without his words: --votes (the panel-de-decision skill)')
    return {'votes': [], 'result': args.process, 'by': 'developer', 'words': order_rows.words_of(args.his_words)}


def cmd_open(args):
    project, key = _project(args)
    kind = args.kind or (missions.FEATURE if args.slug else missions.SUPPORT)
    kind_of_source, _, ref = args.source.partition(':')
    finish = [one for given in args.finish or () for one in given.split(',')]
    vote = (_decided(args) if args.process else _vote(args.votes)) if kind == missions.FEATURE else None
    if not finish and vote:
        finish = _default_finish(project, vote['result'])
    place, brief = _workplace(args), _brief(args)
    place['budget'] = effort.new(key, kind, args.size, args.damage, args.check, args.why)
    if vote:
        place['vote'] = vote
    _not_before_he_saw_it(key, {'id': None, 'slug': args.slug})
    from . import own_sessions
    if args.carrier and any((missions.for_session(key, one) or {}).get('state') == missions.OPEN
                            for one in census.session_aliases(args.carrier)):
        _fail(missions.EXIT_REFUSED, f'--carrier: {args.carrier} already carries an open mission')
    wrong = own_sessions.refused_finish(census, finish, (place.get('worktree'), project['checkout']), args.carrier)
    if wrong:
        _fail(missions.EXIT_REFUSED, wrong)
    owner = args.owner or next((rec['id'] for rec in (missions.for_session(key, one) for one in _caller_ids())
                                if rec and rec['state'] == missions.OPEN), missions.ROOT)
    paths = _paths(args.paths or (), project, place)
    if paths:
        _tell_shared(key, paths)
        place['paths'] = paths
    made = missions.open_(key, goal=args.goal, source={'kind': kind_of_source, 'ref': ref}, finish=finish, kind=kind,
                          owner=owner, slug=args.slug, scope=args.scope)
    place['repo'] = project['checkout']
    place['base'] = mission_progress.main_at_open(project['checkout'], place.get('branch'))
    if args.only_documents:
        place['documents'] = True
    if brief is not None:
        place['brief'] = _store_brief(key, made['id'], brief)
    made = missions.update(key, made['id'], lambda rec: rec.update(place))
    files = mission_progress.files_at_open(made)
    made = missions.update(key, made['id'], lambda rec: rec.update(files=files))
    seen = mission_progress.fingerprint(made)
    made = missions.update(key, made['id'], lambda rec: rec['progress'].update(print=seen))
    if args.carrier:
        made = missions.update(key, made['id'], lambda rec: missions.set_carrier(rec, 'session', args.carrier))
        work_role.change(census.session_aliases(args.carrier), lambda rec: rec.update(mission=made['id'], mission_key=key))
    print(f'OPENED {made["id"]} {kind} owner={owner} finish={",".join(made["finish"]) or "-"}')
    print(f'Line for the brief of whoever carries it: Mission: {made["id"]}')
    print(effort.line(made['budget']))
    return 0


# ---------------------------------------------------------------------------------------------------------- list, show

def _line(rec):
    carrier = missions.carrier_of(rec)
    who = f'{carrier["kind"]} {carrier["id"]}' if carrier else 'pending' if missions.pending_of(rec) else '-'
    return (f'{rec["id"]} {rec["state"]} {rec["kind"]} {rec.get("slug") or "-"} owner={rec.get("owner")} carrier={who} | '
            f'{util.clip(str(rec.get("goal")), 100)}')


def cmd_list(args):
    _, key = _project(args)
    shown = [rec for rec in missions.all(key) if args.all or rec['state'] != missions.CLOSED]
    for rec in shown:
        print(_line(rec))
    _tell_set_aside(shown)
    for one in missions.damaged(key):
        print(f'UNREADABLE {one}: {missions.path_of(key, one)}')
    if not shown:
        print('no mission')
    return 0


def _tell_set_aside(records):
    for rec in records:
        why = mission_progress.park_due(rec)
        if why:
            print(f'SET ASIDE {rec["id"]}, an order of his: {why}. Tell him, and give it a carrier or his words')


def cmd_show(args):
    _, key = _project(args)
    rec = _existing(key, args.id)
    print(json.dumps(rec, indent=2, ensure_ascii=False))
    if rec['state'] in (missions.OPEN, missions.DONE):
        left = mission_progress.missing(rec)
        print('missing: ' + ('; '.join(left) if left else 'nothing'))
        print('waiting: ' + ('yes' if mission_progress.waiting(rec) else 'no'))
        print(effort.line(effort.budget_now(key, rec, effort.load(key), time.time())))     # the one that holds
    return 0


# ---------------------------------------------------------------------------------------------------------------- step

def _noted_progress(key, rec):
    """Record progress made since the last look: it starts the deadline again and ends a standing order."""
    seen, was = mission_progress.fingerprint(rec), rec['progress'].get('print')
    if seen == was:
        return rec, False
    before = rec['progress'].get('seen') or []
    moved = bool(was) and seen not in before     # the first print is where it starts; going back to one is no progress

    def change(one):
        one['progress'].update(print=seen, seen=[*(dict.fromkeys([*before, was]) if was else before), seen]
                               [-SEEN_PRINTS:])
        if moved:
            one['progress'].update(at=util.now_iso(), waited=0)
            one['order'] = dict(NO_ORDER)
    return missions.update(key, rec['id'], change), moved


def _sent(rec, fragment, since):
    """Whether a message with these words, or of this id, reached the transcript of the carrier after `since`."""
    return _reached(carriers.state(rec).transcript, fragment, since)


def _reached(path, fragment, since):
    """`_sent` over that transcript."""
    words = ' '.join(fragment.split())
    if not path or len(words) < MIN_MESSAGE:
        return False
    try:
        with open(path, 'rb') as fh:
            for line in fh:
                if b'"user"' not in line and b'"queued_command"' not in line:
                    continue
                try:
                    one = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(one, dict) or (util.parse_ts(one.get('timestamp')) or 0) < since:
                    continue
                if one.get('type') == 'user':
                    content = (one.get('message') or {}).get('content')
                elif (one.get('attachment') or {}).get('type') == 'queued_command':
                    content = one['attachment'].get('prompt')
                else:
                    continue
                if isinstance(content, list):
                    content = ' '.join(str(part.get('text') or '') for part in content
                                       if isinstance(part, dict) and part.get('type') == 'text')
                if words == one.get('uuid') or words in ' '.join(str(content or '').split()):
                    return True
    except OSError:
        return False
    return False


def _due_for_order(key, rec):
    rec, moved = _noted_progress(key, rec)
    if moved:
        _fail(missions.EXIT_REFUSED, 'there was progress since the last look: its deadline starts again')
    until = util.parse_ts(rec['order'].get('until'))
    if until:
        _fail(missions.EXIT_REFUSED, f'it already has an order until {rec["order"]["until"]}' if until > time.time() else
              f'the hour of its order passed ({rec["order"]["until"]}): the next step is `mission step {rec["id"]} replace`')
    if mission_progress.waiting(rec):
        _fail(missions.EXIT_REFUSED, f'it waits for {rec["wait"]["kind"]} {rec["wait"]["id"]} until {rec["wait"]["until"]}')
    allowed = settings.progress_min(rec['kind'], rec.get('repo'))
    idle = (time.time() - (util.parse_ts(rec['progress'].get('at')) or 0)) / 60
    if idle < allowed:
        _fail(missions.EXIT_REFUSED, f'not due: {int(idle)} of {allowed} minutes without progress')
    return rec


def _step_order(key, args, rec):
    for name in ('action', 'proof', 'message'):
        if not (getattr(args, name) or '').strip():
            _fail(missions.EXIT_USAGE, f'--{name}: an order gives one action, how it is proved and the message that sent it')
    longest = settings.order_max_min(rec.get('repo'))
    now = time.time()
    if args.until:
        until = util.parse_ts(args.until) or 0
    else:
        until = now + 60 * (longest if args.minutes is None else args.minutes)
    if not now < until <= now + longest * 60 + 60:
        _fail(missions.EXIT_USAGE, f'the hour of an order is at most {longest} minutes from now')
    if not missions.carrier_of(rec):
        _fail(missions.EXIT_REFUSED, 'nobody carries it: there is nobody to give an order to, launch a carrier')
    rec = _due_for_order(key, rec)
    if not _sent(rec, args.message, util.parse_ts(rec['progress'].get('at')) or 0):
        _fail(missions.EXIT_REFUSED, f'that message is not in the transcript of its carrier: send it first, then record it '
                                     f'with at least {MIN_MESSAGE} of its characters')
    order = {'at': _stamp(now), 'until': _stamp(until), 'message': args.message, 'action': args.action,
             'proof': args.proof}

    def change(one):
        one['order'] = order
        _note({'what': 'ordered', 'action': args.action, 'until': order['until']}, one)
    missions.update(key, rec['id'], change)
    print(f'ORDERED {rec["id"]} until {order["until"]}')


def _dear(rec):
    """True when its carrier is a session that only the developer's approval wakes: it gets no order (H20)."""
    from . import mission_watch     # lazily: it imports this module
    one = missions.carrier_of(rec) or {}
    return one.get('kind') == 'session' and mission_watch.costly(one['id'], time.time())


def _relayed(rec):
    """True when another session took over from its carrier: that one is not at work any more."""
    one = missions.carrier_of(rec) or {}
    if one.get('kind') != 'session':
        return False
    from . import handed     # lazily: only this asks it
    return handed.redirected(handed.read(), census.session_aliases(one['id']))


def _heir(key, rec):
    """The session that took over from its carrier and carries no other mission, or None."""
    one = missions.carrier_of(rec) or {}
    if one.get('kind') != 'session':
        return None
    from . import handed     # lazily: only this asks it
    heir = handed.successor(handed.read(), census.session_aliases(one['id']))
    ids = set(census.session_aliases(heir)) if heir else set()
    busy = any(found['id'] != rec['id'] and found['state'] == missions.OPEN
               and (missions.carrier_of(found) or {}).get('id') in ids for found in missions.all(key))
    return None if busy else heir


def _step_replace(key, rec):
    rec = carriers.promote(key, _noted_progress(key, rec)[0])
    if missions.carrier_of(rec) or missions.pending_of(rec):
        until = util.parse_ts(rec['order'].get('until'))
        if not (until and until <= time.time()) and not carriers.gone(rec) and not _dear(rec) and not _relayed(rec):
            _fail(missions.EXIT_REFUSED, f'its carrier is at work and the hour of its order is not over (until '
                                         f'{rec["order"]["until"]})' if until else
                  'its carrier is at work and has had no order: `mission step <id> order` comes first')
    heir = _heir(key, rec)

    def change(one):
        missions.drop_carrier(one)
        one['order'] = dict(NO_ORDER)
        _note({'what': 'replaced'}, one)
    missions.update(key, rec['id'], change)
    if heir:        # a second write: the record never goes from one carrier to another in one
        missions.update(key, rec['id'], lambda one: missions.set_carrier(one, 'session', heir))
    print(f'REPLACED {rec["id"]}: pasa a {heir}, que la relevó; lo recibe al acabar su turno' if heir else
          f'REPLACED {rec["id"]}: it takes a new carrier. Launch it with the line: Mission: {rec["id"]}')


def cmd_step(args):
    project, key = _project(args)
    rec = _open_one(key, args.id)
    place, brief = _workplace(args), _brief(args)
    if args.paths:
        place['paths'] = _paths(args.paths, project, dict(rec, **place))
        _tell_shared(key, place['paths'], but=rec['id'])
    if not args.what and not place and brief is None:
        _fail(missions.EXIT_USAGE, 'say the step: order, replace, or --worktree, --branch, --paths and --brief')
    if place or brief is not None:
        if brief is not None:
            place['brief'] = _store_brief(key, rec['id'], brief)
        rec = missions.update(key, rec['id'], lambda one: one.update(place))
        print(f'WORKPLACE {rec["id"]} worktree={rec.get("worktree") or "-"} branch={rec.get("branch") or "-"}')
    if args.what == 'order':
        _step_order(key, args, rec)
    elif args.what == 'replace':
        _step_replace(key, rec)
    return 0


# ---------------------------------------------------------------------------------------------------------------- wait

def _end(args):
    now = time.time()
    if args.until:
        until = util.parse_ts(args.until)
    else:
        until = now + 60 * args.minutes if args.minutes else None
    if not until or until <= now:
        _fail(missions.EXIT_USAGE, 'a wait has its end: --until <ISO time to come> or --minutes <n>')
    return _stamp(until)


def _known_third_parties(key):
    """The third parties the root has confirmed in a mission of the project."""
    found = set()
    for rec in missions.all(key):
        rest = rec.get('remaining') or {}
        if rest.get('confirmed'):
            found.add(str(rest.get('who')).casefold())
        found.update(str(entry.get('who')).casefold() for entry in rec.get('history') or []
                     if entry.get('what') == 'third party confirmed')
    return found


def _free_carrier(key, rec):
    """The session that carried it, when it carries another open mission by now."""
    one = missions.carrier_of(rec) or {}
    if one.get('kind') != 'session':
        return None
    other = next((found for found in missions.all(key) if found['id'] != rec['id'] and found['state'] == missions.OPEN
                  and missions.carrier_of(found) and missions.carrier_of(found)['id'] == one['id']), None)
    return other and (one['id'], other['id'])


def _dropped(taken):
    if taken:
        print(f'its carrier {taken[0]} carries {taken[1]} now: launch another one (it was taken off this one)')


def _waitable(project, key, rec, kind, one):
    """A wait on what is not there, or has already ended, would hold nothing."""
    if kind == 'third' and _names_a_question(one):
        _fail(missions.EXIT_USAGE, f'«{one}» is a question of the queue: it is waited for as --on ask:<id>')
    if kind == 'third' and one.casefold() not in _known_third_parties(key):
        _fail(missions.EXIT_USAGE, f'«{one}» is no third party this project already has: wait for a cloud run, a job, a '
                                   'mission or a question (ask:<id>), or leave it to the root with `mission done --remaining`, '
                                   'which the root confirms')
    if kind == 'ask':
        found = _queued(project, one[len('ask:'):])
    elif kind == 'mission':
        other = None if one == rec['id'] else missions.get(key, one)
        found = bool(other and other['state'] == missions.OPEN)
    else:
        found = not mission_progress.over(rec, kind, one)
    if not found:
        _fail(missions.EXIT_USAGE, f'{kind} «{one}» is not there or has already ended: there is nothing to wait for' + (
            ' (it takes another mission that is open)' if kind == 'mission' else ''))


def _new_day(value):
    """The moment a day starts here, as it is written in the record."""
    try:
        day = time.strptime(value, '%Y-%m-%d')
    except ValueError:
        _fail(missions.EXIT_USAGE, '--day: YYYY-MM-DD')
    if time.strftime('%Y-%m-%d', day) < time.strftime('%Y-%m-%d'):
        _fail(missions.EXIT_USAGE, '--day: that day has passed')
    return _stamp(time.mktime(day))


def _put_off(key, args, rec):
    rest = rec.get('remaining')
    if not rest:
        _fail(missions.EXIT_REFUSED, 'nothing of this mission was left to the root')
    again = _new_day(args.day)
    said = [(args.answered or '').strip(), (args.where or '').strip()]
    if rest.get('moved') and not all(said):
        _fail(missions.EXIT_REFUSED, 'this day was already put off once: say what the third party answered with --answered '
                                     'and where it was looked up with --where')

    def change(one):
        one['remaining'] = dict(one['remaining'], next=again, moved=(rest.get('moved') or 0) + 1,
                                answered=said[0] or rest.get('answered'), where=said[1] or rest.get('where'))
        _note({'what': 'put off', 'next': again, 'answered': said[0], 'where': said[1]}, one)
    missions.update(key, rec['id'], change)
    print(f'DAY {rec["id"]} {args.day}')


def _settle(key, args, rec):
    rest = rec.get('remaining')
    if not rest:
        _fail(missions.EXIT_REFUSED, 'nothing of this mission was left to the root')

    def change(one):
        one['remaining'] = None
        _note({'what': 'rest settled', 'rest': rest['what'], 'how': args.settled}, one)
    missions.update(key, rec['id'], change)
    print(f'SETTLED {rec["id"]}: {rest["what"]}')


def _confirm(key, args, rec):
    rest = rec.get('remaining')
    if not rest or rest.get('class') != 'third' or rest.get('confirmed'):
        _fail(missions.EXIT_REFUSED, 'nothing of this mission is left to a third party without being confirmed')

    def change(one):
        one['remaining'] = dict(one['remaining'], confirmed=True)
        _note({'what': 'third party confirmed', 'who': rest['who']}, one)
    missions.update(key, rec['id'], change)
    print(f'CONFIRMED {rec["id"]}: «{rest["what"]}» depends on {rest["who"]}')


def cmd_wait(args):
    project, key = _project(args)
    rec = _existing(key, args.id)
    on_rest = _put_off if args.day else _settle if args.settled else _confirm if args.confirm else None
    if on_rest:
        on_rest(key, args, rec)
        return 0
    if args.clear:
        if rec['state'] == missions.PARKED:             # what holds it is what the queue sees it wait for
            _fail(missions.EXIT_REFUSED, f'mission {rec["id"]} is parked: `mission reopen` takes it up again')
        missions.update(key, rec['id'], lambda one: one.update(wait=None))
        print(f'WAIT {rec["id"]} cleared')
        return 0
    rec = _open_one(key, args.id)
    kind, _, one = (args.on or '').partition(':')
    if kind not in mission_progress.WAIT_KINDS or not one.strip():
        _fail(missions.EXIT_USAGE, f'--on: <{"|".join(mission_progress.WAIT_KINDS)}>:<id>')
    named = args.on if kind == 'ask' else one.strip()            # a question is recorded as `ask:<id>`, whole
    wait = {'kind': kind, 'id': named, 'until': _end(args), 'at': util.now_iso()}
    if util.parse_ts(wait['until']) > time.time() + mission_progress.WAIT_MAX_S + 60:
        _fail(missions.EXIT_USAGE, f'a wait lasts {mission_progress.WAIT_MAX_S // 3600} hours at most')
    _waitable(project, key, rec, kind, wait['id'])
    rec = _noted_progress(key, rec)[0]

    def change(found):
        found['wait'] = wait
        found['progress']['waited'] = (found['progress'].get('waited') or 0) + 1
        _note({'what': 'waits', 'on': args.on, 'until': wait['until']}, found)
    missions.update(key, rec['id'], change)
    print(f'WAIT {rec["id"]} {args.on} until {wait["until"]}')
    return 0


# ---------------------------------------------------------------------------------------------------------------- done

def _names_a_question(text):
    """A question written some other way than `ask:<id>`: the queue would not see that the work waits for it."""
    if re.search(r'(?i)\bask\s*:', text):
        return True
    bare = re.sub(r'(?i)^ask\s+', '', text)
    try:
        return bool(providers.ask_queue_module().find_items([bare]).get(bare))
    except FileNotFoundError:       # no queue is installed: there is no question to name
        return False


def _queued(project, item_id):
    """True for an unanswered question of this project that a dialog may show; one that he would never be asked is refused."""
    queue = providers.ask_queue_module()
    item = queue.find_items([item_id]).get(item_id)
    if not item or item.get('status') not in queue.UNANSWERED or item.get('project') != queue.project_root(project['checkout']):
        return False
    if not item.get('resume') and not queue.is_shown(item):
        lacks = 'nadie la ha firmado (`ask-queue sign`)' if queue.is_admitted(item) else \
            queue.why_not_admitted(item)
        _fail(missions.EXIT_REFUSED, f'{item_id} no se le va a preguntar así, y no puede dejar nada suyo en espera: {lacks}')
    return True


def _rest(project, key, args, rec):
    """The record of what is left to somebody else, or an exit 6 that says why it does not pass."""
    what, who = (one.strip() for one in args.remaining)

    def refuse(why):
        _fail(missions.EXIT_UNPROVED, f'NOT DONE {rec["id"]}: {why}')

    if not what or not who:
        _fail(missions.EXIT_USAGE, '--remaining <what is left> <who has it>')
    mine = {rec['id'], (missions.carrier_of(rec) or {}).get('id'), *SELF}
    if who.lower() in mine or who in _caller_ids():
        refuse('what is its own is not left to anybody: finish it')
    rest = {'what': what, 'who': who, 'mission': None, 'moved': 0}
    by = args.by or (who if who.startswith('m-') else None)
    if who.lower() == missions.ROOT or by:
        other = missions.get(key, by) if by else None
        if not other or other['state'] != missions.OPEN or other['id'] == rec['id']:
            refuse('a rest left to the root names the open mission that will do it: open it and give it with --by <id>')
        rest.update({'class': 'mission', 'who': missions.ROOT, 'mission': other['id']})
    elif who.startswith('ask:'):
        if not _queued(project, who[4:]):
            refuse(f'{who[4:]} is not an unanswered item of the question queue of this project')
        rest['class'] = 'ask'
    elif _names_a_question(who):
        refuse(f'«{who}»: a question of the queue is named as ask:<id>, nothing else')
    elif who.lower() in ASKED_OF_HIM:
        refuse('what only he can give goes to the question queue first (`ask-queue add`), and is named as ask:<id>')
    else:
        where = (args.where or '').strip()
        if not where:
            _fail(missions.EXIT_USAGE, f'--where: say where it was looked up that «{what}» depends on {who}')
        rest.update({'class': 'third', 'where': where, 'confirmed': False})
    rest['next'] = _new_day(args.day) if args.day else _stamp(time.time() + 86400)
    return rest


def _given(project, args, rec):
    """`--commit`: a commit of the main branch that holds the work of a branch merged and deleted before anybody looked."""
    repo = rec.get('repo') or project['checkout']
    sha = (work_steps.git(repo, 'rev-parse', '--verify', '-q', args.commit + '^{commit}') or '').strip()
    inside = [one for one in work_steps.INTEGRATION
              if sha and work_steps.git(repo, 'merge-base', '--is-ancestor', sha, one) is not None]
    before = [one for one in rec.get('base') or ()
              if sha and work_steps.git(repo, 'merge-base', '--is-ancestor', sha, one) is not None]
    if not inside or before:
        _fail(missions.EXIT_UNPROVED, f'--commit: {args.commit} has to be a commit of the main branch that it did not have '
                                      'when the mission was opened')
    return sha


def _discard(args, rec):
    """The one line that says why own commits are not in the main branch, with what they are."""
    why = ' '.join(args.discarded.split())
    if not why:
        _fail(missions.EXIT_USAGE, '--discarded: why were they left out?')
    try:
        commits = mission_progress.left_out(rec)
    except mission_progress.Unreadable as exc:
        _fail(missions.EXIT_UNPROVED, f'what was left out could not be read: {exc}')
    return {'why': why, 'at': util.now_iso(), 'commits': commits}


def _said_discarded(rec):
    dropped = rec.get('discarded') or {}
    if not dropped.get('commits'):
        return ''
    titles = ', '.join(util.clip(str(title), 50) for _sha, title in dropped['commits'])
    return f'; left out {len(dropped["commits"])} ({titles}): «{dropped["why"]}»'


def cmd_sign(args):
    """Whoever checked the proofs or the deployment says so; who it is comes from the hook, as for a question (I19)."""
    _, key = _project(args)
    rec = _existing(key, args.id)
    session = os.environ.get('CLAUDE_CODE_SESSION_ID')
    agent = signing.taken(session, rec['id']) if session else None
    if agent is None:
        _fail(missions.EXIT_REFUSED, 'no control saw who runs this: run `supervisor-lock mission sign` in its own command, '
                                     'from the session or the subagent that checked it')
    own = set(census.session_aliases(session)) | {session}
    cli = session if not session.startswith('local_') else None
    for one in [missions.carrier_of(rec), *(rec.get('past_carriers') or []), missions.pending_of(rec)]:
        if not one:
            continue
        if one.get('kind') == 'session':
            carries = not agent and one.get('id') in own
        else:               # a subagent is recorded by the call that launched it
            found = agent and carriers.launched_by(one.get('id'), cli)
            carries = bool(agent) and (agent == one.get('id') or bool(found) and found[0] == agent)
        if carries:
            _fail(missions.EXIT_REFUSED, 'whoever carries a mission does not sign it: another one checks it')
    pending = missions.pending_of(rec)
    if pending and not missions.carrier_of(rec) and pending.get('host') not in own \
            and not carriers.owns(work_role.Session(session, os.getcwd()), key):
        why = carriers.unlinked(rec['id'], session)
        if why:
            _fail(missions.EXIT_REFUSED, why)

    def change(one):
        signed = dict(one.get('signed') or {})
        signed.update({part: {'session': session, 'agent': agent, 'at': util.now_iso()} for part in args.parts})
        one['signed'] = signed
        _note({'what': 'signed', 'parts': args.parts, 'by': agent or session}, one)
    missions.update(key, rec['id'], change)
    print(f'SIGNED {rec["id"]} {" ".join(args.parts)}')
    return 0


def _unproved(rec, left):
    """The parts still missing that nobody else can be holding."""
    if not rec.get('remaining'):
        return left
    return [one for one in left if one.split(' (')[0] not in THIRD_PARTY_PARTS]


def cmd_done(args):
    project, key = _project(args)
    rec = _open_one(key, args.id)
    if args.slug and args.slug != rec.get('slug'):
        rec = missions.update(key, rec['id'], lambda one: one.update(slug=args.slug))
    _not_before_he_saw_it(key, rec, missions.EXIT_UNPROVED)
    rest = _rest(project, key, args, rec) if args.remaining else None
    extra = {}
    if args.commit:
        extra['given'] = _given(project, args, rec)
    if args.discarded is not None:
        extra['discarded'] = _discard(args, dict(rec, **extra))
    proved = dict(rec, **extra)
    left = mission_progress.missing(proved)
    if _unproved(dict(proved, remaining=rest), left):
        _fail(missions.EXIT_UNPROVED, '\n'.join([f'NOT DONE {rec["id"]}, not proved on disk:', *(f' - {one}' for one in left)]))
    row = effort.ended(key, rec)
    if row:
        extra['budget'] = row

    def change(one):
        one.update(state=missions.DONE, remaining=rest, wait=None, order=dict(NO_ORDER), **extra)
        if rest:
            _note({'what': 'left to the root', 'who': rest['who'], 'where': rest.get('where')}, one)
    missions.update(key, rec['id'], change)
    print(f'DONE {rec["id"]}' + _said_discarded(proved) + (f'; the root keeps «{rest["what"]}» ({rest["who"]}) until {rest["next"]}' if rest else ''))
    return 0


# ------------------------------------------------------------------------------------------------ close, reopen, park

def _typed_by_him(args, words, since=0):
    """When the words are literally in a message he typed, in the session that calls or the one named with --session."""
    if len(order_rows.words_of(words)) < MIN_MESSAGE:
        return None
    sessions = census.session_aliases(args.session) if args.session else _caller_ids()
    try:
        return order_rows.said_at(words, sessions, since)
    except OSError as exc:
        _fail(missions.EXIT_REFUSED, f'what he wrote there could not be read: {exc}')


def _since_opened(rec):
    return (util.parse_ts(rec.get('opened')) or time.time()) - mission_progress.NEWER_SLACK_S


def _held_by_him(project, args, rec):
    """The record of why an order of his may stay aside for good: his words or a hard limit he is being asked; else None."""
    if args.his_words:
        if not _typed_by_him(args, args.his_words, _since_opened(rec)):
            _fail(missions.EXIT_REFUSED, f'«{args.his_words}» is not, letter by letter, in a message he typed since this '
                                         f'mission was opened (at least {MIN_MESSAGE} characters; --session names where)')
        return {'by': 'words', 'words': order_rows.words_of(args.his_words)}
    if args.limit:
        if not args.limit.startswith('ask:') or not _queued(project, args.limit[len('ask:'):]):
            _fail(missions.EXIT_REFUSED, f'--limit ask:<id> names a hard limit that waits in the question queue of this '
                                         f'project; «{args.limit}» does not')
        return {'by': 'limit', 'limit': args.limit}
    return None


def _of_his(rec):
    return (rec.get('source') or {}).get('kind') == 'order'


def _same_words(key, rec, held):
    if held.get('by') != 'words':
        return ''
    others = [one['id'] for one in missions.all(key)
              if one['id'] != rec['id'] and (one.get('park') or {}).get('words') == held['words']]
    return f' (the same words also set aside {", ".join(others)})' if others else ''


def cmd_close(args):
    project, key = _project(args)
    rec = _existing(key, args.id)
    if rec['state'] == missions.CLOSED:
        _fail(missions.EXIT_REFUSED, f'mission {rec["id"]} is closed')
    _not_before_he_saw_it(key, rec, missions.EXIT_UNPROVED)
    from . import mission_watch, own_sessions
    wrong = own_sessions.refused_close(mission_watch.ports(), key, rec, args, _caller_ids())
    if wrong:
        _fail(missions.EXIT_REFUSED, f'NOT CLOSED {rec["id"]}: {wrong}')
    left = _unproved(rec, mission_progress.missing(rec))
    why = (args.why or '').strip()
    if left and not why:
        _fail(missions.EXIT_UNPROVED, '\n'.join([f'NOT CLOSED {rec["id"]}, not proved on disk:',
                                                 *(f' - {one}' for one in left), 'Closing it all the same takes --why.']))
    held = _held_by_him(project, args, rec) if left and _of_his(rec) else None
    if left and _of_his(rec) and not held:
        _fail(missions.EXIT_USAGE, 'it is an order of his and it is not done: closing it takes --his-words "<what he wrote>" '
                                   'or --limit ask:<id>. To pause it: `mission park` with --until')

    row = effort.ended(key, rec)

    def change(one):
        if row:
            one['budget'] = row
        one.update(state=missions.CLOSED, wait=None, order=dict(NO_ORDER))
        _note({'what': 'why closed', 'why': why, 'unproved': left, **(held or {})} if left else
              {'what': 'closed with its finish proved'}, one)
        if args.no_work:
            _note({'what': 'later message asks nothing', 'why': args.no_work}, one)
    missions.update(key, rec['id'], change)
    print(f'CLOSED {rec["id"]}' + (f' without proof of: {"; ".join(left)}' if left else ''))
    return 0


def cmd_reopen(args):
    _, key = _project(args)
    rec = _existing(key, args.id)
    if rec['state'] == missions.OPEN:
        _fail(missions.EXIT_REFUSED, f'mission {rec["id"]} is open')

    taken = _free_carrier(key, rec)

    def change(one):
        if taken:
            missions.drop_carrier(one)
        one.update(state=missions.OPEN, wait=None, order=dict(NO_ORDER), remaining=None, park=None, signed=None,
                   discarded=None)
        one['progress']['at'] = LONG_AGO                # due at once: the next step is an order
        _note({'what': 'reopened', 'why': args.why}, one)
    missions.update(key, rec['id'], change)
    print(f'REOPENED {rec["id"]}')
    _dropped(taken)
    return 0


def cmd_park(args):
    project, key = _project(args)
    rec = _existing(key, args.id)
    if rec['state'] == missions.CLOSED:
        _fail(missions.EXIT_REFUSED, f'mission {rec["id"]} is closed')
    held = _held_by_him(project, args, rec)
    if not held and (args.until or args.minutes):
        until = _end(args)
        if util.parse_ts(until) > time.time() + PARK_MAX_S + 60:
            _fail(missions.EXIT_USAGE, 'the hour at which it is taken up again is at most a day away')
        held = {'by': 'hour', 'until': until}
    if not held and not _of_his(rec):
        _fail(missions.EXIT_USAGE, 'a pause has an hour: --until or --minutes, at most a day away')
    if not held and _of_his(rec):
        _fail(missions.EXIT_USAGE, 'it is an order of his: a reason of your own does not set it aside. Give --his-words "<what '
                                   'he wrote>", --limit ask:<id> (a hard limit already in the question queue), or the hour at '
                                   'which it is taken up again with --until or --minutes')
    also = _same_words(key, rec, held or {})
    park = dict(held or {}, at=util.now_iso(), why=args.why, times=((rec.get('park') or {}).get('times') or 0) + 1)

    # the queue looks for the question in `wait`: without it there, «nothing» would be accepted as what it blocks
    wait = {'kind': 'ask', 'id': park['limit'], 'at': park['at'], 'until': None} if park.get('by') == 'limit' else None

    def change(one):
        one.update(state=missions.PARKED, wait=wait, order=dict(NO_ORDER), park=park)
        _note({'what': 'why parked', **park}, one)
    missions.update(key, rec['id'], change)
    print(f'PARKED {rec["id"]}{also}')
    if _of_his(rec) and park.get('by') == 'hour':
        print(f'Name it in your next message to him, with the hour it is taken up again: '
              f'{_local(util.parse_ts(park["until"]))}')
    return 0


# --------------------------------------------------------------------------------------------------------------- audit

def _replaced(locks):
    from . import own_sessions
    return own_sessions.replaced(locks)


def _covered(key, ids, cwd, repo):
    if any(rec and rec['state'] != missions.CLOSED for rec in (missions.for_session(key, one) for one in ids)):
        return True
    rec = missions.for_worktree(key, cwd) if cwd and os.path.realpath(cwd) != repo else None
    return bool(rec and rec['state'] != missions.CLOSED)


def _proposal(project, row, ids, scope):
    """The `mission open` line that the role record, the change, the branch and the title of a session suggest."""
    cwd = row.get('cwd') or ''
    checkout = work_steps.checkout_of(cwd) if os.path.isdir(cwd) else None
    top = checkout[0] if checkout else None
    branch = work_steps.branch(top) if top and top != project['checkout'] else ''
    role = work_role.read(*ids) or {}
    new = work_steps.new_changes(top, top) if top and branch else []
    slug = role.get('slug') or (new[0] if len(new) == 1 else None)
    title = ' '.join(str(row.get('title') or 'no title').split())
    argv = ['mission', 'open', '--goal', title, '--source', f'spec:{slug}' if slug else f'backlog:{title}']
    if slug:
        argv += ['--slug', slug, '--votes', '<vote>', '<vote>', '<vote>']
    elif branch and role.get('role') != work_role.SUPPORT:
        argv += ['--finish', 'integration']
    else:
        argv += ['--finish', '<what shows that it is finished>']
    if branch:
        argv += ['--worktree', top, '--branch', branch]
    if scope:
        argv += ['--scope', scope]
    return shlex.join(argv)      # a title is data: pasted into a shell it must run nothing


def cmd_audit(args):
    project, key = _project(args)
    locks = [one for one in lock_mod.all_lock_files() if lock_mod.base_key_of(one) == key]
    root = {one.get(field) for one in locks if not one.get('subproject') for field in ('session_id', 'mailbox', 'closer',
                                                                                      'reports')}
    helpers = {one.get(field) for one in locks for field in ('mailbox', 'closer', 'reports')}
    replaced, mine = _replaced(locks), set(_caller_ids())
    rows = census.collect_sessions(project, False, {}, all_scopes=True)
    checkout = project['checkout']
    still = providers.pause_of(checkout) and 'paused' or providers.fallback_of(project=checkout) and 'in the reserve mode'
    left_out = asleep.entries(checkout)
    found = 0
    for row in rows:
        ids = [one for one in dict.fromkeys((row['id'], row.get('cli'))) if one]
        if set(ids) & ((root | helpers | mine) - {None}) or left_out and asleep.holds(row['id'], row.get('cwd'), ids):
            continue
        try:
            covered = _covered(key, ids, row.get('cwd'), project['checkout'])
        except missions.MissionError as exc:
            print(f'NOT KNOWN {row["id"]}: {exc.text}')
            continue
        if set(ids) & replaced:
            print(f'REPLACED {row["id"]} «{row.get("title")}»: hand over what it has and archive it')
        elif covered:
            continue
        elif still:
            print(f'LEFT OUT {row["id"]}: its project is {still}')
        else:
            scope = next((one['subproject'] for one in locks
                          if one.get('subproject') and one.get('session_id') in ids), None)
            print(f'PROPOSE {row["id"]}: {_proposal(project, row, ids, scope)}')
        found += 1
    seen = {one for row in rows for one in (row['id'], row.get('cli'))}
    for one in locks:
        if one.get('subproject') and one.get('session_id') not in seen and not asleep.lock(one):
            print(f'LOCK {one["subproject"]}: its session {one.get("session_id")} is not open; release it or give it a '
                  f'mission')
            found += 1
    for rec in missions.all(key):
        rest = rec.get('remaining')
        if isinstance(rest, dict) and rest.get('class') == 'third' and not rest.get('confirmed'):
            print(f'CONFIRM {rec["id"]}: «{rest["what"]}» is left to «{rest["who"]}», looked up at «{rest.get("where")}»; '
                  f'once checked: mission wait {rec["id"]} --confirm')
    _tell_set_aside(missions.all(key))
    if left_out:
        print(f'LEFT OUT {", ".join(sorted(left_out))}: asleep by order')
    print(f'{found} without a mission. Nothing was written.')
    return 0


# -------------------------------------------------------------------------------------------------------------- orders

def cmd_order_add(args):
    _, key = _project(args)
    sessions = census.session_aliases(args.session) if args.session else _caller_ids()
    try:
        at = order_rows.ordered_at(args.words, sessions, MIN_MESSAGE)
    except OSError as exc:
        _fail(missions.EXIT_REFUSED, f'what he wrote there could not be read: {exc}')
    if not at:
        _fail(missions.EXIT_REFUSED, f'those words are not, letter by letter, in a message or a dialog answer he typed here (with fewer '
                                     f'than {MIN_MESSAGE} characters, they are the whole message; --session names where)')
    row = order_rows.add(key, args.words, at, args.again)
    print(f'ORDER {row["id"]} {row["date"]} «{row["words"]}»' + _times(row))
    print(f'Open what does it with --source order:{row["id"]}')
    return 0


def _carried(rec):
    carrier = missions.carrier_of(rec)
    return f'{rec["id"]} ({rec["state"]}{", " + carrier["kind"] + " " + carrier["id"] if carrier else ""})'


def _times(row):
    """How many times he has given the order, and when he last did."""
    return f' | given {len(row["times"])} times, last {_local(row["times"][-1])}' if len(row['times']) > 1 else ''


def cmd_orders(args):
    _, key = _project(args)
    rows = []
    for one in order_rows.ids(key):
        try:
            rows.append(order_rows.get(key, one))
        except missions.MissionError as exc:
            print(f'UNREADABLE {one}: {exc.text}')
    for row in sorted(rows, key=lambda one: str(one['date'])):
        carried = order_rows.carriers_of(key, row)
        accepted = row['accepted']
        print(f'{row["id"]} {row["date"]} | {order_rows.state(key, order_rows.since_repeated(row, carried))} | '
              f'{", ".join(map(_carried, carried)) or "-"} | last progress {order_rows.last_progress(carried)} | '
              f'«{row["words"]}»' + (f' | accepted by {accepted["by"]} {accepted["at"]}' if accepted else '') + _times(row))
    for rec in order_rows.without_row(key, rows):
        print(f'NO ROW {rec["id"]}: source «{rec["source"]["ref"]}», his words are not recorded (`mission order-add`) | '
              f'{order_rows.state(key, [rec])}')
    for one in missions.damaged(key):
        print(f'UNREADABLE {one}: {missions.path_of(key, one)}')
    return 0


def cmd_order_accept(args):
    _, key = _project(args)
    row = order_rows.accept(key, args.row, _caller_ids())
    print(f'ACCEPTED {row["id"]} by {row["accepted"]["by"]}')
    return 0


# -------------------------------------------------------------------------------------------------------------- parser

def register(sub):
    """Hang `mission` from the subparsers of a parser."""
    parser = sub.add_parser('mission', help='the record of each piece of work: goal, owner, finish and its state')
    verbs = parser.add_subparsers(dest='verb', required=True)

    def add(name, func, mission=True, text=None):
        one = verbs.add_parser(name, help=text, description=text)
        if mission:
            one.add_argument('id', help='the id of the mission')
        one.add_argument('--dir', default=None, help='a folder of the repository (default: the current one)')
        one.set_defaults(func=func)
        return one

    def workplace(one):
        one.add_argument('--worktree', metavar='PATH', help='the worktree where it is done')
        one.add_argument('--branch', metavar='NAME', help='its branch')
        one.add_argument('--paths', nargs='+', metavar='PATH', help='the files and folders it will change')
        one.add_argument('--brief', metavar='FILE', help='the brief of its carrier; a copy is kept with the record')

    effort_cmd.register(add)
    p = add('open', cmd_open, mission=False, text='record a piece of work')
    p.add_argument('--goal', required=True, help='what has to be achieved, in one line')
    p.add_argument('--source', required=True, metavar='KIND:REF', help=f'{"|".join(missions.SOURCE_KINDS)}:<reference>')
    p.add_argument('--finish', nargs='+', metavar='PART', help=f'how one knows it is finished. {missions.finish_help()}. '
                   'A feature without it gets its steps, tasks, integration, deployment where authorised, and proofs')
    p.add_argument('--kind', choices=missions.KINDS, help='default: feature with --slug, support without')
    p.add_argument('--slug', help='the OpenSpec change')
    p.add_argument('--votes', nargs='+', metavar='VOTE', help='a feature: steps or direct, from three or five agents')
    p.add_argument('--process', choices=VOTES, help='the process he decided, with --his-words, in place of --votes')
    p.add_argument('--his-words', help='--process: what he wrote, letter by letter')
    p.add_argument('--session', help='--process: the session he wrote it in (default: this one)')
    p.add_argument('--only-documents', action='store_true', help='a feature that is only documents')
    p.add_argument('--carrier', metavar='LOCAL_ID', help='the open session that already does it')
    p.add_argument('--owner', help='root, or the mission it hangs from (default: that of this session, else root)')
    p.add_argument('--scope', default='main', help='the subproject')
    p.add_argument('--size', choices=effort.CLASSES, help='the class of its budget (default: by kind)')
    p.add_argument('--damage', choices=effort.DAMAGE, help='what a failure would do: high for data, security, '
                   'shared or irreversible things (default: low)')
    p.add_argument('--check', choices=effort.LEVELS, help='default: touched, full with damage high')
    p.add_argument('--why', help='the reason of a budget or a level above the default')
    workplace(p)
    p = add('list', cmd_list, mission=False, text='the missions of the repository')
    p.add_argument('--all', action='store_true', help='the closed ones too')
    add('show', cmd_show, text='one record, and what its finish still misses')
    p = add('step', cmd_step, text='say where it is done, order its carrier, or replace it')
    p.add_argument('what', nargs='?', choices=('order', 'replace'))
    p.add_argument('--action', help='order: the one concrete action')
    p.add_argument('--proof', help='order: what will show that it was done')
    p.add_argument('--message', help='order: words, or the record id, of the message that already sent it')
    p.add_argument('--until', help='order: its hour, ISO time')
    p.add_argument('--minutes', type=int, help='order: its hour, from now (default and most: order_max_min)')
    workplace(p)
    p = add('wait', cmd_wait, text='record what holds its deadline, or put off the day of a rest')
    p.add_argument('--on', metavar='KIND:ID', help='cloud:<run>, job:<id>, mission:<id>, ask:<queue item> or third:<who>')
    p.add_argument('--until', help='the end of the wait, ISO time')
    p.add_argument('--minutes', type=int, help='the end of the wait, from now')
    p.add_argument('--clear', action='store_true', help='it waits no more')
    p.add_argument('--day', metavar='YYYY-MM-DD', help='the next day the root looks at what was left to it')
    p.add_argument('--settled', metavar='WHAT', help='the rest is over: what happened')
    p.add_argument('--confirm', action='store_true', help='the root has checked that its rest depends on that third party')
    p.add_argument('--answered', help='with --day, from the second time: what the third party answered')
    p.add_argument('--where', help='with --day, from the second time: where that was looked up')
    p = add('done', cmd_done, text='end it, with its finish proved on disk')
    p.add_argument('--slug', help='name the change of a mission opened without one')
    p.add_argument('--remaining', nargs=2, metavar=('WHAT', 'WHO'),
                   help='what is left is not its own. WHO: a third party, ask:<queue item>, or root with --by')
    p.add_argument('--commit', metavar='SHA', help='the commit of main that holds a branch deleted before any look')
    p.add_argument('--discarded', metavar='WHY', help='why own commits are not in the main branch, once for all of them')
    p.add_argument('--where', help='needed with a third party: where it was looked up that it depends on them')
    p.add_argument('--by', metavar='ID', help='the open mission that will do what is left to the root')
    p.add_argument('--day', metavar='YYYY-MM-DD', help='when the root looks at it again (default: tomorrow)')
    def his(one):
        one.add_argument('--his-words', help='what he wrote that sets it aside, letter by letter')
        one.add_argument('--session', help='the session he wrote it in (default: this one)')
        one.add_argument('--limit', metavar='ask:ID', help='the hard limit of the question queue that holds it')

    p = add('close', cmd_close, text='close it after looking at the disk')
    p.add_argument('--why', help='needed when something of its finish is not proved')
    p.add_argument('--no-work', metavar='WHY', help='his later message in its carrier asks for nothing more')
    his(p)
    p = add('sign', cmd_sign, text='say that you checked its proofs or its deployment; never its carrier')
    p.add_argument('parts', nargs='+', choices=('proofs', 'deployment'))
    add('reopen', cmd_reopen, text='it is not done after all').add_argument('--why', required=True, help='what fails')
    p = add('park', cmd_park, text='set it aside; an order of his takes his words, a queued limit or an hour')
    p.add_argument('--why', required=True)
    his(p)
    p.add_argument('--until', help='the hour it is taken up again, ISO time (at most a day away)')
    p.add_argument('--minutes', type=int, help='the same, from now')
    p = add('reject', cmd_reject, text='he rejected what was delivered')
    p.add_argument('--his-words', required=True, help='what he wrote, letter by letter')
    p.add_argument('--session', help='the session he wrote it in (default: this one)')
    add('present', cmd_present, text='what he was shown').add_argument('--what', required=True, help='a file or an address')
    add('audit', cmd_audit, mission=False, text='sessions and locks without a mission, and one proposed for each')
    p = add('order-add', cmd_order_add, mission=False, text='one row for an order of the developer, in his words')
    p.add_argument('--words', required=True, help='what he wrote, letter by letter')
    p.add_argument('--session', help='the session he wrote it in (default: this one)')
    p.add_argument('--again', metavar='ROW', help='the order he had already given in other words')
    add('orders', cmd_orders, mission=False, text='the list of his orders, with the state read from disk')
    p = add('order-accept', cmd_order_accept, mission=False, text='accept an order somebody else carried out')
    p.add_argument('row', help='the id of the order')


def run(args):
    try:
        return args.func(args)
    except missions.MissionError as exc:
        print(exc.text, file=sys.stderr)
        return exc.code


def main(argv):
    parser = argparse.ArgumentParser(prog='supervisor-lock')
    register(parser.add_subparsers(dest='cmd', required=True))
    return run(parser.parse_args(['mission', *argv]))


if __name__ == '__main__':      # the gate of the root judges the command, not this module
    print('Esto se usa con `~/.claude/scripts/supervisor-lock mission …`.', file=sys.stderr)
    sys.exit(2)
