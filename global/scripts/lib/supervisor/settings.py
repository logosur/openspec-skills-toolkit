"""Protocol values of the supervision, read once from the config piece `supervision`.

The toolkit ships neutral defaults (global/config/supervision.json, repeated in DEFAULTS); the user's override sets the
real ones. A missing, corrupt or mistyped file gives these defaults (toolkit_config.load_checked), never more
permission. Environment variables keep their priority where a piece reads one. Nothing else in the package imports
from the package at import time, so this module can be read first by any of them.
"""
import math
import os
import sys

_LIB = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))  # scripts/lib: toolkit_config
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from toolkit_config import load_checked as _load_config
except ImportError:  # a copy of the package without the toolkit library: the defaults
    def _load_config(piece, defaults):
        return dict(defaults)
try:
    from toolkit_config import load as _load_raw
except ImportError:  # a copy of the package without the toolkit library: the defaults
    def _load_raw(piece, defaults=None):
        return dict(defaults or {})
try:
    from toolkit_config import load_minutes as _load_minutes
except ImportError:  # a library older than `no-limit`, or none: the option is off
    def _load_minutes(piece, key):
        return 0.0
try:
    from project_override import flag as project_flag, get as project_get
except ImportError:  # a copy without the library: a project then declares nothing about itself
    def project_flag(piece, key, cwd=None, approved_only=False):
        return False

    def project_get(piece, key, cwd=None, default=None, approved_only=False):
        return default

