"""The role of a work session of a supervised project: `support` or `feature`, or none yet.

Why: a feature told in words entered the code without its specification, because a rule that only says so reaches nobody.
So before its first change to the product a session has a role written on disk, and a feature also the steps of its
OpenSpec change (`work_steps`). The role is declared, never deduced from the text of a message; the disk (a feature
branch, a change that no integration branch has) overrules a declaration.

`session_roles` says what a session is in the supervision (owner, questions, supervised…); this module, what kind of
work a supervised one carries. `judge` answers for one checkout; `work_gate` calls it from the hooks and
`work_role_cmd` from the command line.

On disk, in <supervisor home>/session-roles/:
  <id>.json        the record of a session, by its app id, or by its CLI id while it has no other (then it moves)
  who/<cli>.json   what a session is, for five minutes: reading it again costs a tenth of a second
  turn/<cli>.json  the state of its worktrees when the turn began (work_gate)

An error is raised, not hidden: the callers fail open and log it. A record that is not valid JSON counts as none.
"""
import copy
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import time
from collections import namedtuple

from . import child_skills, util, work_steps

FEATURE, SUPPORT = 'feature', 'support'
KEEP_S = 180 * 86400        # a record unused for this long goes
KEEP_SMALL_S = 7 * 86400    # the same for the files of `who` and `turn`
WHO_TTL_S = 300
UNKNOWN_TTL_S = 15          # the app writes the record of a new session a moment after its first call
LOCK_WAIT_S = 2.0
MAX_TOUCHED, MAX_HISTORY = 200, 20

Place = namedtuple('Place', 'path top git linked tree lock')
# git: False in a supervised folder without git, whose `top` is that folder; tree: the folder of its `openspec/`, or None


# --------------------------------------------------------------------------------------------------------- the record

def folder():
    return os.path.join(util.home(), 'session-roles')


def _load(name):
    """A JSON object of the store, or None when there is none or it is not one. Any other error is raised."""
    try:
        with open(os.path.join(folder(), name + '.json'), encoding='utf-8') as fh:
            found = json.load(fh)
    except FileNotFoundError:
        return None
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _safe(session):
    return session if isinstance(session, str) and child_skills._SESSION_ID.fullmatch(session) else None


def read(*ids):
    """The record of a session by the first of its ids that has one, else None."""
    return next((rec for rec in (_load(one) for one in ids if _safe(one)) if rec is not None), None)


class _Locked:
    """The store for one writer. A hook must not hang behind a dead one: past LOCK_WAIT_S it raises."""

    def __enter__(self):
        os.makedirs(folder(), exist_ok=True)
        self.fh = open(os.path.join(folder(), '.lock'), 'w')
        limit = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() > limit:
                    self.fh.close()
                    raise TimeoutError('the store of session roles is busy') from None
                time.sleep(0.01)

    def __exit__(self, *exc):
        self.fh.close()


def change(ids, fn):
    """Apply `fn(record)`, which edits it in place, to the record of the session with these ids, best id first. The record
    ends under the first id. Nothing is written when nothing changed."""
    ids = [one for one in ids if _safe(one)]
    if not ids:
        return {}
    with _Locked():
        old = read(*ids)
        new = copy.deepcopy(old) if old else {}
        fn(new)
        path = os.path.join(folder(), ids[0] + '.json')
        fresh = not os.path.exists(path)
        if new and (fresh or new != old):
            util.write_json_atomic(path, new)
        for other in ids[1:]:
            stale = os.path.join(folder(), other + '.json')
            if new and other != ids[0] and os.path.exists(stale):
                os.unlink(stale)
        if new and fresh:
            _prune()
    return new


def _prune():
    for sub, keep in (('', KEEP_S), ('who', KEEP_SMALL_S), ('turn', KEEP_SMALL_S)):
        try:
            entries = list(os.scandir(os.path.join(folder(), sub)))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.name.endswith('.json') and entry.stat().st_mtime < time.time() - keep:
                    os.unlink(entry.path)
            except OSError:
                continue


