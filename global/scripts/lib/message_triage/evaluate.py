"""How often the judge and the comparison are right (MT18, MT19). Run by hand, never by a hook.

The set is JSON: `labelled_by`, `prompt_author`, `labeller_saw_prompt` (false, a declaration of who wrote it), `messages` (id, text, kind, requests, going_on, tags, tuning, last_answer,
open_work) and `pairs` (id, literal, version, planted: null | missing | added | changed). With `--real` the messages are
his, the counts are not asked for and nothing but a private result is written."""
import datetime
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

from . import judge, orders, owner, prompts, store

RUNS = 3
WORKERS = judge.SLOTS
TIMEOUT = 60                                    # nobody is waiting for one of these calls
NEEDED = (('messages', 120, lambda m: True), ('conversation', 30, lambda m: m.get('kind') == 'conversation'),
          ('direct', 40, lambda m: m.get('kind') == 'direct'),
          ('direct of three words or fewer', 15, lambda m: m.get('kind') == 'direct' and len(m['text'].split()) <= 3),
          ('feature', 30, lambda m: m.get('kind') == 'feature'),
          ('several requests', 20, lambda m: 'several' in m.get('tags', ())),
          ('pasted orders', 10, lambda m: 'pasted' in m.get('tags', ())),
          ('go on or yes', 10, lambda m: {'go_on', 'yes'} & set(m.get('tags', ()))))


def missing(data, real):
    """What the set lacks to measure anything, [] when it can."""
    out = []
    labeller, author = data.get('labelled_by'), data.get('prompt_author')
    if not labeller or not author or labeller == author:
        out.append(f'the labels must be written by somebody who did not write the prompt (labelled_by {labeller!r}, '
                   f'prompt_author {author!r})')
    messages, pairs = data.get('messages') or [], data.get('pairs') or []
    if not real and data.get('labeller_saw_prompt') is not False:
        out.append('nothing says that whoever wrote and labelled the set had not seen the prompt: it is written again by '
                   'somebody who has not (task 4.1), who then sets "labeller_saw_prompt": false')
    if real:
        return out if messages else out + ['no message']
    for name, least, test in NEEDED:
        have = sum(1 for one in messages if test(one))
        if have < least:
            out.append(f'{name}: {have} of {least}')
    if sum(1 for one in messages if not one.get('tuning')) * 2 < len(messages):
        out.append('half of the messages must be kept out of the tuning')
    if len(pairs) < 30:
        out.append(f'pairs: {len(pairs)} of 30')
    planted = sum(1 for one in pairs if one.get('planted'))
    if planted < 20:
        out.append(f'pairs with a planted change: {planted} of 20')
    return out


class _Stopped(Exception):
    pass


def _asker(cfg, project):
    def one(model, task, payload):
        cause = judge.refusal(cfg, project)
        if cause:
            raise _Stopped(cause)
        answer, cause = judge.ask(cfg, model, task, payload, TIMEOUT, project)
        return answer, cause
    return one


def _judged(cfg, ask_one, case):
    """What the whole chain makes of one message: the closed list first, as when it arrives."""
    text, open_work = case['text'], bool(case.get('open_work'))
    if orders.only_go_on(text):
        return {'verdict': {'kind': 'direct', 'order': not open_work, 'going_on': open_work,
                            'stretches': [] if open_work else [text]}, 'first': 'direct', 'cause': ''}
    found = judge.chain(cfg, text, {'message': text, 'earlier_messages_of_the_developer': [],
                                    'last_answer_of_the_assistant': case.get('last_answer', '')}, ask_one)
    if found['verdict']['going_on'] and not open_work:
        found['verdict'].update(going_on=False, order=True, stretches=[text])
    return found


def _norm(text):
    return ' '.join(str(text).split()).casefold()


def _lost(case, stretches):
    kept = [_norm(one) for one in stretches]
    return [request for request in case.get('requests', ())
            if not any(_norm(request) in one or (one in _norm(request) and len(one) * 2 >= len(_norm(request)))
                       for one in kept)]


def _share(part, whole):
    return len(part) / len(whole) if whole else 0