DEFAULTS = {
    'account_switch_marker': '[cambio de cuenta]',
    'supervisor_revive_marker': '[reanimar supervisora]',
    'skill_reload_marker': '[recarga de skill]',
    'project_resume_marker': '[reanudar proyecto]',
    'supervisor_revive_valid_s': 1800,
    'api_host': 'api.anthropic.com',
    'apierr_max_wakes_per_run': 6,
    'apierr_window_h': 24,
    'presence_min': 20,
    'sign_wait_min': 60,
    'dialog_presence_min': 0,
    'fresh_min': 3,
    'queued_reannounce_min': 120,
    'slotheld_reannounce_min': 120,
    'all_idle_backoff_max_min': 120,
    'nowake_min': 20,
    'skill_reload_after_min': 15,
    'skill_quiet_min': 0,
    'brief_notes_root': '',
    'app_sessions_dir': '~/.config/Claude/claude-code-sessions',
    'questions_session_titles': ['sesión de preguntas', 'preguntas de la supervisión', 'buzón de preguntas'],
    'questions_session_title': 'Sesión de preguntas de {project}',
    'closer_session_titles': ['cierre de sesiones de'],
    'closer_sessions': 'auto',      # read by lib/helper_policy.py, with the next three
    'reports_sessions': 'auto',
    'weak_machine_ram_gib': 16,
    'weak_machine_threads': 8,
    'supervisor_session_title': 'Supervisora de {project}',
    'closer_session_title': 'Cierre de sesiones de {project}',
    'worker_session_title': '{project} · {task}',
    'remote_previous_suffix': ' (conexión anterior)',
    'remote_permanent_prefix': 'Control remoto de ',
    'remote_archive_after_h': 24,
    'titles_sync': True,
    'remote_control_always': False,
    'rc_off_grace_min': 30,
    'status_report_min': 30,
    'rc_wake_need_pct': 3,
    'rc_wakes_per_pass': 2,
    'rc_wake_pass_min': 2,
    'rc_block_window_min': 60,
    'rc_resignal_min': 30,
    'actions_manual_only': False,
    'actions_exempt_paths': [],
    'skill_file': '~/.claude/skills/supervisa-sesiones/SKILL.md',
    'guard_section': '## Motivo de la guardia',
    'skill_anchors': ['## Prohibido', '## §0', '## Nunca parada', '$L backlog', '$L wait-closer',
                      '--no-work', 'en español', 'reference/cambios.md'],
    'skill_lint_roots': [],
    'reload_globs': ['~/.claude/skills/*/SKILL.md', '~/.claude/skills/*/reference/*.md', '~/.claude/rules/*.md',
                     '~/.claude/scripts/supervisor-lock', '~/.claude/scripts/lib/supervisor/*.py',
                     '~/.claude/scripts/lib/supervisor/bounded/*.py', '~/.claude/scripts/lib/supervisor/inventory/*.py',
                     '~/.claude/scripts/lib/supervisor/inventory/sources/*.py', '~/.claude/scripts/lib/supervisor/recovery/*.py'],
    'text_reload_globs': ['~/.claude/rules/*.md'],
    'script_reload_globs': ['~/.claude/scripts/supervisor-lock', '~/.claude/scripts/lib/supervisor/*.py',
                            '~/.claude/scripts/lib/supervisor/bounded/*.py', '~/.claude/scripts/lib/supervisor/inventory/*.py',
                            '~/.claude/scripts/lib/supervisor/inventory/sources/*.py', '~/.claude/scripts/lib/supervisor/recovery/*.py'],
    'limits_mode': 'record',        # `on` only counts with a check that passed for this rule (bounded/share.py)
    'test_runners': [],
    'window_programs': ['chrome', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'firefox',
                        'firefox-bin', 'brave', 'brave-browser', 'msedge', 'microsoft-edge', 'opera', 'vivaldi',
                        'vivaldi-bin', 'epiphany'],
    'deploy_rule': 'despliegue-y-limites-duros.md',
    'deploy_preauthorised': False,
    'excluded_projects': [],
    'archive_preauthorised': False,
    'decision_criterion': 'la opción mejor fundada en lo documentado (ante la duda, la más reversible)',
    'subprojects': {},
    'recycle': {
        'enabled': False,
        'roles': ['questions', 'closer', 'supervisor'],
        'fresh_base_tokens': 135000,
        'pickup_tokens': {'supervisor': 60000, 'questions': 20000, 'closer': 3000, 'child': 10000},
        'min_saving_tokens': {'supervisor': 40000, 'questions': 30000, 'closer': 30000, 'child': 40000},
        'cache_ttl_min': 60,
        'helper_idle_min': 60,
        'rotation_usage_pct': 90,
        'cycle_boundary': True,
        'after_compactions': 2,
        'post_compact_tokens': 150000,
        'max_age_h': 0,
        'declined_wait_min': 120,
        'pickup_deadline_min': 20,
        'unread_hold_min': 480,
        'max_context_tokens': 200000,
        'stop_blocks_max': 2,
        'baton_path': '',
        'baton_max_bytes': 8192,
        'baton_registry_max_age_min': 30,
    },
    'unshown': {'enabled': True, 'window_h': 72,
                'skip_dirs': ['out', 'assets', 'sources', 'input', 'inputs', 'tmp', 'cache', '.cache', 'node_modules', 'work',
                              'scratch', 'lab', 'evidence-live']},
    'reports': {
        'enabled': True,
        'slots': ['02:00', '10:00', '18:00'],
        'timezone': '',
        'session_title': 'Informes de la supervisión de {project}',
        'session_titles': ['informes de la supervisión'],
        'previous_suffix': ' (anterior)',
        'marker': '[informe de supervisión]',
        'poll_s': 60,
        'generate_grace_min': 15,
        'deliver_grace_min': 45,
        'notify_after_min': 120,
        'retry_min': 15,
        'max_attempts': 3,
        'no_reports_grace_min': 10,
        'declined_wait_min': 120,
        'auto_adopt': True,
        'wake_supervisor_without_session': False,
        'full_tokens': 130000,
        'full_growth_tokens': 40000,
        'max_chars': 6000,
        'max_items': 8,
        'objective_max_chars': 240,
        'section_timeout_s': 60,
        'section_max_chars': 4000,
        'keep_days': 14,
    },
    # what a session under a supervisor has to load before it works (child_skills); an empty list turns it off
    'supervised_session_skills': ['supervisa-sesiones', 'multiagente'],
    # the support and feature roles of those sessions (work_role): on or off, the branches that mean a feature, the files
    # (globs from the root of the checkout) anybody may change, and the start of the line of a brief that gives the role
    'session_roles': True,
    'feature_branch_globs': ['feature/*', 'feat/*'],
    'session_role_free_paths': [],
    'session_role_marker': '[rol de la sesión]',
    # the hierarchy (change supervision-hierarchy): the switch, whether what the root may not execute is counted or
    # denied, what it may write and what deploys here besides the built-in lists, and the minutes of a mission's ladder
    'hierarchy': 'on',
    'root_executes': 'count',
    'root_write_dirs': [],
    'deploy_commands': [],
    'progress_min': {'feature': 60, 'support': 30},
    'order_max_min': 60,
    'effort': {'classes': {'answer': {'minutes': 15, 'mtok': 10}, 'small': {'minutes': 45, 'mtok': 40},
                           'normal': {'minutes': 180, 'mtok': 150}, 'large': {'minutes': 480, 'mtok': 400},
                           'helper': {'minutes': 30, 'mtok': 10}},
               'root_hour_mtok': 20, 'check_min': {'touched': 10, 'full': 45}, 'wait_asks': 2, 'review_rounds': 1,
               'serial_files': 5, 'standing_cores': 0.05},
    'round_min': 30,
    'order_idle_min': 120,
    'wait_share_max_pct': 50,
}
# The task watchdog (specs session-wait-watchdog and machine-queue-fairness). Kept apart from DEFAULTS because a wrong
# value of these is reported on stderr (`_checked`), where load_checked drops it without a word.
WATCHDOG_DEFAULTS = {
    'waits_poll_s': 60,
    'wait_unbounded_after_min': 20,
    'wait_max_bound_min': 120,
    'wait_max_canonical_bound_min': 480,
    'wait_stale_output_min': 10,
    'deadwait_reannounce_min': 30,
    'waits_stop_blocks_max': 2,
    'developer_wait_paths': ['$XDG_DOWNLOAD_DIR', '$XDG_DESKTOP_DIR'],
    'wait_gate_enabled': True,
    'queued_exit_after_min': 60,
    'queued_exit_renew_min': 120,
    'slot_streak_decision_min': 120,
    'slot_decision_renew_min': 120,
    'streak_gap_s': 120,
    'stall_window_min': 15,
    'stall_wait_share': 0.6,
    'task_review_min': 15,
    'task_recheck_min': 5,
    'task_review_grace_min': 10,
    'task_hard_limit_min': 30,
    'task_max_min': 120,
    'service_max_min': 240,
    'other_work_idle_min': 15,
    'goal_memory_min': 1440,
    'goal_tries_max': 3,
    'limits_days_min': 7,
    'limits_tasks_min': 1000,
}
CONFIG = _load_config('supervision', DEFAULTS)
_RAW_CONFIG = _load_raw('supervision')
load_raw = _load_raw      # for a key that is read and checked by its own module (`inventory`)


