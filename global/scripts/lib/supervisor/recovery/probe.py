"""The probe of design D22 (R12): what has to be proven, with the machine, the CLI, the application and the hook in use,
before any supervisor may be stopped. `not_passed` is the gate; `observe` records one way of opening a turn, from the
decision the hook `recovery-hold` wrote and from the transcript; anything that cannot be told reads as not proven.

The hook appends a line for each prompt of a held session to `recovery/holds/<cli session>.log`:
`{"at": epoch, "line": 1-6 of D22 or the cause that let it pass, "passed": bool, "second": bool}`."""
import hashlib
import json
import os
import socket
import subprocess
import time

from . import hold
from .. import census, lock, transcripts, util

HOOK = 'recovery-hold'
# The hook and what it loads (D22): a change in any of them voids what was proven. Not the file of phrases.
PARTS = (f'hooks/{HOOK}', 'scripts/lib/recovery_hold_first.py', 'scripts/lib/recovery_hold_second.py',
         'scripts/lib/resume_cost.py', 'scripts/lib/toolkit_config.py')
BLOCKED_WAYS = {
    'command': 'leave a background command that ends, and let the session rest',
    'monitor': 'leave a monitor that speaks',
    'helper': 'leave a helper that delivers',
    'hook': 'a hook with `asyncRewake` that wakes it',
    'waiting-notice': 'cut the turn with a notice waiting',
    'event': 'an event of a pull request or of another session',
    'message': 'a message of another session, without a decision of the gate',
    'remote-control': 'a turn opened by remote control with a notice waiting',
    'reopen': 'close and open the application with a notice waiting',
    'gone-process': 'a notice to a session whose process is gone',
    'cli-in-session': 'a program that resumes it from the CLI, started inside another session',
    'cli-timer': 'the same program, started by a timer',
}
OWNER_WAYS = {'owner-word': 'type a word', 'owner-command': 'type a /command', 'owner-paste': 'paste a text',
              'owner-image': 'send an image alone'}
WAKE_WAYS = ('wakeup-words', 'wakeup-command', 'cron-words', 'cron-command')
WAYS = tuple(BLOCKED_WAYS) + tuple(OWNER_WAYS)
BLOCKING_LINES = (1, 2, 3)
CHECK_MAX_S = 2 * 86400
AUTOMATIC = ('task_notification', 'peer', 'scheduled', 'host_synthetic', 'auto_continuation', 'system', 'sdk')


def claude_dir():
    return os.path.expanduser('~/.claude')


def path():
    return os.path.join(util.home(), 'recovery', 'probe.json')


def load():
    """The stored result; {} when there is none, None when it cannot be read."""
    try:
        with open(path(), encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get('results', {}), dict) else None


def save(data):
    os.makedirs(os.path.dirname(path()), exist_ok=True)
    util.write_json_atomic(path(), data)


# ------------------------------------------------------------------------------------------------------- what is in use

