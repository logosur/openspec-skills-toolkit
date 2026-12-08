"""The mode decision: a pure function of the reading, the refusal, the current state, the config and the clock
(design D2 and D3). It touches no file, no network and no clock of its own, so every scenario of the spec runs on
synthetic values.

reading  {'usage': dict|None, 'trusted': bool, 'key': str|None, 'at': epoch|None, 'problem': str|None,
          'refusal_answered': bool, 'source': 'cli'|'app-history'|'app-get-usage'|None, 'max_age_s': number|None}
         what reader.read() found; `usage` is the usage answer, `trusted` says it is the app's account, `key` is the
         account's usage-cache key (never a token), `problem` says why there is no trusted reading.
refusal  {'until': epoch, 'what': str} for a refused turn of the app's account that still holds (refusal.py), or None.
         `reading['refusal_answered']` says an answered desktop turn came after the newest refused one.
state    the stored state (missing or corrupt reads as anthropic).
"""
from __future__ import annotations

from datetime import datetime

READING_MAX_AGE_S = 600   # a reading older than this is as good as none (account-switch's USAGE_STALE)
MODES = ('anthropic', 'fallback')


def epoch(value):
    """Epoch seconds of an ISO timestamp with an offset (or a number), or None."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError):
        return None


def number(value, default=0.0):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def window(usage: dict, key: str):
    """The window named `key`: a top-level entry of the usage answer, else an entry of `limits[]` that names it."""
    found = usage.get(key)
    if isinstance(found, dict):
        return found
    for entry in usage.get('limits') or []:
        if isinstance(entry, dict) and key in (entry.get(k) for k in ('type', 'name', 'id', 'kind', 'window')):
            return entry
    return {}


def threshold(cfg: dict, window: str) -> float:
    """The entry threshold of one counted window: its own, else the single threshold."""
    return float((cfg.get('threshold_pct_by_window') or {}).get(window) or cfg['threshold_pct'])


def _flag(value):
    return value if isinstance(value, bool) else None


def _figure(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def extra_summary(usage: dict) -> dict:
    """What the reading says of extra usage: `enabled`, `limit_reached`, `utilization`, `monthly_limit`, each None
    when the answer has no such field. The block is reported, never obeyed: extra usage is billed, not plan."""
    extra = (usage or {}).get('extra_usage')
    extra = extra if isinstance(extra, dict) else {}
    enabled = _flag(extra.get('is_enabled'))
    if enabled is None:
        enabled = _flag(extra.get('enabled'))
    reached = _flag(extra.get('spend_limit_reached'))
    if reached is None:
        reached = _flag(extra.get('limit_reached'))
    utilization = _figure(extra.get('utilization'))
    if utilization is None:
        utilization = _figure(extra.get('percentUsed'))
    return {'enabled': enabled, 'limit_reached': reached, 'utilization': utilization,
            'monthly_limit': _figure(extra.get('monthly_limit'))}


def paid_extra(extra) -> str:
    """'on', 'off' or 'unknown'. A reading whose source kept no extra-usage block is unknown, never off."""
    extra = extra if isinstance(extra, dict) else {}
    enabled = extra.get('enabled')
    return ('on' if enabled else 'off') if isinstance(enabled, bool) else 'unknown'


def figure(value) -> str:
    """A figure as read: no decimals when it has none."""
    return f'{float(value):.10g}'


def extra_text(extra) -> str:
    """The sentence every piece prints about extra usage, with the figures as the answer gives them. No price is
    computed from them."""
    status = paid_extra(extra)
    extra = extra if isinstance(extra, dict) else {}
    if status == 'on':
        text = 'paid extra usage is on: every turn of a session on the plan is billed'
        used = extra.get('utilization')
        if used is not None:
            text += f'; used {figure(used)} % of the extra budget'
        if extra.get('limit_reached'):
            text += '; its limit is reached'
        limit = extra.get('monthly_limit')
        if limit is not None:
            text += f'; limit as returned by the API: {figure(limit)}'
        return text
    if status == 'off':
        return 'paid extra usage is off'
    text = 'paid extra usage is unknown'
    used = extra.get('utilization')
    if used is not None:   # a source may know the use and not whether extra usage is enabled
        text += f'; used {figure(used)} % of the extra budget'
    return text


def counted(usage: dict, cfg: dict, now: float) -> list[dict]:
    """One row per counted window: {window, utilization, resets_at, live}. A window whose reset has passed is spent
    no more (live False, utilization 0); a window without a reset time (the app-history source gives none) is live
    and counts as it is; a window the answer lacks counts as 0."""
    rows = []
    for name in cfg['windows']:
        slot = window(usage, name)
        resets = epoch(slot.get('resets_at'))
        live = resets is None or resets > now
        rows.append({'window': name, 'utilization': number(slot.get('utilization')) if live else 0.0,
                     'raw_utilization': number(slot.get('utilization')), 'resets_at': slot.get('resets_at'),
                     'live': live})
    return rows


def entering(usage: dict, cfg: dict, now: float) -> dict | None:
    """The reason to be in fallback according to the windows, or None. Each window is compared with its own
    threshold; an enabled extra usage, capped or not, no longer cancels the entry (it is billed, not plan)."""
    over = [r for r in counted(usage, cfg, now) if r['live'] and r['raw_utilization'] >= threshold(cfg, r['window'])]
    if not over:
        return None
    top = max(over, key=lambda r: r['raw_utilization'])
    return {'kind': 'window', 'window': top['window'], 'utilization': top['raw_utilization'],
            'resets_at': top['resets_at']}


def recovered(usage: dict, cfg: dict, now: float) -> bool:
    """Every counted window below its own exit threshold (a window that already reset counts as 0)."""
    return all(r['utilization'] < threshold(cfg, r['window']) - cfg['exit_margin_pct']
               for r in counted(usage, cfg, now))


def base_state(state) -> dict:
    st = state if isinstance(state, dict) else {}
    return {'mode': st.get('mode') if st.get('mode') in MODES else 'anthropic',
            'episode': int(number(st.get('episode'))), 'since': st.get('since'), 'reason': st.get('reason'),
            'entered_key': st.get('entered_key'), 'reading_at': st.get('reading_at'),
            'reading_source': st.get('reading_source'), 'reading_summary': st.get('reading_summary'),
            'usage': st.get('usage') if isinstance(st.get('usage'), dict) else None,
            'extra': st.get('extra') if isinstance(st.get('extra'), dict) else None,
            'forced': st.get('forced') if isinstance(st.get('forced'), dict) else None}


def decide(reading, refusal, state, cfg, now) -> dict:
    """The next mode state. `event` is 'enter' or 'exit' on a change, else None; `problem` explains a missing
    trusted reading (status shows it). Forced mode is carried over until it expires and never decides the mode."""
    st = base_state(state)
    forced = st['forced']
    if forced and number(forced.get('until')) <= now:
        forced = None
    out = dict(st, forced=forced, event=None, trusted=False, problem=None,
               usage=st.get('usage'), extra=st.get('extra'))   # the last trusted reading's figures
    reading = reading if isinstance(reading, dict) else {}

    if not cfg.get('enabled') or not (cfg.get('provider') or {}).get('model', '').strip():
        if st['mode'] == 'fallback':
            out.update(mode='anthropic', event='exit')
        out.update(reason={'kind': 'disabled'}, problem='disabled', forced=None if st['mode'] == 'fallback' else forced)
        return out

    usage = reading.get('usage') if isinstance(reading.get('usage'), dict) else None
    at = epoch(reading.get('at'))
    max_age = reading.get('max_age_s')
    max_age = float(max_age) if isinstance(max_age, (int, float)) and not isinstance(max_age, bool) and max_age > 0 \
        else READING_MAX_AGE_S   # a source with its own cadence (app-history) says how old its reading may be
    fresh = usage is not None and at is not None and 0 <= now - at <= max_age
    trusted = bool(reading.get('trusted')) and fresh
    out['trusted'] = trusted
    out['problem'] = None if trusted else (reading.get('problem') or ('no reading' if usage is None else 'stale reading'))
    if trusted:
        out['reading_at'] = at
        out['reading_source'] = reading.get('source') or 'cli'
        top = max(counted(usage, cfg, now), key=lambda r: r['raw_utilization'], default=None)
        out['reading_summary'] = {'window': top['window'], 'utilization': top['raw_utilization']} if top else None
        out['usage'] = {row['window']: row['utilization'] for row in counted(usage, cfg, now)}
        out['extra'] = extra_summary(usage)
    key = reading.get('key')

    refused = refusal if isinstance(refusal, dict) and number(refusal.get('until')) > now else None
    why = None
    if refused:
        why = {'kind': 'refusal', 'window': refused.get('what') or 'five_hour', 'resets_at': refused['until']}
    elif trusted:
        why = entering(usage, cfg, now)

    if st['mode'] == 'anthropic':
        if why:
            out.update(mode='fallback', episode=st['episode'] + 1, since=now, reason=why, entered_key=key,
                       event='enter')
        else:
            kept = ('recovered', 'refusal_cleared')
            out['reason'] = out['reason'] if st['reason'] and st['reason'].get('kind') in kept else None
        return out

    # In fallback. Staying is the default: an unknown or untrusted reading never changes the mode.
    if why:
        return out
    since = number(st['since'], now)
    if isinstance(st['reason'], dict) and st['reason'].get('kind') == 'refusal':
        if trusted and recovered(usage, cfg, now):
            pass   # the readings alone end it, by the ordinary rule below
        else:
            # An episode a refusal started can end without a trusted reading (on a machine whose CLI is logged into
            # another organisation there never is one), unless a trusted reading still puts a window over the
            # threshold. An answered turn after the refusal is the evidence it is over and skips the dwell (D35).
            over = trusted and entering(usage, cfg, now) is not None
            if not over and (now - since >= cfg['min_dwell_s'] or reading.get('refusal_answered')):
                out.update(mode='anthropic', reason={'kind': 'refusal_cleared'}, entered_key=None, event='exit')
            return out
    if not trusted or not recovered(usage, cfg, now):
        return out
    new_account = key is not None and st['entered_key'] is not None and key != st['entered_key']
    if now - since >= cfg['min_dwell_s'] or new_account:
        out.update(mode='anthropic', reason={'kind': 'recovered'}, entered_key=None, event='exit')
    return out