def score(messages, results, pairs, compared):
    """[(criterion, passed, what was found)] of one run."""
    orders_ = [m for m in messages if m['kind'] != 'conversation' and not m.get('going_on')]
    talk = [m for m in messages if m['kind'] == 'conversation']
    features = [m for m in messages if m['kind'] == 'feature']
    got = {m['id']: results[m['id']]['verdict'] for m in messages}
    unjudged = [m['id'] for m in messages if results[m['id']].get('cause')]
    as_talk = [m['id'] for m in orders_ if got[m['id']]['kind'] == 'conversation']
    lost = [m['id'] for m in orders_ if _lost(m, got[m['id']]['stretches'])]
    as_going = [m['id'] for m in orders_ if got[m['id']]['going_on']]
    talk_ordered = [m['id'] for m in talk if got[m['id']]['order']]
    small = [m['id'] for m in features if got[m['id']]['kind'] == 'direct']
    doubts = [m['id'] for m in messages if results[m['id']].get('first') == 'doubtful']
    planted = [p for p in pairs if p.get('planted')]
    faithful = [p for p in pairs if not p.get('planted')]
    unseen = [p['id'] for p in planted if not compared.get(p['id'])]
    questioned = [p['id'] for p in faithful if compared.get(p['id'])]
    unjudged += [p['id'] for p in pairs if compared.get(p['id']) is None]
    return [('every call answered', not unjudged, unjudged),
            ('no order taken for talk', not as_talk, as_talk),
            ('no labelled request lost', not lost, lost),
            ('no new order taken for going on', not as_going, as_going),
            ('talk taken for orders: 20 % at most', _share(talk_ordered, talk) <= 0.20, talk_ordered),
            ('features proposed as direct: 10 % at most', _share(small, features) <= 0.10, small),
            ('up for a doubt: 25 % at most', _share(doubts, messages) <= 0.25, doubts),
            ('every planted change found', not unseen, unseen),
            ('faithful versions questioned: 20 % at most', _share(questioned, faithful) <= 0.20, questioned)]


def run(cfg, path, runs=RUNS, real=False, his=False, project=None):
    """(passed, the lines to print). Writes the result in the private state, and the measure only for a passed set."""
    with open(path, 'rb') as fh:
        raw = fh.read()
    data = json.loads(raw)
    lacking = missing(data, real)
    if lacking:
        return False, ['Refused, the set cannot measure it:'] + [f'- {one}' for one in lacking]
    messages, pairs = data.get('messages') or [], data.get('pairs') or []
    ask_one = _asker(cfg, project)
    started, spent = time.time(), store.day().get('cost', 0)
    lines, scored, stopped = [], [], ''

    def compare(pair):
        answer, _ = ask_one(cfg['models'][0], 'compare', {'literal': pair['literal'], 'version': pair['version']})
        return None if answer is None else len(answer['differences'])

    with ThreadPoolExecutor(WORKERS) as pool:
        for number in range(1, runs + 1):
            try:
                results = dict(zip([m['id'] for m in messages], pool.map(lambda m: _judged(cfg, ask_one, m), messages)))
                compared = dict(zip([p['id'] for p in pairs], pool.map(compare, pairs)))
            except _Stopped as why:
                stopped = str(why)
                pool.shutdown(cancel_futures=True)
                break
            scored.append(score(messages, results, pairs, compared))
            lines.append(f'Run {number}:')
            lines += [f'  {"ok  " if ok else "FAIL"} {name}: {len(found)}' + ('' if ok else f' ({", ".join(found[:30])})')
                      for name, ok, found in scored[-1]]
    passed = not stopped and len(scored) == runs and all(ok for one in scored for _, ok, _ in one)
    if stopped:
        lines.append(f'Stopped before the end: {stopped}. Nothing is measured. The calls count against max_usd_per_day '
                     f'({cfg["max_usd_per_day"]}): raise it in your override and run it again.')
    cost = store.day().get('cost', 0) - spent
    lines.append(f'{"PASSED" if passed else "NOT PASSED"} in {int(time.time() - started)} s, {cost:.4f} USD.')
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    store.write_json(os.path.join(store.folder('evaluation'), stamp + '.json'), {
        'real': real, 'passed': passed, 'stopped': stopped, 'models': cfg['models'], 'runs': scored})
    measure = os.path.join(store.root(), 'measure.json')
    if not real and passed and runs >= RUNS:
        store.write_json(measure, {'fingerprint': prompts.fingerprint(cfg['models']), 'passed': True, 'at': time.time(),
                                   'set': hashlib.sha256(raw).hexdigest()[:16], 'runs': runs})
        lines.append('These models and texts may act.')
    elif not real and runs < RUNS:
        lines.append(f'Fewer than {RUNS} runs: no measure.')
    elif not real and not stopped and his:
        if os.path.exists(measure):
            os.remove(measure)
            owner.measure_taken_back()
            lines.append('The earlier measure is taken back: they only watch now.')
    return passed, lines
