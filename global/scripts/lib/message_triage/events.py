"""What each event of the hook does. It returns the JSON to print, or None."""
import time

from supervisor import child_skills

from . import judge, orders, source, store, texts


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


def classify(data, message, cfg, project, transcript):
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
        message.update(status='judging', until=message['at'] + cfg['total_s'], stretches=[text])
        judge.start(orders.job_name(data, message), {
            'project': project, 'message': text, 'until': message['until'],
            'data': {'message': text, 'earlier_messages_of_the_developer': mine,
                     'last_answer_of_the_assistant': answer}})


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
        turn = data.get('turn') or {}
        middle = bool(turn.get('open'))
        data['turn'] = {'open': True, 'since': turn.get('since') if middle else time.time()}
        data['project'] = project
        data['transcript'] = payload.get('transcript_path')
        orders.absorb(data)
        earlier = [one for one in data['messages'] if orders.waiting(one) and one.get('turn_over')]
        if text is None:
            return None
        message = orders.new(data, prompt_id=payload.get('prompt_id'), typed=prompt, text=text, middle=middle,
                             mark=source.opening(prompt), via='command' if command else 'prompt')
        if mark:
            message.update(status='skipped', order=False)
            return None
        classify(data, message, cfg, project, payload.get('transcript_path'))
    store.prune()
    if message['status'] == 'judging':
        judge.wait(orders.job_name(data, message), message['at'] + cfg['wait_s'])
    with store.session(sid) as data:
        orders.absorb(data)
        message = orders.get(data, message['id'])
        say_cause = True
        if message['cause'] == 'daily bound':
            say_cause, data['bound_said'] = data.get('bound_said') != store.today(), store.today()
        message['told'] = [message['kind'], message['order'], message['confirmed']]
        store.event('message', session=sid, id=message['id'], status=message['status'])
    if cfg['mode'] != 'act':
        return None
    return context_of('UserPromptSubmit', [texts.about(message, say_cause),
                                          texts.still_open(earlier) if earlier else ''])


HANDLERS = {'UserPromptSubmit': on_prompt}


def handle(payload, cfg):
    handler = HANDLERS.get(payload.get('hook_event_name'))
    if not handler or child_skills.headless():
        return None
    if payload.get('agent_id') and payload.get('hook_event_name') != 'PreToolUse':
        return None
    return handler(payload, cfg)
