"""The gate of the list of requests (order-ledger D22): with each message of his, the list; before a change of the
product, whether it may begin; at the end of a turn, what was moved and what the text answers.

Asked before the other two controls of hooks/supervised-skills-gate, and it does not ask whether the session is outside
the roles: the owner of a lock is outside those and gets most of his messages. Out are only the sessions he does not
write in. It acts in the projects with a supervision, where `rollout.acts` says so, and fails open. Standard library only.
"""
import json
import os
import re
import time

from . import child_skills, util

CONTROL = 'order-ledger'
READ_S = 2        # the reading of one call, the rest at the next one (order-ledger D11)
EVERY_S = 60      # with a tool and nothing new of his, the ledger is read at most this often
HALFWAY = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply')
FINISHING = re.compile(r'^\s*git(\s+-C\s+\S+)?\s+(merge|rebase|cherry-pick|revert)\s+--(continue|abort|skip|quit)\s*$')


def _anywhere():
    """False while the control is listed in no project and proven nowhere: then nothing else is loaded."""
    from . import rollout
    one = rollout.states()[0].get(CONTROL) or {}
    return bool(one.get('state') == 'proven' or one.get('projects') or rollout.listed(CONTROL))


def _watched(cwd):
    """(checkout, its supervision locks) where the list is asked in this folder, else None."""
    if not isinstance(cwd, str) or not os.path.isdir(cwd) or not child_skills.lock_names() or not _anywhere():
        return None
    from . import lock as lock_mod, projects, rollout  # local: lock imports modules that import callers of this one
    try:
        checkout = projects.resolve(cwd)['checkout']
    except SystemExit:
        return None
    locks = [one for one in lock_mod.all_lock_files()
             if one.get('checkout') == checkout and lock_mod.lock_still_supervises(one)]
    return (checkout, locks) if locks and rollout.acts(CONTROL, checkout) else None


def _scope(payload):
    """(folder, session) when the list is asked of this session, else None."""
    session, cwd = payload.get('session_id'), payload.get('cwd')
    found = _watched(cwd) if session else None
    if not found or child_skills.headless():
        return None
    helper = child_skills._helper(child_skills._row(session, cwd), found[1])[0]
    return None if helper in ('closer', 'reports') else (cwd, session)


def _archiving(payload):
    """The denial of archiving a session that still owes him an answer, or ''. Also for the closing session."""
    given = payload.get('tool_input') or {}
    target = given.get('session_id')
    if target in (None, '', 'self'):
        target = payload.get('session_id')
    from . import order_ledger as ledger, refusal, unshown
    found = _watched(unshown.target_cwd(payload))
    block = ledger.closing_block(found[0], target) if found and target else ''
    if not block:
        return ''
    return refusal.deny_output(refusal.refusal(CONTROL, f'No se puede archivar {target}: {block}. Contéstalas o, si ya '
                                                        'lo están, anótalo con `supervisor-lock orders answering`.'))


