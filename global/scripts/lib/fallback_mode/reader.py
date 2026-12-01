"""The usage reader (design D2, E2, E3): usage comes only through account-switch's `usage()` and its shared cache, and
counts only for the app's account. account-switch is loaded as a module from a path that FALLBACK_MODE_ACCOUNT_SWITCH
can override; without it the answer is "unknown, accounts module missing" and the mode never changes because of it.
"""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import tempfile

from . import app_history, paths, refusal as refusal_evidence, session_usage

ORG_CACHE_TTL_S = 3600   # the CLI's organisation changes only with a login: asking Claude every tick would be waste

PROBLEMS = {
    'accounts-missing': 'the accounts module is missing (no account-switch script)',
    'accounts-error': 'the accounts module could not be loaded',
    'org-mismatch': 'usage is not measurable below 100 %: the CLI is logged into another organisation than the app',
    'no-reading': 'the usage endpoint gave no answer',
}


def account_switch_path() -> str:
    return os.path.expanduser(os.environ.get('FALLBACK_MODE_ACCOUNT_SWITCH') or '~/.claude/scripts/account-switch')


def load_account_switch(path: str):
    loader = importlib.machinery.SourceFileLoader('account_switch_for_fallback_mode', path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _token_key(acct):
    """The hash account-switch keys its usage cache by (never the token itself), or None."""
    try:
        token = acct.cli_token()
    except Exception:
        return None
    return hashlib.sha256(token.encode()).hexdigest()[:16] if token else None


def _cache_key(acct):
    try:
        with open(acct.USAGE_CACHE) as fh:
            key = (json.load(fh) or {}).get('key')
        return key if isinstance(key, str) and key else None
    except Exception:
        return None


def _org_cache_path() -> str:
    return os.path.join(paths.state_dir(), 'org-cache.json')


def cli_org(acct, now: float):
    """The CLI's organisation. With a token key it is cached for an hour in the state directory (an id, never a token),
    so a tick usually makes no network call at all."""
    key = _token_key(acct)
    if key:
        try:
            with open(_org_cache_path()) as fh:
                cached = json.load(fh)
            if cached.get('key') == key and cached.get('org') and 0 <= now - cached.get('at', 0) < ORG_CACHE_TTL_S:
                return cached['org']
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    org = acct.cli_org()
    if key and org:
        try:
            os.makedirs(paths.state_dir(), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=paths.state_dir(), prefix='org-cache.')
            with os.fdopen(fd, 'w') as fh:
                json.dump({'key': key, 'org': org, 'at': now}, fh)
            os.replace(tmp, _org_cache_path())
        except OSError:
            pass
    return org


def refusal_state(acct, cfg: dict, now: float) -> dict:
    """{refusal, answered} of the app's refused turns (see refusal.py): a refusal counts only with evidence that it
    still holds, and `answered` says an answered desktop turn came after the newest one."""
    return refusal_evidence.inspect(acct, cfg, now)


def refusal_of(acct, cfg: dict, now: float):
    """{until, what} of a refused turn of the app's account that still holds, or None."""
    return refusal_state(acct, cfg, now)['refusal']


def _app_org():
    path = account_switch_path()
    if os.path.isfile(path):
        try:
            acct = load_account_switch(path)
            return (acct.load(acct.STATE, {}) or {}).get('org')
        except Exception:
            pass
    return None


def app_history_status(cfg: dict, now: float) -> dict:
    """What `doctor` reports about the app-history source: {status, age_s}; see app_history.inspect. Never raises."""
    found = app_history.inspect(cfg, _app_org(), now)
    return {'status': found['status'], 'age_s': found['age_s']}


def session_usage_status(cfg: dict, now: float) -> dict:
    """What `doctor` reports about the app-get-usage source: {status, age_s}. Never raises."""
    found = session_usage.inspect(cfg, _app_org(), now)
    return {'status': found['status'], 'age_s': found['age_s']}


def read(cfg: dict, now: float, fresh: bool = False) -> dict:
    """What there is to know about usage now: {usage, trusted, key, at, problem, refusal, refusal_answered}. Never raises.
    `fresh` ignores the cache's age (right after an account switch the answer must be the new account's)."""
    result = {'usage': None, 'trusted': False, 'key': None, 'at': None, 'problem': None, 'refusal': None,
              'refusal_answered': False, 'source': None, 'max_age_s': None}
    path = account_switch_path()
    if not os.path.isfile(path):
        result['problem'] = 'accounts-missing'
        return result
    try:
        acct = load_account_switch(path)
        app_org = (acct.load(acct.STATE, {}) or {}).get('org')
        found = refusal_state(acct, cfg, now)
        result['refusal'], result['refusal_answered'] = found['refusal'], found['answered']
        if not app_org or cli_org(acct, now) != app_org:
            # The usage endpoint answers for the CLI's account. The app's own history (D36) and the live get_usage
            # captures of its sessions (D37) answer for the app's account; the newer fresh reading wins.
            readings = [app_history.inspect(cfg, app_org, now)['reading'],
                        session_usage.inspect(cfg, app_org, now)['reading']]
            found = max((reading for reading in readings if reading), key=lambda reading: reading['at'], default=None)
            if found:
                result.update(found)
                return result
            result['problem'] = 'org-mismatch'
            return result
        saved = getattr(acct, 'USAGE_FRESH', None)
        if fresh:
            acct.USAGE_FRESH = 0
        try:
            data = acct.usage()
        finally:
            if fresh and saved is not None:
                acct.USAGE_FRESH = saved
    except Exception:
        result['problem'] = 'accounts-error'
        return result
    if not isinstance(data, dict):
        result['problem'] = 'no-reading'
        return result
    result.update(usage=data, trusted=True, key=_cache_key(acct) or _token_key(acct), at=now, source='cli')
    return result
