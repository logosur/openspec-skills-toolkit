"""What each event of the hook does. It returns the JSON to print, or None."""
import os
import time
from types import SimpleNamespace

from supervisor import child_skills

from . import acting, config, drop, judge, orders, product, source, store, texts

ASKED = 'AskUserQuestion'


def context_of(event, lines):
    lines = [one for one in lines if one]
    if not lines:
        return None
    return {'hookSpecificOutput': {'hookEventName': event, 'additionalContext': '\n'.join(lines)}}


def judged_text(prompt, cwd):
    """(the text to judge, the mark of the app it has) of a prompt, (None, '') for one that is not a message: a command
    of the app, or a command of a skill with nothing behind it."""
    command = source.command_of(prompt)
    if not command:
        return prompt, source.app_mark(prompt)
    name, rest = command
    if not rest or not source.is_skill(name, cwd):
        return None, ''
    return rest, source.app_mark(rest)


def classify(data, message, cfg, project, transcript, before=None):
    """Decide what needs no model, and start the judge for the rest."""
    text = message['text']
    if not text:
        message.update(image_only=True, kind='direct', confirmed=True, stretches=['image'])
    elif orders.only_go_on(text):
        going = bool(data.get('accepted'))
        message.update(kind='direct', confirmed=True, going_on=going, order=not going,
                       stretches=[] if going else [text])
    else:
        cause = judge.refusal(cfg, project)
        if cause:
            message.update(status='not-judged', cause=cause, stretches=[text])
            return
        mine, answer = source.context(transcript, text)
        message.update(status='judging', until=max(message['at'], time.time() - 1) + cfg['total_s'], stretches=[text])
        judge.start(orders.job_name(data, message), {
            'project': project, 'message': text, 'until': message['until'],
            'data': {'message': text, 'earlier_messages_of_the_developer': mine,
                     'last_answer_of_the_assistant': before or answer}})


def on_prompt(payload, cfg):
    prompt = source.clean(payload.get('prompt'))
    cwd, sid = payload.get('cwd'), payload.get('session_id')
    command = source.command_of(prompt)
    project = orders.project_of(cwd)
    if not project and command and orders.loads_the_skill(command[0]):
        project = cwd                                       # a typed command of the skill counts as its load
    if not project or not sid:
        return None
    text, mark = judged_text(prompt, cwd)
    with store.session(sid) as data:
        turn, pid = data.get('turn') or {}, payload.get('prompt_id')
        # a message that arrives while a turn runs carries the identifier of the one that opened it; another identifier
        # is a new turn, also when the last one was interrupted and never ended
        middle = bool(turn.get('open')) and (not pid or pid == turn.get('prompt_id'))
        if turn.get('open') and not middle:
            end_turn(data)
        data['turn'] = {'open': True, 'since': turn.get('since') if middle else time.time(),
                        'prompt_id': turn.get('prompt_id') if middle else pid}
        data['project'] = project
        data['transcript'] = payload.get('transcript_path')
        orders.absorb(data)
        earlier = [one for one in data['messages'] if orders.held(one) and one.get('turn_over')]
        if text is None:
            return None
        message = orders.new(data, prompt_id=pid, typed=prompt, text=text, middle=middle,
                             mark=source.opening(prompt), via='command' if command else 'prompt',
                             offset=source.size(payload.get('transcript_path')) or 0)
        if mark:
            message.update(status='skipped', order=False)
            return None
        classify(data, message, cfg, project, payload.get('transcript_path'))
    store.prune()
    return tell(sid, message, cfg, 'UserPromptSubmit', earlier)


def tell(sid, message, cfg, event, earlier=()):
    """Tell the session what is known now. The reading is another process: nothing waits for it."""
    with store.session(sid) as data:
        orders.absorb(data)
        message = orders.get(data, message['id'])
        say_cause = True
        if message['cause'] == 'daily bound':
            say_cause, data['bound_said'] = data.get('bound_said') != store.today(), store.today()
        message['told'] = [message['kind'], message['order'], message['confirmed']]
        store.event('message', session=sid, id=message['id'], status=message['status'])
    if config.effective_mode(cfg) != 'act':
        return None
    return context_of(event, [texts.about(message, say_cause), texts.still_open(earlier) if earlier else ''])


def settle_senders(data, cfg, transcript):
    """Who sent what, and what the judges said: run by every event that may hold. Returns the notes for the session."""
    dropped, late = orders.resolve(data, transcript)
    for message in late:                        # it began like a notice and it is his: judged now (MT2)
        message.update(status='judged', order=True)
        classify(data, message, cfg, data.get('project'), transcript)
    orders.absorb(data)
    notes = [texts.dropped(one) for one in dropped if one['status'] != 'skipped']
    for message in data['messages']:
        if untold(message):
            message['told'] = [message['kind'], message['order'], message['confirmed']]
            notes.append(texts.about(message))
    return notes


