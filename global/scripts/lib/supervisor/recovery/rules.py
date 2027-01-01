"""What an examination finds, what an answer of the application means and whether an attempt succeeded (R1, R3, R5, R6 of
supervisor-recovery; design D4 to D7). Functions of their arguments: nothing is read or written here and the time is given.
Moments are epoch seconds; limits are the ones of `limits`."""
import re

DAY_S = 86400
HELPER_FRESH_MIN = 14
DEFAULTS = {'gap_min': 60, 'day_max': 3, 'moving_min': 8, 'result_min': 15, 'tell_by_min': 45, 'stop_proof_s': 60,
            'step_max_min': 15, 'owed_max_min': 15, 'act_max_min': 30}

# the findings that tell the owner, and those that are only looked at again
TOLD = ('unreadable', 'person', 'act-too-long', 'refused', 'budget')
LOOK_AGAIN = ('usage-limit', 'service-down', 'owner-here', 'handover', 'working')
# what an examination needs to know; one that is not given was not read
NEEDED = ('ordered', 'unreadable', 'step_after_row', 'same_process', 'in_turn', 'usage', 'service', 'person',
          'owner_wrote_at', 'presence_s', 'handover', 'acts', 'tests_in_limit', 'helper_step_at', 'refused', 'another',
          'budget')
NOT_COUNTED = ('not-executed', 'not-stopped', 'went-on', 'lapsed')  # outcomes that spend nothing of the day


def limits(config):
    """The limits of `recovery`: each key a positive integer, else the shipped one."""
    given = config if isinstance(config, dict) else {}
    return {name: value if type(value) is int and value > 0 else shipped
            for name, shipped in DEFAULTS.items() for value in (given.get(name),)}


def _acting(acts, now, lim):
    longest = max((now - act['since'] for act in acts), default=None)
    if longest is None:
        return None
    return 'act-too-long' if longest > lim['act_max_min'] * 60 else 'working'


def finding(facts, lim, now):
    """The first finding that holds, in the order of design D4; `hung` when none does. None for a row that is not of
    silence: there is no turn to stop."""
    if (facts.get('row') or {}).get('reason') != 'quiet':
        return None
    if facts.get('ordered'):
        return 'quiet-ordered'
    if any(name not in facts for name in NEEDED) or facts['unreadable']:
        return 'unreadable'
    if facts['step_after_row'] or not facts['same_process'] or not facts['in_turn']:
        return 'went-on'
    if facts['usage'] is not True:
        return 'usage-limit'
    if facts['service'] is not True:
        return 'service-down'
    if facts['person']:
        return 'person'
    wrote = facts['owner_wrote_at']
    if wrote is not None and now - wrote < facts['presence_s']:
        return 'owner-here'
    if facts['handover']:
        return 'handover'
    acting = _acting(facts['acts'], now, lim)
    if acting:
        return acting
    helper = facts['helper_step_at']
    if facts['tests_in_limit'] or helper is not None and now - helper < HELPER_FRESH_MIN * 60:
        return 'working'
    if facts['refused']:
        return 'refused'
    if facts['another']:
        return 'another-first'
    if facts['budget'].get('blocked'):
        return 'budget'
    return 'hung'


def budget(attempts, now, lim, rearmed=None):
    """{'blocked': None | 'gap' | 'day', 'nth': which of the day the next one would be} for the attempts of one project,
    each {'at', 'outcome'}. `rearmed`: when the owner ordered it open again."""
    recent = [one for one in attempts if now - one['at'] < DAY_S and one['at'] > (rearmed or 0)
              and one.get('outcome') not in ('went-on', 'lapsed')]
    counted = [one for one in recent if one.get('outcome') not in NOT_COUNTED]
    blocked = None
    if len(counted) >= lim['day_max']:
        blocked = 'day'
    elif any(now - one['at'] < lim['gap_min'] * 60 for one in recent):
        blocked = 'gap'
    return {'blocked': blocked, 'nth': len(counted) + 1}


# ----------------------------------------------------------------------------------------------------------- the stop

_ANSWERS = (    # the words of the application, looked for in this order
    ('not-stopped', r'waiting for (a )?(person|the user|user|input)|permission|user typed|typed (message|by)'),
    ('went-on', r'\bidle\b|at rest|not running|still starting|\barchived\b|left alone'),
    ('not-executed', r'\berror\b|fail|timed? ?out|denied|not allowed|could not'),
    ('stopped', r'\b(stopped|interrupted)\b'),
)


def answer_outcome(text):
    """What the answer of `stop_session` says: `stopped`, `went-on`, `not-stopped`, `not-executed` or `unknown`."""
    said = str(text or '').lower()
    return next((outcome for outcome, words in _ANSWERS if re.search(words, said)), 'unknown')


def stop_verdict(answer, ended, waited_s, lim):
    """How the stop ended, from what was answered and what the machine shows (`ended`: True, False or None when it cannot
    be read); None while the proof may still come. The machine counts more than the answer."""
    if answer in ('went-on', 'not-stopped'):
        return answer
    if ended is True:
        return 'stopped'
    if answer == 'not-executed':
        return 'not-executed'
    if ended is None or answer == 'unknown':
        return 'unknown'
    return 'not-executed' if waited_s >= lim['stop_proof_s'] else None


# ------------------------------------------------------------------------------------------------------ what is owed

def held(now):
    """(cause, when he is told: `now` or `late`) of what holds the message of a stopped supervisor, or None. This is the
    whole list (design D5). `now`: ordered, gate (`go`, `wait`, `handoff`, `no`, None when it cannot be read), cold,
    usage, service, memory, account_switch."""
    if now.get('ordered'):
        return now['ordered'], 'now'
    gate = now.get('gate')
    if gate == 'wait':
        return 'approval', 'now'
    if gate == 'handoff' and now.get('cold'):
        return 'handoff', 'now'
    if gate == 'no':
        return 'refused', 'now'
    if gate not in ('go', 'handoff'):
        return 'approval-unread', 'late'
    for name, cause in (('usage', 'usage'), ('service', 'service'), ('memory', 'memory')):
        if now.get(name) is not True:
            return cause, 'late'
    return ('account-switch', 'late') if now.get('account_switch') else None


# ----------------------------------------------------------------------------------------------------------- success

_SUPERVISION = re.compile(r'supervisor-lock\s+(wait|beat|acquire|reclaim|census)\b')


def own_step(command):
    """False for an order that only serves the supervision itself: the watcher, the heartbeat, the lock, the census."""
    return not _SUPERVISION.search(str(command or ''))


def success(seen, now, lim):
    """`recovered`, `still`, `no-result` or None while it is too soon (design D6). `seen`: sent_at, product_at,
    own_step_at, turn_ended, watcher, alarm_rows, movable_order, saved_open. What is not known is not fulfilled."""
    sent = seen['sent_at']
    if seen.get('product_at') is not None and seen['product_at'] > sent:
        return 'recovered'
    if (seen.get('turn_ended') and seen.get('watcher') and seen.get('alarm_rows') == 0
            and seen.get('movable_order') is False and seen.get('saved_open') == 0):
        return 'recovered'
    own = seen.get('own_step_at')
    if now - max(sent, own or sent) >= lim['moving_min'] * 60:
        return 'still'
    return 'no-result' if now - sent >= lim['result_min'] * 60 else None


def tell_due(last_step, now, lim, outcome, told):
    """The clock of the timer: the owner hears of every attempt not recovered whose last step is `tell_by_min` old, once."""
    return outcome != 'recovered' and not told and now - last_step >= lim['tell_by_min'] * 60
