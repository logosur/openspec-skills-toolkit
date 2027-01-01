"""Stop checks of a session that supervises nothing: a question at the end of its turn, and a turn that ends in English."""
import json
import os
import re
import traceback

from . import ask_gate, deny, interruptions, language, providers, session_roles, transcripts, util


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


def his_to_answer(text):
    """True when each question at the end of a message is that of an admitted item that is open, with its notice when
    nobody else read it. His own words open nothing: no program tells «ask me» from «do not ask me», and a question that the
    session repeats reaches him."""
    asked = final_questions(text)
    items = providers.ask_queue_module().admitted_open()
    return bool(asked) and all(any(interruptions.says(item.get('question'), one) for item in items
                                   if not interruptions.unsigned(item) and not any(interruptions.notice_wrong([text], [item])))
                               for one in asked)


def stop_question(payload):
    """The Stop block json when a session that owns no lock and is not the questions one ends its turn on a question that is
    not his to answer, else ''. With a supervisor every one is held."""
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
            if his_to_answer(text):
                return ''
            ask_gate.ask_gate_log(session, 'hold-prose', 'Stop', interruptions.quoted(final_questions(text)))
            return json.dumps({'decision': 'block', 'reason': deny.prose_reason()})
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
