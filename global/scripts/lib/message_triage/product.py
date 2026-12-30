"""Whether an order changed the product, and whether it has what that asks (MT14)."""
import os
import subprocess

from . import acting, orders, roles, store, votes
from . import version as vers


def is_product(path):
    """A file of a checkout that is not a spec, not session context and not ignored by git."""
    real = os.path.realpath(path)
    root = acting.checkout_of(real)[0]
    if not root:
        return False
    inner = os.path.relpath(real, root)
    if inner.startswith(('openspec' + os.sep, os.path.join('.claude', 'context') + os.sep, '.git' + os.sep)):
        return False
    try:
        ignored = subprocess.run(['git', '-C', root, 'check-ignore', '-q', '--', inner], capture_output=True,
                                 timeout=5, stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
    return not ignored


def candidates(data):
    """The orders a change of the product could still count for."""
    return [one for one in data['messages'] if orders.is_order(one) and one['sender'] != 'other'
            and not one.get('product_changed')]


def changed(data):
    """A product file is about to change: note the orders it counts for. The one recorded last or, with none, the one
    that opened the turn; and every order that had arrived and had no record yet."""
    mine = [one for one in data['messages'] if orders.is_order(one) and one['sender'] != 'other']
    recorded = [one for one in mine if one.get('accepted_at') or one.get('reason_at')]
    target = [max(recorded, key=lambda one: max(one.get('accepted_at', 0), one.get('reason_at', 0)))] if recorded \
        else [one for one in mine if not one.get('middle') and not one.get('turn_over')][:1]
    open_ones = [one for one in mine if not one.get('version') and not one.get('reason') and not one.get('turn_over')]
    for message in target + open_ones:
        message['product_changed'] = True
        if message in open_ones:
            message['change_before_record'] = True
        store.event('product changed', session=data['session'], id=message['id'])


def justified(data, message, cwd):
    """True with an OpenSpec change made for the message, his words for direct, or a vote for direct."""
    change = (message.get('version') or {}).get('change')
    if change and vers.new_for(message, change):
        return True
    if roles.said(data, message)[0] == 'direct':
        return True
    return votes.read(data, cwd, message)[0] == 'direct'


def without_vote(data, cwd):
    """The orders whose product changed as direct with nothing that allows it, after noting the votes that came late."""
    if votes.piece_acts(cwd):
        return []
    out = []
    for message in data['messages']:
        if not message.get('product_changed') or message['sender'] == 'other':
            continue
        if justified(data, message, cwd):
            if message.get('held_vote') and message.get('direct_without_vote'):
                message.update(direct_without_vote=False, vote_after_change=True)
            message.setdefault('direct_without_vote', False)
        else:
            message['direct_without_vote'] = True
            out.append(message)
    return out
