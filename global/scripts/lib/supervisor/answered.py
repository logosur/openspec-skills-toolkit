"""Questions that the developer already answered."""
import difflib
import json
import re
import time
from datetime import datetime

from . import question_scan, human_turns, question_text, transcripts, util


# Backstop against asking twice. The queue ids a dialog carries in `metadata.source` ("ask-queue:<id>,<id>") say which
# decisions it is about: if one is already answered or closed the question is stale (a questions session could ask the
# same decision again seconds after the developer answered it). Without ids, a question that is nearly identical to one this
# session already got answered in the last 24 h is a duplicate.
ASK_GATE_DUP_HOURS = 24
ASK_GATE_DUP_RATIO = 0.9
_ASK_IDS = re.compile(r'ask-queue:\s*([\w-]+(?:\s*,\s*[\w-]+)*)')


def dialog_answers(rec):
    """[(question, answer, typed)] of a record with the answers he gave in a dialog, else []. `typed`: he wrote it himself
    instead of choosing an option. A dialog that was denied or dismissed has no answers."""
    result = rec.get('toolUseResult') if rec.get('type') == 'user' else None
    given = result.get('answers') if isinstance(result, dict) else None
    if not isinstance(given, dict):
        return []
    offered = {}
    for one in result.get('questions') if isinstance(result.get('questions'), list) else []:
        if isinstance(one, dict):
            options = one.get('options') if isinstance(one.get('options'), list) else []
            offered[one.get('question')] = {opt.get('label') for opt in options if isinstance(opt, dict)}
    notes = result.get('annotations') if isinstance(result.get('annotations'), dict) else {}
    out = []
    for question, answer in given.items():
        if isinstance(answer, str) and answer.strip():
            labels = offered.get(question) or set()
            out.append((question, answer, answer not in labels and not all(one in labels for one in answer.split(', '))))
        note = notes.get(question)
        if isinstance(note, dict) and isinstance(note.get('notes'), str) and note['notes'].strip():
            out.append((question, note['notes'], True))
    return out


def ask_source_ids(tool_input):
    """Queue ids named in an AskUserQuestion's `metadata.source`, in order, without repeats."""
    meta = tool_input.get('metadata') if isinstance(tool_input, dict) else None
    source = meta.get('source') if isinstance(meta, dict) else None
    ids = []
    for match in _ASK_IDS.finditer(source if isinstance(source, str) else ''):
        ids += [i for i in re.split(r'\s*,\s*', match.group(1)) if i and i not in ids]
    return ids


def ask_questions(tool_input):
    """The question texts of an AskUserQuestion input."""
    items = tool_input.get('questions') if isinstance(tool_input, dict) else None
    return [q['question'] for q in items or [] if isinstance(q, dict) and isinstance(q.get('question'), str)]


def norm_question(text):
    """(the question without its «Mientras tanto» sentence, the same without all that is glued under that line, or None when
    it has no such line), normalized for `similar_questions`."""
    def norm(one):
        return re.sub(r'[\W_]+', ' ', one.casefold()).strip()[:2000]
    text = str(text)
    return norm(question_text.strip_line(text)), norm(question_text.strip_line(text, True)) if question_text.LINE.search(text) else None


def similar_questions(a, b):
    """True when two questions from `norm_question` are the same and about the same thing (see `same_matter`): his answer to
    one is never his answer to another. Where the line ends and the context begins is a guess, so
    two that carry it must look alike both ways: neither a different context nor a shared line may be missed."""
    return same_matter(a[0], b[0]) and _alike(a[0], b[0]) and (a[1] is None or b[1] is None or _alike(a[1], b[1]))


def same_matter(a, b):
    """False when two texts, however alike, name other figures (an amount, a number, a date), or each one names something that
    the other does not: another recipient, another target."""
    if sorted(re.findall(r'\d+', a)) != sorted(re.findall(r'\d+', b)):
        return False
    a, b = _stems(a), _stems(b)
    return not (a - b and b - a)


COMMON = frozenset('el la los las un una unos unas de del al en y o que se su sus tu tus es son con por para lo le les me te mi si no a '
                   'como cual cuales cuanto cuando donde quien ya esta este esto the a an of to in on and or is are it its this that '
                   'for with by do does i you we be which what when where who how my your'.split())


def _stems(text):
    """The words of a text that name something, by their beginning."""
    return {w[:5] for w in re.findall(r'\w+', util.fold_text(str(text))) if w not in COMMON}


def _alike(a, b):
    """True when two normalized texts reach ASK_GATE_DUP_RATIO (cheap upper bounds first)."""
    if not a or not b:
        return False
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return (matcher.real_quick_ratio() >= ASK_GATE_DUP_RATIO and matcher.quick_ratio() >= ASK_GATE_DUP_RATIO
            and matcher.ratio() >= ASK_GATE_DUP_RATIO)


