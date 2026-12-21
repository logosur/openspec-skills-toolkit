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

This module is also where the piece's configuration lives (D10): `load()` reads the `resume-approval` piece for
every module of the change, and `supervisor_module()` loads the supervision package next to this library for the
modules the estimate needs (`stopped`, `ctxread`, `census`), reusing a copy already in the process.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
import re
import statistics
import sys
import time

PIECE = 'resume-approval'

# D10: every value is the design's default; the machine's real values live in its private override.
DEFAULTS = {
    'enabled': False,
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
}
# A project name or null: where a batch goes when its project has no questions session (used by the batch, group 4).
FALLBACK_QUESTIONS_PROJECT = None


def state_dir():
    """The piece's state directory (~/.claude/state/resume-approval). $RESUME_APPROVAL_STATE redirects it (tests)."""
    return os.environ.get('RESUME_APPROVAL_STATE') or os.path.expanduser('~/.claude/state/resume-approval')


def load():
    """The `resume-approval` config piece with every key checked: a value of the wrong shape keeps its default, a
    missing or corrupt piece gives all of them. `fallback_questions_project` is read raw (null or a name)."""
    values = dict(DEFAULTS)
    try:
        lib = os.path.dirname(os.path.realpath(__file__))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from toolkit_config import load_checked, load as load_raw
        values = load_checked(PIECE, DEFAULTS)
        fallback = load_raw(PIECE, {}).get('fallback_questions_project')
        values['fallback_questions_project'] = fallback if isinstance(fallback, str) and fallback.strip() else None
    except Exception:
        values['fallback_questions_project'] = None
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


def price_tokens(tokens, weights, index):
    """The list price of `tokens` at one weight of a price entry, or None without prices."""
    if not weights or not isinstance(tokens, (int, float)):
        return None
    return tokens * weights[index] / 1e6


def _is_plan_model(model):
    """Whether `model` is billed to the plan (feasibility 0.2: only Claude model ids count; anything else in the
    records is a reserve-provider run from before the sandboxed launcher, never calibration input)."""
    return isinstance(model, str) and model.startswith('claude-')


def last_call_ts(ids):
    """Epoch of the newest usage-watch call of the sessions `ids`, or None. Reads only what it needs: a light scan of
    the calls files, no pricing, no attribution."""
    module = usage_watch()
    if not module or not ids:
        return None
    from usage_watch import data as usage_data
    wanted = {i for i in ids if isinstance(i, str) and i}
    newest = None
    try:
        state_dir_path = module.path(usage_config(), 'state_dir')
        for rec in usage_data._records(state_dir_path, 'calls'):
            if rec.get('session') in wanted:
                ts = rec.get('ts')
                if isinstance(ts, (int, float)) and (newest is None or ts > newest):
                    newest = ts
    except Exception:
        return None
    return newest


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

class Estimator:
    """The estimates of one run: the usage-watch records are read and priced once, however many sessions are asked."""

    def __init__(self, now=None, cfg=None):
        self.now = now_of(now)
        self.cfg = cfg if cfg is not None else load()
        self.data = None
        module = usage_watch()
        if module:
            from usage_watch import data as usage_data
            self.data = usage_data.Data(usage_config(), self.now)

    # -- records ------------------------------------------------------------

    def _main_calls(self, ids):
        if self.data is None:
            return []
        return [c for c in self.data.calls if c.get('session') in ids and c.get('kind') == 'main']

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
        models = {}
        if self.data is not None:
            for call in self.data.calls:
                model = call.get('model')
                if isinstance(model, str) and re.search(asked, model):
                    models[model] = max(models.get(model, 0), call.get('ts') or 0)
        if models:
            return max(models, key=models.get)
        return asked

    def _context(self, ids):
        """(tokens, model, source) of the session's context: its last main call in the records (`ctx`), else the last
        assistant usage of its transcript, else (None, None, None)."""
        calls = sorted(self._main_calls(ids), key=lambda c: (c.get('ts') or 0, c.get('id') or ''))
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
            figures = []
            if self.data is not None:
                by_role = {}
                for call in self.data.calls:
                    if call.get('kind') == 'main' and call.get('turn'):
                        by_role.setdefault(call.get('session'), set()).add(call['turn'])
                for sid in by_role:
                    if (self.data.session(sid) or {}).get('role') == role:
                        figures += self._turn_figures([c for c in self.data.calls
                                                       if c.get('session') == sid and c.get('kind') == 'main'])
        if not figures:
            return None
        picked = figures[-int(self.cfg['turn_sample']):]
        tokens = [t[0] for t in picked]
        price = [t[1] for t in picked]
        return (statistics.median(tokens), statistics.median(price))

    # -- the estimate --------------------------------------------------------

    def estimate(self, session, model=None, info=None, rows=None):
        """One session's estimate (D2): {session, ids, cwd, project, role, model, cache, context, source,
        first_call {tokens, price}, cold_tokens, typical {tokens, price} or None, sum {tokens, price}, unknown}.
        `info` is a `stopped_info` result, computed here when the caller has none; `model` names the model the wake
        will run on (a family word or a full id, the Sonnet variant of the dialog)."""
        cfg = self.cfg
        if info is None:
            info = self._supervisor('stopped').stopped_info(session, rows=rows, now=self.now)
        ids = info.get('ids') or [session]
        context, current_model, source = self._context(ids)
        model_id = self.resolve_model(model, current_model)
        stopped_mod = self._supervisor('stopped')
        cold_stop = bool(set(info.get('reasons') or []) & set(stopped_mod.COLD_REASONS))
        if model and model_id != current_model:
            cache = 'cold'   # a model change always writes the cache cold
        else:
            cache = 'cold' if cold_stop else 'warm'
        prices = (usage_config() or {}).get('prices')
        weights = price_of(model_id, prices) if prices else None
        if context is None:
            first_tokens, cold_tokens, price = None, None, None
        elif cache == 'cold':
            first_tokens, cold_tokens = context, context
            price = price_tokens(context, weights, 2)   # a one-hour cache write
        else:
            first_tokens, cold_tokens = context, 0
            price = price_tokens(context, weights, 4)   # a cache read: a tenth of an input token per token
        role = self._role_of(ids)
        typical = self.typical_turn(ids, role=role)
        unknown = context is None
        sum_tokens = sum_price = None
        if not unknown:
            sum_tokens = first_tokens + (typical[0] if typical else 0)
            sum_price = price if price is None else (price + (typical[1] if typical else 0))
        return {
            'session': session, 'ids': ids, 'cwd': info.get('cwd'), 'project': self._project(ids, info.get('cwd')),
            'role': role, 'model': model_id, 'cache': cache, 'context': context, 'source': source,
            'first_call': {'tokens': first_tokens, 'price': price}, 'cold_tokens': cold_tokens,
            'typical': {'tokens': typical[0], 'price': typical[1]} if typical else None,
            'sum': {'tokens': sum_tokens, 'price': sum_price}, 'unknown': unknown,
        }

    def _project(self, ids, cwd):
        """The project name of the session: what usage-watch's attribution resolves, else the folder of its cwd."""
        if self.data is not None:
            for sid in ids:
                name = (self.data.session(sid) or {}).get('project')
                if name and name != 'unknown':
                    return name
        if cwd:
            return os.path.basename(cwd.rstrip('/')) or None
        return None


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