def _watchdog_ok(key, value):
    default = WATCHDOG_DEFAULTS[key]
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
    if key.endswith('_share') and isinstance(value, (int, float)) and value > 1:
        return False                        # a share of a window: more than all of it could never be reached
    if key == 'task_review_min' and value == 0 and not isinstance(value, bool):
        return True                         # the review is off
    return (isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
            and (not isinstance(default, int) or float(value).is_integer()))


def watchdog_value(key, raw=None):
    """The value of a watchdog key: the config piece's, or its default with one stderr line when it is of the wrong
    type or out of range (zero, negative, not finite, a fraction where a count is meant)."""
    default = WATCHDOG_DEFAULTS[key]
    source = _RAW_CONFIG if raw is None else raw
    if key not in source:
        return default
    value = source[key]
    if _watchdog_ok(key, value):
        return int(value) if isinstance(default, int) and not isinstance(default, bool) else value
    print(f'supervisor-lock: config supervision.{key}={value!r} is not valid; using {default!r}', file=sys.stderr)
    return default


WAITS_POLL_S = watchdog_value('waits_poll_s')
WAIT_UNBOUNDED_AFTER_MIN = watchdog_value('wait_unbounded_after_min')
WAIT_MAX_BOUND_MIN = watchdog_value('wait_max_bound_min')
WAIT_MAX_CANONICAL_BOUND_MIN = watchdog_value('wait_max_canonical_bound_min')
WAIT_STALE_OUTPUT_MIN = watchdog_value('wait_stale_output_min')
DEADWAIT_REANNOUNCE_MIN = watchdog_value('deadwait_reannounce_min')
WAITS_STOP_BLOCKS_MAX = watchdog_value('waits_stop_blocks_max')
DEVELOPER_WAIT_PATHS = tuple(watchdog_value('developer_wait_paths'))
WAIT_GATE_ENABLED = watchdog_value('wait_gate_enabled')
QUEUED_EXIT_AFTER_MIN = watchdog_value('queued_exit_after_min')
QUEUED_EXIT_RENEW_MIN = watchdog_value('queued_exit_renew_min')
SLOT_STREAK_DECISION_MIN = watchdog_value('slot_streak_decision_min')
SLOT_DECISION_RENEW_MIN = watchdog_value('slot_decision_renew_min')
STREAK_GAP_S = watchdog_value('streak_gap_s')
STALL_WINDOW_MIN = watchdog_value('stall_window_min')
STALL_WAIT_SHARE = watchdog_value('stall_wait_share')
TASK_REVIEW_MIN = watchdog_value('task_review_min')
TASK_RECHECK_MIN = watchdog_value('task_recheck_min')
TASK_REVIEW_GRACE_MIN = watchdog_value('task_review_grace_min')
TASK_HARD_LIMIT_MIN = watchdog_value('task_hard_limit_min')
TASK_MAX_MIN = watchdog_value('task_max_min')
SERVICE_MAX_MIN = watchdog_value('service_max_min')
OTHER_WORK_IDLE_MIN = watchdog_value('other_work_idle_min')
GOAL_MEMORY_MIN = watchdog_value('goal_memory_min')
GOAL_TRIES_MAX = watchdog_value('goal_tries_max')
LIMITS_DAYS_MIN = watchdog_value('limits_days_min')
LIMITS_TASKS_MIN = watchdog_value('limits_tasks_min')