def answered_questions(path, cutoff):
    """[(epoch ts, question, answer text)] this transcript got answered at or after `cutoff`, newest first.

    Reads backwards under the same budget as the presence scan (TimeoutError past it). An answered dialog is a
    non-error user record whose `toolUseResult` has `questions` and `answers`; when a record lacks that, the question
    comes from the matching AskUserQuestion tool_use and the answer is unknown (empty).
    """
    deadline = time.monotonic() + question_scan.ASK_GATE_BUDGET_S
    seen, found, answered = 0, [], {}
    horizon = human_turns.Horizon(cutoff - 300)
    for line in human_turns.iter_lines_reverse(path):
        seen += len(line)
        if time.monotonic() > deadline or seen > question_scan.ASK_GATE_MAX_BYTES:
            raise TimeoutError('transcript scan over budget')
        stamp = human_turns._RE_TS.findall(line[-2048:]) or human_turns._RE_TS.findall(line)
        ts = util.parse_ts(stamp[-1].decode()) if stamp else None
        verdict = horizon.reads(line, ts)
        if verdict == 'stop':
            break
        if verdict == 'skip' or ts is None or ts < cutoff:
            continue
        if b'tool_result' in line and b'"user"' in line:
            if b'"is_error":true' in line or b'"is_error": true' in line:
                continue
            if b'"answers"' in line:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                result = rec.get('toolUseResult') if isinstance(rec, dict) else None
                answers = result.get('answers') if isinstance(result, dict) else None
                if isinstance(answers, dict):
                    for question in ask_questions(result):
                        found.append((ts, question, str(answers.get(question) or '')))
                    continue
            for tid in human_turns._RE_RESULT_ID.findall(line):
                answered.setdefault(tid.decode(), ts)
            continue
        if b'AskUserQuestion' in line and b'"tool_use"' in line and answered:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            for item in transcripts.content_items(rec):
                if item.get('type') == 'tool_use' and item.get('name') == question_scan.ASK_TOOL and item.get('id') in answered:
                    found += [(answered[item['id']], q, '') for q in ask_questions(item.get('input'))
                              if not any(f[1] == q and f[0] == answered[item['id']] for f in found)]
    return sorted(found, key=lambda f: -f[0])


def deny_answered(done):
    """done: [(id, item)] queue items already answered or closed. The deny json."""
    parts = []
    for item_id, item in done:
        if item.get('status') == 'answered':
            parts.append(f'{item_id} (respondida el {str(item.get("answered_ts") or "?")[:16].replace("T", " ")} con '
                         f'«{util.clip(item.get("answer"))}»'
                         + (', y sin leer lo que escribió después: no la apliques hasta que lo enseñe `ask-queue answer`'
                            if item.get('later_unread') else '') + ')')
        else:
            note = f': {util.clip(item.get("note"))}' if item.get('note') else ''
            parts.append(f'{item_id} (cerrada el {str(item.get("closed_ts") or "?")[:16].replace("T", " ")}{note})')
    reason = (f'No abras este diálogo tal cual: estas decisiones de la cola ya no están pendientes: {"; ".join(parts)}. '
              f'El desarrollador ya las contestó o se cerraron, y preguntarlas otra vez le repite el trabajo. Quítalas '
              f'del diálogo y aplica lo que respondió; si no queda ninguna pregunta, no abras diálogo. Si su respuesta '
              f'pedía algo nuevo, registra esa decisión nueva con `~/.claude/scripts/ask-queue add --project "$PWD" '
              f'--question … --default … --default-kind … --why … --blocks …` y pregunta solo esa, con sus ids en metadata.source.')
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': reason}})


LATER_S = 3600          # how long what he puts off is not shown again


def deny_later(question, stamp):
    when = datetime.fromtimestamp(stamp + LATER_S).strftime('%H:%M')
    return json.dumps({'hookSpecificOutput': {
        'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason':
            f'Sigue con lo que no dependa de ella: el desarrollador dejó para más tarde «{util.clip(question, 160)}», y no se le vuelve a '
            f'enseñar antes de las {when}. Entonces sale sola entre las pendientes (`~/.claude/scripts/ask-queue list --due`).'}})


def deny_duplicate(question, stamp, answer):
    when = datetime.fromtimestamp(stamp).strftime('%Y-%m-%d %H:%M')
    told = f'su respuesta fue «{util.clip(answer)}»' if answer else 'consta su respuesta en esta misma conversación'
    reason = (f'Esta sesión ya le hizo al desarrollador una pregunta casi idéntica y la contestó el {when}: '
              f'«{util.clip(question, 160)}»; {told}. No la repitas: aplica esa respuesta. Si ha cambiado algo que la '
              f'invalide, pregunta solo lo nuevo y dilo en la primera frase de la pregunta.')
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                              'permissionDecisionReason': reason}})
