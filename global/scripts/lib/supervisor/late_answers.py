"""Where an answer of his comes from: the result of the dialog about an item, or one message that he typed, named by its id
(supervision-hierarchy, I16 and I21). Nothing here compares what an agent wrote with what he said.

  read(item, since, folder, sessions)  for who records: {dialog, ended, typed, here, unmarked, skipped}; raises when it cannot be read
  look(item, since, folder, others)    for who only asks: ('answered', a source, epoch), ('later', '', epoch) when he put it off or
                                       dismissed it, ('cut', '', epoch) when the dialog ended with its session and not by him,
                                       ('none', '', None) or ('unknown', why, None)
  chosen(item, text, since, sessions, folder)  True when it is an option that he chose in a dialog about this item

A source is {id, at, text, session, later}: `later` are the messages he typed afterwards, there or where the item came from (`others`). Only a result of the
question tool counts as a dialog: one that carries his answers, whose call is in the same conversation and did not bring them. One
he dismissed, one that ended by itself and one of a subagent are no answer. What cannot be read, and an answered dialog that names
the item without saying which of its questions is the one, is unknown: it is told, never guessed.
"""
import hashlib
import json
import os
import time

from . import answered, ask_gate, census, evidence, human_turns, interruptions, transcripts, util

CACHE = 'dialogs-read.json'     # what each conversation held, in the folder of the queue: one pass while it does not change
KEEP = 40
BUDGET_S = 3.0                  # for who only asks: a watcher and a prompt do not wait
BEFORE_S = 900                  # a dialog may have been open this long before the moment that is looked for
HIS = {'questions', 'answers', 'annotations'}      # a result with any other field was not written by his click alone
_read = {}


def look(item, since, folder, others=()):
    """In the session where it was asked. Raises nothing: what fails is unknown."""
    try:
        paths = _conversations(item.get('asked_to'))
        if not paths:
            return 'unknown', 'its conversation is not there', None
        held = [_held(path, since, folder, BUDGET_S) for path in paths]
        state, source, at = _of_item(item, [one for h in held for one in h['dialogs'] if one['at'] >= since])
        if state == 'answered':
            held += [_held(path, since, folder, BUDGET_S) for path in
                     dict.fromkeys(path for one in others if one for path in _conversations(one)) if path not in paths]
            source['later'] = [one for one in _typed(held, since) if one['at'] > at]
        return state, source, at
    except Exception as err:    # pylint: disable=broad-except
        util.hook_log('hook-errors.log', f'late answers: {item.get("id")}: {type(err).__name__}: {err}')
        return 'unknown', 'its conversation cannot be read', None


def read(item, since, folder, sessions):
    """What he said since then in these sessions: the newest answer of a dialog about the item, or None, and every message he typed.
    `here` has the names of the conversation of each session that is on this machine; `unmarked`: none says which records he typed."""
    paths = {one: _conversations(one) for one in sessions if one}
    held = [_held(path, since, folder) for path in dict.fromkeys(path for found in paths.values() for path in found)]
    state, source, _ = _of_item(item, [one for h in held for one in h['dialogs'] if one['at'] >= since])
    typed = _typed(held, since)
    return {'dialog': source if state == 'answered' else None, 'typed': typed,
            'here': {one: [_name(path) for path in found] for one, found in paths.items() if found},
            'unmarked': not typed and any(h['unmarked'] for h in held), 'skipped': sum(h['skipped'] for h in held)}


def _name(path):
    return os.path.basename(path)[:-len('.jsonl')]


def _typed(held, since):
    found = {one['id']: one for h in held for one in h['typed'] if one['at'] >= since}
    return sorted(found.values(), key=lambda one: one['at'])


def chosen(item, text, since, sessions, folder):
    for path in dict.fromkeys(path for one in sessions if one for path in _conversations(one)):
        for one in _held(path, since, folder, BUDGET_S)['dialogs']:
            index = _which(item, one) if one['at'] >= since else None
            if index is not None and one.get('chosen', [])[index:index + 1] == [True] \
                    and interruptions.words(one['answers'][index]) == interruptions.words(text):
                return True
    return False