def max_bound_min(cwd=None):
    """The longest bound, in minutes, a background wait may have in the project of `cwd`: the machine's value, or the
    project's own `wait_max_bound_min` when the machine's owner approved its override file (a key that relaxes a
    control, class grant) and it is a positive whole number."""
    value = project_get('supervision', 'wait_max_bound_min', cwd, None)
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return WAIT_MAX_BOUND_MIN


def max_canonical_bound_min(cwd=None):
    """The longest bound, in minutes, a wait through a canonical command (`heavy-job wait`, `cloud-tests wait`, …) may
    have in the project of `cwd`. Such a wait ends by itself at its bound, so it may be longer than a hand-made loop (the
    cloud-tests reference arms waits past the end of an account's usage limit); it is never shorter than the bound of a
    hand-made wait of the same project."""
    value = project_get('supervision', 'wait_max_canonical_bound_min', cwd, None)
    own = value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else WAIT_MAX_CANONICAL_BOUND_MIN
    return max(own, max_bound_min(cwd))


SUPERVISED_SESSION_SKILLS = tuple(CONFIG['supervised_session_skills'])   # see child_skills
FEATURE_BRANCH_GLOBS = tuple(g for g in CONFIG['feature_branch_globs'] if isinstance(g, str) and g.strip())
SESSION_ROLE_MARKER = CONFIG['session_role_marker'].strip() or DEFAULTS['session_role_marker']


def session_roles_on(cwd=None):
    """Whether the sessions of the project of `cwd` need a role: the machine's switch, or the project's own when its
    owner approved the file that says it (class grant)."""
    return bool(project_get('supervision', 'session_roles', cwd, CONFIG['session_roles']))


def session_role_free_paths(cwd=None):
    """The globs of the files a session without a role may change too: the machine's and the approved ones of the project."""
    own = project_get('supervision', 'session_role_free_paths', cwd, [])
    return tuple(g for g in [*CONFIG['session_role_free_paths'], *own] if isinstance(g, str) and g.strip())


# markers of automatic messages (the first one also tells an automatic turn from the developer's)
def hierarchy_on(cwd=None):
    """False only for the exact word `off`: the machine's, or the project's own when its owner approved the file."""
    return project_get('supervision', 'hierarchy', cwd, CONFIG['hierarchy']) != 'off'


def root_executes(cwd=None):
    """`count` or `deny`. A project may ask for `deny` as it writes it (it restricts); its `count` counts only once
    the owner approved the file (H38)."""
    if project_get('supervision', 'root_executes', cwd) == 'deny':
        return 'deny'
    if project_get('supervision', 'root_executes', cwd, approved_only=True) == 'count':
        return 'count'
    own = CONFIG['root_executes']
    return own if own in ('count', 'deny') else DEFAULTS['root_executes']


def _listed(key, cwd):
    """The machine's strings of a list key, then the ones the project adds."""
    own = project_get('supervision', key, cwd, [])
    return [v.strip() for v in [*CONFIG[key], *own] if isinstance(v, str) and v.strip()]


def root_write_dirs(cwd=None):
    """The folders the root may write besides the ones of the supervision, with `~` expanded."""
    return [os.path.expanduser(d) for d in _listed('root_write_dirs', cwd)]


def deploy_commands(cwd=None):
    """The commands that deploy under a name the built-in list of the root gate does not know."""
    return _listed('deploy_commands', cwd)


def _minutes_of(*values):
    """The first of `values` that is a positive, finite number of minutes."""
    return next(v for v in values if _is_number(v) and math.isfinite(v) and v > 0)


def effort(*path):
    """A positive number of the block `effort`, by its path: `effort('classes', 'small', 'minutes')`."""
    def at(block):
        for name in path:
            block = block.get(name) if isinstance(block, dict) else None
        return block
    return _minutes_of(at(CONFIG.get('effort')), at(DEFAULTS['effort']))


def progress_min(kind='feature', cwd=None):
    """The minutes a mission of `kind` may go without progress; any kind but `feature` takes the support's."""
    key = 'feature' if kind == 'feature' else 'support'
    own = project_get('supervision', 'progress_min', cwd, {})
    return _minutes_of(own.get(key), CONFIG['progress_min'].get(key), DEFAULTS['progress_min'][key])


def order_max_min(cwd=None):
    """The longest an order of the root may give a mission."""
    return _minutes_of(project_get('supervision', 'order_max_min', cwd), CONFIG['order_max_min'],
                       DEFAULTS['order_max_min'])


