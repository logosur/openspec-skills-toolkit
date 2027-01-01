"""The cost of waking one stopped session (change resume-cost-approval, D2), and the piece's configuration (D10).

One estimate per session, from its own records: the context of its last main call in the usage-watch records
(deduplicated by message id, `ctx` when the record carries it), or, with no call recorded, the last assistant usage
of its transcript; with neither, `unknown` (shown as such, never as zero, and the wake asks). The first call of the
wake is that context priced as a one-hour cache write when the cache is cold (the stop was `idle`, `no-process` or
`account-changed`, or the model changes: a model change always writes cold), as a cache read when it is warm. The
typical turn is the median of the session's last `turn_sample` turns, each without its first call; a session with no
history takes the median of its role on the machine. Prices and records come from the `usage-watch` piece: nothing is
copied, and without that library there are no records and no prices, so the estimate is unknown or unpriced and the
wake asks (fail safe).

A session that is known to have been cleared has no context to read: it starts a new conversation. Its first call is
estimated as a fresh start, the size the first calls recorded on this machine had (change resume-cost-after-restart).

This module is also where the piece's configuration lives (D10): `load()` reads the `resume-approval` piece for
every module of the change, and `supervisor_module()` loads the supervision package next to this library for the
modules the estimate needs (`stopped`, `ctxread`, `census`), reusing a copy already in the process.
"""
from __future__ import annotations

import contextlib
import hashlib
import glob
import io
import importlib
import importlib.util
import json
import math
import os
import re
import statistics
import sys
import time

_LIB = os.path.dirname(os.path.realpath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
import resume_digest   # noqa: E402

PIECE = 'resume-approval'

# A fresh start is priced on the newest first calls of the session's own earlier conversations (the largest of them),
# else on this percentile of the first calls of the main sessions of the last days, when there are enough to have one.
FRESH_OWN = 3
FRESH_PERCENTILE = 0.9
FRESH_DAYS = 7
FRESH_MIN_SAMPLES = 5

# D10: every value is the design's default; the machine's real values live in its private override.
DEFAULTS = {
    'enabled': False,
    'decided_by': 'machine',    # only the exact word 'him' asks him; anything else, or nothing, is `resume_machine`: never a question
    'hold_from_pct': 90,        # with 'machine': from this use of the 5-hour window on, nothing is woken until it resets
    'stale_after_min': 60,
    'approval_valid_min': 60,
    'reestimate_factor': 1.5,
    'turn_sample': 10,
    'calibration_samples': 20,
    'extra_usage_from_pct': 95,
    'notify': True,
    'ask_from_tokens': 200000,
    'ask_from_pct': 5,
    'burst_tokens': 500000,
    'burst_window_min': 15,
    # The «Pasarlas a Sonnet» path of the dialog (D5). It stays off until task 0.1 settles how a session that resumes
    # on another model behaves: off, the dialog offers approve and deny only and `answer --sonnet` is refused.
    'sonnet_path': False,
    'fresh_context_tokens': 0,   # Desktop handoff, disabled by default
    'required_sonnet': '',   # optional minimum installed Sonnet id for costly, approved wakes
    # What the app's own closing stopped resumes without his answer when it was in use this many minutes before (0: off)
    'app_close_grace_min': 0,
    # After an account switch, and only then, the supervisors it lists resume without the cost approval, once each
    'after_switch_supervisors': False,
    # What he ordered to leave asleep (a checkout, or `checkout#subproject`): `account-switch doctor` fails while one of them is not
    # declared in its own project (`asleep` of its supervision.json), which is what holds it
    'asleep_ordered': [],
}
# A project name or null: where a batch goes when its project has no questions session (used by the batch, group 4).
FALLBACK_QUESTIONS_PROJECT = None


def state_dir():
    """The piece's state directory (~/.claude/state/resume-approval). $RESUME_APPROVAL_STATE redirects it (tests)."""
    return os.environ.get('RESUME_APPROVAL_STATE') or os.path.expanduser('~/.claude/state/resume-approval')


def load():
    """The `resume-approval` config piece with every key checked: a value of the wrong shape keeps its default, a
    missing or corrupt piece gives all of them."""
    values = dict(DEFAULTS)
    try:
        lib = os.path.dirname(os.path.realpath(__file__))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from toolkit_config import load_checked
        values = load_checked(PIECE, DEFAULTS)
    except Exception:
        pass
    if values['decided_by'] != 'him':          # both end in a question to him
        values.update(fresh_context_tokens=0, required_sonnet='')
    return values


def now_of(explicit=None):
    """--now, else $RESUME_APPROVAL_NOW, else the clock (tests run on a simulated time)."""
    for value in (explicit, os.environ.get('RESUME_APPROVAL_NOW')):
        if value:
            try:
                return float(value)
            except (TypeError, ValueError):
                pass
    return time.time()


# ---------------------------------------------------------------- the supervision package

_PKG = None


def supervisor_module(name):
    """One module of the supervision package installed next to this library. A copy already in the process is reused
    (supervisor-lock loads it under a name of its own); none is loaded under `supervisor` (tests do that); else the
    copy next to this file is loaded under supervisor-lock's own name, so two copies never collide."""
    global _PKG
    if _PKG is None:
        for loaded in list(sys.modules):
            if loaded == 'supervisor' or loaded.startswith('_supervisor_lock_'):
                _PKG = loaded
                break
    if _PKG is None:
        package_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'supervisor')
        _PKG = '_supervisor_lock_' + hashlib.sha1(package_dir.encode()).hexdigest()[:12]
        if _PKG not in sys.modules:
            spec = importlib.util.spec_from_file_location(_PKG, os.path.join(package_dir, '__init__.py'),
                                                          submodule_search_locations=[package_dir])
            package = importlib.util.module_from_spec(spec)
            sys.modules[_PKG] = package
            spec.loader.exec_module(package)
    return importlib.import_module(f'{_PKG}.{name}')