def untold(message):
    """True when what is known of a message is not what its session was last told."""
    return message['status'] != 'judging' and message.get('told') not in (
        None, [message['kind'], message['order'], message['confirmed']])


def launched_after(payload, message):
    """True for a subagent that the transcripts show was launched after the order; in doubt, False (MT10)."""
    from supervisor import transcripts, work_role
    sid, cwd, agent = payload.get('session_id'), payload.get('cwd'), payload.get('agent_id')
    name = f'agent-{agent}.jsonl'
    if not any(one.endswith('/' + name) for one in transcripts.session_files(sid, cwd)[1]):
        return False
    return not work_role.at_work_since({'order_at': message['at']}, SimpleNamespace(cli=sid), cwd, agent)


def guard(payload):
    """The back doors of the switch (MT25): the reason to deny, or None. Only calls that name the piece are looked at."""
    given = payload.get('tool_input')
    tool = payload.get('tool_name') or ''
    if not isinstance(given, dict) or not any(name in str(given) for name in ('message-triage', 'message_triage')):
        return None
    from . import switch
    command = acting.shell_command(tool, given)
    if command is not None:
        for action in switch.invoked(command):
            if not switch.typed_order(payload.get('transcript_path'), action):
                store.event('refused switch', action=action)
                return f'{texts.HEAD} `{action}` solo lo ordena él, con una frase escrita que lo nombre.'
        from supervisor import shell_writes
        paths = shell_writes.changes(command, payload.get('cwd')).paths
    else:
        paths = [given.get(acting.FILE_TOOLS.get(tool, ''))]
    kept = [os.path.realpath(one) for one in switch.protected()]
    override = os.path.realpath(switch.override_path())
    for path in paths:
        if not isinstance(path, str):
            continue
        real = os.path.realpath(path)
        if not any(acting.inside(real, one) for one in kept):
            continue
        if real == override and switch.typed_order(payload.get('transcript_path'), 'configure'):
            continue
        store.event('refused switch', action='write')
        return (f'{texts.HEAD} los registros y el interruptor de message-triage no se escriben de otra forma. Salida: '
                f'`{texts.COMMAND} off|on|mode|purge` con una frase suya, o, para sus ajustes, una frase escrita por él '
                f'que nombre message-triage y el cambio; o él en su editor.')
    return None


def denial(reason):
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                   'permissionDecisionReason': reason}}


def on_tool(payload, cfg):
    refused = guard(payload)
    if refused:
        return denial(refused)
    sid = payload.get('session_id')
    seen = store.read_session(sid) if sid else None
    if not seen or not (product.candidates(seen) or any(
            orders.waiting(one) or untold(one) or one['sender'] == 'pending' or one['status'] == 'judging'
            for one in seen['messages'])):
        return None
    scratch = payload.get('scratchpad_dir')
    briefs = [one['brief']['text'] for one in seen['messages'] if one.get('brief')]
    call = acting.acting(payload.get('tool_name') or '', payload.get('tool_input'), payload.get('cwd'), scratch, briefs)
    if not call:                                            # nothing to hold; what was read meanwhile is still told
        if config.effective_mode(cfg) != 'act' or not any(one['status'] == 'judging' or untold(one)
                                                           for one in seen['messages']):
            return None
        with store.session(sid) as data:
            return context_of('PreToolUse', settle_senders(data, cfg, payload.get('transcript_path')))
    changes_product = bool(product.candidates(seen)) and any(product.is_product(one) for one in call['paths'])
    mode, transcript = config.effective_mode(cfg), payload.get('transcript_path')
    with store.session(sid) as data:
        notes = settle_senders(data, cfg, transcript)
        watched = [one for one in data['messages'] if orders.held(one) and orders.opened_a_turn(one)]
        if payload.get('agent_id'):
            watched = [one for one in watched if launched_after(payload, one)]
    wrong, held = [], []
    with store.session(sid) as data:
        notes += [one for one in settle_senders(data, cfg, transcript) if one not in notes]
        ids = {one['id'] for one in watched}
        for message in [one for one in data['messages'] if one['id'] in ids and orders.held(one)]:
            wrong += drop.take(data, message, scratch, payload.get('cwd'))
            if orders.held(message):
                held.append(message)
        if changes_product and not (held and mode == 'act'):
            product.changed(data)
        if held and mode != 'act':
            for message in held:
                if not message.get('would_hold'):
                    message['would_hold'] = True
                    store.event('would hold', session=sid, id=message['id'], where='change')
        elif held:
            for message in held:
                message['holds'] = message.get('holds', 0) + 1
            store.event('hold', session=sid, ids=[one['id'] for one in held], where='change')
    if mode != 'act':
        return None
    if not held:
        return context_of('PreToolUse', notes)
    reason = texts.denied(held, [drop.paths(scratch, sid, one['id']) for one in held[:3]], wrong)
    return denial('\n'.join(notes + [reason]))


