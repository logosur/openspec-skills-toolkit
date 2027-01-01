"""An answer that the developer gave in a dialog and that nobody recorded in the queue (supervision-hierarchy, I16).

`ask-queue` asks here before it takes a question of a former session for unanswered: whoever asked it may have gone between his
answer and the command that records it, and he is never asked the same thing twice.

  look(item, since, folder)  ('answered', his words, epoch), ('none', '', None) or ('unknown', why, None)

Only a dialog counts: a result of the question tool that carries his answers, whose call is in the same conversation and did not
bring them. One he dismissed, one that ended by itself and one of a subagent are no answer. What cannot be read, and an
answered dialog that names the item without saying which of its questions is the one, is unknown: it is told, never guessed.
"""
import json
import os
import time

from . import answered, ask_gate, census, evidence, human_turns, interruptions, transcripts, util

CACHE = 'answers-read.json'     # what each conversation held, in the folder of the queue: one pass while it does not change
KEEP = 40
BUDGET_S = 3.0
BEFORE_S = 900                  # a dialog may have been open this long before the moment that is looked for
HIS = {'questions', 'answers', 'annotations'}      # a result with any other field was not written by his click alone
_read = {}


def look(item, since, folder):
    """Raises nothing: what fails is unknown."""
    try:
        paths = _conversations(item.get('asked_to'))
        if not paths:
            return 'unknown', 'its conversation is not there', None
        found = [one for path in paths for one in _dialogs(path, since, folder) if one['at'] >= since]
        return _of_item(item, found)
    except Exception as err:    # pylint: disable=broad-except
        util.hook_log('hook-errors.log', f'late answers: {item.get("id")}: {type(err).__name__}: {err}')
        return 'unknown', 'its conversation cannot be read', None


def _conversations(session):
    clis = [one for one in dict.fromkeys([*census.session_aliases(session), evidence.cli_id(session)])
            if one and not one.startswith('local_')]
    return list(filter(None, (transcripts.session_files(one, None)[0] for one in clis)))


def _of_item(item, dialogs):
    """His newest answer to the question of this item among the dialogs he answered."""
    unclear = False
    for one in sorted(dialogs, key=lambda d: -d['at']):
        index = _which(item, one)
        said = one['answers'][index] if index is not None else ''
        if said and (interruptions.is_later(said) or interruptions.is_no_answer(item, said)):
            return 'none', '', None
        if said:
            return 'answered', said, one['at']
        unclear = unclear or index is None and item.get('id') in one['ids']
    return ('unknown', 'he answered a dialog that names it and not which of its questions it was', None) if unclear \
        else ('none', '', None)


def _which(item, dialog):
    """The place of the question of this item in a dialog, or None: the one with its text, of now or of before it was written again,
    or, in a dialog that names it among as many items as it has questions, the one in its place when none has the text of another."""
    texts, ids = dialog['questions'], dialog['ids']
    for own in [item.get('question'), *(one.get('question') for one in item.get('former_texts') or [] if isinstance(one, dict))]:
        exact = [n for n, text in enumerate(texts) if interruptions.same_text(text, own)]
        if len(exact) == 1:
            return exact[0]
    mine = answered.norm_question(item.get('question'))
    same = [n for n, text in enumerate(texts) if answered.similar_questions(answered.norm_question(text), mine)]
    if len(same) == 1 and (not ids or item.get('id') in ids):
        return same[0]
    if item.get('id') not in ids or len(ids) != len(texts):
        return None
    return None if same else ids.index(item['id'])


def _dialogs(path, since, folder):
    """[{at, ids, questions, answers}] of the dialogs he answered in a conversation since then. Raises when it cannot be read."""
    info = os.stat(path)
    sig, store = [info.st_mtime_ns, info.st_size], os.path.join(folder, CACHE)
    if not _read:
        known = util.read_json(store, {})
        _read.update(known if isinstance(known, dict) else {})
    kept = _read.get(path)
    if isinstance(kept, dict) and kept.get('sig') == sig and kept.get('since', since + 1) <= since:
        return kept['dialogs']
    found = _scan(path, since)
    _read.pop(path, None)
    _read[path] = {'sig': sig, 'since': since, 'dialogs': found}
    for old in list(_read)[:-KEEP]:
        del _read[old]
    try:
        util.write_json_atomic(store, _read)
        os.chmod(store, 0o600)
    except OSError:
        pass            # the next command reads it again
    return found


def _scan(path, since):
    deadline, seen, given, out = time.monotonic() + BUDGET_S, 0, {}, []
    horizon = human_turns.Horizon(since - BEFORE_S)
    for line in human_turns.iter_lines_reverse(path):
        seen += len(line)
        if time.monotonic() > deadline or seen > ask_gate.ASK_GATE_MAX_BYTES:
            raise TimeoutError('over budget')
        if horizon.reads(line, transcripts._line_ts(line)) == 'stop':
            break
        result = b'"toolUseResult"' in line and b'"answers"' in line
        if not (result or given and b'AskUserQuestion' in line and b'"tool_use"' in line):
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict) or rec.get('isSidechain'):
            continue
        for part in transcripts.content_items(rec):
            if part.get('type') == 'tool_result' and result and not part.get('is_error') \
                    and isinstance(rec.get('toolUseResult'), dict) and set(rec['toolUseResult']) <= HIS:
                given[part.get('tool_use_id')] = util.parse_ts(rec.get('timestamp')), answered.dialog_answers(rec)
            elif part.get('type') == 'tool_use' and part.get('name') == ask_gate.ASK_TOOL and part.get('id') in given:
                at, said = given.pop(part['id'])
                args = part.get('input') if isinstance(part.get('input'), dict) else {}
                texts = answered.ask_questions(args)
                if at and said and not args.get('answers'):
                    out.append({'at': at, 'ids': answered.ask_source_ids(args), 'questions': texts,
                                'answers': [' — '.join(words for asked, words, _ in said if asked == text) for text in texts]})
    return out