# ------------------------------------------------------------------------------------------------- who and where

def locks():
    """The lock files there are, whatever their age: a supervisor that died still has a supervised project."""
    found = (util.read_json(os.path.join(util.home(), 'locks', name)) for name in child_skills.lock_names())
    return [lock for lock in found if isinstance(lock, dict)]


def common_dir(top):
    """The git folder a checkout shares with its worktrees, from its files."""
    own = os.path.realpath(work_steps.git_dir(top))
    shared = work_steps.read(os.path.join(own, 'commondir')).strip()
    return os.path.realpath(os.path.join(own, shared)) if shared else own


def _inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def lock_of(path, checkout, known):
    """The lock whose project holds `path`: `lock.lock_containing` without starting git, and at any age. A project whose
    scopes have several supervisors answers with one of them, because all this control asks is whether there is one."""
    common = common_dir(checkout[0]) if checkout else None
    best, rank = None, None
    for lock in known:
        root = lock.get('checkout') if isinstance(lock.get('checkout'), str) else ''
        if lock.get('common_dir'):
            if not common or os.path.realpath(str(lock['common_dir'])) != common:
                continue
            found = (1, 'subproject' not in lock, len(root))
        elif root:
            root = os.path.realpath(root)
            if not (_inside(path, root) or common and _inside(common, root)):
                continue
            found = (0, True, len(root))
        else:
            continue
        if rank is None or found > rank:
            best, rank = lock, found
    return best


def place_of(path, known):
    """The Place of a file (or folder) in a supervised project, or None. `path` comes already resolved."""
    checkout = work_steps.checkout_of(path)
    if checkout and not _inside(path, checkout[0]):      # a link outside, to a folder of the checkout
        return None
    lock = lock_of(path, checkout, known)
    if lock is None:
        return None
    if checkout:
        top, linked = checkout
        return Place(path, top, True, linked, work_steps.tree_of(path, top), lock)
    top = os.path.realpath(lock['checkout'])
    return Place(path, top, False, False, work_steps.tree_of(path, top), lock)


class Session:
    """A CLI session: its ids, whether this control concerns it, and who opened it."""

    def __init__(self, cli, cwd=None):
        self.cli, self.locks = cli, locks()
        self._cwd, self._seen = cwd, None

    def _who(self):
        if self._seen is not None:
            return self._seen
        parts = [[lock.get(k) for k in ('key', 'session_id', 'mailbox', 'closer', 'reports', 'reports_previous')]
                 for lock in self.locks]
        key = hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()
        name = os.path.join('who', self.cli) if _safe(self.cli) else None
        seen = _load(name) if name else None
        if not seen or seen.get('key') != key or (util.num(seen.get('until')) or 0) <= time.time():
            fresh = self._look()
            if seen and seen.get('app') and not fresh['app']:      # its app record is archived or being rewritten
                fresh.update(app=seen['app'], parent=fresh['parent'] or seen.get('parent'), forked=seen.get('forked'))
            fresh.update(key=key, until=time.time() + (WHO_TTL_S if fresh['app'] else UNKNOWN_TTL_S), project={})
            seen = fresh
            if name:
                util.write_json_atomic(os.path.join(folder(), name + '.json'), seen)
        self._seen = seen
        return seen

    def _look(self):
        from . import census, lock as lock_mod, session_roles
        row, owners = child_skills._row(self.cli, self._cwd), lock_mod.read_locks()
        spawned = row['record'].get('spawnedFrom')
        outside = (self.cli in owners or census.local_owner_of(self.cli, owners) is not None
                   or row['entrypoint'].startswith('sdk') or child_skills._helper(row, self.locks or [{}])[0] is not None
                   or session_roles.is_mailbox_session(self.cli, owners, row['cwd']))
        return {'app': _safe(row['id']), 'outside': bool(outside), 'forked': bool(row['record'].get('forkedFromSessionId')),
                'parent': _safe(spawned.get('sessionId')) if isinstance(spawned, dict) else None}

    @property
    def app(self):
        return self._who()['app']

    @property
    def parent(self):
        """The app id of the session that opened this one, also once it was detached from it in the sidebar."""
        return self._who()['parent']

    @property
    def forked(self):
        return self._who()['forked']

    @property
    def ids(self):
        return [one for one in (self.app, self.cli) if one]

    @property
    def outside(self):
        """The owner of a lock, a helper session, the usage role or a run nobody talks to."""
        return self._who()['outside'] or child_skills.headless()

    def owns(self, *ids):
        """True when one of these ids is the supervisor of some project."""
        return bool({lock.get('session_id') for lock in self.locks} & set(filter(None, ids)))

    def concerns(self, lock):
        """True when this session is a work session of the project of `lock`: on here, and not in fallback mode."""
        return not self.outside and self.applies(lock)

    def applies(self, lock):
        """True when the project of `lock` asks its sessions for a role, whatever this one is."""
        from . import settings
        if not settings.session_roles_on(lock.get('checkout')):
            return False
        known, key = self._who()['project'], str(lock.get('key'))
        if key not in known:
            from . import providers
            known[key] = bool(providers.fallback_of(project=lock.get('checkout')))
            if _safe(self.cli):
                util.write_json_atomic(os.path.join(folder(), 'who', self.cli + '.json'), self._seen)
        return not known[key]


