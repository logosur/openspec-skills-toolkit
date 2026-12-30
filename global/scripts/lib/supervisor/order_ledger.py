"""The ledger of the developer's orders (order-ledger OL1 to OL14): filled by this program from the transcripts of the
host, never by a session, so that an order nobody wrote down cannot be forgotten.

Two files per project, both only for their owner, in <state>/orders/: `<digest>.json` holds states, times and ids and
none of his words; `<digest>.words.json` holds the words, the reasons and who did what. A session reads them through
`supervisor-lock orders`, never by opening them. Acceptance is only an interface here: a verdict is recorded by whoever
accepts (`independent-acceptance`). Standard library only.
"""
import contextlib
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone

from . import census, human_turns, projects, providers, rollout, transcripts, util

FORMAT = 1
STATES = ('open', 'observing', 'accepted', 'answered', 'withdrawn', 'replaced', 'joined')
SHORT_WORDS = 12
TALK_WINDOW_S = 900
SPOKEN = re.compile(r'^\s*Spoken on a voice call,[^:]*:\s*')
COMMAND = re.compile(r'^\s*<command-(?:name|message)>')
QUOTES = '"\'«»“”‘’'
UNREADABLE = 'unknown'


# ---------------------------------------------------------------- words

def words(text):
    return re.findall(r'\w+', (text or '').casefold())


def said_in(phrase, text):
    """Whether the words of `phrase` are, one after the other, in `text`."""
    wanted, have = words(phrase), words(text)
    size = len(wanted)
    return bool(size) and any(have[at:at + size] == wanted for at in range(len(have) - size + 1))


def clipped(text, limit):
    parts = ' '.join((text or '').split()).split(' ')
    return ' '.join(parts[:limit]) + ('…' if len(parts) > limit else '')


def covered_cut(message, stretches):
    """('', spans) when the stretches, in order, are every word of the message; else (why not, []). Spaces and quotation
    marks are put aside."""
    def bare(text):
        kept = [(c.casefold(), at) for at, c in enumerate(text) if not c.isspace() and c not in QUOTES]
        return ''.join(c for c, _ in kept), [at for c, at in kept for _ in c]

    whole, places = bare(message)
    position, spans = 0, []

    def left_out(end):
        gap = whole[position:end]
        if re.search(r'\w', gap):
            return f'a stretch of his message is in none: «{message[places[position]:places[end - 1] + 1].strip()}»'
        return ''

    for one in stretches:
        text = str(one.get('text') or '')
        part = bare(text)[0]
        found = whole.find(part, position) if part else -1
        if found < 0:
            return f'not in his message, or not in this order: «{text}»', []
        why = left_out(found)
        if why:
            return why, []
        position = found + len(part)
        spans.append((found, position))
    why = left_out(len(whole))
    return (why, []) if why else ('', spans)


def digest_of(sentences):
    """What `results` keeps of the sentences that tell an acceptance (D3): comparable, and none of their words."""
    text = ' '.join(re.sub(r'^\s*\w+\s*:', '', str(one)) for one in sentences)
    return hashlib.sha256(' '.join(re.split(r'[\W_]+', text.casefold())).strip().encode()).hexdigest()[:16]


# ---------------------------------------------------------------- the two files

def project_at(directory):
    return projects.resolve(directory)


def name_of(checkout):
    return hashlib.sha256(os.path.realpath(checkout).rstrip('/').encode()).hexdigest()[:16]


def path_of(checkout, suffix='.json'):
    return rollout.state_file(name_of(checkout) + suffix)


