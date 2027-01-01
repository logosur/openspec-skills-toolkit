#!/usr/bin/env python3
"""Second part of the hook `recovery-hold` (design D22): for a held session, whether the conversation is cold, whether
the prompt is a wake that the gate of costs let go, and the keeping of what is blocked. It reads on stdin what the first
part made of the event and prints `{"pass": bool, "context": str}`. Any failure leaves the first part to decide: what is
not typed is blocked, and what is typed has passed already."""
import fcntl
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import resume_cost  # noqa: E402
import toolkit_config  # noqa: E402

GRANTED = ('GRANT', 'GRANT below threshold')     # those of resume_ledger, which this does not load
KEPT = 20
HEAD = 500
GRANT_S = 300
TAIL = 524288
MESSAGE = ('Another Claude session sent a message', '<cross-session-message')


def tail(path):
    with open(path, 'rb') as fh:
        fh.seek(max(0, os.path.getsize(path) - TAIL))
        return fh.read().decode('utf-8', 'replace').splitlines()


def answered_since(path, since):
    """Whether the transcript has an answer of the model after `since`; an error of the API is not one."""
    for line in tail(path) if path and os.path.exists(path) else []:
        if '"assistant"' not in line:
            continue
        try:
            record = json.loads(line)
            model = (record.get('message') or {}).get('model')
            if record.get('type') != 'assistant' or record.get('isApiErrorMessage') or model == '<synthetic>':
                continue
            if datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).timestamp() > since:
                return True
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return False


def gate_off():
    """The gate of costs is turned off, as its readable configuration says. One that cannot be read is not off."""
    values = toolkit_config.load('resume-approval', {})
    return bool(values) and not values.get('enabled')


def granted(hold, ids, now):
    """The time of a yes of the gate for this session, newer than the hold, fresh and not used yet; or None."""
    try:
        lines = tail(os.path.join(resume_cost.state_dir(), 'decisions.log'))
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
            if (row.get('target') in ids and row.get('verdict') in GRANTED and not row.get('peek')
                    and row['at'] > hold['since'] and 0 <= now - row['at'] <= GRANT_S
                    and row['at'] not in hold.get('used', [])):
                return row['at']
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def tagged(text, tag):
    start = text.find(f'<{tag}>')
    end = text.find(f'</{tag}>', start + 1)
    return text[start + len(tag) + 2:end].strip() if 0 <= start < end else ''


def notice(text, now):
    kind = text[1:text.find('>')].split()[0] if text.startswith('<') and '>' in text else 'text'
    return {'kind': kind, 'id': tagged(text, 'task-id'), 'at': now, 'state': tagged(text, 'status'),
            'output': tagged(text, 'output-file'), 'head': text[:HEAD]}


def line_of(one):
    said = ' '.join(filter(None, [one.get('kind'), one.get('id'), one.get('state'), one.get('output')]))
    return f'- {time.strftime("%H:%M", time.localtime(one.get("at") or 0))} {said}'


def context_of(hold):
    if not hold.get('notices'):
        return None
    lines = ['Held while this session was being recovered (they opened no turn):']
    lines += [line_of(one) for one in hold['notices']]
    if hold.get('more'):
        lines.append(f'(and {hold["more"]} more)')
    return '\n'.join(lines)


def save(path, hold):
    part = f'{path}.{os.getpid()}'
    with open(part, 'w', encoding='utf-8') as fh:
        json.dump(hold, fh)
    os.replace(part, path)


def decide(path, ask):
    """(pass, line, context)."""
    now, text, typed = ask['at'], ask['text'], ask['typed']
    with open(path, encoding='utf-8') as fh:
        hold = json.load(fh)
    if gate_off():
        return True, 'gate-off', None
    payload = ask['payload']
    if answered_since(payload.get('transcript_path'), hold['since']):
        return True, 'answered', None
    last, then, here = hold.get('answered'), hold.get('process'), ask.get('process')
    gone = bool(then and here) and [str(one) for one in then] != [str(one) for one in here]
    if last is not None and not gone and now - last < resume_cost.load()['stale_after_min'] * 60:
        return True, 'warm', None
    if not typed and text.startswith(MESSAGE):
        with open(f'{path}.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with open(path, encoding='utf-8') as fh:
                hold = json.load(fh)
            at = granted(hold, {hold.get('session'), payload.get('session_id')} - {None}, now)
            if at is not None:
                hold['used'] = hold.get('used', []) + [at]
                save(path, hold)
                return True, 'granted', context_of(hold)
    if typed:
        return True, ask['line'], context_of(hold)
    try:
        with open(f'{path}.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with open(path, encoding='utf-8') as fh:
                hold = json.load(fh)
            if len(hold.setdefault('notices', [])) < KEPT:
                hold['notices'].append(notice(text, now))
            else:
                hold['more'] = hold.get('more', 0) + 1
            save(path, hold)
    except (OSError, ValueError):
        pass                                        # it is blocked all the same; step 2 saved what was running
    return False, ask['line'], None


def main():
    path = sys.argv[1]
    ask = json.load(sys.stdin)
    passed, line, context = decide(path, ask)
    try:
        with open(path[:-len('.json')] + '.log', 'a', encoding='utf-8') as fh:
            fh.write(json.dumps({'at': ask['at'], 'line': line, 'passed': passed, 'second': True}) + '\n')
    except OSError:
        pass
    print(json.dumps({'pass': passed, 'context': context}))


if __name__ == '__main__':
    main()
