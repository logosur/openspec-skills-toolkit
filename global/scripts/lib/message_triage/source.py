"""Whose message it is, and the conversation around it (MT2, MT4; D12).

A prompt has no sender. At arrival only the opening of its text is known; the transcript tells the origin from the first
tool call of the turn on."""
import json
import os
import re
import time

from supervisor import human_turns, util

APP_MARKS = tuple(human_turns.NOT_HUMAN_PREFIXES) + (
    '<scheduled-task', '<channel', '<local-command', '<command-message', '<command-name', '<command-args',
    '<ci-monitor', '<event', 'Stop hook feedback', '[Request interrupted', 'Caveat:', '(Re-invocation',
    'Base directory for this skill')
VOICE_NOTES = ('came from a voice call', 'Spoken on a voice call')
TAIL_BYTES = 8 << 20
BEFORE_BYTES = 256 << 10     # a record may be written a moment before the hook of its prompt
_COMMAND = re.compile(r'^/([\w][\w:.-]*)(?=\s|$)')
_PASTED = re.compile(r'<pasted_content\b([^>]*)>.*?(?:</pasted_content\1>|$)', re.S)
_TAG = re.compile(r'^(<[\w-]+|\[[\w -]{1,30})')


def clean(prompt):
    return human_turns.strip_reminders(prompt if isinstance(prompt, str) else '')


def app_mark(text):
    """The known opening of the app that `text` has, or ''."""
    return next((mark for mark in APP_MARKS if text.startswith(mark)), '')


def opening(text):
    """The tag a prompt opens with, known or not, for the report: it is not a word of his."""
    found = _TAG.match(text)
    return found.group(1)[:40] if found else ''


def without_pasted(text):
    return _PASTED.sub(' ', text)


def command_of(text):
    """(name, what follows it) of a prompt that is a command, else None."""
    found = _COMMAND.match(text)
    return (found.group(1), text[found.end():].strip()) if found else None


def is_skill(name, cwd):
    """True when a command is one of a skill or of a command file, not one of the app."""
    if ':' in name:
        return True                    # of a plugin
    folders, here = [os.path.expanduser('~/.claude')], os.path.abspath(cwd or '.')
    while here != os.path.dirname(here):
        folders.append(os.path.join(here, '.claude'))
        here = os.path.dirname(here)
    return any(os.path.isfile(os.path.join(one, 'skills', name, 'SKILL.md'))
               or os.path.isfile(os.path.join(one, 'commands', name + '.md')) for one in folders)


def size(path):
    try:
        return os.path.getsize(path)
    except (OSError, TypeError):
        return None


def tail(path, since=None):
    """The records at the end of a transcript, oldest first; with `since`, those written from that size on, however long
    the transcript has grown since."""
    try:
        with open(path, 'rb') as fh:
            length = os.path.getsize(path)
            start = max(0, length - TAIL_BYTES)
            if since is not None and since <= length:
                start = max(0, since - BEFORE_BYTES)
            fh.seek(start)
            data = fh.read(TAIL_BYTES)
    except (OSError, TypeError):
        return []
    out = []
    for line in data.split(b'\n'):
        if b'"user"' not in line and b'"assistant"' not in line and b'queued_command' not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def _content(record):
    if record.get('type') == 'attachment':
        attachment = record.get('attachment')
        return attachment.get('prompt') if isinstance(attachment, dict) else None
    return (record.get('message') or {}).get('content')


def _is_result(content):
    return isinstance(content, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in content)


def _is_prompt(record):
    if record.get('type') == 'attachment':
        attachment = record.get('attachment')
        return isinstance(attachment, dict) and attachment.get('type') == 'queued_command'
    return record.get('type') == 'user' and not record.get('isCompactSummary') and not _is_result(_content(record))


def _same(a, b):
    return ' '.join(a.split()) == ' '.join(b.split())


def find(records, message, used):
    """The record of a message: by its prompt identifier, or by its text among those written after it arrived (one that
    came in the middle of a turn has none of its own). Each record is used once. None when it is not there."""
    fallback = None
    for index, record in enumerate(records):
        key = record.get('uuid') or f'#{index}'
        if key in used or not _is_prompt(record):
            continue
        if not message.get('middle') and record.get('promptId') == message.get('prompt_id'):
            return key, record
        stamp = util.parse_ts(record.get('timestamp') or '')
        if fallback is None and stamp and stamp >= message['at'] - 2 \
                and _same(clean(human_turns.block_text(_content(record))[0]), message['typed']):
            fallback = key, record
    return fallback


def sender(record):
    """'his', 'other' or 'unknown', from the origin that the transcript gives: it decides, whatever the text says (MT2)."""
    holder = record.get('attachment') if record.get('type') == 'attachment' else record
    origin = holder.get('origin') if isinstance(holder.get('origin'), dict) else {}
    if origin.get('kind'):
        return 'his' if origin['kind'] == 'human' else 'other'
    return 'his' if holder.get('humanTurn') is True else 'unknown'


def voice_of(path, message):
    """True when the record of a message begins with the note of the call (MT12), None when there is no record."""
    found = find(tail(path), message, set())
    return voice(found[1]) if found else None


def voice(record):
    return any(note in json.dumps(_content(record), ensure_ascii=False) for note in VOICE_NOTES)


def image(record):
    content = _content(record)
    return isinstance(content, list) and any(isinstance(b, dict) and b.get('type') == 'image' for b in content)


def typed_by_him(record):
    return _is_prompt(record) and not record.get('isMeta') and human_turns.human_input(record) \
        and human_turns._typed(record)


def text_of(record):
    return human_turns.block_text(_content(record))[0]


def said(record):
    """The words of a record that is a prompt, without the reminders of the app; None for any other record."""
    return human_turns.strip_reminders(text_of(record)) if _is_prompt(record) else None


def context(path, text, count=3, now=None):
    """(his last messages before this one, the last answer of the session) from the transcript, as short data."""
    mine, answer = [], ''
    for record in reversed(tail(path)):
        if record.get('type') == 'assistant' and not answer:
            blocks = _content(record)
            answer = '\n'.join(b.get('text', '') for b in blocks
                               if isinstance(b, dict) and b.get('type') == 'text').strip() \
                if isinstance(blocks, list) else ''
        elif typed_by_him(record):
            said = human_turns.human_text(record)
            stamp = util.parse_ts(record.get('timestamp') or '') or 0
            if said and not (_same(said, text) and (now or time.time()) - stamp < 5):
                mine.append(said[:1500])
        if len(mine) >= count:
            break
    return mine[::-1], answer[-3000:]
