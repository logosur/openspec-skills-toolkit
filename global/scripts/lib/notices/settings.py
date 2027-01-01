"""The `notices` config piece and the folder where the matters live."""
from __future__ import annotations

import os
import re

import toolkit_config

DEFAULTS = {
    'app_name': 'Claude', 'icon': '',
    'group_wait_s': 30, 'group_wait_high_s': 5, 'group_interval_s': 300, 'repeat_s': 14400, 'flap_s': 600,
    'news_ttl_s': 600, 'routine_ttl_s': 43200, 'stray_ttl_s': 172800,
    'presence_idle_s': 180, 'return_wait_s': 3, 'reappear_after_s': 1800, 'recheck_s': 300,
    'explain_model': 'sonnet', 'explain_effort': 'low', 'explain_timeout_s': 45,
    'session_dir': '', 'session_keep_h': 24, 'language': 'Spanish', 'claude': 'claude',
    'app_sessions': '~/.config/Claude/claude-code-sessions/*/*/local_*.json',
    'checks': [], 'commands': [], 'inhibit': [], 'mute': [], 'texts': {},
}
TEXTS = {
    'many': '{n} matters need your decision', 'news': '{n} news', 'line': '• {title}', 'more': 'and {n} more',
    'earlier_one': 'and an earlier one you already saw', 'earlier': 'and {n} earlier ones you already saw',
    'preparing_title': 'Preparing the explanation…', 'preparing_text': 'It will open in the app in a few seconds.',
    'solved_title': 'Already solved', 'solved_text': 'There is nothing to do.',
    'not_opened_title': 'The explanation could not be opened', 'not_opened_text': 'Press to try again.',
    'action_failed_title': 'It did not work: {label}', 'action_failed_text': 'To run it by hand: {command}',
    'direct_hint': 'To see it explained: ~/.claude/scripts/notice open', 'session_title': 'Notice: {title}',
    'request': 'Explain what happened and what I have to decide.',
    'draft': 'Explain this and help me decide. The data of the notice:',
    'mend': 'Look at it and put it right', 'mend_effect': 'This session finds out what is wrong and mends it; what needs your permission it asks here.',
    'leave': 'Leave it as it is', 'leave_effect': 'Nothing is touched, and you are not told again unless it changes.',
}


def state_dir() -> str:
    return os.path.expanduser(os.environ.get('NOTICES_HOME') or '~/.claude/state/notices')


def load() -> dict:
    cfg = toolkit_config.load_checked('notices', DEFAULTS)
    cfg['texts'] = {k: cfg['texts'][k] if isinstance(cfg['texts'].get(k), str) and cfg['texts'][k].strip() else v
                    for k, v in TEXTS.items()}
    cfg['session_dir'] = os.path.expanduser(cfg['session_dir'] or os.path.join(state_dir(), 'explanations'))
    return cfg


def inhibitions(cfg) -> list[tuple[str, list[str]]]:
    """`"while => hold hold"` lines as (pattern, [patterns]); a line of another shape is left out."""
    rules = []
    for line in cfg['inhibit']:
        left, arrow, right = line.partition('=>')
        if arrow and len(left.split()) == 1 and right.split():
            rules.append((left.strip(), right.split()))
    return rules


def say(cfg, name, **values) -> str:
    """One configured text. A placeholder the override misspelled stays as it is instead of breaking a notice."""
    return re.sub(r'\{(\w+)\}', lambda m: str(values.get(m.group(1), m.group(0))), cfg['texts'][name])