# ---------------------------------------------------------------- the usage-watch records

_USAGE = []


def usage_watch():
    """The usage-watch library next to this one, or None when it is absent or does not load (its module is optional:
    without it there are no recorded calls and no prices, so nothing is guessed)."""
    if not _USAGE:
        lib = os.path.dirname(os.path.realpath(__file__))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        try:
            _USAGE.append(importlib.import_module('usage_watch.config'))
        except Exception:
            _USAGE.append(None)
    return _USAGE[0]


def _app_records(cfg):
    """The app's records as usage-watch reads them (`attribution.app_records`), once per scope: listing them takes a
    visit to every account folder."""
    from usage_watch import attribution
    return scoped('app', 'raw', lambda: attribution.app_records(cfg))


def app_record_of(session):
    """The desktop app's record of a session, by its app id (`local_…`) or its CLI id: {sessionId, cliSessionId, cwd,
    title, …} from the newest copy across the account folders (usage-watch's reader, which keeps its own cache), or
    None. Read once per scope."""
    def build():
        cfg = usage_config()
        if not cfg:
            return {}
        try:
            records = _app_records(cfg)
        except Exception:
            return {}
        out = {}
        for rec in records:
            for key in ('sessionId', 'cliSessionId'):
                value = rec.get(key)
                if isinstance(value, str) and value:
                    out.setdefault(value, rec)
        return out
    return scoped('app', 'records', build).get(session)


def _whole_app_record(local):
    """The newest copy of one app record with every field (`app_record_of` keeps a few), or {}."""
    cfg = usage_config()
    base = usage_watch().path(cfg, 'app_sessions_dir') if cfg else None
    copies = []
    for path in glob.glob(os.path.join(glob.escape(base), '*', '*', glob.escape(local) + '.json')) if base else ():
        try:
            copies.append((os.stat(path).st_mtime_ns, path))
        except OSError:
            continue
    for _, path in sorted(copies, reverse=True):
        try:
            with open(path, encoding='utf-8') as fh:
                record = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            return record
    return {}