def repository_key(lock):
    """`lock.base_key_of`, without loading that module and the thirty it brings: a hook asks this before every tool."""
    key, end = lock.get('key'), f'--{lock["subproject"]}' if lock.get('subproject') else None
    return key[:-len(end)] if end and isinstance(key, str) and key.endswith(end) else key


# ------------------------------------------------------------------------------------------------ product and signals

def is_product(place, known=False):
    """True when a file is a product file: in the checkout, outside `openspec/changes/`, not ignored, not freed. `known`:
    git already has it, so it cannot be ignored."""
    if place.path == place.top or work_steps.change_of(place.path) is not None:
        return False
    rel = os.path.relpath(place.path, place.top)
    if rel.split(os.sep)[0] == '.git':
        return False
    from . import settings
    if any(fnmatch.fnmatchcase(rel, glob) for glob in settings.session_role_free_paths(place.top)):
        return False
    return known or not (place.git and work_steps.git(place.top, 'check-ignore', '-q', '--', place.path) is not None)


def speaks_for(ids, place, known):
    """The id, among these, that supervises the project of `place` (any project when there is no place), or None. One
    repository may have a supervisor per scope: each of them speaks for all its sessions."""
    for lock in known:
        same = place is None or (lock.get('common_dir') == place.lock.get('common_dir') if place.lock.get('common_dir')
                                 else lock.get('checkout') == place.lock.get('checkout'))
        if same and lock.get('session_id') and lock['session_id'] in ids:
            return lock['session_id']
    return None


def trees_of(place):
    """The OpenSpec trees where a change of the project of `place` may be: its own first, then those of its worktrees."""
    if place is None:
        return []
    listed = work_steps.git(place.top, 'worktree', 'list', '--porcelain', '-z') if place.git else None
    tops = [line[len('worktree '):] for line in (listed or '').split('\0') if line.startswith('worktree ')]
    own = os.path.relpath(place.tree, place.top) if place.tree else '.'
    return list(dict.fromkeys(filter(None, [place.tree, *(os.path.normpath(os.path.join(top, own)) for top in tops)])))


def holding(place, slug):
    """The first of those trees that has a change `slug`, or None."""
    return next((tree for tree in trees_of(place) if work_steps.find(tree, slug)), None)


def change_path(tree, slug):
    return os.path.join(tree, work_steps.CHANGES, slug)