def round_min(cwd=None):
    """The minutes of one round of the root."""
    return _minutes_of(project_get('supervision', 'round_min', cwd), CONFIG['round_min'], DEFAULTS['round_min'])


def order_idle_min(cwd=None):
    """The minutes an order of the developer may go without moving on disk before it is a finding (H46)."""
    return _minutes_of(project_get('supervision', 'order_idle_min', cwd), CONFIG['order_idle_min'],
                       DEFAULTS['order_idle_min'])


def wait_share_max_pct(cwd=None):
    """The share of its time, in percent, that an open mission may spend not working before it is a finding (H45)."""
    return _minutes_of(project_get('supervision', 'wait_share_max_pct', cwd), CONFIG['wait_share_max_pct'],
                       DEFAULTS['wait_share_max_pct'])


ACCOUNT_SWITCH_MARKER = CONFIG['account_switch_marker']
REVIVE_MARKER = CONFIG['supervisor_revive_marker']
# the start of every notice that carries no new work for the session that receives it
NOTICE_MARKERS = tuple(m for m in (ACCOUNT_SWITCH_MARKER, REVIVE_MARKER, CONFIG['skill_reload_marker'],
                                   CONFIG['project_resume_marker']) if m.strip())
REVIVE_VALID_S = CONFIG['supervisor_revive_valid_s']   # how long a revive plan lets its marker through
# the API server `revive` must reach (its name must resolve) before it wakes a session that a connection error cut
API_HOST = CONFIG['api_host']

# presence: minutes of the developer's input that count as "here", and how fresh a message alone allows a question
PRESENCE_MIN = CONFIG['presence_min']
FRESH_MIN = CONFIG['fresh_min']
# minutes a question may wait for the signature of the root before it is the first line of its watcher
SIGN_WAIT_MIN = CONFIG['sign_wait_min']
# minutes during which a dialog the developer answered here counts as their presence: 0 = off (the default), a number
# of minutes, or `no-limit` (math.inf: it never expires). Any other value is off too, never a wider window.
DIALOG_PRESENCE_MIN = _load_minutes('supervision', 'dialog_presence_min')


def _positive(key):
    """A positive finite number of the piece, else the default (load_checked already refused other shapes)."""
    value = CONFIG[key]
    return value if math.isfinite(value) and value > 0 else DEFAULTS[key]


# how often the watcher repeats an unchanged item, and how far ALLIDLE backs off while nothing moves (minutes)
QUEUED_REANNOUNCE_MIN = _positive('queued_reannounce_min')
SLOTHELD_REANNOUNCE_MIN = _positive('slotheld_reannounce_min')
ALL_IDLE_BACKOFF_MAX_MIN = _positive('all_idle_backoff_max_min')
# minutes an idle, live session may stay silent (no handback, no dialog, no subagent working) before NOWAKE names it
NOWAKE_MIN = _positive('nowake_min')
# minutes a supervisor may go on without reloading the skill after a change before `revive` names it (`skill` reason),
# paused projects included
SKILL_RELOAD_AFTER_MIN = _positive('skill_reload_after_min')
# minutes a change must stay without a newer one before a live supervisor is asked to reload the skill, so a file edited
# several times in a row costs one reload; 0 (the default) asks at once. Keep it below `skill_reload_after_min`.
SKILL_QUIET_MIN = max(0, CONFIG['skill_quiet_min']) if math.isfinite(CONFIG['skill_quiet_min']) else 0
# the sessions a transient API error cut: at most this many are woken per `revive` run (the newest cuts first, the
# rest in the next run), and only cuts younger than this many hours (an older entry of revive.json is forgotten)
APIERR_MAX_WAKES_PER_RUN = max(1, int(_positive('apierr_max_wakes_per_run')))
APIERR_WINDOW_H = _positive('apierr_window_h')

# the app's session records (one json per session under <dir>/<account>/<org>/)
APP_SESSIONS_GLOB = os.path.join(CONFIG['app_sessions_dir'], '*', '*', 'local_*.json')

# the supervisor's fixed child sessions, recognised by title (case and accents folded)
QUESTIONS_TITLES = tuple(CONFIG['questions_session_titles'])
CLOSER_TITLES = tuple(t.lower() for t in CONFIG['closer_session_titles'])


SCOPE_SEPARATOR = ' \u00b7 '   # `<project> · <label>`: how a declared subproject's title names its project


def scoped_project(project, label=None):
    """The value `{project}` takes in a title template: the project, or `<project> · <label>` for a subproject.

    Main passes no label and gets the project name unchanged, so its titles stay exactly as they were."""
    return str(project) if label is None else f'{project}{SCOPE_SEPARATOR}{label}'


