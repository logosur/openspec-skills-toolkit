"""`supervisor-lock mission budget` (change `proportionate-effort`): what a budget is, and the exits of one that was passed.

An excess ends in one of four exits, decided by whoever audits it and never by whoever spends. Nothing here asks the
developer anything, stops a process or lowers what is never cut."""
import os
import re
import subprocess
import time

from . import carriers, census, effort, mission_progress, missions, signing, stalls, util, waits

EXITS = ('cut', 'replace', 'enough', 'justified')
ASKED = ('needed', 'elsewhere', 'cheaper', 'if_stopped')
NEVER_DROPPED = re.compile(r'\b(?:checks?|tests?|verif\w*|backups?|cop(?:y|ies))\b', re.I)


def register(add):
    p = add('budget', cmd_budget, text='its budget, and the exit of one that was passed (`budget root` for the root)')
    p.add_argument('--task', help='a helper or a check of the mission, by its id')
    p.add_argument('--decide', choices=EXITS)
    p.add_argument('--needed', choices=('yes', 'no'), help='does the goal need it?')
    p.add_argument('--elsewhere', help='no, or where it is done already')
    p.add_argument('--cheaper', help='no, or how it is done for less')
    p.add_argument('--if-stopped', help='what is lost if it stops here')
    p.add_argument('--datum', help='justified: commit:<ref>, file:<path>, cloud:<run> or job:<id>')
    p.add_argument('--drops', help='cut: what is dropped')
    p.add_argument('--noted', help='enough: what is left, as a note that holds nothing')
    p.add_argument('--minutes', type=int, help='cut, replace, --lower and --raise: the minutes of the new budget')
    p.add_argument('--check', choices=effort.LEVELS)
    p.add_argument('--lower', action='store_true', help='its carrier lowers its budget or its level')
    p.add_argument('--raise', dest='raised', action='store_true', help='the root raises it')
    p.add_argument('--why', help='--lower and --raise: the reason')


def _fail(text, code=missions.EXIT_REFUSED):
    raise missions.MissionError(code, text)


def carries(rec, session, agent):
    """True when this session, or this subagent of it, carries or carried the mission."""
    if not rec:
        return False
    own = set(census.session_aliases(session)) | {session}
    for one in [missions.carrier_of(rec), *(rec.get('past_carriers') or []), missions.pending_of(rec)]:
        if not one:
            continue
        if one.get('kind') == 'session':
            if not agent and one.get('id') in own:
                return True
        elif agent:             # a subagent is recorded by the call that launched it
            found = carriers.launched_by(one.get('id'), None if session.startswith('local_') else session)
            if agent == one.get('id') or found and found[0] == agent:
                return True
    return False


def _caller(item):
    """(session, agent) the hook saw running this command."""
    session = os.environ.get('CLAUDE_CODE_SESSION_ID')
    agent = signing.taken(session, item, verb='budget') if session else None
    if agent is None:
        _fail('no control saw who runs this: run `supervisor-lock mission budget` in its own command')
    return session, agent


def _is_root(project, session):
    """True when `session` is the one that holds the lock of the project."""
    own = set(census.session_aliases(session)) | {session}
    ids = {lock.get('session_id') for lock in signing.root_of(project['checkout'])[1]}
    return bool(own & ids)


def datum_exists(datum, rec, project):
    kind, _, ref = str(datum or '').partition(':')
    if not ref:
        return False
    folder = (rec or {}).get('worktree') or project['checkout']
    if kind == 'commit':
        return subprocess.run(['git', '-C', folder, 'rev-parse', '--verify', '--quiet', '--end-of-options', ref + '^{commit}'],
                              capture_output=True, timeout=20).returncode == 0
    if kind == 'file':
        return os.path.isfile(os.path.join(folder, ref))
    if kind == 'cloud':
        return waits.cloud_run_state(ref) is not None
    return kind == 'job' and waits.detached_state(ref, stalls.Machine().snap)[0] != 'unknown'


def _answers(args):
    missing = [name for name in ASKED if not getattr(args, name)]
    if missing:
        _fail('a decision answers all four: ' + ', '.join('--' + name.replace('_', '-') for name in missing),
              missions.EXIT_USAGE)
    return {name: util.clip(getattr(args, name)) for name in ASKED}