def note_created(rec, place, slug):
    """This session is about to write the first file of the change `slug` of `place`."""
    path = change_path(place.tree, slug)
    if path in rec.get('created_changes', ()):
        return
    if rec.get('role') == FEATURE and rec.get('slug') not in (None, slug):
        rec.setdefault('seen', {}).setdefault(place.tree, news_of(rec, place))      # so that the second one is noticed
    rec['created_changes'] = [*rec.get('created_changes', ()), path][-MAX_TOUCHED:]


def news_of(rec, place):
    """The new changes of a checkout. In a linked worktree, those no integration branch has; elsewhere, where sessions
    share the folder, those this session created."""
    if place.tree is None:
        return []
    if place.linked:
        return _new_in_worktree(place)
    base = os.path.join(place.tree, work_steps.CHANGES)
    return sorted({os.path.basename(path) for path in rec.get('created_changes', ())
                   if os.path.dirname(path) == base and os.path.isdir(path)})


def _new_in_worktree(place):
    """`work_steps.new_changes`, that runs git several times, kept while neither HEAD nor the list of changes move."""
    names = work_steps.changes(place.tree)
    if not names:
        return []
    moved = util.file_mtime(os.path.join(work_steps.git_dir(place.top), 'logs', 'HEAD'))
    name = os.path.join('who', 'new-' + hashlib.sha1(place.tree.encode()).hexdigest()[:16])
    seen = _load(name)
    if moved and seen and seen.get('names') == names and seen.get('moved') == moved \
            and (util.num(seen.get('until')) or 0) > time.time():
        return seen['new']
    found = work_steps.new_changes(place.tree, place.top)
    if moved:
        util.write_json_atomic(os.path.join(folder(), name + '.json'),
                               {'names': names, 'moved': moved, 'until': time.time() + WHO_TTL_S, 'new': found})
    return found


def _released(rec, kind, value):
    return any(one.get('kind') == kind and one.get('value') in (value, '*') for one in rec.get('released', ()))


def feature_branch(place):
    """The branch of a checkout when its name means a feature, else ''."""
    from . import settings
    name = work_steps.branch(place.top) if place.git else ''
    return name if name and any(fnmatch.fnmatchcase(name, glob) for glob in settings.FEATURE_BRANCH_GLOBS) else ''


def signals(rec, place):
    """What says on disk that the work of this checkout is a feature, without what was released for this session."""
    found = [{'kind': 'branch', 'value': feature_branch(place)}] if feature_branch(place) else []
    found += [{'kind': 'change', 'value': change_path(place.tree, slug)} for slug in news_of(rec, place)]
    return [one for one in found if not _released(rec, one['kind'], one['value'])]


# --------------------------------------------------------------------------------------------------------- transitions

def new_order(rec, stamp=None):
    """Other work arrived: support has to be declared again, and so has a feature whose change is finished. `order_at` is when
    the first order that still waits came."""
    if not order_pending(rec) or not rec.get('order_at'):
        rec['order_at'] = time.time()
    rec['order'] = stamp or f'{util.now_iso()} {time.time_ns() % 10 ** 9}'


def order_pending(rec):
    return bool(rec.get('order')) and rec.get('order') != rec.get('confirmed_order')


def at_work_since(rec, session, cwd, agent):
    """True when the transcript of a subagent shows it at work when the order that waits came: it has something older, and
    nobody has sent it to work again after it ended. What cannot be seen does not count as proof."""
    from . import human_turns, transcripts
    since, name, told = util.num(rec.get('order_at')), f'agent-{agent}.jsonl', False
    path = next((one for one in transcripts.session_files(session.cli, cwd)[1] if os.path.basename(one) == name), None)
    if not path or not since:
        return False
    try:
        for line in human_turns.iter_lines_reverse(path):
            if b'"user"' not in line and b'"assistant"' not in line:
                continue
            try:
                one = json.loads(line)
            except ValueError:
                continue
            kind = one.get('type') if isinstance(one, dict) else None
            if kind not in ('user', 'assistant') or one.get('isCompactSummary'):
                continue
            if told and kind == 'assistant':
                return False                    # it had ended, and that message set it to work again
            stamp = util.parse_ts(one.get('timestamp') or '')
            if stamp and stamp < since:
                return True
            told = kind == 'user' and _instructs(one)
    except OSError:
        pass
    return False


