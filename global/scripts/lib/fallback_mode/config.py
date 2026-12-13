"""The `fallback-mode` config piece: generic defaults and shape checks (design D2-D11).

Top-level keys go through `toolkit_config.load_checked` (a value of the wrong shape keeps the default). That helper
checks only the top-level type, so the nested objects (`provider`, `runs`, `desktop`) are checked here entry by entry.
The defaults are generic and inert: `enabled` is false and the model is empty; machine values come from the override.

Projects kept away from fallback runs: a project declares it about itself in `.claude/toolkit-override/fallback-mode.json`
(`{"excluded": true}`, see `project-override`); the machine's `excluded_projects` (names or paths) remains for
repositories the owner cannot or must not write to.

Projects kept on the plan: the machine's `plan_projects` (names or paths of main checkouts) lists the projects that
behave as if no episode were active, so they keep being fixed and improved while the rest of the machine waits or runs
on the reserve provider (see `plan.py`). It is a machine list only: a project cannot grant itself the plan.
"""
from __future__ import annotations

try:
    from toolkit_config import load_checked as _load_checked
except ImportError:  # no helper, or one older than load_checked: the code's defaults
    def _load_checked(piece, defaults):
        return dict(defaults)

from . import plan

PIECE = 'fallback-mode'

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
    # works as it is.
    'provider': {
        'base_url': '',
        'health_url': '',
        'service': '',
        'model': '',
        'model_small': '',   # empty: the main model serves the small tier too
        'auth': {'token_file': '', 'token_env': ''},
        'start_wait_s': 4,
        # How the provider's refusal for lack of credit looks: an HTTP status in `statuses`, and, when
        # `body_regex` is not empty, a body that matches it (the CLI's error type or error text). 402 is provisional
        # (evidence/probes.md, 0.4). A provider that answers a spent quota with HTTP 429 and "usage limit reached":
        # {'statuses': [402, 429], 'body_regex': 'usage limit reached'}; a bare 429 is an ordinary rate limit.
        'credit_refusal_pattern': {'statuses': [402], 'body_regex': ''},
    },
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
    'relay_denied_tools': ['Agent', 'Task', '*start_session', '*spawn_task', '*hand_off_to_session', 'advisor',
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
    'plan_projects': [],   # machine list of projects that ignore an episode; empty as shipped (see plan.py)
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
NESTED_POSITIVE = {'provider': ('start_wait_s',),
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


def _copy(value):
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    return list(value) if isinstance(value, list) else value


def load() -> dict:
    """The effective config: shipped defaults overlaid by the machine's piece, every value checked."""
    flat = {k: v for k, v in DEFAULTS.items() if not isinstance(v, dict)}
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
        elif isinstance(default, dict):
            cfg[key] = _nested(nested.get(key), default, NESTED_POSITIVE.get(key, ()), NESTED_INTEGER.get(key, ()))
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


def model_set(cfg: dict) -> bool:
    return bool((cfg.get('provider') or {}).get('model', '').strip())


def base_url(cfg: dict) -> str:
    return ((cfg.get('provider') or {}).get('base_url') or '').strip()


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
