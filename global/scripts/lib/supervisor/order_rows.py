"""One row for each order of the developer (supervision-hierarchy, H47).

A row is his literal words and the date of the message that had them, in `<home>/orders/<key>/o-<hash of the words>.json`:
the same words are one row. What carries it and how far it got are read each time, never written:

  installed     every mission of the order has its work in the commit that is installed
  in a branch   some of it is committed
  specified     a mission of it has a carrier or the folder of its change, and no commit yet
  nobody        none of the above
  not known     something it depends on cannot be read

The installed commit is the one the install record of the toolkit names, when this repository has it, else the one in its
`.deployed-commit`.
"""
import glob
import hashlib
import json
import os
import time

from . import human_turns, mission_progress, missions, transcripts, util, work_steps

INSTALLED, BRANCH, SPECIFIED, NOBODY, UNKNOWN = 'installed', 'in a branch', 'specified', 'nobody', 'not known'


def words_of(text):
    return ' '.join(str(text).split())


def said_at(words, sessions, since=0):
    """The time of the newest message the developer typed in one of these sessions that has these words, or None. Raises
    OSError when a transcript cannot be read."""
    words, newest = words_of(words), None
    for one in sessions:
        for path in glob.glob(os.path.join(transcripts.projects_dir(), '*', glob.escape(one) + '.jsonl')):
            with open(path, 'rb') as fh:
                for line in fh:
                    if b'"human"' not in line and b'humanTurn' not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(rec, dict) or not human_turns.proven_human_input(rec) or not human_turns._typed(rec):
                        continue
                    at = util.parse_ts(rec.get('timestamp'))
                    if at is not None and at >= since and words in words_of(human_turns.human_text(rec)):
                        newest = max(newest or 0, at)
    return newest


# ---------------------------------------------------------------------------------------------------------------- rows

def _folder(key):
    return os.path.join(util.home(), 'orders', key)


def _path(key, row_id):
    return os.path.join(_folder(key), row_id + '.json')


def row_id(words):
    return 'o-' + hashlib.sha256(words_of(words).encode()).hexdigest()[:8]


def _write(key, row):
    os.makedirs(_folder(key), exist_ok=True)
    path = _path(key, row['id'])
    with open(f'{path}.{os.getpid()}.tmp', 'w', encoding='utf-8') as fh:
        json.dump(row, fh, ensure_ascii=False)
    os.replace(f'{path}.{os.getpid()}.tmp', path)


def get(key, one):
    """The row, None when there is none, MissionError when it cannot be read."""
    try:
        with open(_path(key, one), encoding='utf-8') as fh:
            row = json.load(fh)
        return {'id': row['id'], 'words': str(row['words']), 'date': row['date'], 'accepted': row.get('accepted')}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise missions.MissionError(missions.EXIT_STORE, f'the row {one} cannot be read: {exc}') from None


def add(key, words, at):
    one = row_id(words)
    row = get(key, one)
    if row is None:
        row = {'id': one, 'words': words_of(words), 'date': time.strftime('%Y-%m-%d', time.localtime(at)), 'accepted': None}
        _write(key, row)
    return row


def ids(key):
    return sorted(os.path.basename(path)[:-len('.json')] for path in glob.glob(os.path.join(_folder(key), 'o-*.json')))


# --------------------------------------------------------------------------------------------------------------- state

def _of_order(mission):
    source = mission.get('source') or {}
    return words_of(source.get('ref')) if source.get('kind') == 'order' else None


def carriers_of(key, row):
    return [rec for rec in missions.all(key) if _of_order(rec) in (row['id'], row['words'])]


def without_row(key, rows):
    """Missions of an order of his of which no row has the words."""
    known = {name for row in rows for name in (row['id'], row['words'])}
    return [rec for rec in missions.all(key) if _of_order(rec) is not None and _of_order(rec) not in known]


def _installed_commit(repo):
    named = []
    record = util.read_json(os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'),
                                         'toolkit', 'installed.json'))
    if isinstance(record, dict):
        named.append(record.get('toolkit_version'))
    try:
        with open(os.path.join(repo, '.deployed-commit'), encoding='utf-8') as fh:
            named.append(fh.read(200).strip())
    except OSError:
        pass
    for one in named:
        if isinstance(one, str) and one and not one.startswith('-'):
            found = work_steps.git(repo, 'rev-parse', '--verify', '-q', one + '^{commit}', ok=(0, 1))
            if found and found.strip():
                return found.strip()
    return None


def _contained(repo, commit, installed):
    out = work_steps.git(repo, 'rev-list', '--count', f'{installed}..{commit}')
    if out is None:
        raise mission_progress.Unreadable('git rev-list failed')
    return out.strip() == '0'


def _specified(mission):
    if mission.get('state') in (missions.OPEN, missions.DONE) and (missions.carrier_of(mission)
                                                                    or missions.pending_of(mission)):
        return True
    return mission_progress.has_change(mission)


def state(key, carried):
    """The state of an order from the missions that carry it."""
    if missions.damaged(key):                   # a record that cannot be read may be one more of them
        return UNKNOWN
    try:
        live = [(rec, mission_progress.code_of(rec)) for rec in carried]
        live = [(rec, code) for rec, code in live if code or rec.get('state') != missions.CLOSED]
        if any(code for _rec, code in live):
            there = []
            for rec, code in live:
                installed = code and _installed_commit(rec.get('repo'))
                there.append(bool(installed) and _contained(rec['repo'], code, installed))
            return INSTALLED if all(there) else BRANCH
        return SPECIFIED if any(_specified(rec) for rec, _code in live) else NOBODY
    except Exception as exc:        # pylint: disable=broad-except  # what cannot be read is not known
        util.hook_log('hook-errors.log', f'order state not read: {type(exc).__name__}: {exc}')
        return UNKNOWN


def last_progress(carried):
    return max((str((rec.get('progress') or {}).get('at') or '') for rec in carried), default='') or '-'


def _authors(carried):
    """Every session that has written for the order: a carrier, a former one, or the host of a subagent that did."""
    out = set()
    for rec in carried:
        for one in [*rec.get('past_carriers', []), rec.get('carrier') or {}, rec.get('pending') or {}]:
            out.update(value for value in (one.get('id'), one.get('host')) if value)
    return out


def accept(key, one, sessions):
    row = get(key, one)
    if row is None:
        raise missions.MissionError(missions.EXIT_USAGE, f'there is no order {one}: `mission orders` lists them')
    if missions.damaged(key):
        raise missions.MissionError(missions.EXIT_STORE, 'a mission record cannot be read: who wrote this is not known')
    if not sessions:
        raise missions.MissionError(missions.EXIT_REFUSED, 'nobody can tell which session this is')
    if _authors(carriers_of(key, row)) & set(sessions):
        raise missions.MissionError(missions.EXIT_REFUSED, 'this session wrote part of it: somebody who did not accepts it')
    row['accepted'] = {'by': sessions[0], 'at': util.now_iso()}
    _write(key, row)
    return row