def questions_title(project, label=None):
    """The title a supervisor gives to the questions session of `project` (of its subproject `label`)."""
    return CONFIG['questions_session_title'].replace('{project}', scoped_project(project, label))


def supervisor_title(project, label=None):
    """The title of a supervisor session (and of its lock) for `project` (or its subproject `label`)."""
    return CONFIG['supervisor_session_title'].replace('{project}', scoped_project(project, label))


def closer_title(project, label=None):
    """The title a supervisor gives to its closing session for `project` (or its subproject `label`)."""
    return CONFIG['closer_session_title'].replace('{project}', scoped_project(project, label))


def worker_title(project, task, label=None):
    """The title of any other child session: the project (or subproject) and what the session does."""
    return CONFIG['worker_session_title'].replace('{project}', scoped_project(project, label)).replace('{task}', str(task))


# Remote Control copies: an older copy of the same local session keeps the local title plus this suffix
REMOTE_PREVIOUS_SUFFIX = CONFIG['remote_previous_suffix']
# an entry whose title begins like this is the permanent access of a project: never renamed nor archived; empty: there are none
REMOTE_PERMANENT_PREFIX = CONFIG['remote_permanent_prefix']
# hours an old copy must have been disconnected before `titles --fix` and the watchdog archive it (remote_entries); 0: never
REMOTE_ARCHIVE_AFTER_H = max(0, CONFIG['remote_archive_after_h']) if math.isfinite(CONFIG['remote_archive_after_h']) else 24
# the watchdog and `beat` keep the titles in line on their own when this is on (`supervisor-lock titles` always works)
TITLES_SYNC = CONFIG['titles_sync']

# Remote Control always on for the sessions of a supervision of an active project (`rc`, the signal RCOFF and the Stop
# gate). Off by default: the toolkit knows no project's policy. `rc_off_grace_min`: minutes a session may stay off before
# its supervisor is told.
RC_ALWAYS = CONFIG['remote_control_always']
RC_OFF_GRACE_MIN = _positive('rc_off_grace_min')
# Minutes between two status reports a working supervisor writes to the developer (on guard, two hours or this, the longer).
STATUS_REPORT_MIN = _positive('status_report_min')
# A session without a process must be woken before Remote Control can be switched on, and a wake starts a local process:
# `rc_wake_need_pct` is the % of the RAM one woken session is counted at in `heavy-job memory --need`, and at most
# `rc_wakes_per_pass` wakes are proposed machine-wide in each `rc_wake_pass_min` minutes.
RC_WAKE_NEED_PCT = _positive('rc_wake_need_pct')
# heavy-job answers a usage error (never GO) when `--need` plus its reserve (`memory_reserve_pct` of its piece) passes
# 100, so the wakes of one pass are clamped to what it can still answer, and `rc` says so (RC_WAKES_NOTE).
_HEAVY_JOB_RESERVE = _load_config('heavy-job', {'memory_reserve_pct': 15})['memory_reserve_pct']
HEAVY_JOB_RESERVE_PCT = (float(_HEAVY_JOB_RESERVE) if isinstance(_HEAVY_JOB_RESERVE, (int, float))
                         and 0 <= _HEAVY_JOB_RESERVE < 100 else 15.0)