def _instructs(rec):
    """True when a user record of a subagent is an instruction somebody gave it, not a result or a notice of the app."""
    if any(isinstance(one, dict) and one.get('type') == 'tool_result' for one in _blocks(rec)):
        return False
    origin = rec.get('origin') if isinstance(rec.get('origin'), dict) else {}
    return origin.get('kind') != 'task-notification' and bool(origin.get('kind') or not rec.get('isMeta'))


def _blocks(rec):
    content = (rec.get('message') or {}).get('content')
    return content if isinstance(content, list) else []


def change_finished(rec, *trees):
    home = (rec.get('home') or {}).get('tree')
    return bool(rec.get('slug')) and any(work_steps.finished(tree, rec['slug']) for tree in (*trees, home) if tree)


def role_of(rec, *trees):
    """The role that stands now: a support, or a feature with its change finished, waits after a new order."""
    role = rec.get('role')
    if order_pending(rec) and (role == SUPPORT or role == FEATURE and change_finished(rec, *trees)):
        return None
    return role


def release(rec, found, by, why=''):
    """These signals (`{'kind', 'value'}`) no longer force a feature in this session."""
    for one in found:
        if one.get('value') and not any(old.get('kind') == one['kind'] and old.get('value') == one['value']
                                        for old in rec.get('released', ())):
            rec.setdefault('released', []).append({'kind': one['kind'], 'value': one['value'], 'by': by, 'why': why,
                                                   'at': util.now_iso()})


def _carried(rec):
    """The signals of the feature this record holds: what forced it, and the branch it was worked on."""
    found = [rec['signal']] if rec.get('signal') else []
    if (rec.get('home') or {}).get('branch'):
        found.append({'kind': 'branch', 'value': rec['home']['branch']})
    return found


def set_role(rec, role, by, why='', by_id=None, slug=None, signal=None, under=None):
    """Record a role that the caller has already allowed. It covers the last order. `under`: the feature session whose
    brief gave this support."""
    finished = rec.get('role') == FEATURE and order_pending(rec) and change_finished(rec)
    if finished:
        spent = _carried(rec) + [{'kind': 'change', 'value': change_path(tree, rec['slug'])}
                                 for tree in {(rec.get('home') or {}).get('tree'), *rec.get('seen', {})} if tree]
        release(rec, spent, 'finished', f'the change {rec["slug"]} is finished')
    if role == SUPPORT or finished or slug:
        for key in ('slug', 'seen') + (('signal', 'home') if finished or role == SUPPORT else ()):
            rec.pop(key, None)
    for key in ('by_id', 'under'):
        rec.pop(key, None)
    rec.update({key: value for key, value in (('slug', slug), ('signal', signal), ('by_id', by_id), ('under', under)) if value})
    rec.update(role=role, by=by, why=util.clip(why, 300), at=util.now_iso(), confirmed_order=rec.get('order'))
    rec['history'] = [*rec.get('history', ()), {'role': role, 'slug': rec.get('slug'), 'by': by, 'by_id': by_id,
                                                'why': rec['why'], 'at': rec['at']}][-MAX_HISTORY:]


def grant_support(rec, by, why, by_id=None, place=None):
    """Support given by who may take a feature back (the supervisor or the developer): it releases what made it one and
    the signals that stand now in `place`, or, given beforehand, the feature branch the session will find. A new change
    is never released beforehand."""
    if rec.get('role') == FEATURE:
        release(rec, _carried(rec) + (signals(rec, place) if place else []), by, why)
    else:
        release(rec, [{'kind': 'branch', 'value': '*'}], by, why)
    set_role(rec, SUPPORT, by, why, by_id=by_id)


