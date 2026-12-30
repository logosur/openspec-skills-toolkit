"""`supervisor-lock orders …`: what a session, its reader and the developer's listing ask of the ledger of orders.

A verdict, a cut, a review, a check of real use and what replaces or repeats what are not here: they are recorded by
who accepts (`independent-acceptance`) through the library, never by a command the author of the work could run.
Standard library only.
"""
import json
import os
import sys
import time

from . import census, order_ledger as ledger, order_place, refusal, rollout, util

ACTIONS = ('list', 'show', 'find', 'claim', 'reader', 'place', 'requests', 'line', 'answering', 'result', 'ask',
           'withdraw-request', 'answered', 'take-back', 'wait', 'before-install', 'told', 'controls')
NOT_WATCHED = ('Not watched: work made on another machine or in the cloud, and what was integrated before the list was '
               'installed here.')


def add_arguments(parser):
    parser.add_argument('action', choices=ACTIONS)
    parser.add_argument('words', nargs='*', help='the order or request the action is about, or the words to find')
    parser.add_argument('--session', metavar='ID', help='the session asked about (default: the calling one)')
    parser.add_argument('--since', type=int, default=86400, help='claim: seconds back')
    parser.add_argument('--why', help='the reason')
    parser.add_argument('--quote', '--words', dest='quote', help='take-back: his words, copied')
    parser.add_argument('--text', help='result: what is told of it')
    parser.add_argument('--until', type=int, help='wait: its end, seconds since 1970')
    parser.add_argument('--what', help='wait: what is waited for')
    parser.add_argument('--token', help='place: the token of the brief')
    parser.add_argument('--answer', metavar='FILE', help="place: the reader's JSON, `-` for standard input")
    parser.add_argument('--for-vote', action='store_true', help='list: what the voters of a new order read')
    parser.add_argument('--question', action='store_true', help='answering: the text answers a direct question')
    parser.add_argument('--progress', action='store_true', help='answering: the text is news of the work')


# ---------------------------------------------------------------- the listing

def unwatched():
    """The folders of sessions of projects that no supervision watches."""
    from . import lock as lock_mod  # local: lock imports the callers of this module
    watched = {one.get('checkout') for one in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(one)}
    found = set()
    records = [*census.read_json_files(os.path.join(census.cli_dir(), '*.json')),
               *census.read_json_files(census.app_glob(), live_only=True)]
    for rec in records:
        cwd = rec.get('cwd')
        if isinstance(cwd, str) and os.path.isdir(cwd):
            try:
                project = rollout.project_of(cwd)
            except SystemExit:
                continue
            if project not in watched:
                found.add(project)
    return sorted(found)


def _told():
    record = util.read_json(rollout.state_file('told.json'))
    return set(record.get('projects', [])) if isinstance(record, dict) else set()


def listing(directory, session=None):
    data = ledger.fill(directory)
    lines = []
    if data is None:
        lines.append(order_place.UNREADABLE)
    else:
        book = ledger.view(directory)
        rows = book.rows_of(session) if session else data['requests']
        for row in rows:
            order = book.order(row['order'])
            marks = [order['state']]
            if order['read_at'] is None:
                marks.append('not read')
            if not order['delivered']:
                marks.append('not delivered')
            if row['waits_for']:
                marks.append(f'waits for {row["waits_for"]}')
            if order['state'] == 'open' and not order['held_by']:
                marks.append('nobody has it')
            lines.append(f'{row["id"]} [{"; ".join(marks)}] «{order_place._short(book, row)}»')
        for order in data['orders']:
            missing = book.words_of(order['id']).get('missing')
            if missing:
                lines.append(f'order {order["id"]} is open again: what carried it is missing in {", ".join(missing)}')
        late = [line for _, line in ledger.late(book)]
        if late and not data['supervisors']:
            lines.append(f'{len(late)} late and nobody watches this project:')
        lines += late
        if data['unread']:
            lines.append(f'{data["unread"]} transcripts could not be read')
        if book.private['bad_talk']:
            lines.append(f'{len(book.private["bad_talk"])} stretches of a call could not be read: they may hold requests')
        if data['stopped']:
            lines.append(f'everything is stopped by his words since {ledger.day(data["stopped"]["moment"])}')
    found = unwatched()
    lines.append(NOT_WATCHED)
    if found:
        lines.append('Without supervision, not watched: ' + ', '.join(found))
        if set(found) - _told():
            lines.append('TELL him once that these are not watched, then run `supervisor-lock orders told`.')
    return '\n'.join(lines)


