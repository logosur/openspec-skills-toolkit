"""What goes on while a dialog waits: the check a question to the developer passes last.

An open dialog stops its session until it is answered, and with it every piece of work the answer does not touch. So a
question that the gate would allow must also say, in a line of its own text, what keeps running: `Mientras tanto: …`
(`Meanwhile: …`), or `Mientras tanto: nada, porque …` when nothing can. A question without the line is denied. A line
that claims work goes on is compared with the transcript: without anything launched in the background it is denied
once, and the retry passes.

What this cannot know: whether the pending work really depends on the answer, whether the reason given is true, or
whether what was launched is the work that mattered. The questions session is exempt (its only work is asking), and the
supervisor is exempt from the comparison (its work runs in other sessions). See the change `unattended-never-blocks`."""
import json
import os
import re
import time
import traceback

from . import answered, ask_gate, deny, human_turns, interruptions, transcripts, util

# a line of its own: a mention inside a sentence is part of the question
LINE = re.compile(r'^[^\S\n]*[>*_«"•-]*[^\S\n]*[*_«"]*(?:mientras tanto|meanwhile)[^\S\n*_»"]*[*_»"]*[^\S\n]*:[^\S\n]*[*_]*([^\n]*)$', re.I | re.M)
NOTHING = ('nada', 'nothing', 'none', 'ninguno', 'ninguna', 'ningun')
MIN_WORDS = 2                   # a line shorter than this names no work
MIN_REASON_WORDS = 3            # after «nada»
RETRY_MIN = 10                  # after `deny-unlaunched` the session may insist this long
HORIZON_S = 2 * 3600            # a launch older than this proves nothing about now
MAX_BYTES = 32 << 20
# always in the background, whatever their arguments say
LAUNCHERS = ('Monitor', 'Workflow', 'SendMessage', 'mcp__ccd_session__start_session',
             'mcp__ccd_session_mgmt__send_message')
DETACHED = re.compile(r'(?<![\w-])(?:heavy-job\s+run\s[^\n]*--detach|cloud-tests\s+(?:request|build)|'
                      r'fallback-mode\s+run\s+add|actions-launch|nohup|setsid)(?![\w-])')
BACKGROUND = re.compile(r'async agent launched|running in (?:the )?background|moved to the background', re.I)
NOTICE = re.compile(rb'<tool-use-id>(\w+)</tool-use-id>')


def _wraps(before, line):
    """True when `line` goes on with the sentence of the one `before` it, instead of beginning another."""
    before = before.rstrip()
    return before.endswith(',') or before[-1:] not in '.!:;…' and line.lstrip()[:1].islower()


def strip_line(text, paragraph=False):
    """The question without its declaration, for comparing two questions: the line is the same in very different ones.
    The declaration goes on while its sentence does; what else is glued under it is the context of the question. With
    `paragraph` it goes on until a blank line, or until a line that asks something. A question written whole on that line is
    compared as it is. The notice that nobody else read it goes too (I19)."""
    notice = r'\s+'.join(re.escape(one) for one in interruptions.UNREAD_NOTICE.split())
    text, rest, inside, before = re.sub(rf'[«*_]*{notice}[»*_]*\.?', '', str(text)), [], False, ''
    for line in text.split('\n'):
        inside = bool(LINE.match(line)) or inside and bool(line.strip()) and not re.search('[?¿]', line) \
            and (paragraph or _wraps(before, line))
        before = line
        if not inside:
            rest.append(line)
    rest = '\n'.join(rest)
    return rest if rest.strip() else text


def declared(questions):
    """'work' when a question names what keeps running, 'nothing' when it says nothing does and why, else None."""
    for text in questions:
        for match in LINE.finditer(text):
            words = re.findall(r'\w+', util.fold_text(match.group(1)))
            if words and words[0] in NOTHING:
                if len(words) > MIN_REASON_WORDS:
                    return 'nothing'
            elif len(words) >= MIN_WORDS:
                return 'work'
    return None