def _stamp(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def cleared_of(session):
    """{at, model, before} when `session` is known to have been cleared and has no conversation since: the app has a
    record of it, the record names no conversation, and either the recycling marker or the record's own history dates
    the clear. `before` are its earlier conversations, the newest last. None otherwise: a conversation that cannot be
    found or read is not a cleared one."""
    known = app_record_of(session)
    if not known or known.get('cliSessionId') or not isinstance(known.get('sessionId'), str):
        return None
    record = _whole_app_record(known['sessionId'])
    if not record or record.get('cliSessionId'):
        return None
    at, before = [], []
    history = record.get('clearHistory') if isinstance(record.get('clearHistory'), dict) else {}
    current = history.get('current') if isinstance(history.get('current'), dict) else {}
    if _stamp(current.get('clearedAt')):
        at.append(current['clearedAt'] / 1000)      # the app writes milliseconds
    prior = record.get('priorCliSessionIds')
    before += prior if isinstance(prior, list) else []
    left = history.get('left')
    before += [entry.get('cliSessionId') for entry in (left if isinstance(left, list) else []) if isinstance(entry, dict)]
    try:
        marker = supervisor_module('recycle').read_marker(known['sessionId'])
    except Exception:
        marker = {}
    before.append(marker.get('cli_before'))
    if _stamp(marker.get('cleared_at')) and not _stamp(marker.get('picked_up_at')) \
            and marker.get('declined_at') is None and not marker.get('error'):
        at.append(marker['cleared_at'])
    if not at:
        return None
    return {'at': max(at), 'model': record.get('model') if isinstance(record.get('model'), str) else None,
            'before': list(dict.fromkeys(one for one in before if isinstance(one, str) and one))}


_WORKTREE = re.compile(r'^(?P<repo>.+?)/\.claude/worktrees/[^/]+(?:/.*)?$')
_SHARED_WORKTREE = re.compile(r'^(?P<base>.+?)/worktrees/(?P<project>[^/]+)/[^/]+(?:/.*)?$')


def project_of_cwd(cwd):
    """(name, root) of the project a folder belongs to, the way the supervision names it (the folder of the git
    checkout, worktrees included; a workspace folder is its own project), else usage-watch's reading of a folder the
    supervision does not know (its own name). A folder that is gone is read from where the worktree conventions put it:
    `<repo>/.claude/worktrees/<name>` belongs to that repository, `<base>/worktrees/<project>/<name>` to `<project>`
    (its root is `<base>/<project>` when that exists); any other folder that is gone gives its own name, as usage-watch
    does. (None, None) without a folder; `root` is None when only the name is known."""
    if not isinstance(cwd, str) or not cwd.startswith('/'):
        return None, None
    cwd = cwd.rstrip('/') or '/'

    def supervision(path):
        try:
            with contextlib.redirect_stderr(io.StringIO()):   # `resolve` says «NOT A GIT REPOSITORY» before it exits
                found = supervisor_module('projects').resolve(path)
        except (SystemExit, Exception):
            return None
        return (found['name'], found['checkout']) if found.get('name') else None

    if os.path.isdir(cwd):
        return supervision(cwd) or (os.path.basename(cwd) or None, cwd)
    match = _WORKTREE.match(cwd)
    if match and os.path.isdir(match.group('repo')):
        found = supervision(match.group('repo'))
        if found:
            return found
    match = _SHARED_WORKTREE.match(cwd)
    if match:
        root = os.path.join(match.group('base'), match.group('project'))
        found = supervision(root) if os.path.isdir(root) else None
        return found or (match.group('project'), None)
    return os.path.basename(cwd) or None, None


def usage_config():
    """The usage-watch piece as its own module loads it, or None without the library."""
    module = usage_watch()
    return module.load() if module else None


def price_of(model, prices):
    """The weights of `model` in a usage-watch price table (per million tokens: in, cw5, cw1h, cr, out), or None."""
    try:
        for pattern, weights in prices.items():
            if re.search(pattern, model or ''):
                return weights
    except (re.error, TypeError):
        pass
    return None


def price_tokens(tokens, weights, field):
    """The list price of `tokens` at one weight of a price entry, or None without prices."""
    if not weights or not isinstance(tokens, (int, float)):
        return None
    from usage_watch.data import TOKENS
    return tokens * weights[TOKENS.index(field)] / 1e6


def _is_plan_model(model):
    """Whether `model` is billed to the plan (feasibility 0.2: only Claude model ids count; anything else in the
    records is a reserve-provider run from before the sandboxed launcher, never calibration input)."""
    return isinstance(model, str) and model.startswith('claude-')


# ---------------------------------------------------------------- one read of the records per run
#
# One verdict needs the call records for the estimate of every target, for the calibration of every window and for the
# last call of every target. `resume_digest` keeps them on disk in a compact form, so a run parses only the day file that
# grew; inside a `records_scope()` that form is loaded once (a file that changes is looked at again) and everything
# derived from it is computed once; outside one, every function loads it afresh. A scope holds the records only while it
# is open: a long-lived process that never opens one keeps nothing.

_SCOPE = None


@contextlib.contextmanager
def records_scope():
    """Share one reading of the usage-watch call records between everything the block asks. Re-entrant."""
    global _SCOPE
    outer = _SCOPE is None
    if outer:
        _SCOPE = {}
    try:
        yield
    finally:
        if outer:
            _SCOPE = None


def scoped(kind, key, compute):
    """`compute()` once per scope for (kind, key); without a scope, every time."""
    if _SCOPE is None:
        return compute()
    memo = _SCOPE.setdefault(kind, {})
    if key not in memo:
        memo[key] = compute()
    return memo[key]


def _digest_folder():
    """Where the digests of the call records live (None: nowhere, every file is parsed)."""
    return os.path.join(state_dir(), resume_digest.FOLDER)


def call_store(state_dir_path):
    """The call records of usage-watch's `state_dir` as a `resume_digest.Store`: loaded once per scope, and again only
    the day files that changed since."""
    from usage_watch import data as usage_data
    held = _SCOPE.setdefault('store', {}).get(state_dir_path) if _SCOPE is not None else None
    days, seal = {}, []
    paths = usage_data.day_files(state_dir_path, 'calls')
    for path in paths:
        try:
            ident = resume_digest.ident_of(os.stat(path))
        except OSError:
            continue
        day = held[1].get(path) if held else None
        if day is None or day.ident != ident:
            day = resume_digest.load_day(path, _digest_folder())
        if day is not None:
            days[path] = day
            seal.append(day)
    if held and len(seal) == len(held[2].days) and all(a is b for a, b in zip(seal, held[2].days)):
        return held[2]
    if held is None and _digest_folder():
        resume_digest.prune(_digest_folder(), paths)
    store = resume_digest.Store(seal)
    if _SCOPE is not None:
        _SCOPE['store'][state_dir_path] = (state_dir_path, days, store)
    return store


def call_records(state_dir):
    """Every valid call record, in the order `usage_data._records` gives them, with the fields the digest keeps."""
    return call_store(state_dir).records()


def usage_data_for(cfg, now):
    """The usage-watch `Data` of `now` for its turns, sessions and roles, built once per scope. The calls are not in it:
    `store` answers for them."""
    from usage_watch import data as usage_data
    state_dir = usage_watch().path(cfg, 'state_dir')
    store = call_store(state_dir)
    held = _SCOPE.setdefault('data', {}).get(state_dir) if _SCOPE is not None else None
    if held is not None and held[1] is store and (
            held[0] == now or (now > held[0] and not store.any_between(held[0], now))):
        return held[2]   # the same files, and no call between the two instants: the same `Data`
    data = usage_data.Data(cfg, now, records=(), app_records=_app_records(cfg))
    data.calls = data.last_call = None     # not «no calls»: whoever reads them here must ask the store
    data.store, data.derived = store, {}   # `derived`: what the estimators worked out of it, once for all of them
    if _SCOPE is not None:
        _SCOPE['data'][state_dir] = (now, store, data)
    return data


def last_call_ts(ids):
    """Epoch of the newest usage-watch call of the sessions `ids`, or None: no pricing, no attribution."""
    module = usage_watch()
    if not module or not ids:
        return None
    try:
        store = call_store(module.path(usage_config(), 'state_dir'))
        return store.last_ts({i for i in ids if isinstance(i, str) and i})
    except Exception:
        return None


def plan_units_between(start, end):
    """The list price of the plan's calls recorded in (start, end], each id counted once as the read of the files up to
    `end` would count it, or None when the interval cannot be priced: no plan call in it, or a plan model with no price
    entry. The sum runs in the order a read gives the calls, so the figure is the same to the last digit."""
    module = usage_watch()
    if not module:
        return None
    try:
        cfg = usage_config()
        prices = cfg.get('prices') or {}
        return call_store(module.path(cfg, 'state_dir')).units(
            start, end, lambda model: price_of(model, prices) if _is_plan_model(model) else False)
    except Exception:
        return None


# ---------------------------------------------------------------- text

def fmt_tokens(value):
    """400000 -> «400 000 tokens» (None -> «desconocido»)."""
    if not isinstance(value, (int, float)):
        return 'desconocido'
    return f'{int(round(value)):,}'.replace(',', ' ') + ' tokens'


def fmt_price(value):
    """6.2 -> «6,20 $» (None -> «coste desconocido»)."""
    if not isinstance(value, (int, float)):
        return 'coste desconocido'
    return f'{value:.2f}'.replace('.', ',') + ' $'


def fmt_pct(value):
    if not isinstance(value, (int, float)):
        return '?'
    return f'{value:.0f} %'


# ---------------------------------------------------------------- the estimate

def needs_fresh(tokens, cfg):
    threshold = cfg.get('fresh_context_tokens', 0)
    return cfg.get('enabled') and threshold > 0 and (tokens or 0) >= threshold


def sonnet_version(model):
    match = re.fullmatch(r'claude-sonnet-([0-9]{1,3})-([0-9]{1,3})', model or '')
    return tuple(map(int, match.groups())) if match else ()


def latest_sonnet(floor, observed):
    """Highest numbered first-party Sonnet observed here, never a downgrade to a more recent old-model call."""
    if not floor:
        return None
    if not sonnet_version(floor):
        return ''  # misconfigured: refuse to wake on an arbitrary model
    return max({*observed(), floor}, key=sonnet_version)


def confirmed_model(target, required):
    """Read the app's selected model, not the model of an old message or a price estimate."""
    record = app_record_of(target)
    return bool(required and record and not record.get('isArchived') and record.get('model') == required)


class Estimator:
    """The estimates of one run: the usage-watch records are read and priced once, however many sessions are asked."""

    def __init__(self, now=None, cfg=None):
        self.now = now_of(now)
        self.cfg = cfg if cfg is not None else load()
        self.data, self.prices = None, {}
        if usage_watch():
            cfg = usage_config()
            self.data, self.prices = usage_data_for(cfg, self.now), cfg.get('prices') or {}

        self.required_sonnet = latest_sonnet(self.cfg.get('required_sonnet'), self._observed_models)

    # -- records ------------------------------------------------------------

    def _derived(self, key, compute):
        """`compute(store, now)` once per reading of the records: a run builds several estimators on the same one."""
        if key not in self.data.derived:
            self.data.derived[key] = compute(self.data.store, self.now)
        return self.data.derived[key]

    def _observed_models(self):
        """{model: its newest call} of the calls recorded, the model that appears first, first."""
        return self._derived('models', lambda store, now: store.models(now)) if self.data is not None else {}

    def _main_calls(self, ids):
        """The main calls of the sessions `ids` by time and id, each with its `tokens` and its list price `units`."""
        if self.data is None:
            return []
        from usage_watch import data as usage_data
        calls = self.data.store.main_calls(ids, self.now)
        for call in calls:
            weights = usage_data.price_of(call['model'] or '', self.prices)
            call['tokens'] = sum(call[k] for k in usage_data.TOKENS)
            call['units'] = 0.0 if weights is None else sum(call[k] * w for k, w in zip(usage_data.TOKENS, weights)) / 1e6
        return calls

    def _transcripts(self, session):
        """The main transcripts of `session` (its app `local_…` id or a CLI id), without duplicates."""
        try:
            return self._supervisor('census').transcripts_of(session)
        except Exception:
            return []

    def _supervisor(self, name):
        return supervisor_module(name)

    # -- figures -----------------------------------------------------------

    def resolve_model(self, asked, current=None):
        """The model id an estimate prices at. A full id (it names a family) is used as it is; a bare word (sonnet,
        opus…) is the newest model recorded on this machine of that family — the machine's own ids, never a name built
        here — and, with none recorded, the word itself, which prices only if a price entry matches it."""
        if not asked:
            return current
        if '-' in asked:
            return asked
        models = {model: ts for model, ts in self._observed_models().items() if re.search(asked, model)}
        if models:
            return max(models, key=models.get)
        return asked

    def _context(self, ids):
        """(tokens, model, source) of the session's context: its last main call in the records (`ctx`), else the last
        assistant usage of its transcript, else (None, None, None)."""
        calls = self._main_calls(ids)
        if calls:
            last = calls[-1]
            tokens = last.get('ctx') if isinstance(last.get('ctx'), int) else None
            if tokens is None:
                tokens = sum(int(last.get(k) or 0) for k in ('in', 'cw5', 'cw1h', 'cr'))
            return tokens, last.get('model'), 'calls'
        for path in self._transcripts(ids[0] if ids else ''):
            info = self._supervisor('ctxread').read(path)
            if info and info.get('ctx_now'):
                model = None
                recs = self._supervisor('transcripts').conv_records(path)
                for rec in reversed(recs):
                    if rec.get('type') == 'assistant' and not rec.get('isApiErrorMessage'):
                        model = (rec.get('message') or {}).get('model')
                        break
                return info['ctx_now'], model, 'transcript'
        return None, None, None

    def _fresh_start(self, session, ids):
        """What a cleared session's first call is expected to weigh: {tokens, model, source, samples, before}, or None
        for a session that is not known to have been cleared, or that has run since. `tokens` is None when the records
        hold nothing to take the size from."""
        cleared = cleared_of(session)
        if cleared is None:
            return None
        found = {'tokens': None, 'model': cleared['model'], 'source': None, 'samples': 0, 'before': cleared['before']}
        if self.data is None:
            return found
        store = self.data.store
        if (store.last_ts(ids) or 0) > cleared['at']:
            return None
        first = self._derived('first calls', lambda store, now: store.first_calls(now))
        own = sorted((first[one] for one in cleared['before'] if one in first), reverse=True)[:FRESH_OWN]
        if own:
            return dict(found, tokens=max(call[2] for call in own), source='fresh-start:own', samples=len(own))
        since = self.now - FRESH_DAYS * 86400
        others = sorted({call[1]: call[2] for call in first.values() if call[0] > since}.values())
        if len(others) >= FRESH_MIN_SAMPLES:
            return dict(found, tokens=others[math.ceil(FRESH_PERCENTILE * len(others)) - 1],
                        source='fresh-start:sessions', samples=len(others))
        return found

    def _turn_figures(self, calls):
        """[(tokens, price, ended_at)] of the turns of `calls`, each without its first call (the first call of a wake
        is estimated on its own). Tokens are the call's five token fields, price its list price."""
        turns = {}
        for call in calls:
            if call.get('turn'):
                turns.setdefault(call['turn'], []).append(call)
        out = []
        for group in turns.values():
            group = sorted(group, key=lambda c: (c.get('ts') or 0, c.get('id') or ''))
            rest = group[1:]
            if not rest:
                continue
            tokens = sum(int(c.get('tokens') or 0) for c in rest)
            price = sum(c.get('units') or 0.0 for c in rest)
            out.append((tokens, price, max((c.get('ts') or 0) for c in rest)))
        return sorted(out, key=lambda t: t[2])

    def _role_of(self, ids):
        if self.data is not None:
            for sid in ids:
                role = (self.data.info.get(sid) or {}).get('role')
                if role:
                    return role
        return None

    def typical_turn(self, ids, role=None):
        """(tokens, price) of a typical turn of this session: the median of its last `turn_sample` turns, or, with no
        history, the median of the turns of its role on this machine; None when neither has a figure."""
        figures = self._turn_figures(self._main_calls(ids))
        if not figures and role:
            figures = self._role_figures(role)
        if not figures:
            return None
        picked = figures[-int(self.cfg['turn_sample']):]
        tokens = [t[0] for t in picked]
        price = [t[1] for t in picked]
        return (statistics.median(tokens), statistics.median(price))

    def _role_figures(self, role):
        """The turn figures of the sessions of `role`, one session after the other in the order of their first turn: as
        many of the last ones as the median takes, computed once per role."""
        if self.data is None:
            return []
        wanted = int(self.cfg['turn_sample'])

        def compute(store, now):
            picked = []
            for sid in reversed(store.sessions_with_turns(now)):
                if (self.data.session(sid) or {}).get('role') == role:
                    picked = self._turn_figures(self._main_calls([sid])) + picked
                    if 0 < wanted <= len(picked):
                        break
            return picked
        return self._derived(('role', role, wanted), compute)

    # -- the estimate --------------------------------------------------------

    def estimate(self, session, model=None, info=None, rows=None):
        """One session's estimate (D2): {session, ids, cwd, project, role, model, cache, context, source,
        first_call {tokens, price}, cold_tokens, typical {tokens, price} or None, sum {tokens, price}, unknown}.
        A session known to have been cleared is estimated as a fresh start: `source` is `fresh-start:own` (its own earlier
        conversations) or `fresh-start:sessions` (the machine's), `samples` how many first calls it was taken from.
        `info` is a `stopped_info` result, computed here when the caller has none; `model` names the model the wake
        will run on (a family word or a full id, the Sonnet variant of the dialog)."""
        cfg = self.cfg
        if info is None:
            info = self._supervisor('stopped').stopped_info(session, rows=rows, now=self.now)
        ids = info.get('ids') or [session]
        fresh = self._fresh_start(session, ids)
        if fresh:
            context, current_model, source = fresh['tokens'], fresh['model'], fresh['source']
        else:
            context, current_model, source = self._context(ids)
        model_id = self.resolve_model(model, current_model)
        stopped_mod = self._supervisor('stopped')
        cold_stop = bool(set(info.get('reasons') or []) & set(stopped_mod.COLD_REASONS))
        if fresh or (model and model_id != current_model):
            cache = 'cold'   # a new conversation and a model change always write the cache cold
        else:
            cache = 'cold' if cold_stop else 'warm'
        prices = (usage_config() or {}).get('prices')
        weights = price_of(model_id, prices) if prices else None
        if context is None:
            first_tokens, cold_tokens, price = None, None, None
        elif cache == 'cold':
            first_tokens, cold_tokens = context, context
            price = price_tokens(context, weights, 'cw1h')   # a one-hour cache write
        else:
            first_tokens, cold_tokens = context, 0
            price = price_tokens(context, weights, 'cr')
        role = self._role_of(ids)
        typical = self.typical_turn(fresh['before'] if fresh else ids, role=role)
        unknown = context is None
        sum_tokens = sum_price = None
        if not unknown:
            sum_tokens = first_tokens + (typical[0] if typical else 0)
            sum_price = price if price is None else (price + (typical[1] if typical else 0))
        project, root = self._project(ids, info.get('cwd'))
        return {
            'session': session, 'ids': ids, 'cwd': info.get('cwd'), 'project': project, 'root': root,
            'role': role, 'model': model_id, 'cache': cache, 'context': context, 'source': source,
            'samples': fresh['samples'] if fresh else None,
            'first_call': {'tokens': first_tokens, 'price': price}, 'cold_tokens': cold_tokens,
            'typical': {'tokens': typical[0], 'price': typical[1]} if typical else None,
            'sum': {'tokens': sum_tokens, 'price': sum_price}, 'unknown': unknown,
        }

    def _project(self, ids, cwd):
        """(name, root) of the session's project: the supervision's name for its folder, else what usage-watch's
        attribution resolves from the app record, else None (never a guess from the last folder name of a path that is
        gone: a project that cannot be placed has to be reported, not filed under a wrong name)."""
        name, root = project_of_cwd(cwd)
        if name:
            return name, root
        if self.data is not None:
            for sid in ids:
                found = (self.data.session(sid) or {}).get('project')
                if found and found != 'unknown':
                    return found, None
        return None, None


def batch(estimate_rows):
    """The totals of a list of per-session estimates: sums of the first calls and typical turns; `unknown` when any
    session's cost is unknown (sessions that share nothing do not share cache, so the sum is exact for the calls)."""
    tokens = prices = 0
    unknown = False
    for est in estimate_rows:
        if est['unknown']:
            unknown = True
            continue
        tokens += est['sum']['tokens'] or 0
        price = est['sum']['price']
        prices = None if price is None or prices is None else prices + price
    return {'tokens': None if unknown else tokens, 'price': None if unknown else prices, 'unknown': unknown}
