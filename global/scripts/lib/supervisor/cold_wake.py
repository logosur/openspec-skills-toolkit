"""Which sessions a wake would start cold (change app-survives-memory-pressure, D6 and D8).

The cold-wake budget is for waking a local app session whose process is gone: that starts a process and a conversation
with a cold cache. A notice to a session that has a process starts nothing, so it neither asks for a grant nor spends one.
One definition serves every caller: `cross-project-message-gate` (a message to a cold session needs a grant), `revive`
and the Remote Control admission (they ask the budget only for the cold ones of their plan).

A session is warm when a record of the CLI registry (`~/.claude/sessions/*.json`, `$SUPERVISOR_SESSIONS_DIR`) names it by
`sessionId` or `hostSessionId` and its process is alive (`census.process_alive`: the pid exists and, when the record
carries `procStart`, started at that time). Everything else is cold. The module only reads.
"""
import os

from . import census


def registry_rows():
    """The CLI registry records, one dict per session file."""
    return census.read_json_files(os.path.join(census.cli_dir(), '*.json'))


def alive(rows):
    """Whether any of the registry records `rows` names a live process."""
    return any(census.process_alive(row) for row in rows)


def matching(rows, ids):
    """The records of `rows` that carry one of `ids` as their CLI or host session id."""
    wanted = {i for i in ids if isinstance(i, str) and i}
    return [row for row in rows if wanted & {row.get('sessionId'), row.get('hostSessionId')}]


def is_cold(ids, rows=None):
    """True when no live process answers to any of `ids`."""
    return not alive(matching(registry_rows() if rows is None else rows, ids))


def cold_only(targets, rows=None):
    """The members of `targets` (session ids) that are cold, in order. The registry is read once."""
    rows = registry_rows() if rows is None else rows
    return [t for t in targets if is_cold([t], rows)]
