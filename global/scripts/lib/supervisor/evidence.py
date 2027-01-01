"""The evidence behind a question to the developer: what `interruptions.missing` asks for and only the machine knows.

It reads the rule a question quotes, the conversation of the session that registers it (what he typed, what a control denied,
which members of a panel were launched and what they answered) and the store of `resume-approval`. It never writes.

A rule counts when it was there before: committed, or outside every repository (an installed one), and not written by this
session. A file outside the repositories that the session wrote with a shell command is not told from an installed one."""
import glob
import json
import os
import re
import subprocess
import time

from . import answered, ask_gate, human_turns, interruptions, providers, transcripts, util

SCAN_S = 20                     # a conversation longer than this is read from its end as far as it goes
MAX_FILE = 4 << 20
CONTROL = re.compile(r'^(?:PreToolUse:|Permission to use |[\w-]+-(?:gate|guard)\b)')
# «Panel 2: which one», «Panel de decisión: …»; an agent about a panel of a screen is no member
MEMBER = re.compile(r'^panel(?: de decisi[oó]n| miembro| member)?\s*(?:\d|[:·—–(-]|$)', re.I)
WRITTEN = re.compile(rb'"name"\s*:\s*"(?:Write|Edit|MultiEdit|NotebookEdit)"')
WRITTEN_PATH = re.compile(rb'"(?:file|notebook)_path"\s*:\s*("(?:[^"\\]|\\.)*")')
LAUNCHED = re.compile(r'async agent launched|agent launched successfully', re.I)
AGENT_ID = re.compile(r'agentId: *(\w+)')
NOTICE = re.compile(rb'<(?:tool-use-id|task-id)>(\w+)</')
# what the answer of a member says, over its words
UNDETERMINED = re.compile(r'\b(?:undetermin\w+|indetermin\w+|sin determinar|no se puede \w*(?:saber|determinar|decidir)'
                          r'|no (?:puedo|podemos|sabemos|se sabe) ?(?:saber|determinar|decidir)?'
                          r'|(?:cannot|can not|can t|could not|couldn t) (?:be )?(?:tell|know|determin\w+|decid\w+))\b')
NOT_RADICAL = re.compile(r'\b(?:no|not|isn t|ni)(?: \w+){0,4}? radical\w*|\bradical\w* (?:no|false)\b')
GIT_S = 10
QUESTION_TOOLS = (ask_gate.ASK_TOOL, ask_gate.WRAP_UP_TOOL, ask_gate.PLAN_TOOL, ask_gate.OFFER_TOOL)


