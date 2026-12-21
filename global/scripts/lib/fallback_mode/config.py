"""The `fallback-mode` config piece: generic defaults and shape checks (design D2-D11).

Top-level keys go through `toolkit_config.load_checked` (a value of the wrong shape keeps the default). That helper
checks only the top-level type, so the nested objects (`provider`, `runs`, `desktop`) are checked here entry by entry.
The defaults are generic and inert: `enabled` is false and the model is empty; machine values come from the override.

Projects kept away from fallback runs: a project declares it about itself in `.claude/toolkit-override/fallback-mode.json`
(`{"excluded": true}`, see `project-override`); the machine's `excluded_projects` (names or paths) remains for
repositories the owner cannot or must not write to.

Projects kept on the plan: a project declares `{"stay_on_plan": true}` in `.claude/toolkit-override/fallback-mode.json`
(a `grant` key: in force only while the machine's owner has approved that exact file, see `project-override`), or the
machine's `plan_projects` (names or paths of main checkouts) lists it. Either way it behaves as if no episode were
active, so it keeps being fixed and improved while the rest of the machine waits or runs on the reserve provider (see
`plan.py`).
"""
from __future__ import annotations

try:
    from toolkit_config import load_checked as _load_checked
except ImportError:  # no helper, or one older than load_checked: the code's defaults
    def _load_checked(piece, defaults):
        return dict(defaults)

import json
import os
import re
import shutil

from . import paths, plan
from . import redact as R

PIECE = 'fallback-mode'
DEFAULT_PROVIDER = 'default'   # the name of the provider a config without `providers` has: the `provider` object
PROVIDER_NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')   # kebab-case, short
PROVIDER_NAME_MAX = 32
ENGINES = ('claude', 'opencode')
DEFAULT_ENGINE = 'claude'
WIRES = ('openai-compatible',)
DEFAULT_WIRE = 'openai-compatible'
OPENCODE_BINARY = 'opencode'
OPENCODE_INSTALL_DIR = '~/.opencode/bin'   # where the client's own installer puts it