def app_version():
    try:
        out = subprocess.run(['dpkg-query', '-W', '-f=${Version}', 'claude-desktop'], capture_output=True, text=True,
                             timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None if out.returncode == 0 else None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def hook_digest():
    found = []
    try:
        for part in PARTS:
            with open(os.path.join(claude_dir(), part), 'rb') as fh:
                found.append(_sha(fh.read()))
    except OSError:
        return None
    return _sha(''.join(found).encode('ascii'))


def _settings(folder, name):
    found = util.read_json(os.path.join(folder, name), {})
    return found if isinstance(found, dict) else {}


def hooks_off(project=None):
    places = [(claude_dir(), 'settings.json')]
    if project:
        places += [(os.path.join(project, '.claude'), name) for name in ('settings.json', 'settings.local.json')]
    return any(_settings(*place).get('disableAllHooks') for place in places)


def entry_digest():
    """The entry of `UserPromptSubmit` that runs the hook, as a digest; None without one."""
    events = _settings(claude_dir(), 'settings.json').get('hooks')
    for group in (events or {}).get('UserPromptSubmit') or []:
        for one in (group or {}).get('hooks') or []:
            if HOOK in str((one or {}).get('command') or ''):
                return _sha(json.dumps(one, sort_keys=True).encode('utf-8'))
    return None


def in_use():
    return {'machine': socket.gethostname(), 'app': app_version(), 'hook': hook_digest(), 'entry': entry_digest()}


def cli_version(cli):
    """The version of the CLI that wrote the last records of the session `cli`, or None."""
    found = transcripts.session_files(cli, '')[0]
    if not found:
        return None
    try:
        with open(found, 'rb') as fh:
            fh.seek(max(0, os.path.getsize(found) - 262144))
            tail = fh.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        try:
            version = json.loads(line).get('version')
        except (ValueError, AttributeError):
            continue
        if version:
            return version
    return None


def supervisor_of(project):
    """What of the supervisor of `project` the gate needs: its CLI and version, when its process started, and the wakes
    it set for itself (None when that cannot be told)."""
    name = os.path.basename(str(project or '').rstrip('/'))
    for session, owner in (lock.read_locks() or {}).items():
        if project in (owner.get('checkout'), owner.get('project')) or name == owner.get('project'):
            live = next((one for one in census.read_json_files(os.path.join(census.cli_dir(), '*.json'))
                         if one.get('hostSessionId') == session and census.process_alive(one)), None) or {}
            cli = live.get('sessionId')
            started = live.get('startedAt')
            return {'app_session': session, 'cli': cli, 'cli_version': live.get('version') or cli_version(cli),
                    'started': started / 1000 if isinstance(started, (int, float)) else None,
                    'scheduled': hold.scheduled(cli)}
    return {}


def answers(cli):
    """The times of every answer of the model in the transcript of `cli`."""
    found = transcripts.session_files(cli, '')[0]
    times = []
    try:
        with open(found or os.devnull, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if '"assistant"' not in line:
                    continue
                record = json.loads(line)
                if record.get('type') == 'assistant':
                    times.append(util.parse_ts(record.get('timestamp')) or 0)
    except (OSError, ValueError, AttributeError):
        return None
    return times


# ------------------------------------------------------------------------------------------------------------- the gate

def missing(ways, way):
    """Why `way` is not proven in `ways`, or None: it takes one observation with the second part of the hook and one
    without it."""
    seen = (ways or {}).get(way) or {}
    gone = [word for key, word in (('with', 'with'), ('without', 'without')) if key not in seen]
    if not gone:
        return None
    return f'{way} ({" and ".join(gone)} the second part of the hook)'


def not_passed(project=None):
    """Why no supervisor of `project` may be stopped, or None when the probe of what is in use there has passed."""
    now = in_use()
    if not now['hook']:
        return f'the hook {HOOK} is not installed'
    if hooks_off(project):
        return 'hooks are turned off in the settings'
    if not now['entry']:
        return f'the settings have no entry that runs {HOOK}'
    session = supervisor_of(project)
    version = session.get('cli_version')
    if not version:
        return 'the version of the CLI of its supervisor is not known'
    data = load()
    if data is None:
        return 'the result of the probe cannot be read'
    if not data:
        return 'the probe has not been run on this machine'
    result = data['results'].get(version)
    if not result:
        return f'the probe has no result for the CLI {version}'
    for key, word in (('machine', 'machine'), ('app', 'version of the application'), ('hook', 'hook'),
                      ('entry', 'entry of the hook')):
        if not now[key] or result.get(key) != now[key]:
            return f'the probe was made with another {word}'
    installed = os.stat(os.path.join(claude_dir(), 'hooks', HOOK)).st_ctime
    if not session.get('started') or session['started'] < installed:
        return 'the process of its supervisor started before the hook was installed'
    if data.get('void'):
        return f'the result of the probe is void: {data["void"].get("why")}'
    if time.time() - (data.get('checked') or 0) > CHECK_MAX_S:
        return 'the records have not been checked against the list in the last two days'
    ways = result.get('ways') or {}
    gone = [missing(ways, way) for way in WAYS]
    if session.get('scheduled') != []:
        gone += [missing(ways, way) for way in WAKE_WAYS]
    gone = [one for one in gone if one]
    return f'not proven: {", ".join(gone)}' if gone else None


# ---------------------------------------------------------------------------------------------------------- observations

def _decisions(cli):
    """What the hook said of each prompt of the held session `cli`, the second part after the first."""
    found = []
    try:
        with open(hold.path(cli)[:-len('.json')] + '.log', encoding='utf-8') as fh:
            for line in fh:
                try:
                    one = json.loads(line)
                except ValueError:
                    continue
                if isinstance(one, dict) and isinstance(one.get('at'), (int, float)):
                    found.append(one)
    except OSError:
        pass
    return found


def observe(way, cli):
    """Record what the throwaway session `cli` just showed for `way`. Returns `PROVEN …` or `NOT PROVEN …`."""
    if way not in WAYS + WAKE_WAYS:
        return f'NOT PROVEN unknown way {way}'
    decisions = _decisions(cli)
    if not decisions:
        return f'NOT PROVEN {way}: the event did not come (the hook wrote no decision for that session)'
    last = decisions[-1]
    data = load() or {}
    if (data.get('void') or {}).get('by') == 'unasked':      # one escaped: every way has to be proven again
        data.pop('void')
        data['results'] = {}
    if last.get('at') <= data.get('last_observed', 0):
        return f'NOT PROVEN {way}: the last decision of that session is already counted; open the way again'
    version = cli_version(cli)
    times = answers(cli)
    if not version or times is None:
        return f'NOT PROVEN {way}: the transcript of that session cannot be read'
    answered = any(one > last.get('at') for one in times)
    if way in OWNER_WAYS:
        if not last.get('passed'):
            return f'NOT PROVEN {way}: it was blocked by line {last.get("line")}'
        if not answered:
            return f'NOT PROVEN {way}: it passed and was not answered'
    else:
        if last.get('passed'):
            return f'NOT PROVEN {way}: it passed the hold'
        if last.get('line') not in BLOCKING_LINES:
            return f'NOT PROVEN {way}: line {last.get("line")} is not one that blocks it'
        if answered:
            return f'NOT PROVEN {way}: the model answered'
    results = data.setdefault('results', {})
    result = results.get(version)
    now = in_use()
    if not result or any(result.get(key) != value for key, value in now.items()):
        result = results[version] = dict(now, ways={})
    result['at'] = time.time()
    result['ways'].setdefault(way, {})['with' if last.get('second') else 'without'] = last.get('line')
    data['last_observed'] = last['at']
    save(data)
    return f'PROVEN {way} by line {last.get("line")}, {"with" if last.get("second") else "without"} the second part'


def void(why, by=None):
    data = load() or {}
    data['void'] = {'why': why, 'at': time.time(), 'by': by}
    data.setdefault('results', {})
    save(data)


def _counts(turn):
    """Whether a turn of the records could have reached an open session by itself (the table of D22)."""
    if not turn.get('app_record') or not turn.get('answered_before') or turn.get('entrypoint') == 'sdk-cli':
        return False
    opened = turn.get('turnOrigin') or turn.get('origin')
    if not opened or opened == 'human':
        return False
    return opened in AUTOMATIC or bool(turn.get('turnOrigin'))


def check_records(turns, typed, of=None, at=None):
    """Pass lines 2 to 6 (`typed`, the text test of the hook) over the automatic turns of the records. One taken for typed
    voids the result, with its first words; otherwise the check is dated. One that escaped stays void."""
    data = load() or {}
    data.setdefault('results', {})
    for turn in turns:
        if _counts(turn) and typed(turn):
            data['void'] = {'why': f'an automatic turn would be taken for typed: «{(turn.get("text") or "")[:60]}»',
                            'at': time.time(), 'by': 'records'}
            break
    else:
        if (data.get('void') or {}).get('by') != 'unasked':
            data.pop('void', None)
        data['checked'], data['checked_of'] = at or time.time(), of     # from when it began to read
    save(data)


def set_hold(cli, without_second=False):
    """Hold the throwaway session `cli` for the probe: an old last answer, what it has scheduled so far."""
    values = {'probe': True, 'session': None, 'since': time.time(), 'answered': time.time() - 86400,
              'scheduled': hold.scheduled(cli) or [], 'process': None, 'notices': [], 'more': 0,
              'without_second': without_second}
    hold.change(cli, lambda _old: values)
    return f'HELD {cli} {"without" if without_second else "with"} the second part: open the way now'


def report():
    """`recover --probe`: what is in use, each way with its state and how to open it."""
    data = load() or {}
    print(' '.join(f'{key}={str(value)[:12]}' for key, value in in_use().items()))
    for version, result in sorted((data.get('results') or {}).items()):
        print(f'CLI {version}')
        for way in WAYS + WAKE_WAYS:
            gone = missing(result.get('ways'), way)
            how = BLOCKED_WAYS.get(way) or OWNER_WAYS.get(way) or 'a wake the session sets for itself, that form and tool'
            print(f'  NOT PROVEN {gone}: {how}' if gone else f'  PROVEN {way}')
    if not data.get('results'):
        for way, how in list(BLOCKED_WAYS.items()) + list(OWNER_WAYS.items()):
            print(f'  NOT PROVEN {way}: {how}')
    if data.get('void'):
        print(f'VOID {data["void"].get("why")}')
    try:
        with open(os.path.join(os.path.dirname(path()), 'unknown-forms.log'), encoding='utf-8') as fh:
            print('UNKNOWN FORMS that went in: ' + ', '.join(json.loads(line)['shape'] for line in fh))
    except (OSError, ValueError, KeyError):
        pass
    checked = data.get('checked')
    print('CHECKED ' + time.strftime('%F %R', time.localtime(checked)) if checked else
          'NOT CHECKED the records have not been checked against the list')
    print('For each way, in a throwaway session: supervisor-lock recover --probe --of <cli id> [--without-second], open '
          'the way, then the same with --way <way>')