# --------------------------------------------------------------------------------------------------------- the verdict

# state   may change the product   meaning
# none     no    no role, or one to be declared again (`why` is 'order')
# support  yes
# nosteps  yes   a feature where no OpenSpec tree holds the file
# ready    yes   a feature whose blocking steps are done
# blocked  no    steps of `slug` are missing
# choose   no    several changes may be its own: `options`
# nochange no    a feature without a change yet
Standing = namedtuple('Standing', 'state why slug steps options forced under')
FREE = frozenset(('support', 'nosteps', 'ready'))


def _standing(state, why='', slug=None, steps=(), options=(), forced=None, under=None):
    return Standing(state, why, slug, list(steps), list(options), forced, under)


def judge(rec, place, depth=0, subagent=False):
    """The Standing of a session, given its record, in one checkout. It edits the record with what it finds: a role forced
    by a signal, the change that is the only new one, and the changes already seen. An order that waits for its declaration
    is for the session to answer: a `subagent` that was at work when it came goes on under the role it was launched with."""
    role, forced = rec.get('role') if subagent else role_of(rec, place.tree), None
    if role is None and rec.get('role') == FEATURE:
        spent = copy.deepcopy(rec)          # its finished feature no longer counts, whatever is declared next
        set_role(spent, SUPPORT, 'finished')
        found = signals(spent, place)
    else:
        found = signals(rec, place)
    if role != FEATURE and found:
        forced, role = found[0], FEATURE
        name = forced['value'] if forced['kind'] == 'branch' else os.path.basename(forced['value'])
        set_role(rec, FEATURE, 'signal', f'{forced["kind"]} {name}', signal=forced)
    _use_advance(rec, place)
    if role is None:
        return _standing('none', 'order' if rec.get('role') else '')
    if role == SUPPORT:
        return _under(rec, place, depth) or _standing('support')
    return _feature(rec, place)._replace(forced=forced)


def _use_advance(rec, place):
    """A branch released beforehand is the first feature branch the session works on, and only that one."""
    branch = feature_branch(place)
    if branch and not any(one.get('kind') == 'branch' and one.get('value') == branch for one in rec.get('released', ())):
        for one in rec.get('released', ()):
            if one.get('kind') == 'branch' and one.get('value') == '*':
                one['value'] = branch
                return


def _under(rec, place, depth):
    """The Standing of the feature session that gave this support in a brief, when it may not change the product."""
    parent = read(rec.get('under')) if rec.get('under') and depth < 5 else None
    if not parent or parent.get('role') is None:
        return None
    parent, home = copy.deepcopy(parent), parent.get('home') or {}
    if home.get('top') and os.path.isdir(home['top']):
        there = Place(home['top'], home['top'], place.git, bool(home.get('linked')), home.get('tree'), place.lock)
    else:
        there = place
    found = judge(parent, there, depth + 1)
    return found._replace(under=rec['under']) if found.state in ('blocked', 'choose', 'nochange') else None


def _feature(rec, place):
    tree = place.tree
    if tree is None:
        return _standing('nosteps')
    news = [slug for slug in news_of(rec, place) if not _released(rec, 'change', change_path(tree, slug))]
    seen, slug = rec.setdefault('seen', {}), rec.get('slug')
    if not slug:
        if len(news) != 1:
            return _standing('choose', options=news) if news else _standing('nochange')
        slug = rec['slug'] = news[0]
        seen[tree] = news
    found = work_steps.find(tree, slug)
    known = seen.get(tree)
    others = [one for one in news if one != slug and (one not in known if known is not None else not found)]
    if others:
        return _standing('choose', slug=slug, options=[slug, *others] if found else others)
    if known is None:
        seen[tree] = news
    home = (rec.get('home') or {}).get('tree')
    if not found and home and home != tree:
        found = work_steps.find(home, slug)
    if not found:
        return _standing('blocked', 'missing', slug, work_steps.steps(change_path(tree, slug), True))
    steps = work_steps.steps(found[0], slug in news)
    return _standing('blocked' if work_steps.blocking(steps) else 'ready', '', slug, steps)


