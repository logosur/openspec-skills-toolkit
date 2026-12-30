"""The vote on how an order is worked, read by program from the transcripts of the agents (MT29; D5)."""
import json
import os
import re
import time

from . import source

DEFAULT, FEWEST, MOST = 3, 3, 5
_VOTE = re.compile(r'VOTE:\s*(direct|feature)\s*$')

BRIEF = """You vote on how one order of a developer is worked. Open no file and run nothing: decide from the words below.

The order, word for word:
<<<
{literal}
>>>

Feature: a change in what the product or its agents can do, must do or are told to do, whatever its size.
Direct (a small fix): something that exists does what it was meant to do, or a text, a style or a value changes, and
nobody has to learn or obey anything new.
Between the two, a doubt is a feature.

Give your reason in two lines at most and make the last line exactly "VOTE: direct" or "VOTE: feature".
({agents} voters, order {mid})"""


def brief(data, message, agents=None):
    """The fixed text for the voters of an order. Asked again, the first one again, so nobody shops for a number."""
    if not message.get('brief'):
        n = min(MOST, max(FEWEST, agents or DEFAULT))
        message['brief'] = {'n': n, 'at': time.time(), 'text': BRIEF.format(
            literal=message['text'], agents=n, mid=f'{data["session"][:8]}.{message["id"]}')}
    return message['brief']['text']


def _transcript_of_agent(path):
    """(first instruction, when it was given, last answer) of a subagent. No instruction when it was sent a second one:
    a voter that can be talked to afterwards says what the session wants."""
    from supervisor import human_turns, util
    first, stamp, last = None, 0, ''
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict):
                    continue
                kind = record.get('type')
                if kind == 'attachment' and (record.get('attachment') or {}).get('type') == 'queued_command':
                    return None, 0, ''
                if kind == 'user':
                    said = human_turns.strip_reminders(source.text_of(record)).strip()
                    if first is None:
                        first = source.clean(source.text_of(record)).strip()
                        stamp = util.parse_ts(record.get('timestamp') or '') or 0
                    elif said:                          # a tool result has no text of its own
                        return None, 0, ''
                elif kind == 'assistant':
                    said = source.text_of(record).strip()
                    last = said or last
    except OSError:
        pass
    return first, stamp, last


def read(sid, cwd, message):
    """(result, the agents counted): the result is 'direct', 'feature', or None when nobody voted on this order."""
    asked = message.get('brief')
    if not asked:
        return None, []
    from supervisor import transcripts
    cast = []
    for path in transcripts.session_files(sid, cwd)[1]:
        first, stamp, last = _transcript_of_agent(path)
        if first == asked['text'].strip() and stamp >= message['at'] - 1:
            cast.append((stamp, os.path.getmtime(path), os.path.basename(path)[:-len('.jsonl')], last))
    cast = sorted(cast)[:asked['n']]            # the first ones only: more agents until it comes out count for nothing
    if not cast:
        return None, []
    votes = [found.group(1) for found in (_VOTE.search(one[3]) for one in cast) if found]
    direct = votes.count('direct')
    result = 'direct' if len(votes) >= FEWEST and direct * 2 > len(votes) else 'feature'
    return result, [one[2] for one in cast]


def piece_acts(cwd):
    """True where the control of `feature-or-fix-by-vote` acts: then it asks for the vote, and this piece does not."""
    try:
        from supervisor import vote
        return bool(vote.acts_in(cwd))
    except Exception:
        return False
