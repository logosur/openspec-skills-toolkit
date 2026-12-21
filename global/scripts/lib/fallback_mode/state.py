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

# The per-provider maps of a chain of providers: written only while they hold something, so that a single provider's
# state file is exactly what it always was.
CHAIN_FIELDS = ('provider_oks', 'provider_latches', 'provider_streaks', 'engine_versions')
STATE_FIELDS = ('mode', 'episode', 'since', 'reason', 'entered_key', 'reading_at', 'reading_source', 'reading_summary',
                'usage', 'extra', 'trusted', 'problem',
                'provider_ok', 'provider_notified_episode', 'provider_latch', 'run_fail_streak', 'forced',
                'provider_oks', 'provider_latches', 'provider_streaks', 'engine_versions', 'written_at')
LATCH_REASONS = ('credit_refused', 'failed_runs')   # why no reserve run starts: the provider refused for credit, or
# its runs kept failing and it has no health URL to ask
DEFAULT_PROVIDER = 'default'   # the provider whose latch, failure streak and health live in the original fields


def state_file() -> str:
    return os.path.join(paths.state_dir(), 'state.json')


def flag_file() -> str:
    return os.path.join(paths.state_dir(), 'active')


def flips_log() -> str:
    return os.path.join(paths.state_dir(), 'flips.log')


def episode_seq_file() -> str:
    """The counter of the episode numbers handed out. It is a file of its own so that it outlives `state.json`: a
    state that went missing, corrupt or stale must not hand an old number out again, because the per-session marks of
    an episode (`sessions/*.json`) would read a repeated number as one whose signals were already admitted."""
    return os.path.join(paths.state_dir(), 'episode-seq.json')