class Evidence:
    """Callable as the `read` of `interruptions.missing`, for the sessions (CLI or app ids) that register an item."""

    def __init__(self, sessions, cwd):
        self.sessions, self.cwd, self.read = [s for s in dict.fromkeys(sessions) if s], cwd, None

    def __call__(self, kind, *args):
        return getattr(self, '_' + kind)(*args)

    def _file(self, path):
        """The text of a rule that was there before; '' for a file that is not, that this session wrote or that nobody committed;
        None when the folder it was in is gone (a worktree that was retired) and the project has no copy of it."""
        path = os.path.join(self.cwd or '', os.path.expanduser(str(path)))
        if not os.path.exists(path) and not os.path.isdir(os.path.dirname(path)):
            path = self._copy(path)
            if path is None:
                return None
        return '' if os.path.realpath(path) in self._conversation()['written'] else standing_text(path)

    def _copy(self, path):
        """The same file in the project: the longest end of its path that is there."""
        parts = path.split(os.sep)
        ends = (os.path.join(self.cwd or '', *parts[n:]) for n in range(1, len(parts)))
        return next((one for one in ends if os.path.isfile(one)), None)

    def _looked(self, one):
        """True for a path that is there, or a command (or address) that this conversation used: it is in the call of a tool
        that is not the one that adds the question."""
        path = os.path.join(self.cwd or '', os.path.expanduser(str(one).strip()))
        if os.path.exists(path) or os.path.exists(re.sub(r':\d+(?:-\d+)?$', '', path)):
            return True
        said, deadline = interruptions.words(one), time.monotonic() + SCAN_S
        if len(said) < 2:
            return False
        for file in self._files():
            for line in human_turns.iter_lines_reverse(file):
                if time.monotonic() > deadline:
                    return False
                if b'"tool_use"' not in line or b'ask-queue' in line:
                    continue
                try:
                    calls = [i.get('input') for i in transcripts.content_items(json.loads(line)) if i.get('type') == 'tool_use']
                except ValueError:
                    continue
                if any(interruptions.says(str(value), one) for given in calls if isinstance(given, dict) for value in given.values()):
                    return True
        return False

    def _words(self):
        return self._conversation()['words']

    def _denials(self):
        return self._conversation()['denials']

    def _panel(self, votes=None):
        """How many members of a panel were launched here; with the votes declared, how many of those «undetermined» and «radical»
        can be theirs: a member whose answer is not known may have given any."""
        members = self._conversation()['panel']
        if votes is None:
            return len(members)
        said = [' '.join(interruptions.words(text)) for text in self._answers(members).values()]
        unknown, wrong = len(members) - len(said), 0
        for declared, giving in (
                (sum(bool(interruptions.UNDETERMINED_VOTE.match(v)) for v in votes), sum(bool(UNDETERMINED.search(t)) for t in said)),
                (sum(v.startswith('radical') for v in votes), sum('radical' in NOT_RADICAL.sub(' ', t) for t in said))):
            wrong += max(0, declared - giving - unknown)
        return len(votes) - wrong

    def _answers(self, members):
        """{member: its last answer}, of those that are known."""
        texts, launched = [], {}
        for path in self._files():
            found = []
            for line in human_turns.iter_lines_reverse(path):
                if b'<task-notification>' in line:
                    found.append(({i.decode() for i in NOTICE.findall(line)}, line.decode('utf-8', 'replace').replace('\\n', ' ')))
                elif b'"tool_result"' in line and any(m.encode() in line for m in members):
                    for item in transcripts.content_items(json.loads(line)):
                        if item.get('type') == 'tool_result' and item.get('tool_use_id') in members and not item.get('is_error'):
                            text = _text(item.get('content'))
                            if LAUNCHED.search(text[:400]):
                                launched.update({i: item['tool_use_id'] for i in AGENT_ID.findall(text)})
                            else:
                                found.append(({item['tool_use_id']}, text))
            texts += found
        answers = {}
        for ids, text in texts:
            for member in {launched.get(i, i) for i in ids} & members:
                answers.setdefault(member, text)
        return answers

    def _batch(self, batch_id):
        return live_batch(batch_id)

    def _target(self, target):
        return target_state(target)

    def _conversation(self):
        if self.read is None:
            self.read = {'words': [], 'denials': [], 'panel': set(), 'written': set()}
            deadline = time.monotonic() + SCAN_S
            for path in self._files():
                scan(path, self.read, deadline)
        return self.read

    def _files(self):
        files = []
        for session in self.sessions:
            main, subagents = transcripts.session_files(cli_id(session), self.cwd)
            files += [main, *subagents] if main else subagents
        return list(dict.fromkeys(files))


def standing_text(path):
    """The text of a file as it is committed; as it is on disk outside every repository, or among what is installed in
    `~/.claude`; '' when it is in a repository and nobody committed it, or cannot be read."""
    path = os.path.realpath(path)

    def git(*args):
        try:
            return subprocess.run(['git', '-C', os.path.dirname(path), *args], capture_output=True, text=True, errors='replace',
                                  timeout=GIT_S)
        except (OSError, subprocess.SubprocessError):
            return None
    committed = git('show', f'HEAD:./{os.path.basename(path)}')
    if committed and committed.returncode == 0:
        return committed.stdout[:MAX_FILE]
    inside = git('rev-parse', '--is-inside-work-tree')
    if inside and inside.stdout.strip() == 'true' \
            and not path.startswith(os.path.realpath(os.path.expanduser('~/.claude')) + os.sep):
        return ''
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read(MAX_FILE)
    except OSError:
        return ''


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
        dialog = b'"answers"' in line and b'"toolUseResult"' in line
        if b'"tool_use"' in line and WRITTEN.search(line):
            found['written'].update(os.path.realpath(json.loads(one)) for one in WRITTEN_PATH.findall(line))
        if not (typed or error or call or dialog):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if typed and human_turns._typed(rec) and human_turns.proven_human_input(rec):
            found['words'].append(human_turns.human_text(rec))
        if dialog:      # what he wrote in a dialog instead of choosing an option
            found['words'] += [text for _question, text, by_hand in answered.dialog_answers(rec) if by_hand]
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
                        and MEMBER.match(str(args.get('description') or '').strip()):
                    found['panel'].add(tid)
    found['denials'] += [text for tid, text in denied.items() if tid not in asking]


def denied_by_control(result):
    """True for the failed result of a call that a control stopped: he saw nothing of it."""
    return bool(CONTROL.match(_text(result.get('content'))))


def cut_short(result, record):
    """True for a call that ended because its session did, as when the account is changed: nobody dismissed it."""
    return record.get('toolDenialKind') == 'interrupted' or _text(result.get('content')).startswith('[Tool call interrupted')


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
