"""Stop checks of a session that supervises nothing: a question at the end of its turn, and a turn that ends in English."""
import json
import os
import re
import time
import traceback

from . import ask_gate, deny, human_turns, interruptions, language, providers, session_roles, transcripts, util


_CLOSERS = '*_`»"\')\u201d\u2019 \t'
ASK_TAIL_LINES = 12
ASK_TAIL_CHARS = 40


def question_lines(text):
    """The non-empty lines of `text` that can hold a question to the developer: no fenced code, no `>` quotes and no
    «…» spans (a line that is entirely one «…» quote is kept: that is a question with its closer)."""
    out = []
    fenced = False
    for raw in (text or '').splitlines():
        line = raw.strip()
        if line.startswith('```') or line.startswith('~~~'):
            fenced = not fenced
            continue
        if fenced or not line or line.startswith('>'):
            continue
        if not (line.startswith('«') and line.endswith('»') and line.count('«') == 1):
            line = re.sub(r'«[^»]*»', '', line).strip()
        if line:
            out.append(line)
    return out


def ends_with_question(text):
    """True when the message leaves a question to the developer open (widened):
    any of the last ASK_TAIL_LINES lines ends in `?` once trailing closers (markdown, quotes) are gone, or the last
    paragraph has a `?` followed by a short tail (<= ASK_TAIL_CHARS), such as `¿Despliego? (responde sí o no)`."""
    paragraphs = [[]]
    for raw in (text or '').splitlines():
        if raw.strip():
            paragraphs[-1].append(raw)
        elif paragraphs[-1]:
            paragraphs.append([])
    lines = question_lines(text)
    if any(l.rstrip().rstrip(_CLOSERS).endswith('?') for l in lines[-ASK_TAIL_LINES:]):
        return True
    last = question_lines('\n'.join(paragraphs[-1]))
    joined = ' '.join(last)
    cut = joined.rfind('?')
    return cut != -1 and len(joined[cut + 1:].strip()) <= ASK_TAIL_CHARS


def final_questions(text):
    """The questions of the last lines of a message, each with what it says before the mark."""
    found = re.findall(r'[^.?!\n]*\?', '\n'.join(question_lines(text)[-ASK_TAIL_LINES:]))
    return [one.strip() for one in found if one.strip(' ¿?')]


def wants_to_be_asked(payload, session):
    """True when the last words that are his for certain in this session, in the presence window, ask to be asked."""
    path = ask_gate.session_transcript(payload, session)
    try:
        last = (human_turns.last_proven_human_input(path, time.time() - ask_gate.ask_gate_presence_minutes() * 60, True)
                if path else None)
    except TimeoutError:
        return False
    return bool(last and ask_gate.asks_to_be_asked(last[1]))


def his_to_answer(text, payload, session):
    """True when the questions at the end of a message may be his in a session without a supervisor: each one is that of an
    admitted item that is open, or he wants to be asked."""
    asked = final_questions(text)
    items = providers.ask_queue_module().admitted_open()
    if asked and all(any(interruptions.says(item.get('question'), one) for item in items if not interruptions.unsigned(item)) for one in asked):
        return True
    return wants_to_be_asked(payload, session)


def stop_question(payload):
    """The Stop block json when a session that owns no lock and is not the questions one ends its turn on a question that is
    not his to answer, else ''. With a supervisor only his own last words open it, never an admitted item."""
    session = str(payload.get('session_id') or '')
    try:
        text = payload.get('last_assistant_message')
        given = isinstance(text, str) and text.strip()
        if given and not ends_with_question(text):
            return ''               # most turns: nothing else is read
        role, lock = session_roles.session_role(session, payload.get('cwd'))
        if role not in ('supervised', 'free') or role == 'free' and ask_gate.ask_gate_disabled():
            return ''
        if not given:
            path = payload.get('transcript_path')
            if not (isinstance(path, str) and os.path.isfile(path)):
                path = transcripts.session_files(session, payload.get('cwd'))[0]
            text = transcripts.last_assistant_text(path) if path else ''
            if not ends_with_question(text):
                return ''
        if role == 'free':
            if his_to_answer(text, payload, session):
                return ''
            ask_gate.ask_gate_log(session, 'hold-prose', 'Stop', interruptions.quoted(final_questions(text)))
            return json.dumps({'decision': 'block', 'reason': deny.prose_reason()})
        if wants_to_be_asked(payload, session):
            util.hook_log('hook.log', f'{session[:8]} stop-supervised-question allow-requested')
            return ''
        lock = lock or {}
        util.hook_log('hook.log', f'{session[:8]} stop-supervised-question block')
        return json.dumps({'decision': 'block', 'reason': deny.supervised_prose_reason(lock)})
    except Exception:
        try:
            util.hook_log('hook-errors.log', f'stop-question {session[:8]}\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
        return ''  # the turn ends: holding it would repeat the error for ever


def stop_supervised_english(payload):
    """The Stop block json when a session of a supervised project ends its turn in English, else ''."""
    session = str(payload.get('session_id') or '')
    try:
        role, _ = session_roles.session_role(session, payload.get('cwd'))
        if role not in ('supervised', 'mailbox'):
            return ''
        reason = language.english_block(payload, session)
        return json.dumps({'decision': 'block', 'reason': reason}) if reason else ''
    except Exception:
        return ''  # fail open