DEFAULTS = {
    'enabled': False,
    'threshold_pct': 90,   # the threshold of a counted window the map below does not name
    'threshold_pct_by_window': {'five_hour': 90, 'seven_day': 90},
    'exit_margin_pct': 10,
    'min_dwell_s': 600,
    'tick_interval_s': 120,
    'state_max_age_s': 600,
    'refusal_lookback_s': 6 * 3600,
    'refusal_grace_s': 300,
    'app_usage_history_path': '~/.config/Claude/plan-usage-history.json',   # '' disables the source
    'app_usage_max_age_s': 1200,   # the app writes a sample about every 900 s
    'windows': ['five_hour', 'seven_day'],
    # The reserve provider is any compatible endpoint, defined by the machine's override. The shipped defaults are
    # empty for the URL, the health URL and the service, so the module is inert as shipped. The credential is never
    # a value here: `auth.token_file` names a file the launcher reads when a run starts and `auth.token_env` the name
    # of the credential (an endpoint that needs none leaves both empty). With `token_env` set, the file may be a bare
    # one-line token or an env file whose `NAME=value` line for that name holds it (other lines are ignored and never
    # read for their values). The CLI receives it under `token_env` when that is ANTHROPIC_AUTH_TOKEN or
    # ANTHROPIC_API_KEY, and as ANTHROPIC_AUTH_TOKEN otherwise (`redact.cli_token_env`), so another tool's env file
    # works as it is. `auth.base_url_env` (optional) names a variable of that same file that holds the base URL: when
    # it is set the URL comes from there and `base_url` is not used (a missing or empty variable leaves the provider
    # unusable, never the other source). A trailing `/v1` is dropped from either source: the CLI adds it itself.
    'provider': {
        'base_url': '',
        'health_url': '',
        'service': '',
        'model': '',
        'model_small': '',   # empty: the main model serves the small tier too
        'auth': {'token_file': '', 'token_env': '', 'base_url_env': ''},
        'start_wait_s': 4,
        # The engine that serves a run (design D1 of fallback-opencode-engine): `claude` (the Claude CLI, as always) or
        # `opencode` (a second engine for providers that speak the OpenAI-compatible wire; `providers` entries only).
        # An engine or `wire` the module does not know is kept as written and the provider is `no_engine` with the
        # reason (`engine_problem`): it is never served by the Claude CLI. The fields below apply to `opencode` only and
        # are ignored for `claude`: `wire` (empty means `openai-compatible`, the only one), `limit` (the model's
        # `context` window and `output` size in tokens, 0 when unknown), `start_s` (no output line at all within this
        # many seconds stops the run), `stall_s` (no line for this long after the first one stops it), `binary` (the
        # client's path; empty looks in `PATH` and then in the client's own install directory) and `ripgrep` (the path
        # of the `rg` the sandbox gets; empty looks in `PATH`).
        'engine': 'claude',
        'wire': '',
        'limit': {'context': 0, 'output': 0},
        'start_s': 60,
        'stall_s': 900,
        'binary': '',
        'ripgrep': '',
        # How the provider's refusal for lack of credit looks: an HTTP status in `statuses`, and, when
        # `body_regex` is not empty, a body that matches it (the CLI's error type or error text). 402 is provisional
        # (evidence/probes.md, 0.4). A provider that answers a spent quota with HTTP 429 and "usage limit reached":
        # {'statuses': [402, 429], 'body_regex': 'usage limit reached'}; a bare 429 is an ordinary rate limit.
        'credit_refusal_pattern': {'statuses': [402], 'body_regex': ''},
    },
    # An ordered chain of reserve providers: a list of objects with the fields of `provider` plus a required `name`
    # (short, kebab-case, unique in the list). Each run goes to the first entry that is usable (configured, its
    # credential available when `auth` names one, not out of credit); an entry that refuses a run for lack of credit
    # is latched and the same run goes at once to the next one; when every entry is out, the work waits. Nothing
    # outside this list is ever used, and nothing in it turns on paid balance or extra usage: list only plans of a
    # fixed quota. With no valid entry the chain is the `provider` object above, a chain of one named `default`; with
    # valid entries `providers` wins and `provider` is ignored (status says so when both are set). The credential of
    # each entry is read from its own file when a run starts; no entry ever sees another's.
    'providers': [],
    # The launcher's own environment. The CLI's is narrower: no variable of the desktop session and no location only
    # the gate needs reaches it whatever this list says (claude-fallback, NEVER_IN_CHILD; design D18).
    'env_keep': ['HOME', 'USER', 'LOGNAME', 'PATH', 'SHELL', 'LANG', 'LC_*', 'TERM', 'COLORTERM', 'TMPDIR', 'XDG_*',
                 'HEAVY_JOB_ID', 'CLAUDE_TOOLKIT_CONFIG_DIR', 'FALLBACK_MODE_*'],
    'sandbox': {
        # Added to the module's own denials (sandbox.mandatory_denials), never in place of them: the whole home, the
        # Claude configuration, the credential stores, the question queue and the test-account store are denied
        # whatever these lists say.
        'deny_read': [],
        # Checkouts outside the home (the home is denied whole); a checkout under the home needs no entry.
        'other_checkouts': [],
        # Paths under the home a run's commands may read beside the worktree (a tool installed there that the
        # module does not find by itself). An entry that holds or lies in a denied location is dropped.
        'allow_read': [],
        'network_allowed_domains': [],
    },
    'deny_tools': ['Read(**/.env)', 'Read(**/.env.*)', 'Read(**/*.pem)', 'Read(**/*.key)', 'Read(**/.ssh/**)',
                   'Read(**/.aws/**)', 'Read(**/.netrc)', 'Read(**/.credentials.json)'],
    'secret_patterns': ['(^|/)\\.env(\\.[^/]*)?$', '\\.pem$', '\\.key$', '(^|/)\\.ssh(/|$)', '(^|/)\\.aws(/|$)',
                        '(^|/)\\.netrc$', '(^|/)\\.credentials\\.json$'],
    'protected_branches': ['main', 'master', 'develop', 'production'],
    'command_allowlist': ['cat', 'git', 'grep', 'head', 'ls', 'openspec', 'printf', 'python3', 'rg', 'tail', 'wc'],
    'git_subcommand_allowlist': ['add', 'branch', 'cherry-pick', 'commit', 'diff', 'log', 'merge', 'push', 'rebase',
                                 'rev-parse', 'show', 'status'],
    'deploy_patterns': ['make deploy', 'terraform apply', 'kubectl apply', 'helm upgrade'],
    'held_prompt_prefixes': [],
    # The budget bounds one turn of a session: every prompt the gate admits starts it again from zero.
    'handoff_max_calls': 40,
    # Tools the gate refuses from the first call of a turn in an episode, in every session: they would do the work on
    # a plan model. A name that starts with `*` matches every tool whose name ends with the rest.
    'relay_denied_tools': ['Agent', 'Task', '*start_session', '*spawn_task', '*hand_off_to_session',
                           'SendMessage', '*send_message'],
    # Read-only review subagents on the plan allowed per finished reserve run and episode; 0 allows none.
    'relay_reviews_per_run': 1,
    # A marked review is a cheap, read-only subagent: its `model` must name one of these families (alias or id) and
    # its `subagent_type` one of these read-only agent types.
    'relay_review_models': ['haiku', 'sonnet'],
    'relay_review_agent_types': ['Explore', 'Plan'],
    'deploy_lock_paths': [],
    # `fail_streak`: consecutive runs that end with a provider or launcher error and no result line, after which a
    # provider without a health URL is latched as unavailable. `credit_retry_min`: how long that latch, and the one
    # set by a refusal for credit, keeps every run waiting; then one pending run is released as the probe.
    # `max_attempts`: separate credit outages after which a run ends failed (refused probes inside one outage do not
    # add to the count).
    # Bounds on what a run's import and the next run's checkout may expand to (design D17.4): the largest new blob,
    # the growth of a new commit's tree over the run's base (blob bytes and entries, counted with multiplicity), and
    # the whole tree `prepare` checks out. `disk_max_mib`: what a run may write in its clone and temporary directory
    # before it is stopped; `disk_min_free_mib`: the free space a run, its export and its import always leave on the
    # disk (design D18). `check_timeout_min`: the bound of the runner's check. `check_memory_max_mib`: the address
    # space of each process of the check (`RLIMIT_AS`); its files and its disk are bounded like the model's.
    # `tasks_max` and `memory_swap_max_mib`: the processes and threads, and the swap, of a run's unit (`TasksMax`,
    # `MemorySwapMax`, design D18.9). `tmpfs_max_mib`: the largest size of each private temporary file system of the
    # run's sandboxes (`/tmp`, `/var/tmp`, `/dev/shm`), at most an eighth of `disk_max_mib`; the cap counts them.
    # `disk_foreign_margin_mib` (a whole number, 0 or more): what other processes may write to a run's disks while it
    # runs before the net loss of free space stops the run for its cap; what no walk sees of the run may use the same
    # room, and what it is seen to write stays within `disk_max_mib` (design D18.10). 0 leaves no margin.
    'runs': {'max_parallel': 2, 'timeout_min': 240, 'fail_streak': 3, 'max_attempts': 5, 'credit_retry_min': 60,
             'import_max_blob_mib': 64, 'import_max_growth_mib': 256, 'import_max_growth_entries': 20000,
             'checkout_max_mib': 8192, 'checkout_max_entries': 1000000, 'disk_max_mib': 4096,
             'disk_min_free_mib': 2048, 'check_timeout_min': 30, 'check_memory_max_mib': 8192,
             'tasks_max': 1024, 'memory_swap_max_mib': 2048, 'tmpfs_max_mib': 256, 'disk_foreign_margin_mib': 1024},
    'excluded_projects': [],   # machine list; a project declares `excluded` in its own toolkit-override instead
    'plan_projects': [],   # machine list of projects that ignore an episode; projects can also declare `stay_on_plan` in toolkit-override (see plan.py)
    'bin_dir': '~/.local/bin',
    'bin_links': [],
    'desktop': {
        'app_bin': '',
        'config_1p': '~/.config/Claude/claude_desktop_config.json',
        'config_3p': '~/.config/Claude-3p/claude_desktop_config.json',
        'config_library': '~/.config/Claude-3p/configLibrary',
        'process_pattern': '',
    },
}

