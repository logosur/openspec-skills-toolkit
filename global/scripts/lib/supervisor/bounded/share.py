"""Whether the limits speak, and the records from which that is decided (R16, D15)."""
import os

from .. import settings, util

RULE = 1                        # the version of the rule whose records are checked


def folder():
    return os.path.join(util.home(), 'reviews', 'limits')


def speaks():
    """True when the setting asks for the notices and the check passed for this version of the rule. The setting alone
    never switches them on."""
    passed = util.read_json(os.path.join(folder(), 'passed.json'), {})
    return settings.CONFIG['limits_mode'] == 'on' and isinstance(passed, dict) and passed.get('rule') == RULE


def step(session, task, shadow, view, gone, now):
    pass


def ended(session, rec, found, how, code, at, now):
    pass


def case(session, rec, found, now):
    pass


def told(session, items, now):
    pass
