"""The `usage-watch` config piece: generic defaults, shape checks and the clock.

Top-level keys go through `toolkit_config.load_checked` (a value of the wrong shape keeps the default). It checks only
the top-level type, so the nested values are checked here entry by entry (design § Configuration).
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone

try:
    from toolkit_config import load_checked as _load_checked
except ImportError:  # no helper, or one older than load_checked: the code's defaults
    def _load_checked(piece, defaults):
        return dict(defaults)

PIECE = 'usage-watch'

DEFAULT_PROPOSALS = {
    'loop': {'proposal': 'Look at why this session repeats itself and stop the loop.',
             'undo': 'Nothing to undo: the session is only looked at.'},
    'empty-wakes': {'proposal': 'Make the watcher of this session wake it less often, or only when there is work.',
                    'undo': 'Restore the previous wake-up rule.'},
    'role-model': {'proposal': 'Run this session on the cheaper model its role calls for.',
                   'undo': 'Set the session back to its previous model.'},
    'expensive-subagents': {'proposal': 'Turn on agent-model-gate, so subagents need an explicit cheaper model or a reason.',
                            'undo': 'Set agent-model-gate enabled back to false.'},
    'advisor-excess': {'proposal': 'Turn on agent-model-gate, which keeps subagents on explicit cheaper models (the advisor cap itself is only measured here: no hook can enforce it).',
                       'undo': 'Set agent-model-gate enabled back to false.'},
    'large-context': {'proposal': 'Recycle this session before compacting it, by clearing it and handing a short baton to the fresh context: it keeps a large context for many calls.',
                      'undo': 'Nothing to undo.'},
    'idle-rewrite': {'proposal': 'Keep this session busy or let it end: each wake-up after a long pause rewrites its cache.',
                     'undo': 'Restore the previous schedule.'},
    'pace': {'proposal': 'Look at why usage here is far above its own normal pace.',
             'undo': 'Nothing to undo: the scope is only looked at.'},
    'expensive-automation': {'proposal': 'Run this session, which mostly answers automatic notices, on the cheaper model.',
                             'undo': 'Set the session back to its previous model.'},
    'subagent-churn': {'proposal': 'Look at how this session launches subagents: re-launched work and short lookups '
                                   'are cheaper as one agent per piece, or done by the session itself.',
                       'undo': 'Nothing to undo: the session is only looked at.'},
    # Grouped findings (one per rule and project, a note for the project's supervisor): the fix lives in the project's
    # recurring or finished sessions, never in one session's model.
    'loop-group': {'proposal': 'Look at why the automatic sessions of this project repeat themselves and stop the loop at its source.',
                   'undo': 'Nothing to undo: the sessions are only looked at.'},
    'empty-wakes-group': {'proposal': 'Make the watchers of this project wake their sessions less often, or only when there is work.',
                          'undo': 'Restore the previous wake-up rules.'},
    'role-model-group': {'proposal': "Run this project's automatic sessions of that role on the cheaper model.",
                         'undo': 'Set those sessions back to their previous model.'},
    'large-context-group': {'proposal': 'Recycle the sessions of this project that keep a large context for many calls before compacting them, by clearing each and handing a short baton to the fresh context.',
                            'undo': 'Nothing to undo.'},
    'idle-rewrite-group': {'proposal': 'Keep the sessions of this project busy or let them end: each wake-up after a long pause rewrites the cache.',
                           'undo': 'Restore the previous schedules.'},
    'subagent-churn-group': {'proposal': 'Look at how the sessions of this project launch subagents: pack the work of one '
                                         'piece into one agent and do short lookups in the session itself.',
                             'undo': 'Nothing to undo: the sessions are only looked at.'},
    'expensive-automation-group': {'proposal': "Run this project's sessions that mostly answer automatic notices on the cheaper model.",
                                   'undo': 'Set those sessions back to their previous model.'},
}

DEFAULT_LABELS = {
    'title': 'Usage watch',
    'by_session': 'By session',
    'by_project': 'By project',
    'by_model': 'By model',
    'by_origin': 'By origin',
    'findings': 'Findings',
    'minor': 'Minor findings, below the materiality floor',
    'saving': 'saving per day',
    'units': 'units',
    'none': 'Nothing to show.',
    'unpriced': 'Models with no price',
    'change': 'Change made if you authorise it',
}

# Every value is provisional and generic: none is a figure observed on a particular machine.
DEFAULTS = {
    'projects_dir': '~/.claude/projects',
    'app_sessions_dir': '~/.config/Claude/claude-code-sessions',
    'supervisor_home': '~/.claude/supervisor',
    'state_dir': '~/.claude/state/usage-watch',
    'page_path': '~/.claude/state/usage-watch/usage.html',
    'page_refresh_s': 300,
    'retention_days': 15,
    # Reading the transcripts: chunk size, and the most bytes of one file counted per run (0 = no cap), so a first run
    # on a long history catches up over several ticks instead of loading it whole.
    'read_chunk_bytes': 8388608,
    'max_bytes_per_file_tick': 134217728,
    # `MemoryHigh=` of the timer's service (a soft limit that throttles, never kills; `MemoryMax=` is never set).
    'service_memory_high': '1G',
    # model-id regex -> weights per million tokens: input, cache write 5 min, cache write 1 h, cache read, output.
    # One generic entry, relative weights only, until the override sets real ones.
    'prices': {'.': [1, 1.25, 2, 0.1, 5]},
    'unit_label': 'units',
    'expensive_model_pattern': 'opus|fable',
    'escalation_mark_pattern': r'\[opus: [^\]]+\]',
    'panel_pattern': '^Panel',
    'cheap_roles': ['questions', 'closer', 'usage', 'routine'],
    'cheap_model': 'sonnet',
    'origin_text_prefixes': {'<task-notification>': 'task'},
    'loop_same_text_min': 5,
    'loop_same_call_min': 6,
    'loop_window_min': 30,
    'empty_wakes_min_per_day': 24,
    'empty_wake_max_calls': 1,
    'empty_wake_max_output': 300,
    'role_model_min_share': 0.5,
    'expensive_subagents_min': 2,
    'advisor_max_per_day': 4,
    # Subagent orchestration (the `agents` report and the `subagent-churn` rule): a short agent makes at most
    # `short_agent_max_tools` tool calls; an agent re-launches earlier work when a sibling of its session started
    # between `relaunch_min_gap_s` and `relaunch_max_gap_s` before and the word overlap of their first prompts is at
    # least `relaunch_similarity`; a session is flagged at `churn_relaunch_min` re-launches or `churn_short_min` short
    # agents in 24 hours.
    'short_agent_max_tools': 5,
    'relaunch_similarity': 0.6,
    'relaunch_min_gap_s': 300,
    'relaunch_max_gap_s': 21600,
    'churn_relaunch_min': 3,
    'churn_short_min': 3,
    'large_context_calls': 20,
    'large_context_tokens': 150000,
    'idle_rewrite_gap_s': 3600,
    'idle_rewrite_min_context': 50000,
    'idle_rewrite_fraction': 0.5,
    'idle_rewrite_min_count': 3,
    'pace_factor': 3,
    'pace_min_units': 20,
    'pace_baseline_days': 7,
    'pace_sustainable_window_h': 6,
    'pace_sustainable_share': 1.5,
    'automation_min_share': 0.6,
    'measure_window_h': 24,
    'weekly_budget_units': 0,
    'week_start_weekday': 0,
    'week_start_hour': 0,
    'pace_amber_ratio': 0.8,
    'timer_interval_min': 15,
    'order_text': '',
    'no_default': 'Leave it as it is',
    'authorize_answers': ['apply'],
    'authorize_hint': 'Answer "apply" to authorise this change (anything you write after the word is kept as your note); any other answer leaves it as it is.',
    'ticket_ttl_s': 900,
    # What reaches the developer: a finding worth less than the floor is stored as `minor` and never asked; session
    # findings of the same rule and project fold into one when at least `group_min_sessions` exist (or the session is a
    # routine or not live); at most `max_open_questions` findings wait for an answer at once.
    'min_saving_units_per_day': 0,
    'min_saving_share': 0.01,
    'session_active_window_h': 48,
    'group_min_sessions': 3,
    'pace_dedupe_share': 0.8,
    'max_open_questions': 4,
    'proposals': DEFAULT_PROPOSALS,
    'labels': DEFAULT_LABELS,
}

PATTERN_KEYS = ('expensive_model_pattern', 'escalation_mark_pattern', 'panel_pattern')


def _compiles(text) -> bool:
    try:
        re.compile(text)
        return True
    except (re.error, TypeError):
        return False


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def clean_prices(value) -> dict:
    """Valid entries only; the default table when none is valid."""
    out = {}
    if isinstance(value, dict):
        for pattern, weights in value.items():
            if (isinstance(pattern, str) and _compiles(pattern) and isinstance(weights, list) and len(weights) == 5
                    and all(_number(w) for w in weights)):
                out[pattern] = [float(w) for w in weights]
    return out or {k: [float(w) for w in v] for k, v in DEFAULTS['prices'].items()}


def _clean_texts(value, defaults, nested_keys=None) -> dict:
    out = {}
    for key, default in defaults.items():
        entry = value.get(key) if isinstance(value, dict) else None
        if nested_keys:
            ok = (isinstance(entry, dict) and all(isinstance(entry.get(k), str) and entry[k].strip() for k in nested_keys))
            out[key] = {k: entry[k] for k in nested_keys} if ok else dict(default)
        else:
            out[key] = entry if isinstance(entry, str) and entry.strip() else default
    return out


def load() -> dict:
    cfg = _load_checked(PIECE, DEFAULTS)
    cfg['prices'] = clean_prices(cfg.get('prices'))
    for key in PATTERN_KEYS:
        if not _compiles(cfg[key]):
            cfg[key] = DEFAULTS[key]
    cfg['proposals'] = _clean_texts(cfg.get('proposals'), DEFAULT_PROPOSALS, ('proposal', 'undo'))
    cfg['labels'] = _clean_texts(cfg.get('labels'), DEFAULT_LABELS)
    prefixes = cfg.get('origin_text_prefixes')
    cfg['origin_text_prefixes'] = ({k: v for k, v in prefixes.items() if isinstance(k, str) and k and isinstance(v, str)}
                                   if isinstance(prefixes, dict) else dict(DEFAULTS['origin_text_prefixes']))
    if not (isinstance(cfg['week_start_weekday'], int) and 0 <= cfg['week_start_weekday'] <= 6):
        cfg['week_start_weekday'] = DEFAULTS['week_start_weekday']
    if not (isinstance(cfg['week_start_hour'], int) and 0 <= cfg['week_start_hour'] <= 23):
        cfg['week_start_hour'] = DEFAULTS['week_start_hour']
    _clean_orchestration(cfg)
    return cfg


def _int(value, low=0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= low


def _clean_orchestration(cfg: dict) -> None:
    """Range checks of the subagent orchestration keys (design D8); a bad value keeps its default."""
    for key, low in (('read_chunk_bytes', 1), ('max_bytes_per_file_tick', 0),
                     ('short_agent_max_tools', 0), ('relaunch_min_gap_s', 0), ('relaunch_max_gap_s', 0),
                     ('churn_relaunch_min', 1), ('churn_short_min', 1)):
        if not _int(cfg[key], low):
            cfg[key] = DEFAULTS[key]
    if not (isinstance(cfg['service_memory_high'], str)
            and re.fullmatch(r'\d+[KMGT]?|\d{1,3}%|infinity', cfg['service_memory_high'])):
        cfg['service_memory_high'] = DEFAULTS['service_memory_high']
    sim = cfg['relaunch_similarity']
    if isinstance(sim, bool) or not isinstance(sim, (int, float)) or not 0 < sim <= 1:
        cfg['relaunch_similarity'] = DEFAULTS['relaunch_similarity']
    if cfg['relaunch_max_gap_s'] <= cfg['relaunch_min_gap_s']:
        cfg['relaunch_min_gap_s'] = DEFAULTS['relaunch_min_gap_s']
        cfg['relaunch_max_gap_s'] = DEFAULTS['relaunch_max_gap_s']


def path(cfg: dict, key: str) -> str:
    return os.path.expanduser(cfg[key])


def supervisor_home(cfg: dict) -> str:
    return os.path.expanduser(os.environ.get('SUPERVISOR_LOCK_HOME') or cfg['supervisor_home'])


def parse_time(value) -> float | None:
    """Epoch seconds from an ISO-8601 string (Z or offset; naive = UTC) or a number; None when unreadable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        return float(text)
    except ValueError:
        pass
    try:
        stamp = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.timestamp()


def now(explicit=None) -> float:
    """--now, else USAGE_WATCH_NOW, else the clock."""
    for value in (explicit, os.environ.get('USAGE_WATCH_NOW')):
        if value:
            parsed = parse_time(value)
            if parsed is not None:
                return parsed
    return time.time()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