def _context(event, text):
    return json.dumps({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': text}})


# ---------------------------------------------------------------- is there anything new of his

def _due(payload, session, cwd):
    """True when the ledger is to be read now: the transcript of this session has a message of his, or talk, since the
    last look, or it was last read a minute ago. The look reads only the new bytes, so that a call of a tool costs
    nothing while he says nothing."""
    from . import order_ledger as ledger, rollout, transcripts
    path = payload.get('transcript_path') or transcripts.session_files(session, cwd)[0]
    if not path:
        return False
    now = time.time()
    seen_file = rollout.state_file(f'peek-{re.sub(r"[^A-Za-z0-9_-]", "-", session)}.json')
    seen = util.read_json(seen_file)
    same = isinstance(seen, dict) and seen.get('path') == path
    offset = seen.get('offset', 0) if same else 0
    read_at = seen.get('read_at', 0) if same else 0
    try:
        records, end = ledger.records(path, offset)
    except OSError:
        return False
    due = now - read_at >= EVERY_S or any((ledger.classify(rec) or {}).get('kind') in ('message', 'talk')
                                          for rec in records)
    if due or end != offset:
        rollout.write_private(seen_file, {'path': path, 'offset': end, 'read_at': now if due else read_at})
    return due


# ---------------------------------------------------------------- what a call changes

def _changed(payload):
    """{checkout: the files of its product this call changes (empty for a commit)}."""
    from . import work_role
    from .work_gate import FILE_TOOLS, MAX_PATHS, SHELL_TOOLS
    tool, given = payload.get('tool_name'), payload.get('tool_input') or {}
    if not isinstance(tool, str) or not isinstance(given, dict):
        return {}
    cwd = payload.get('cwd')
    commits = []
    if tool in FILE_TOOLS:
        path = given.get(FILE_TOOLS[tool])
        paths = [os.path.join(cwd or '/', os.path.expanduser(path))] if isinstance(path, str) and path.strip() else []
    elif tool in SHELL_TOOLS or child_skills.TERMINAL_TOOL.fullmatch(tool):
        from . import shell_writes
        found = shell_writes.changes(given.get('command'), given.get('cwd') or cwd)
        paths, commits = found.paths[:MAX_PATHS], found.commits
    else:
        return {}
    locks, changed = work_role.locks(), {}
    for path in paths:
        place = work_role.place_of(os.path.realpath(path), locks)
        if place is not None and work_role.is_product(place):
            changed.setdefault(place.top, []).append(place.path)
    for commit in commits:
        place = work_role.place_of(os.path.realpath(commit.folder), locks)
        if place is not None:
            changed.setdefault(place.top, [])
    return changed


def _finishes(payload, changed):
    """True when the call only finishes or undoes what git has halfway, which is done although everything is held."""
    from . import projects
    command = str((payload.get('tool_input') or {}).get('command') or '')
    for top, files in changed.items():
        git_dir = projects.git(['rev-parse', '--absolute-git-dir'], top)
        if not git_dir or not any(os.path.exists(os.path.join(git_dir, name)) for name in HALFWAY):
            return False
        unmerged = (projects.git(['diff', '--name-only', '--diff-filter=U'], top) or '').splitlines()
        unresolved = {os.path.realpath(os.path.join(top, name)) for name in unmerged}
        if not (FINISHING.match(command) or files and set(files) <= unresolved):
            return False
    return True


# ---------------------------------------------------------------- the three moments

def _with_message(payload):
    from . import human_turns, order_place
    found = _scope(payload)
    if not found or payload.get('agent_id'):
        return ''
    from . import order_ledger as ledger
    with ledger.within(READ_S, found[1]):
        text = order_place.show_list(*found)
    prompt = human_turns.strip_reminders(str(payload.get('prompt') or '')).strip()
    if prompt and not prompt.startswith(tuple(human_turns.NOT_HUMAN_PREFIXES)):
        # the host writes the transcript late: the message of this turn may not be in the list yet
        text = '\n'.join(filter(None, (text, order_place.not_yet(found[1], prompt, text))))
    return _context('UserPromptSubmit', text) if text else ''


def _before_tool(payload):
    if str(payload.get('tool_name') or '').endswith('__archive_session'):
        return _archiving(payload)
    main = not payload.get('agent_id')
    if not child_skills.lock_names() or not _anywhere():
        return ''
    changed = _changed(payload)
    if not changed and not main:
        return ''
    found = _scope(payload)
    if not found:
        return ''
    from . import order_ledger as ledger, order_place, refusal
    cwd, session = found
    said = []
    if _due(payload, session, cwd):
        with ledger.within(READ_S, session):
            if main:
                said.append(order_place.news(cwd, session))
            else:
                ledger.fill(cwd)
    if changed:
        asked = order_place.may_begin(cwd, session, order_place.piece_of(cwd, session), fill=False)
        if asked['refusal'] and not _finishes(payload, changed):
            denied = refusal.deny_output(refusal.refusal(CONTROL, asked['refusal']))
            if denied:
                util.hook_log('hook.log', f'orders deny {session} {payload.get("tool_name")}: '
                                          f'{util.clip(asked["refusal"], 160)}')
                return denied
        said.append(asked['notice'])
    text = '\n'.join(one for one in said if one)
    return _context('PreToolUse', text) if text else ''


@child_skills._fails_open('')
def gate(payload):
    """What hooks/supervised-skills-gate prints for a PreToolUse or a UserPromptSubmit payload."""
    event = payload.get('hook_event_name')
    if event == 'UserPromptSubmit':
        return _with_message(payload)
    return _before_tool(payload) if event == 'PreToolUse' else ''


@child_skills._fails_open('')
def at_stop(payload):
    """The reason to hold the end of a turn once, or ''."""
    if payload.get('agent_id') or payload.get('stop_hook_active'):
        return ''
    found = _scope(payload)
    if not found:
        return ''
    from . import order_place
    from . import order_ledger as ledger
    with ledger.within(READ_S, found[1]):
        reason = order_place.turn_end(*found)
    if not reason:
        return ''
    from . import refusal
    return refusal.refusal(CONTROL, reason)
