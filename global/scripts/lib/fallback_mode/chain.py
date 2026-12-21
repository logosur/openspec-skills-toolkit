"""The chain of reserve providers: which one serves the next run, and what each one's state is.

The chain is `config.chain(cfg)`: the entries of the `providers` list in order, or the single `provider` object as a
chain of one called `default` (the original shape, whose behaviour is unchanged: no credential check, no skipping).
Nothing here reaches outside that list, and nothing here sends a request: the states come from the config, from the
credential files (read to see whether they resolve, never kept) and from the state file.

A provider's `status`:
    not_configured  no base URL or no model
    no_base_url     `auth.base_url_env` names a variable that gives no usable URL (missing, empty, not a URL): skipped
    no_engine       the engine cannot serve: an engine or wire the module does not know, `opencode` in the single
                    `provider` setting, or no opencode binary or launcher file (`config.engine_problem`): skipped, like
                    not_configured
    no_credential   `auth` names a file that is missing, empty or unreadable (only in a `providers` chain): skipped
    latched         out of credit (or failed runs), waiting for its retry time
    credential_rejected  set by `mark_rejected` only: it rejected the credential of the run in hand, so that run does
                    not go back to it while the rejection stands
    probe           its latch has expired: one run at a time may try it again
    down            its health probe said it is not answering
    unknown         never probed yet
    ok              usable
"""
from __future__ import annotations

import os

from . import config as C
from . import redact as R
from . import state as S

USABLE = ('ok', 'unknown', 'probe')   # what the runner may start a run on (a probe only when its slot is free)


def token_problem(provider: dict):
    """Why the credential of `provider` is not available, or None: it names no credential file, or the file resolves
    under the launcher's own rules (`redact.read_token`). The reason never holds the file's content."""
    auth = provider.get('auth') or {}
    path = (auth.get('token_file') or '').strip()
    if not path:
        return None
    env = (auth.get('token_env') or '').strip()
    if not env:
        return 'auth.token_env is empty'
    _token, problem = R.read_token(os.path.realpath(os.path.expanduser(path)), env)
    return problem


def states(cfg: dict, stored: dict, now: float) -> list[dict]:
    """One entry per provider of the chain, in order: `name`, `provider`, `status`, and `why` (the credential's
    problem), `latch`, `phase` and `ok` when they apply."""
    explicit = C.explicit(cfg)
    out = []
    for provider in C.chain(cfg):
        name = provider['name']
        entry = {'name': name, 'provider': provider, 'status': None, 'why': None,
                 'latch': S.latch_of(stored, name), 'phase': None, 'ok': S.ok_of(stored, name)}
        entry['phase'] = S.phase_of(entry['latch'], now)
        info = C.base_url_info(provider)
        if not C.provider_model_set(provider):
            entry['status'] = 'not_configured'
        elif not info['url'] and info['variable']:
            entry['status'], entry['why'] = 'no_base_url', info['problem']
        elif not info['url']:
            entry['status'] = 'not_configured'
        elif C.engine_problem(provider, explicit):
            entry['status'], entry['why'] = 'no_engine', C.engine_problem(provider, explicit)
        elif explicit and token_problem(provider):
            entry['status'], entry['why'] = 'no_credential', token_problem(provider)
        elif entry['phase'] == 'waiting':
            entry['status'] = 'latched'
        elif entry['phase'] == 'probe':
            entry['status'] = 'probe'
        else:
            entry['status'] = 'ok' if entry['ok'] is True else 'down' if entry['ok'] is False else 'unknown'
        out.append(entry)
    return out


def rejection_names(cfg):
    """The providers a stored rejection may name: those of an explicit chain. None (no filter) for the single
    `provider` setting or when no config is given, which keeps every rejection as it was recorded."""
    return C.names(cfg) if cfg is not None and C.explicit(cfg) else None


def standing_rejection(cfg):
    """`state.credential_rejected()` without the rejections of a provider that is no longer in the explicit chain
    (a run of it would be the only thing to clear them, and there will be none). A rejection with no provider name
    always stays."""
    return S.credential_rejected(rejection_names(cfg))


def rejected_providers(cfg=None) -> set:
    """The providers whose rejection of the credential still stands: no run of theirs has signed in since. With the
    config, only those still in an explicit chain."""
    return {row.get('provider') for row in S.rejections(standing_rejection(cfg)) if row.get('provider')}


def still_rejected(rejected_by) -> list[str]:
    """The names of a run's `rejected_by` whose rejection still stands: that run is not started on them."""
    standing = rejected_providers()
    return [name for name in rejected_by or [] if name in standing]


def mark_rejected(entries: list[dict], names) -> list[dict]:
    """`entries` with the named providers as `credential_rejected`, unless they are unusable for another reason."""
    return [dict(entry, status='credential_rejected')
            if entry['name'] in names and entry['status'] in ('ok', 'unknown', 'probe', 'down') else entry
            for entry in entries]


def waiting(entries: list[dict]) -> bool:
    """True when the work waits for a provider's credit: every provider is latched, or cannot be used for want of a
    configuration or a credential, and at least one is latched."""
    return (any(entry['status'] == 'latched' for entry in entries)
            and all(entry['status'] in ('latched', 'no_credential', 'no_base_url', 'no_engine', 'not_configured')
                    for entry in entries))


