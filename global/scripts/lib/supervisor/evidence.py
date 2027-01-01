"""The evidence behind a question to the developer: what `interruptions.missing` asks for and only the machine knows.

It reads the rule a question quotes, the conversation of the session that registers it (what he typed, what a control denied,
how many members of a panel were launched) and the store of `resume-approval`. It never writes."""
import glob
import json
import os
import re
import time

from . import ask_gate, human_turns, interruptions, providers, transcripts, util

SCAN_S = 20                     # a conversation longer than this is read from its end as far as it goes
MAX_FILE = 4 << 20
CONTROL = re.compile(r'^(?:PreToolUse:|Permission to use |[\w-]+-(?:gate|guard)\b)')
QUESTION_TOOLS = (ask_gate.ASK_TOOL, ask_gate.WRAP_UP_TOOL, ask_gate.PLAN_TOOL, ask_gate.OFFER_TOOL)


class Evidence:
    """Callable as the `read` of `interruptions.missing`, for the sessions (CLI or app ids) that register an item."""

    def __init__(self, sessions, cwd):
        self.sessions, self.cwd, self.read = [s for s in dict.fromkeys(sessions) if s], cwd, None

    def __call__(self, kind, *args):
        return getattr(self, '_' + kind)(*args)

    def _file(self, path):
        path = os.path.expanduser(str(path))
        try:
            with open(path if os.path.isabs(path) else os.path.join(self.cwd or '', path), encoding='utf-8', errors='replace') as fh:
                return fh.read(MAX_FILE)
        except OSError:
            return ''

    def _words(self):
        return self._conversation()['words']

    def _denials(self):
        return self._conversation()['denials']

    def _panel(self):
        return self._conversation()['panel']

    def _batch(self, batch_id):
        return live_batch(batch_id)

    def _target(self, target):
        return target_state(target)

    def _conversation(self):
        if self.read is None:
            self.read = {'words': [], 'denials': [], 'panel': 0}
            deadline = time.monotonic() + SCAN_S
            for session in self.sessions:
                main, subagents = transcripts.session_files(cli_id(session), self.cwd)
                for path in [main, *subagents] if main else subagents:
                    scan(path, self.read, deadline)
        return self.read


def cli_id(session):
    """The CLI id of a session named by its app id (`local_…`), which is what its transcript is called."""
    if not str(session).startswith('local_'):
        return session
    try:
        return (_lib('resume_cost').app_record_of(session) or {}).get('cliSessionId')
    except Exception:
        return None


def _lib(name):
    import importlib

    from . import settings  # noqa: F401  puts scripts/lib on the path
    return importlib.import_module(name)


def scan(path, found, deadline):
    """Add to `found` what one transcript proves, newest first."""
    denied, errors, asking = {}, set(), set()
    for line in human_turns.iter_lines_reverse(path):
        if time.monotonic() > deadline:
            break
        typed = b'human' in line and (b'"user"' in line or b'queued_command' in line)
        error = b'is_error' in line and b'true' in line
        call = b'"tool_use"' in line and (b'Panel' in line or b'panel' in line or any(t.encode() in line for t in QUESTION_TOOLS))
        if not (typed or error or call):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if typed and human_turns._typed(rec) and human_turns.human_input(rec):
            found['words'].append(human_turns.human_text(rec))
        for item in transcripts.content_items(rec):
            tid, args = item.get('id'), item.get('input')
            if item.get('type') == 'tool_result' and item.get('is_error'):
                errors.add(item.get('tool_use_id'))
                text = _text(item.get('content'))
                if rec.get('toolDenialKind') == 'permission-rule' or CONTROL.match(text):
                    denied[item.get('tool_use_id')] = text
            elif item.get('type') == 'tool_use' and isinstance(args, dict):
                if ask_gate.asks_developer({'tool_name': item.get('name'), 'tool_input': args}):
                    asking.add(tid)     # the denial of a question never admits it
                elif item.get('name') in ('Agent', 'Task') and tid not in errors \
                        and str(args.get('description') or '').strip().lower().startswith('panel'):
                    found['panel'] += 1
    found['denials'] += [text for tid, text in denied.items() if tid not in asking]


