"""Adapters of optional scripts: each one degrades when its script is absent."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time

from . import projects, settings, util


USAGE_CACHE_S = 120          # account_has_usage() asks the network at most this often
_ACCOUNT_SWITCH = []


def account_switch_module():
    """The optional account-switch script loaded as a module (its helpers `load`, `STATE`, `cli_org`, `usage`,
    `usage_limit`); $SUPERVISOR_ACCOUNT_SWITCH overrides the path (tests). Raises when it is absent."""
    path = os.path.expanduser(os.environ.get('SUPERVISOR_ACCOUNT_SWITCH', '~/.claude/scripts/account-switch'))
    if not _ACCOUNT_SWITCH or _ACCOUNT_SWITCH[0] != path:
        loader = importlib.machinery.SourceFileLoader('account_switch_for_supervisor', path)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        _ACCOUNT_SWITCH[:] = [path, module]
    return _ACCOUNT_SWITCH[1]


def switch_cuts():
    """{session id: cut} of the work sessions that were stopped at an account switch and are sent no notice
    (account-switch, `found_late`). Empty without account-switch or on any error."""
    try:
        module = account_switch_module()
        event = module.load(module.EVENT, None) or {}
        return {row['sessionId']: {'reason': 'switch', 'since': event['at'], 'text': ''} for row in module.found_late(event)}
    except Exception:
        return {}


def account_has_usage():
    """True when the app's account has no exhausted window now, False when it has a limit, None when that cannot be
    told (the CLI is logged into another organization than the app, no answer, any error). The answer is cached
    USAGE_CACHE_S in <home>/usage-cache.json, so the wait loop and the hook never reach the network more than once per
    2 min. $SUPERVISOR_USAGE=yes|no|unknown overrides it (tests)."""
    forced = os.environ.get('SUPERVISOR_USAGE', '').strip().lower()
    if forced:
        return {'yes': True, 'no': False}.get(forced)
    path = os.path.join(util.home(), 'usage-cache.json')
    try:
        with open(path) as fh:
            cached = json.load(fh)
        if isinstance(cached, dict) and 0 <= time.time() - (util.num(cached.get('time')) or 0) < USAGE_CACHE_S:
            return cached.get('has_usage') if isinstance(cached.get('has_usage'), bool) else None
    except (OSError, ValueError):
        pass
    value = None
    try:
        acct = account_switch_module()
        org = (acct.load(acct.STATE, {}) or {}).get('org')
        if org and acct.cli_org() == org:
            data = acct.usage()
            if isinstance(data, dict):
                value = acct.usage_limit(data) is None
    except Exception:
        value = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + f'.{os.getpid()}.tmp'
        with open(tmp, 'w') as fh:
            json.dump({'time': time.time(), 'has_usage': value}, fh)
        os.replace(tmp, path)
    except OSError:
        pass
    return value


_PAUSE = []  # the project-pause module, loaded once


def pause_module():
    """The optional project-pause script as a module, or None when it is absent or does not load."""
    try:
        if not _PAUSE:
            bin_path = os.path.expanduser(os.environ.get('PROJECT_PAUSE_BIN', '~/.claude/scripts/project-pause'))
            loader = importlib.machinery.SourceFileLoader('project_pause_for_lock', bin_path)
            spec = importlib.util.spec_from_loader(loader.name, loader)
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
            _PAUSE.append(module)
        return _PAUSE[0]
    except Exception:
        return None


def pause_of(path):
    """The pause marker of the project `path` belongs to, from the optional project-pause script, or None (also when
    the script is absent). A paused project keeps every session still until the developer resumes it. Never raises."""
    if not path:
        return None
    try:
        return pause_module().paused_marker(path)
    except Exception:
        return None


def fallback_installed():
    """Whether the optional fallback integration is installed, without importing or executing it."""
    default = os.path.join(os.path.expanduser('~/.claude'), 'scripts', 'fallback-mode')
    path = os.path.expanduser(os.environ.get('SUPERVISOR_FALLBACK_MODE', default))
    return os.path.isfile(path)


def fallback_state(now=None):
    """Fresh fallback state, or None when the optional script is absent. Unusable state reads as anthropic.

    Unlike fallback_of(), this also returns the anthropic state: the watcher needs it to close an episode it announced.
    """
    if not fallback_installed():
        return None
    now = time.time() if now is None else now
    root = os.path.expanduser(os.environ.get('FALLBACK_MODE_HOME') or '~/.claude/state/fallback-mode')
    try:
        with open(os.path.join(root, 'state.json')) as fh:
            state = json.load(fh)
        if not isinstance(state, dict):
            raise ValueError('state is not an object')
    except (OSError, ValueError):
        return {'mode': 'anthropic', 'episode': 0, 'unusable': 'corrupt'}
    written = state.get('written_at')
    max_age = settings._load_config('fallback-mode', {'state_max_age_s': 600})['state_max_age_s'] or 600
    if not isinstance(written, (int, float)) or isinstance(written, bool) or abs(now - written) > max_age:
        return dict(state, mode='anthropic', unusable='stale')
    if state.get('mode') not in ('anthropic', 'fallback'):
        return dict(state, mode='anthropic', unusable='corrupt')
    return dict(state, unusable=None)


def plan_project(path):
    """Whether `path` (a checkout, a worktree or any directory of a repository) belongs to a project that stays on the
    plan during an episode (via `plan_projects` or an approved `stay_on_plan` project override). Any doubt answers
    False."""
    if not path:
        return False
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from fallback_mode import plan
        return plan.plan_project(path)
    except Exception:
        return False


def gate_would_hold(sessions, episode, line, since=None):
    """Whether `fallback-gate` would hold the watcher signal `line` as a prompt of one of `sessions` (CLI session ids)
    during `episode` (the one that started at `since`, when the state says so): it admits each signal once per session
    and episode, and only in the episode it names. A watcher that printed such a line would end and leave its
    supervisor without one. Any doubt answers False."""
    if not sessions:
        return False
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from fallback_mode import signals
        return signals.would_be_held(sessions, episode, line, since)
    except Exception:
        return False


def gate_admitted(sessions, episode, marker, since=None):
    """Whether `fallback-gate` already admitted `marker` for one of `sessions` (CLI session ids) in `episode`, the one
    that started at `since` when the caller knows it. Any doubt answers False."""
    if not sessions:
        return False
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from fallback_mode import signals
        return any(signals.admitted(session, episode, marker, since) for session in sessions)
    except Exception:
        return False


def deploy_patterns():
    """What the toolkit already knows as the command of a deploy: `deploy_patterns` of the piece `fallback-mode`, with what
    this machine adds to it. Any doubt answers nothing."""
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from fallback_mode import config
        return [p for p in config.load()['deploy_patterns'] if compiles(p)]
    except Exception:
        return []


def compiles(pattern):
    try:
        return bool(re.compile(pattern))
    except (re.error, TypeError):
        return False


def plan_projects_listed():
    """Whether any project stays on the plan during an episode (machine list or approved project override)."""
    try:
        lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        if lib not in sys.path:
            sys.path.insert(0, lib)
        from fallback_mode import plan
        return plan.any_plan_project()
    except Exception:
        return False


def fallback_of(now=None, project=None):
    """The active machine-wide fallback state, or None. A force scoped to one session never affects supervision.
    With `project` (a checkout or any directory of the repository): None too when that project stays on the plan."""
    state = _episode(now)
    if state is not None and project and plan_project(project):
        return None
    return state


def _episode(now=None):
    state = fallback_state(now)
    if not state:
        return None
    if state.get('mode') == 'fallback':
        return state
    now = time.time() if now is None else now
    forced = state.get('forced')
    if isinstance(forced, dict) and not forced.get('session') \
            and isinstance(forced.get('until'), (int, float)) and not isinstance(forced.get('until'), bool) \
            and forced['until'] > now:
        return state
    return None


STANDBY_REFUSED = 11   # exit code of a claim refused because this machine's role is standby


def machine_standby():
    """True when this machine's role is standby (config piece machine-role, helper lib/machine_role.py). Any error,
    or a copy of the package without the helper, reads as active."""
    try:
        import machine_role
        return machine_role.is_standby()
    except Exception:
        return False


def standby_refusal(what):
    """None while the machine is active; on standby, prints why `what` is refused and returns the exit code."""
    if not machine_standby():
        return None
    import machine_role
    print(f'STANDBY {what}: {machine_role.MESSAGE}', file=sys.stderr)
    return STANDBY_REFUSED


def heavy_job_busy(project):
    """True when a heavy-job slot marked OCUPADO mentions the project or one of its worktree folders."""
    cmd = os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip():
        return False
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)] + ['status']
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    names = projects.project_names(project)
    return any('OCUPADO' in line and any(n in line for n in names) for line in out.splitlines())


HANDOFF_GUARD_TIMEOUT_S = 10
_HANDOFF_HITS = {}


def handoff_fragment(text):
    """The fragment `handoff-guard match` quotes when `text` hands work back to the developer, else None (also when the
    guard is missing, slow or failing). Cached by text: the guard is a process and the wait polls every few seconds."""
    if text in _HANDOFF_HITS:
        return _HANDOFF_HITS[text]
    path = os.path.expanduser(os.environ.get('SUPERVISOR_HANDOFF_GUARD', '~/.claude/scripts/handoff-guard'))
    hit = None
    if os.path.isfile(path):
        try:
            res = subprocess.run([path, 'match'], input=text, capture_output=True, text=True, timeout=HANDOFF_GUARD_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            return None  # slow or failing on a loaded machine: not remembered, the next poll asks again
        if res.returncode == 0:
            line = next((ln for ln in res.stdout.splitlines() if ln.strip()), '')
            hit = ' '.join(line.partition('\t')[2].split())[:60] or 'handoff'
        elif res.returncode != 1:
            return None  # exit 1 is "no hand-back"; anything else is an error, not an answer
    _HANDOFF_HITS[text] = hit
    return hit


# ---------------------------------------------------------------- cloud sessions
# The app's census only sees local sessions. The cloud sessions of the project's repository come from the optional
# cloud provider; without it every cloud action says the provider is unavailable and the rest works.
CLOUD_TESTS_BIN = '~/.claude/scripts/cloud-tests'
_CLOUD_TESTS = []


def cloud_tests_module():
    """The optional cloud provider (the cloud-tests script) loaded as a module, once per path and process, or None
    when it is absent or does not load. Callers use only `github_slug`, `sid_key`, `iso_epoch`,
    `active_cloud_sessions`, `api_call`, `send_followup` and `STATE_DIR`; $SUPERVISOR_CLOUD_TESTS overrides the path."""
    path = os.path.expanduser(os.environ.get('SUPERVISOR_CLOUD_TESTS', CLOUD_TESTS_BIN))
    if not _CLOUD_TESTS or _CLOUD_TESTS[0] != path:
        module = None
        if os.path.isfile(path):
            try:
                loader = importlib.machinery.SourceFileLoader('cloud_tests_for_supervisor_lock', path)
                spec = importlib.util.spec_from_loader(loader.name, loader)
                module = importlib.util.module_from_spec(spec)
                loader.exec_module(module)
            except Exception:
                module = None
        _CLOUD_TESTS[:] = [path, module]
    return _CLOUD_TESTS[1]


SHARE_S = 0         # above zero in a process that waits: how old a queue state read by another watcher it takes as its own


def heavy_job_state():
    """`heavy-job status --json`, or None. It costs more than a second of CPU: the watchers, that ask once a minute each,
    share one answer (SHARE_S); everything else always asks."""
    cmd = os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip():
        return None
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)] + ['status', '--json']
    path, asked = os.path.join(util.home(), 'cache', 'heavy-state.json'), time.time()
    if SHARE_S:
        kept = util.read_json(path, None)
        if isinstance(kept, dict) and kept.get('argv') == argv and 0 <= asked - (util.num(kept.get('at')) or 0) < SHARE_S:
            return kept.get('state')
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout
        state = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if SHARE_S:
        try:
            util.write_json_atomic(path, {'at': asked, 'argv': argv, 'state': state})
        except OSError:
            pass
    return state


# ---------------------------------------------------------------- watchdog

def _notices():
    lib = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import notice_client
    return notice_client


def notify(title, text, key, **fields):
    """A desktop notice of the matter `key`, or $SUPERVISOR_NOTIFY in its place (empty: none); True when delivered."""
    return _notices().post(key, title, text, instead='SUPERVISOR_NOTIFY', app='Claude', **fields)


def notice_over(*keys):
    """What those notices said no longer holds. True when there is nothing of them left to take away."""
    return os.environ.get('SUPERVISOR_NOTIFY') is not None or _notices().resolve(*keys)


def notices_grouped():
    """Whether each matter can be told on its own, because the screen groups them."""
    return _notices().grouped('SUPERVISOR_NOTIFY')


def run_nudge():
    """Run the optional `session-nudge stuck --send`; returns (exit code, lines to print, CLI session ids it woke).

    A woken id is a `SENT` line of a wake-up kind (an `OPEN_DIALOG` is queued, not woken) of a run that exited 0.
    A `HELD` line (delivered but never shown in the recipient's transcript) is printed like a SENT one but never counts
    as woken. Without the command it prints NUDGE-FAILED and the watchdog goes on."""
    cmd = os.environ.get('SUPERVISOR_NUDGE', '~/.claude/scripts/session-nudge')
    if not cmd.strip():
        return 0, [], set()
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)] + ['stuck', '--send', '--min-minutes', '15', '--max', '6']
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as err:
        return 1, [f'NUDGE-FAILED {err}'], set()
    lines, woken = [], set()
    for line in done.stdout.splitlines():
        word = line.split(None, 1)[0] if line.strip() else ''
        if line.startswith('HELD fallback '):
            continue   # held by an episode: the watchdog says nothing about a session the episode keeps quiet
        if word in ('SENT', 'HELD'):
            lines.append('NUDGE ' + line)
            if word == 'SENT' and done.returncode == 0 and 'OPEN_DIALOG' not in line:
                woken.update(line.split()[1:])  # the CLI id sits after the kind: `SENT  QUESTION <cli> pid=…`
    if done.returncode:
        lines.append(f'NUDGE-FAILED exit {done.returncode} {done.stderr.strip()[:200]}')
    return done.returncode, lines, woken


def ask_queue_module():
    path = os.path.expanduser(os.environ.get('ASK_QUEUE_BIN', '~/.claude/scripts/ask-queue'))
    loader = importlib.machinery.SourceFileLoader('ask_queue', path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('ask_queue', loader))
    loader.exec_module(module)
    return module