# Keys whose value must be above zero: a zero would stop the timer, empty every window or cap nothing.
POSITIVE = ('threshold_pct', 'min_dwell_s', 'tick_interval_s', 'state_max_age_s', 'refusal_lookback_s',
            'refusal_grace_s', 'app_usage_max_age_s', 'handoff_max_calls')
NESTED_POSITIVE = {'provider': ('start_wait_s', 'start_s', 'stall_s'),
                   'runs': ('max_parallel', 'timeout_min', 'fail_streak', 'max_attempts', 'credit_retry_min',
                            'import_max_blob_mib', 'import_max_growth_mib', 'import_max_growth_entries',
                            'checkout_max_mib', 'checkout_max_entries', 'disk_max_mib', 'disk_min_free_mib',
                            'check_timeout_min', 'check_memory_max_mib', 'tasks_max', 'tmpfs_max_mib')}
# Keys whose value must be a whole number: a fraction of a MiB there is a mistake, not a setting.
NESTED_INTEGER = {'runs': ('disk_foreign_margin_mib',)}


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _entry_ok(value, default) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return _number(value)
    if isinstance(default, str):   # strings may be empty here (a model, a pattern); only the type is checked
        return isinstance(value, str)
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(v, (str, int)) and not isinstance(v, bool) and
                                               (not isinstance(v, str) or v.strip()) for v in value) \
            and (not default or all(type(v) is type(default[0]) for v in value))
    return False