RC_WAKES_SET = max(1, int(_positive('rc_wakes_per_pass')))
RC_WAKES_PER_PASS = max(1, min(RC_WAKES_SET, int((100 - HEAVY_JOB_RESERVE_PCT) // RC_WAKE_NEED_PCT)
                               if RC_WAKE_NEED_PCT > 0 else RC_WAKES_SET))
RC_WAKES_NOTE = (
    f'rc_wake_need_pct {RC_WAKE_NEED_PCT:g} x 1 wake plus the heavy-job reserve {HEAVY_JOB_RESERVE_PCT:g} % passes 100: '
    'heavy-job can never answer GO, so no wake is admitted until one of them is lowered'
    if RC_WAKE_NEED_PCT + HEAVY_JOB_RESERVE_PCT > 100 else
    f'rc_wakes_per_pass {RC_WAKES_SET} x rc_wake_need_pct {RC_WAKE_NEED_PCT:g} plus the heavy-job reserve '
    f'{HEAVY_JOB_RESERVE_PCT:g} % passes 100: clamped to {RC_WAKES_PER_PASS} wakes per pass'
    if RC_WAKES_PER_PASS < RC_WAKES_SET else None)
RC_WAKE_PASS_MIN = _positive('rc_wake_pass_min')
# The end-of-turn block names one session at most twice in each `rc_block_window_min` minutes.
RC_BLOCK_WINDOW_MIN = _positive('rc_block_window_min')
# `RCOFF` is announced once per episode of loss; while the episode stays open the watcher repeats it at most once per
# `rc_resignal_min` minutes (0: never repeat it, a finite number >= 0; anything else is the default).
_RESIGNAL = CONFIG['rc_resignal_min']
RC_RESIGNAL_MIN = float(_RESIGNAL) if (isinstance(_RESIGNAL, (int, float)) and not isinstance(_RESIGNAL, bool)
                                       and math.isfinite(_RESIGNAL) and _RESIGNAL >= 0) else float(DEFAULTS['rc_resignal_min'])
# First words of the one-line message a supervisor sends to a session without a process so Remote Control can be turned
# on. The transcript readers do not count a message that starts with it as the developer's input (`human_turns`), so the
# turn it opens is never taken for an answer (`questions_wake`).
RC_WAKE_MARKER = '[activar Remote Control]'

# GitHub Actions only by hand: with this on, a workflow of the project with an automatic trigger is signalled (`beat`,
# `wait`, the Stop hook) and a session cannot write one (hook `actions-trigger-gate`). Off by default: the toolkit knows
# no project's policy. `actions_exempt_paths` (absolute folders, e.g. forks of upstream projects) are never checked.
ACTIONS_MANUAL_ONLY = CONFIG['actions_manual_only']
ACTIONS_EXEMPT_PATHS = tuple(CONFIG['actions_exempt_paths'])


# the skill a supervisor runs on, the anchors its core must keep and what else its lint reads
SKILL_FILE = CONFIG['skill_file']
GUARD_SECTION = CONFIG['guard_section']
SKILL_ANCHORS = tuple(CONFIG['skill_anchors'][:5]) + (GUARD_SECTION,) + tuple(CONFIG['skill_anchors'][5:])
SKILL_LINT_ROOTS = tuple(CONFIG['skill_lint_roots'])
# what a skill reload covers: `RELOAD_GLOBS` is the broad list kept for paused projects (all skills, global rules and
# supervisor-lock code); live active supervisors reload only on text they load (`skill_file`, its `reference/*.md`,
# `TEXT_RELOAD_GLOBS` and config), while `SCRIPT_RELOAD_GLOBS` triggers only a watcher rearm when a running watcher
# runs older code
RELOAD_GLOBS = tuple(CONFIG['reload_globs'])
TEXT_RELOAD_GLOBS = tuple(CONFIG['text_reload_globs'])
SCRIPT_RELOAD_GLOBS = tuple(CONFIG['script_reload_globs'])

# deploys: the rule that says who may deploy, and whether the developer has authorised them in writing
DEPLOY_RULE = '~/.claude/rules/' + CONFIG['deploy_rule']
DEPLOY_PREAUTHORISED = CONFIG['deploy_preauthorised']
EXCLUDED_PROJECTS = tuple(CONFIG['excluded_projects'])   # never deployed without the developer, even when authorised

# archiving finished sessions: only with the developer's written authorisation; otherwise it is queued for them
ARCHIVE_PREAUTHORISED = CONFIG['archive_preauthorised']
# how a session chooses when the documented sources do not settle a doubt (the text the deny messages quote)
DECISION_CRITERION = CONFIG['decision_criterion']
QUEUED_MARK = 'ask-queue'   # a hold whose reason names it parks a session whose archiving waits in the queue


def archive_queued(hold):
    """True when a hold says the archiving decision is queued for the developer."""
    return isinstance(hold, dict) and QUEUED_MARK in str(hold.get('reason') or '')


# Session recycling (`recycle`): a long-lived session is replaced by a fresh context that picks up from a baton file.
# Off by default; every key is validated on its own, so a wrong value keeps that key's default and a wrong `enabled` is
# off. The per-role maps are validated per role.
RECYCLE_ROLES = ('supervisor', 'questions', 'closer', 'child')


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def recycle_config(raw=None):
    """The `recycle` object of the piece with every key checked, never raising: a bad key keeps its default.

    `max_context_tokens` accepts 0 (T7 off), and `unread_hold_min` too (never wait), unlike the positive-only keys; a wrong `enabled` means off."""
    defaults = DEFAULTS['recycle']
    raw = CONFIG.get('recycle') if raw is None else raw
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, default in defaults.items():
        value = raw.get(key, default)
        if key == 'enabled' or key == 'cycle_boundary':
            ok = value is True or value is False
            out[key] = value if ok else (False if key == 'enabled' else default)
        elif key == 'roles':
            ok = isinstance(value, list) and all(isinstance(r, str) and r in RECYCLE_ROLES for r in value)
            out[key] = list(value) if ok else list(default)
        elif key in ('pickup_tokens', 'min_saving_tokens'):
            merged = dict(default)
            if isinstance(value, dict):
                for role, number in value.items():
                    if role in merged and _is_number(number) and number >= 0:
                        merged[role] = number
            out[key] = merged
        elif key == 'baton_path':
            out[key] = value if isinstance(value, str) else default
        elif key in ('max_context_tokens', 'max_age_h', 'rotation_usage_pct', 'unread_hold_min'):
            out[key] = value if _is_number(value) and value >= 0 else default
        else:
            out[key] = value if _is_number(value) and value > 0 else default
    return out


RECYCLE = recycle_config()


# --- the reports session (status reports): one object of the piece, validated key by key -----------------------------
# The installer merges a piece shallowly, so a machine that sets `reports` replaces the whole object: every key is
# checked on its own and a wrong or missing one keeps its default (a wrong `enabled` is off, never on by accident).

def _slot_ok(value):
    """True for a time of day written `HH:MM` (00:00 to 23:59, two digits each)."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ':':
        return False
    hh, mm = value[:2], value[3:]
    return hh.isdigit() and mm.isdigit() and int(hh) < 24 and int(mm) < 60


def _valid_reports(raw):
    """The `reports` object with every key valid: wrong values keep the default of that key."""
    default = DEFAULTS['reports']
    raw = raw if isinstance(raw, dict) else {}
    out = dict(default)
    enabled = raw.get('enabled', default['enabled'])
    out['enabled'] = enabled if isinstance(enabled, bool) else False
    slots = raw.get('slots')
    if (isinstance(slots, list) and slots and all(_slot_ok(v) for v in slots) and len(set(slots)) == len(slots)):
        out['slots'] = sorted(slots)
    for key in ('timezone',):
        if isinstance(raw.get(key), str):
            out[key] = raw[key].strip()
    for key in ('session_title', 'previous_suffix', 'marker'):
        if isinstance(raw.get(key), str) and raw[key].strip():
            out[key] = raw[key]
    if isinstance(raw.get('session_titles'), list) and raw['session_titles'] and all(
            isinstance(v, str) and v.strip() for v in raw['session_titles']):
        out['session_titles'] = list(raw['session_titles'])
    for flag in ('auto_adopt', 'wake_supervisor_without_session'):
        if isinstance(raw.get(flag), bool):
            out[flag] = raw[flag]
    bounds = {'poll_s': (5, 3600), 'generate_grace_min': (1, 720), 'deliver_grace_min': (1, 1440),
              'notify_after_min': (1, 2880), 'retry_min': (1, 1440), 'max_attempts': (1, 20),
              'no_reports_grace_min': (0, 1440), 'declined_wait_min': (0, 10080), 'full_tokens': (1000, 10 ** 7),
              'full_growth_tokens': (1000, 10 ** 7), 'max_chars': (500, 100000), 'max_items': (1, 100),
              'objective_max_chars': (20, 5000),
              'section_timeout_s': (1, 3600), 'section_max_chars': (100, 100000), 'keep_days': (1, 3650)}
    for key, (low, high) in bounds.items():
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            out[key] = value
    if out['notify_after_min'] <= out['deliver_grace_min']:   # the last resort comes after the supervisor's rung
        out['deliver_grace_min'], out['notify_after_min'] = default['deliver_grace_min'], default['notify_after_min']
    return out


def _valid_unshown(raw):
    """The `unshown` object (deliverables the developer has not been shown): a wrong `enabled` is off, a wrong window or
    folder list keeps the default. Checked key by key because the installer merges a piece one level deep."""
    default = DEFAULTS['unshown']
    raw = raw if isinstance(raw, dict) else {}
    enabled = raw.get('enabled', default['enabled'])
    window = raw.get('window_h')
    ok = _is_number(window) and 0 < window <= 24 * 90
    skip = raw.get('skip_dirs')
    skip_ok = isinstance(skip, list) and all(isinstance(d, str) and d.strip() and '/' not in d for d in skip)
    return {'enabled': enabled if isinstance(enabled, bool) else False,
            'window_h': float(window) if ok else default['window_h'],
            'skip_dirs': [d.strip() for d in skip] if skip_ok else list(default['skip_dirs'])}


UNSHOWN = _valid_unshown(CONFIG.get('unshown'))
REPORTS = _valid_reports(CONFIG.get('reports'))
REPORTS_ON = REPORTS['enabled']
REPORTS_MARKER = REPORTS['marker']
REPORTS_TITLES = tuple(str(t).lower() for t in REPORTS['session_titles'])


def reports_title(project, label=None):
    """The title a supervisor gives to the reports session of `project` (or its subproject `label`)."""
    return REPORTS['session_title'].replace('{project}', scoped_project(project, label))
