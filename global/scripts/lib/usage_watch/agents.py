"""The orchestration metrics of design D4: how many subagents, how they are packed and what the advisor cost.

Everything is computed from the store only (`Data`), for a window that ends at the clock, and nothing is written. The
per-agent records (`records`) are shared with the `subagent-churn` rule, which restricts them to one session and to
its last 24 hours. A subagent's first prompt comes from `sessions.json` (module collect), never from the findings.
"""
from __future__ import annotations

import re
import statistics
from collections import defaultdict
from datetime import datetime

from . import config as C
from .data import TOKENS, Data, price_of

try:
    from toolkit_config import load as _load_piece
except ImportError:
    def _load_piece(piece, defaults=None):
        return dict(defaults or {})

DAY = 86400
GATE_PIECE, CAP_KEY = 'agent-model-gate', 'advisor_max_per_day'
INPUT_SIDE = ('in', 'cw5', 'cw1h', 'cr')   # what a first call loads: no output tokens
WORD = re.compile(r'\w{3,}')


def words(text: str) -> frozenset:
    return frozenset(WORD.findall(text.lower()))


def jaccard(a: frozenset, b: frozenset) -> float:
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def local_day(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime('%Y-%m-%d')


def advisor_cap(cfg: dict) -> int:
    """The advisor cap, from one source: the `agent-model-gate` piece (its own value, 1 while its `austerity` is on);
    only without a usable piece value does the usage-watch key apply. No hook enforces it (the client does not fire
    PreToolUse for the server-side advisor), so usage-watch measures it: the `advisor-excess` rule and the `agents`
    report both read it here."""
    piece = _load_piece(GATE_PIECE, {})
    installed = piece.get(CAP_KEY)
    cap = installed if isinstance(installed, int) and not isinstance(installed, bool) and installed >= 1 else cfg[CAP_KEY]
    return min(cap, 1) if piece.get('austerity') is True else cap


def records(d: Data, cfg: dict, start: float, end: float, project: str | None = None,
            session: str | None = None) -> list[dict]:
    """One record per subagent whose first stored call is in [start, end], with the D4 flags set.

    `short`, `relaunch` and `unknown` apply to non-panel agents only; the reference of a re-launch is another non-panel
    agent of the same window and session.
    """
    panel = re.compile(cfg['panel_pattern'])
    by_agent = defaultdict(list)
    for c in d.calls:
        if c['kind'] == 'subagent' and c.get('agent') and (session is None or c['session'] == session):
            by_agent[(c['session'], c['agent'])].append(c)
    out = []
    for (sid, agent), calls in by_agent.items():
        first = calls[0]['ts']
        if not start <= first <= end or (project is not None and d.session(sid)['project'] != project):
            continue
        meta = ((d.sessions_meta.get(sid) or {}).get('agents') or {}).get(agent) or {}
        desc, prompt = meta.get('description') or '', meta.get('first_prompt') or ''
        out.append({'session': sid, 'agent': agent, 'first_ts': first, 'calls': calls, 'description': desc,
                    'prompt': prompt, 'panel': bool(panel.search(desc)),
                    'tools': sum(len(c.get('tools') or []) for c in calls), 'short': False, 'relaunch': False,
                    'unknown': False})
    _flag(out, cfg)
    return out


def _flag(recs: list[dict], cfg: dict) -> None:
    by_session = defaultdict(list)
    for r in recs:
        if not r['panel']:
            r['short'] = r['tools'] <= cfg['short_agent_max_tools']
            r['unknown'] = not r['prompt'].strip()
            by_session[r['session']].append(r)
    low, high, similar = cfg['relaunch_min_gap_s'], cfg['relaunch_max_gap_s'], cfg['relaunch_similarity']
    for agents in by_session.values():
        known = sorted((r for r in agents if not r['unknown']), key=lambda r: (r['first_ts'], r['agent']))
        sets = {r['agent']: words(r['prompt']) for r in known}
        for i, later in enumerate(known):
            for earlier in known[:i]:
                if low < later['first_ts'] - earlier['first_ts'] <= high \
                        and jaccard(sets[earlier['agent']], sets[later['agent']]) >= similar:
                    later['relaunch'] = True
                    break


def _input_units(call: dict, prices: dict) -> float:
    weights = price_of(call.get('model') or '', prices)
    if weights is None:
        return 0.0
    return sum(int(call.get(k) or 0) * w for k, w in zip(TOKENS, weights) if k in INPUT_SIDE) / 1e6


def _share(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def report(cfg: dict, now_ts: float, start: float, project: str | None = None, data: Data | None = None) -> dict:
    d = data or Data(cfg, now_ts)
    recs = records(d, cfg, start, now_ts, project)
    nonpanel = [r for r in recs if not r['panel']]
    day_pairs = {(r['session'], local_day(r['first_ts'])) for r in nonpanel}
    in_window = [c for c in d.calls if start <= c['ts'] <= now_ts
                 and (project is None or d.session(c['session'])['project'] == project)]
    units = {kind: round(sum(c['units'] for c in in_window if c['kind'] == kind), 4)
             for kind in ('main', 'subagent', 'advisor')}
    total = sum(units.values())
    firsts = [r['calls'][0] for r in recs]
    first_units = round(sum(_input_units(c, cfg['prices']) for c in firsts), 4)
    cap = advisor_cap(cfg)
    per_day = defaultdict(int)
    for c in in_window:
        if c['kind'] == 'advisor':
            per_day[(c['session'], local_day(c['ts']))] += 1
    advisor_calls = sum(per_day.values())
    short, relaunch = sum(r['short'] for r in nonpanel), sum(r['relaunch'] for r in nonpanel)
    return {
        'window': {'start': C.iso(start), 'end': C.iso(now_ts), 'days': round((now_ts - start) / DAY, 4)},
        'project': project,
        'subagents': len(recs),
        'panel_members': len(recs) - len(nonpanel),
        'nonpanel': len(nonpanel),
        'sessions_with_subagents': len({r['session'] for r in recs}),
        'active_session_days': len(day_pairs),
        'launches_per_session_day': round(len(nonpanel) / len(day_pairs), 4) if day_pairs else 0,
        'short': short,
        'short_share': _share(short, len(nonpanel)),
        'relaunch': relaunch,
        'relaunch_share': _share(relaunch, len(nonpanel)),
        'relaunch_unknown': sum(r['unknown'] for r in nonpanel),
        'first_call_ctx_median': statistics.median(c['ctx'] for c in firsts) if firsts else 0,
        'first_call_units': first_units,
        'first_call_share': _share(first_units, units['subagent']),
        'units': dict(units, subagent_share=_share(units['subagent'], total),
                      advisor_share=_share(units['advisor'], total)),
        'advisor': {'calls': advisor_calls, 'session_days': len(per_day),
                    'per_session_day': round(advisor_calls / len(per_day), 4) if per_day else 0,
                    'over_cap': sum(1 for n in per_day.values() if n > cap), 'cap': cap},
    }


def flatten(rep: dict, prefix: str = '') -> list[str]:
    """One `name: value` line per field, nested names joined with a dot."""
    lines = []
    for key, value in rep.items():
        name = f'{prefix}{key}'
        if isinstance(value, dict):
            lines += flatten(value, name + '.')
        else:
            lines.append(f'{name}: {value}')
    return lines