def credential_blocked(entries: list[dict]) -> bool:
    """True when no provider can be used and the only reasons are configuration and credentials, at least one of them
    a missing or rejected credential: a run then ends blocked for the credential, so the owner sees it. A provider
    that is merely out of credit or not answering never makes a run end this way: the work waits for it."""
    refused = ('no_credential', 'credential_rejected')
    return (any(entry['status'] in refused for entry in entries)
            and all(entry['status'] in refused + ('no_base_url', 'no_engine', 'not_configured') for entry in entries))


def pick(cfg: dict, stored: dict, now: float, run_id=None, exclude=()):
    """The provider that serves a run that is about to start: the first of the chain, in order, whose status is
    usable and which is not in `exclude`; an expired latch counts only while its probe slot is free or belongs to
    `run_id`. None when there is none. A chain of one `default` always serves (the original behaviour: the launcher
    judges the provider), unless excluded."""
    if not C.explicit(cfg):
        entry = states(cfg, stored, now)[0]
        return None if entry['name'] in exclude or entry['status'] == 'no_engine' else entry
    for entry in states(cfg, stored, now):
        if entry['name'] in exclude:
            continue
        if entry['status'] in ('ok', 'unknown'):
            return entry
        if entry['status'] == 'probe' and (entry['latch'].get('probe') in (None, run_id)):
            return entry
    return None


def launchable(cfg: dict, stored: dict, now: float):
    """The provider an interactive session uses when none is named: the first that is configured, has its credential
    and is not waiting out a latch (its health is the launcher's own business). The Claude CLI is what a session opens,
    so a provider of another engine (it serves queued runs only) is passed over."""
    for entry in states(cfg, stored, now):
        if entry['status'] in ('ok', 'unknown', 'probe', 'down') and C.engine_of(entry['provider']) == C.DEFAULT_ENGINE:
            return entry
    return None


def describe(entry: dict, stamp) -> str:
    """The one-phrase state of a provider, as `status` says it."""
    status = entry['status']
    if status == 'ok' or status == 'unknown':
        return 'ok' if status == 'ok' else 'ok (not probed yet)'
    if status == 'not_configured':
        return 'not configured'
    if status == 'no_engine':
        return 'no engine (skipped)'
    if status == 'no_credential':
        return 'no credential (skipped)'
    if status == 'no_base_url':
        return 'no base URL (skipped)'
    if status == 'credential_rejected':
        return 'credential rejected'
    if status == 'down':
        return 'not answering'
    latch = entry['latch'] or {}
    why = 'out of credit' if latch.get('reason') == 'credit_refused' else 'not answering'
    when = f'{why} since {stamp(latch.get("since"))}, retry {stamp(latch.get("until"))}'
    return when if status == 'latched' else when + ' (a probe may run)'


def summary_ok(cfg: dict, oks: dict, previous):
    """The one health value for the chain: True when some provider that can be used answers, False when some was
    probed and none answers, else `previous`."""
    seen = [oks[entry['name']] for entry in states(cfg, {'provider_oks': oks}, 0)
            if entry['status'] not in ('not_configured', 'no_credential', 'no_base_url', 'no_engine')
            and isinstance(oks.get(entry['name']), bool)]
    if any(seen):
        return True
    return False if seen else previous


def dispatch_pick(cfg: dict, stored: dict, rows: list[dict], row: dict, now: float, in_fallback: bool, latest):
    """The provider entry a pending run may start on, or None, for the dispatcher. In order, the first provider that
    is ready (it answers and no latch holds it) when the machine is in fallback or the run is immediate, or whose
    expired latch lets this run go as its probe (the oldest pending run, one at a time per provider; `latest()` reads
    the state again because a run started in this pass may already have taken the probe). A provider waiting out a
    latch, down or not yet probed is passed over; when no provider can be used only because credentials are missing,
    the run starts all the same and ends blocked for the credential (R3), so the owner sees it. A provider that
    rejected this run's credential is passed over while that rejection stands."""
    entries = mark_rejected(states(cfg, stored, now), still_rejected(row.get('rejected_by')))
    for entry in entries:
        status = entry['status']
        if status == 'probe':
            if not ((in_fallback and entry['ok'] is True) or row.get('immediate')):
                continue
            fresh = next((e for e in states(cfg, latest(), now) if e['name'] == entry['name']), None)
            if fresh is None or fresh['status'] != 'probe' or not _probe_allows(fresh['latch'], rows, row, entry['name']):
                continue
            return entry
        if status == 'ok' and (in_fallback or row.get('immediate')):
            return entry
    if credential_blocked(entries) and (in_fallback or row.get('immediate')):
        return {'name': None, 'status': 'no_credential', 'provider': None}
    return None


def _probe_allows(latch, rows, row, name) -> bool:
    """Under an expired latch exactly one pending run may start: the one already released while it is still active,
    else the oldest pending run that may start on `name` (`rows` is in queue order)."""
    released = (latch or {}).get('probe')
    if not released:
        return row['id'] == next((other['id'] for other in rows if other.get('status') == 'pending'
                                  and name not in still_rejected(other.get('rejected_by'))), None)
    if released == row['id']:
        return True
    return not any(other['id'] == released and other.get('status') in ('pending', 'running', 'settling')
                   for other in rows)