def _text(content):
    if isinstance(content, list):
        content = ' '.join(str(c.get('text') or '') for c in content if isinstance(c, dict))
    return str(content or '').strip()


# ---------------------------------------------------------------- the work that waits for a question

def waiters(project, names, question):
    """What says that it waits for a question: the missions not closed and the open tasks of `project` (a folder) that hold
    `ask:<name>` with its id or its key, its id alone, or its text. A mission that cannot be read counts when its file does."""
    from . import backlog, projects
    named = [re.compile(rf'ask:{re.escape(n)}(?![\w-])' + (rf'|\b{re.escape(n)}\b' if re.fullmatch(interruptions.ID, n) else ''))
             for n in names if n]
    whole = len(interruptions.words(question)) >= interruptions.MIN_WORDS

    def waits(text):
        return any(n.search(text) for n in named) or whole and interruptions.says(text, question)

    found = []
    try:
        checkout = projects.resolve(project)
        for path in sorted(glob.glob(os.path.join(glob.escape(os.path.join(util.home(), 'missions', checkout['key'])), '*.json'))):
            try:
                with open(path, encoding='utf-8', errors='replace') as fh:
                    text = fh.read(MAX_FILE)
            except OSError:
                continue
            rec = None
            try:
                rec = json.loads(text)
            except ValueError:
                pass
            if isinstance(rec, dict):
                if rec.get('state') == 'closed':
                    continue
                text = json.dumps([rec.get(k) for k in ('goal', 'wait', 'remaining')], ensure_ascii=False)
            if waits(text):
                found.append('mission ' + os.path.basename(path)[:-5])
        for _rel, base, sub in backlog._trees(checkout['checkout'], {}):
            found += [f'task of {name}: «{util.clip(line, 90)}»' for name, lines in sorted(backlog._base_changes(base, sub).items())
                      for line in lines if waits(line)]
    except (Exception, SystemExit):     # not a repository, or something that cannot be read: nothing is known to wait
        pass
    return found


# ---------------------------------------------------------------- expensive resumes

def live_batch(batch_id):
    """The open batch of `resume-approval` with this id, or the one it was merged into; None when it is not open."""
    if not batch_id:
        return None
    batches = _lib('resume_batch')
    return batches.open_batches().get(batches.current_id(batch_id))


def _went_out(approval, target, now):
    """Whether his yes was used: the wake it let out reached the session, or may still do so."""
    from . import stopped
    return approval.get('spent_at') is not None and _lib('resume_ledger')._spent(approval, stopped.stopped_info(target, now=now), now)


def target_state(target):
    """'asleep' (by his order), 'paused' (its project), 'approved' (his yes is not spent yet) or '' for a session to wake."""
    cost, ledger = _lib('resume_cost'), _lib('resume_ledger')
    now = time.time()
    record = cost.app_record_of(target) or {}
    ids = {i for i in (target, record.get('sessionId'), record.get('cliSessionId')) if i}
    pending = ledger._read_json('pending.json', {}).get(target)
    cwd = record.get('cwd') or (pending.get('cwd') if isinstance(pending, dict) else None)
    try:
        from . import asleep    # optional: what he ordered to leave asleep
    except ImportError:
        asleep = None
    if asleep and asleep.holds(target, cwd, ids):
        return 'asleep'
    if providers.pause_of(cwd):
        return 'paused'
    if any(isinstance(a, dict) and a.get('target') in ids and a.get('decision') in ('approve', 'sonnet')
           and (a.get('expires') or 0) > now and not _went_out(a, target, now) for a in ledger._read_json('approvals.json', [])):
        return 'approved'
    return ''
