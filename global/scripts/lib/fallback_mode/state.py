"""The state file every hook reads without network (design D4): one JSON file written atomically by `tick`, and the
flag file `active` that exists exactly while the mode is `fallback` or forced (design D12: the hook's shell fast path
tests only that file). A state that is missing, corrupt or older than `state_max_age_s` reads as `anthropic`: hooks fail
open, and `status` and `doctor` say why."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager

from . import paths

STATE_FIELDS = ('mode', 'episode', 'since', 'reason', 'entered_key', 'reading_at', 'reading_source', 'reading_summary',
                'usage', 'extra', 'trusted', 'problem',
                'provider_ok', 'provider_notified_episode', 'provider_latch', 'run_fail_streak', 'forced',
                'written_at')
LATCH_REASONS = ('credit_refused', 'failed_runs')   # why no reserve run starts: the provider refused for credit, or
# its runs kept failing and it has no health URL to ask


def state_file() -> str:
    return os.path.join(paths.state_dir(), 'state.json')


def flag_file() -> str:
    return os.path.join(paths.state_dir(), 'active')


def flips_log() -> str:
    return os.path.join(paths.state_dir(), 'flips.log')


def read_raw():
    """(state dict, None) or (None, 'missing'|'corrupt')."""
    try:
        with open(state_file()) as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None, 'missing'
    except (OSError, ValueError):
        return None, 'corrupt'
    return (data, None) if isinstance(data, dict) else (None, 'corrupt')


@contextmanager
def locked():
    """Serialize a complete state read-modify-write cycle, including its active-flag update."""
    path = paths.state_dir() + '.lock'   # beside the state directory: readers do not see an extra state file
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd) as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _view(raw, problem, now: float, max_age_s: float) -> dict:
    if raw is None:
        return {'mode': 'anthropic', 'episode': 0, 'unusable': problem, 'age': None}
    written = raw.get('written_at')
    age = now - written if isinstance(written, (int, float)) and not isinstance(written, bool) else None
    if age is None or age > max_age_s or age < -max_age_s:
        return dict(raw, mode='anthropic', unusable='stale', age=age, stored_mode=raw.get('mode'))
    if raw.get('mode') not in ('anthropic', 'fallback'):
        return dict(raw, mode='anthropic', unusable='corrupt', age=age)
    return dict(raw, unusable=None, age=age)


def read(now: float, max_age_s: float) -> dict:
    """The state as a reader must treat it. Always has `mode`; `unusable` names why the stored state is not used
    ('missing', 'corrupt' or 'stale') and `age` is seconds since it was written (None when unknown)."""
    raw, problem = read_raw()
    return _view(raw, problem, now, max_age_s)


def usable(raw, now: float, max_age_s: float) -> bool:
    """Whether one already-read raw snapshot is fresh and valid enough for a writer to build on."""
    return raw is not None and _view(raw, None, now, max_age_s)['unusable'] is None


def fresh_raw(now: float, max_age_s: float):
    """Stored state a writer may build on; stale, missing and corrupt state are all absent.

    Writers must never give an old episode a fresh written_at timestamp. Readers still use read() to report why the
    stored state is unusable; this helper reads and judges one snapshot, so a concurrent write cannot mix two states.
    """
    raw, problem = read_raw()
    if raw is None or _view(raw, problem, now, max_age_s)['unusable']:
        return None
    return raw


def latch(state: dict):
    """The unavailable latch of the reserve provider: `{'reason', 'since', 'until'[, 'probe']}` or None. `until` is
    when a probe may be released; `probe` is the pending run released as that probe, while it is active."""
    value = state.get('provider_latch')
    return value if isinstance(value, dict) and value.get('reason') in LATCH_REASONS else None


def latch_phase(state: dict, now: float) -> str | None:
    """'waiting' while the latch lasts, 'probe' once it has expired (one pending run may then be released), and None
    when the provider is not latched."""
    value = latch(state)
    if value is None:
        return None
    until = value.get('until')
    return 'waiting' if isinstance(until, (int, float)) and not isinstance(until, bool) and until > now else 'probe'


def forced_in_force(state: dict, now: float) -> bool:
    """True while a forced fallback has not expired, whatever its scope."""
    forced = state.get('forced')
    return isinstance(forced, dict) and isinstance(forced.get('until'), (int, float)) and forced['until'] > now


def forced_active(state: dict, now: float, session=None) -> bool:
    """True while a forced fallback is in force; with a session id it counts only for that session (a forced mode
    scoped to a session never applies to another)."""
    if not forced_in_force(state, now):
        return False
    scope = state['forced'].get('session')
    return not scope or (session is not None and scope == session)


def in_fallback(state: dict, now: float, session=None) -> bool:
    """Is `session` (or the machine, when None) in fallback mode according to `state`?"""
    return state.get('mode') == 'fallback' or forced_active(state, now, session)


def write(state: dict, now: float) -> None:
    """Atomic write of the stored fields; `written_at` is set here. Raises OSError when the directory is unwritable."""
    os.makedirs(paths.state_dir(), exist_ok=True)
    data = {k: state.get(k) for k in STATE_FIELDS if k != 'written_at'}
    data['written_at'] = now
    fd, tmp = tempfile.mkstemp(dir=paths.state_dir(), prefix='state.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, state_file())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sync_flag(state: dict, now: float) -> bool:
    """Create or remove `active` so it exists exactly while the mode is fallback or forced. Returns whether it exists."""
    want = state.get('mode') == 'fallback' or forced_in_force(state, now)
    path = flag_file()
    if want:
        os.makedirs(paths.state_dir(), exist_ok=True)
        with open(path, 'a'):
            pass
    else:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
    return want


def credential_file() -> str:
    """Where the module keeps the last refusal of the reserve credential, apart from the state the tick rewrites: it
    lasts until a run signs in, whatever the mode and the age of the state."""
    return os.path.join(paths.state_dir(), 'credential.json')


def credential_rejected():
    """`{'run', 'since', 'notified_episode'}` while the reserve provider has refused the credential of the last run
    that reached it, else None."""
    try:
        with open(credential_file()) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get('run'), str) else None


def mark_credential(run_id: str, now: float, episode) -> bool:
    """Record that run `run_id` ended for want of an accepted credential. The first refusal keeps its time. Returns
    whether the owner is to be told: once per episode while the refusal lasts."""
    with locked():
        previous = credential_rejected() or {}
        notify = previous.get('notified_episode') != episode
        data = {'run': run_id, 'since': previous.get('since', now), 'last_at': now,
                'notified_episode': episode if notify else previous.get('notified_episode')}
        os.makedirs(paths.state_dir(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=paths.state_dir(), prefix='credential.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w') as fh:
                json.dump(data, fh, sort_keys=True)
                fh.write('\n')
            os.replace(tmp, credential_file())
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return notify


def clear_credential() -> bool:
    """A run signed in: the refusal is over. Returns whether one was recorded."""
    with locked():
        try:
            os.unlink(credential_file())
            return True
        except FileNotFoundError:
            return False


def log_flip(now: float, kind: str, episode, text: str) -> None:
    """One line in flips.log; never fatal."""
    from datetime import datetime, timezone
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        os.makedirs(paths.state_dir(), exist_ok=True)
        with open(flips_log(), 'a') as fh:
            fh.write(f'{stamp} {kind} episode={episode} {text}'.rstrip() + '\n')
    except OSError:
        pass
