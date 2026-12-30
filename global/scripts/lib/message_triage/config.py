"""The configuration of the piece, with every value brought into its range: a wrong one never widens a wait."""
import datetime
import math
import os

from toolkit_config import load as load_piece

PIECE = 'message-triage'
MAX_TOTAL_S = 25      # of one reading; no hook waits for it
DEFAULTS = {'enabled': False, 'mode': 'observe', 'total_s': 20,
            'models': ['claude-haiku-5-5', 'claude-sonnet-5-6'], 'show_understanding': 'voice',
            'max_usd_per_day': 3, 'review_after': '', 'ledger_command': []}
MODES = ('observe', 'act')
SHOW = ('voice', 'always', 'never')


def _seconds(value, default, most):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return default
    return min(value, most)


def _strings(value):
    return isinstance(value, list) and all(isinstance(one, str) and one.strip() for one in value)


def load():
    raw = load_piece(PIECE, DEFAULTS)
    cfg = dict(DEFAULTS)
    cfg['enabled'] = raw.get('enabled') is True
    cfg['mode'] = raw.get('mode') if raw.get('mode') in MODES else 'observe'
    cfg['total_s'] = _seconds(raw.get('total_s'), DEFAULTS['total_s'], MAX_TOTAL_S)
    models = raw.get('models')
    if _strings(models) and len(models) == 2:
        cfg['models'] = list(models)
    cfg['show_understanding'] = raw.get('show_understanding') if raw.get('show_understanding') in SHOW else 'voice'
    bound = raw.get('max_usd_per_day')
    if not isinstance(bound, bool) and isinstance(bound, (int, float)) and math.isfinite(bound) and bound >= 0:
        cfg['max_usd_per_day'] = bound
    cfg['review_after'] = raw.get('review_after') if isinstance(raw.get('review_after'), str) else ''
    command = raw.get('ledger_command')
    cfg['ledger_command'] = [os.path.expanduser(one) for one in command] if _strings(command) else []
    return cfg


def effective_mode(cfg):
    """'act' only when the configured models and texts have a measure that met the bar (MT19), else 'observe'."""
    if cfg['mode'] != 'act':
        return 'observe'
    if cfg.get('forced'):                  # what made it hold was taken away without him (see owner)
        return 'act'
    from . import prompts, store
    measured = store.read_json(os.path.join(store.root(), 'measure.json'), {})
    ok = isinstance(measured, dict) and measured.get('passed') is True \
        and measured.get('fingerprint') == prompts.fingerprint(cfg['models'])
    return 'act' if ok else 'observe'


def past_review(cfg, today=None):
    try:
        limit = datetime.date.fromisoformat(cfg['review_after'])
    except ValueError:
        return False
    return (today or datetime.date.today()) > limit