def _nested(value, default: dict, positive=(), integer=()) -> dict:
    """`value` merged over `default` entry by entry: an entry of the wrong shape keeps the default."""
    if not isinstance(value, dict):
        return _copy(default)
    out = {}
    for key, dflt in default.items():
        got = value.get(key, dflt)
        if isinstance(dflt, dict):
            out[key] = _nested(got, dflt)
        elif _entry_ok(got, dflt) and not (key in positive and not got) \
                and not (key in integer and not isinstance(got, int)):
            out[key] = list(got) if isinstance(got, list) else got
        else:
            out[key] = _copy(dflt)
    return out


def _percent_map(value, default: dict) -> dict:
    """A map from a name to a percentage: only names and positive numbers count; anything else keeps the default."""
    if not isinstance(value, dict) or not value:
        return _copy(default)
    out = {}
    for name, number_ in value.items():
        if isinstance(name, str) and name.strip() and _number(number_) and number_ > 0:
            out[name] = number_
    return out or _copy(default)


def _provider_entry(item, default: dict, positive=()) -> dict:
    """One provider object (the `provider` setting or an entry of `providers`) checked against `default`, with the
    engine fields handled on their own: `engine` and `wire` that are not strings are kept as text and never replaced by
    the default (a provider the module cannot serve is `no_engine`, not a Claude one), and the numbers of `limit` are
    whole (a bad one is 0, unknown)."""
    entry = _nested(item, default, positive)
    if isinstance(item, dict):
        for key in ('engine', 'wire'):
            if key in item and not isinstance(item[key], str):
                entry[key] = json.dumps(item[key])[:40]
    entry['limit'] = {key: (v if isinstance(v, int) and not isinstance(v, bool) else 0)
                      for key, v in entry['limit'].items()}
    return entry