def remember_home(rec, place):
    """Where the feature is worked on: its steps are read there when nobody names a file. A file of a checkout that does
    not have the change does not move it."""
    slug = rec.get('slug')
    if rec.get('home') and slug and not (place.tree and work_steps.find(place.tree, slug)):
        return
    home = {'top': place.top, 'tree': place.tree, 'linked': place.linked, 'main': place.lock.get('checkout'),
            'branch': work_steps.branch(place.top) if place.git else ''}
    if rec.get('home') != home:
        rec['home'] = home


def go_to_change(rec, place, known):
    """The home of a feature whose change was just named: the checkout that has it, as seen from `place`."""
    tree = holding(place, rec.get('slug')) if rec.get('slug') else None
    found = tree and place_of(tree, known)
    if found:
        remember_home(rec, found._replace(tree=tree))


def settle(session, place, after=None, subagent=False):
    """The Standing of a session in a checkout, with its record brought up to date. `after(record, standing)` may add to
    the record in the same writing."""
    def run(rec):
        standing = judge(rec, place, subagent=subagent)
        if after:
            after(rec, standing)
        return standing
    old = read(*session.ids)
    new = copy.deepcopy(old) if old else {}
    out = run(new)
    if new != (old or {}):
        box = []
        change(session.ids, lambda rec: box.append(run(rec)))
        out = box[0]
    return out


def home_place(rec, known, cwd=None):
    """The Place where a session works: where its feature is, the main checkout once that worktree is gone, where it was
    last denied a change, or `cwd`. None when none is in a supervised project."""
    home = rec.get('home') or {}
    for path in (home.get('top'), home.get('main'), rec.get('last'), cwd):
        place = place_of(os.path.realpath(path), known) if path and os.path.isdir(path) else None
        if place:
            tree = home.get('tree')
            return place._replace(tree=tree) if path == home.get('top') and tree and os.path.isdir(tree) else place
    return None


View = namedtuple('View', 'role slug steps missing pending state')
# What a record says to a person: `pending` when other work arrived after it was declared; `state` as in Standing


def view(rec, place):
    """The View of a record as the disk is now. It changes nothing."""
    role = (rec or {}).get('role')
    if role != FEATURE:
        return View(role, None, [], [], bool(role) and order_pending(rec), role or 'none')
    found = _feature(copy.deepcopy(rec), place) if place else None
    steps = found.steps if found and found.steps else work_steps.steps('/nonexistent', True)
    missing = [] if found and found.state == 'nosteps' else work_steps.missing(steps)
    return View(role, rec.get('slug') or found and found.slug, steps, missing, role_of(rec, place and place.tree) is None,
                found.state if found else 'nochange')


# --------------------------------------------------------------------------------------------------- declaring by words

def marker_line(role, detail='', why=''):
    from . import settings
    what = f'feature {detail or "nueva"}' if role == FEATURE else 'apoyo'
    return f'{settings.SESSION_ROLE_MARKER} {what}: {why}'


def marker_in(text):
    """(role, slug or None, reason) of the marker line of a text, or None. Two that differ mean feature."""
    from . import settings
    found = []
    for line in text.split('\n') if isinstance(text, str) else ():
        line = line.strip()
        if not line.startswith(settings.SESSION_ROLE_MARKER):
            continue
        rest = line[len(settings.SESSION_ROLE_MARKER):].strip()
        match = re.fullmatch(r'(apoyo|feature\s+([\w][\w.-]*))\s*:\s*(\S.*)', rest, re.I)
        if match:
            slug = match.group(2)
            found.append((FEATURE if slug else SUPPORT, None if not slug or slug.lower() == 'nueva' else slug, match.group(3)))
    return next((one for one in found if one[0] == FEATURE), found[0] if found else None)