def _conversations(session):
    # only an app id has to be translated, and its own record files say how: a lookup by content would read every app
    # record, and a watcher asks this for each question of the queue in every pass
    ids = census.session_aliases(session) if str(session).startswith('local_') else [session]
    clis = [one for one in ids if one and not str(one).startswith('local_')]
    return list(filter(None, (transcripts.session_files(one, None)[0] for one in clis)))


def _of_item(item, dialogs):
    """His newest answer to the question of this item among the dialogs he answered. One he dismissed afterwards takes back
    nothing he said."""
    unclear, ended = False, None
    for one in sorted(dialogs, key=lambda d: -d['at']):
        index = _which(item, one)
        said = one['answers'][index] if index is not None else ''
        if one.get('shut') or one.get('cut'):
            ended = ended or (('cut' if one.get('cut') else 'later'), '', one['at']) if index is not None else ended
            continue
        if said and (interruptions.is_later(said) or interruptions.is_no_answer(item, said)):
            return 'later', '', one['at']
        if said:
            return 'answered', {'id': one['id'], 'at': one['at'], 'text': said, 'session': one['session']}, one['at']
        unclear = unclear or index is None and item.get('id') in one['ids']
    return ('unknown', 'he answered a dialog that names it and not which of its questions it was', None) if unclear \
        else ended or ('none', '', None)


def _which(item, dialog):
    """The place of the question of this item in a dialog, or None: the one with its exact text, of now or of before it was written
    again, or the one in its place in a dialog that names as many items as it has questions."""
    for own in [item.get('question'), *(one.get('question') for one in item.get('former_texts') or [] if isinstance(one, dict))]:
        exact = [n for n, text in enumerate(dialog['questions']) if interruptions.same_text(text, own)]
        if len(exact) == 1:
            return exact[0]
    return dialog['ids'].index(item['id']) if item.get('id') in dialog['ids'] and len(dialog['ids']) == len(dialog['questions']) else None


def _held(path, since, folder, budget=None):
    """What a conversation holds since then (see `_scan`). A conversation that only grew is read from where the last look
    ended. Raises when it cannot be read."""
    info = os.stat(path)
    sig, store = [info.st_mtime_ns, info.st_size], os.path.join(folder, CACHE)
    if not _read:
        known = util.read_json(store, {})
        _read.update(known if isinstance(known, dict) else {})
    kept = _read.get(path)
    if not (isinstance(kept, dict) and 'typed' in kept and kept.get('since', since + 1) <= since):
        kept = None
    elif kept.get('sig') == sig:
        return kept
    if kept and 0 < kept.get('end', 0) and kept['sig'][1] < info.st_size and kept.get('tail') == _tail(path, kept['end']):
        new = _scan(path, kept['since'], budget, kept['end'])
        found = {**new, 'since': kept['since'], 'skipped': kept['skipped'] + new['skipped'],
                 'unmarked': kept['unmarked'] or new['unmarked']}
        for key in ('dialogs', 'typed'):
            found[key] = list({one['id']: one for one in kept[key] + new[key]}.values())
    else:
        found = {'since': since, **_scan(path, since, budget)}
    found.update(sig=sig, tail=_tail(path, found['end']))
    _read.pop(path, None)
    _read[path] = found
    for old in list(_read)[:-KEEP]:
        del _read[old]
    if kept and all(found[key] == kept.get(key) for key in ('dialogs', 'typed', 'unmarked', 'skipped')):
        return found    # nothing new to keep: another process reads the same few lines again
    try:
        util.write_json_atomic(store, _read)
        os.chmod(store, 0o600)
    except OSError:
        pass            # the next command reads it again
    return found


def _tail(path, end):
    """What the file holds just before `end`: a file that was written anew does not hold the same there."""
    with open(path, 'rb') as fh:
        fh.seek(max(0, end - 4096))
        return hashlib.sha1(fh.read(min(4096, end))).hexdigest()