def _providers(value) -> list[dict]:
    """The `providers` chain entry by entry, in list order: an item that is not an object, or whose `name` is not a
    short kebab-case string, or repeats an earlier name, is dropped; the fields of a kept item are checked like those
    of `provider` (a field of the wrong shape keeps its default, which leaves the item unusable rather than wrong)."""
    if not isinstance(value, list):
        return []
    out, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            continue
        name = item.get('name')
        if not isinstance(name, str) or len(name) > PROVIDER_NAME_MAX or not PROVIDER_NAME.fullmatch(name) \
                or name in seen:
            continue
        seen.add(name)
        entry = _provider_entry(item, DEFAULTS['provider'], NESTED_POSITIVE['provider'])
        out.append(dict(entry, name=name))
    return out


def _copy(value):
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    return list(value) if isinstance(value, list) else value


def load() -> dict:
    """The effective config: shipped defaults overlaid by the machine's piece, every value checked."""
    flat = {k: v for k, v in DEFAULTS.items() if not isinstance(v, dict) and k != 'providers'}
    cfg = _load_checked(PIECE, flat)
    for key in POSITIVE:
        if not cfg[key]:
            cfg[key] = DEFAULTS[key]
    nested = _raw_nested()
    # load_checked keeps the default for an empty string; for this key empty is the way to turn the source off.
    if isinstance(nested.get('app_usage_history_path'), str) and not nested['app_usage_history_path'].strip():
        cfg['app_usage_history_path'] = ''
    for key, default in DEFAULTS.items():
        if key == 'threshold_pct_by_window':
            cfg[key] = _percent_map(nested.get(key), default)
        elif key == 'providers':
            cfg[key] = _providers(nested.get(key))
        elif key == 'provider':
            cfg[key] = _provider_entry(nested.get(key), default, NESTED_POSITIVE[key])
        elif isinstance(default, dict):
            cfg[key] = _nested(nested.get(key), default, NESTED_POSITIVE.get(key, ()), NESTED_INTEGER.get(key, ()))
    if cfg['providers']:
        # `providers` wins: the `provider` object is ignored, so nothing that missed the chain can read it by mistake
        cfg['provider'] = _copy(DEFAULTS['provider'])
    cfg['windows'] = cfg['windows'] or list(DEFAULTS['windows'])
    # entry by entry, like the nested objects: a bad entry is dropped and can match no project, the good ones stay
    cfg['plan_projects'] = plan.clean(nested.get('plan_projects'))
    return {key: _copy(cfg[key]) for key in DEFAULTS}


def _raw_nested() -> dict:
    """The nested objects as the machine's file has them (load_checked drops them: it only knows flat shapes)."""
    try:
        from toolkit_config import load as raw_load
        return raw_load(PIECE) or {}
    except ImportError:
        return {}


def chain(cfg: dict) -> list[dict]:
    """The reserve providers in priority order, each a copy with its `name`: the valid entries of `providers` when
    there are any, else the `provider` object as a chain of one named `default`."""
    entries = cfg.get('providers')
    if isinstance(entries, list) and entries:
        return [dict(entry) for entry in entries]
    return [dict(cfg.get('provider') or {}, name=DEFAULT_PROVIDER)]


def explicit(cfg: dict) -> bool:
    """True when the chain comes from `providers` (a chain of one `default` from `provider` is the legacy shape)."""
    return bool(cfg.get('providers'))


def provider_named(cfg: dict, name: str):
    """The chain entry called `name`, or None."""
    return next((entry for entry in chain(cfg) if entry['name'] == name), None)


def names(cfg: dict) -> list[str]:
    return [entry['name'] for entry in chain(cfg)]


def for_provider(cfg: dict, name: str) -> dict:
    """`cfg` with `provider` set to the chain entry `name` (which carries its `name`), so that everything that reads
    one provider's settings (the probe, the launcher, the sandbox, the credential, the refusal pattern) reads that
    entry's. The chain itself stays in the copy. An unknown name is a ValueError."""
    entry = provider_named(cfg, name)
    if entry is None:
        raise ValueError(f'no reserve provider is called {name!r}')
    return dict(cfg, provider=entry)