def _justified(args, rec, project, answers):
    if answers['needed'] != 'yes' or answers['elsewhere'] != 'no' or answers['cheaper'] != 'no':
        _fail('what the goal does not need, is done elsewhere or can be done for less is not justified: `cut`, `replace` '
              'or `enough`')
    if not datum_exists(args.datum, rec, project):
        _fail('`justified` takes a datum that exists: --datum commit:<ref>, file:<path>, cloud:<run> or job:<id>')


def _keeps_the_level(args, budget):
    if budget.get('damage') == 'high' and (args.check == 'touched' or NEVER_DROPPED.search(args.drops or '')):
        _fail('with damage `high` no exit lowers the level or drops a check')


def _restart(budget, minutes, **fields):
    """The budget starts again, now, with `minutes`, and the tokens that go with them."""
    first = budget.get('first') or {'minutes': budget['minutes'], 'tokens': budget['tokens']}
    return dict(budget, first=first, minutes=minutes, since=util.now_iso(),
                tokens=int(first['tokens'] * minutes / first['minutes']), **fields)


def _within_first(args, budget, needed=True):
    first = (budget.get('first') or budget)['minutes']
    if args.minutes is None and not needed:
        return first
    if not args.minutes or not 0 < args.minutes <= first:
        _fail(f'--minutes: what is left of it, at most the {first} of the first budget')
    return args.minutes


def _change_budget(args, key, project, rec, budget):
    """`--lower`, of its carrier, and `--raise`, of the root: both with their reason."""
    session, agent = _caller(rec['id'])
    if args.lower and not carries(rec, session, agent):
        _fail('only whoever carries a mission lowers its budget')
    if args.raised and (agent or not _is_root(project, session) or carries(rec, session, agent)):
        _fail('only the root raises a budget; its carrier may only --lower it')
    if not args.why or not (args.minutes or args.check):
        _fail('say --why, and the --minutes or the --check', missions.EXIT_USAGE)
    minutes, level = args.minutes or budget['minutes'], args.check or budget['check']
    up = minutes > budget['minutes'] or (level, budget['check']) == ('full', 'touched')
    down = minutes < budget['minutes'] or (level, budget['check']) == ('touched', 'full')
    if args.lower and (up or not down) or args.raised and (down or not up) or minutes <= 0:
        _fail('--lower takes less than what it has, and --raise more')
    if level != 'full' and budget.get('damage') == 'high':
        _fail('with damage `high` the level stays `full`')
    new = dict(budget, minutes=minutes, check=level, tokens=int(budget['tokens'] * minutes / budget['minutes']),
               **{'from': f'{"carrier" if args.lower else "root"} {agent or session}: {util.clip(args.why)}'})
    _store(key, rec, new)
    print(effort.line(new))


def _store(key, rec, budget, **fields):
    def change(one):
        one.update(budget=budget, **fields)
    missions.update(key, rec['id'], change)
    effort.settle(key, rec['id'])


def _task(args, key, project, rec, budget):
    """A decision about a helper or a check is its carrier's or the root's, and stays in the mission."""
    session, agent = _caller(rec['id'])
    if not (carries(rec, session, agent) or not agent and _is_root(project, session)):
        _fail('a helper or a check is audited by whoever carries the mission, and by the root')
    answers = _answers(args)
    if args.decide == 'justified':
        if args.task in (budget.get('tasks') or {}):
            _fail('it was decided once already: `cut`, `replace` or `enough` what is left of it')
        _justified(args, rec, project, answers)
    _keeps_the_level(args, budget)
    made = {'decide': args.decide, 'by': agent or session, 'at': util.now_iso(), **answers,
            **{name: value for name, value in (('datum', args.datum), ('drops', args.drops)) if value}}
    _store(key, rec, dict(budget, tasks={**(budget.get('tasks') or {}), args.task: made}))
    print(f'BUDGET {rec["id"]} task {args.task}: {args.decide}. Stopping it, if that is the exit, is done by its auditor')