def on_stop(payload, cfg):
    sid, cwd = payload.get('session_id'), payload.get('cwd')
    if not sid or store.read_session(sid) is None:
        return None
    mode, transcript = config.effective_mode(cfg), payload.get('transcript_path')
    with store.session(sid) as data:
        settle_senders(data, cfg, transcript)
        for message in [one for one in data['messages'] if orders.held(one)]:
            drop.take(data, message, payload.get('scratchpad_dir'), cwd)
        held = [one for one in data['messages'] if orders.held(one) and not one.get('held_end')]
        unvoted = [one for one in product.without_vote(data, cwd) if not one.get('held_vote')]
        if (held or unvoted) and not acting.mid_operation(cwd):
            reasons = []
            for where, listed, mark, text in (('end', held, 'held_end', texts.end_held),
                                              ('vote', unvoted, 'held_vote', texts.vote_held)):
                if listed:
                    for message in listed:
                        message[mark] = True
                    store.event('hold' if mode == 'act' else 'would hold', session=sid,
                                ids=[one['id'] for one in listed], where=where)
                    reasons.append(text(listed))
            if mode == 'act':
                return {'decision': 'block', 'reason': '\n'.join(reasons)}
        close_turn(data)
    return None


def end_turn(data):
    for message in data['messages']:
        message['turn_over'] = True
        if message['sender'] == 'pending' and message['status'] != 'skipped':
            message['sender'] = 'unknown'


def close_turn(data):
    data['turn'] = {'open': False}
    end_turn(data)


def on_dialog(payload, cfg, data_of):
    """His answer in a dialog is a message of his, with the question as context (MT23)."""
    result = payload.get('tool_response')
    answers = result.get('answers') if isinstance(result, dict) else None
    if not isinstance(answers, dict):
        return None
    given = [str(one).strip() for one in answers.values() if str(one).strip()]
    if not given:
        return None
    asked = '\n'.join(str(question) for question in answers)
    sid, project = data_of
    with store.session(sid) as data:
        data.update(project=project, transcript=payload.get('transcript_path'))
        message = orders.new(data, prompt_id=payload.get('prompt_id'), via='dialog', sender='his', middle=True,
                             text='\n'.join(given), typed='\n'.join(given))
        classify(data, message, cfg, project, payload.get('transcript_path'), before=asked)
    return tell(sid, message, cfg, 'PostToolUse')


def on_skill_loaded(payload, cfg, data_of):
    """The message whose turn loads the skill is judged when the load ends (MT23)."""
    sid, project = data_of
    transcript, pid = payload.get('transcript_path'), payload.get('prompt_id')
    seen = store.read_session(sid)
    if seen and any(one.get('prompt_id') == pid for one in seen['messages']):
        return None
    record = next((one for one in source.tail(transcript)
                   if one.get('promptId') == pid and source.typed_by_him(one)), None)
    if record is None:
        return None
    prompt = source.clean(source.text_of(record))
    text, mark = judged_text(prompt, payload.get('cwd'))
    if not text or mark:
        return None
    with store.session(sid) as data:
        data.update(project=project, transcript=transcript, turn={'open': True, 'since': time.time()})
        message = orders.new(data, prompt_id=pid, typed=prompt, text=text, middle=False, sender='his',
                             mark=source.opening(prompt), voice=source.voice(record))
        classify(data, message, cfg, project, transcript)
    return tell(sid, message, cfg, 'PostToolUse')


def on_tool_end(payload, cfg):
    sid, cwd, tool = payload.get('session_id'), payload.get('cwd'), payload.get('tool_name')
    given = payload.get('tool_input') if isinstance(payload.get('tool_input'), dict) else {}
    loaded = tool == 'Skill' and orders.loads_the_skill(str(given.get('skill') or given.get('command') or ''))
    if not sid or not (loaded or tool == ASKED):
        return None
    seen = store.read_session(sid)
    project = (seen or {}).get('project') or orders.project_of(cwd) or (cwd if loaded else None)
    if not project:
        return None
    return (on_skill_loaded if loaded else on_dialog)(payload, cfg, (sid, project))


HANDLERS = {'UserPromptSubmit': on_prompt, 'PreToolUse': on_tool, 'PostToolUse': on_tool_end, 'Stop': on_stop}


def handle(payload, cfg):
    handler = HANDLERS.get(payload.get('hook_event_name'))
    if not handler or child_skills.headless():
        return None
    if payload.get('agent_id') and payload.get('hook_event_name') != 'PreToolUse':
        return None
    return handler(payload, cfg)
