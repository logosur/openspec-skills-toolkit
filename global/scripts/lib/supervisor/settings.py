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
    'supervisor_revive_valid_s': 1800,
    'api_host': 'api.anthropic.com',
    'apierr_max_wakes_per_run': 6,
    'apierr_window_h': 24,
    'presence_min': 20,
    'dialog_presence_min': 0,
    'fresh_min': 3,
    'queued_reannounce_min': 120,
    'slotheld_reannounce_min': 120,
    'all_idle_backoff_max_min': 120,
    'nowake_min': 20,
    'skill_reload_after_min': 15,
    'app_sessions_dir': '~/.config/Claude/claude-code-sessions',
    'questions_session_titles': ['sesión de preguntas', 'preguntas de la supervisión', 'buzón de preguntas'],
    'questions_session_title': 'Sesión de preguntas de {project}',
    'closer_session_titles': ['cierre de sesiones de'],
    'supervisor_session_title': 'Supervisora de {project}',
    'closer_session_title': 'Cierre de sesiones de {project}',
    'worker_session_title': '{project} · {task}',
    'remote_previous_suffix': ' (conexión anterior)',
    'titles_sync': True,
    'remote_control_always': False,
    'rc_off_grace_min': 30,
    'actions_manual_only': False,
    'actions_exempt_paths': [],
    'skill_file': '~/.claude/skills/supervisa-sesiones/SKILL.md',
    'guard_section': '## Motivo de la guardia',
    'skill_anchors': ['## Prohibido', '## §0', '## Nunca parada', '$L backlog', '$L wait-closer',
                      '--no-work', 'en español', 'reference/cambios.md'],
    'skill_lint_roots': [],
    'reload_globs': ['~/.claude/skills/*/SKILL.md', '~/.claude/skills/*/reference/*.md', '~/.claude/rules/*.md',
                     '~/.claude/scripts/supervisor-lock', '~/.claude/scripts/lib/supervisor/*.py'],
    'deploy_rule': 'despliegue-y-limites-duros.md',
    'deploy_preauthorised': False,
    'excluded_projects': [],
    'archive_preauthorised': False,
    'decision_criterion': 'la opción mejor fundada en lo documentado (ante la duda, la más reversible)',
    'subprojects': {},
    'recycle': {
        'enabled': False,
        'roles': ['questions', 'closer', 'supervisor'],
        'fresh_base_tokens': 97000,
        'pickup_tokens': {'supervisor': 20000, 'questions': 3000, 'closer': 3000, 'child': 10000},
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
        'max_context_tokens': 200000,
        'stop_blocks_max': 2,
        'baton_path': '',
        'baton_max_bytes': 8192,
        'baton_registry_max_age_min': 30,
    },
}
CONFIG = _load_config('supervision', DEFAULTS)

# markers of automatic messages (the first one also tells an automatic turn from the developer's)
ACCOUNT_SWITCH_MARKER = CONFIG['account_switch_marker']
REVIVE_MARKER = CONFIG['supervisor_revive_marker']
REVIVE_VALID_S = CONFIG['supervisor_revive_valid_s']   # how long a revive plan lets its marker through
# the API server `revive` must reach (its name must resolve) before it wakes a session that a connection error cut
API_HOST = CONFIG['api_host']

# presence: minutes of the developer's input that count as "here", and how fresh a message alone allows a question
PRESENCE_MIN = CONFIG['presence_min']
FRESH_MIN = CONFIG['fresh_min']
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
# the watchdog and `beat` keep the titles in line on their own when this is on (`supervisor-lock titles` always works)
TITLES_SYNC = CONFIG['titles_sync']

# Remote Control always on for the sessions of a supervision of an active project (`rc`, the signal RCOFF and the Stop
# gate). Off by default: the toolkit knows no project's policy. `rc_off_grace_min`: minutes a session may stay off before
# its supervisor is told.
RC_ALWAYS = CONFIG['remote_control_always']
RC_OFF_GRACE_MIN = _positive('rc_off_grace_min')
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
# what a skill reload covers: a change to any of these files after a supervisor last loaded the skill is an update it
# has not read (the message gate lets a reload order through for it, and `beat --skill-seen` asks for a newer load)
RELOAD_GLOBS = tuple(CONFIG['reload_globs'])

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

    `max_context_tokens` accepts 0 (T7 off), unlike the positive-only keys; a wrong `enabled` means off."""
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
        elif key in ('max_context_tokens', 'max_age_h', 'rotation_usage_pct'):
            out[key] = value if _is_number(value) and value >= 0 else default
        else:
            out[key] = value if _is_number(value) and value > 0 else default
    return out


RECYCLE = recycle_config()