def current_name(cfg: dict) -> str:
    """The name of the provider `cfg['provider']` stands for (`for_provider` sets it; a plain config is `default`)."""
    return (cfg.get('provider') or {}).get('name') or DEFAULT_PROVIDER


def ignored_provider(cfg: dict) -> bool:
    """True when `providers` is in force and the machine's file also sets the `provider` object, which is then
    ignored (status says so)."""
    if not explicit(cfg):
        return False
    raw = _raw_nested().get('provider')
    return isinstance(raw, dict) and any(isinstance(raw.get(key), str) and raw[key].strip()
                                         for key in ('base_url', 'model'))


def provider_model_set(provider: dict) -> bool:
    return bool((provider.get('model') or '').strip())


def engine_of(provider: dict) -> str:
    """The engine the entry names, as written: `claude` when it names none. Never a guess: an unknown name comes back
    unchanged so that `engine_problem` can say what is wrong."""
    value = provider.get('engine', DEFAULT_ENGINE) if isinstance(provider, dict) else DEFAULT_ENGINE
    return value if isinstance(value, str) else DEFAULT_ENGINE


def opencode_binary(provider: dict) -> tuple:
    """(path, looked): the executable of the opencode client for `provider` and the places that were looked at. The
    entry's `binary` is the only place looked at when it is set (a path that is wrong is a problem to report, not one
    to hide by finding another copy); otherwise `PATH`, then the client's own install directory. Nothing is started."""
    wanted = (provider.get('binary') or '').strip()
    if wanted:
        path = os.path.expanduser(wanted)
        return (path if _executable(path) else None), [path]
    found = shutil.which(OPENCODE_BINARY)
    if found:
        return found, ['PATH']
    installed = os.path.join(os.path.expanduser(OPENCODE_INSTALL_DIR), OPENCODE_BINARY)
    return (installed if _executable(installed) else None), ['PATH', installed]


def _executable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def launcher_problem():
    """Why the launcher of the opencode engine cannot be started, or None: `fallback-opencode` (which the runner
    starts) and `fallback-opencode-shell` (which it hands every command of the model to) are both installed and
    executable. The reason names the file. The paths are the ones `runner.opencode_launcher_path()` gives; both read
    them from `paths`, because `runner` imports this module and so cannot be imported here."""
    for path in (paths.opencode_launcher_path(), paths.opencode_shell_path()):
        if not _executable(path):
            return f'the opencode launcher file {path} is not installed or not executable'
    return None


def engine_problem(provider: dict, explicit: bool = True, launchers: bool = True):
    """Why the engine of `provider` cannot serve a run, or None. `claude` never has one (the launcher judges the CLI).
    For `opencode`: it belongs in `providers` (`explicit` is False for the single `provider` object), its `wire` is
    supported, its binary exists and, with `launchers`, its two launcher files are installed and executable (the
    launcher itself asks without them: it is the one running). Any other engine is unknown. The reason never holds a
    credential."""
    engine = engine_of(provider)
    if engine == DEFAULT_ENGINE:
        return None
    if engine not in ENGINES:
        return f'unknown engine {engine!r} (the engines are {", ".join(ENGINES)})'
    if not explicit:
        return 'the opencode engine belongs in `providers`, not in the single `provider` setting'
    wire = (provider.get('wire') or '').strip() or DEFAULT_WIRE
    if wire not in WIRES:
        return f'unsupported wire {wire!r} (the only one is {DEFAULT_WIRE})'
    path, looked = opencode_binary(provider)
    if path is None:
        return 'the opencode binary was not found (looked at ' + ', '.join(looked) + ')'
    return launcher_problem() if launchers else None