def _complete(path):
    """The size of the file up to its last whole line: where the next look starts."""
    with open(path, 'rb') as fh:
        end = fh.seek(0, 2)
        while end > 0:
            step = min(1 << 16, end)
            fh.seek(end - step)
            cut = fh.read(step).rfind(b'\n')
            if cut >= 0:
                return end - step + cut + 1
            end -= step
    return 0


def _backwards(path, floor):
    """(line, seen before) from the end: the lines past `floor` first, then the ones that the last look already read."""
    if floor:
        with open(path, 'rb') as fh:
            fh.seek(floor)
            new = fh.read()
        for line in reversed(new.split(b'\n')):
            if line:
                yield line, False
    for line in human_turns.iter_lines_reverse(path, end=floor or None):
        yield line, bool(floor)


def _scan(path, since, budget, floor=0):
    """{dialogs: the ones that he answered or dismissed, or that ended with their session; typed: his messages; unmarked: some record
    may be his and does not say it; skipped: lines that could not be read; end: where the next look starts}. Line by line from the
    end, until what is older. With `floor`, only what is past it, and before it only the calls of the results found there."""
    deadline, given, session = budget and time.monotonic() + budget, {}, _name(path)
    dialogs, typed, unmarked, skipped, horizon = [], [], False, 0, human_turns.Horizon(since - BEFORE_S)
    end = _complete(path)
    for line, seen in _backwards(path, floor):
        if seen and not given:
            break
        if deadline and time.monotonic() > deadline:
            raise TimeoutError('over budget')
        if horizon.reads(line, transcripts._line_ts(line)) == 'stop':
            break
        result = not seen and b'"toolUseResult"' in line and b'"answers"' in line
        failed = not seen and b'"is_error"' in line and b'"tool_result"' in line
        asks = given and b'"tool_use"' in line and (b'AskUserQuestion' in line
                                                    or floor and any(str(one).encode() in line for one in given))
        said = not seen and b'"tool_result"' not in line and (b'"user"' in line or b'queued_command' in line)
        if not (result or failed or asks or said):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            skipped += 1
            continue
        if not isinstance(rec, dict) or rec.get('isSidechain'):
            continue
        at = util.parse_ts(rec.get('timestamp'))
        if not seen and at and at >= since and human_turns.human_input(rec):
            if human_turns._typed(rec) and human_turns.proven_human_input(rec):
                typed.append({'id': rec.get('uuid') or rec['timestamp'], 'at': at, 'text': human_turns.human_text(rec),
                              'session': session})
            else:
                unmarked = True
        for part in transcripts.content_items(rec):
            if part.get('type') == 'tool_result' and result and not part.get('is_error') \
                    and isinstance(rec.get('toolUseResult'), dict) and set(rec['toolUseResult']) <= HIS:
                given[part.get('tool_use_id')] = at, answered.dialog_answers(rec), False
            elif part.get('type') == 'tool_result' and part.get('is_error') and not evidence.denied_by_control(part):
                given[part.get('tool_use_id')] = at, None, evidence.cut_short(part, rec)
            elif part.get('type') == 'tool_use' and part.get('name') == ask_gate.ASK_TOOL and part.get('id') in given:
                at, said, short = given.pop(part['id'])
                args = part.get('input') if isinstance(part.get('input'), dict) else {}
                texts = answered.ask_questions(args)
                if at and (said or said is None) and not args.get('answers'):
                    dialogs.append({
                        'id': part['id'], 'session': session, 'at': at, 'ids': answered.ask_source_ids(args), 'questions': texts,
                        'shut': said is None and not short, 'cut': short,
                        'answers': [' — '.join(words for asked, words, _ in said or [] if asked == text) for text in texts],
                        'chosen': [[by_hand for asked, _, by_hand in said or [] if asked == text] == [False] for text in texts]})
            elif part.get('type') == 'tool_use' and floor:
                given.pop(part.get('id'), None)    # the call of a failed result of another tool: nothing more to look for
    return {'dialogs': dialogs, 'typed': typed, 'unmarked': unmarked, 'skipped': skipped, 'end': end}