def read(checkout):
    """(the public ledger or None, 'ok' | 'missing' | 'damaged' | 'newer')."""
    try:
        with open(path_of(checkout), encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None, 'missing'
    except (OSError, ValueError):
        return None, 'damaged'
    if not isinstance(data, dict) or not isinstance(data.get('orders'), list) or not isinstance(data.get('requests'), list):
        return None, 'damaged'
    if data.get('format') != FORMAT:
        return None, 'newer'
    return data, 'ok'


def read_private(checkout):
    data = util.read_json(path_of(checkout, '.words.json'))
    data = data if isinstance(data, dict) else {}
    for key in ('orders', 'offsets', 'paths', 'cwd', 'talk', 'commands', 'recent', 'checkouts', 'briefs', 'sessions', 'rows'):
        data.setdefault(key, {})
    for key in ('unread', 'bad_talk', 'keys'):
        data.setdefault(key, [])
    data.setdefault('moves', 0)
    return data


def empty(checkout):
    return {'format': FORMAT, 'project': checkout, 'supervisors': [], 'filled_at': None, 'filled': {}, 'unread': 0,
            'raised_by': 'ledger', 'moved_at': None, 'unplaced': 0, 'corrected': 0, 'orders': [], 'requests': [],
            'stopped': None}


class Book:
    """The ledger of one project and its private words, open under its lock."""

    def __init__(self, project, data, private):
        self.project, self.checkout = project, project['checkout']
        self.data, self.private = data, private
        self.values = rollout.config()[0]
        self.now = int(time.time())

    def order(self, number):
        return next((one for one in self.data['orders'] if one['id'] == str(number)), None)

    def words_of(self, number):
        return self.private['orders'].setdefault(str(number), {})

    def rows(self, number=None):
        return [row for row in self.data['requests'] if number is None or row['order'] == str(number)]

    def row(self, ident):
        return next((row for row in self.data['requests'] if row['id'] == ident), None)

    def new_row(self, order, ident=None):
        number = order['id']
        kept = self.words_of(number)
        if ident is None:
            kept['parts'] = kept.get('parts', 0) + 1
            ident = f'{number}.{kept["parts"]}'
        return {'id': ident, 'order': number, 'rule': None, 'placed_at': self.now, 'placed_message': order['message'],
                'holds': False, 'begun_at': None, 'ready_at': None, 'said_at': None, 'told_at': None, 'waits_for': None,
                'passed_over': 0}

    def close_rows(self, order, idents=None):
        """Take the rows of an order out of the list and keep them, so that they come back with their numbers."""
        gone = [row for row in self.rows(order['id']) if idents is None or row['id'] in idents]
        kept = self.private['rows'].setdefault(order['id'], {})
        kept.update({row['id']: row for row in gone})
        self.data['requests'] = [row for row in self.data['requests'] if row not in gone]
        order['clauses']['open'] = len(self.rows(order['id']))
        return gone

    def reopen(self, order, idents=None, front=True, only_back=False):
        """The order is open again: its rows come back with their numbers and need work and an answer again."""
        kept = self.private['rows'].get(order['id'], {})
        back = [kept.pop(ident) for ident in list(kept) if idents is None or ident in idents]
        if not back and not self.rows(order['id']):
            back = [self.new_row(order)]
        for row in back if only_back else [*back, *self.rows(order['id'])]:
            row.update(ready_at=None, said_at=None, told_at=None, waits_for=None)
        self.data['requests'] = back + self.data['requests'] if front else self.data['requests'] + back
        order.update(state='open', since=self.now, asked_at=None, wait_until=None, checks=[])
        order['held_by'] = order['held_by'] or order['session']
        order['clauses']['open'] = len(self.rows(order['id']))

    def authors(self, order):
        kept = self.words_of(order['id'])
        found = {order.get('session'), order.get('held_by'), order.get('session_app'), kept.get('asked_by'),
                 (kept.get('closed') or {}).get('by')}
        return found - {None}

    def supervisors(self, subproject=UNREADABLE):
        return {one['session'] for one in self.data['supervisors'] if subproject in (UNREADABLE, one['subproject'])}

    def visible(self, session):
        """The orders of the list a session sees: all of its scope for a supervisor, its own for another."""
        aliases = set(census.session_aliases(session))
        for one in self.data['supervisors']:
            if one['session'] in aliases:
                return [order for order in self.data['orders']
                        if one['subproject'] is None or order['subproject'] in (None, one['subproject'])]
        return [order for order in self.data['orders']
                if aliases & {order['session'], order.get('held_by'), order.get('session_app')}]

    def rows_of(self, session):
        seen = {order['id'] for order in self.visible(session)}
        return [row for row in self.data['requests'] if row['order'] in seen]


def _save(book):
    data = book.data
    data['unplaced'] = sum(1 for one in data['orders'] if one['state'] == 'open' and one['read_at'] is None)
    # the public file first: an interrupted write then re-reads records that the ledger already has, and skips them
    rollout.write_private(path_of(book.checkout), data)
    rollout.write_private(path_of(book.checkout, '.words.json'), book.private)


@contextlib.contextmanager
def opened(directory, sessions=None, facts=False, fill_first=True):
    """The Book of a project, filled, under its lock; saved on the way out. None when the file cannot be trusted."""
    project = project_at(directory)
    checkout = project['checkout']
    with rollout.locked(name_of(checkout)):
        data, status = read(checkout)
        if status in ('damaged', 'newer'):
            yield None
            return
        book = Book(project, data or empty(checkout), read_private(checkout))
        if fill_first:
            _fill(book, sessions)
            if facts:
                _facts(book)
        yield book
        _save(book)


def fill(directory, sessions=None, facts=False):
    """Read what is new in the transcripts of the project. The public ledger, or None when it cannot be trusted."""
    with opened(directory, sessions=sessions, facts=facts) as book:
        return book.data if book else None


_WITHIN = []   # (seconds, session): the time a gate gives the reading, and whose transcript goes first


@contextlib.contextmanager
def within(seconds, session):
    """What a gate reads while a call waits (D11): the transcript of the session that asks, the others that changed
    while there is time, and the rest at the next one."""
    _WITHIN.append((seconds, session))
    try:
        yield
    finally:
        _WITHIN.pop()


def fill_within(directory, seconds, session):
    with within(seconds, session):
        return fill(directory)


def view(directory):
    """The Book as it was last saved, without filling it; None when there is none to trust."""
    project = project_at(directory)
    data, status = read(project['checkout'])
    return Book(project, data, read_private(project['checkout'])) if status == 'ok' else None


# ---------------------------------------------------------------- reading the transcripts

def folders(checkout):
    base = transcripts.projects_dir()
    slugs = {transcripts.slug_of(checkout)}
    listing = projects.git(['worktree', 'list', '--porcelain'], checkout) or ''
    slugs |= {transcripts.slug_of(line[9:]) for line in listing.splitlines() if line.startswith('worktree ')}
    prefix = transcripts.slug_of(checkout) + '-'
    try:
        slugs |= {name for name in os.listdir(base) if name.startswith(prefix)}
    except OSError:
        pass
    return [os.path.join(base, slug) for slug in sorted(slugs)]


def transcript_paths(checkout, sessions=None):
    found = []
    for folder in folders(checkout):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        found += [os.path.join(folder, name) for name in names
                  if name.endswith('.jsonl') and (sessions is None or name[:-6] in sessions)]
    return sorted(found)


def _content(rec):
    if rec.get('type') == 'attachment':
        return (rec.get('attachment') or {}).get('prompt')
    message = rec.get('message')
    return message.get('content') if isinstance(message, dict) else None


def classify(rec):
    """None, or what a record of a transcript means for the ledger: a message of his, talk of a call, or the output of a
    command that the application answered itself."""
    if not isinstance(rec, dict) or rec.get('isSidechain') or rec.get('isCompactSummary') or rec.get('isMeta'):
        return None
    if str(rec.get('entrypoint') or '').startswith('sdk'):
        return None
    at = util.parse_ts(rec.get('timestamp'))
    if rec.get('type') == 'system' and rec.get('subtype') == 'voice_call_talk':
        said = (rec.get('origin') or {}).get('saidAt')
        at = said / 1000 if util.num(said) else at
        lines = str(rec.get('content') or '').split('\n')
        caller = [line[len('User (voice):'):].strip() for line in lines if line.startswith('User (voice):')]
        if not caller and not any(line.startswith('Claude (voice):') for line in lines):
            return {'kind': 'bad-talk', 'at': at or 0}
        return {'kind': 'talk', 'at': at or 0, 'stretches': [one for one in caller if one]}
    if at is None or rec.get('type') not in ('user', 'attachment'):
        return None
    content = _content(rec)
    raw = content if isinstance(content, str) else ''.join(
        str(part.get('text') or '') for part in content or [] if isinstance(part, dict) and part.get('type') == 'text')
    if raw.lstrip().startswith('<local-command-stdout>'):
        return {'kind': 'command-output', 'at': at}
    result = rec.get('toolUseResult')
    if isinstance(result, dict) and isinstance(result.get('answers'), dict) and result['answers']:
        if any(isinstance(part, dict) and part.get('is_error') for part in content if isinstance(content, list)):
            return None
        text = '\n'.join(f'{question}\n{answer}' for question, answer in result['answers'].items())
        return {'kind': 'message', 'at': at, 'text': text, 'image': False, 'voice': False, 'command': False}
    if not human_turns.human_input(rec):
        return None
    text, image = human_turns.block_text(content)
    voice = bool(SPOKEN.match(text))
    text = SPOKEN.sub('', text)
    command = bool(COMMAND.match(text))
    if command:
        args = re.search(r'<command-args>(.*?)</command-args>', text, re.S)
        called = re.search(r'<command-name>(.*?)</command-name>', text, re.S)
        text = (args.group(1).strip() if args else '') or (called.group(1).strip() if called else text)
    return {'kind': 'message', 'at': at, 'text': text, 'image': image, 'voice': voice, 'command': command}


def records(path, offset=0):
    """(the records of the whole lines after `offset`, the new offset). Raises OSError."""
    with open(path, 'rb') as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(0 if offset > size else offset)
        start = fh.tell()
        data = fh.read()
    end = data.rfind(b'\n') + 1
    found = []
    for line in data[:end].splitlines():
        if b'"user"' not in line and b'queued_command' not in line and b'voice_call_talk' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            found.append(rec)
    return found, start + end


def _app_sessions():
    """{CLI id: (app id, archived)} of the records of the application."""
    found = {}
    for rec in census.read_json_files(census.app_glob()):
        if isinstance(rec.get('cliSessionId'), str):
            found[rec['cliSessionId']] = (rec.get('sessionId'), bool(rec.get('isArchived')))
    return found


def _supervisors(project):
    from . import lock as lock_mod  # local: lock imports the modules that call this one
    found = []
    for lock in lock_mod.all_lock_files():
        if lock.get('checkout') != project['checkout'] or not lock_mod.lock_still_supervises(lock):
            continue
        aliases = census.session_aliases(lock.get('session_id'))
        cli = next((one for one in aliases if not one.startswith('local_')), lock.get('session_id'))
        found.append({'subproject': lock.get('subproject'), 'session': cli})
    return found


def _subproject(project, cwd, session):
    try:
        return projects.resolve_supervision(cwd if cwd and os.path.isdir(cwd) else project['checkout'],
                                            session=session).get('subproject')
    except SystemExit:
        return None


def _shape(order_id, session, message, at, voice, subproject, app, read_at=None, delivered=True):
    return {'id': str(order_id), 'session': session, 'message': message, 'at': int(at), 'voice': voice, 'state': 'open',
            'since': int(at), 'subproject': subproject, 'times': None, 'replaced_by': None, 'progress_at': int(at),
            'held_by': session, 'asked_at': None, 'wait_until': None, 'session_app': app, 'read_at': read_at,
            'delivered': delivered, 'part_of': None, 'reach': None, 'covers': None, 'carried_by': None, 'checks': [],
            'clauses': {'total': 1, 'open': 1}, 'accepted': [], 'results': []}


def _add(book, session, message, event, app, subproject, text, delivered=True):
    number = max([0, *(int(one['id']) for one in book.data['orders']), book.private.get('last', 0)]) + 1
    book.private['last'] = number
    order = _shape(number, session, message, event['at'], event.get('voice', False), subproject, app,
                   delivered=delivered)
    book.data['orders'].append(order)
    book.words_of(number)['text'] = text
    book.data['requests'].append(book.new_row(order))
    return order


def _waits_for_nothing(book):
    """Whether no order is open, none was closed within the limits and there is no talk to read."""
    since = book.now - book.values['closed_days'] * 86400
    return not any(one['state'] in ('open', 'observing') or (one['state'] != 'joined' and one['since'] >= since)
                   for one in book.data['orders'])


def _join(book, order, parent):
    book.close_rows(order)
    order.update(state='joined', part_of=parent, since=book.now)
    order['read_at'] = order['read_at'] or book.now


def _share(stretch, message):
    def grams(text):
        found = words(text)
        return {tuple(found[at:at + 4]) for at in range(len(found) - 3)}
    mine = grams(stretch)
    if not mine:
        return 1.0 if said_in(stretch, message) else 0.0
    return len(mine & grams(message)) / len(mine)


def _delivered(stretch, at, message, when):
    return abs(when - at) <= TALK_WINDOW_S and _share(stretch, message) >= 0.8


def _take_talk(book, session, event, message, app, subproject):
    heard = book.private['talk'].get(session)
    for said in event['stretches']:
        if any(_delivered(said, event['at'], text, at) for at, text in book.private['recent'].get(session, [])):
            continue
        order = book.order(heard['order']) if heard else None
        if order and order['state'] == 'open' and order['read_at'] is None and not order['delivered']:
            if len(words(said)) < 4:
                heard['stretches'][-1][0] += ' ' + said
            else:
                heard['stretches'].append([said, event['at']])
            book.words_of(order['id'])['text'] = ' '.join(one for one, _ in heard['stretches'])
            continue
        order = _add(book, session, message, dict(event, voice=True), app, subproject, said, delivered=False)
        heard = book.private['talk'][session] = {'order': order['id'], 'stretches': [[said, event['at']]]}


def _absorb_talk(book, session, message, event):
    """What he said on a call and arrives now as a message. True when that message is the order the talk opened; else
    the moment from which the message counts."""
    heard = book.private['talk'].pop(session, None)
    order = book.order(heard['order']) if heard else None
    if not order or order['state'] != 'open':
        return False, event['at']
    inside = [(said, at) for said, at in heard['stretches'] if _delivered(said, at, event['text'], event['at'])]
    if not inside:
        return False, event['at']
    if len(inside) == len(heard['stretches']):
        order.update(message=message, delivered=True, voice=True)
        book.words_of(order['id'])['text'] = event['text']
        for row in book.rows(order['id']):
            row['placed_message'] = message
        return True, order['at']
    book.words_of(order['id'])['text'] = ' '.join(said for said, at in heard['stretches'] if (said, at) not in inside)
    return False, min(at for _, at in inside)


def _take_message(book, session, message, event, app, subproject):
    absorbed, at = _absorb_talk(book, session, message, event)
    recent = book.private['recent'].setdefault(session, [])
    recent.append([event['at'], event['text']])
    del recent[:-10]
    book.private['commands'].pop(session, None)
    if absorbed:
        return
    nothing = _waits_for_nothing(book)
    order = _add(book, session, message, dict(event, at=at), app, subproject, event['text'])
    if event['image'] and not event['text']:
        book.words_of(order['id'])['image'] = event['path']
    if event['command']:
        book.private['commands'][session] = order['id']
    bare = ' '.join(words(event['text']))
    if bare and bare in {' '.join(words(one)) for one in book.values['go_on_phrases']}:
        before = [one for one in book.data['orders'][:-1] if one['session'] == session and one['state'] != 'joined']
        order['read_at'] = order['at']
        _join(book, order, before[-1]['id'] if before else None)
    elif len(words(event['text'])) < SHORT_WORDS and nothing:
        order['read_at'] = order['at']


def _drop_command(book, session):
    number = book.private['commands'].pop(session, None)
    if number is None:
        return
    book.data['orders'] = [one for one in book.data['orders'] if one['id'] != number]
    book.data['requests'] = [row for row in book.data['requests'] if row['order'] != number]
    book.private['orders'].pop(number, None)


def _fill(book, sessions=None):
    private, data = book.private, book.data
    rollout.acts(rollout.LEDGER_CONTROL, book.checkout)          # records since when the control is here
    since = (rollout.states()[0].get(rollout.LEDGER_CONTROL) or {}).get('since') or book.now
    horizon = since - book.values['before_days'] * 86400
    matches = projects.project_dir_matcher(book.project)
    apps = _app_sessions()
    failed, found, left = [], [], []
    paths, deadline = transcript_paths(book.checkout, sessions), None
    if _WITHIN:
        seconds, first = _WITHIN[-1]
        paths.sort(key=lambda one: os.path.basename(one)[:-6] != first)
        deadline = time.monotonic() + seconds
    for number, path in enumerate(paths):
        if deadline is not None and number and time.monotonic() >= deadline:
            left = paths[number:]
            break
        session = os.path.basename(path)[:-6]
        if path not in private['offsets'] and os.path.isfile(path) and util.file_mtime(path) < horizon:
            continue
        try:
            new, offset = records(path, private['offsets'].get(path, 0))
        except OSError:
            failed.append(path)
            continue
        private['offsets'][path] = offset
        private['paths'][session] = path
        data['filled'][session] = book.now
        for position, rec in enumerate(new):
            event = classify(rec)
            if event is None or not matches(rec.get('cwd')):
                continue
            private['cwd'][session] = rec['cwd']
            event.update(path=path, message=rec.get('uuid') or f'{session}:{event["at"]}')
            found.append((event['at'], path, position, session, event))
    keys = {tuple(key) for key in private['keys']}
    known = {one['message'] for one in data['orders']}
    subprojects_of = {}
    for _, _, _, session, event in sorted(found, key=lambda one: one[:3]):
        app = (apps.get(session) or (None, False))[0]
        if session not in subprojects_of:
            subprojects_of[session] = _subproject(book.project, private['cwd'].get(session), session)
        subproject = subprojects_of[session]
        if event['kind'] == 'command-output':
            _drop_command(book, session)
            continue
        if event['kind'] == 'bad-talk':
            private['bad_talk'].append([session, int(event['at'])])
            continue
        message = event['message']
        text = ' '.join(words(event.get('text') or ' '.join(event.get('stretches', []))))
        key = (int(event['at']), text or message)
        if message in known or key in keys:
            continue
        keys.add(key)
        known.add(message)
        private['keys'].append(list(key))
        if event['kind'] == 'talk':
            _take_talk(book, session, event, message, app, subproject)
        else:
            _take_message(book, session, message, event, app, subproject)
    for order in data['orders']:
        app, archived = apps.get(order['session'], (order['session_app'], False))
        order['session_app'] = app
        if order['state'] == 'open' and apps.get(order['held_by'], (None, False))[1]:
            order['held_by'] = None
    _carriers(book)
    if sessions is not None:
        failed += [path for path in private['unread'] if os.path.basename(path)[:-6] not in sessions]
    failed += [path for path in private['unread'] if path in left]
    private['unread'] = sorted(set(failed))
    data.update(unread=len(private['unread']), supervisors=_supervisors(book.project),
                raised_by=book.values['raised_by'])
    if sessions is None and not left:
        data['filled_at'] = book.now


def carried(path, has):
    try:
        with open(os.path.expanduser(path), encoding='utf-8', errors='replace') as fh:
            return has in fh.read()
    except OSError:
        return False


def _carriers(book):
    """A standing order whose rule or control is gone, or no longer says it, is open again (OL14)."""
    for order in book.data['orders']:
        kept = book.private['orders'].get(order['id'], {})
        if order['state'] not in ('accepted', 'observing') or not kept.get('carriers'):
            continue
        missing = [one['path'] for one in kept['carriers'] if not carried(one['path'], one['has'])]
        if missing:
            kept['missing'] = missing
            book.reopen(order)


# ---------------------------------------------------------------- facts of work (OL12)

def _fingerprint(checkout):
    """What the product of a checkout is now: its commit and the content of what differs from it."""
    def run(*args):
        done = subprocess.run(['git', *args], cwd=checkout, capture_output=True, timeout=30)
        return done.stdout if done.returncode == 0 else None

    status = run('status', '--porcelain', '-z', '--untracked-files=all', '--', '.', ':(exclude).claude')
    if status is None:
        return None
    seen = hashlib.sha256((run('rev-parse', 'HEAD') or b'') + status)
    for entry in status.split(b'\0'):
        if len(entry) < 4:
            continue
        try:
            with open(os.path.join(os.fsencode(checkout), entry[3:]), 'rb') as fh:
                for block in iter(lambda: fh.read(1 << 20), b''):
                    seen.update(block)
        except OSError:
            continue
    return seen.hexdigest()[:24]


def note_fact(book, order):
    order['progress_at'] = max(book.now, order['progress_at'] + 1)
    kept = book.words_of(order['id'])
    kept['facts'] = kept.get('facts', 0) + 1


def _facts(book):
    """A commit or a change that leaves a checkout as it had never been is a fact of the one order worked there."""
    tops, by_checkout = {}, {}
    for order in book.data['orders']:
        cwd = book.private['cwd'].get(order['held_by'] or order['session'])
        if order['state'] != 'open' or not cwd or not os.path.isdir(cwd):
            continue
        if cwd not in tops:
            tops[cwd] = projects.git(['rev-parse', '--show-toplevel'], cwd)
        if tops[cwd]:
            by_checkout.setdefault(tops[cwd], []).append(order)
    for checkout, orders in by_checkout.items():
        now = _fingerprint(checkout)
        if now is None:
            continue
        seen = book.private['checkouts'].get(checkout)
        if seen is None:
            book.private['checkouts'][checkout] = [now]
            continue
        if now in seen:
            continue
        seen.append(now)
        del seen[:-200]
        begun = [one for one in orders if any(row['begun_at'] for row in book.rows(one['id']))]
        worked = begun if len(begun) == 1 else orders
        if len(worked) == 1:
            note_fact(book, worked[0])


# ---------------------------------------------------------------- operations

def _operation(directory, number, action):
    """`action(book, order)` on a filled ledger; a refusal text when there is nothing to act on."""
    with opened(directory) as book:
        if book is None:
            return 'the ledger cannot be read: nothing is recorded'
        order = book.order(number)
        if order is None:
            return f'there is no order {number}'
        return action(book, order)


def ask_acceptance(directory, number, by):
    def act(book, order):
        order['asked_at'] = book.now
        book.words_of(order['id'])['asked_by'] = by
        for row in book.rows(order['id']):
            row['waits_for'] = 'acceptance'
        note_fact(book, order)
        return ''
    return _operation(directory, number, act)


def withdraw_request(directory, number, reason, by):
    def act(book, order):
        if not str(reason or '').strip():
            return 'a request for acceptance is withdrawn with its reason'
        order['asked_at'] = None
        book.words_of(order['id']).setdefault('withdrawn_requests', []).append({'by': by, 'why': reason, 'at': book.now})
        for row in book.rows(order['id']):
            row['waits_for'] = None
        return ''
    return _operation(directory, number, act)


def _divide(book, order, row, stretches):
    """One row becomes one for each stretch; the first keeps its number."""
    kept = book.words_of(order['id'])
    message = kept.get('clauses', {}).get(row['id']) or kept.get('text', '')
    why = covered_cut(message, [{'text': one} for one in stretches])[0]
    if why:
        return why
    rows = [row] + [dict(book.new_row(order), rule=row['rule']) for _ in stretches[1:]]
    at = book.data['requests'].index(row)
    book.data['requests'][at:at + 1] = rows
    for one, text in zip(rows, stretches):
        kept.setdefault('clauses', {})[one['id']] = text
    order['clauses'] = {'total': order['clauses']['total'] + len(rows) - 1, 'open': len(book.rows(order['id']))}
    return f'{row["id"]} asked for more than one thing: divided in {", ".join(one["id"] for one in rows)}, accept again'


def _finish(book, order, result):
    book.close_rows(order)
    order.update(state='accepted', since=book.now, asked_at=None, wait_until=None, checks=[])
    order['accepted'].append(book.now)
    order['results'].append({'at': book.now, 'text': result})


def verdict(directory, number, outcome, by, sentences=None, checks=None, clauses=None, reach=None, covers=None,
            carried_by=None, part=False):
    """Record what an acceptor found. '' when taken, else why not."""
    def act(book, order):
        if by in book.authors(order):
            return f'{by} worked on order {order["id"]}: its author does not accept it'
        if order['state'] not in ('open', 'observing'):
            return f'order {order["id"]} is {order["state"]}: there is nothing to accept'
        kept = book.words_of(order['id'])
        order['read_at'] = order['read_at'] or book.now
        if outcome != 'accepted':
            book.reopen(order, idents=(), front=False)
            kept.setdefault('verdicts', []).append({'by': by, 'outcome': 'not-met', 'at': book.now})
            return ''
        said = {one.get('request'): one for one in clauses or [] if isinstance(one, dict)}
        rows = book.rows(order['id'])
        for row in rows:
            one = said.get(row['id'])
            if one is None:
                if part:
                    continue
                return f'the verdict does not say «one thing» of {row["id"]}'
            if one.get('one_thing') is not True:
                if not one.get('divided') or len(one['divided']) < 2:
                    return f'{row["id"]} asks for more than one thing and the verdict does not divide it'
                return _divide(book, order, row, [str(text) for text in one['divided']])
        if not sentences:
            return 'an acceptance brings the sentences that tell it'
        limit = book.now + book.values['check_days'] * 86400
        for check in checks or []:
            due = util.num(check.get('due'))
            if due is None or not book.now < due <= limit:
                return (f'the check «{check.get("id")}» needs a deadline after now and within '
                        f'{book.values["check_days"]} days')
        carriers = [one for one in carried_by or [] if isinstance(one, dict) and one.get('path') and one.get('has')]
        verified = [one for one in carriers if carried(one['path'], one['has'])]
        if reach == 'always' and (not verified or len(verified) != len(carriers)):
            return ('an order for always is accepted only when a rule or a control that is installed carries it to every '
                    'new session')
        order.update(reach=reach or order['reach'], covers=covers or ('project' if reach else order['covers']))
        if verified:
            order['carried_by'] = [one['path'] for one in verified]
            kept['carriers'] = verified
        kept.setdefault('verdicts', []).append({'by': by, 'outcome': 'accepted', 'at': book.now,
                                                'sentences': [str(one) for one in sentences]})
        kept.pop('missing', None)
        result = digest_of(sentences)
        if part and any(row['id'] not in said for row in rows):
            book.close_rows(order, set(said))
            order['results'].append({'at': book.now, 'text': result})
        elif checks:
            order.update(state='observing', since=book.now, asked_at=None, wait_until=None,
                         checks=[{'id': str(one['id']), 'due': int(one['due'])} for one in checks])
            kept['checks'] = {str(one['id']): str(one.get('what') or '') for one in checks}
            kept['result'] = result
            for row in rows:
                row.update(waits_for='use', ready_at=row['ready_at'] or book.now)
        else:
            _finish(book, order, result)
        note_fact(book, order)
        return ''
    return _operation(directory, number, act)


def check_verdict(directory, number, check, met, by):
    """A real check of use, proven or not by somebody who did not do the work."""
    def act(book, order):
        if by in book.authors(order):
            return f'{by} worked on order {order["id"]}: its author does not prove it'
        if not any(one['id'] == check for one in order['checks']):
            return f'order {order["id"]} has no pending check «{check}»'
        proves = rollout.proves(order['id'], check, book.checkout)
        if met and proves:
            against = rollout.texts_against()
            if against:
                return 'not recorded as proven: these installed texts say the opposite: ' + ', '.join(against)
        if not met:
            book.reopen(order, idents=(), front=False)
        else:
            order['checks'] = [one for one in order['checks'] if one['id'] != check]
            if not order['checks'] and order['state'] == 'observing':
                _finish(book, order, book.words_of(order['id']).pop('result', ''))
        note_fact(book, order)
        if proves:
            rollout.verdict_on(order['id'], check, met, book.checkout)
            if met:
                rollout.passed(order['id'], check, book.checkout)
        return ''
    return _operation(directory, number, act)


def _review_due(book, order):
    order['checks'] = [one for one in order['checks'] if one['id'] != 'review']
    order['checks'].append({'id': 'review', 'due': book.now + book.values['review_h'] * 3600})
    book.words_of(order['id']).setdefault('checks', {})['review'] = 'an outside review of how it was closed'


def close_answered(directory, number, reason, by):
    """A message that only asks, closed with a reason; an outside checker reviews it by a deadline."""
    def act(book, order):
        if order['state'] != 'open':
            return f'order {order["id"]} is {order["state"]}'
        if not str(reason or '').strip():
            return 'closing it as answered needs the reason'
        order.update(state='answered', since=book.now, asked_at=None)
        order['read_at'] = order['read_at'] or book.now
        book.words_of(order['id'])['closed'] = {'by': by, 'why': reason, 'reviewed': False}
        _review_due(book, order)
        for row in book.rows(order['id']):
            row['waits_for'] = 'review'
        return ''
    return _operation(directory, number, act)


def take_rows(book, order, rows, why):
    """He leaves these rows: they keep their place until somebody else reads his words."""
    kept = book.words_of(order['id'])
    kept.setdefault('taken', {}).update({row['id']: why for row in rows})
    for row in rows:
        row['waits_for'] = 'review'
    _review_due(book, order)
    if all(row['waits_for'] == 'review' for row in book.rows(order['id'])):
        order.update(state='withdrawn', since=book.now, asked_at=None)


def take_back(directory, ident, quoted, by):
    """He no longer wants a clause: quoted from a message of his that came after the order."""
    number = str(ident).partition('.')[0]

    def act(book, order):
        row = book.row(ident)
        if row is None:
            return f'{ident} is not in the list'
        later = [book.words_of(one['id']).get('text', '') for one in book.data['orders']
                 if one['delivered'] and one['id'] != order['id'] and int(one['id']) > int(order['id'])]
        if not any(said_in(quoted, text) for text in later):
            return f'he did not say this after the order, in a delivered message: «{quoted}»'
        take_rows(book, order, [row], {'words': quoted, 'by': by})
        return ''
    return _operation(directory, number, act)


def review(directory, number, holds, by):
    """An outside review of an order closed as answered, or of what was taken back."""
    def act(book, order):
        if by in book.authors(order):
            return f'{by} worked on order {order["id"]}: its author does not review it'
        if not any(one['id'] == 'review' for one in order['checks']):
            return f'order {order["id"]} has nothing to review'
        kept = book.words_of(order['id'])
        order['checks'] = [one for one in order['checks'] if one['id'] != 'review']
        taken = kept.pop('taken', {})
        answered = order['state'] == 'answered'
        if answered and kept.get('closed'):
            kept['closed']['reviewed'] = True
        if holds:
            book.close_rows(order, None if answered else set(taken))
        elif answered:
            book.reopen(order, idents=(), front=False)
        else:
            order['state'] = 'open'
            for row in book.rows(order['id']):
                if row['id'] in taken:
                    row['waits_for'] = None
        return ''
    return _operation(directory, number, act)


def apply_cut(book, order, stretches):
    """One row for each stretch that asks, in the place of the rows of the order. '' or why the cut is refused."""
    kept = book.words_of(order['id'])
    message = kept.get('text', '')
    why, spans = covered_cut(message, stretches)
    if why:
        return why
    asked = [(span, one) for span, one in zip(spans, stretches) if one.get('mark') in ('asks', 'how to work')]
    for span in kept.get('asked', []):
        if not _inside(span, [now for now, _ in asked]):
            return 'a clause cannot be turned into context afterwards'
    kept['asked'] = [list(span) for span, _ in asked]
    kept['cut'] = [dict(one) for one in stretches]
    rows = book.rows(order['id'])
    if not asked or not rows:
        return ''
    new = rows + [book.new_row(order) for _ in asked[len(rows):]]      # never fewer: a row may be divided already
    at = book.data['requests'].index(rows[0])
    others = [row for row in book.data['requests'] if row['order'] != order['id']]
    book.data['requests'] = others[:at] + new + others[at:]
    for row, (_, one) in zip(new, asked):
        kept.setdefault('clauses', {})[row['id']] = str(one.get('text'))
    order['clauses'] = {'total': len(new), 'open': len(new)}
    return ''


def _inside(span, spans):
    """Whether every character of a span is in one of the spans."""
    start, end = span
    for a, b in sorted(spans):
        if a <= start < b:
            start = b
        if start >= end:
            return True
    return start >= end


def cut(directory, number, stretches, by):
    def act(book, order):
        if by in book.authors(order):
            return f'{by} worked on order {order["id"]}: its author does not cut it'
        why = apply_cut(book, order, stretches)
        if not why:
            order['read_at'] = order['read_at'] or book.now
        return why
    return _operation(directory, number, act)


def repeated(directory, number, earlier, by):
    """The order says again what an earlier one said. The voters or the acceptor tell, never who does the work."""
    def act(book, order):
        first = book.order(earlier)
        if first is None:
            return f'there is no order {earlier}'
        if by in book.authors(order) | book.authors(first):
            return f'{by} does the work: the voters or the acceptor say whether it repeats'
        if order['at'] - first['at'] >= 3600:
            first['times'] = (first['times'] or 1) + 1
        if first['state'] not in ('open',):
            book.reopen(first)
        _join(book, order, first['id'])
        return ''
    return _operation(directory, number, act)


def replaced(directory, earlier, number, stretches, by):
    """The later order replaces an earlier one, shown with a stretch of each that cannot be true together."""
    def act(book, order):
        first = book.order(earlier)
        if first is None:
            return f'there is no order {earlier}'
        if by in book.authors(order) | book.authors(first):
            return f'{by} does the work: the voters or the acceptor say what replaces what'
        for one in (first, order):
            stretch = str((stretches or {}).get(one['id']) or '')
            if not said_in(stretch, book.words_of(one['id']).get('text', '')):
                return f'no stretch of order {one["id"]} that he said: «{stretch}»'
        if order['state'] == 'replaced':
            book.reopen(order)
            order.update(replaced_by=None)
        book.close_rows(first)
        first.update(state='replaced', replaced_by=order['id'], since=book.now)
        order['read_at'] = order['read_at'] or book.now
        return ''
    return _operation(directory, number, act)


def wait(directory, number, what, until, by):
    """A legitimate wait has an end; another one needs a new fact of work."""
    def act(book, order):
        limit = book.now + book.values['wait_h'] * 3600
        if util.num(until) is None or not book.now < until <= limit:
            return f'a wait has an end, at most {book.values["wait_h"]} h from now: without one it is no wait'
        kept = book.words_of(order['id'])
        if order['wait_until'] and kept.get('waited_at_facts') == kept.get('facts', 0):
            return 'another wait needs a new fact of work since the last one'
        kept['waited_at_facts'] = kept.get('facts', 0)
        kept['wait'] = {'what': what, 'by': by}
        order['wait_until'] = int(until)
        for row in book.rows(order['id']):
            row['waits_for'] = what if what in ('acceptance', 'review', 'use') else 'third'
        return ''
    return _operation(directory, number, act)


def fact(directory, number):
    def act(book, order):
        note_fact(book, order)
        return ''
    return _operation(directory, number, act)


# ---------------------------------------------------------------- questions

def show(directory, number):
    book = view(directory)
    order = book.order(number) if book else None
    if order is None:
        return {}
    kept = book.words_of(order['id'])
    return dict(order, text=kept.get('text', ''), image=kept.get('image'), closed=kept.get('closed'),
                missing=kept.get('missing', []), cut=kept.get('cut', []), verdicts=kept.get('verdicts', []),
                withdrawn_requests=kept.get('withdrawn_requests', []), taken=kept.get('taken', {}),
                requests=book.rows(order['id']))


def scoped(directory, subproject):
    book = view(directory)
    return [one for one in (book.data['orders'] if book else []) if one['subproject'] in (None, subproject)]


def find(directory, quoted):
    book = view(directory)
    found = []
    for order in book.data['orders'] if book else []:
        kept = book.words_of(order['id'])
        if not said_in(quoted, kept.get('text', '')):
            continue
        verdicts = [one for one in kept.get('verdicts', []) if one.get('outcome') == 'accepted']
        found.append({'id': order['id'], 'session': order['session'], 'state': order['state'], 'at': order['at'],
                      'accepted_by': [one['by'] for one in verdicts], 'text': kept.get('text', ''),
                      'evidence': [sentence for one in verdicts for sentence in one.get('sentences', [])]})
    return found


def before_install(directory):
    """The orders of this project given before the ledger was installed here, for their one review (OL13)."""
    book = view(directory)
    if not book:
        return []
    since = (rollout.states()[0].get(rollout.LEDGER_CONTROL) or {}).get('since') or book.now
    oldest = since - book.values['before_days'] * 86400
    return [order for order in book.data['orders']
            if oldest <= order['at'] < since and order['state'] not in ('joined', 'accepted')]


def for_vote(directory):
    """What the voters of a new order read (D25): the open and recent orders of this project, and every standing order
    that reaches it, however old. From another project only its words, date and what carries it."""
    here = project_at(directory)['checkout']
    values = rollout.config()[0]
    now = int(time.time())
    found, recent = [], []
    try:
        names = os.listdir(rollout.state_dir())
    except OSError:
        names = []
    for name in sorted(names):
        if not re.fullmatch(r'[0-9a-f]{16}\.json', name):
            continue
        data = util.read_json(rollout.state_file(name))
        if not isinstance(data, dict) or data.get('format') != FORMAT:
            continue
        project = data.get('project')
        kept = read_private(project)['orders']
        for order in data.get('orders', []):
            standing = order.get('reach') == 'always' and order['state'] != 'replaced'
            text = kept.get(order['id'], {}).get('text', '')
            if project != here:
                if standing and order.get('covers') == 'all':
                    found.append({'project': project, 'id': order['id'], 'at': order['at'], 'text': text,
                                  'carried_by': order.get('carried_by')})
                continue
            one = {'project': project, 'id': order['id'], 'at': order['at'], 'text': text, 'state': order['state'],
                   'reach': order.get('reach'), 'covers': order.get('covers'), 'carried_by': order.get('carried_by')}
            if standing or order['state'] in ('open', 'observing'):
                found.append(one)
            elif order['state'] != 'joined' and order['since'] >= now - values['closed_days'] * 86400:
                recent.append((order['since'], int(order['id']), one))
    recent.sort(key=lambda entry: entry[:2], reverse=True)
    return found + [one for _, _, one in recent[:values['closed_orders']]]


def _stale(book, sessions, limit):
    """Whether a transcript of the scope changed after it was last read, longer ago than the limit."""
    if sessions is None:
        paths = [(path, book.data.get('filled_at') or 0) for path in transcript_paths(book.checkout)]
    else:
        paths = []
        for session in sessions:
            path = book.private['paths'].get(session) or transcripts.session_files(session, book.checkout)[0]
            if path:
                paths.append((path, book.data['filled'].get(session) or 0))
    return any(util.file_mtime(path) > filled + 1 and book.now - util.file_mtime(path) > limit
               for path, filled in paths)


def claim(directory, session, start, end):
    """One word for what a session may say of its work between two moments (D4): the worst of its orders."""
    nothing = {'word': 'unknown', 'ids': []}
    book = view(directory)
    if book is None or book.data.get('unread'):
        return nothing
    if any(order.get('state') not in STATES for order in book.data['orders']):
        return nothing
    aliases = set(census.session_aliases(session))
    supervisor = bool(aliases & book.supervisors())
    if _stale(book, None if supervisor else aliases, book.values['unfilled_min'] * 60):
        return nothing
    found = {}
    for order in book.visible(session):
        taken = any(row['waits_for'] == 'review' for row in book.rows(order['id']))
        if order['state'] == 'open' or (order['state'] == 'withdrawn' and taken):
            word = 'open'
        elif order['state'] == 'observing':
            word = 'observing'
        elif order['state'] == 'accepted' and order['since'] >= start:
            word = 'accepted'
        else:
            continue
        if order['at'] <= end:
            found.setdefault(word, []).append(order['id'])
    for word in ('open', 'observing', 'accepted'):
        if word in found:
            return {'word': word, 'ids': found[word]}
    return {'word': 'none', 'ids': []}


# ---------------------------------------------------------------- before closing (OL18, OL4)

def pending(book, orders):
    """(rows that still lack an answer, rows answered that wait for something) of these orders."""
    ids = {order['id']: order for order in orders}
    unanswered, waiting = [], []
    for row in book.data['requests']:
        order = ids.get(row['order'])
        if order is None:
            continue
        one = {'request': row['id'], 'order': order['id'], 'waits_for': row['waits_for']}
        if order['state'] == 'open' and not row['said_at'] and not row['told_at']:
            unanswered.append(one)
        else:
            waiting.append(one)
    return unanswered, waiting


def open_of(session, directory):
    """What a session still owes before it closes."""
    with opened(directory) as book:
        if book is None:
            return {'unanswered': [], 'waiting': []}
        unanswered, waiting = pending(book, book.visible(session))
        return {'unanswered': unanswered, 'waiting': waiting}


def closing_block(checkout, session):
    """Why a session cannot be closed yet, or ''."""
    if not rollout.acts(rollout.LEDGER_CONTROL, checkout):
        return ''
    unanswered = open_of(session, checkout)['unanswered']
    if not unanswered:
        return ''
    return 'peticiones suyas sin respuesta: ' + ', '.join(one['request'] for one in unanswered)


def release_block(checkout, subproject=None):
    """The lines that refuse the release of a supervision, or []."""
    if not rollout.acts(rollout.LEDGER_CONTROL, checkout):
        return []
    with opened(checkout) as book:
        if book is None:
            return []
        orders = [one for one in book.data['orders'] if subproject is None or one['subproject'] in (None, subproject)]
        lines = [f'orden {order["id"]}: comprobación «{check["id"]}» pendiente hasta {day(check["due"])}'
                 for order in orders if order['state'] in ('open', 'observing', 'answered', 'withdrawn')
                 for check in order['checks']]
        unanswered = pending(book, orders)[0]
        if unanswered:
            lines.append('peticiones sin respuesta: ' + ', '.join(one['request'] for one in unanswered))
        return lines


def release_forced(checkout, reason, subproject=None):
    """A forced release: what has no answer stays open with the reason, and nobody has it."""
    with opened(checkout) as book:
        if book is None:
            return
        orders = [one for one in book.data['orders'] if subproject is None or one['subproject'] in (None, subproject)]
        for left in pending(book, orders)[0]:
            order = book.order(left['order'])
            order['held_by'] = None
            book.words_of(order['id'])['left'] = {'why': reason, 'at': book.now}


# ---------------------------------------------------------------- what is late (OL5, OL7, OL12)

def day(moment):
    return datetime.fromtimestamp(moment, timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def late(book, subproject=None):
    """[(key, line)] for everything of this scope that is late."""
    values, now, found = book.values, book.now, []
    since = (rollout.states()[0].get(rollout.LEDGER_CONTROL) or {}).get('since') or now
    oldest = since - values['before_days'] * 86400

    def add(order, what, moment, more=''):
        found.append((f'{order["id"]}@{what}@{moment}', f'ORDER_LATE {order["id"]} {what} since {day(moment)}{more}'))

    for order in book.data['orders']:
        if subproject is not None and order['subproject'] not in (None, subproject):
            continue
        kept = book.words_of(order['id'])
        for check in order['checks']:
            if check['due'] < now:
                add(order, 'check', check['due'], f' «{kept.get("checks", {}).get(check["id"], "")}» ({check["id"]})')
        if order['state'] not in ('open', 'observing') or order['at'] < oldest:
            continue
        if order['asked_at'] and now - order['asked_at'] > values['request_min'] * 60:
            add(order, 'request', order['asked_at'],
                ' without a verdict: launch another acceptor (`supervisor-lock orders show ' + order['id'] + '`)')
        if order['state'] != 'open':
            continue
        if (order['read_at'] is None and kept.get('asked_reader')
                and now - order['at'] > 2 * values['reader_min'] * 60):   # its reader did not answer in its time, twice
            add(order, 'unread', order['at'], ' launch a reader: `supervisor-lock orders reader`')
        if order['asked_at'] or (order['wait_until'] and order['wait_until'] > now):
            continue
        moved = order['progress_at'] > order['at']
        if moved and order['held_by'] and now - order['progress_at'] > values['halfway_min'] * 60:
            add(order, 'halfway', order['progress_at'])
        elif (not moved or not order['held_by']) and now - order['progress_at'] > values['nobody_min'] * 60:
            add(order, 'nobody', order['progress_at'])
    return found


def events(project):
    """The lines of what is late for the wait of a supervisor, each once and again after its period. It wakes and never
    refuses."""
    checkout = project['checkout']
    if not rollout.acts(rollout.LEDGER_CONTROL, checkout):
        return []
    with opened(checkout, facts=True) as book:
        if book is None or book.values['raised_by'] == 'inventory' or providers.pause_of(checkout):
            return []
        items, repeat = late(book, project.get('subproject')), book.values['repeat_h'] * 3600
    from . import cloud  # local: cloud imports lock, which imports the callers of this module
    return cloud.announce_once(project['key'], 'orders', items, repeat)
