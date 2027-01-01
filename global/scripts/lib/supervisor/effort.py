"""Effort that matches the goal (change `proportionate-effort`): the budget of a piece of work, what was spent of it, and
what is said when the two part ways. Nothing here stops a process or raises a permission."""
import re
import statistics

from . import missions, settings, util

CLASSES = ('answer', 'small', 'normal', 'large')
DAMAGE = ('low', 'high')
LEVELS = ('touched', 'full')
BY_KIND = {missions.ANSWER: 'answer', missions.SUPPORT: 'small', missions.FEATURE: 'normal'}
MTOK = 1_000_000
LEARN_FROM, LEARN_LAST = 5, 10
LINE = re.compile(r'^\W*Budget:\s*(\d+)\s*min(?:\W+(\d+(?:\.\d+)?)\s*Mtok)?(?:\W+check\s+(touched|full))?', re.I | re.M)


def configured(name):
    """(minutes, tokens) the configuration gives the class `name`, or `helper`."""
    return int(settings.effort('classes', name, 'minutes')), int(settings.effort('classes', name, 'mtok') * MTOK)


def default(key, name):
    """(minutes, tokens, where they come from): the median of the last ten of the class once there are five, never under
    half nor over one and a half times the configured value, so that waste does not become the norm."""
    minutes, tokens = configured(name)
    rows = [budget['spent'] for budget in (rec.get('budget') or {} for rec in (missions.all(key) if key else ()))
            if budget.get('size') == name and budget.get('spent')]
    rows = sorted(rows, key=lambda row: str(row.get('at')))[-LEARN_LAST:]
    if len(rows) < LEARN_FROM:
        return minutes, tokens, 'default'

    def median(field, base):
        return int(min(max(statistics.median(util.num(row.get(field)) or 0 for row in rows), base * 0.5), base * 1.5))

    return median('minutes', minutes), median('tokens', tokens), 'learned'


def new(key, kind, size=None, damage=None, check=None, why=None, by=missions.ROOT):
    """The budget a mission is opened with. What is above the default of its kind needs a reason."""
    by_kind = BY_KIND.get(kind, 'small')
    size, damage = size or by_kind, damage or 'low'
    level = check or ('full' if damage == 'high' else 'touched')
    if damage == 'high' and level != 'full':
        _refuse('with `--damage high` the check is `full`; it is not lowered')
    if not why and CLASSES.index(size) > CLASSES.index(by_kind):
        _refuse(f'`--size {size}` is above `{by_kind}`, the class of this mission: say why with `--why`')
    if not why and level == 'full' and damage != 'high':
        _refuse(f'`--check full` is above the level of class `{size}` with damage {damage}, which is `touched`: '
                'say why with `--why`')
    minutes, tokens, origin = default(key, size)
    return {'size': size, 'damage': damage, 'check': level, 'minutes': minutes, 'tokens': tokens,
            'since': util.now_iso(), 'from': f'{by}: {util.clip(why)}' if why else origin, 'exits': []}


def _refuse(text):
    raise missions.MissionError(missions.EXIT_REFUSED, text)


def line(budget):
    """The line for the brief of whoever spends it."""
    return (f'Budget: {budget["minutes"]} min, {budget["tokens"] / MTOK:g} Mtok, check {budget["check"]} '
            f'({budget["size"]}, damage {budget["damage"]})')


def from_brief(text):
    """The budget of the `Budget:` line of a launch, as far as it says one; else that of a helper."""
    minutes, tokens = configured('helper')
    found = LINE.search(text or '')
    if not found:
        return {'minutes': minutes, 'tokens': tokens, 'check': 'touched'}
    return {'minutes': int(found[1]), 'tokens': int(float(found[2]) * MTOK) if found[2] else tokens,
            'check': (found[3] or 'touched').lower()}