ENV_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def normalize_base_url(url: str, keep_v1: bool = False) -> tuple[str, bool]:
    """(url, trimmed): `url` without surrounding spaces and trailing slashes and, when it ends in `/v1`, without that
    segment (the CLI adds `/v1/messages` to ANTHROPIC_BASE_URL itself, so a base that already ends in `/v1`, the
    address of an OpenAI-compatible API, would be asked at `/v1/v1/messages`). `trimmed` says the `/v1` was dropped.
    `keep_v1` leaves it: the opencode engine takes the prefix of `/chat/completions` as it is written."""
    url = (url or '').strip().rstrip('/')
    if url.endswith('/v1') and not keep_v1:
        return url[:-len('/v1')].rstrip('/'), True
    return url, False


def _variable_url(provider: dict, name: str):
    """(raw value, None) or (None, reason): the base URL the variable `name` holds in the provider's token file. The
    value is a URL, not a secret, but a URL that carries credentials is refused, and the reason never holds a value."""
    from urllib.parse import urlsplit
    auth = provider.get('auth') or {}
    if not ENV_NAME.fullmatch(name):
        return None, 'auth.base_url_env is not a variable name'
    if name == (auth.get('token_env') or '').strip():
        return None, 'auth.base_url_env names the credential variable, not a base URL'
    path = R.token_file({'provider': provider})
    value, problem = R.read_variable(os.path.realpath(path) if path else None, name)
    if problem:
        return None, problem
    try:
        parts = urlsplit(value.strip())
        valid = parts.scheme in ('http', 'https') and bool(parts.hostname) and parts.password is None \
            and parts.username is None
    except ValueError:
        valid = False
    if not valid:
        return None, f'the variable {name} is not an http(s) URL without credentials'
    return value, None


def base_url_info(provider: dict, keep_v1: bool = False) -> dict:
    """Where a provider's base URL comes from and what it is: `url` ('' when there is none), `source` ('variable' when
    `auth.base_url_env` is set, 'config' for `base_url`, '' for none), `variable` (the variable's name), `trimmed`
    (a `/v1` was dropped) and `problem` (why a variable that is named gave no URL, else None). The variable wins over
    `base_url` and never falls back to it. `keep_v1` is for the opencode engine (see `normalize_base_url`)."""
    auth = provider.get('auth') if isinstance(provider.get('auth'), dict) else {}
    name = (auth.get('base_url_env') or '').strip() if isinstance(auth.get('base_url_env'), str) else ''
    if name:
        raw, problem = _variable_url(provider, name)
        source = 'variable'
    else:
        raw, problem, source = (provider.get('base_url') or ''), None, 'config'
    url, trimmed = normalize_base_url(raw, keep_v1) if raw else ('', False)
    if name and not url and not problem:
        problem = f'the variable {name} holds no URL'
    return {'url': url, 'source': source if (url or name) else '', 'variable': name, 'trimmed': trimmed,
            'problem': problem}


def wire_base_url(provider: dict) -> str:
    """The base URL of an opencode provider: the prefix of `/chat/completions`, normally ending in `/v1`, from the same
    two sources as `provider_base_url` but with the `/v1` kept ('' when there is none)."""
    return base_url_info(provider, keep_v1=True)['url']


def provider_base_url(provider: dict) -> str:
    """The base URL the CLI is given for `provider`: the variable's when `auth.base_url_env` is set, else `base_url`,
    either one normalised (`normalize_base_url`)."""
    return base_url_info(provider)['url']


def model_set(cfg: dict) -> bool:
    """True when some provider of the chain names a model."""
    return any(provider_model_set(entry) for entry in chain(cfg))


def base_url(cfg: dict) -> str:
    """The base URL of the first provider of the chain that has one ('' when none has)."""
    return next((url for url in (provider_base_url(entry) for entry in chain(cfg)) if url), '')


def ready(cfg: dict) -> str | None:
    """Why a run cannot be started, or None: the module must be active and name its provider's base URL."""
    if not active(cfg):
        return 'the module is disabled (enabled false or no provider model)'
    if not base_url(cfg):
        return 'no provider base URL is configured'
    return None


def active(cfg: dict) -> bool:
    """The module does something only when enabled and a model is configured."""
    return bool(cfg.get('enabled')) and model_set(cfg)
