"""An answer that the developer gave in a dialog and that nobody recorded in the queue (supervision-hierarchy, I16).

`ask-queue` asks here before it takes a question of a former session for unanswered: whoever asked it may have gone between his
answer and the command that records it, and he is never asked the same thing twice.

  look(item, since, folder)  ('answered', his words, epoch), ('later', '', epoch) when he put it off or dismissed it,
                             ('none', '', None) or ('unknown', why, None)
  typed(text, since, sessions)  the epoch of the message of his that has this sentence, or None
  chosen(item, text, since, sessions, folder)  True when it is an option that he chose in a dialog about this item

For `look` only a dialog counts: a result of the question tool that carries his answers, whose call is in the same conversation and did not
bring them. One he dismissed, one that ended by itself and one of a subagent are no answer. What cannot be read, and an
answered dialog that names the item without saying which of its questions is the one, is unknown: it is told, never guessed.
"""
import json
import os
import re
import time

from . import answered, ask_gate, census, evidence, human_turns, interruptions, transcripts, util

CACHE = 'dialogs-read.json'     # what each conversation held, in the folder of the queue: one pass while it does not change
KEEP = 40
BUDGET_S = 3.0
BEFORE_S = 900                  # a dialog may have been open this long before the moment that is looked for
HIS = {'questions', 'answers', 'annotations'}      # a result with any other field was not written by his click alone
_read = {}


def look(item, since, folder, sessions=None):
    """In the session where it was asked, or in all of `sessions`. Raises nothing: what fails is unknown."""
    try:
        paths = _paths(sessions or [item.get('asked_to')])
        if not paths:
            return 'unknown', 'its conversation is not there', None
        return _of_item(item, _since(paths, since, folder))
    except Exception as err:    # pylint: disable=broad-except
        util.hook_log('hook-errors.log', f'late answers: {item.get("id")}: {type(err).__name__}: {err}')
        return 'unknown', 'its conversation cannot be read', None


def _paths(sessions):
    return list(dict.fromkeys(path for one in sessions if one for path in _conversations(one)))


def _since(paths, since, folder):
    return [one for path in paths for one in _dialogs(path, since, folder) if one['at'] >= since]


def chosen(item, text, since, sessions, folder):
    for one in _since(_paths(sessions), since, folder):
        index = _which(item, one)
        if index is not None and one.get('chosen', [])[index:index + 1] == [True] \
                and interruptions.words(one['answers'][index]) == interruptions.words(text):
            return True
    return False


def typed(text, since, sessions):
    """A text is his when whole sentences of a message of his are that text: a piece of one may say the contrary («do not publish
    it»), and one or two words say nothing of which question they answer. One that refuses counts at any length, and when it is a
    whole clause («no, the phone is missing»): to take it for an answer by mistake only holds something back."""
    wanted, found, deadline = interruptions.words(text), [], time.monotonic() + BUDGET_S
    refuses = interruptions.refuses(text)
    if not refuses and len(wanted) < interruptions.MIN_WORDS:
        return None
    for path in _paths(sessions):
        horizon = human_turns.Horizon(since)
        for line in human_turns.iter_lines_reverse(path):
            at = transcripts._line_ts(line)
            if time.monotonic() > deadline or horizon.reads(line, at) == 'stop':
                break
            if b'human' not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            at = util.parse_ts(rec.get('timestamp')) if isinstance(rec, dict) else None
            if at and at >= since and human_turns._typed(rec) and human_turns.proven_human_input(rec) \
                    and _has_sentences(human_turns.human_text(rec), wanted, refuses):
                found.append(at)
                break
    return max(found, default=None)


def _has_sentences(text, wanted, refuses=False):
    parts = interruptions.clauses(text) if refuses else \
        [words for words in map(interruptions.words, re.split(r'[.!?;\n]+', str(text or ''))) if words]
    return any(sum(parts[start:end], []) == wanted for start in range(len(parts)) for end in range(start + 1, len(parts) + 1)
               if sum(map(len, parts[start:end])) == len(wanted))


def _conversations(session):
    clis = [one for one in dict.fromkeys([*census.session_aliases(session), evidence.cli_id(session)])
            if one and not one.startswith('local_')]
    return list(filter(None, (transcripts.session_files(one, None)[0] for one in clis)))


def _of_item(item, dialogs):
    """His newest answer to the question of this item among the dialogs he answered. One he dismissed afterwards takes back
    nothing he said."""
    unclear, shut = False, None
    for one in sorted(dialogs, key=lambda d: -d['at']):
        index = _which(item, one)
        said = one['answers'][index] if index is not None else ''
        if one.get('shut'):
            shut = shut or index is not None and one['at'] or None
            continue
        if said and (interruptions.is_later(said) or interruptions.is_no_answer(item, said)):
            return 'later', '', one['at']
        if said:
            return 'answered', said, one['at']
        unclear = unclear or index is None and item.get('id') in one['ids']
    return ('unknown', 'he answered a dialog that names it and not which of its questions it was', None) if unclear \
        else ('later', '', shut) if shut else ('none', '', None)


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
    """[{at, ids, questions, answers, chosen, shut}] of the dialogs he answered or dismissed in a conversation since then. Raises
    when it cannot be read."""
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
        failed = b'"is_error"' in line and b'"tool_result"' in line
        if not (result or failed or given and b'AskUserQuestion' in line and b'"tool_use"' in line):
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict) or rec.get('isSidechain'):
            continue
        for part in transcripts.content_items(rec):
            if part.get('type') == 'tool_result' and result and not part.get('is_error') \
                    and isinstance(rec.get('toolUseResult'), dict) and set(rec['toolUseResult']) <= HIS:
                given[part.get('tool_use_id')] = util.parse_ts(rec.get('timestamp')), answered.dialog_answers(rec)
            elif part.get('type') == 'tool_result' and part.get('is_error') and not evidence.denied_by_control(part):
                given[part.get('tool_use_id')] = util.parse_ts(rec.get('timestamp')), None
            elif part.get('type') == 'tool_use' and part.get('name') == ask_gate.ASK_TOOL and part.get('id') in given:
                at, said = given.pop(part['id'])
                args = part.get('input') if isinstance(part.get('input'), dict) else {}
                texts = answered.ask_questions(args)
                if at and (said or said is None) and not args.get('answers'):
                    out.append({'at': at, 'ids': answered.ask_source_ids(args), 'questions': texts, 'shut': said is None,
                                'answers': [' — '.join(words for asked, words, _ in said or [] if asked == text) for text in texts],
                                'chosen': [[by_hand for asked, _, by_hand in said or [] if asked == text] == [False]
                                           for text in texts]})
    return out
