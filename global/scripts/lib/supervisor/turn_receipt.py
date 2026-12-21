"""Recognize an explicit acknowledgement in an existing turn wrap-up, never from mere prose length."""
import json
from pathlib import Path


def acknowledged(payload, message):
    """Match the latest human message, a successful wrap-up and the actual final answer in that order.

    This is only a receipt for the extra Stop reminder. It cannot authorize work or satisfy any other gate.
    A truncated transcript or ambiguous sequence leaves the reminder in place.
    """
    final = payload.get('last_assistant_message')
    if not isinstance(final, str) or not final.strip():
        return False
    try:
        with Path(payload['transcript_path']).open('rb') as stream:
            stream.seek(max(0, stream.seek(0, 2) - 128 * 1024))
            lines = stream.read().splitlines()
    except (OSError, KeyError, TypeError):
        return False
    active = finished = matched = False
    call = None
    for line in lines:
        if b'"assistant"' not in line and b'"user"' not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get('isSidechain') or row.get('isMeta'):
            continue
        if row.get('type') not in ('user', 'assistant'):
            continue
        body = row.get('message')
        if not isinstance(body, dict):
            continue
        matched = False
        blocks = body.get('content')
        if row.get('type') == 'user':
            if row.get('uuid') == message[1]:
                active, call, finished = True, None, False
            elif isinstance(blocks, list) and blocks and all(isinstance(b, dict) and b.get('type') == 'tool_result'
                                                             for b in blocks):
                if call and any(b.get('tool_use_id') == call and not b.get('is_error') for b in blocks):
                    finished = True
            else:
                active = False
        elif active and isinstance(blocks, list):
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'tool_use':
                    call, finished = None, False
                    if block.get('name') == 'mcp__ccd_turn__wrap_up':
                        args = block.get('input')
                        recap = args.get('recap') if isinstance(args, dict) else None
                        if isinstance(recap, str) and recap.startswith('Atendido: ') and recap[10:].strip():
                            call = block.get('id')
                elif finished and block.get('type') == 'text' and body.get('stop_reason') == 'end_turn':
                    if str(block.get('text') or '').strip() == final.strip():
                        matched = True
    return matched
