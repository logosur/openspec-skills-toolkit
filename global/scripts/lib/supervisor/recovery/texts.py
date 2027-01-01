"""The message a stopped supervisor gets and the notices to the owner (design D5, D6). Functions of their arguments."""
MAX_CHARS = 2500
_NOTICES = {
    'still': 'The supervisor was stopped and sent its message, and it has not moved.',
    'no-result': 'The supervisor moves after the recovery but there is no result yet.',
    'not-executed': 'The supervisor did not stop: the turn that hangs is still there.',
    'not-stopped': 'The supervisor could not be stopped: a person is expected there, or it holds a typed message.',
    'unknown': 'The recovery of the supervisor could not be told: the answer was not understood.',
    'false-stop': 'The supervisor was working when it was stopped. It got its message.',
    'held': 'The supervisor is stopped and its message waits ({cause}).',
    'unasked': 'A held supervisor woke without your yes and read {cause} tokens: nothing is stopped until the probe passes again.',
    'unheld': 'The supervisor is hung and is not stopped: {cause}.',
    'budget': 'The supervisor is silent and there are no more attempts for today.',
    'person': 'The supervisor is silent: it waits for you, in a dialog or a permission.',
    'act-too-long': 'The supervisor is silent behind a command that takes too long: {command}.',
    'refused': 'The supervisor is silent and you refused to have it woken.',
    'unreadable': 'The supervisor is silent and what is needed to recover it could not be read.',
    'late': 'The supervisor has been silent for {minutes} min: its recovery is not proven yet.',
    'second': 'The supervisor hung a second time today and is being recovered again.',
    'third': 'The supervisor hung a third time today: it is recovered, and somebody should find the cause.',
}


def _name(project):
    return str(project or '?').rstrip('/').rsplit('/', 1)[-1]


def notice(what, project, detail):
    """(title, text) of one notice; `detail` may give `cause`, `command` and `minutes`."""
    filled = {'cause': detail.get('cause') or '?', 'command': detail.get('command') or '?',
              'minutes': detail.get('minutes') or '?'}
    return f'Hung supervisor: {_name(project)}', _NOTICES[what].format(**filled)


def _lists(attempt):
    saved = attempt.get('saved') or {}
    running = ([f'the order that was open: {saved["open_order"]}'] if saved.get('open_order') else []) \
        + [f'command: {one}' for one in saved.get('commands') or ()] \
        + [f'helper: {one}' for one in saved.get('helpers') or ()]
    changed = [f'changed in {checkout}: {", ".join(files)}'
               for checkout, files in (saved.get('changed') or {}).items() if files]
    return [('Rows of your project in alarm', list(saved.get('alarms') or ())),
            ('Running when you were stopped', running),
            ('Git left open', list(saved.get('git_open') or ()) + changed),
            ('Ended since', list(saved.get('notices') or ())),
            ('Notices held since you were stopped', list(attempt.get('kept') or ()))]


def _head(attempt, now, marker):
    minutes = int((now - (attempt.get('last_step') or attempt.get('at') or now)) // 60)
    doing = (attempt.get('saved') or {}).get('open_order')
    return (f'{marker} The recovery task stopped your turn, not the developer. You had given no step for '
            f'{minutes} min{f", waiting in: {str(doing)[:120]}" if doing else ""}.')


def _foot(attempt):
    late = ' Only what was scheduled before the stop is held.' if attempt.get('first_schedule_only') else ''
    return (f'Go on now: take a census, set your watcher and continue your work. Everything saved: '
            f'`supervisor-lock recover --show {attempt["id"]}`.{late}')


def message(attempt, now, marker):
    """At most MAX_CHARS characters, behind the marker that the gates know; what does not fit is counted."""
    head, foot = _head(attempt, now, marker), _foot(attempt)
    lines, left = [], 0
    room = MAX_CHARS - len(head) - len(foot) - 60
    for title, entries in _lists(attempt):
        for position, entry in enumerate(entries):
            line = f'- {str(entry)[:200]}'
            block = line if position else f'{title}:\n{line}'
            if len(block) + 1 > room:
                left += len(entries) - position
                break
            lines.append(block)
            room -= len(block) + 1
    if left:
        lines.append(f'(and {left} more)')
    return '\n'.join([head, *lines, foot])


def show(attempt, now, marker):
    """Everything kept of an attempt, uncut."""
    blocks = [f'{title}:\n' + '\n'.join(f'- {entry}' for entry in entries)
              for title, entries in _lists(attempt) if entries]
    return '\n'.join([_head(attempt, now, marker), *blocks, _foot(attempt)])
