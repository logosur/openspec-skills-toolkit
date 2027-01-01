"""The file of a held session (design D22), one for each CLI session: written in step 3, before the stop, and read by the
hook `recovery-hold`. It says when the model answered last, when step 3 began, what the session scheduled for itself and
what was blocked since. The timer removes it once the model has answered again."""
import fcntl
import json
import os
import re

from .. import transcripts, util

# A mark the application changes for another text when it arrives, as `<<autonomous-loop>>`: it cannot be compared.
MARK = re.compile(r'^\s*<<[^<>]+>>\s*$')


def folder():
    return os.path.join(util.home(), 'recovery', 'holds')


def path(cli):
    return os.path.join(folder(), f'{cli}.json')


def read(cli):
    """The hold of `cli`; None without one or when it cannot be read."""
    found = util.read_json(path(cli), None)
    return found if isinstance(found, dict) else None


def change(cli, edit):
    """Edit the hold of `cli` under the lock the hook uses. OSError when it cannot be written."""
    os.makedirs(folder(), exist_ok=True)
    with open(f'{path(cli)}.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read(cli)
        util.write_json_atomic(path(cli), edit(data))


def scheduled(cli):
    """The prompts the session scheduled for itself, cancelled ones too; None when its transcript cannot be read whole."""
    found = transcripts.session_files(cli, '')[0]
    if not found:
        return None
    prompts = []
    try:
        with open(found, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if 'ScheduleWakeup' not in line and 'CronCreate' not in line:
                    continue
                content = (json.loads(line).get('message') or {}).get('content')
                prompts += [str((block.get('input') or {}).get('prompt') or '') for block in content
                            if isinstance(block, dict) and block.get('type') == 'tool_use'
                            and block.get('name') in ('ScheduleWakeup', 'CronCreate')] if isinstance(content, list) else []
    except (OSError, ValueError, AttributeError):
        return None
    return prompts


def kept(cli):
    """One line for each notice blocked since the stop."""
    data = read(cli) or {}
    lines = [' '.join(filter(None, [one.get('kind'), one.get('id'), one.get('state'), one.get('output')]))
             for one in data.get('notices') or ()]
    if data.get('more'):
        lines.append(f'(and {data["more"]} more)')
    return lines


def find(session):
    """The CLI ids held under `session`, a CLI id or an app id."""
    try:
        names = [name[:-len('.json')] for name in os.listdir(folder()) if name.endswith('.json')]
    except OSError:
        return []
    return [cli for cli in names if session in (cli, (read(cli) or {}).get('session'))]


def release(cli):
    for gone in (path(cli), f'{path(cli)}.lock', path(cli)[:-len('.json')] + '.log'):
        try:
            os.remove(gone)
        except OSError:
            pass