def controls():
    lines = rollout.notes()
    note = refusal.declared()[1]
    if note:
        lines.append(note)
    lines += [f'a refusal without a declared name holds nobody: {name} ({one["times"]} times)'
              for name, one in sorted(refusal.undeclared().items())]
    return '\n'.join(lines) or 'no control has acted yet'


# ---------------------------------------------------------------- the command

def _refuse(reason):
    refused = refusal.refusal(rollout.LEDGER_CONTROL, reason)
    if not refusal.acts(refused):
        print(f'note: {reason}', file=sys.stderr)
        return 0
    print(f'REFUSED: {reason}', file=sys.stderr)
    return 3


def cmd_orders(args):
    directory = args.dir or os.getcwd()
    session = args.session or os.environ.get('CLAUDE_CODE_SESSION_ID')
    action, words = args.action, args.words
    needs = {'show': 1, 'find': 1, 'result': 1, 'ask': 1, 'withdraw-request': 1, 'answered': 1, 'take-back': 1, 'wait': 1}
    if len(words) < needs.get(action, 0):
        return _refuse(f'`orders {action}` needs what it is about')
    if action in ('claim', 'reader', 'requests', 'line', 'answering', 'result', 'ask', 'withdraw-request', 'answered',
                  'take-back', 'wait') and not session:
        return _refuse('--session is required outside a session')
    target = words[0] if words else None

    if action == 'list':
        if args.for_vote:
            ledger.fill(directory)
            print(json.dumps(ledger.for_vote(directory), indent=2, ensure_ascii=False))
        else:
            print(listing(directory, args.session))
        return 0
    if action == 'controls':
        print(controls())
        return 0
    if action == 'told':
        rollout.write_private(rollout.state_file('told.json'), {'at': int(time.time()), 'projects': unwatched()})
        return 0
    if action in ('show', 'find', 'before-install'):
        ledger.fill(directory)
        found = (ledger.show(directory, target) if action == 'show' else
                 ledger.find(directory, ' '.join(words)) if action == 'find' else ledger.before_install(directory))
        if action == 'show' and not found:
            return _refuse(f'there is no order {target}')
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    if action == 'claim':
        ledger.fill(directory)
        found = ledger.claim(directory, session, int(time.time()) - args.since, int(time.time()) + 60)
        print(' '.join([found['word'], *found['ids']]))
        return 0
    if action == 'reader':
        found = order_place.brief(directory, session)
        print(found['text'] if found else 'nothing to read')
        return 0
    if action == 'place':
        if not args.token or not args.answer:
            return _refuse('`orders place` needs --token and --answer')
        try:
            if args.answer == '-':
                answer = json.load(sys.stdin)
            else:
                with open(args.answer, encoding='utf-8') as fh:
                    answer = json.load(fh)
        except (OSError, ValueError) as exc:
            return _refuse(f'the answer is not readable JSON: {exc}')
        why = order_place.place(directory, answer, args.token)
    elif action == 'requests':
        print(order_place.list_text(directory, session))
        return 0
    elif action == 'line':
        shown = order_place.line(directory, session)
        if shown:
            print(shown)
        return 0
    elif action == 'answering':
        why = order_place.answering(directory, session, target, args.question, args.progress)
    elif action == 'result':
        why = order_place.result(directory, target, args.text or '', session)
    elif action == 'ask':
        why = ledger.ask_acceptance(directory, target, session)
    elif action == 'withdraw-request':
        why = ledger.withdraw_request(directory, target, args.why, session)
    elif action == 'answered':
        why = ledger.close_answered(directory, target, args.why, session)
    elif action == 'take-back':
        why = ledger.take_back(directory, target, args.quote or '', session)
    else:
        why = ledger.wait(directory, target, args.what or 'third', args.until, session)
    return _refuse(why) if why else 0
