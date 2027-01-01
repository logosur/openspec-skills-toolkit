"""What each slot of the screen has to show, and when to look again. Pure: no clock, no files, no desktop.

Two slots. `decision` has every open matter that needs the developer, in one notice; `news` has the informative ones that
have not come out yet, in one that the desktop removes by itself. One of `low` severity never comes out: something is on
it already, and it is only in the list. GNOME decides a banner with the urgency a notice had
before it was replaced, so a slot knows three operations: APPEAR (a banner), QUIET (the list changes, no banner) and
WITHDRAW. CHECK asks first whether the matters still hold.
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field

from notices import settings
from notices.store import SEVERITIES, end_of, is_decision, is_open, past

DECISION, NEWS = 'decision', 'news'
APPEAR, QUIET, WITHDRAW, CHECK = 'appear', 'quiet', 'withdraw', 'check'
LINES = 4
CHECK_FRESH_S = 20      # an answer this recent is good enough to show the matter


@dataclass
class Slot:
    """What is on the screen: `keys` listed in notice `id` (0: none), and when its last banner was."""
    id: int = 0
    keys: list = field(default_factory=list)
    title: str = ''
    body: str = ''
    critical: bool = False
    appeared_at: float = 0.0
    lost: bool = False      # closed by a restart of the service: put back without a banner
    versions: dict = field(default_factory=dict)    # key -> `changed_at` of what the notice says


@dataclass
class View:
    items: list
    now: float
    present: bool
    present_since: float
    slots: dict
    cfg: dict
    away_s: float = 0.0                             # how long the absence before `present_since` was
    checked: dict = field(default_factory=dict)     # key -> when its check last answered
    answered: set = field(default_factory=set)      # keys whose check answered in the round that is under way
    frozen: bool = False                            # an explanation is being prepared: the decision slot is not ours


@dataclass
class Op:
    slot: str
    kind: str
    keys: list = field(default_factory=list)        # CHECK: the matters to ask about; else those of the notice
    title: str = ''
    body: str = ''
    critical: bool = False


def held_by(item, items, cfg, now):
    """The matter that keeps `item` off the screen, `mute`, or None."""
    if any(fnmatch.fnmatchcase(item['key'], p) for p in cfg['mute']):
        return 'mute'
    for cause, held in settings.inhibitions(cfg):
        if any(fnmatch.fnmatchcase(item['key'], p) for p in held):
            for other in items:
                if other['key'] != item['key'] and is_open(other, now) and fnmatch.fnmatchcase(other['key'], cause):
                    return other['key']
    return None


def order(items):
    return sorted(items, key=lambda i: (-SEVERITIES.index(i['severity']), i['changed_at'], i['key']))


def _groups(items):
    """[(what, [which one])]: the matters whose titles say the same before a colon, together."""
    groups = {}
    for item in items:
        what, colon, which = item['title'].partition(': ')
        groups.setdefault((what, '') if colon else (what, item['key']), []).append(which)
    return [(what, which) for (what, _), which in groups.items()]


def _names(which, cfg):
    more = [settings.say(cfg, 'more', n=len(which) - LINES)] if len(which) > LINES else []
    return ', '.join([*which[:LINES], *more])


def content(items, cfg, slot, earlier=0) -> tuple[str, str]:
    """Title and text of the notice for these matters, in order."""
    extra = settings.say(cfg, 'earlier_one' if earlier == 1 else 'earlier', n=earlier) if earlier else ''
    if len(items) == 1:
        return items[0]['title'], '\n'.join(filter(None, [items[0]['text'], extra]))
    groups = _groups(items)
    if len(groups) == 1:
        what, which = groups[0]
        return what, '\n'.join(filter(None, [_names(which, cfg), extra]))
    lines = [settings.say(cfg, 'line', title=': '.join(filter(None, [what, _names(which, cfg)]))) for what, which in groups[:LINES]]
    if len(groups) > LINES:
        lines.append(settings.say(cfg, 'more', n=sum(len(which) for _, which in groups[LINES:])))
    title = settings.say(cfg, 'many' if slot == DECISION else 'news', n=len(items))
    return title, '\n'.join(filter(None, [*lines, extra]))


def _ready_at(fresh, view):
    """When the matters that wait have been grouped long enough, the return to the desk included."""
    high = any(i['severity'] == 'high' for i in fresh)
    wait = view.cfg['group_wait_high_s' if high else 'group_wait_s']
    return max(min(past(i['changed_at'], view.now) for i in fresh) + wait, past(view.present_since, view.now) + view.cfg['return_wait_s']), high


def _unchecked(items, view, max_age):
    """The matters to ask about. An answer of the round under way is good however long the others take."""
    return [i['key'] for i in items if i.get('check') and i['key'] not in view.answered
            and view.now - past(view.checked.get(i['key'], 0), view.now) >= max_age]


def _decisions(view, usable, later):
    slot, cfg = view.slots[DECISION], view.cfg
    decisions = [i for i in usable if is_decision(i)]
    unseen = order([i for i in decisions if not i['seen_at']])
    earlier = sum(1 for i in decisions if i['seen_at'] and not i.get('left_at'))
    back = view.away_s >= cfg['reappear_after_s']
    new = [i for i in unseen if not i['shown_at'] or back and i['shown_at'] < view.present_since]
    # what left the screen without an answer (it was held, or over and back) comes out again, but never ahead of its turn
    fresh = new + [i for i in unseen if i not in new and i['key'] not in slot.keys]
    joining = unseen
    if fresh:
        at, high = _ready_at(fresh, view)
        if not view.present or view.now < at:
            joining = [i for i in unseen if i not in fresh or i['key'] in slot.keys]
            if view.present:
                later(at)
        else:
            free = past(slot.appeared_at, view.now) + cfg['group_interval_s']
            if _high(new) or view.now >= free:
                stale = _unchecked(unseen if _high(new) else decisions, view, CHECK_FRESH_S)   # an urgent one waits for no seen one
                if stale:
                    return Op(DECISION, CHECK, stale)
                title, body = content(unseen, cfg, DECISION, earlier)
                return Op(DECISION, APPEAR, [i['key'] for i in unseen], title, body, high or _high(unseen))
            later(free)
    if not slot.id and not slot.lost:
        return None
    if not joining:
        return Op(DECISION, WITHDRAW)
    title, body = content(joining, cfg, DECISION, earlier)
    if slot.lost or (title, body) != (slot.title, slot.body):
        return Op(DECISION, QUIET, [i['key'] for i in joining], title, body, slot.critical and _high(joining))
    counted = [i for i in decisions if i.get('check') and (i['seen_at'] or i in joining)]
    if view.present and counted:
        stale = _unchecked(counted, view, cfg['recheck_s'])
        if stale:
            return Op(DECISION, CHECK, stale)
        later(min(past(view.checked.get(i['key'], 0), view.now) for i in counted) + cfg['recheck_s'])
    return None


def _high(items):
    return any(i['severity'] == 'high' for i in items)


def _news(view, usable, later):
    slot, cfg = view.slots[NEWS], view.cfg
    alive = {i['key']: i for i in view.items if is_open(i, view.now)}
    if slot.id and not any(k in alive for k in slot.keys):
        return Op(NEWS, WITHDRAW)
    if slot.id:
        ends = [alive[k]['expires_at'] for k in slot.keys if k in alive]
        if None not in ends:
            later(max(ends))
    fresh = order([i for i in usable if not is_decision(i) and not i['shown_at']])
    if not fresh or not view.present:
        return None
    at, high = _ready_at(fresh, view)
    at = at if high else max(at, past(slot.appeared_at, view.now) + cfg['group_interval_s'])
    if view.now < at:
        later(at)
        return None
    stale = _unchecked(fresh, view, CHECK_FRESH_S)
    if stale:
        return Op(NEWS, CHECK, stale)
    title, body = content(fresh, cfg, NEWS)
    return Op(NEWS, APPEAR, [i['key'] for i in fresh], title, body)


def plan(view: View) -> tuple[list[Op], float | None]:
    """The operations to do now, at most one for each slot, and when to look again if nothing happens before."""
    times = []
    for item in view.items:
        if is_open(item, view.now) and item['severity'] != 'low':
            shown = any(item['key'] in s.keys for s in view.slots.values())
            if end_of(item) is not None and (shown or not item['shown_at']):
                times.append(end_of(item))
            if item.get('back_at'):
                times.append(item['back_at'])
    usable = [i for i in view.items if is_open(i, view.now) and i['severity'] != 'low' and not held_by(i, view.items, view.cfg, view.now)]
    ops = [None if view.frozen else _decisions(view, usable, times.append), _news(view, usable, times.append)]
    return [op for op in ops if op], min((t for t in times if t > view.now), default=None)


def why(item, view: View) -> str:
    """One word and its detail: why this matter is or is not on the screen now."""
    if not is_open(item, view.now):
        return 'resolved' if item.get('ended_at') else 'expired'
    holder = held_by(item, view.items, view.cfg, view.now)
    if holder:
        return 'muted' if holder == 'mute' else f'held by {holder}'
    if item['severity'] == 'low':
        return 'only in the list'
    for slot in view.slots.values():
        if slot.id and item['key'] in slot.keys:
            return 'on screen'
    if item['seen_at']:
        return 'seen'
    if item['shown_at'] and not is_decision(item):
        return 'shown'
    return 'grouping' if view.present else 'waiting for the return'