def _mission(args, key, project, rec, budget):
    from . import mission_cmd
    session, agent = _caller(rec['id'])
    parent = rec.get('owner') != missions.ROOT and missions.get(key, rec.get('owner'))
    if carries(rec, session, agent):
        _fail('whoever carries a mission does not decide about its own spending: the root decides, or whoever carries the '
              'mission it hangs from')
    if not (not agent and _is_root(project, session) or carries(parent, session, agent)):
        _fail('the exit of a mission is decided by the root, or by whoever carries the mission it hangs from')
    answers, exits = _answers(args), budget.get('exits') or []
    _keeps_the_level(args, budget)
    made = {'decide': args.decide, 'by': agent or session, 'at': util.now_iso(), **answers}
    fields = {}
    if args.decide == 'justified':
        if any(one.get('decide') == 'justified' for one in exits):
            _fail('a budget is justified once: `cut`, `replace` or `enough`')
        _justified(args, rec, project, answers)
        made['datum'] = args.datum
        new = _restart(budget, _within_first(args, budget, needed=False))
    elif args.decide == 'cut':
        if not args.drops:
            _fail('--drops: what is dropped', missions.EXIT_USAGE)
        made['drops'] = util.clip(args.drops)
        new = _restart(budget, _within_first(args, budget), check=args.check or budget['check'])
    elif args.decide == 'replace':
        new = _restart(budget, _within_first(args, budget, needed=False))
    else:
        left = mission_progress.missing(rec)
        if left:
            _fail('not enough yet, its finish is missing:\n' + '\n'.join(f' - {one}' for one in left), missions.EXIT_UNPROVED)
        mission_cmd._not_before_he_saw_it(key, rec, missions.EXIT_UNPROVED)
        if args.noted:
            made['noted'] = util.clip(args.noted)
        new = dict(effort.ended(key, rec) or budget)
        fields = {'state': missions.DONE, 'wait': None, 'order': dict(mission_cmd.NO_ORDER)}
    made['minutes'] = new['minutes']
    new['exits'] = [*exits, made]

    def change(one):
        one.update(budget=new, **fields)
        if args.decide == 'replace':
            missions.drop_carrier(one)          # no earlier order is needed: the excess is the reason
            one['order'] = dict(mission_cmd.NO_ORDER)
        mission_cmd._note({'what': f'budget {args.decide}', 'by': agent or session}, one)
    missions.update(key, rec['id'], change)
    effort.settle(key, rec['id'])
    print(f'BUDGET {rec["id"]}: {args.decide}. {effort.line(new)}' + (
        f'. Launch its new carrier with the line: Mission: {rec["id"]}' if args.decide == 'replace' else ''))


def _root(args, key, project):
    session, agent = _caller('root')
    if args.decide != 'justified':
        _fail('the spending of the root is justified by another agent, or the root stops spending', missions.EXIT_USAGE)
    if not agent or not _is_root(project, session):
        _fail('the root does not justify its own spending: a subagent that is not its own thread does')
    answers = _answers(args)
    _justified(args, None, project, answers)
    state = effort.load(key)
    state.update(root_until=time.time() + 3600, root_since=None,
                 root_exits=[*(state.get('root_exits') or [])[-19:],
                             {'by': agent, 'at': util.now_iso(), 'datum': args.datum, **answers}],
                 found=[one for one in state.get('found') or () if one[0] != 'root'])
    effort.save(key, state)
    print('BUDGET root: justified for one hour')


def cmd_budget(args):
    from . import mission_cmd
    project, key = mission_cmd._project(args)
    if args.id == missions.ROOT:
        return _root(args, key, project) or 0
    rec = mission_cmd._existing(key, args.id)
    state, now = effort.load(key), time.time()
    budget = effort.budget_now(key, rec, state, now)
    if not (args.decide or args.lower or args.raised):
        got = effort.spent(key, rec, state, now)
        print(effort.line(budget))
        print(f'spent: {got["minutes"]} min, {got["tokens"] / effort.MTOK:.1f} Mtok; from {budget.get("from")}')
        for one in budget.get('exits') or ():
            print(f'exit: {one["decide"]} by {one["by"]} at {one["at"]}')
        return 0
    if rec['state'] != missions.OPEN:
        _fail(f'mission {rec["id"]} is {rec["state"]}')
    if args.lower or args.raised:
        part = _change_budget
    else:
        part = _task if args.task else _mission
    part(args, key, project, rec, budget)
    return 0