def launches(name, args):
    """True when this tool call leaves something running after it returns, judged by its input."""
    if name in LAUNCHERS or args.get('run_in_background') is True:
        return True
    return name == 'Bash' and isinstance(args.get('command'), str) and bool(DETACHED.search(args['command']))


def result_text(item):
    content = item.get('content')
    if isinstance(content, list):
        content = ' '.join(str(c.get('text') or '') for c in content if isinstance(c, dict))
    return str(content or '')[:400]


def something_running(path, now):
    """True when the session launched something in the background in the last HORIZON_S that has not reported its end;
    False when it did not; None when the transcript could not be read far enough to say."""
    deadline = time.monotonic() + ask_gate.ASK_GATE_BUDGET_S
    horizon = human_turns.Horizon(now - HORIZON_S)
    ended, refused, behind, seen = set(), set(), set(), 0
    for line in human_turns.iter_lines_reverse(path):
        seen += len(line)
        if seen > MAX_BYTES or time.monotonic() > deadline:
            return None
        if line.startswith(b'{"type":"api-request-blob"'):
            continue
        reads = horizon.reads(line, transcripts._line_ts(line))
        if reads == 'stop':
            return False
        if b'<task-notification>' in line and b'"tool_use"' not in line and b'"tool_result"' not in line:
            if b'<status>' in line:     # a Monitor also notifies while it is still running, without a status
                ended.update(m.group(1).decode() for m in NOTICE.finditer(line))
            continue
        if b'"tool_use"' not in line and b'"tool_result"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if reads == 'skip' or not isinstance(rec, dict) or rec.get('isSidechain'):
            continue
        for item in transcripts.content_items(rec):
            if item.get('type') == 'tool_result':
                if item.get('is_error'):
                    refused.add(item.get('tool_use_id'))
                elif BACKGROUND.search(result_text(item)):
                    behind.add(item.get('tool_use_id'))
            elif item.get('type') == 'tool_use':
                tid, args = item.get('id'), item.get('input')
                if tid in ended or tid in refused:
                    continue
                if tid in behind or launches(str(item.get('name') or ''), args if isinstance(args, dict) else {}):
                    return True
    return False


def insisted(session, now):
    """True when this session was already told, minutes ago, that nothing it launched is running."""
    try:
        with open(os.path.join(ask_gate.ask_gate_dir(), 'decisions.log'), 'rb') as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 65536))
            lines = fh.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return False
    for line in reversed(lines):
        cols = line.split('\t')
        if len(cols) > 2 and cols[1] == session[:8] and cols[2] == 'deny-unlaunched':
            try:
                return -60 <= now - time.mktime(time.strptime(cols[0], '%Y-%m-%d %H:%M:%S')) <= RETRY_MIN * 60
            except ValueError:
                return False
    return False


def verdict(payload, session, owner=False):
    """The deny json for a dialog that does not say what goes on meanwhile, else ''. Only AskUserQuestion with a
    question text is judged. Never raises: a failure lets the question through and is logged."""
    if payload.get('tool_name') != ask_gate.ASK_TOOL:
        return ''
    try:
        questions = answered.ask_questions(payload.get('tool_input'))
        if not questions:
            return ''
        said = declared(questions)
        if said is None:
            ask_gate.ask_gate_log(session, 'deny-undeclared', ask_gate.ASK_TOOL, 'no «Mientras tanto:» line')
            return deny.deny_undeclared()
        if said == 'nothing' or owner:
            return ''
        now = time.time()
        path = ask_gate.session_transcript(payload, session)
        if not path or insisted(session, now) or something_running(path, now) is not False:
            return ''
        ask_gate.ask_gate_log(session, 'deny-unlaunched', ask_gate.ASK_TOOL, 'claims work goes on; nothing is running')
        if not insisted(session, now):      # the log cannot be written: «once» would become always
            return ''
        return deny.deny_unlaunched()
    except Exception:
        ask_gate.ask_gate_error(f'{str(session)[:8]} meanwhile\n' + traceback.format_exc().rstrip())
        return ''