def episode_floor() -> int:
    """The highest episode number ever handed out, or 0 when no episode was recorded (or the counter is unreadable)."""
    try:
        with open(episode_seq_file()) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return 0
    value = data.get('episode') if isinstance(data, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def note_episode(episode: int, now: float) -> None:
    """Record that `episode` was handed out, never higher than one already recorded; never fatal: a count that cannot
    be written only risks a repeated number, and the episode's `since` still tells the two apart."""
    episode = max(int(episode), episode_floor())
    try:
        os.makedirs(paths.state_dir(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=paths.state_dir(), prefix='episode.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w') as fh:
                json.dump({'episode': episode, 'at': now}, fh, sort_keys=True)
                fh.write('\n')
            os.replace(tmp, episode_seq_file())
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError:
        pass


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


def _valid_latch(value):
    return value if isinstance(value, dict) and value.get('reason') in LATCH_REASONS else None


def latch(state: dict):
    """The unavailable latch of the reserve provider called `default` (the only provider of a config without
    `providers`): `{'reason', 'since', 'until'[, 'probe']}` or None. `until` is when a probe may be released; `probe`
    is the pending run released as that probe, while it is active."""
    return _valid_latch(state.get('provider_latch'))


def latch_of(state: dict, name: str = DEFAULT_PROVIDER):
    """The latch of the provider `name`: the original field for `default`, the `provider_latches` entry for the rest."""
    if name == DEFAULT_PROVIDER:
        return latch(state)
    latches = state.get('provider_latches')
    return _valid_latch(latches.get(name)) if isinstance(latches, dict) else None


def latches(state: dict) -> dict:
    """Every latch set, by provider name (the original field is `default`'s)."""
    out = {}
    stored = state.get('provider_latches')
    if isinstance(stored, dict):
        out.update({name: value for name, value in stored.items()
                    if isinstance(name, str) and _valid_latch(value)})
    if latch(state):
        out[DEFAULT_PROVIDER] = state['provider_latch']
    return out


def set_latch(state: dict, name: str, value) -> None:
    """Set (a dict) or clear (None) the latch of `name` in a state about to be written."""
    if name == DEFAULT_PROVIDER:
        state['provider_latch'] = value
        return
    stored = dict(state.get('provider_latches') or {})
    if value is None:
        stored.pop(name, None)
    else:
        stored[name] = value
    state['provider_latches'] = stored or None


def clear_latches(state: dict) -> None:
    state['provider_latch'] = None
    state['provider_latches'] = None


def streak_of(state: dict, name: str = DEFAULT_PROVIDER) -> int:
    """Consecutive runs of `name` that ended with a provider error and no result line."""
    if name == DEFAULT_PROVIDER:
        value = state.get('run_fail_streak')
    else:
        stored = state.get('provider_streaks')
        value = stored.get(name) if isinstance(stored, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def set_streak(state: dict, name: str, count: int) -> None:
    if name == DEFAULT_PROVIDER:
        state['run_fail_streak'] = count
        return
    stored = dict(state.get('provider_streaks') or {})
    if count:
        stored[name] = count
    else:
        stored.pop(name, None)
    state['provider_streaks'] = stored or None


def clear_streaks(state: dict) -> None:
    state['run_fail_streak'] = 0
    state['provider_streaks'] = None


def ok_of(state: dict, name: str = DEFAULT_PROVIDER):
    """What the last probe said of `name`: True, False, or None when it was never probed. The summary field
    `provider_ok` stands for `default` when no per-provider entry exists (a state written before the chain)."""
    stored = state.get('provider_oks')
    if isinstance(stored, dict) and isinstance(stored.get(name), bool):
        return stored[name]
    return state.get('provider_ok') if name == DEFAULT_PROVIDER and isinstance(state.get('provider_ok'), bool) else None


def phase_of(value, now: float) -> str | None:
    """'waiting' while a latch lasts, 'probe' once it has expired, None without a latch."""
    if value is None:
        return None
    until = value.get('until')
    return 'waiting' if isinstance(until, (int, float)) and not isinstance(until, bool) and until > now else 'probe'


def latch_phase(state: dict, now: float, name: str = DEFAULT_PROVIDER) -> str | None:
    """'waiting' while the latch lasts, 'probe' once it has expired (one pending run may then be released), and None
    when the provider is not latched."""
    return phase_of(latch_of(state, name), now)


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
    data = {k: state.get(k) for k in STATE_FIELDS if k != 'written_at' and (k not in CHAIN_FIELDS or state.get(k))}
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
    """Where the module keeps the rejections of the reserve credentials, apart from the state the tick rewrites: each
    lasts until a run of its provider signs in, whatever the mode and the age of the state."""
    return os.path.join(paths.state_dir(), 'credential.json')


def credential_rejected(names=None):
    """`{'run', 'since', 'notified_episode'[, 'provider', 'more']}` while a reserve provider has rejected the
    credential of the last run that reached it, else None. The top fields are one rejection; `more` lists those of
    the other providers of a chain (`rejections` reads them all). With `names` (the providers of an explicit chain),
    a rejection of a provider that is not among them is left out: no run of it will ever sign in to clear it, so it
    must not stand for ever. A rejection with no provider name stays."""
    try:
        with open(credential_file()) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not (isinstance(data, dict) and isinstance(data.get('run'), str)):
        return None
    if names is None:
        return data
    rows = [row for row in rejections(data) if not row.get('provider') or row['provider'] in names]
    if not rows:
        return None
    kept = dict(rows[0], notified_episode=data.get('notified_episode'))
    if rows[1:]:
        kept['more'] = rows[1:]
    return kept


def rejections(data) -> list[dict]:
    """Every rejection `credential_rejected` returned, one per provider, the oldest first."""
    if not data:
        return []
    more = data.get('more') if isinstance(data.get('more'), list) else []
    top = {key: data[key] for key in ('run', 'since', 'last_at', 'provider') if key in data}
    return [top] + [row for row in more if isinstance(row, dict) and isinstance(row.get('run'), str)]


def _write_rejections(rows: list[dict], episode) -> None:
    data = dict(rows[0], notified_episode=episode)
    if rows[1:]:
        data['more'] = rows[1:]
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


def mark_credential(run_id: str, now: float, episode, provider=None, names=None) -> bool:
    """Record that the credential of run `run_id` was rejected. The first rejection of a provider keeps its time.
    Returns whether the owner is to be told: once per episode while any rejection lasts. `provider` names the chain
    entry that rejected it; without one (no chain) there is a single record. `names` (the providers of an explicit
    chain) drops the rejections of a provider that left it, and they do not count for the notice either."""
    with locked():
        stored = credential_rejected(names)
        rows = [row for row in rejections(stored) if provider and row.get('provider')]
        index = next((i for i, row in enumerate(rows) if row['provider'] == provider), None)
        previous = rows[index] if index is not None else {}
        if not provider:
            previous = next((row for row in rejections(stored) if not row.get('provider')), {})
        record = {'run': run_id, 'since': previous.get('since', now), 'last_at': now}
        if provider:
            record['provider'] = provider
        if index is None:
            rows.append(record)
        else:
            rows[index] = record
        notify = (stored or {}).get('notified_episode') != episode
        _write_rejections(rows, episode)
    return notify


def clear_credential(provider=None) -> bool:
    """A run signed in: the rejection is over. Returns whether one was recorded. With `provider`, the rejections
    recorded for the other entries of the chain stay."""
    with locked():
        stored = credential_rejected()
        rows = rejections(stored)
        kept = [row for row in rows if provider and row.get('provider') not in (None, provider)]
        if rows and len(kept) == len(rows):
            return False
        if kept:
            _write_rejections(kept, stored.get('notified_episode'))
            return True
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
